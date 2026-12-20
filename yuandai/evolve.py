"""她自己进化的地基：真实成绩 + 自己出的题（2026-11-27）。

用户的话：“如果是你来优化她、给她考试，她的能力永远不可能超过你……她必须有自己不断进化的能力。”
所以进步的依据不能只是开发者写的考卷，而是她在真实生活里的结果。这里做两件事：

1. 真实成绩（outcomes.jsonl）：每一轮真实对话做成没有——
   - 程序直接知道的：任务状态（做完 / 没做完 / 出错 / 被停下）、检查员的结论；
   - 要看后面的话才知道的：用户有没有指出她做错了、没做到、要重做。这由自动整理（memory_keeper）在同一次调用里判断，
     依据必须是用户的原话（找不到原话就不算），见 memory_keeper 的 feedback。
   连不上模型、被限流这类不算她的错，单独记、不算进成绩。
2. 自己出的题（cases.jsonl）：用户指出她做错的那一次，变成一道以后可以反复考她的题。
   题目由“后台的事”的模型写，程序把关：
   - 只用程序能判断的检查（回答里有没有某些词、符不符合某种说法、多长），不靠模型打分；
   - 拿这次的错误回答去判必须不通过（抓住了这次的错），拿题目附带的正确回答去判必须全部通过（检查本身写对了）；
   - 题目里不能直接写出答案；和已有的题太像不重复出；不收密码和 Key；一天最多出 MAX_PER_DAY 道。
   做不到这些的就不出题，原因记下来（宁缺毋滥）。

3. 自己练习（study，“强的教弱的”）：平时用的模型（日常对话）在她自己的题上还做不对时——
   - 先让强模型（复杂任务）做一遍；做对了就拿它的回答当示范，没设强模型或强模型也没做对，就拿题目附带的正确回答当示范；
   - 示范的模型把“为什么错、以后怎么做”总结成一条做事方法（不许写这道题的答案、人名、数字，程序查）；
   - 平时用的模型带上这条方法再做同一道题：做对了，再把她以前做对的几道题带着这条方法重做一遍，没有一道因此变差，才留下；
   - 留下的方法进记忆里“学到的做事方法”（和用户纠正她时学到的同一栏），每一条都记在 changes.jsonl：
     从哪道题学的、谁示范的、验证了几道题；能一键撤回（撤回 = 在记忆里否定这条，原文保留）。
   - 学会了用一句话告诉用户（能力页能看到；屏幕小世界开着时，她也可能找机会自己说）。不用用户批准，也不考用户。
   一天最多练 MAX_STUDY_PER_DAY 道；用户开始和她说话就停下，下次再练。

以后的步骤（自己造工具、每天复盘）都拿这些当依据：新做法在她自己的题上不变差、真实成绩不下降才留下。
数据都在本机 data/evolve/，不上传。
"""
from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import tempfile
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from .memory import ACTIVE, EPISODE, LESSON, NOT_ABOUT_HIM, normalize
from . import checkup, detours
from .config import _atomic_write
from .humanlike import tells
from .memory_tools import looks_secret
from .tasks import ANSWERED
from .usage import as_purpose

MAX_PER_DAY = 5               # 一天最多出几道题
MAX_ATTEMPTS = 3              # 出一道题最多试几次（模型出错、回复看不懂）
CATEGORY = "自己出的题"
CASE_CHECKS = {"answer_contains", "answer_contains_any", "answer_not_contains", "answer_matches", "answer_not_matches",
               "answer_max_chars", "answer_humanlike"}
SIMILAR = 0.8                 # 和已有的题这么像就不重复出
MAX_STUDY_PER_DAY = 3         # 一天最多练几道题（练一道要让模型做好几遍，花钱）
TRIAL_PER_MODEL = 5           # 新模型试用：最多拿 5 道旧题（进化④b，省钱）
TRIAL_MAX_PER_DAY = 2         # 新模型试用：一天最多试 2 个模型
AB_MIN_VALID = 2              # 同题 A/B 自动换的最低有效题数（进化④ auto_any：一题定生死不叫“证明更好”）
# 进化频率（12-08 他定：前期快、后期自己调低；无上限和死限制都不合理——频率是他的旋钮）。
# (出题/天, 练习/天, 试用模型/天)；没 set_rate 的（单测直连 Evolver）按 normal 常量走
RATES = {"fast": (10, 8, 4), "normal": (5, 3, 2), "slow": (2, 1, 1), "off": (0, 0, 0)}
LESSON_TRIES = 2              # 一道题最多试几条方法
REGRESSION_CHECKS = 5         # 学到一条方法后，拿以前做对的几道题验证没变差
# 她自己的题不够 5 道时，从人写的留出题（evals/daily_tasks.yaml 里 held_out: true 的）补够（12-07 第 8 条“回归不能是 0 道”：
# 以前只从她自己做对的题里挑，一道都没有时等于没验就收下了）。留出题的失败不给她看（只说“一道留出题变差了”），防止背答案。
# 补了还是 0 道（读不到题）：不收这条方法。
HUMAN_TAG = "留出题"
STUDY_AGAIN_AFTER = 3 * 86400 # 没学会的题，隔几天再练（那时她学到的别的方法可能已经变了）
MAX_STUDY_TRIES = 2           # 一道题最多练几轮
LESSON_MAX_CHARS = 100
OVER_LIMIT = 1.3              # 写到他要的字数的这么多倍，才算“没做到他要的长短”（差一点不算）
MAX_CANDIDATES = 30           # 她自己发现、等着每天复盘时练的（用户没说什么的）
REVIEW_PICK = 3               # 每天复盘最多挑几次自己发现的毛病出题
PICK_PER_KIND = 2             # 同一类信号每天最多挑几条出题（走弯路的别把 AI 腔 / 超字数的挤掉，12-08 最优解）
REVIEW_EVERY = 20 * 3600      # 每天复盘：离上次至少这么久
REVIEW_IDLE = 30 * 60         # 你这么久没说话，才算她空闲下来
REVIEW_SUITE_MAX = 20         # 复盘时用自己的题考一遍，最多考几道（最近出的）
MAX_SUSPECTS = 3              # 一道题最多怀疑几条旧方法
SKILL_MAX_CHARS = 3000        # 她写的技能（做法说明）最长多少字

# 每一轮的结果
OK, CORRECTED, UNFINISHED, FAILED, STOPPED_, MODEL_ERROR = "ok", "corrected", "unfinished", "failed", "stopped", "model_error"
UNVERIFIED = "unverified"


def _case_of(task_id) -> str:
    """变体 id 形如 own-xxx:v2，去掉 :v2 换回原题 id（原题本身不带 :v2）。"""
    tid = str(task_id or "")
    return tid[:-3] if tid.endswith(":v2") else tid


SIGNAL_TEXT = {OK: "做好了", CORRECTED: "你指出没做好", UNFINISHED: "没做完", FAILED: "出错了", STOPPED_: "被停下",
               MODEL_ERROR: "模型连不上", UNVERIFIED: "未核实"}

CASE_PROMPT = """你是远黛的出题员。远黛在下面这次真实对话里没做好，{who}。
请把它变成一道以后可以反复考远黛的题，检验她以后遇到同样的情况会不会再犯。

要求：
- prompt：考题里对远黛说的话。尽量用用户当时的原话；原话要靠前面的聊天才看得懂的，补成一句自己就能看懂的话。
  不要在 prompt 里透露正确答案，也不要提醒她“注意”什么。
- memories：答这道题需要她记得的关于用户的事，从下面“她记得的”里原样抄；不需要就留空列表。
- checks：程序能自动判断的检查，只能用这几种：
  answer_contains（回答里必须有这些词，列表）、answer_contains_any（至少有其中一个，列表）、
  answer_not_contains（不能有这些词，列表）、answer_matches（符合其中一个正则，列表）、
  answer_not_matches（不能有符合这些正则的说法，列表；比 answer_not_contains 准，例如可以提到妹妹的生日、不能说成是用户的生日）、
  answer_max_chars（不超过多少字，数字）、
  answer_humanlike（true：说话像真人，没有 AI 腔——自称 AI 助手、客服腔、“根据记忆”、闲聊里用标题加粗表格列表、
  闲聊写成报告或写得太长；问题是“说话像 AI / 像客服 / 太官方 / 太长太正式”时用它，常和别的检查一起用）。
  正则是对去掉空白、星号、反引号并转成小写后的回答匹配的。
  检查要抓住这次犯的错：用这次的错误回答去判，至少一项不通过；用正确的回答去判，全部通过。
  只查关键的事实和要求，正确答案换个说法也要能通过；词尽量短（“杭州”而不是“现在住在杭州”）。
- reference：一个正确的回答（用来核对检查写得对不对）。
- title：十个字以内的题目名。
- reference 要像远黛平时那样说话：像一个真实的人在聊天，自然、口语，长短跟着用户走。
- 这次的问题程序判断不了（例如文件改得好不好、要看图），就只输出 {{"skip": "原因"}}。
- variant：同一道题的**同题异参**变体——改数字、人名、日期或顺序，考查的能力和题型一个字不变，
  自带 checks（只能从上面那几种里选）和 reference，用来防止她把“这道题”背下来而没学会这类情况。
  变体的检查要和原题同构：所有“正确答案必须包含什么”全部跟着换一套；reference 换个说法也要能全通过。
  没有可以换的（例如原题本来就没有数字、人名、日期可换，硬换就不像同一道题），就不要输出 variant 这个字段。

只输出一个 JSON 对象，不要输出其他文字：
{{"title": "...", "prompt": "...", "memories": [], "checks": [{{"answer_contains": ["..."]}}], "reference": "...",
  "variant": {{"title": "...", "prompt": "...", "checks": [{{"answer_contains": ["..."]}}], "reference": "..."}}}}

## 这次的对话
用户：{user}
远黛（没做好的回答）：{answer}

## {problem_head}
问题：{problem}
{evidence_line}

## 她记得的关于用户的事
{memories}"""


LESSON_PROMPT = """你在教远黛。远黛平时用的模型在下面这道题上做不对——这道题是她从一次真实的失误里自己出的
（用户当时指出了问题）。请总结一条“做事方法”，让她以后遇到**同一类**情况能做对。

要求：
- 一句话（{max_chars} 字以内），写清楚“什么情况下 → 怎么做”。
- 要通用：写方法和习惯，**不要写这道题的答案、人名、数字和具体的词**（程序会拒绝，而且以后换个说法就没用了）。
- 针对她错的根本原因；不要迎合检查的字面形式，不要让她因此变得啰嗦或过分保守。
- 不要和她已经学到的重复；已经有类似的一条却没起作用，就写得更具体、更容易照做。
- 她已经学到的方法也可能是错的（学歪了、太绝对、和别的冲突）。如果是某条旧方法把她带偏了，把它的编号写进 drop，
  在 lesson 里写一条正确的替换它。drop 最多从下面“可能带偏她的”编号中选一个；没有就留空。
只输出一个 JSON 对象，不要输出其他文字：
{{"lesson": "……", "why": "她错在哪（一句话，给用户看）", "drop": []}}

## 题目（用户对她说的话）
{prompt}

## 答这道题时她记得的关于用户的事
{memories}

## 她的回答（没通过）
{answer}

## 没通过的检查
{failed}

## 做对的回答（{example_from}）
{example}

## 她已经学到的做事方法
{lessons}

## 其中可能带偏她的
{suspects}
{retry}"""


SKILL_PROMPT = """你在教远黛。远黛平时用的模型在下面这道题上做不对——这道题是她从一次真实的失误里自己出的
（用户当时指出了问题）。试过总结成一句话的做事方法，没用上。请把**这一类**任务的做法写成一个技能（Agent Skills 格式），
她以后遇到这类任务会先读它再做。

要求：
- name：小写英文、数字、连字符，例如 gift-planning。她自己写过的同名技能会被更新成新版本；不能和用户装的、自带的重名。
- description：一句话说明“做什么、什么时候用”（她靠这句话判断要不要读这个技能），300 字以内。
- instructions：Markdown，{max_chars} 字以内：具体步骤、容易出错的地方、一个简短的例子，最后一节“## 验收标准”列出做完要满足的条件。
- 要通用：写这类任务的做法，**不要写这道题的答案、人名、数字和具体的词**（程序会拒绝）。
- 不要让她变得啰嗦或过分保守。这类事根本写不成固定做法的，只输出 {{"skip": "原因"}}。
- 下面“其她最近没做对的题”是候选同类：确实同类的，把标题列进 related（最多 {max_related} 个，没有就 []），技能步骤要覆盖**这一类**；列进 related 的题，程序会带着新技能另外做一遍，结果给用户看。
只输出一个 JSON 对象，不要输出其他文字：
{{"name": "...", "description": "...", "instructions": "...", "why": "她错在哪（一句话，给用户看）", "related": []}}

## 题目（用户对她说的话）
{prompt}

## 答这道题时她记得的关于用户的事
{memories}

## 她的回答（没通过）
{answer}

## 没通过的检查
{failed}

## 做对的回答（{example_from}）
{example}

## 试过、没用上的方法
{tried}
原因：{last}

## 其她最近没做对的题（{n} 道，候选同类——你自己判断哪些真同类）
{sibling_list}

## 她自己写过的技能
{mine}

## 用户装的和自带的技能（不能重名）
{others}"""


def _sibling_text(siblings: list[dict]) -> str:
    """给老师看的候选同类题：标题 + 题目（压成一行，截断）。"""
    if not siblings:
        return "（没有）"
    lines = []
    for c in siblings:
        t = c.get("task") or {}
        title = str(t.get("title") or "").strip() or "没标题"
        prompt = " ".join(str(t.get("prompt") or "").split())[:160]
        lines.append(f"- {title}：{prompt}")
    return "\n".join(lines)


def _draft_folder(root: Path, draft: dict) -> Path:
    """技能草稿：先放在临时文件夹里验证，验证过了才真正保存。"""
    import yaml
    folder = root / draft["name"]
    folder.mkdir(parents=True, exist_ok=True)
    head = yaml.safe_dump({"name": draft["name"], "description": draft["description"],
                           "metadata": {"created-by": "yuandai", "version": "draft"}}, allow_unicode=True, sort_keys=False)
    (folder / "SKILL.md").write_text(f"---\n{head}---\n\n{draft['instructions']}\n", encoding="utf-8")
    return folder


def _now_day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def signal_of(turn: dict) -> str:
    """一轮对话程序直接知道的结果（用户有没有指出做错，要等 feedback）。"""
    from .agent import MODEL_ERROR_PREFIX
    status = str(turn.get("status") or "")
    if (turn.get("error") or "").startswith(MODEL_ERROR_PREFIX):
        return MODEL_ERROR
    if status in ("failed", "timed_out"):
        return FAILED
    if status in ("stopped", "paused"):
        return STOPPED_
    if status == "partial" or turn.get("verdict") == "fail":
        return UNFINISHED
    return OK if status == "completed" and turn.get("verdict") == "pass" else UNVERIFIED


def _recorded_signal(row: dict) -> str:
    """旧版 ok 包括未检查和检查超时。只重算汇总，保留原记录与迟到的纠正。"""
    sig = row.get("signal")
    if sig == OK:
        return signal_of(row)
    return sig if sig in SIGNAL_TEXT else UNVERIFIED


def _bigrams(text: str) -> set[str]:
    t = normalize(text)
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def similar(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


class Evolver:
    def __init__(self, data_dir: Path, llm_getter: Callable[[], Any], memory_getter: Callable[[], Any] | None = None,
                 trace_getter: Callable[[str], list[dict]] | None = None,
                 regression_pool: Callable[[], list[dict]] | None = None):
        """trace_getter(任务编号) → 任务记录的事件（tasks.TaskStore.events）：从走过的弯路里学要看工具调用的经过。
        regression_pool() → 人写的留出题（evals 任务格式），自己的题不够验证时补上（held_out_tasks）。"""
        self.root = Path(data_dir) / "evolve"
        self.regression_pool = regression_pool
        self.llm_getter = llm_getter
        self.memory_getter = memory_getter
        self.trace_getter = trace_getter
        self._lock = threading.RLock()
        self.rate: tuple[int, int, int] | None = None   # 进化频率档（None = normal 常量）
        self.rate_level = ""
        self.running = False
        self.progress = ""

    # ---------- 文件 ----------
    @property
    def outcomes_path(self) -> Path:
        return self.root / "outcomes.jsonl"

    @property
    def cases_path(self) -> Path:
        return self.root / "cases.jsonl"

    @property
    def state_path(self) -> Path:
        return self.root / "state.json"

    def _read_jsonl(self, path: Path) -> list[dict]:
        out = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(rec, dict):
                        out.append(rec)
        except OSError:
            pass
        return out

    def _append(self, path: Path, rec: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _write_jsonl(self, path: Path, recs: list[dict]) -> None:
        # 评估页轮询时，Windows 读者可能短暂占用文件。只重试替换，不重做评估。
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs)
        _atomic_write(path, lambda f: f.write(text))

    def _state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_state(self, st: dict) -> None:
        _atomic_write(self.state_path, lambda f: json.dump(st, f, ensure_ascii=False, indent=1))

    # ---------- 1. 真实成绩 ----------
    def observe(self, turns: list[dict], feedback: list[dict]) -> list[dict]:
        """自动整理每整理完一批调用：这批每一轮记一条成绩；用户指出做错的那一轮改记 corrected（可能是上一批的最后一轮），
        并排进“要出题”的队列。返回这次记下的成绩。"""
        with self._lock:
            bad = {id(f["turn"]): f for f in feedback or [] if isinstance(f, dict) and isinstance(f.get("turn"), dict)}
            recorded = []
            seen = {(o.get("t"), o.get("user")) for o in self._read_jsonl(self.outcomes_path)[-200:]}
            # 被指出做错的、但属于上一批（已经记过“做好了”）的那一轮：补记一条 corrected，算成绩时以后来的为准
            rows = list(turns) + [f["turn"] for f in feedback or [] if isinstance(f, dict)
                                  and isinstance(f.get("turn"), dict) and all(f["turn"] is not t for t in turns)]
            st = self._state()
            pending = st.get("pending") or []
            for t in rows:
                fb = bad.get(id(t))
                sig = CORRECTED if fb else signal_of(t)
                key = (t.get("t"), str(t.get("user") or "")[:200])
                if not fb and key in seen:
                    continue
                rec = {"t": t.get("t") or time.time(), "task_id": t.get("task_id", ""), "signal": sig,
                       "status": t.get("status", ""), "verdict": t.get("verdict", ""), "model": t.get("model", ""),
                       # 这一轮带没带工具：按模型分“纯聊天 / 带工具的活”（进化④推荐的“哪几类任务”）
                       "tools": int(t.get("tool_calls") or 0),
                       # 这件事几档（grade：要紧 / 复杂 / 一般 / 简单）——按任务定的，同档比才公平
                       "grade": str(t.get("grade") or ""),
                       "user": str(t.get("user") or "")[:200], "answer": str(t.get("assistant") or "")[:300],
                       "lessons": [str(x) for x in t.get("lessons") or []][:10],
                       "skills": [str(x) for x in t.get("skills") or []][:10]}
                events = self._trace(rec["task_id"]) if int(t.get("tool_calls") or 0) else []
                slips = detours.stumbles(events)
                worked = detours.succeeded(events)
                if worked:
                    rec["used_ok"] = worked[:30]          # 检验没走通时猜的经验：后来用这个工具成功了没有
                stuck = detours.unsolved(events) if slips and sig != MODEL_ERROR and not fb else []
                if stuck:
                    # 一直没弄成：也总结一条（猜的，带 guess，实践里再检验）
                    st.setdefault("detours", []).append({
                        "t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:500],
                        "tools": stuck, "trace": detours.trace_text(events), "stuck": True,
                        "errors": [{"tool": x["tool"], "err": x["err"][:160]} for x in slips if x["tool"] in stuck][:5]})
                if slips:
                    rec["stumbles"] = [{"tool": x["tool"], "err": x["err"][:160]} for x in slips[:10]]
                    fixed = detours.recovered(events)
                    if fixed and sig == OK:
                        # 做成了，但中间走了弯路：等这批整理完总结一条经验（learn_detours）
                        st.setdefault("detours", []).append({
                            "t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:500],
                            "tools": fixed, "trace": detours.trace_text(events),
                            "errors": [x for x in rec["stumbles"] if x["tool"] in fixed][:5]})
                        # 同样的轮次也排一道“下次一次做对”的题（进化缺口②-1，12-07）：正确答案是这次最终做对的
                        # 做法（trace 原样附上），程序照旧把关（check_case：这次的回答必须过不了检查）——不是模型编的。
                        # 一天出几道的上限不变：信号多了是排队变长，不是放水。
                        st.setdefault("candidates", []).append({
                            "t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:1500],
                            "answer": str(t.get("assistant") or "")[:1500], "attempts": 0,
                            "lessons": rec["lessons"], "skills": rec["skills"], "source": "self",
                            "kind": "detour",
                            "evidence": "（她自己回看时发现的，用户没说什么）",
                            "problem": f"上次这个任务做成了，但中间走了弯路（{'、'.join(fixed)} 出错重试才成功）：下次遇到要一次做对",
                            "trace": detours.trace_text(events)})
                ai = tells(str(t.get("assistant") or ""), str(t.get("user") or ""), tool_calls=int(t.get("tool_calls") or 0))
                if ai and sig != MODEL_ERROR:
                    rec["tells"] = ai
                if not fb and ai and sig in (OK, UNFINISHED, UNVERIFIED):
                    # 用户没说什么，但程序看得出说话有 AI 腔：每天复盘时她自己拿来出题、练习（只挑程序有把握的毛病，
                    # 不拿“检查员说没做完”这种来出题——那样正确答案只能靠模型编，容易教错）
                    st.setdefault("candidates", []).append({
                        "t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:1500],
                        "answer": str(t.get("assistant") or "")[:1500], "attempts": 0, "lessons": rec["lessons"],
                        "skills": rec["skills"], "source": "self", "evidence": "（她自己回看时发现的，用户没说什么）",
                        "problem": "说话有 AI 腔：" + "、".join(ai)})
                # 新日志只按回答时已核实的上限，不能从当前长期偏好反推当时要求。旧日志兼容原口径。
                eligible = (t.get('limit_source', 'legacy') in ('legacy', 'default', 'current')
                            and t.get('limit_reviewable', True) is True)
                limit = int(t.get('limit') or 0) if eligible else 0
                said = len(str(t.get('assistant') or '').strip())
                if limit and sig not in (FAILED, STOPPED_, MODEL_ERROR) and said > limit * OVER_LIMIT:
                    rec["over_limit"] = [said, limit]
                    if not fb and sig in (OK, UNFINISHED, UNVERIFIED) and not int(t.get("tool_calls") or 0):
                        # 他要过“简短”（后台的模型换成了字数），这次却写长了：他不一定每次都说，她自己回看时能发现，
                        # 每天复盘时出题练（题里带着那条要求，检查用 answer_max_chars）
                        st.setdefault("candidates", []).append({
                            "t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:1500],
                            "answer": str(t.get("assistant") or "")[:1500], "attempts": 0, "lessons": rec["lessons"],
                            "skills": rec["skills"], "source": "self", "evidence": "（她自己回看时发现的，用户没说什么）",
                            "problem": f"没做到他对回答长短的要求：要 {limit} 字以内，这次写了 {said} 字"})
                if fb:
                    rec.update(problem=fb["problem"], evidence=fb["evidence"])
                    pending.append({"t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:1500],
                                    "answer": str(t.get("assistant") or "")[:1500], "problem": fb["problem"],
                                    "evidence": fb["evidence"], "attempts": 0, "lessons": rec["lessons"],
                                    "skills": rec["skills"]})
                self._append(self.outcomes_path, rec)
                recorded.append(rec)
            st["pending"] = pending[-50:]
            st["candidates"] = (st.get("candidates") or [])[-MAX_CANDIDATES:]
            st["detours"] = (st.get("detours") or [])[-detours.MAX_CANDIDATES:]
            self._save_state(st)
            return recorded

    def _trace(self, task_id: str) -> list[dict]:
        if not task_id or self.trace_getter is None:
            return []
        try:
            return list(self.trace_getter(task_id) or [])
        except Exception:  # noqa: BLE001 — 任务记录读不了：这一轮就不看弯路
            return []

    # ---------- 6. 从走过的弯路里学（detours.py） ----------
    def learn_detours(self, notify: Callable[[str], None] | None = None, now: float | None = None) -> list[dict]:
        """先检验学过的工具经验有没有用（同样的错又出现就改掉），再把新走的弯路总结成经验。返回这次的改动。"""
        now = now or time.time()
        mem = self.memory_getter() if self.memory_getter is not None else None
        if mem is None:
            return []
        out: list[dict] = []

        def tell(change: dict) -> None:
            out.append(change)
            if notify and change.get("notice"):
                try:
                    notify(change["notice"])
                except Exception:  # noqa: BLE001
                    pass

        with self._lock:
            for change in self._recheck_detours(mem, now):
                tell(change)
            st = self._state()
            queue = st.get("detours") or []
            st["detours"] = []
            self._save_state(st)
        today = sum(1 for c in self.changes() if c.get("kind") == "detour" and not c.get("confirmed") and _now_day(float(c.get("at") or 0)) == _now_day(now))
        tried = 0
        for item in reversed(queue):          # 新的先
            if today >= detours.PER_DAY or tried >= detours.PER_RUN:
                break
            tried += 1
            try:
                change = self._learn_detour(mem, item, now)
            except Exception:  # noqa: BLE001 — 模型出错：这次弯路就算了（下次再走弯路还会再学）
                change = None
            if change:
                today += 1
                tell(change)
        return out

    def _learn_detour(self, mem, item: dict, now: float) -> dict | None:
        from .memory import Memory
        from .memory_keeper import _parse_json
        all_mem = mem.list_all()
        lessons = [m for m in all_mem if m.kind == LESSON and detours.tool_of(m) in item["tools"]]
        existing = "\n".join(f"- {detours.tool_of(m)}：{m.content}" + ("" if m.status == ACTIVE else "（以前学过、后来发现没用，改掉了）")
                             for m in lessons[-20:]) or "（没有）"
        llm = self.llm_getter()
        guess = bool(item.get("stuck"))
        prompt = (detours.PROMPT_STUCK if guess else detours.PROMPT).format(user=item["user"], trace=item["trace"],
                                                                             existing=existing)
        resp = as_purpose("从弯路里学", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json((resp or {}).get("content") or "")
        tool, note = str(data.get("tool") or "").strip(), " ".join(str(data.get("note") or "").split())
        if not note or tool not in item["tools"] or len(note) > detours.NOTE_MAX_CHARS or looks_secret(note):
            return None
        if any(similar(note, m.content) >= 0.6 for m in lessons):
            return None
        err = next((x["err"] for x in item.get("errors") or [] if x["tool"] == tool), "")
        tags = [detours.TOOL_TAG + tool] + ([detours.GUESS_TAG] if guess else [])
        m = Memory(content=note, kind=LESSON, source="agent_inferred", via="evolve", tags=tags,
                   evidence=("（没弄成时猜的）" if guess else "") + f"用 {tool} 时出错：{' '.join(err.split())[:150]}",
                   created_at=now)
        saved = mem.add_checked(m)
        if saved is None:
            return None
        # 每个工具最多带几条：多了换掉最旧的
        mine = sorted((x for x in mem.list_all() if x.kind == LESSON and x.status == ACTIVE and detours.tool_of(x) == tool),
                      key=lambda x: x.created_at)
        dropped = []
        for old in mine[:-detours.TOOL_NOTES_MAX]:
            mem.negate(old.id, "她自己换掉的：这个工具的经验多了，留下新的")
            dropped.append((old.id, old.content))
        notice = (f"刚才 {tool} 一直没弄成，我猜下次该这样：{_short(note, 40)}，下回试试看灵不灵" if guess
                  else f"刚才做事时在 {tool} 上走了点弯路，记下了：{_short(note, 40)}")
        return self._log_change("detour", None, memory_id=saved.id, content=note, tool=tool, err=err[:300], at=now,
                                why=f"用 {tool} 时出错：{' '.join(err.split())[:80]}", case_title=_short(item["user"], 30),
                                dropped=dropped, checked=0, guess=guess, notice=notice)

    def _recheck_detours(self, mem, now: float) -> list[dict]:
        """学到的工具经验，学到以后同样的错（同一个工具、错误信息很像）又出现了 RECUR_LIMIT 次：没帮上，改掉。"""
        active = {m.id for m in mem.list_all() if m.kind == LESSON and m.status == ACTIVE}
        learned = [c for c in self.changes() if c.get("kind") == "detour" and c.get("memory_id") in active
                   and not c.get("undone") and c.get("err")]
        if not learned:
            return []
        outcomes = [o for o in self._read_jsonl(self.outcomes_path)[-500:] if o.get("stumbles")]
        later = [o for o in self._read_jsonl(self.outcomes_path)[-500:] if o.get("used_ok")]
        out = []
        for c in learned:
            times = sum(1 for o in outcomes if float(o.get("t") or 0) > float(c["at"])
                        and any(x.get("tool") == c["tool"] and similar(x.get("err", ""), c["err"][:160]) >= detours.SAME_ERROR
                                for x in o["stumbles"]))
            if c.get("guess") and times < detours.GUESS_RECUR_LIMIT:
                # 没弄成时猜的：后来用这个工具成功了、同样的错没再出 → 转正（换成不带 guess 的一条，原来的保留在记忆里）
                if any(float(o.get("t") or 0) > float(c["at"]) and c["tool"] in o["used_ok"] for o in later):
                    out.append(self._confirm_guess(mem, c, now))
                continue
            if times < (detours.GUESS_RECUR_LIMIT if c.get("guess") else detours.RECUR_LIMIT):
                continue
            why = f"学到以后，用 {c['tool']} 时同样的错又出了 {times} 次"
            mem.negate(c["memory_id"], "她自己在实践中发现这条没帮上：" + why)
            out.append(self._log_change("retire", None, why=why, dropped=[(c["memory_id"], c["content"])], checked=0,
                                        tool=c["tool"], err=c.get("err", "")[:300],
                                        notice=f"我发现以前摸索出的“{_short(c['content'])}”没帮上，改掉了，下次再好好想想"))
        return out

    def _confirm_guess(self, mem, c: dict, now: float) -> dict:
        from .memory import Memory
        old = mem.get(c["memory_id"])
        mem.negate(c["memory_id"], "她自己在实践中验证过了，换成转正的那一条")
        m = Memory(content=c["content"], kind=LESSON, source="agent_inferred", via="evolve",
                   tags=[detours.TOOL_TAG + c["tool"]], replaces=c["memory_id"], created_at=now,
                   evidence="实践验证过：后来用这个工具成功了，同样的错没再出。" + (old.evidence if old else ""))
        mem.add(m)
        return self._log_change("detour", None, memory_id=m.id, content=c["content"], tool=c["tool"], err=c.get("err", ""),
                                at=now, why=f"上次没弄成时猜的，后来用 {c['tool']} 成功了", checked=0, confirmed=True,
                                dropped=[(c["memory_id"], c["content"])],
                                notice=f"上次猜的“{_short(c['content'])}”管用了，记牢了")

    def set_rate(self, level: str) -> None:
        """进化频率（fast / normal / slow / off）：12-08 他定，前期快、后期自己调低。"""
        lvl = str(level or "").strip()
        if lvl not in RATES:
            lvl = "normal"
        self.rate_level = lvl
        self.rate = RATES[lvl]

    def cap(self, kind: str) -> int:
        """这一档下某类每天最多几个（cases 出题 / study 练习 / trial 试用）。"""
        if self.rate is None:
            return {"cases": MAX_PER_DAY, "study": MAX_STUDY_PER_DAY, "trial": TRIAL_MAX_PER_DAY}[kind]
        return self.rate[{"cases": 0, "study": 1, "trial": 2}[kind]]

    def scorecard(self, days: int = 7, now: float | None = None) -> dict:
        """最近 days 天的真实成绩。同一轮先记了“做好了”、后来又被指出做错的，以后来的为准。"""
        now = now or time.time()
        latest: dict[tuple, dict] = {}
        for o in self._read_jsonl(self.outcomes_path):
            if now - float(o.get("t") or 0) <= days * 86400:
                latest[(o.get("t"), o.get("user"))] = o
        counts = {k: 0 for k in SIGNAL_TEXT}
        # 12-08 他定（四层验证）：检查员也是 AI，它的“没对上”不冒充成绩——单独算“存疑”，
        # 不进“没做完”、不进 rate 分子，但还留在分母里（做没做成不因为它改写）
        doubt = 0
        ai = 0
        for o in latest.values():
            sig = _recorded_signal(o)
            if sig == UNFINISHED and o.get("verdict") == "fail" and str(o.get("status") or "") == "completed":
                doubt += 1
            else:
                counts[sig] += 1
            ai += int(bool(o.get("tells")) and o.get("signal") != MODEL_ERROR)
        # 闲聊通常没有验收结论，但仍可检查表达是否自然。
        spoken = len(latest) - counts[MODEL_ERROR]
        valid = spoken - counts[UNVERIFIED]
        return {"days": days, "total": sum(counts.values()) + doubt, "valid": valid, "counts": counts,
                "doubt": doubt,
                "rate": round(counts[OK] / valid, 3) if valid else None,
                # 说话像真人：没有程序看得出的 AI 腔的比例（humanlike.py）
                "ai_tells": ai, "humanlike": round(1 - ai / spoken, 3) if spoken else None}

    def model_stats(self, days: int = 30, now: float | None = None) -> dict:
        """按模型看成绩（进化④，12-08）：
        real —— 最近 N 天真实对话，按“答话的模型”分开：做好几成、AI 腔，纯聊天 / 带工具的活分开；
        study —— 她自己的题，按“平时用的模型”分开：练过几道、直接做对几道（st.studied 最近 50 条）。
        数据每条本来就记了，只是从来没汇总过（docs/EVOLVE_ROADMAP ④ 验收第 1 条）。"""
        from .router.grade import WORD      # 要紧 / 复杂 / 一般 / 简单（按任务定的档）
        now = now or time.time()
        latest: dict[tuple, dict] = {}
        for o in self._read_jsonl(self.outcomes_path):
            if now - float(o.get("t") or 0) <= days * 86400:
                latest[(o.get("t"), o.get("user"))] = o
        rows: dict[str, dict] = {}
        for o in latest.values():
            sig = _recorded_signal(o)
            if sig in (MODEL_ERROR, UNVERIFIED):
                continue
            m = str(o.get("model") or "")
            r = rows.setdefault(m, {"model": m, "n": 0, "ok": 0, "corrected": 0, "unfinished": 0, "ai": 0,
                                    "chat_n": 0, "chat_ok": 0, "tools_n": 0, "tools_ok": 0, "grades": {},
                                    "last_at": 0.0})
            r["n"] += 1
            r["ok"] += int(sig == OK)
            r["corrected"] += int(sig == CORRECTED)
            r["unfinished"] += int(sig in (UNFINISHED, FAILED, STOPPED_))
            r["ai"] += int(bool(o.get("tells")))
            r["last_at"] = max(r["last_at"], float(o.get("t") or 0))
            if "tools" in o:                       # 旧记录没这个字段：只进总数，不进分类
                k = "tools" if int(o.get("tools") or 0) > 0 else "chat"
                r[f"{k}_n"] += 1
                r[f"{k}_ok"] += int(sig == OK)
            g = str(o.get("grade") or "")
            if g:                                  # 档（旧记录没有就只进总数）
                cell = r["grades"].setdefault(WORD.get(g, g), {"n": 0, "ok": 0})
                cell["n"] += 1
                cell["ok"] += int(sig == OK)
        real = []
        for r in rows.values():
            n = r["n"]
            real.append({"model": r["model"], "n": n, "rate": round(r["ok"] / n, 3) if n else None,
                         "corrected": r["corrected"], "unfinished": r["unfinished"],
                         "humanlike": round(1 - r["ai"] / n, 3) if n else None,
                         "chat_n": r["chat_n"],
                         "chat_rate": round(r["chat_ok"] / r["chat_n"], 3) if r["chat_n"] else None,
                         "tools_n": r["tools_n"],
                         "tools_rate": round(r["tools_ok"] / r["tools_n"], 3) if r["tools_n"] else None,
                         "grades": {w: {"n": c["n"], "rate": round(c["ok"] / c["n"], 3) if c["n"] else None}
                                    for w, c in r["grades"].items()},
                         "last_at": r["last_at"]})
        real.sort(key=lambda x: -x["n"])
        st = self._state()
        study: dict[str, dict] = {}
        for s in st.get("studied") or []:
            if now - float(s.get("at") or 0) > days * 86400:
                continue
            m = str(s.get("model") or "")
            r = study.setdefault(m, {"model": m, "n": 0, "passed": 0})
            r["n"] += 1
            r["passed"] += int(s.get("result") == "already")   # 直接做对 = 平时模型自己会了
        rows_s = sorted(study.values(), key=lambda x: -x["n"])
        for r in rows_s:
            r["rate"] = round(r["passed"] / r["n"], 3) if r["n"] else None
        return {"real": real, "study": rows_s}

    # ---------- 2. 自己出的题 ----------
    def cases(self, active_only: bool = True) -> list[dict]:
        cs = self._read_jsonl(self.cases_path)
        return [c for c in cs if c.get("status") == ACTIVE] if active_only else cs

    def make_cases(self, now: float | None = None) -> list[dict]:
        """把排队的“被指出做错”的那几次变成题。返回这次出好的题。模型出错的下次再试（最多 MAX_ATTEMPTS 次）。"""
        if not self._lock.acquire(blocking=False):
            return []
        self.running = True
        try:
            now = now or time.time()
            pending = list(self._state().get("pending") or [])
            made, keep, skipped, errors = [], [], [], []
            made_today = sum(1 for c in self.cases(active_only=False)
                             if _now_day(float(c.get("created") or 0)) == _now_day(now))
            for item in pending:
                if made_today >= self.cap("cases"):
                    keep.append(item)        # 今天出够了：明天再出
                    continue
                try:
                    case, why = self._make_one(item, now)
                except Exception as e:  # noqa: BLE001 — 模型出错：留着下次再试
                    item["attempts"] = int(item.get("attempts") or 0) + 1
                    errors.append(_explain(e))
                    if item["attempts"] < MAX_ATTEMPTS:
                        keep.append(item)
                    else:
                        skipped.append(_skip(item, "试了几次都没出成：" + errors[-1]))
                    continue
                if case is None:
                    skipped.append(_skip(item, why))
                    continue
                self._append(self.cases_path, case)
                made.append(case)
                made_today += 1
                now += 0.001                 # 同一次出好几道题时编号不重复
            st = self._state()
            st.update(pending=keep, last_run=time.time(), last_error=errors[-1] if errors else "",
                      skipped=((st.get("skipped") or []) + skipped)[-30:])
            self._save_state(st)
            return made
        finally:
            self.running = False
            self._lock.release()

    def _memories_text(self) -> str:
        try:
            mems = self.memory_getter().list_all() if self.memory_getter else []
        except Exception:  # noqa: BLE001
            mems = []
        facts = [m for m in mems if m.status == ACTIVE and m.kind not in NOT_ABOUT_HIM][-60:]
        return "\n".join(f"- {m.content}" for m in facts) or "（没有）"

    def _make_one(self, item: dict, now: float) -> tuple[dict | None, str]:
        from .memory_keeper import _parse_json
        mine = item.get("source") == "self"
        if mine:
            # 自己发现的：有 trace（做成了但走了弯路的那种）就附上上次最终做对的做法，出题员照着写正确回答
            evidence_line = (f"上次是怎么最终做成的（把正确的做法写进 reference / checks，要程序核得动）：{item['trace']}"
                             if item.get("trace") else "")
        else:
            evidence_line = f"用户的原话：{item['evidence']}"
        prompt = CASE_PROMPT.format(
            who="是她自己回看时发现的（用户没说什么）" if mine else "用户指出了问题",
            user=item["user"], answer=item["answer"] or "（没有回答）", problem=item["problem"],
            problem_head="她自己发现的问题" if mine else "用户指出的问题",
            evidence_line=evidence_line, memories=self._memories_text())
        llm = self.llm_getter()
        resp = as_purpose("自己出题", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")
        if data.get("skip"):
            return None, "这次的问题程序判断不了：" + str(data["skip"])[:150]
        return check_case(data, item, self.cases(), now)

    # ---------- 用自己的题考一遍 ----------
    def suite(self) -> dict:
        tasks = []
        for c in self.cases():
            tasks.append(c["task"])
            if c.get("variant"):
                tasks.append(c["variant"])          # 变体一起考：防“记住了这道题”；记录分开记，不碰 last_passed
        h = hashlib.sha256(json.dumps(tasks, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:8]
        return {"version": f"own-{len(tasks)}-{h}", "tasks": tasks, "path": str(self.cases_path)}

    def record_run(self, report: dict) -> None:
        """一次“用自己的题考一遍”的结果记到每道题上：考过几次、过了几次、最近一次过没过。
        变体分开记（variant_runs/passes/variant_last_passed），不影响 last_passed 和回归验证。"""
        res = {r["id"]: r for r in report.get("results") or [] if not r.get("model_error")}
        if not res:
            return
        with self._lock:
            cs = self.cases(active_only=False)
            for c in cs:
                r = res.get(c["task"]["id"])
                if r is not None:
                    c["runs"] = int(c.get("runs") or 0) + 1
                    c["passes"] = int(c.get("passes") or 0) + int(bool(r["passed"]))
                    c["last_passed"] = bool(r["passed"])
                    c["last_run"] = report.get("started") or time.time()
                v = (c.get("variant") or {}).get("id") if c.get("variant") else None
                r = res.get(v) if v else None
                if r is not None:
                    c["variant_runs"] = int(c.get("variant_runs") or 0) + 1
                    c["variant_passes"] = int(c.get("variant_passes") or 0) + int(bool(r["passed"]))
                    c["variant_last_passed"] = bool(r["passed"])
                    c["variant_last_run"] = report.get("started") or time.time()
            self._write_jsonl(self.cases_path, cs)

    # ---------- 3. 自己练习：强的教弱的 ----------
    @property
    def changes_path(self) -> Path:
        return self.root / "changes.jsonl"

    def changes(self) -> list[dict]:
        return self._read_jsonl(self.changes_path)

    def to_study(self, now: float | None = None) -> list[dict]:
        """该练的题：还没学会、也不是本来就会的；没学会的隔 STUDY_AGAIN_AFTER 再练，最多 MAX_STUDY_TRIES 轮。"""
        now = now or time.time()
        out = []
        for c in self.cases():
            s = c.get("study") or {}
            if _passing(c):
                continue                       # 现在会做（学会了 / 本来就会 / 最近一次考过了）
            if s.get("result") == "not_learned":
                if int(s.get("tries") or 0) >= MAX_STUDY_TRIES or now - float(s.get("at") or 0) < STUDY_AGAIN_AFTER:
                    continue
            out.append(c)
        return out

    def studied_today(self, now: float | None = None) -> int:
        day = _now_day(now or time.time())
        return sum(1 for x in self._state().get("studied") or [] if _now_day(float(x.get("at") or 0)) == day)

    def study(self, runner: Callable[[dict, list[str]], dict], teacher_llm: Any,
              lessons_getter: Callable[[], list[tuple[str, str]]], adopt: Callable[[str, str], str],
              strong_runner: Callable[[dict, list[str]], dict] | None = None, teacher_label: str = "",
              should_stop: Callable[[], bool] | None = None, notify: Callable[[str], None] | None = None,
              retire: Callable[[str, str], Any] | None = None,
              skills_getter: Callable[[], list[dict]] | None = None,
              save_skill: Callable[[str, str, str], str] | None = None,
              disable_skill: Callable[[str, str], Any] | None = None,
              now: float | None = None, limit: int | None = None) -> list[dict]:
        """练她自己的题。返回这次改了什么（changes 记录：学会一条 / 改掉一条 / 换成更好的一条）。

        runner(task, lessons, skill_dirs) / strong_runner(...)：用平时的模型 / 强模型做一道题（evals.run_task 的结果），
        lessons 是方法的原文列表，skill_dirs 是要带上的技能文件夹；lessons_getter() → 她现在学到的方法 [(记忆编号, 原文)]；
        skills_getter() → 她现在能用的技能 [{name, path, mine（她自己写的）}]；save_skill(name, description, instructions)
        → 保存她写的技能（返回技能名，失败返回空）；disable_skill(name, 原因)：停用她自己写的、带偏了的技能；
        teacher_llm：写方法的模型（有强模型就是强模型）；adopt(lesson, evidence) → 记进记忆后的编号（失败返回空字符串）；
        retire(记忆编号, 原因)：改掉一条学错的（在记忆里否定，原文保留）；should_stop：用户开始说话了就停；
        notify(一句话)：告诉用户。"""
        if not self._lock.acquire(blocking=False):
            return []
        stop = should_stop or (lambda: False)
        self.running = True
        changed: list[dict] = []
        # 每道题练成什么样（云端 evolve.studied 带上：12-06 查到 14 次里 13 次“0 条”，却看不出是本来就会、没学成还是中途停了）
        self.last_outcomes: list[dict] = []
        self.last_error = ""
        self._study_weak_model = ""
        try:
            now = now or time.time()
            room = self.cap("study") - self.studied_today(now)
            todo = self.to_study(now)[:max(0, min(room, limit if limit is not None else room))]
            for case in todo:
                if stop():
                    break
                self._set_progress(f"在练：{case['task']['title']}")
                try:
                    outcome = self._study_one(case, runner, strong_runner, teacher_llm, teacher_label,
                                              lessons_getter, adopt, retire, stop, skills_getter, save_skill,
                                              disable_skill)
                except _Abort as e:            # 模型连不上 / 你开始说话了：这道题不算练过，下次再来
                    self.last_error = str(e)[:200]
                    self.last_outcomes.append({"case": case["task"]["title"][:60], "result": "stopped", "note": self.last_error})
                    self._finish_study(error=str(e))
                    return changed
                except Exception as e:  # noqa: BLE001 — 一道题出错不影响别的
                    outcome = {"result": "error", "note": _explain(e)}
                outcome.setdefault("model", str(self._study_weak_model or ""))   # learned / not_learned 也带上
                self.last_outcomes.append({"case": case["task"]["title"][:60], "result": outcome.get("result", ""),
                                           "note": str(outcome.get("note") or "")[:160], "model": outcome.get("model", ""),
                                           "strong_passed": outcome.get("strong_passed")})
                self._record_study(case, outcome, now)
                if outcome.get("change"):
                    changed.append(outcome["change"])
                    if notify:
                        try:
                            notify(outcome["change"]["notice"])
                        except Exception:  # noqa: BLE001
                            pass
            self._finish_study()
            return changed
        finally:
            self.running = False
            self._set_progress("")
            self._lock.release()

    def _suspects(self, case: dict, current: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """这道题没做对，可能是哪几条学到的方法带偏的：出事那次放进了提示的；以及这道题上次做对以后才学的。"""
        ids = set(case.get("lessons_in_play") or [])
        since = float(case.get("last_run") or 0) if case.get("last_passed") else None
        if since is not None:
            ids |= {c.get("memory_id") for c in self.changes() if c.get("kind") in ("lesson", "revise")
                    and float(c.get("at") or 0) > since}
        return [x for x in current if x[0] in ids][:MAX_SUSPECTS]

    def _suspect_skills(self, case: dict, skills: list[dict]) -> list[dict]:
        """出事那次用过的、她自己写的技能（用户装的、项目自带的她不动）；以及这道题上次做对以后她才写的技能。"""
        names = set(case.get("skills_in_play") or [])
        since = float(case.get("last_run") or 0) if case.get("last_passed") else None
        if since is not None:
            names |= {c.get("skill") for c in self.changes() if c.get("kind") == "skill"
                      and float(c.get("at") or 0) > since}
        return [s for s in skills if s.get("mine") and s["name"] in names][:MAX_SUSPECTS]

    def _study_one(self, case, runner, strong_runner, teacher_llm, teacher_label, lessons_getter, adopt, retire,
                   stop, skills_getter, save_skill, disable_skill) -> dict:
        task = case["task"]
        cur_l, cur_s = list(lessons_getter()), list(skills_getter() if skills_getter else [])
        evidence = {}

        def insufficient(reason):
            checkup.mark(None, "evolve.compare", "failed", reason)
            raise _Abort(reason)

        def go(fn, t, ls, ss) -> dict:
            r = fn(deepcopy(t), [c for _, c in ls], [s["path"] for s in ss])
            if not isinstance(r, dict):
                insufficient("练习缺少程序判分")
            if r.get("model_error"):
                raise _Abort("模型没接上：" + str(r.get("error") or "")[:150])
            if stop() or r.get("status") == "stopped":
                raise _Abort("你开始和她说话了，先停下")
            # evals.grade 首项是任务正常结束，其后每个检查各一项。不能拿空报告、错题或失败当旧版输。
            checks = r.get("checks")
            if (not t.get("id") or r.get("id") != t["id"] or r.get("status") not in ANSWERED
                    or not t.get("checks") or not isinstance(checks, list) or len(checks) != 1 + len(t["checks"])
                    or not all(isinstance(c, dict) and isinstance(c.get("ok"), bool) for c in checks)
                    or not checks[0]["ok"] or r.get("passed") is not all(c["ok"] for c in checks)):
                insufficient("练习的程序判分不完整或与题目不符")
            return r

        weak = go(runner, task, cur_l, cur_s)
        self._study_weak_model = str(weak.get("model") or "")   # 这道题平时用的模型是谁（进化④按模型看通过率）
        if weak["passed"]:
            return {"result": "already", "note": "带着现在学到的方法，平时用的模型已经能做对",
                    "model": self._study_weak_model}

        # 同一轮只选一次题，多个候选共用本轮旧版成绩。不要把留出题题面、答案传给老师或账本。
        baseline = None
        compare_evidence = {}

        def compare(again, lessons, skills) -> tuple[dict, str]:
            nonlocal baseline
            nonlocal compare_evidence
            if baseline is None:
                baseline = []
                seen = {task["id"]}
                for kind, t in self._regression_tasks(case):
                    if t.get("id") in seen or t.get("prompt") == task.get("prompt"):
                        continue
                    seen.add(t.get("id"))
                    baseline.append((kind, t, go(runner, t, cur_l, cur_s)))
            if not baseline:
                checkup.mark(None, "evolve.compare", "skipped", "无独立回归题")
                compare_evidence = {"checked": 0, "checked_from": {"own": 0, "human": 0},
                                    "comparison": {"valid": 0, "inc": 0, "cand": 0, "regressed": 0}}
                return compare_evidence, "（没有能拿来验证的题，回归不能是 0 道）"
            pairs = [(weak, again)]
            broke = ""
            for kind, t, old in baseline:
                name = (t.get("title") or t["id"]) if kind == "own" else f"一道{HUMAN_TAG}"
                self._set_progress(f"在练：{task['title']}（验证“{name}”没变差）")
                new = go(runner, t, lessons, skills)
                pairs.append((old, new))
                if old["passed"] and not new["passed"]:
                    broke = broke or name
            if any(a.get("model") != b.get("model") for a, b in pairs):
                insufficient("同题两次使用的模型不同")
            scores = {"valid": len(pairs), "inc": sum(a["passed"] for a, _ in pairs),
                      "cand": sum(b["passed"] for _, b in pairs),
                      "regressed": sum(a["passed"] and not b["passed"] for a, b in pairs)}
            if broke or scores["cand"] <= scores["inc"]:
                checkup.mark(None, "evolve.compare", "skipped", "旧题退步或未胜出", **scores)
                compare_evidence = {"checked": len(baseline), "checked_from":
                                    {k: sum(kind == k for kind, _, _ in baseline) for k in ("own", "human")},
                                    "comparison": scores}
                return compare_evidence, broke or "未证明更好"
            checkup.mark(None, "evolve.compare", "used", **scores)
            sources = {k: sum(kind == k for kind, _, _ in baseline) for k in ("own", "human")}
            return {"checked": len(baseline), "checked_from": sources, "comparison": scores}, ""

        # 1) 同轮出现只能产生候选。一次只移除一项，否则不能归因到具体方法或技能。
        sus = [("l", x) for x in (self._suspects(case, cur_l) if retire is not None else [])] \
            + [("s", x) for x in (self._suspect_skills(case, cur_s) if disable_skill is not None else [])]
        for category, candidate in sus:
            self._set_progress(f"在练：{task['title']}（看看是不是以前学的带偏了）")
            dl = [candidate] if category == "l" else []
            ds = [candidate] if category == "s" else []
            keep_l, keep_s = [x for x in cur_l if x not in dl], [x for x in cur_s if x not in ds]
            removed = go(runner, task, keep_l, keep_s)
            if not removed["passed"]:
                continue
            evidence, broke = compare(removed, keep_l, keep_s)
            if broke:
                evidence = compare_evidence
                continue
            why = "它让她在“" + task["title"] + "”上做错了，拿掉以后做对了"
            for mid, _c in dl:
                retire(mid, "她自己在实践中发现这条不对：" + why)
            for s in ds:
                disable_skill(s["name"], why)
            first = _short(dl[0][1]) if dl else "技能 " + ds[0]["name"]
            change = self._log_change("retire", case, why=why, dropped=dl, dropped_skills=[s["name"] for s in ds],
                                      **evidence, notice=f"我发现以前学的“{first}”不对，改掉了")
            return {"result": "learned", "note": why, "change": change}

        # 2) 学一条新方法（可以顺带换掉带偏的旧方法）
        example, example_from, strong_ok = "", "", None
        if strong_runner is not None:
            self._set_progress(f"在练：{task['title']}（强模型示范）")
            strong = go(strong_runner, task, cur_l, cur_s)
            strong_ok = bool(strong["passed"])
            if strong_ok:
                example, example_from = strong["answer"], f"{teacher_label or '强模型'}做对的回答"
        if not example:
            example, example_from = case.get("reference") or "", "出题时核对过的正确回答"
        from .improve import leaks, task_specifics
        specifics = task_specifics({"tasks": [task]})
        suspects = [x for k, x in sus if k == "l"]
        tried: list[str] = []
        last_problem = ""
        teacher = teacher_label if strong_ok else "她自己（对照正确回答）"
        for _ in range(LESSON_TRIES):
            if stop():
                raise _Abort("你开始和她说话了，先停下")
            self._set_progress(f"在练：{task['title']}（总结方法）")
            lesson, why, drop_ids, problem = self._write_lesson(teacher_llm, case, weak, example, example_from,
                                                                cur_l, suspects, tried, last_problem, specifics,
                                                                leaks)
            if problem:
                last_problem = problem
                continue
            drop = [x for x in suspects if x[0] in drop_ids][:1]
            tried.append(lesson)
            self._set_progress(f"在练：{task['title']}（带着新方法再做一遍）")
            # 先只加新方法。若已足够，就没有理由移除任何旧方法。
            new = cur_l + [("new", lesson)]
            again = go(runner, task, new, cur_s)
            if again["passed"]:
                drop = []
            elif drop:
                new = [x for x in new if x not in drop]
                again = go(runner, task, new, cur_s)
            if not again["passed"]:
                last_problem = "带着这条方法再做还是没通过：" + _failed_text(again)
                continue
            evidence, broke = compare(again, new, cur_s)
            if broke:
                last_problem = f"这条方法让以前做对的“{broke}”变差了"
                evidence = compare_evidence
                continue
            mid = adopt(lesson, f"自己练习“{task['title']}”时学到的（那次的问题：{case.get('problem', '')}）")
            if not mid:
                return {"result": "not_learned", "note": "这条方法没能记进记忆（可能和否定过的重复）", "lesson": lesson}
            for old_id, _c in drop:
                retire(old_id, f"她自己在实践中发现这条不对，换成了：{lesson}")
            kind = "revise" if drop else "lesson"
            notice = (f"我练了“{task['title']}”那道题，学会了：{lesson}" if kind == "lesson" else
                      f"我发现以前学的“{_short(drop[0][1])}”不对，换成了：{lesson}")
            change = self._log_change(kind, case, why=why, content=lesson, memory_id=mid, dropped=drop,
                                      teacher=teacher, strong_passed=strong_ok, **evidence, notice=notice)
            return {"result": "learned", "note": why, "lesson": lesson, "change": change}

        # 3) 一句话的方法不够用：把这类任务的做法写成一个技能（步骤、注意事项、验收标准），同样要验证
        if save_skill is not None and not stop():
            self._set_progress(f"在练：{task['title']}（写成一个技能）")
            siblings = self._siblings_for_skill(case)
            draft, why, problem = self._write_skill(teacher_llm, case, weak, example, example_from, tried,
                                                    last_problem, specifics, leaks, cur_s, siblings)
            if problem:
                last_problem = problem
            else:
                tmp = Path(tempfile.mkdtemp(prefix="yuandai-skill-draft-"))
                try:
                    folder = _draft_folder(tmp, draft)
                    entry = {"name": draft["name"], "path": folder, "mine": True}
                    new_s = [s for s in cur_s if s["name"] != draft["name"]] + [entry]
                    self._set_progress(f"在练：{task['title']}（带着新技能再做一遍）")
                    again = go(runner, task, cur_l, new_s)
                    if not again["passed"]:
                        last_problem = "带着这个技能再做还是没通过：" + _failed_text(again)
                    else:
                        evidence, broke = compare(again, cur_l, new_s)
                        if broke:
                            last_problem = f"这个技能让以前做对的“{broke}”变差了"
                            evidence = compare_evidence
                        else:
                            covered = self._skill_smoke(siblings, draft, cur_l, new_s, runner, go)
                            name = save_skill(draft["name"], draft["description"], draft["instructions"])
                            if name:
                                notice = f"我练了“{task['title']}”那道题，把这类事的做法写成了技能 {name}：{draft['description']}"
                                if covered:
                                    notice += f"；顺带把 {len(covered)} 道同类题也做对了：{'、'.join(covered)}"
                                change = self._log_change(
                                    "skill", case, why=why, content=draft["description"], skill=name,
                                    teacher=teacher, strong_passed=strong_ok, **evidence,
                                    related=draft.get("related") or [], covered=covered, notice=notice)
                                return {"result": "learned", "note": why, "change": change}
                            last_problem = "技能没能保存（可能和别的技能重名）"
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
        return {"result": "not_learned", "note": last_problem or "没总结出有用的方法", "tried": tried,
                "strong_passed": strong_ok, **evidence}

    def _log_change(self, kind: str, case: dict | None, **fields) -> dict:
        with self._lock:
            return self._log_change_locked(kind, case, **fields)

    def _log_change_locked(self, kind: str, case: dict | None, **fields) -> dict:
        dropped = fields.pop("dropped", None) or []
        change = {"id": f"chg-{int(time.time() * 1000)}-{secrets.token_hex(8)}", "at": time.time(), "kind": kind,
                  "memory_id": fields.pop("memory_id", ""), "content": fields.pop("content", ""),
                  "case_id": case["id"] if case else "", "case_title": case["task"]["title"] if case else "",
                  "dropped": [{"id": i, "content": c} for i, c in dropped], **fields}
        self._append(self.changes_path, change)
        return change

    def _regression_tasks(self, case: dict) -> list[tuple[str, dict]]:
        """拿来验证的题：[(来源 own / human, 题)]。自己做对的最近几道；不够 REGRESSION_CHECKS 道从留出题里补（按这道题轮换，
        不同的题验不同的几道）。"""
        own = [("own", c["task"]) for c in self.cases() if c["id"] != case["id"] and _passing(c)][-REGRESSION_CHECKS:]
        need = REGRESSION_CHECKS - len(own)
        pool: list[dict] = []
        if need > 0 and self.regression_pool is not None:
            try:
                pool = [t for t in (self.regression_pool() or []) if isinstance(t, dict) and t.get("prompt")]
            except Exception:  # noqa: BLE001 — 读不到留出题：只用自己的（一道都没有就不收，见 _regression）
                pool = []
        if pool:
            start = int(hashlib.sha1(str(case.get("id") or "").encode()).hexdigest(), 16) % len(pool)
            pool = (pool[start:] + pool[:start])[:need]
        return own + [("human", t) for t in pool]

    def _siblings_for_skill(self, case: dict, limit: int = 5) -> list[dict]:
        """写技能时给老师归纳用的候选：她最近没做对的别的题（哪些真同类由老师判断）。"""
        out = [c for c in self.cases()
               if not (c["id"] == case["id"] and c["task"]["prompt"] == case["task"]["prompt"])
               and _passing(c) is not True]
        out.sort(key=lambda c: -max(float(c.get("last_run") or 0), float((c.get("study") or {}).get("at") or 0)))
        return out[:limit]

    def _skill_smoke(self, siblings: list[dict], draft: dict, lessons: list, skills: list,
                     runner, go) -> list[str]:
        """技能顺带在它归纳的同类题上再做一遍（最多 2 道）：做对几道报给用户看，不挡入库。"""
        by_title = {str((c.get("task") or {}).get("title") or ""): c for c in siblings}
        covered: list[str] = []
        for title in [str(x) for x in draft.get("related") or []][:2]:
            c = by_title.get(title)
            if c is None:
                continue
            try:
                if go(runner, c["task"], lessons, skills)["passed"]:
                    covered.append(title)
            except _Abort:
                break          # 用户在说话：冒烟是附带的，技能本身已验证过，照常入库
            except Exception:  # noqa: BLE001 — 冒烟只是汇报材料，坏了不挡入库
                break
        return covered

    def _write_skill(self, llm, case, weak, example, example_from, tried, last_problem, specifics, leaks,
                     skills, siblings: list[dict] | None = None) -> tuple[dict, str, str]:
        """→ (技能草稿 {name, description, instructions}, 错在哪, 不合格的原因)。"""
        from .memory_keeper import _parse_json
        from .skills import NAME_RE
        prompt = SKILL_PROMPT.format(
            prompt=case["task"]["prompt"],
            memories="\n".join(f"- {m}" for m in case["task"].get("memories") or []) or "（没有）",
            answer=(weak.get("answer") or "（没有回答）")[:1200], failed=_failed_text(weak),
            example=(example or "")[:1200], example_from=example_from,
            tried="\n".join(f"- {t}" for t in tried) or "（没有）", last=last_problem or "（没有）",
            mine="\n".join(f"- {s['name']}" for s in skills if s.get("mine")) or "（还没有）",
            others="\n".join(f"- {s['name']}" for s in skills if not s.get("mine")) or "（没有）",
            sibling_list=_sibling_text(siblings or []), n=len(siblings or []), max_related=5,
            max_chars=SKILL_MAX_CHARS)
        resp = as_purpose("自己练习", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")
        if data.get("skip"):
            return {}, "", "写不成技能：" + str(data["skip"])[:120]
        draft = {"name": str(data.get("name") or "").strip(), "description": " ".join(str(data.get("description") or "").split()),
                 "instructions": str(data.get("instructions") or "").strip()}
        why = " ".join(str(data.get("why") or "").split())[:120]
        if not NAME_RE.fullmatch(draft["name"]) or len(draft["name"]) > 64:
            return {}, "", "技能名不合规"
        if any(s["name"] == draft["name"] and not s.get("mine") for s in skills):
            return {}, "", "和用户装的或自带的技能重名"
        if not draft["description"] or len(draft["description"]) > 300 or not draft["instructions"]:
            return {}, "", "技能缺了描述或做法"
        if len(draft["instructions"]) > SKILL_MAX_CHARS:
            return {}, "", "技能写得太长了"
        rel = data.get("related")
        draft["related"] = [str(x).strip() for x in rel if str(x).strip()][:5] if isinstance(rel, list) else []
        bad = leaks(draft["description"] + "\n" + draft["instructions"], specifics)
        if bad:
            return {}, "", "技能里写进了这道题的答案：" + "、".join(bad[:3])
        if looks_secret(draft["instructions"]):
            return {}, "", "像是密钥"
        return draft, why, ""

    def _write_lesson(self, llm, case, weak, example, example_from, current, suspects, tried, last_problem,
                      specifics, leaks) -> tuple[str, str, list[str], str]:
        """→ (新方法, 错在哪, 要拿掉的旧方法编号, 不合格的原因)。"""
        from .memory_keeper import _parse_json
        retry = ""
        if tried or last_problem:
            retry = ("\n## 上一次写的方法没用上\n" + "\n".join(f"- {t}" for t in tried)
                     + (f"\n原因：{last_problem}" if last_problem else "") + "\n换一个思路写。")
        prompt = LESSON_PROMPT.format(
            max_chars=LESSON_MAX_CHARS, prompt=case["task"]["prompt"],
            memories="\n".join(f"- {m}" for m in case["task"].get("memories") or []) or "（没有）",
            answer=(weak.get("answer") or "（没有回答）")[:1200], failed=_failed_text(weak),
            example=(example or "")[:1200], example_from=example_from,
            lessons="\n".join(f"- [{i}] {c}" for i, c in current[-30:]) or "（还没有）",
            suspects="\n".join(f"- [{i}] {c}" for i, c in suspects) or "（没有）", retry=retry)
        resp = as_purpose("自己练习", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")
        lesson = " ".join(str(data.get("lesson") or "").split())
        why = " ".join(str(data.get("why") or "").split())[:120]
        known = {i for i, _c in suspects}
        drop = [str(x).strip().strip("[]") for x in data.get("drop") or [] if str(x).strip().strip("[]") in known][:1]
        if not lesson:
            return "", "", [], "没写出方法"
        if len(lesson) > LESSON_MAX_CHARS * 1.5:
            return "", "", [], "写得太长了"
        bad = leaks(lesson, specifics)
        if bad:
            return "", "", [], "写进了这道题的答案：" + "、".join(bad[:3])
        if looks_secret(lesson):
            return "", "", [], "像是密钥"
        for old in [c for i, c in current if i not in drop] + tried:
            if similar(lesson, old) >= SIMILAR:
                return "", "", [], "和已经学到的一条几乎一样"
        return lesson, why, drop, ""

    def _record_study(self, case: dict, outcome: dict, now: float) -> None:
        with self._lock:
            cs = self.cases(active_only=False)
            for c in cs:
                if c["id"] == case["id"]:
                    prev = c.get("study") or {}
                    c["study"] = {"result": outcome["result"], "note": str(outcome.get("note") or "")[:200],
                                  "lesson": outcome.get("lesson", ""), "at": time.time(),
                                  "tries": int(prev.get("tries") or 0) + 1,
                                  "model": str(outcome.get("model") or ""),
                                  "strong_passed": outcome.get("strong_passed",
                                                               (outcome.get("change") or {}).get("strong_passed"))}
            self._write_jsonl(self.cases_path, cs)
            st = self._state()
            st["studied"] = ((st.get("studied") or []) + [{"case": case["id"], "at": now,
                                                          "result": outcome["result"],
                                                          "model": str(outcome.get("model") or "")}])[-50:]
            self._save_state(st)

    def _set_progress(self, text: str) -> None:
        self.progress = text

    def _finish_study(self, error: str = "") -> None:
        st = self._state()
        st.update(last_study=time.time(), study_error=error)
        self._save_state(st)

    # ---------- 使用记录：只描述共现，不判断对错 ----------
    def usage_stats(self, field: str = "lessons", days: int = 30, now: float | None = None) -> dict[str, dict]:
        """field="lessons"：每条学到的方法在真实对话里放进提示几次；field="skills"：每个技能被用上几次。
        corrected 统计发生纠正的轮次，last_used 是最近入选或调用时间。"""
        now = now or time.time()
        latest: dict[tuple, dict] = {}
        last_seen: dict[str, float] = {}          # 最近一次：全程算（超窗口的老方法才不会被误说成“还没用上过”）
        for o in self._read_jsonl(self.outcomes_path):
            if not o.get(field):
                continue
            if o.get("signal") != MODEL_ERROR:
                for key in o[field]:
                    last_seen[str(key)] = max(last_seen.get(str(key), 0.0), float(o.get("t") or 0))
            if now - float(o.get("t") or 0) <= days * 86400:
                latest[(o.get("t"), o.get("user"))] = o
        stats: dict[str, dict] = {}
        for o in latest.values():
            if o.get("signal") == MODEL_ERROR:
                continue
            for key in o[field]:
                s = stats.setdefault(str(key), {"uses": 0, "corrected": 0, "last_used": 0.0})
                s["uses"] += 1
                s["corrected"] += int(o.get("signal") == CORRECTED)
                s["last_used"] = max(float(s.get("last_used") or 0), last_seen.get(str(key), 0.0))
        # 全程用过、但最近 30 天窗口里一次都没进提示的：只给 last_used（次数是窗口内的 0）
        for key, t in last_seen.items():
            if key not in stats:
                stats[key] = {"uses": 0, "corrected": 0, "last_used": t}
        return stats

    def lesson_stats(self, days: int = 30, now: float | None = None) -> dict[str, dict]:
        return self.usage_stats("lessons", days, now)

    @staticmethod
    def decide_pair_scores(pairs: list[tuple[dict, dict]]) -> dict:
        """同题成对结果的判据：只认程序 passed。相同、更差、有退步或没有有效题都不替换。"""
        valid = [(a, b) for a, b in pairs
                 if not a.get("model_error") and not b.get("model_error")
                 and isinstance(a.get("passed"), bool) and isinstance(b.get("passed"), bool)]
        scores = {"valid": len(valid), "inc": sum(a["passed"] for a, _ in valid),
                  "cand": sum(b["passed"] for _, b in valid),
                  "regressed": sum(a["passed"] and not b["passed"] for a, b in valid)}
        if not valid:
            decision, reason = "keep", "证据不足"
        elif scores["regressed"]:
            decision, reason = "keep", "旧题退步"
        elif scores["cand"] <= scores["inc"]:
            decision, reason = "keep", "未证明更好"
        else:
            decision, reason = "adopt", ""
        return {**scores, "decision": decision, "reason": reason}

    def pending_evidence(self, now: float | None = None) -> dict:
        """路线图②③和 PI 的只读盘点。次数不是归因、授权或通过凭据；不返回原文、编号或写入载荷。"""
        counts = self.scorecard(days=14, now=now)["counts"]
        methods = self.lesson_stats(now=now)
        return {
            "third_signal": {"enabled": False, "failed": counts[FAILED], "unfinished": counts[UNFINISHED],
                             "requires": ["signal_quality_43", "replay", "verified_reference", "check_case"]},
            "retire_merge": {"enabled": False, "observed": len(methods),
                             "unused_30d": sum(s["uses"] == 0 and s["last_used"] > 0 for s in methods.values()),
                             "requires": ["last_used_threshold", "conflict_review", "paired_regression"]},
            "pi_method": {"enabled": False, "requires": ["owner_decision", "pi_contract", "write_authorization"]},
        }

    def undo(self, change_id: str, negate: Callable[[str, str], Any], restore: Callable[[str], Any] | None = None,
             set_skill: Callable[[str, bool], Any] | None = None) -> dict:
        """撤回她自己的一次改动（用户可以插手加快，但不是必须的）：学到的方法在记忆里否定、写的技能停用；
        改掉的旧方法恢复、停用的技能重新启用。set_skill(name, enabled)。"""
        with self._lock:
            cs = self.changes()
            if sum(c.get("id") == change_id for c in cs) > 1:
                raise ValueError("多条历史改动使用了同一编号，无法安全撤回，请人工核对")
            for c in cs:
                if c.get("id") == change_id:
                    if not c.get("undone"):
                        try:
                            # 先确认所有操作都有回调，先恢复旧方法再停新方法。旧回调可能不返回值。
                            steps = [(restore, (d["id"],)) for d in c.get("dropped") or []]
                            if c.get("memory_id"):
                                steps.append((negate, (c["memory_id"], "撤回了她自己练习时学到的这条")))
                            if c.get("kind") == "skill" and c.get("skill"):
                                steps.append((set_skill, (c["skill"], False)))
                            steps.extend((set_skill, (n, True)) for n in c.get("dropped_skills") or [])
                            if not steps or not all(callable(fn) for fn, _ in steps):
                                raise ValueError("缺少撤回操作，未撤回")
                            for fn, args in steps:
                                if fn(*args) is False:
                                    raise ValueError("撤回未完成，请核对方法或技能后重试")
                            c["undone"] = time.time()
                            self._write_jsonl(self.changes_path, cs)
                        except Exception:
                            checkup.mark(None, "evolve.undo", "failed", "撤回未完成")
                            raise
                        checkup.mark(None, "evolve.undo", "used")
                    return c
        raise KeyError(change_id)

    # ---------- 5. 每天空闲时复盘 ----------
    def review_due(self, idle_for: float, now: float | None = None) -> bool:
        """该不该复盘了：你至少 REVIEW_IDLE 没跟她说话，离上次复盘至少 REVIEW_EVERY，也没在练习。"""
        now = now or time.time()
        if self.running or idle_for < REVIEW_IDLE:
            return False
        return now - float(self._state().get("last_review") or 0) >= REVIEW_EVERY

    def _pick_candidates(self, now: float) -> list[dict]:
        """从她自己发现的毛病里挑几次出题：新的优先，同一种问题、差不多的话只挑一次；一周前的就算了。"""
        with self._lock:
            st = self._state()
            fresh = [c for c in st.get("candidates") or [] if now - float(c.get("t") or 0) <= 7 * 86400]
            picked, rest, kinds = [], [], {}
            for c in reversed(fresh):
                kind = str(c.get("kind") or "self")
                dup = any(c["problem"] == p["problem"] or similar(c["user"], p["user"]) >= SIMILAR for p in picked)
                if dup or len(picked) >= REVIEW_PICK or kinds.get(kind, 0) >= PICK_PER_KIND:
                    rest.append(c)          # 同类挑够了：留着明天（出了题、练会了自然不再犯，别的留着下次）
                else:
                    picked.append(c)
                    kinds[kind] = kinds.get(kind, 0) + 1
            # 挑剩下的：同一种问题已经挑过的就不留了（出了题、练会了，自然就不再犯），别的留着下次
            probs = {p["problem"] for p in picked}
            st["candidates"] = [c for c in reversed(rest) if c["problem"] not in probs][-MAX_CANDIDATES:]
            st["pending"] = (st.get("pending") or []) + picked
            self._save_state(st)
            return picked

    def daily_review(self, retest: Callable[[dict], dict | None] | None = None,
                     notify: Callable[[str], Any] | None = None, now: float | None = None) -> dict:
        """每天空闲时自己复盘一次（不用用户插手）：
        1. 看看这几天的真实成绩（做好了几成、说话像不像真人）；
        2. 用户没说什么、但她自己看得出说得不好的那几次（AI 腔），挑几次出成题——和被指出的一样把关；
        3. 用自己的题考一遍（retest：题库 → 报告），以前会、现在不会了的，重新排进练习；
        4. 记一条复盘记录；有值得说的，用一句话告诉用户。是否撤下旧方法由练习时的逐项对照决定。"""
        now = now or time.time()
        st = self._state()
        st["last_review"] = now
        self._save_state(st)
        card = self.scorecard(7, now)
        picked = self._pick_candidates(now)
        made = self.make_cases(now) if self._state().get("pending") else []
        self_made = [c for c in made if c.get("source") == "self"]
        retested = passed = 0
        regressed: list[str] = []
        report = None
        cases = sorted(self.cases(), key=lambda c: float(c.get("created") or 0))[-REVIEW_SUITE_MAX:]
        if retest is not None and cases:
            before = {c["task"]["id"]: _passing(c) for c in cases}
            suite = self.suite()
            ids = set(before)
            # 原题都要考，变体也一起跑（记录走 record_run 分开记）；计数的口径不变，只数原题
            suite["tasks"] = [t for t in suite["tasks"] if t["id"] in ids or _case_of(t["id"]) in ids]
            try:
                report = retest(suite)
            except Exception as e:  # noqa: BLE001 — 模型连不上：今天先不考了
                st = self._state()
                st["review_error"] = _explain(e)
                self._save_state(st)
            if report:
                self.record_run(report)
                titles = {c["task"]["id"]: c["task"]["title"] for c in cases}
                for r in report.get("results") or []:
                    if r.get("model_error") or r.get("id") not in ids:
                        continue
                    retested += 1
                    passed += int(bool(r.get("passed")))
                    if before.get(r["id"]) and not r.get("passed"):
                        regressed.append(titles[r["id"]])
        variant_results = [r for r in (report.get("results") if report else []) or []
                          if str(r.get("id") or "").endswith(":v2") and not r.get("model_error")]
        rec = {"at": now, "rate": card["rate"], "humanlike": card.get("humanlike"), "turns": card["valid"],
               "variant_retested": len(variant_results), "variant_passed": sum(1 for r in variant_results if r.get("passed")),
               "found": len(picked), "made": len(made), "self_made": len(self_made),
               "self_titles": [c["task"]["title"] for c in self_made],
               # 按模型的简表（进化④：云端也能看哪类模型差几成）
               "models": [{k: r.get(k) for k in ("model", "n", "rate")} for r in
                          self.model_stats(now=now)["real"][:4]],
               "retested": retested, "passed": passed, "regressed": regressed}
        parts = []
        if rec.get("variant_retested"):
            vok, vtot = rec["variant_passed"], rec["variant_retested"]
            parts.append(f"同一批题换了数字/人名再考一遍，{vok} / {vtot} 做对了" + ("——有的题换个数就不会了，说明记的是题不是本事" if vok < vtot else ""))
        if self_made:
            long_ = [c for c in self_made if str(c.get("problem") or "").startswith("没做到他对回答长短的要求")]
            what = "有几次说得太长了，没照你说的简短" if len(long_) == len(self_made) else \
                "有几次说得太像客服、不像我自己了" if not long_ else "有几次说得太长、或者太像客服了"
            parts.append(f"回看这几天跟你说的话，{what}，我记下来了（{_short('、'.join(rec['self_titles']), 30)}），会自己练着改")
        if regressed:
            parts.append(f"有 {len(regressed)} 件以前会做的事现在没做好（{_short('、'.join(regressed), 30)}），我会重新练")
        if parts:
            rec["notice"] = "；".join(parts) + "。"
            if notify:
                notify(rec["notice"])
        st = self._state()
        st["reviews"] = ((st.get("reviews") or []) + [rec])[-30:]
        self._save_state(st)
        return rec

    def reviews(self) -> list[dict]:
        return list(self._state().get("reviews") or [])

    def status(self) -> dict:
        st = self._state()
        return {"pending": len(st.get("pending") or []), "running": self.running, "last_run": st.get("last_run"),
                "last_error": st.get("last_error", ""), "skipped": (st.get("skipped") or [])[-10:],
                "progress": getattr(self, "progress", ""), "to_study": len(self.to_study()),
                "studied_today": self.studied_today(), "max_study_per_day": self.cap("study"),
                "last_study": st.get("last_study"), "study_error": st.get("study_error", ""),
                "last_review": st.get("last_review"), "found_by_self": len(st.get("candidates") or []),
                "variant_cases": sum(1 for c in self.cases() if c.get("variant")),
                "review": (st.get("reviews") or [None])[-1],
                # 新模型试用（进化④b）：排队几个、今天试了几个
                "trial_pending": len(st.get("trial_pending") or []), "trial_today": self.trial_today(),
                "max_trial_per_day": self.cap("trial"), "rate": self.rate_level or "normal"}

    # ---------- 进化④b：新模型试用（先过她自己的题，换不换他定） ----------
    def sync_models(self, models: list[str], now: float | None = None) -> list[str]:
        """对一遍配置里的模型（日常 / 复杂 / 后台 + 主模型）：没见过的新模型排队试用。
        第一次对齐只登记不试——已经在用的模型不花冤枉钱。返回这次新排队的。"""
        now = now or time.time()
        clean = sorted({str(m).strip() for m in models if str(m).strip()})
        with self._lock:
            st = self._state()
            known = set(st.get("known_models") or [])
            pending = list(st.get("trial_pending") or [])
            tried = {str(x.get("model") or "") for x in st.get("trials") or []}
            new: list[str] = []
            changed = False
            if not known:
                st["known_models"] = clean          # 第一次：登记现状（要落盘，不然下次又当第一次）
                changed = True
            else:
                for m in clean:
                    if m not in known and m not in tried and m not in pending:
                        pending.append(m)
                        new.append(m)
                st["known_models"] = sorted(known | set(clean))
                st["trial_pending"] = pending
                changed = True
            if changed:
                self._save_state(st)
            return new

    def trial_queue(self) -> list[str]:
        return list(self._state().get("trial_pending") or [])

    def trials(self) -> list[dict]:
        return list(self._state().get("trials") or [])

    def trial_today(self, now: float | None = None) -> int:
        now = now or time.time()
        start = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, 0))
        return sum(1 for x in self._state().get("trials") or [] if float(x.get("at") or 0) >= start)

    def run_model_trial(self, trial_run, now: float | None = None, incumbent: str | None = None) -> dict | None:
        """同题 A/B 试排队里第一个新模型（进化④ auto_any，12-08 他定：同题证明更好就自动换，无论贵贱）。
        批次 = 她试过**没做对**的题（突破天花板——旧题全对测不出“更好”）+ 做对过的题，最多 TRIAL_PER_MODEL 道；
        给了 incumbent（现任日常模型）就新旧各跑同一套。**判分只认程序检查**（evals.grade 全是程序检查；
        检查员 verdict、_judged 那类 AI 评分一律不参与——12-08 他定的验证规矩）。
        有效题（两边都不是模型出错）≥ AB_MIN_VALID 且新模型严格多对 → rec["switched"]=True；
        写配置不在这（server 侧 apply_switch：写完记原值，可一键撤回）。
        incumbent=None 退回旧口径：只跑新模型，基准=历史做对的题。
        trial_run(model, task) → evals.run_task 的结果（server 侧带工厂、方法、技能，和练习同条件）。"""
        now = now or time.time()
        with self._lock:
            if self.running:
                return None
            st = self._state()
            pending = list(st.get("trial_pending") or [])
            if not pending or self.trial_today(now) >= self.cap("trial"):
                return None

            def _done(c: dict) -> bool:
                return bool(c.get("last_passed")) or (c.get("study") or {}).get("result") == "already"

            cases = self._read_jsonl(self.cases_path)
            failed = [c for c in cases if not _done(c) and c.get("study")]   # 试过没做对的：突破天花板
            batch = (failed + [c for c in cases if _done(c)])[:TRIAL_PER_MODEL]
            if not batch:                           # 没有可比的题：等她有题了再试
                return None
            model = pending[0]
            self.running = True

        def _run(who: str, c: dict) -> dict:
            try:
                r = trial_run(who, deepcopy(c.get("task") or {}))
            except Exception:  # noqa: BLE001 — 一道题出错不能中断整个试用
                r = {}
            return r if isinstance(r, dict) else {}

        try:
            cand = [_run(model, c) for c in batch]
            cand_n = sum(r.get("passed") is True and not r.get("model_error") for r in cand)
            rec = {"model": model, "at": now, "n": len(batch), "passed": cand_n,
                   "worse": cand_n < sum(1 for c in batch if _done(c)),   # 没跑现任的旧口径：做对过的少对了 = 差
                   "cases": [str((c.get("task") or {}).get("title") or "")[:40] for c in batch],
                   "switched": False}
            if incumbent and incumbent != model:   # 他刚把日常模型换成它：和自己比没意义，退回历史基准口径
                inc = [_run(incumbent, c) for c in batch]
                # 两边都有效（都不是模型出错）的题才算数；只看 passed（程序判分）
                valid = [(a, b) for c, a, b in zip(batch, inc, cand)
                         if all(not r.get("model_error") and isinstance(r.get("passed"), bool)
                                and r.get("status", "completed") in ANSWERED
                                and ("id" not in r or r["id"] == c["task"].get("id")) for r in (a, b))]
                if valid:
                    inc_n = sum(int(bool(a.get("passed"))) for a, _ in valid)
                    cand_v = sum(int(bool(b.get("passed"))) for _, b in valid)
                    rec["ab"] = {"incumbent": incumbent, "inc": inc_n, "cand": cand_v, "valid": len(valid)}
                    rec["worse"] = cand_v < inc_n
                    rec["switched"] = bool(len(valid) >= AB_MIN_VALID and cand_v > inc_n)
        finally:
            with self._lock:
                self.running = False
        with self._lock:
            st = self._state()
            st["trial_pending"] = [m for m in (st.get("trial_pending") or []) if m != model]
            # 试题只产生建议；真正写入配置发生在锁外，不能提前记成已切换。
            saved_rec = {**rec, "switched": False, "switch_pending": True} if rec.get("switched") else rec
            st["trials"] = ((st.get("trials") or []) + [saved_rec])[-20:]
            self._save_state(st)
        return rec

    def record_trial_outcome(self, rec: dict) -> None:
        """试用结束后的实际保存结果写回记录，不把建议切换当成已经切换。"""
        with self._lock:
            st = self._state()
            trials = st.get("trials") or []
            for item in reversed(trials):
                if item.get("model") == rec.get("model") and item.get("at") == rec.get("at"):
                    item["switched"] = bool(rec.get("switched"))
                    item.pop("switch_pending", None)
                    if rec.get("switch_uncertain"):
                        item["switch_uncertain"] = True
                    else:
                        item.pop("switch_uncertain", None)
                    if rec.get("switch_error"):
                        item["switch_error"] = rec["switch_error"]
                    else:
                        item.pop("switch_error", None)
                    self._save_state(st)
                    break

    # ---------- 自动换模型的撤回（进化④ auto_any：+通知+一键撤回） ----------
    def trial_undo_set(self, rec: dict) -> None:
        """自动换写进配置前，把原值存这里（只留最近一次）。"""
        with self._lock:
            st = self._state()
            st["trial_undo"] = rec
            self._save_state(st)

    def trial_undo(self) -> dict | None:
        with self._lock:
            x = self._state().get("trial_undo")
            return dict(x) if isinstance(x, dict) else None

    def trial_undo_take(self) -> dict | None:
        with self._lock:
            st = self._state()
            x = st.pop("trial_undo", None)
            if x is not None:
                self._save_state(st)
            return x if isinstance(x, dict) else None


TIP_MIN_N = 8          # 每格至少这么多次，才够格给推荐（进化④：推荐必须有依据）
TIP_DIFF = 0.2         # “明显更好”：至少差两成


def tips(by_model: dict, roles: dict[str, str] | None = None) -> list[str]:
    """按证据给模型推荐——**只提醒，不自动换**（模型选择和花钱是他的权限，EVOLVE_ROADMAP ④ / TOP_AGENT 红线）。
    roles：模型 → main（日常）/ strong（复杂）/ background（后台），server 按现在的配置传。
    依据必须写清“哪几类任务、差几成”（验收第 2 条）：
    - 纯聊天难度相当：任两个够次数的模型差 ≥ 两成 → “X 明显更好”；
    - 带工具的活：复杂模型接的活通常更难，只有复杂模型反过来赢日常 ≥ 两成才敢说“更好”；
    - 聊天里日常不比复杂差 → “日常就够”（只敢在聊天上说：带工具的活两边难度不可比）。"""
    roles = roles or {}
    out: list[str] = []
    real = [r for r in (by_model or {}).get("real") or []
            if (r.get("n") or 0) >= TIP_MIN_N and r.get("rate") is not None]
    main = next((r for r in real if roles.get(r["model"]) == "main"), None)
    strong = next((r for r in real if roles.get(r["model"]) == "strong"), None)

    def pct(x: float) -> str:
        return f"{round(x * 100)}%"

    def cheng(d: float) -> str:
        return (f"{d * 10:.1f}".rstrip("0").rstrip(".")) or "0"

    # 0) 同一档的活里比（档在问模型前按任务定，和谁答无关——同档难度相当，最硬的依据）
    grade_cells: list[tuple[str, dict, dict]] = []
    for r in real:
        for w, cell in (r.get("grades") or {}).items():
            if (cell.get("n") or 0) >= TIP_MIN_N and cell.get("rate") is not None:
                grade_cells.append((w, r, cell))
    best_g = None
    for w in dict.fromkeys(x[0] for x in grade_cells):
        cells = [(r, c) for ww, r, c in grade_cells if ww == w]
        for i, (a, ca) in enumerate(cells):
            for b, cb in cells[i + 1:]:
                d = abs(ca["rate"] - cb["rate"])
                if best_g is None or d > best_g[0]:
                    best_g = (d, w, a, b, ca, cb)
    if best_g and best_g[0] >= TIP_DIFF:
        d, w, a, b, ca, cb = best_g
        hi, chi, lo, clo = (a, ca, b, cb) if ca["rate"] >= cb["rate"] else (b, cb, a, ca)
        out.append(f"「{w}」档的活 {hi['model']} 明显做得更好：{pct(chi['rate'])}（{chi['n']} 次）"
                   f"vs {pct(clo['rate'])}（{clo['n']} 次），差 {cheng(d)} 成——换不换你定")
    # 1) 纯聊天：任两个够次数的模型，差距最大的那对（差 ≥ 两成才说）
    chat = [r for r in real if (r.get("chat_n") or 0) >= TIP_MIN_N and r.get("chat_rate") is not None]
    best = None
    for i, a in enumerate(chat):
        for b in chat[i + 1:]:
            d = abs(a["chat_rate"] - b["chat_rate"])
            if best is None or d > best[0]:
                best = (d, a, b)
    covered_pair: set = set()
    if best and best[0] >= TIP_DIFF:
        d, a, b = best
        hi, lo = (a, b) if a["chat_rate"] >= b["chat_rate"] else (b, a)
        covered_pair = {hi["model"], lo["model"]}
        out.append(f"「聊天」这类 {hi['model']} 明显做得更好：{pct(hi['chat_rate'])}（{hi['chat_n']} 次）"
                   f"vs {pct(lo['chat_rate'])}（{lo['chat_n']} 次），差 {cheng(d)} 成——换不换你定")
    # 2) 带工具的活：只有“复杂赢日常 ≥ 两成”才说（复杂接的活更难，赢了才算数）
    if (main and strong and (main.get("tools_n") or 0) >= TIP_MIN_N
            and (strong.get("tools_n") or 0) >= TIP_MIN_N
            and main.get("tools_rate") is not None and strong.get("tools_rate") is not None):
        d = strong["tools_rate"] - main["tools_rate"]
        if d >= TIP_DIFF:
            out.append(f"「带工具的活」复杂模型（{strong['model']}）明显做得更好：{pct(strong['tools_rate'])}"
                       f"（{strong['tools_n']} 次）vs 日常（{main['model']}）{pct(main['tools_rate'])}"
                       f"（{main['tools_n']} 次），差 {cheng(d)} 成——要不要多交给它，你定")
    # 3) 聊天里日常不比复杂差 → 日常就够（聊天难度相当才敢说；上面那对已经说过就不重复）
    if (main and strong and main["model"] not in covered_pair
            and (main.get("chat_n") or 0) >= TIP_MIN_N and (strong.get("chat_n") or 0) >= TIP_MIN_N
            and main.get("chat_rate") is not None and strong.get("chat_rate") is not None
            and strong["chat_rate"] - main["chat_rate"] <= 0.1):
        out.append(f"「聊天」这类日常模型（{main['model']}）就够：{pct(main['chat_rate'])}"
                   f"（{main['chat_n']} 次）vs 复杂（{strong['model']}）{pct(strong['chat_rate'])}"
                   f"（{strong['chat_n']} 次）——复杂模型可以少派活，换不换你定")
    return out[:3]


def _validate_checks(checks) -> str:
    """检查项种类和写法；合格返回空串。"""
    if not isinstance(checks, list) or not checks:
        return "缺了检查"
    if any(not isinstance(c, dict) or len(c) != 1 or next(iter(c)) not in CASE_CHECKS for c in checks):
        return "用了程序判断不了的检查"
    for c in checks:
        kind, arg = next(iter(c.items()))
        if kind == "answer_max_chars":
            if not isinstance(arg, int) or arg <= 0:
                return "字数检查写得不对"
        elif kind == "answer_humanlike":
            if arg is not True:
                return "说话像真人的检查要写成 true"
        elif not isinstance(arg, list) or not arg or not all(isinstance(x, (str, int, float)) and str(x) for x in arg):
            return "检查项要写成列表"
    return ""


def _variant_task(variant, cid: str, title_hint: str, memories: list[str], existing: list[dict]) -> tuple[dict | None, str]:
    """变体（同题异参）：和原题同一套把关——格式、检查种类、lint、正确回答全过；和已有题太像也拒（这是新题，不是复制）。
    坏了就丢掉变体、原题照常入库（变体永远不该卡住原题）。"""
    if not isinstance(variant, dict):
        return None, "变体不是 JSON 对象"
    vtitle = " ".join(str(variant.get("title") or title_hint).split())[:20]
    vprompt = str(variant.get("prompt") or "").strip()
    vreference = str(variant.get("reference") or "").strip()
    vchecks = variant.get("checks")
    if not vprompt or not vreference:
        return None, "变体缺了题目或正确回答"
    why_checks = _validate_checks(vchecks)
    if why_checks:
        return None, "变体：" + why_checks
    from . import evals
    task = {"id": f"{cid}:v2", "category": CATEGORY, "title": vtitle or title_hint, "prompt": vprompt, "checks": vchecks}
    if memories:
        task["memories"] = memories      # 同一批关于她的记忆，变体不重新抄
    problems = evals.lint_suite({"tasks": [task]})
    if problems:
        return None, "变体题目格式不对：" + "；".join(problems)
    if looks_secret(vprompt + vreference + json.dumps(memories, ensure_ascii=False)):
        return None, "变体里像有密码或密钥"
    with tempfile.TemporaryDirectory() as tmp:
        good = evals.grade(task, Path(tmp), vreference, [], "completed", {})
    if not all(c["ok"] for c in good):
        return None, "变体的正确回答过不了变体自己的检查：" + "；".join(c["detail"] for c in good if not c["ok"])[:100]
    for c in existing:
        if similar(vprompt, c["task"]["prompt"]) >= SIMILAR:
            return None, f"变体和已有的题“{c['task']['title']}”太像"
    return task, ""


def check_case(data: dict, item: dict, existing: list[dict], now: float) -> tuple[dict | None, str]:
    """程序把关：格式、检查项种类、不泄露答案、错误回答不通过、正确回答全通过、不重复、不含密钥。
    合格返回 (题, "")，不合格返回 (None, 原因)。"""
    from . import evals
    title = " ".join(str(data.get("title") or "").split())[:20]
    prompt = str(data.get("prompt") or "").strip()
    reference = str(data.get("reference") or "").strip()
    checks = data.get("checks")
    memories = [str(m).strip() for m in data.get("memories") or [] if str(m).strip()][:10]
    if not prompt or not reference or not isinstance(checks, list) or not checks:
        return None, "出的题缺了题目、检查或正确回答"
    why_checks = _validate_checks(checks)
    if why_checks:
        return None, why_checks
    cid = f"own-{int(now * 1000)}"
    task = {"id": cid, "category": CATEGORY, "title": title or "没做好的那次", "prompt": prompt, "checks": checks}
    if memories:
        task["memories"] = memories
    problems = evals.lint_suite({"tasks": [task]})
    if problems:
        return None, "题目格式不对：" + "；".join(problems)
    if looks_secret(prompt + reference + json.dumps(memories, ensure_ascii=False)):
        return None, "里面像有密码或密钥"
    must = [str(x) for c in checks for k, v in c.items() if k == "answer_contains" for x in v]
    if must and all(evals.plain(x) in evals.plain(prompt) for x in must):
        return None, "题目里直接写出了答案"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        good = evals.grade(task, work, reference, [], "completed", {})
        bad = evals.grade(task, work, item.get("answer") or "", [], "completed", {})
    if not all(c["ok"] for c in good):
        return None, "附带的正确回答过不了自己的检查：" + "；".join(c["detail"] for c in good if not c["ok"])[:120]
    if all(c["ok"] for c in bad):
        return None, "检查没抓住这次的错（原来的错误回答也能通过）"
    for c in existing:
        if similar(prompt, c["task"]["prompt"]) >= SIMILAR:
            return None, f"和已有的题“{c['task']['title']}”太像"
    variant_task, variant_dropped = None, ""
    if data.get("variant") not in (None, "", {}):
        variant_task, variant_dropped = _variant_task(data.get("variant"), cid, title or "没做好的那次", memories, existing)
    case_out = {"id": cid, "created": now, "status": ACTIVE, "task": task, "reference": reference[:1500],
            "variant": variant_task, "variant_dropped": variant_dropped,
            "from": {"t": item.get("t"), "task_id": item.get("task_id", "")}, "problem": item["problem"],
            "evidence": item["evidence"], "bad_answer": (item.get("answer") or "")[:800],
            "source": item.get("source") or "user",      # user：用户指出的；self：她自己复盘时发现的
            "runs": 0, "passes": 0, "last_passed": None, "lessons_in_play": list(item.get("lessons") or []),
            "skills_in_play": list(item.get("skills") or [])}
    return case_out, ""


def _passing(c: dict) -> bool | None:
    """这道题她现在会不会：看最近的一次——“用自己的题考一遍”的结果，或者练习时做没做对。都没有：None。"""
    study = c.get("study") or {}
    run_at, study_at = float(c.get("last_run") or 0), float(study.get("at") or 0)
    if study_at > run_at and study.get("result") in ("learned", "already", "not_learned"):
        return study["result"] != "not_learned"
    return c.get("last_passed")


class _Abort(Exception):
    """这次练习要整个停下（模型连不上、你开始说话了）。"""


def _short(text: str, n: int = 24) -> str:
    return text if len(text) <= n else text[:n] + "…"


def _failed_text(r: dict) -> str:
    bad = [c for c in r.get("checks") or [] if not c.get("ok")]
    return "；".join(f"{c.get('check', '')}：{c.get('detail', '')}" for c in bad)[:400] or "（没有）"


def _skip(item: dict, why: str) -> dict:
    return {"t": item.get("t"), "problem": item.get("problem", ""), "why": why[:200], "at": time.time()}


def _explain(e: Exception) -> str:
    from .memory_keeper import _explain as keeper_explain
    return keeper_explain(e)


def brief_case(c: dict) -> dict:
    return {"id": c["id"], "title": c["task"]["title"], "prompt": c["task"]["prompt"], "problem": c.get("problem", ""),
            "evidence": c.get("evidence", ""), "created": c.get("created"), "runs": c.get("runs", 0),
            "passes": c.get("passes", 0), "last_passed": c.get("last_passed"), "source": c.get("source", "user"),
            "study": {k: (c.get("study") or {}).get(k) for k in ("result", "note", "lesson", "at", "strong_passed")}
            if c.get("study") else None}


def brief_change(c: dict, memory_status: str = "", stats: dict | None = None, skill_on: bool | None = None,
                 skill_stats: dict | None = None) -> dict:
    """memory_status：学到的这条在记忆里现在的状态（被否定了 = 已经不用了：她自己后来改掉的，或用户在记忆页否定的）。
    stats：入选次数及其中有纠正的轮次（lesson_stats）。skill_on：她写的技能现在还启用着没有。"""
    if c.get("kind") == "skill":
        s = (skill_stats or {}).get(c.get("skill") or "") or {}
        gone = skill_on is False
    else:
        s = (stats or {}).get(c.get("memory_id") or "") or {}
        gone = bool(c.get("memory_id")) and memory_status not in ("", ACTIVE)
    return {"id": c["id"], "at": c.get("at"), "kind": c.get("kind", "lesson"), "content": c.get("content", ""),
            "why": c.get("why", ""), "case_title": c.get("case_title", ""), "teacher": c.get("teacher", ""),
            "checked": c.get("checked", 0), "notice": c.get("notice", ""),
            "dropped": [d.get("content", "") for d in c.get("dropped") or []]
            + [f"技能 {n}" for n in c.get("dropped_skills") or []], "skill": c.get("skill", ""),
            "undone": bool(c.get("undone")), "retired": gone and not c.get("undone"),
            "uses": s.get("uses", 0), "corrected": s.get("corrected", 0),
            "last_used": float(s.get("last_used") or 0)}      # 能力页“多久没被用上”（进化缺口③）


__all__ = ["Evolver", "check_case", "signal_of", "brief_case", "brief_change", "SIGNAL_TEXT", "CATEGORY"]


def held_out_tasks(path: Path | None = None) -> list[dict]:
    """人写的留出题（evals/daily_tasks.yaml 里 held_out: true 的）：自己练习时补回归验证用。读不到 = []。"""
    try:
        from . import evals
        return [t for t in evals.load_suite(path)["tasks"] if t.get("held_out")]
    except Exception:  # noqa: BLE001
        return []

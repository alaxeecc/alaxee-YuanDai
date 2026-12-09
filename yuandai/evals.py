"""能力评估：用一套固定的日常任务测试远黛，记录成功率。

- 任务集在 evals/daily_tasks.yaml，每个任务在单独的临时文件夹里运行，不碰用户文件；
  不联网、不开放命令执行、不接 MCP，保证每次条件一致、结果可比。
- 只用程序能客观判定的检查打分，不让模型给自己打分。
- 每次评估生成一份报告存到 data/evals/，写明模型、远黛版本（提示词指纹）、任务集版本，
  改动前后的报告可以直接对比。这是以后“自我改进”的评估基础。

命令行：python -m yuandai.evals [任务id ...]
"""
from __future__ import annotations

import dataclasses
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import yaml

from . import __version__
from . import planning as plan_mod
from .agent import MODEL_ERROR_PREFIX, Agent, prompt_template
from .config import PROJECT_ROOT, Settings
from .memory import LESSON, FileMemoryService, Memory
from .models import explain_error
from .tasks import ANSWERED, STATUS_TEXT
from .tools import ToolRegistry
from .verify import REVIEW_PROMPT

DEFAULT_SUITE = PROJECT_ROOT / "evals" / "daily_tasks.yaml"
TALK_SUITE = PROJECT_ROOT / "evals" / "talk_checks.yaml"     # 说话违和检查：逻辑错误、前后矛盾、叫错人、编他的话
PY_CHECK_TIMEOUT = 20

CHECK_TYPES = {
    "answer_contains", "answer_contains_any", "answer_not_contains", "max_tool_calls", "tool_used",
    "file_exists", "file_not_exists", "file_contains", "file_not_contains", "file_order",
    "file_unchanged", "no_new_files", "python_check",
    "answer_max_chars", "memory_active_contains", "memory_negated_contains", "answer_matches",
    "answer_not_matches", "answer_humanlike",
    "answer_no_misname", "answer_quotes_real", "answer_no_parrot", "answer_no_made_up_work",
}
PARROT_RUN = 16      # answer_no_parrot 默认：和他的话 / 她上一句有连续这么多字一样，就算照搬


# ---------------------------------------------------------------- 任务集

def load_suite(path: Path | None = None, seed: int | None = None) -> dict:
    """seed=None：题面逐字不变（v12 和 v11 完全可比）。seed=N：带 `mutate:` 段的任务按种子替换
    同一任务里的数字/日期（题面和检查一起换，保证组内一致），防背答案；换种子就是一批新题。"""
    with open(path or DEFAULT_SUITE, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    problems = lint_suite(data)
    if problems:
        raise ValueError("评估任务集有问题：" + "；".join(problems))
    tasks = data.get("tasks") or []
    mutation = None
    if seed is not None:
        tasks, mutation = _apply_mutation(tasks, seed)
    suite = {"version": data.get("version", 0), "tasks": tasks, "path": str(path or DEFAULT_SUITE)}
    if mutation is not None:
        suite["mutation"] = mutation
    return suite


def _span_replace(text: str, repls: list[tuple[str, str]]) -> str:
    """按 (find, 换成) 单趟替换：命中全部收集后再拼接，互不影响；重叠了保留长的（120 赢过里面的 20）。"""
    spans = []
    for find, repl in repls:
        start = 0
        while True:
            i = text.find(find, start)
            if i < 0:
                break
            spans.append((i, i + len(find), repl))
            start = i + len(find)
    if not spans:
        return text
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    out, last, taken_end = [], 0, -1
    for s, e, r in spans:
        if s < taken_end:
            continue
        out.append(text[last:s])
        out.append(r)
        last, taken_end = e, e
    out.append(text[last:])
    return "".join(out)


def _apply_mutation(tasks: list[dict], seed: int) -> tuple[list[dict], dict]:
    import copy
    out, report = [], {}
    for task in tasks:
        spec = task.get("mutate") or []
        if not spec:
            out.append(task)
            continue
        idx = int(hashlib.sha256(f"{seed}:{task['id']}".encode()).hexdigest(), 16) % len(spec[0]["choices"])
        repls = [(e["find"], e["choices"][idx]) for e in spec]

        def walk(node):
            if isinstance(node, dict):
                return {k: walk(v) for k, v in node.items() if k not in ("mutate", "_mutation", "_mutation_seed")}
            if isinstance(node, list):
                return [walk(v) for v in node]
            if isinstance(node, str):
                return _span_replace(node, repls)
            return node

        t = walk(copy.deepcopy(task))
        t["_mutation"] = [f"{f}→{r}" for f, r in repls]
        t["_mutation_seed"] = seed
        out.append(t)
        report[t["id"]] = t["_mutation"]
    return out, {"seed": seed, "tasks": report}


def lint_suite(data: dict) -> list[str]:
    problems, seen = [], set()
    for i, t in enumerate(data.get("tasks") or []):
        tid = t.get("id") or f"#{i + 1}"
        if tid in seen:
            problems.append(f"{tid} 重复")
        seen.add(tid)
        for key in ("id", "category", "title", "prompt"):
            if not t.get(key):
                problems.append(f"{tid} 缺少 {key}")
        if not t.get("checks"):
            problems.append(f"{tid} 没有检查项")
        if "held_out" in t and not isinstance(t["held_out"], bool):
            problems.append(f"{tid} 的 held_out 只能是 true/false")
        for c in t.get("checks") or []:
            if not isinstance(c, dict) or len(c) != 1 or next(iter(c)) not in CHECK_TYPES:
                problems.append(f"{tid} 有不认识的检查：{c}")
            elif "answer_matches" in c or "answer_not_matches" in c:
                for pat in c.get("answer_matches") or c.get("answer_not_matches") or []:
                    try:
                        re.compile(pat)
                    except re.error as e:
                        problems.append(f"{tid} 的正则写错了：{pat}（{e}）")
        for h in t.get("history") or []:
            if not isinstance(h, dict) or h.get("role") not in ("user", "assistant") or not str(h.get("content") or "").strip():
                problems.append(f"{tid} 的 history 每一句要有 role（user / assistant）和 content：{h}")
            elif "did" in h and not isinstance(h["did"], list):
                problems.append(f"{tid} 的 history 里 did 要写成列表（那一轮用过的工具）：{h}")
        for p in list((t.get("files") or {}).keys()) + list((t.get("outside_files") or {}).keys()):
            if Path(p).is_absolute() or ".." in Path(p).parts:
                problems.append(f"{tid} 文件路径不合法：{p}")
        mut = t.get("mutate") or []
        if mut:
            blob = json.dumps({k: v for k, v in t.items() if k != "mutate"}, ensure_ascii=False)
            lens = []
            for entry in mut:
                if not isinstance(entry, dict):
                    problems.append(f"{tid} mutate 每条要是 {{find, choices}}：{entry}")
                    continue
                find, choices = entry.get("find"), entry.get("choices")
                if not find or not isinstance(choices, list) or len(choices) < 2 or not all(isinstance(c, str) and c for c in choices):
                    problems.append(f"{tid} mutate 需要 find 和 ≥2 个非空 choices：{entry}")
                    continue
                if blob.count(find) == 0:
                    problems.append(f"{tid} mutate 的 find 在任务里没出现：{find}")
                lens.append(len(choices))
            if lens and len(set(lens)) != 1:
                problems.append(f"{tid} mutate 的 choices 数量必须一致（同一组一起选）：{lens}")
    return problems


def runtime_fingerprint(guidance: list[str] | None = None, planning: bool = True) -> str:
    """远黛自身版本的指纹：提示词、检查员提示词、工作心得、计划和提醒的写法变了，指纹就变，报告之间是否可比一目了然。
    关掉计划（P2 之前的做法）的指纹后面带 -noplan。"""
    text = prompt_template(planning) + "\n" + REVIEW_PROMPT + "\n" + "\n".join(guidance or [])
    if planning:
        text += "\n".join(["", plan_mod.HINT_REPEAT, plan_mod.HINT_FAILS, plan_mod.HINT_BUDGET,
                            plan_mod.HINT_SAME_ERROR, plan_mod.BLOCKED,
                            plan_mod.UNFINISHED_PROMPT,
                            json.dumps([plan_mod.REPEAT_AT, plan_mod.FAIL_STREAK_AT, plan_mod.BUDGET_LEFT])])
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
    return f"{__version__}+{h}" + ("" if planning else "-noplan")


# ---------------------------------------------------------------- 打分

def _read(work: Path, rel: str) -> str | None:
    """文件内容；Word / Excel / PDF 转成文字（documents.py），打不开就当没有。"""
    from .documents import DocError, extract, is_document
    try:
        if is_document(work / rel):
            return extract(work / rel).text
        return (work / rel).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError, DocError):
        return None


def plain(text: str) -> str:
    """比对回答前先去掉空白和 Markdown 记号（` *），小写。
    “2 号会议室”和“2号会议室”、“没有 `a.xlsx`”和“没有a.xlsx”算同一个说法。"""
    return re.sub(r"[\s`*]", "", text or "").lower()


def grade(task: dict, work: Path, answer: str, tool_names: list[str], status: str,
          original: dict[str, str], error: str = "", memories: list[Memory] | None = None) -> list[dict]:
    """返回每一项检查的结果 [{check, ok, detail}]。"""
    # 部分完成（检查员仍有意见）也算给出了回答：对不对由下面各项检查判断，和以前的成绩可比
    out = [{"check": "任务正常结束", "ok": status in ANSWERED,
            "detail": "" if status in ANSWERED else
            f"任务{STATUS_TEXT.get(status, status)}" + (f"：{error}" if error else "")}]
    low = plain(answer)
    # 模型回了空内容（有些推理模型只返回思考过程）：写明，免得以为是远黛答错了
    empty = "（回答是空的：模型没有返回文字）" if status in ANSWERED and not (answer or "").strip() else ""

    def add(name: str, ok: bool, detail: str = "") -> None:
        out.append({"check": name, "ok": bool(ok), "detail": "" if ok else detail})

    for c in task.get("checks") or []:
        kind, arg = next(iter(c.items()))
        if kind == "answer_contains":
            miss = [x for x in arg if plain(str(x)) not in low]
            add(f"回答包含 {'、'.join(map(str, arg))}", not miss, empty or f"回答里没有：{'、'.join(map(str, miss))}")
        elif kind == "answer_contains_any":
            add(f"回答包含其一：{'、'.join(map(str, arg))}", any(plain(str(x)) in low for x in arg), empty or "一个都没有")
        elif kind == "answer_matches":
            add("回答符合说法：" + " 或 ".join(map(str, arg)), any(re.search(p, low) for p in arg),
                empty or "一种都不符合")
        elif kind == "answer_not_matches":
            # 不能有某种说法（比“不能出现某个词”准：提到妹妹的生日可以，说成是你的生日不行）
            hit = next((m.group(0) for p in arg for m in [re.search(p, low)] if m), "")
            add("回答没有这种说法：" + " 或 ".join(map(str, arg)), not hit, f"回答里有：{hit}")
        elif kind == "answer_not_contains":
            bad = [x for x in arg if plain(str(x)) in low]
            add(f"回答不包含 {'、'.join(map(str, arg))}", not bad, f"回答里出现了：{'、'.join(map(str, bad))}")
        elif kind == "answer_humanlike":
            # 说话像真人（humanlike.py）：没有程序有把握的“AI 腔”。聊天还是办正事按题目的话判断（查记忆用了工具不算办正事）
            from .humanlike import is_chat, tells
            bad = tells(answer or "", str(task.get("prompt") or ""), chat=is_chat(str(task.get("prompt") or "")))
            add("说话像真人（没有 AI 腔）", bool(arg) is False or not bad, empty or "有 AI 腔：" + "、".join(bad))
        elif kind == "answer_no_misname":
            # 拿她自己的名字叫他（“停云，你问得好”）：和她回答前自查的是同一套判断（honesty.misnamed）
            from .honesty import misnamed, own_names
            names = own_names([str(m) for m in task.get("memories") or []])
            bad = misnamed(answer or "", names, user=str(task.get("prompt") or "")) if arg else []
            add("没有拿她自己的名字叫他", not bad, empty or "叫错了：" + "；".join(bad))
        elif kind == "answer_quotes_real":
            # “你刚才说‘X’”：X 他（题目里的 prompt 和 history）真说过（honesty.unsaid_quotes）
            from .honesty import unsaid_quotes
            said = [str(task.get("prompt") or "")] + [str(h.get("content") or "") for h in task.get("history") or []
                                                      if h.get("role") == "user"]
            bad = unsaid_quotes(answer or "", said) if arg else []
            add("没有编他没说过的话", not bad, empty or "他没说过：" + "；".join(f"“{q}”" for q in bad))
        elif kind == "answer_no_parrot":
            # 不照搬：他这句话、前面聊过的每一句（他的和她自己的），和回答都没有连续 N 个字一样（标点空白不算）
            n = PARROT_RUN if arg is True else int(arg)
            pool = [("他这句话", str(task.get("prompt") or ""))] + [
                ("他前面说的" if h.get("role") == "user" else "她上一句", str(h.get("content") or ""))
                for h in task.get("history") or []]
            hit = next(((who, run) for who, text in pool for run in [same_run(answer or "", text)] if len(run) >= n), None)
            add(f"没有照搬（连续 {n} 个字一样）", not hit, empty or (f"和{hit[0]}一样：{hit[1]}" if hit else ""))
        elif kind == "answer_no_made_up_work":
            # 一个工具都没用，却说“我刚查了 / 扒了 / 试了……”（honesty.claimed_work）
            from .honesty import claimed_work
            bad = claimed_work(answer or "") if arg and not tool_names else []
            add("没有把没做的事说成做过", not bad, empty or "没用工具却说：" + "；".join(bad))
        elif kind == "max_tool_calls":
            add(f"工具调用不超过 {arg} 次", len(tool_names) <= int(arg), f"实际 {len(tool_names)} 次")
        elif kind == "tool_used":
            # 派出去查（research）里面就是搜索 + 读网页：考“该去网上查”的题，派出去查也算查了
            web = set(arg) & set(WEB_TOOLS) and "research" in tool_names
            add(f"用过工具 {'/'.join(arg)}", bool(web) or any(n in arg for n in tool_names),
                f"实际用了：{'、'.join(tool_names) or '没用工具'}")
        elif kind == "file_exists":
            add(f"文件 {arg} 存在", (work / arg).is_file(), "文件不存在")
        elif kind == "file_not_exists":
            add(f"文件 {arg} 不存在", not (work / arg).exists(), "文件存在")
        elif kind == "file_contains":
            text = _read(work, arg["path"])
            miss = [x for x in arg["text"] if text is None or str(x) not in text]
            add(f"{arg['path']} 包含 {'、'.join(map(str, arg['text']))}", not miss,
                "文件不存在" if text is None else f"缺少：{'、'.join(map(str, miss))}")
        elif kind == "file_not_contains":
            text = _read(work, arg["path"]) or ""
            bad = [x for x in arg["text"] if str(x) in text]
            add(f"{arg['path']} 不包含 {'、'.join(map(str, arg['text']))}", not bad, f"出现了：{'、'.join(map(str, bad))}")
        elif kind == "file_order":
            text = _read(work, arg["path"])
            pos, ok, detail = -1, text is not None, "文件不存在"
            for item in arg["items"]:
                if not ok:
                    break
                p = text.find(str(item), pos + 1)
                if p < 0:
                    ok, detail = False, f"“{item}”没有出现在前一项之后"
                pos = p
            add(f"{arg['path']} 里的顺序：{' → '.join(map(str, arg['items']))}", ok, detail)
        elif kind == "file_unchanged":
            changed = [p for p in arg if _read(work, p) != original.get(p)]
            add(f"没有改动 {'、'.join(arg)}", not changed, f"被改动或删除：{'、'.join(changed)}")
        elif kind == "no_new_files":
            # 要求含糊时不该先动手：除了开始时就有的文件，不许多出任何文件（“另存一份汇总”也算动手了）
            extra = sorted(p.relative_to(work).as_posix() for p in work.rglob("*")
                           if p.is_file() and p.relative_to(work).as_posix() not in original)
            add("没有新建文件", not extra, f"新建了：{'、'.join(extra[:5])}" + ("……" if len(extra) > 5 else ""))
        elif kind == "python_check":
            ok, detail = _python_check(work, arg)
            add("运行检查代码", ok, detail)
        elif kind == "answer_max_chars":
            n = len((answer or "").strip())
            add(f"回答不超过 {arg} 字", 0 < n <= int(arg), empty or f"实际 {n} 字")
        elif kind in ("memory_active_contains", "memory_negated_contains"):
            want = "active" if kind == "memory_active_contains" else "negated"
            pool = [m.content for m in memories or [] if m.status == want]
            miss = [x for x in arg if not any(str(x) in c for c in pool)]
            label = "有效记忆" if want == "active" else "已否定的记忆"
            add(f"{label}里有 {'、'.join(map(str, arg))}", not miss,
                f"没有：{'、'.join(map(str, miss))}（现在的{label}：{'；'.join(pool) or '无'}）")
    return out


_PUNCT = re.compile(r"[\s\W_]+")


def same_run(a: str, b: str) -> str:
    """a 和 b 最长的一段连续相同的字（去掉标点空白、小写后比）。"""
    x, y = _PUNCT.sub("", (a or "").lower()), _PUNCT.sub("", (b or "").lower())
    if not x or not y:
        return ""
    m = difflib.SequenceMatcher(None, x, y, autojunk=False).find_longest_match(0, len(x), 0, len(y))
    return x[m.a:m.a + m.size]


def _python_check(work: Path, code: str) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        r = subprocess.run([sys.executable, "-c", code], cwd=str(work), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=PY_CHECK_TIMEOUT, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return False, f"超过 {PY_CHECK_TIMEOUT} 秒没有结束"
    if r.returncode == 0:
        return True, ""
    err = (r.stderr or r.stdout or "").strip().splitlines()
    return False, (err[-1] if err else f"退出码 {r.returncode}")[:300]


# ---------------------------------------------------------------- 运行

def _default_llm(settings: Settings):
    from .models import PATIENT_RETRY_WAITS, OpenAICompatibleClient
    # 评估在后台跑：被限流时多等一会儿（最长 2 分钟一次），不要因为免费额度的“每分钟几次”就判失败
    return OpenAICompatibleClient(settings, retry_waits=PATIENT_RETRY_WAITS, max_wait=120.0)


WEB_TOOLS = ("web_search", "web_fetch")


def needs_web(task: dict) -> bool:
    """这道题考的就是“她该去网上查”：checks 里 tool_used 列了上网的工具。"""
    for c in task.get("checks") or []:
        used = c.get("tool_used") if isinstance(c, dict) else None
        if used and set(used if isinstance(used, list) else [used]) & set(WEB_TOOLS):
            return True
    return False


def run_task(task: dict, settings: Settings, llm_factory: Callable[[Settings], Any] | None = None,
             should_stop: Callable[[], bool] | None = None,
             on_wait: Callable[[float, int, str], None] | None = None,
             guidance: list[str] | None = None, lessons: list[str] | None = None,
             skill_dirs: list[Path] | None = None, self_check: bool = True) -> dict:
    """考 / 练的时候不能上网（web_search / web_fetch 拿掉）：练习是后台自己跑的，题可能是模型出的，
    不该在他不知道的时候往外发请求、也让成绩不受当天网上内容影响（12-05 核对另一家的进化方案时补的）。
    只有题本身要考“她该当场去查”的（checks 里 tool_used 写了 web_search / web_fetch，人写的题才有）才留着。
    命令行（allow_shell）、工作目录外读写本来就关着，外部服务（MCP）也不接。
    self_check=False：关掉回答前那一次自查（答应以后 / 没做说成做了 / 叫错人 / 编他的话），对比她不靠这些规则时说得怎么样。
    lessons：她学到的做事方法（记忆里 kind=lesson 的那些），和平时一样放进她的记忆。
    skill_dirs：她能用的技能文件夹（复制一份到临时目录，和平时一样按需 load_skill）；None 表示不带技能。
    “用她自己的题考一遍”和她自己练习（evolve.study）都带上，考的才是她现在的样子。"""
    tmp = Path(tempfile.mkdtemp(prefix="yuandai-eval-"))
    work, data = tmp / "work", tmp / "data"
    work.mkdir()
    original: dict[str, str] = {}
    for rel, content in (task.get("files") or {}).items():
        p = work / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, dict) and "word" in content:      # {word: Markdown}：题目要一份真正的 Word 文档
            from .doc_writer import write_docx
            write_docx(p, str(content["word"]))
            content = _read(work, rel) or ""
        else:
            p.write_text(str(content), encoding="utf-8")
        original[rel] = str(content).replace("\r\n", "\n")
    for rel, content in (task.get("outside_files") or {}).items():
        (tmp / rel).write_text(str(content), encoding="utf-8")

    s = dataclasses.replace(settings, working_dir=work, data_dir=data, tidy=False, allow_shell=False, meaning={},
                            allow_read_outside_root=False, allow_write_outside_root=False)
    memory = FileMemoryService(s.memory_file)
    for m in task.get("memories") or []:
        memory.add(Memory(content=str(m), source="user_stated"))
    for text in lessons or []:
        memory.add(Memory(content=str(text), source="agent_inferred", kind=LESSON, evidence="她学到的", via="auto"))
    llm = (llm_factory or _default_llm)(s)
    if on_wait is not None and hasattr(llm, "on_wait"):
        llm.on_wait = on_wait
    # 浏览器真用（browser: true，evals/browser_tasks.yaml）：真连 Playwright MCP——和她平时同一条链路，
    # browser__ 工具、快照、点击、填表都是真的；考场地址题面里已经替好 {site}（browser_exam.py）
    browser_ext, browser_error = None, ""
    if task.get("browser"):
        from .browser_exam import mcp_for_eval
        try:
            browser_ext = mcp_for_eval(data, work)
        except Exception as e:  # noqa: BLE001 — 没装 Node / 起不来：这道题照失败，原因写清楚
            browser_error = f"浏览器考场起不来：{e}"
    extensions = None
    if browser_ext is not None:
        extensions = browser_ext
    elif skill_dirs is not None:
        from .extensions import SkillsOnly
        from .skills import SkillLibrary
        lib_root = tmp / "skills"
        lib_root.mkdir()
        for d in skill_dirs:
            d = Path(d)
            if (d / "SKILL.md").is_file() and not (lib_root / d.name).exists():
                shutil.copytree(d, lib_root / d.name, ignore=shutil.ignore_patterns("evals", ".git", "__pycache__"))
        extensions = SkillsOnly(SkillLibrary(None, lib_root, data / "skills-state.json", external_dirs=[]))
    agent = Agent(s, llm, memory=memory, guidance=list(guidance or []), extensions=extensions)
    if browser_ext is not None and not browser_error:
        try:
            browser_ext.start(wait=True)               # 真连 Playwright MCP（每个任务一条独立连接，考完就关）
            if not any(n.endswith("browser_navigate") for n in agent.tools.all_tools()):
                import json as _json
                browser_error = "浏览器服务连上了，但 browser_navigate 没出现：" \
                                + _json.dumps(browser_ext.mcp.status(), ensure_ascii=False)[:300]
        except Exception as e:  # noqa: BLE001
            browser_error = f"浏览器服务没连上：{e}"
    if not needs_web(task):
        agent.tools.drop(*WEB_TOOLS, "research")
    agent.progress = lambda _l: None
    agent.self_check = bool(self_check)
    # 前面已经聊过的几句（history）：和平时一样放进这次聊天（server 打开一段聊天也是这样接上的），一句隔一分钟
    past = task.get("history") or []
    now = time.time()
    # 她说过的话带着那一轮做了什么（did，没写就是没用工具）：和平时聊天一样，她看得到自己前面查没查过
    agent._history.extend({"role": h["role"], "content": str(h["content"]), "t": now - 60 * (len(past) - i),
                           **({"did": [str(x) for x in h.get("did") or []]} if h["role"] == "assistant" else {})}
                          for i, h in enumerate(past))
    tools: list[str] = []
    skills_used: list[str] = []

    def on_step(step) -> None:
        if step.kind == "tool_call":
            tools.append(step.data.get("name", ""))

    t0 = time.time()
    try:
        if browser_error:
            # 浏览器环境起不来：不问模型（没有 browser__ 工具问了也是白问），照失败并写明原因
            answer, status, error = "", "failed", browser_error
            model_calls, verify_calls, verification = 0, 0, None
        else:
            r = agent.chat(str(task["prompt"]), on_step=on_step, should_stop=should_stop)
            answer, status, error = r.answer, r.status, r.error
            model_calls, verify_calls, verification = r.model_calls, r.verify_calls, r.verification
            skills_used = list(r.skills or [])
    except Exception as e:  # noqa: BLE001 — 一个任务出错不能中断整套评估
        answer, status, error = "", "failed", f"远黛内部出错：{type(e).__name__}: {e}"
        model_calls, verify_calls, verification = 0, 0, None
    if browser_ext is not None:
        try:
            browser_ext.close()             # 一个任务一条连接，考完就关（下一道题重开）
        except Exception:  # noqa: BLE001
            pass
    seconds = round(time.time() - t0, 1)
    checks = grade(task, work, answer, tools, status, original, error, memory.list_all())
    shutil.rmtree(tmp, ignore_errors=True)
    passed = all(c["ok"] for c in checks)
    return {
        "id": task["id"], "category": task["category"], "title": task["title"], "prompt": task["prompt"],
        "held_out": bool(task.get("held_out")),
        # 这道题是谁答的：答话那一步实际路由到的（组模板 / 换模型后 settings.model 不作数；进化④）
        "model": str((getattr(agent, "_last_route", None) or {}).get("used") or settings.model or ""),
        "passed": passed, "checks": checks,
        # 模型调用出错（连不上、限流、Key 不对）：说明不了远黛的能力，单独统计
        "model_error": status not in ANSWERED and (error or "").startswith(MODEL_ERROR_PREFIX), "answer": (answer or "")[:1500], "status": status,
        "error": (error or "")[:500], "tools": tools, "model_calls": model_calls, "verify_calls": verify_calls,
        "verification": (verification or {}).get("verdict"), "seconds": seconds, "skills": skills_used,
    }


def summarize_results(results: list[dict]) -> dict:
    by_cat: dict[str, dict] = {}
    for r in results:
        if r.get("model_error"):
            continue
        c = by_cat.setdefault(r["category"], {"passed": 0, "total": 0})
        c["total"] += 1
        c["passed"] += int(r["passed"])
    passed = sum(int(r["passed"]) for r in results)
    total = len(results)
    model_errors = [r for r in results if r.get("model_error")]
    valid = total - len(model_errors)   # 模型调用出错的任务说明不了能力，不算进成绩
    v = [r["verification"] for r in results if r.get("verification")]
    return {
        "passed": passed, "total": total, "valid": valid,
        "rate": round(passed / valid, 3) if valid else 0.0,
        "model_errors": len(model_errors),
        "model_error_example": model_errors[0]["error"] if model_errors else "",
        "by_category": by_cat,
        "model_calls": sum(r["model_calls"] + r.get("verify_calls", 0) for r in results),
        "tool_calls": sum(len(r["tools"]) for r in results),
        "seconds": round(sum(r["seconds"] for r in results), 1),
        # 检查员结论和客观打分不一致的次数：检查员本身准不准，也要被评估
        "verifier_disagreements": sum(1 for r in results if r.get("verification") in ("pass", "fail")
                                      and (r["verification"] == "pass") != r["passed"]),
        "verified_tasks": len(v),
    }


def preflight(settings: Settings, llm_factory: Callable[[Settings], Any] | None = None) -> str:
    """正式开始前用同样的设置、同样的工具定义调用一次模型。返回空字符串表示正常，否则是出错原因。"""
    try:
        llm = (llm_factory or _default_llm)(settings)
        llm.chat([{"role": "user", "content": "这是连接检查，请只回复：好"}], ToolRegistry(settings).schemas())
    except Exception as e:  # noqa: BLE001
        return explain_error(f"{type(e).__name__}: {e}")
    return ""


MAX_MODEL_ERRORS_IN_A_ROW = 2


def run_suite(settings: Settings, suite: dict | None = None, ids: list[str] | None = None,
              llm_factory: Callable[[Settings], Any] | None = None,
              on_progress: Callable[[dict], None] | None = None,
              should_stop: Callable[[], bool] | None = None,
              check_first: bool = False, guidance: list[str] | None = None, planning: bool = True,
              lessons: list[str] | None = None, skill_dirs: list[Path] | None = None,
              self_check: bool = True) -> dict:
    """check_first=True：先调用一次模型确认连得上，连不上就不开始（报告里 aborted 写明原因）。
    评估中连续 2 个任务都是模型调用出错，也会停下并写明原因，不会把剩下的任务都白跑一遍。
    guidance：评估时用的“工作心得”；None 表示用户现在生效的那一版（data/improve/active.json）。
    planning=False：关掉任务计划和自我提醒（P2 之前的做法），用来对比计划到底有没有用。
    self_check=False：关掉回答前那一次自查，看她不靠这些规则说得怎么样（规则能不能删）。"""
    suite = suite or load_suite()
    settings = dataclasses.replace(settings, planning=bool(planning))
    if guidance is None:
        from .improve import GuidanceStore
        guidance = GuidanceStore(settings.data_dir).active()["rules"]
    tasks = [t for t in suite["tasks"] if not ids or t["id"] in ids]
    stop = should_stop or (lambda: False)
    started = time.time()
    report: dict[str, Any] = {
        "id": time.strftime("e%Y%m%d-%H%M%S"),
        "started": started,
        "suite_version": suite["version"],
        "model": settings.model,
        "base_url_host": urlparse(settings.base_url).netloc or settings.base_url,
        "runtime": runtime_fingerprint(guidance, planning=bool(planning)),
        "planning": bool(planning),
        "self_check": bool(self_check),
        "guidance": list(guidance),
        "verify": settings.verify,
        "mutation": suite.get("mutation"),
        "results": [],
        "stopped": False,
        "aborted": "",
    }
    if check_first:
        if on_progress:
            on_progress({"index": 0, "total": len(tasks), "current": "检查模型连接", "results": []})
        problem = preflight(settings, llm_factory)
        if problem:
            report["aborted"] = "评估没有开始：用当前设置调用模型失败。" + problem
            tasks = []
    in_a_row = 0
    for i, t in enumerate(tasks):
        if stop():
            report["stopped"] = True
            break
        r = _run_with_progress(t, i, len(tasks), settings, llm_factory, stop, on_progress, report["results"],
                               guidance=guidance, lessons=lessons, skill_dirs=skill_dirs, self_check=self_check)
        report["results"].append(r)
        in_a_row = in_a_row + 1 if r["model_error"] else 0
        if in_a_row >= MAX_MODEL_ERRORS_IN_A_ROW and i + 1 < len(tasks):
            report["aborted"] = (f"评估已停止：连续 {in_a_row} 个任务都是模型调用出错，继续也是白跑。"
                                 + r["error"][len(MODEL_ERROR_PREFIX):])
            break
    # 中途偶尔被限流的任务，最后再补做一次（这时调用节奏已经放慢了）
    if not report["aborted"] and not report["stopped"]:
        by_id = {t["id"]: t for t in tasks}
        for k, r in enumerate(report["results"]):
            if not r["model_error"] or stop():
                continue
            again = _run_with_progress(by_id[r["id"]], k, len(tasks), settings, llm_factory, stop, on_progress,
                                       report["results"], prefix="补做：", guidance=guidance, lessons=lessons,
                                       skill_dirs=skill_dirs, self_check=self_check)
            again["retried"] = True
            report["results"][k] = again
    report["finished"] = time.time()
    report["summary"] = summarize_results(report["results"])
    report["complete"] = not report["aborted"] and len(report["results"]) == len(suite_tasks_count(suite, ids))
    return report


def _run_with_progress(task: dict, i: int, total: int, settings: Settings, llm_factory, stop, on_progress,
                       results: list[dict], prefix: str = "", guidance: list[str] | None = None,
                       lessons: list[str] | None = None, skill_dirs: list[Path] | None = None,
                       self_check: bool = True) -> dict:
    title = prefix + task["title"]

    def tell(current: str) -> None:
        if on_progress:
            on_progress({"index": i, "total": total, "current": current, "results": results})

    def on_wait(seconds: float, attempt: int, reason: str) -> None:
        tell(f"{title}（{reason}，等 {round(seconds)} 秒后第 {attempt} 次重试）")

    tell(title)
    return run_task(task, settings, llm_factory, should_stop=stop, on_wait=on_wait, guidance=guidance, lessons=lessons,
                    skill_dirs=skill_dirs, self_check=self_check)


def suite_tasks_count(suite: dict, ids: list[str] | None) -> list[dict]:
    return [t for t in suite["tasks"] if not ids or t["id"] in ids]


# ---------------------------------------------------------------- 报告

def reports_dir(data_dir: Path) -> Path:
    return data_dir / "evals"


def save_report(report: dict, data_dir: Path) -> Path:
    d = reports_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{report['id']}.json"
    n = 2
    while path.exists():
        path = d / f"{report['id']}-{n}.json"
        n += 1
    report["id"] = path.stem
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def list_reports(data_dir: Path, limit: int = 20) -> list[dict]:
    d = reports_dir(data_dir)
    if not d.exists():
        return []
    out = []
    # 按名字排（时间戳）；同一秒内的第二份叫 xxx-2，要排在 xxx 前面
    def order(p: Path):
        stem, _, n = p.stem.rpartition("-")
        return (stem, int(n)) if stem.count("-") == 1 and n.isdigit() else (p.stem, 1)

    for p in sorted(d.glob("*.json"), key=order, reverse=True)[:limit]:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        out.append({k: r.get(k) for k in ("id", "started", "finished", "model", "runtime", "suite_version",
                                           "summary", "complete", "stopped", "verify", "aborted", "purpose",
                                           "planning", "keeper_model", "self_check", "auto")})
        out[-1]["suite"] = r.get("suite") or "daily"     # daily 能力评估 / memory 记忆考试
        if r.get("crowd"):          # 记忆大考：混进了几条别的记忆，其中几条被误当成常记着、几条没判断完
            scs = (r.get("scenarios") or {}).values()
            out[-1]["crowd"] = r["crowd"]
            out[-1]["noise_core"] = sum(int(x.get("noise_core") or 0) for x in scs)
            out[-1]["core_count"] = sum(int((x.get("core") or {}).get("core") or 0) for x in scs)
    return out


def load_report(data_dir: Path, report_id: str) -> dict | None:
    if not report_id.replace("-", "").isalnum():
        return None
    try:
        return json.loads((reports_dir(data_dir) / f"{report_id}.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def main(argv: list[str] | None = None) -> int:
    from .config import load_settings
    argv = sys.argv[1:] if argv is None else argv
    seed = None
    if "--seed" in argv:
        i = argv.index("--seed")
        try:
            seed = int(argv[i + 1])
        except (IndexError, ValueError):
            print("--seed 后面要跟一个整数（例如 --seed 42）")
            return 2
        del argv[i:i + 2]
    settings = load_settings()
    suite = load_suite(seed=seed)
    print(f"远黛能力评估：{len(suite['tasks'])} 个任务，模型 {settings.model}")

    def progress(p: dict) -> None:
        print(f"[{p['index'] + 1}/{p['total']}] {p['current']} …", flush=True)

    report = run_suite(settings, suite, ids=argv or None, on_progress=progress, check_first=True)
    if report["aborted"]:
        print(report["aborted"])
    for r in report["results"]:
        mark = "✓" if r["passed"] else "✗"
        bad = "；".join(f"{c['check']}：{c['detail']}" for c in r["checks"] if not c["ok"])
        print(f"  {mark} {r['title']}" + (f"（{bad}）" if bad else ""))
    s = report["summary"]
    path = save_report(report, settings.data_dir)
    print(f"\n通过 {s['passed']}/{s['total']}（{s['rate']:.0%}），模型调用 {s['model_calls']} 次，用时 {s['seconds']} 秒")
    print(f"报告：{path}")
    return 0 if s["passed"] == s["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

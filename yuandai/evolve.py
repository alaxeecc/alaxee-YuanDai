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
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .memory import ACTIVE, EPISODE, LESSON, normalize
from .memory_tools import looks_secret
from .usage import as_purpose

MAX_PER_DAY = 5               # 一天最多出几道题
MAX_ATTEMPTS = 3              # 出一道题最多试几次（模型出错、回复看不懂）
CATEGORY = "自己出的题"
CASE_CHECKS = {"answer_contains", "answer_contains_any", "answer_not_contains", "answer_matches", "answer_not_matches",
               "answer_max_chars"}
SIMILAR = 0.8                 # 和已有的题这么像就不重复出
MAX_STUDY_PER_DAY = 3         # 一天最多练几道题（练一道要让模型做好几遍，花钱）
LESSON_TRIES = 2              # 一道题最多试几条方法
REGRESSION_CHECKS = 5         # 学到一条方法后，拿以前做对的几道题验证没变差
STUDY_AGAIN_AFTER = 3 * 86400 # 没学会的题，隔几天再练（那时她学到的别的方法可能已经变了）
MAX_STUDY_TRIES = 2           # 一道题最多练几轮
LESSON_MAX_CHARS = 100

# 每一轮的结果
OK, CORRECTED, UNFINISHED, FAILED, STOPPED_, MODEL_ERROR = "ok", "corrected", "unfinished", "failed", "stopped", "model_error"
SIGNAL_TEXT = {OK: "做好了", CORRECTED: "你指出没做好", UNFINISHED: "没做完", FAILED: "出错了", STOPPED_: "被停下",
               MODEL_ERROR: "模型连不上"}

CASE_PROMPT = """你是远黛的出题员。远黛在下面这次真实对话里没做好，用户指出了问题。
请把它变成一道以后可以反复考远黛的题，检验她以后遇到同样的情况会不会再犯。

要求：
- prompt：考题里对远黛说的话。尽量用用户当时的原话；原话要靠前面的聊天才看得懂的，补成一句自己就能看懂的话。
  不要在 prompt 里透露正确答案，也不要提醒她“注意”什么。
- memories：答这道题需要她记得的关于用户的事，从下面“她记得的”里原样抄；不需要就留空列表。
- checks：程序能自动判断的检查，只能用这几种：
  answer_contains（回答里必须有这些词，列表）、answer_contains_any（至少有其中一个，列表）、
  answer_not_contains（不能有这些词，列表）、answer_matches（符合其中一个正则，列表）、
  answer_not_matches（不能有符合这些正则的说法，列表；比 answer_not_contains 准，例如可以提到妹妹的生日、不能说成是用户的生日）、
  answer_max_chars（不超过多少字，数字）。正则是对去掉空白、星号、反引号并转成小写后的回答匹配的。
  检查要抓住这次犯的错：用这次的错误回答去判，至少一项不通过；用正确的回答去判，全部通过。
  只查关键的事实和要求，正确答案换个说法也要能通过；词尽量短（“杭州”而不是“现在住在杭州”）。
- reference：一个正确的回答（用来核对检查写得对不对）。
- title：十个字以内的题目名。
- 这次的问题程序判断不了（例如只是语气不好、文件改得好不好、要看图），就只输出 {{"skip": "原因"}}。

只输出一个 JSON 对象，不要输出其他文字：
{{"title": "...", "prompt": "...", "memories": [], "checks": [{{"answer_contains": ["..."]}}], "reference": "..."}}

## 这次的对话
用户：{user}
远黛（没做好的回答）：{answer}

## 用户指出的问题
问题：{problem}
用户的原话：{evidence}

## 她记得的关于用户的事
{memories}"""


LESSON_PROMPT = """你在教远黛。远黛平时用的模型在下面这道题上做不对——这道题是她从一次真实的失误里自己出的
（用户当时指出了问题）。请总结一条“做事方法”，让她以后遇到**同一类**情况能做对。

要求：
- 一句话（{max_chars} 字以内），写清楚“什么情况下 → 怎么做”。
- 要通用：写方法和习惯，**不要写这道题的答案、人名、数字和具体的词**（程序会拒绝，而且以后换个说法就没用了）。
- 针对她错的根本原因；不要迎合检查的字面形式，不要让她因此变得啰嗦或过分保守。
- 不要和她已经学到的重复；已经有类似的一条却没起作用，就写得更具体、更容易照做。
只输出一个 JSON 对象，不要输出其他文字：
{{"lesson": "……", "why": "她错在哪（一句话，给用户看）"}}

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
{retry}"""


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
    return OK


def _bigrams(text: str) -> set[str]:
    t = normalize(text)
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def similar(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


class Evolver:
    def __init__(self, data_dir: Path, llm_getter: Callable[[], Any], memory_getter: Callable[[], Any] | None = None):
        self.root = Path(data_dir) / "evolve"
        self.llm_getter = llm_getter
        self.memory_getter = memory_getter
        self._lock = threading.RLock()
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
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
        tmp.replace(path)

    def _state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_state(self, st: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state_path)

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
                       "user": str(t.get("user") or "")[:200], "answer": str(t.get("assistant") or "")[:300]}
                if fb:
                    rec.update(problem=fb["problem"], evidence=fb["evidence"])
                    pending.append({"t": rec["t"], "task_id": rec["task_id"], "user": str(t.get("user") or "")[:1500],
                                    "answer": str(t.get("assistant") or "")[:1500], "problem": fb["problem"],
                                    "evidence": fb["evidence"], "attempts": 0})
                self._append(self.outcomes_path, rec)
                recorded.append(rec)
            st["pending"] = pending[-50:]
            self._save_state(st)
            return recorded

    def scorecard(self, days: int = 7, now: float | None = None) -> dict:
        """最近 days 天的真实成绩。同一轮先记了“做好了”、后来又被指出做错的，以后来的为准。"""
        now = now or time.time()
        latest: dict[tuple, dict] = {}
        for o in self._read_jsonl(self.outcomes_path):
            if now - float(o.get("t") or 0) <= days * 86400:
                latest[(o.get("t"), o.get("user"))] = o
        counts = {k: 0 for k in SIGNAL_TEXT}
        for o in latest.values():
            counts[o.get("signal", OK) if o.get("signal") in counts else OK] += 1
        valid = sum(counts.values()) - counts[MODEL_ERROR]
        return {"days": days, "total": sum(counts.values()), "valid": valid, "counts": counts,
                "rate": round(counts[OK] / valid, 3) if valid else None}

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
                if made_today >= MAX_PER_DAY:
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
        facts = [m for m in mems if m.status == ACTIVE and m.kind not in (LESSON, EPISODE)][-60:]
        return "\n".join(f"- {m.content}" for m in facts) or "（没有）"

    def _make_one(self, item: dict, now: float) -> tuple[dict | None, str]:
        from .memory_keeper import _parse_json
        prompt = CASE_PROMPT.format(user=item["user"], answer=item["answer"] or "（没有回答）", problem=item["problem"],
                                    evidence=item["evidence"], memories=self._memories_text())
        llm = self.llm_getter()
        resp = as_purpose("自己出题", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")
        if data.get("skip"):
            return None, "这次的问题程序判断不了：" + str(data["skip"])[:150]
        return check_case(data, item, self.cases(), now)

    # ---------- 用自己的题考一遍 ----------
    def suite(self) -> dict:
        tasks = [c["task"] for c in self.cases()]
        h = hashlib.sha256(json.dumps(tasks, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:8]
        return {"version": f"own-{len(tasks)}-{h}", "tasks": tasks, "path": str(self.cases_path)}

    def record_run(self, report: dict) -> None:
        """一次“用自己的题考一遍”的结果记到每道题上：考过几次、过了几次、最近一次过没过。"""
        res = {r["id"]: r for r in report.get("results") or [] if not r.get("model_error")}
        if not res:
            return
        with self._lock:
            cs = self.cases(active_only=False)
            for c in cs:
                r = res.get(c["task"]["id"])
                if r is None:
                    continue
                c["runs"] = int(c.get("runs") or 0) + 1
                c["passes"] = int(c.get("passes") or 0) + int(bool(r["passed"]))
                c["last_passed"] = bool(r["passed"])
                c["last_run"] = report.get("started") or time.time()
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
              lessons_getter: Callable[[], list[str]], adopt: Callable[[str, str], str],
              strong_runner: Callable[[dict, list[str]], dict] | None = None, teacher_label: str = "",
              should_stop: Callable[[], bool] | None = None, notify: Callable[[str], None] | None = None,
              now: float | None = None, limit: int | None = None) -> list[dict]:
        """练她自己的题。返回这次学会的（changes 记录）。

        runner(task, lessons) / strong_runner(task, lessons)：用平时的模型 / 强模型做一道题（evals.run_task 的结果）；
        teacher_llm：写方法的模型（有强模型就是强模型）；adopt(lesson, evidence) → 记进记忆后的编号（失败返回空字符串）；
        should_stop：用户开始说话了就停；notify(一句话)：学会了告诉用户。"""
        if not self._lock.acquire(blocking=False):
            return []
        stop = should_stop or (lambda: False)
        self.running = True
        learned: list[dict] = []
        try:
            now = now or time.time()
            room = MAX_STUDY_PER_DAY - self.studied_today(now)
            todo = self.to_study(now)[:max(0, min(room, limit if limit is not None else room))]
            for case in todo:
                if stop():
                    break
                self._set_progress(f"在练：{case['task']['title']}")
                try:
                    outcome = self._study_one(case, runner, strong_runner, teacher_llm, teacher_label,
                                              lessons_getter, adopt, stop)
                except _Abort as e:            # 模型连不上 / 你开始说话了：这道题不算练过，下次再来
                    self._finish_study(error=str(e))
                    return learned
                except Exception as e:  # noqa: BLE001 — 一道题出错不影响别的
                    outcome = {"result": "error", "note": _explain(e)}
                self._record_study(case, outcome, now)
                if outcome.get("change"):
                    learned.append(outcome["change"])
                    if notify:
                        try:
                            notify(outcome["change"]["notice"])
                        except Exception:  # noqa: BLE001
                            pass
            self._finish_study()
            return learned
        finally:
            self.running = False
            self._set_progress("")
            self._lock.release()

    def _study_one(self, case, runner, strong_runner, teacher_llm, teacher_label, lessons_getter, adopt, stop) -> dict:
        task = case["task"]
        current = list(lessons_getter())

        def run(fn, t, lessons) -> dict:
            r = fn(t, lessons)
            if r.get("model_error"):
                raise _Abort("模型没接上：" + str(r.get("error") or "")[:150])
            if stop() or r.get("status") == "stopped":
                raise _Abort("你开始和她说话了，先停下")
            return r

        weak = run(runner, task, current)
        if weak["passed"]:
            return {"result": "already", "note": "带着现在学到的方法，平时用的模型已经能做对"}
        example, example_from, strong_ok = "", "", None
        if strong_runner is not None:
            self._set_progress(f"在练：{task['title']}（强模型示范）")
            strong = run(strong_runner, task, current)
            strong_ok = bool(strong["passed"])
            if strong_ok:
                example, example_from = strong["answer"], f"{teacher_label or '强模型'}做对的回答"
        if not example:
            example, example_from = case.get("reference") or "", "出题时核对过的正确回答"
        from .improve import leaks, task_specifics
        specifics = task_specifics({"tasks": [task]})
        tried: list[str] = []
        last_problem = ""
        for _ in range(LESSON_TRIES):
            if stop():
                raise _Abort("你开始和她说话了，先停下")
            self._set_progress(f"在练：{task['title']}（总结方法）")
            lesson, why, problem = self._write_lesson(teacher_llm, case, weak, example, example_from, current, tried,
                                                      last_problem, specifics, leaks)
            if not lesson:
                last_problem = problem
                continue
            tried.append(lesson)
            self._set_progress(f"在练：{task['title']}（带着新方法再做一遍）")
            again = run(runner, task, current + [lesson])
            if not again["passed"]:
                last_problem = "带着这条方法再做还是没通过：" + _failed_text(again)
                continue
            checked, broke = self._regression(case, runner, current, lesson, run)
            if broke:
                last_problem = f"这条方法让以前做对的“{broke}”变差了"
                continue
            mid = adopt(lesson, f"自己练习“{task['title']}”时学到的（那次的问题：{case.get('problem', '')}）")
            if not mid:
                return {"result": "not_learned", "note": "这条方法没能记进记忆（可能和否定过的重复）", "lesson": lesson}
            change = {"id": f"chg-{int(time.time() * 1000)}", "at": time.time(), "kind": "lesson", "memory_id": mid,
                      "content": lesson, "why": why, "case_id": case["id"], "case_title": task["title"],
                      "teacher": teacher_label if strong_ok else "她自己（对照正确回答）",
                      "strong_passed": strong_ok, "checked": checked,
                      "notice": f"我练了“{task['title']}”那道题，学会了：{lesson}"}
            self._append(self.changes_path, change)
            return {"result": "learned", "note": why, "lesson": lesson, "change": change}
        return {"result": "not_learned", "note": last_problem or "没总结出有用的方法", "tried": tried,
                "strong_passed": strong_ok}

    def _regression(self, case, runner, current, lesson, run) -> tuple[int, str]:
        """以前做对的几道题带着新方法重做；没过的再不带新方法做一次——不带也没过，说明是那道题本身不稳，不怪新方法。"""
        others = [c for c in self.cases() if c["id"] != case["id"] and _passing(c)][-REGRESSION_CHECKS:]
        for c in others:
            self._set_progress(f"在练：{case['task']['title']}（验证“{c['task']['title']}”没变差）")
            if run(runner, c["task"], current + [lesson])["passed"]:
                continue
            if run(runner, c["task"], current)["passed"]:
                return len(others), c["task"]["title"]
        return len(others), ""

    def _write_lesson(self, llm, case, weak, example, example_from, current, tried, last_problem, specifics,
                      leaks) -> tuple[str, str, str]:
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
            lessons="\n".join(f"- {x}" for x in current[-30:]) or "（还没有）", retry=retry)
        resp = as_purpose("自己练习", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")
        lesson = " ".join(str(data.get("lesson") or "").split())
        why = " ".join(str(data.get("why") or "").split())[:120]
        if not lesson:
            return "", "", "没写出方法"
        if len(lesson) > LESSON_MAX_CHARS * 1.5:
            return "", "", "写得太长了"
        bad = leaks(lesson, specifics)
        if bad:
            return "", "", "写进了这道题的答案：" + "、".join(bad[:3])
        if looks_secret(lesson):
            return "", "", "像是密钥"
        for old in current + tried:
            if similar(lesson, old) >= SIMILAR:
                return "", "", "和已经学到的一条几乎一样"
        return lesson, why, ""

    def _record_study(self, case: dict, outcome: dict, now: float) -> None:
        with self._lock:
            cs = self.cases(active_only=False)
            for c in cs:
                if c["id"] == case["id"]:
                    prev = c.get("study") or {}
                    c["study"] = {"result": outcome["result"], "note": str(outcome.get("note") or "")[:200],
                                  "lesson": outcome.get("lesson", ""), "at": time.time(),
                                  "tries": int(prev.get("tries") or 0) + 1,
                                  "strong_passed": outcome.get("strong_passed",
                                                               (outcome.get("change") or {}).get("strong_passed"))}
            self._write_jsonl(self.cases_path, cs)
            st = self._state()
            st["studied"] = ((st.get("studied") or []) + [{"case": case["id"], "at": now,
                                                          "result": outcome["result"]}])[-50:]
            self._save_state(st)

    def _set_progress(self, text: str) -> None:
        self.progress = text

    def _finish_study(self, error: str = "") -> None:
        st = self._state()
        st.update(last_study=time.time(), study_error=error)
        self._save_state(st)

    def undo(self, change_id: str, negate: Callable[[str, str], Any]) -> dict:
        """撤回她自己学的一条：在记忆里否定它（原文保留），记下撤回的时间。"""
        with self._lock:
            cs = self.changes()
            for c in cs:
                if c.get("id") == change_id:
                    if not c.get("undone"):
                        negate(c["memory_id"], "撤回了她自己练习时学到的这条")
                        c["undone"] = time.time()
                        self._write_jsonl(self.changes_path, cs)
                    return c
        raise KeyError(change_id)

    def status(self) -> dict:
        st = self._state()
        return {"pending": len(st.get("pending") or []), "running": self.running, "last_run": st.get("last_run"),
                "last_error": st.get("last_error", ""), "skipped": (st.get("skipped") or [])[-10:],
                "progress": getattr(self, "progress", ""), "to_study": len(self.to_study()),
                "studied_today": self.studied_today(), "max_study_per_day": MAX_STUDY_PER_DAY,
                "last_study": st.get("last_study"), "study_error": st.get("study_error", "")}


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
    if any(not isinstance(c, dict) or len(c) != 1 or next(iter(c)) not in CASE_CHECKS for c in checks):
        return None, "用了程序判断不了的检查"
    for c in checks:
        kind, arg = next(iter(c.items()))
        if kind == "answer_max_chars":
            if not isinstance(arg, int) or arg <= 0:
                return None, "字数检查写得不对"
        elif not isinstance(arg, list) or not arg or not all(isinstance(x, (str, int, float)) and str(x) for x in arg):
            return None, "检查项要写成列表"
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
    return {"id": cid, "created": now, "status": ACTIVE, "task": task, "reference": reference[:1500],
            "from": {"t": item.get("t"), "task_id": item.get("task_id", "")}, "problem": item["problem"],
            "evidence": item["evidence"], "bad_answer": (item.get("answer") or "")[:800],
            "runs": 0, "passes": 0, "last_passed": None}, ""


def _passing(c: dict) -> bool | None:
    """这道题她现在会不会：看最近的一次——“用自己的题考一遍”的结果，或者练习时做没做对。都没有：None。"""
    study = c.get("study") or {}
    run_at, study_at = float(c.get("last_run") or 0), float(study.get("at") or 0)
    if study_at > run_at and study.get("result") in ("learned", "already", "not_learned"):
        return study["result"] != "not_learned"
    return c.get("last_passed")


class _Abort(Exception):
    """这次练习要整个停下（模型连不上、你开始说话了）。"""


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
            "passes": c.get("passes", 0), "last_passed": c.get("last_passed"),
            "study": {k: (c.get("study") or {}).get(k) for k in ("result", "note", "lesson", "at", "strong_passed")}
            if c.get("study") else None}


def brief_change(c: dict, memory_status: str = "") -> dict:
    """memory_status：这条方法在记忆里现在的状态（用户在记忆页否定了，也算撤回了）。"""
    return {"id": c["id"], "at": c.get("at"), "content": c.get("content", ""), "why": c.get("why", ""),
            "case_title": c.get("case_title", ""), "teacher": c.get("teacher", ""), "checked": c.get("checked", 0),
            "notice": c.get("notice", ""), "undone": bool(c.get("undone")) or (memory_status not in ("", ACTIVE))}


__all__ = ["Evolver", "check_case", "signal_of", "brief_case", "brief_change", "SIGNAL_TEXT", "CATEGORY"]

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

以后的步骤（强模型教弱模型、自己造工具、每天复盘）都拿这两样当依据：新做法在她自己的题上不变差、真实成绩不下降才留下。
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

    def status(self) -> dict:
        st = self._state()
        return {"pending": len(st.get("pending") or []), "running": self.running, "last_run": st.get("last_run"),
                "last_error": st.get("last_error", ""), "skipped": (st.get("skipped") or [])[-10:]}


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


def _skip(item: dict, why: str) -> dict:
    return {"t": item.get("t"), "problem": item.get("problem", ""), "why": why[:200], "at": time.time()}


def _explain(e: Exception) -> str:
    from .memory_keeper import _explain as keeper_explain
    return keeper_explain(e)


def brief_case(c: dict) -> dict:
    return {"id": c["id"], "title": c["task"]["title"], "prompt": c["task"]["prompt"], "problem": c.get("problem", ""),
            "evidence": c.get("evidence", ""), "created": c.get("created"), "runs": c.get("runs", 0),
            "passes": c.get("passes", 0), "last_passed": c.get("last_passed")}


__all__ = ["Evolver", "check_case", "signal_of", "brief_case", "SIGNAL_TEXT", "CATEGORY"]

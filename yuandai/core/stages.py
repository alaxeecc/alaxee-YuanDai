"""每个任务一本“分段账”：六段各做了什么、花了多久、用了 / 跳过（为什么）/ 失败（为什么）。

为什么要有（docs/PLAN_AGENT_CORE.md）：以前只记事件流水（model.responded、tool.finished……），哪一段没起作用要靠人翻流水去拼；
记忆那次就是“代码在、却没真正用上”，过了很久才发现。分段记账以后，每个任务都能一眼看出：
她理解成了什么、放进了几条记忆、有没有计划、做了几步、自检拦下了什么、最后交出去的是什么。

规则：
- 只记程序看到的事实（IoT-items-of-thoughts 借来的：事实由程序写，不让模型说）。
- 记账出错不能影响她做事（每个方法都吞掉自己的异常），但也不能悄悄坏：出错时记进程序记录。
- 一段没走到 = outcome 空 → 汇总时写“没走到”，不当成“跳过”。
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Iterator

UNDERSTAND, RECALL, PLAN, ACT, CHECK, REPORT = "understand", "recall", "plan", "act", "check", "report"
STAGES = (UNDERSTAND, RECALL, PLAN, ACT, CHECK, REPORT)
WORD = {UNDERSTAND: "理解", RECALL: "取记忆", PLAN: "计划", ACT: "执行", CHECK: "自检", REPORT: "汇报"}
USED, SKIPPED, FAILED = "used", "skipped", "failed"
MAX_LIST = 12

# 自检里每种提醒的白话（agent._run 交差前那一串）
ASK_WORD = {
    "promise": "答应了以后做却没安排", "claims": "说做过却没用工具", "unbacked": "话对不上记录",
    "meta": "提到他没看过的上一版", "unfinished": "计划没做完", "bench": "副本没合并回去",
    "verify": "验收没验完", "repair": "检查员说不对、改一次",
}
GRADE_WORD = {"important": "要紧", "hard": "复杂", "normal": "一般", "easy": "简单"}


def _quiet(fn):
    """记账本身出错：吞掉，记进程序记录（一小时同一种只记一次，checkup.fell_back）。"""
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa: BLE001
            try:
                from ..checkup import fell_back
                fell_back("core.stages", e)
            except Exception:  # noqa: BLE001
                pass
            return None
    run.__name__ = fn.__name__
    run.__doc__ = fn.__doc__
    return run


class Ledger:
    def __init__(self, resumed: bool = False, clock=time.time):
        self.clock = clock
        self.t0 = clock()
        self.resumed = resumed
        self.rows: dict[str, dict[str, Any]] = {s: {} for s in STAGES}
        self.ms: dict[str, float] = {s: 0.0 for s in STAGES}

    # ------------------------------------------------------------ 记
    @contextmanager
    def time(self, stage: str) -> Iterator[None]:
        """这一段花的时间（可以进出多次，累加）。里面抛出的异常照常往外抛，这一段记成失败。"""
        t = time.perf_counter()
        try:
            yield
        except BaseException as e:
            if not isinstance(e, (KeyboardInterrupt, SystemExit, GeneratorExit)) and type(e).__name__ != "StreamAbandoned":
                self.fail(stage, f"{type(e).__name__}: {str(e)[:160]}")
            raise
        finally:
            self.ms[stage] = self.ms.get(stage, 0.0) + (time.perf_counter() - t) * 1000

    @_quiet
    def note(self, stage: str, **data) -> None:
        """记几样这一段的事实；第一次记 = 这一段用上了。"""
        row = self.rows[stage]
        row.update({k: v for k, v in data.items() if v not in (None, "", [], {})})
        row.setdefault("outcome", USED)

    @_quiet
    def add(self, stage: str, key: str, n: int = 1) -> None:
        row = self.rows[stage]
        row[key] = int(row.get(key) or 0) + n
        row.setdefault("outcome", USED)

    @_quiet
    def push(self, stage: str, key: str, item: Any) -> None:
        row = self.rows[stage]
        items = row.setdefault(key, [])
        if len(items) < MAX_LIST:
            items.append(item)
        row.setdefault("outcome", USED)

    @_quiet
    def skip(self, stage: str, why: str) -> None:
        """这一段这次不用（为什么）。已经用过 / 失败过的不改。"""
        row = self.rows[stage]
        if not row.get("outcome"):
            row["outcome"], row["why"] = SKIPPED, why

    @_quiet
    def fail(self, stage: str, why: str) -> None:
        row = self.rows[stage]
        row["outcome"], row["why"] = FAILED, why[:200]

    # ------------------------------------------------------------ 读
    def outcome(self, stage: str) -> str:
        return str(self.rows[stage].get("outcome") or "")

    @_quiet
    def summary(self) -> dict:
        """→ core.stages 事件的内容：{stages: {段: {outcome, ms, ...}}, s, resumed?}。"""
        out = {}
        for s in STAGES:
            row = dict(self.rows[s])
            row["outcome"] = row.get("outcome") or "none"
            row["ms"] = int(self.ms.get(s, 0.0))
            out[s] = row
        return {"stages": out, "s": round(self.clock() - self.t0, 1), **({"resumed": True} if self.resumed else {})}

    @_quiet
    def brief(self) -> list[dict]:
        """回答下面 ⓘ 里那一行：[{k: 段, name: 理解, text: 一句白话, outcome}]。"""
        return [{"k": s, "name": WORD[s], "text": self._text(s), "outcome": self.rows[s].get("outcome") or "none"}
                for s in STAGES]

    def _text(self, s: str) -> str:
        r = self.rows[s]
        if r.get("outcome") == FAILED:
            return "出错：" + str(r.get("why") or "")
        if r.get("outcome") == SKIPPED:
            return str(r.get("why") or "这次不用")
        if not r.get("outcome"):
            return "没走到"
        bits: list[str] = []
        if s == UNDERSTAND:
            if r.get("grade"):
                bits.append(f"算{GRADE_WORD.get(r['grade'], r['grade'])}的事")
            if r.get("images"):
                bits.append(f"看了 {r['images']} 张图")
            if r.get("files"):
                bits.append(f"读了 {r['files']} 个文件")
            if r.get("stronger"):
                bits.append(f"换更强的 {r['stronger']}")
            if r.get("added"):
                bits.append(f"中途补充 {r['added']} 句")
        elif s == RECALL:
            if "picked" in r:
                bits.append(f"放进 {r['picked']} 条" + (f"（共 {r['total']} 条）" if r.get("total") else ""))
            if r.get("more"):
                bits.append(f"做着又找了 {r['more']} 次")
            if r.get("turns"):
                bits.append(f"带着最近 {r['turns']} 轮对话")
        elif s == PLAN:
            if r.get("steps"):
                bits.append(f"{r['steps']} 步" + (f"，做完 {r['done']}" if r.get("done") is not None else ""))
            if r.get("checks"):
                bits.append(f"验收 {r['checks']} 条")
            if r.get("updates") and not r.get("steps"):
                bits.append(f"改了 {r['updates']} 次")
        elif s == ACT:
            bits.append(f"问模型 {r.get('calls', 0)} 次")
            if r.get("tools"):
                bits.append(f"用工具 {r['tools']} 次" + (f"（{r['tool_errors']} 次出错）" if r.get("tool_errors") else ""))
            if r.get("switched"):
                bits.append(f"换过 {r['switched']} 次模型")
        elif s == CHECK:
            asks = r.get("asks") or []
            if asks:
                bits.append("提醒自己：" + "、".join(dict.fromkeys(ASK_WORD.get(a, a) for a in asks)))
            elif r.get("gates") == "passed":
                bits.append("交差前几道关都过了")
            if r.get("stepbacks"):
                bits.append(f"退一步看 {r['stepbacks']} 次")
            if r.get("verdict"):
                bits.append(f"检查员：{r['verdict']}")
            if r.get("repairs"):
                bits.append(f"改了 {r['repairs']} 次")
        elif s == REPORT:
            bits.append(str(r.get("status_text") or "答完"))
            if r.get("media"):
                bits.append("、".join(r["media"]))
        return " · ".join(b for b in bits if b) or "用了"

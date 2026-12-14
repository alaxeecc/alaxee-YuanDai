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
    "promise": "后续任务未安排", "claims": "操作缺少工具记录", "unbacked": "回复与记录不符",
    "meta": "提及未展示的草稿", "unfinished": "计划未完成", "bench": "副本未合并",
    "verify": "验收未完成", "repair": "检查未通过，需修正",
}
GRADE_WORD = {"important": "重要", "hard": "复杂", "normal": "一般", "easy": "简单"}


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
            return str(r.get("why") or "已跳过")
        if not r.get("outcome"):
            return "未执行"
        bits: list[str] = []
        if s == UNDERSTAND:
            if r.get("grade"):
                bits.append(f"任务分类：{GRADE_WORD.get(r['grade'], r['grade'])}")
            if r.get("images"):
                bits.append(f"图片 {r['images']} 张")
            if r.get("files"):
                bits.append(f"文件 {r['files']} 个")
            if r.get("stronger"):
                bits.append(f"切换至 {r['stronger']}")
            if r.get("added"):
                bits.append(f"中途补充 {r['added']} 句")
        elif s == RECALL:
            if "picked" in r:
                bits.append(f"选入 {r['picked']} 条" + (f"（共 {r['total']} 条）" if r.get("total") else ""))
            if r.get("more"):
                bits.append(f"追加检索 {r['more']} 次")
            if r.get("turns"):
                bits.append(f"最近 {r['turns']} 轮对话")
        elif s == PLAN:
            if r.get("steps"):
                bits.append(f"共 {r['steps']} 步" + (f"，已完成 {r['done']} 步" if r.get("done") is not None else ""))
            if r.get("checks"):
                bits.append(f"验收 {r['checks']} 条")
            if r.get("updates") and not r.get("steps"):
                bits.append(f"更新 {r['updates']} 次")
        elif s == ACT:
            bits.append(f"执行阶段调用模型 {r.get('calls', 0)} 次")
            if r.get("tools"):
                bits.append(f"工具调用 {r['tools']} 次" + (f"（{r['tool_errors']} 次失败）" if r.get("tool_errors") else ""))
            if r.get("switched"):
                bits.append(f"切换模型 {r['switched']} 次")
        elif s == CHECK:
            asks = r.get("asks") or []
            if asks:
                bits.append("检查提示：" + "、".join(dict.fromkeys(ASK_WORD.get(a, a) for a in asks)))
            elif r.get("gates") == "passed":
                bits.append("基本检查通过")
            if r.get("stepbacks"):
                bits.append(f"复核 {r['stepbacks']} 次")
            if r.get("verdict"):
                bits.append(f"结果核对：{r['verdict']}")
            if r.get("repairs"):
                bits.append(f"修正 {r['repairs']} 次")
        elif s == REPORT:
            bits.append(str(r.get("status_text") or "回复完成"))
            if r.get("media"):
                bits.append("、".join(r["media"]))
        return " · ".join(b for b in bits if b) or "已执行"

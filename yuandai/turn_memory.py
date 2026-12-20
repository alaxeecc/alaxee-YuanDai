"""本轮提示的只读判定。只处理实际选中的记录，不另读记忆，也不推断模型采用了哪条。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .memory import ACTIVE, Memory, plan_date_passed


@dataclass(frozen=True)
class Decision:
    memory_id: str
    use: str
    reason: str
    limit: int = 0

    def note(self) -> str:
        if self.limit:
            return f"（照这条：这次回答 {self.limit} 字以内，他这次明确要详细的除外）"
        return ""


@dataclass(frozen=True)
class TurnMemory:
    decisions: tuple[Decision, ...] = ()
    failure: str = ""
    related_facts: tuple[str, ...] = ()

    @property
    def limit(self) -> int:
        return min((d.limit for d in self.decisions if d.limit > 0), default=0)

    def audit(self) -> dict:
        # 任务账本只记计数，不再复制记忆正文、编号或异常原文。
        return {"uses": dict(Counter(d.use for d in self.decisions)),
                "reasons": dict(Counter(d.reason for d in self.decisions)),
                "limit": self.limit, "failure": self.failure}


def decide(chosen: list[Memory], *, asks: set[str], limits: dict[str, int], now: float,
           lessons=(), episodes=(), mine=(), known=(), denied=()) -> TurnMemory:
    decisions = []
    for m in chosen:
        if m.status != ACTIVE:
            decision = Decision(m.id, "history", "inactive")
        elif m.source != "user_stated":
            decision = Decision(m.id, "reference", "not_stated")
        elif m.kind == "event" or plan_date_passed(m, now):
            decision = Decision(m.id, "history", "event" if m.kind == "event" else "past_plan")
        elif m.id in asks:
            decision = Decision(m.id, "requirement", "indexed", limits.get(m.id, 0))
        else:
            decision = Decision(m.id, "background", "stated")
        decisions.append(decision)
    # 和格式化器的旧分区一致：有专门给她的要求时，普通喜好仍在背景区。
    if not any(d.use == "requirement" for d in decisions):
        decisions = [Decision(m.id, "preference", "default")
                     if d.use == "background" and m.kind == "preference" else d
                     for m, d in zip(chosen, decisions)]
    for rows, use, reason in ((lessons, "reference", "lesson"), (episodes, "history", "episode"),
                              (mine, "background", "self"), (known, "reference", "knowledge"),
                              (denied, "history", "inactive")):
        decisions.extend(Decision(m.id, use, reason) for m in rows)
    return TurnMemory(tuple(decisions))

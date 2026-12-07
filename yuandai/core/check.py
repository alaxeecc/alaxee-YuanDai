"""自检（内核第 5 段）：她说“好了”、准备交差之前，按顺序过一遍几道关，哪道没过就提醒她一次、接着做。

以前这一串写在 agent._run 里（六个 if，每个都是“记事件、补一句提醒、存检查点、continue”），看不出有哪几道、先后是什么。
现在每道关是一个函数，按 GATES 的顺序问；第一道拦下的返回一个 Ask，agent 照着做（显示她这一版的话、补提醒、记事件），
每道关只问一次（LoopWatch 上的旗子），问过还不对的照样交差——自检是提醒，不是死循环。

顺序（和以前一样）：
1. 话要有凭证（honesty）：答应了以后做却没安排（promise）、说做过却没用工具（claims）、话对不上这一轮的工具记录（unbacked）
2. 修正过的回答提“上一版”（meta）——他没看过上一版
3. 计划里还有没做完的步骤（unfinished）
4. 副本里改了还没合并回他的项目（bench）
5. 验收没验完 / 没过 / 改过要重验（verify，最多问 VERIFY_ASKS 次）
之后才是检查员（verify.verify，agent._run 里）：动过手的、技能有完成标准的才查。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Ask:
    kind: str                                   # 记进分段账的种类（stages.ASK_WORD）
    prompt: str                                 # 补给她的那句（已经包好“这条不是他发的”）
    events: list[tuple[str, dict]] = field(default_factory=list)
    show: str = "if_answer"                     # 她这一版的话怎么显示成“想法”：always / if_answer
    steps: list[tuple[str, dict]] = field(default_factory=list)   # 另外要显示的步骤（验收进度）
    kinds: list[str] = field(default_factory=list)                # 这一问里包含的几种（话要有凭证一次可以问几样）


@dataclass
class Turn:
    """自检看的东西。"""
    agent: Any
    run: Any
    answer: str
    messages: list[dict]
    stopped: Callable[[], bool]
    at_cap: bool = False

    @property
    def open(self) -> bool:
        return not self.stopped() and not self.at_cap


def honesty(t: Turn) -> Ask | None:
    from ..agent import aside, honesty_reminder
    found = t.agent._honesty_check(t.answer, t.messages) if t.open else {}
    if not found:
        return None
    t.agent._watch.promise_asked = True
    events, kinds = [], []
    for kind, event, word in (("ahead", "answer.promise_check", "promise"), ("claims", "answer.claim_check", "claims")):
        if found.get(kind):
            events.append((event, {"phrases": found[kind]}))
            kinds.append(word)
    if found.get("unbacked"):
        t.agent._watch.evidence_asked = True
        events.append(("answer.evidence_check", {"found": found["unbacked"],
                                                 "did": [e["name"] for e in found["log"]][:30]}))
        kinds.append("unbacked")
    return Ask("honesty", aside(honesty_reminder(found)), events, show="always", kinds=kinds)


def evidence_left(t: Turn) -> None:
    """问过一次“话要有凭证”以后的回答：还对不上就记下来（只记不再拦）。"""
    from ..honesty import unbacked
    w = t.agent._watch
    if w.evidence_asked and not t.stopped():
        w.evidence_asked = False
        still = unbacked(t.answer, t.agent._turn_log(t.messages))
        if still:
            t.run.event("answer.evidence_left", found=still)


def meta(t: Turn) -> Ask | None:
    from ..agent import META_LEAK, META_PROMPT
    w = t.agent._watch
    if not (w.repaired and not w.meta_asked and META_LEAK.search(t.answer or "") and not t.stopped()
            and not getattr(t.agent, "_spoken_this_step", False)):
        return None
    w.meta_asked = True
    return Ask("meta", META_PROMPT, [("answer.meta_check", {"found": META_LEAK.search(t.answer).group(0)})],
               show="always", kinds=["meta"])


def unfinished(t: Turn) -> Ask | None:
    from ..agent import aside
    from ..planning import unfinished_prompt
    a = t.agent
    if not (a.planning and a._plan.open_steps() and not a._watch.unfinished_asked and t.open):
        return None
    a._watch.unfinished_asked = True
    return Ask("unfinished", aside(unfinished_prompt(a._plan)),
               [("plan.unfinished", {"steps": [s["text"] for s in a._plan.open_steps()]})], kinds=["unfinished"])


def bench(t: Turn) -> Ask | None:
    from ..agent import aside
    a = t.agent
    wb = getattr(a.tools, "workbench", None)
    note = wb.unmerged_note(t.run.task_id) if wb is not None and not a._watch.bench_asked else ""
    if not (note and t.open):
        return None
    a._watch.bench_asked = True
    return Ask("bench", aside(note), [("workbench.unmerged", {"note": note[:400]})], kinds=["bench"])


def acceptance(t: Turn) -> Ask | None:
    from ..agent import aside
    from ..planning import verify_prompt
    a = t.agent
    if not (a._needs_verifying() and t.open):
        return None
    a._watch.verify_asks += 1
    n = a._watch.verify_asks
    return Ask("verify", aside(verify_prompt(a._plan, n)),
               [("checks.asked", {"n": n, "summary": a._plan.check_summary(),
                                  "open": [c["text"] for c in a._plan.open_checks()]})],
               steps=[("checking", {"n": n, **a._plan.check_summary()})], kinds=["verify"])


GATES: tuple[Callable[[Turn], Ask | None], ...] = (honesty, meta, unfinished, bench, acceptance)


def next_ask(t: Turn) -> Ask | None:
    """按顺序过关：第一道拦下的 → Ask；都过了 → None（接着是检查员）。"""
    for gate in GATES:
        ask = gate(t)
        if ask is not None:
            return ask
        if gate is honesty:
            evidence_left(t)
    return None

"""主动提议的历史和去重（P1 · Proposal 规矩，12-08 能力清单第 3 条）。

他定：主动建议要有历史和去重——**拒绝过的不再提（除非情况真变了，并说清变了什么）**；省得打扰他。

做法（照 memory 的 correction.same 教义：程序认“一字不差”，换了说法的靠她自己对）：
- 她要向他提议一件事（建议、提议、“要不要我……”）先调 `propose` 记一笔；他答复了（可以 / 不用）再调一次记结果。
- 程序按**归一化后完全相同**认同一件事：上次被拒绝、这次没写 `changed` → 不收，回执里带他拒绝的原因；
  写了 `changed`（这次变了什么）才收，记录里带上——重新提必须说清变了什么。
- 每次提议的回执都附**最近被拒绝的几件**（什么事、什么原因、哪天），她换个说法提之前先自己对一眼。
- 同一件事 7 天内已经提过、还没答复的：不重复记，让她等答复，别同一句刷屏。

存储：`data/proposals.jsonl`。和 improve.py 的“工作心得提议”是两回事：
那边改的是系统提示里的做事规则（要评估、要批准）；这边说的是她嘴里向他提的建议。
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

TOOL_NAME = "propose"
KEEP = 200                 # 记录最多留多少条（读最近的）
OPEN_DAYS = 7              # 提了没答复的：这么多天内算“已经提过”
MAX_WHAT = 200             # 一句话最多多少字
REJECTION_SHOW = 3         # 回执里附几条最近被拒绝的
REJECTION_DAYS = 14        # 附多长时间内的

_write_lock = threading.Lock()

DESCRIPTION = (
    "向他提议一件事（建议、方案、“要不要我……”）先用它记一笔，他答复了再记一次结果。"
    "程序替你记着历史：上次被他拒绝过的，没写 changed 就不再收（回执会告诉你他当时为什么拒绝）——"
    "情况确实变了才再提，changed 写清这次变了什么；回执里还会附最近他拒绝过的几件，换个说法提之前先对一眼。"
    "已经提过还没答复的别重复提（等他回话）。只是聊天里随口一问、他一句话就能答的不用记。")

PARAMETERS = {
    "type": "object",
    "properties": {
        "what": {"type": "string", "description": "提议的事，一句话（和你打算对他说的那句一致）"},
        "changed": {"type": "string", "description": "上次被拒绝过、这次因为什么变了才再提（没被拒过就别写）"},
        "outcome": {"type": "string", "enum": ["accepted", "rejected"],
                    "description": "他答复了：accepted 可以 / rejected 不用（写 what 对上那条提议）"},
        "reason": {"type": "string", "description": "他为什么这么答（他原话里的理由，没有就不写）"},
    },
}


def _norm(s: str) -> str:
    """归一化：认“一字不差”用（小写、去掉标点空格）。"""
    return re.sub(r"[\W_]+", "", str(s or "").lower())[:160]


def _day(t: float) -> str:
    return time.strftime("%m-%d", time.localtime(t))


class ProposalStore:
    """data/proposals.jsonl：她向他提过的事、他的答复。"""

    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "proposals.jsonl"

    def all(self) -> list[dict]:
        try:
            out = []
            for line in self.path.read_text(encoding="utf-8").splitlines()[-KEEP:]:
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict) and rec.get("what"):
                    out.append(rec)
            return out
        except OSError:
            return []

    def add(self, what: str, status: str, *, changed: str = "", reason: str = "") -> dict:
        rec = {"id": "p" + uuid.uuid4().hex[:10], "at": time.time(), "what": what[:MAX_WHAT],
               "key": _norm(what), "status": status}
        if changed:
            rec["changed"] = changed[:MAX_WHAT]
        if reason:
            rec["reason"] = reason[:300]
        if status != "open":
            rec["decided_at"] = time.time()
        with _write_lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def decide(self, pid: str, status: str, reason: str = "") -> dict | None:
        """把 id 对上的那条还没答复的记成他的答复（就地改状态，账本里只有这一条）。"""
        with _write_lock:
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return None
            for i in range(len(lines) - 1, -1, -1):
                try:
                    rec = json.loads(lines[i])
                except json.JSONDecodeError:
                    continue
                if rec.get("id") == pid and rec.get("status") == "open":
                    rec["status"] = status
                    rec["decided_at"] = time.time()
                    if reason:
                        rec["reason"] = reason[:300]
                    lines[i] = json.dumps(rec, ensure_ascii=False)
                    try:
                        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    except OSError:
                        return None
                    return rec
            return None


class Propose:
    """工具（fn）：提议 / 记录答复，带去重闸门。"""

    def __init__(self, store: ProposalStore, clock: Callable[[], float] = time.time):
        self.store, self.clock = store, clock

    def __call__(self, what: str = "", changed: str = "", outcome: str = "", reason: str = "") -> str:
        what = str(what or "").strip()[:MAX_WHAT]
        changed = str(changed or "").strip()[:MAX_WHAT]
        reason = str(reason or "").strip()[:300]
        outcome = str(outcome or "").strip()
        if outcome and outcome not in ("accepted", "rejected"):
            return "错误：outcome 只能是 accepted（可以）或 rejected（不用）"
        if not what:
            return "错误：what 是空的，写清楚要提议什么事"
        key = _norm(what)
        if not key:
            return "错误：what 里没有能对上的字"
        now = self.clock()
        hist = self.store.all()
        same = [r for r in hist if r.get("key") == key]

        # —— 他答复了：记结果（没提过、他直接说了不用：也记一条，以后就挡得住）
        if outcome:
            open_same = [r for r in same if r.get("status") == "open"]
            if open_same:
                self.store.decide(open_same[-1]["id"], outcome, reason)
            else:
                self.store.add(what, outcome, changed=changed, reason=reason)
            return "记下了：他说" + ("可以" if outcome == "accepted" else "不用") + (f"（{reason}）" if reason else "")

        # —— 新提议：先过闸门
        recent_open = [r for r in same
                       if r.get("status") == "open" and now - float(r.get("at") or 0) < OPEN_DAYS * 86400]
        if recent_open and not changed:
            r = recent_open[-1]
            return f"已经提过这件了（{_day(r['at'])}），等他答复就行，别重复提。"
        rejected = [r for r in same if r.get("status") == "rejected"]
        if rejected and not changed:
            r = rejected[-1]
            return ("拒绝过：" + _day(float(r.get("decided_at") or r.get("at") or 0)) + " 他说不用"
                    + (f"（原因：{r['reason']}）" if r.get("reason") else "（没说原因）")
                    + "——情况没变就别再提；确实变了，把这次变了什么写进 changed 再提。")
        rec = self.store.add(what, "open", changed=changed)
        out = f"记下了（{rec['id']}）：他会答复，答复以后用 what + outcome 记结果。"
        if changed:
            out += f"（这次因为变了：{changed[:80]}）"
        # 回执附最近拒绝过的几件——换个说法提之前，她先自己对一眼
        cuts = [r for r in hist if r.get("status") == "rejected"
                and now - float(r.get("decided_at") or r.get("at") or 0) < REJECTION_DAYS * 86400]
        cuts = cuts[-REJECTION_SHOW:]
        if cuts:
            bits = []
            for r in cuts:
                when = _day(float(r.get("decided_at") or r.get("at") or 0))
                bits.append(f"{r['what'][:40]}（{when}，{r['reason'][:40]}）" if r.get("reason")
                            else f"{r['what'][:40]}（{when}）")
            out += "\n最近他说过不用的：" + "；".join(bits)
        return out


def register(registry, propose: Propose) -> None:
    from .tools import Tool
    registry.register(Tool(name=TOOL_NAME, description=DESCRIPTION, parameters=PARAMETERS, fn=propose,
                           when_to_use="他该来决定、你想给方案时；拒绝过的别重提，除非真变了",
                           read_only=True, bookkeeping=True))

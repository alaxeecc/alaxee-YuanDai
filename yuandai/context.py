"""长任务的上下文管理：任务不限步数，工具结果越积越多，迟早超过模型能读的长度，任务就会失败。

做法（不调用模型，不改任务记录）：
- 任务记录（检查点、检查员看的）一直是完整的；只有**发给模型的那一份**会把较早的大段工具结果剪短：
  留开头和结尾，中间写明省略了多少、需要时重新读或重新运行。较早的调用参数里很长的文字（例如 write_file 的整段内容）也剪短。
- 不剪：系统提示、用户的话、技能说明（她要照着做）、计划、最后两条；最近几条尽量不剪（剪了别的还是超才剪）。
- 剪到哪里只往后挪、不往回挪，而且一次剪到预算的六成左右：下次超了才再挪。这样发给模型的开头大部分时候和上一次一样，
  本机模型、云端服务的缓存都能接着用（每一步都重剪的话，缓存次次都对不上，反而更慢更贵）。
"""
from __future__ import annotations

import json

from .skills import SKILL_TAG

KEEP_RECENT = 8            # 最近这么多条消息尽量不剪（剪了别的还超才剪）
KEEP_MIN = 2               # 最后这么多条怎么都不剪
TARGET = 0.6               # 超了预算就剪到预算的这么多
TOOL_HEAD, TOOL_TAIL = 500, 300
ARG_KEEP = 300
DEFAULT_CLOUD = 160_000    # 字符；云端模型一般能读 128k token 以上，留出系统提示和回答的余量
DEFAULT_LOCAL = 48_000     # 本机模型常开 16k–32k token 的上下文，而且读长开头很慢


# 远黛自己的本机大脑按实测读的速度给的上限（local_brain.context_chars；None = 按默认）
local_budget = None


def default_budget(llm) -> int:
    if not getattr(llm, "local", False):
        return DEFAULT_CLOUD
    if local_budget is not None and getattr(getattr(llm, "settings", None), "model", "") == "yuandai-brain":
        try:
            cap = local_budget()
        except Exception:  # noqa: BLE001
            cap = None
        if cap:
            return min(DEFAULT_LOCAL, int(cap))       # 读得慢的电脑：少带点，新读一遍不用好几分钟
    return DEFAULT_LOCAL


def _size(m: dict) -> int:
    n = len(str(m.get("content") or ""))
    for tc in m.get("tool_calls") or []:
        n += len(str((tc.get("function") or {}).get("arguments") or ""))
    return n


def total_size(messages: list[dict]) -> int:
    return sum(_size(m) for m in messages)


def _shrink_tool(m: dict) -> dict:
    c = str(m.get("content") or "")
    if c.startswith(SKILL_TAG) or len(c) <= TOOL_HEAD + TOOL_TAIL + 200:
        return m
    cut = len(c) - TOOL_HEAD - TOOL_TAIL
    note = f"\n…（这是较早一步的结果，为了不超出能读的长度省略了中间 {cut} 字；需要细节就重新读取或重新运行）…\n"
    return {**m, "content": c[:TOOL_HEAD] + note + c[-TOOL_TAIL:]}


def _clip_value(v):
    if isinstance(v, str) and len(v) > ARG_KEEP + 100:
        return v[:ARG_KEEP] + f"…（省略 {len(v) - ARG_KEEP} 字，当时已经照原文执行）"
    if isinstance(v, list):
        return [_clip_value(x) for x in v]
    if isinstance(v, dict):
        return {k: _clip_value(x) for k, x in v.items()}
    return v


def _shrink_calls(m: dict) -> dict:
    calls = m.get("tool_calls") or []
    if not calls:
        return m
    out, changed = [], False
    for tc in calls:
        fn = tc.get("function") or {}
        raw = fn.get("arguments")
        if isinstance(raw, str) and len(raw) > ARG_KEEP + 200:
            try:
                args = json.loads(raw)
            except ValueError:
                args = None
            if isinstance(args, dict):
                tc = {**tc, "function": {**fn, "arguments": json.dumps(_clip_value(args), ensure_ascii=False)}}
                changed = True
        out.append(tc)
    return {**m, "tool_calls": out} if changed else m


def _shrink(m: dict) -> dict:
    if m.get("role") == "tool":
        return _shrink_tool(m)
    if m.get("role") == "assistant":
        return _shrink_calls(m)
    return m


class Compactor:
    """一个任务一个。view(messages) 给出发给模型的那一份。"""

    def __init__(self, budget: int):
        self.budget = max(8000, int(budget))
        self.upto = 0              # 下标小于它的（可剪的）消息已经剪短
        self.events: list[dict] = []

    def _apply(self, messages: list[dict], upto: int) -> list[dict]:
        if upto <= 0:
            return messages
        return [(_shrink(m) if 0 < i < upto else m) for i, m in enumerate(messages)]

    def view(self, messages: list[dict]) -> list[dict]:
        floor = max(0, len(messages) - KEEP_MIN)          # 最后两条（最新的调用和结果）怎么都不剪
        out = self._apply(messages, min(self.upto, floor))
        size = total_size(out)
        if size <= self.budget:
            return out
        # 超了：往后挪，直到降到预算的六成。先只动最近几条以前的；还不够才动最近的（最后两条除外）
        before = size
        current = list(out)
        i = min(self.upto, floor)
        for limit, goal in ((max(0, len(messages) - KEEP_RECENT), int(self.budget * TARGET)), (floor, self.budget)):
            while i < limit and size > goal:
                new = _shrink(messages[i]) if i > 0 else messages[i]
                size -= _size(current[i]) - _size(new)
                current[i] = new
                i += 1
        self.upto = max(self.upto, i)
        self.events.append({"upto": self.upto, "before": before, "after": size})
        return current

    def take_events(self) -> list[dict]:
        ev, self.events = self.events, []
        return ev


def _json_size(messages: list[dict]) -> int:
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)


def fit(messages: list[dict], limit: int) -> list[dict]:
    """硬上限（模型报过“超出上下文”以后用，models.LLM._fit）：剪到 JSON 字数不超过 limit。
    1. 较早的工具结果、长参数全部剪短（最后两条除外，技能说明不剪）；
    2. 还超：从最早的对话开始，一整段一整段（他的一句话 + 她那次的回答和工具来回）拿掉，这句话和这次做的事不动；
    3. 还超：最后两条里的大段工具结果也剪短。系统提示（人设）和他这句话不动——再放不下就只能照常报错。"""
    n = len(messages)
    out = [(_shrink(m) if 0 < i < n - KEEP_MIN else m) for i, m in enumerate(messages)]
    size = _json_size(out)
    while size > limit:
        users = [i for i, m in enumerate(out) if m.get("role") == "user"]
        if len(users) < 2:
            break
        start, end = users[0], users[1]               # 最早的一段：[这一句, 下一句)，最后一句他的话永远留着
        size -= _json_size(out[start:end])
        out = out[:start] + out[end:]
    if size > limit:
        out = [(_shrink(m) if i > 0 and m.get("role") != "user" else m) for i, m in enumerate(out)]
    return out

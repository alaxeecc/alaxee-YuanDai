"""写到一半断了 → 接着写（12-07 路由第 3 次；magpie 没有）。

以前：模型写到一半连接断了（云端 7 天 10 次，多是 magpie 转的上游断开 WinError 10054），直接报错让他点“继续”。
现在：已经写出来的字留在屏幕上，把它当作开头交给下一个模型（云端的先让同一个再试一次：缓存热、口气一样），
请它从断开的地方接着写，续在后面。

- 只用于纯文字回答：已经开始写工具调用的不接（从头问一遍：工具还没真正执行，不会做两遍）。
- 太短的（不到 12 个字）不接：直接从头问，更自然。
- 接上的那段开头如果重复了已经写过的字（模型常这样），去掉重复的部分再续上。
"""
from __future__ import annotations

from typing import Callable

MIN_CHARS = 12
HOLD = 80                  # 接上的那段先攒这么多字再往外写：看看开头是不是在重复
MAX_HOLD = 4000
NOTE = ("（系统：你上一条回复写到这里时连接断了。请从断开的地方直接接着往下写——不要重复已经写过的内容，"
        "不要解释发生了什么，也不要从头再来。）")


def can_resume(partial: dict | None) -> bool:
    return bool(partial) and not partial.get("calls") and len((partial.get("text") or "").strip()) >= MIN_CHARS


def messages_for(messages: list[dict], text: str) -> list[dict]:
    """原来的对话 + 已经写出来的那段（当作它自己说的）+ 一句“接着写”。"""
    return list(messages) + [{"role": "assistant", "content": text}, {"role": "user", "content": NOTE}]


def overlap(before: str, after: str) -> int:
    """after 开头有多少字是在重复 before：整段从头重来 → len(before)；接缝处重复了 before 的结尾 → 那几个字。"""
    if not before or not after:
        return 0
    if after.startswith(before):
        return len(before)
    a = after.lstrip()
    lead = len(after) - len(a)
    if len(before) >= MIN_CHARS and a.startswith(before.strip()):
        return lead + len(before.strip())
    tail = before.rstrip()
    for k in range(min(len(tail), len(a), 200), 2, -1):
        if tail.endswith(a[:k]):
            return lead + k
    return 0


def join(before: str, after: str | None) -> str:
    after = after or ""
    return before + after[overlap(before, after):]


class Joiner:
    """接上的那段边写边往外送：开头先攒一点，去掉和已经写过的重复的部分。"""

    def __init__(self, before: str, emit: Callable[[str], None]):
        self.before, self.emit = before, emit
        self.buf = ""
        self.open = False

    def feed(self, piece: str) -> None:
        if self.open:
            self.emit(piece)
            return
        self.buf += piece
        if self.before.startswith(self.buf) and len(self.buf) < MAX_HOLD:
            return                          # 看着像整段从头重来：再攒攒，等它写过原来那段再说
        if len(self.buf) >= HOLD or self.buf.startswith(self.before):
            self._flush()

    def _flush(self) -> None:
        self.open = True
        rest = self.buf[overlap(self.before, self.buf):]
        self.buf = ""
        if rest:
            self.emit(rest)

    def end(self) -> None:
        if not self.open:
            self._flush()

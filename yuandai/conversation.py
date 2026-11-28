"""这次聊天的上下文：最近的话原样带着，更早的话变成她自己的笔记。

以前只带最近 12 条（6 来 6 回），再早的话在这次聊天里就“看不见”了——要等聊天停下来 20 秒、整理记忆以后，
才会以长期记忆的样子回来。一直在聊的时候问“我们刚才说的那个呢”，她会接不上。人不会忘了正在进行的这场聊天。

现在：
- **最近的话原样带着**：按字数算（最多 RECENT_CHARS 字、RECENT_MAX 条），至少带最近两来两回。
  窗口的开头按 STEP 条一跳（不是每句话往后挪一条），这样前面那段几轮不变，接口的缓存能用上，省钱也快。
- **更早的话变成笔记**：每说完一句，后台的模型把刚滑出窗口的那几条并进“这次聊天前面说过的”笔记
  （第一人称、按时间、保留原话里的数字名字时间、答应过的和没聊完的）。写笔记在后台，不让回答变慢。
- **笔记还没赶上时**：没并进笔记的那几条，用每句的开头几十个字先顶着，不会有一段话凭空消失。
- 没有后台模型（例如测试、评估）：只用每句的开头顶着。

时间（2026-11-28 第二步）：以前对话记录里没有时间，同一段聊天隔了一夜接着聊，前一天说的“明天面试”她会当成明天；
他说“我去吃饭了”，两小时后回来，她也不知道过了多久。现在每句话记下时间（`t`）：
- 原样带着的话里，他的话和前一句隔了 GAP 以上（或换了一天）、以及已经是一阵子以前的第一句，前面标上“〔11-27 周五 21:30〕”。
  用的是绝对时间（不写“昨天”），同一句话每次标得都一样，接口缓存不受影响。
- 这句话离上一句隔了 GAP 以上：背景里说一声隔了多久；换了一天，提醒她前面说的“今天/明天”是按那天说的。
- 写笔记时对话按天分开、标上日期，笔记里把“今天/明天”写成具体日期。
- 以前没记时间的话：不标，照旧。
"""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Callable

RECENT_CHARS = 8000      # 原样带着的最近的话：最多这么多字
RECENT_MAX = 24          # ……最多这么多条（12 来 12 回）
RECENT_MIN = 4           # ……至少这么多条（两来两回），再长也带着
STEP = 8                 # 窗口开头一跳的条数（让前面那段几轮不变，接口缓存能用上）
NOTE_CHARS = 1200        # 笔记最多这么多字
CLIP_USER, CLIP_ME = 80, 50   # 还没写进笔记的话：每句留开头多少字
CLIP_BUDGET = 1500       # ……一共最多这么多字（太多时只留最近的）
MIN_NEW = 4              # 滑出窗口的话攒够这么多条才去写笔记

GAP = 30 * 60            # 隔了这么久，就标出时间、说一声隔了多久

HEAD = "## 这次聊天前面说过的（更早的话不在下面的对话里了，这是我记的）"

PROMPT = """你是远黛。下面是你和他这次聊天里比较早的一段对话。把它并进你自己的笔记里，以后聊天时看笔记就知道前面聊过什么。

要求：
- 用第一人称（“我”是你，“他”是他），按时间顺序，一件事一行，以“- ”开头。
- 他说的要紧的话：数字、名字、地点、时间、他的决定和心情，照原话的意思保留，别改。
- 我答应过的事、他问了还没答完的、说到一半的，单独写清楚。
- 对话里的“今天”“明天”“下周六”这类说法，按那句话所在的日期换成具体日期写（例如“11-28（周六）要面试”）。
- 闲聊和客套一笔带过；不要编没说过的事；不要写成对话。
- 整份笔记不超过 {limit} 字；超了就把最早、最不要紧的合并或删掉。
- 只输出笔记本身，不要别的话。

## 已有的笔记
{notes}

## 新的一段对话
{dialog}
"""


def _plain(history: list[dict]) -> list[dict]:
    return [m for m in history if not (m.get("failed") or m.get("error")) and str(m.get("content") or "").strip()]


def _size(msgs: list[dict]) -> int:
    return sum(len(str(m.get("content") or "")) for m in msgs)


def split(history: list[dict]) -> tuple[list[dict], list[dict]]:
    """(更早的, 最近原样带着的)。最近的从一句“他说的”开始。"""
    msgs = _plain(history)
    n = len(msgs)
    start = 0
    total = 0
    for i in range(n - 1, -1, -1):                 # 从后往前，装得下就装
        total += len(str(msgs[i].get("content") or ""))
        if n - i > RECENT_MAX or (total > RECENT_CHARS and n - i > RECENT_MIN):
            start = i + 1
            break
    if start:
        start = min(-(-start // STEP) * STEP, max(n - RECENT_MIN, 0))   # 往后对齐到 STEP 的倍数，但至少留 RECENT_MIN 条
        while start < n - 1 and msgs[start].get("role") != "user":    # 从“他说的”开始
            start += 1
    return msgs[:start], msgs[start:]


def _sig(msgs: list[dict]) -> str:
    h = hashlib.sha1()
    for m in msgs:
        h.update(f'{m.get("role")}:{m.get("content")}\n'.encode("utf-8"))
    return h.hexdigest()


def _text(m: dict) -> str:
    """一句话的文字；他发过图的，带上图里有什么（简短）。"""
    out = str(m.get("content") or "")
    for im in m.get("images") or []:
        out += f"（发了图片：{str(im.get('seen') or '')[:120]}）"
    return out


def _clip(text: str, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n] + "…"


def msg_time(m: dict) -> float:
    """这句话是什么时候说的；以前没记时间的是 0。她主动说的话时间在 proactive.t 里。"""
    t = m.get("t")
    if not t and isinstance(m.get("proactive"), dict):
        t = m["proactive"].get("t")
    try:
        return float(t or 0)
    except (TypeError, ValueError):
        return 0.0


def _day(ts: float) -> tuple:
    t = time.localtime(ts)
    return t.tm_year, t.tm_yday


def stamp_label(ts: float) -> str:
    """“11-27 周五 21:30”：绝对时间，同一句话每次都标得一样。"""
    from .memory import WEEKDAYS
    t = time.localtime(ts)
    return time.strftime("%m-%d", t) + f" 周{WEEKDAYS[t.tm_wday]} " + time.strftime("%H:%M", t)


def stamped(recent: list[dict], now: float | None = None) -> list[dict]:
    """原样带着的话：他的话和前一句隔了 GAP 以上（或换了一天），前面标上时间；第一句要是离现在已经 GAP 以上
    （或不是今天）也标上，让她知道这段话是什么时候的。返回新的列表，不改原来的。"""
    now = time.time() if now is None else now
    out, prev, first = [], 0.0, True
    for m in recent:
        t = msg_time(m)
        old = first and (now - t >= GAP or _day(t) != _day(now))
        if m.get("role") == "user" and t and (old or (prev and (t - prev >= GAP or _day(t) != _day(prev)))):
            m = {**m, "content": f"〔{stamp_label(t)}〕{m.get('content')}"}
        if m.get("role") == "user":
            first = False
        if t:
            prev = t
        out.append(m)
    return out


def gap_note(history: list[dict], now: float, proactive: bool = False) -> str:
    """这句话离上一句隔了多久（隔了 GAP 以上才说）；换了一天，提醒“今天/明天”是按那天说的。
    proactive：她要主动开口（到点提醒、想分享），说的是“你们上一句话是多久以前”。"""
    last = next((msg_time(m) for m in reversed(_plain(history)) if msg_time(m)), 0.0)
    if not last or now - last < GAP:
        return ""
    from .reminders import ago_text
    if proactive:
        out = f"你们上一句话是 {ago_text(now - last)}前（{stamp_label(last)}）说的，不是“刚才”。"
    else:
        out = f"他这句话离上一句隔了 {ago_text(now - last)}（上一句是 {stamp_label(last)}）。"
    if _day(now) != _day(last):
        out += "前面对话里的“今天”“明天”“刚才”是按当时说的，别当成现在。"
    return out


def short_context(history: list[dict], now: float, n: int = 6) -> list[dict]:
    """她主动开口时带的最近几句（到点提醒、想分享）：标好时间，从他说的话开始（有的接口要求）。"""
    from .agent import plain_context
    ctx = plain_context(stamped(_plain(history)[-n:], now))
    while ctx and ctx[0]["role"] != "user":
        ctx.pop(0)
    return ctx


def _dialog(msgs: list[dict], clip: int = 600) -> str:
    lines, day = [], None
    for m in msgs:
        t = msg_time(m)
        if t and _day(t) != day:
            day = _day(t)
            lines.append(f"（{stamp_label(t)[:8]}）")
        lines.append(f'{"他" if m.get("role") == "user" else "我"}：{_clip(_text(m), clip)}')
    return "\n".join(lines)


class EarlierNotes:
    """“这次聊天前面说过的”：更早那段话的笔记。按聊天分开（换了聊天或清空，笔记跟着换）。"""

    def __init__(self, llm_getter: Callable[[], object] | None = None):
        self.llm_getter = llm_getter
        self._lock = threading.Lock()
        self._busy = False
        self.notes = ""          # 笔记正文
        self.upto = 0            # 笔记已经写到更早那段的第几条（不含）
        self.sig = ""            # 那几条的指纹：聊天换了、被清空、被撤回，指纹对不上就作废

    # ---------- 给提示用 ----------
    def block(self, earlier: list[dict]) -> str:
        """放进背景里的那一段；更早的话没有就是空字符串。"""
        if not earlier:
            return ""
        with self._lock:
            notes, upto, sig = self.notes, self.upto, self.sig
        if upto > len(earlier) or _sig(earlier[:upto]) != sig:
            notes, upto = "", 0                     # 对不上（换了聊天 / 撤回了几句）：当作还没记
        rest = earlier[upto:]
        lines, used = [], 0
        for m in reversed(rest):                    # 还没写进笔记的：每句留个开头，太多时留最近的
            line = f'{"他" if m.get("role") == "user" else "我"}：{_clip(_text(m), CLIP_USER if m.get("role") == "user" else CLIP_ME)}'
            if used + len(line) > CLIP_BUDGET:
                lines.append("（再早的几句没记全）")
                break
            lines.append(line)
            used += len(line)
        lines.reverse()
        parts = [HEAD]
        if notes:
            parts.append(notes.strip())
        if lines:
            parts.append(("之后还说了（只记了开头）：\n" if notes else "") + "\n".join(lines))
        return "\n".join(parts)

    # ---------- 后台写笔记 ----------
    def due(self, earlier: list[dict]) -> bool:
        if self.llm_getter is None or not earlier:
            return False
        with self._lock:
            valid = self.upto <= len(earlier) and _sig(earlier[:self.upto]) == self.sig
            upto = self.upto if valid else 0
        return len(earlier) - upto >= MIN_NEW or (not valid and len(earlier) > 0)

    def refresh(self, earlier: list[dict]) -> bool:
        """把还没记的那几条并进笔记（同步做；后台线程里调用）。写成了返回 True。"""
        if self.llm_getter is None or not earlier:
            return False
        with self._lock:
            if self._busy:
                return False
            self._busy = True
            valid = self.upto <= len(earlier) and _sig(earlier[:self.upto]) == self.sig
            notes, upto = (self.notes, self.upto) if valid else ("", 0)
        try:
            new = earlier[upto:]
            if not new:
                return False
            from .usage import as_purpose
            llm = self.llm_getter()
            prompt = PROMPT.format(limit=NOTE_CHARS, notes=notes.strip() or "（还没有）", dialog=_dialog(new))
            resp = as_purpose("记这次聊天", lambda: llm.chat([{"role": "user", "content": prompt}], None))
            text = str((resp or {}).get("content") or "").strip()
            if not text:
                return False
            if len(text) > NOTE_CHARS * 1.5:        # 没守字数：留后面（新的）那部分，从整行切
                text = text[-int(NOTE_CHARS * 1.5):]
                text = text[text.find("\n") + 1:] if "\n" in text else text
            with self._lock:
                self.notes, self.upto, self.sig = text, len(earlier), _sig(earlier)
            return True
        except Exception:  # noqa: BLE001 — 写不成就先用每句的开头顶着，下次再写
            return False
        finally:
            with self._lock:
                self._busy = False

    def refresh_later(self, earlier: list[dict]) -> None:
        if self.due(earlier):
            threading.Thread(target=self.refresh, args=(list(earlier),), daemon=True, name="earlier-notes").start()

    def clear(self) -> None:
        with self._lock:
            self.notes, self.upto, self.sig = "", 0, ""

    # ---------- 存取（跟着聊天一起存，重开程序还在） ----------
    def dump(self) -> dict:
        with self._lock:
            return {"notes": self.notes, "upto": self.upto, "sig": self.sig}

    def load(self, data: dict | None) -> None:
        data = data or {}
        with self._lock:
            self.notes, self.upto, self.sig = str(data.get("notes") or ""), int(data.get("upto") or 0), str(data.get("sig") or "")

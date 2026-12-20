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
import re
import threading
import time
from typing import Callable

RECENT_CHARS = 8000      # 原样带着的最近的话：最多这么多字
RECENT_MAX = 24          # ……最多这么多条（12 来 12 回）
RECENT_MIN = 4           # ……至少这么多条（两来两回），再长也带着
STEP = 8                 # 窗口开头一跳的条数（让前面那段几轮不变，接口缓存能用上）
# 窗口开头一动，后面的整段都得重读（本机模型只能接着用开头完全一样的部分）。他说“聊两句她就会读之前的内容”：
# 以前窗口满了就往后挪一小步（4 来 4 回），每 4 句就整段重读一次。现在窗口开头尽量不动，长到 RECENT_HIGH 才跳，
# 一跳就跳到只剩 RECENT_LOW：之后十几句都不用重读，跳的那句要读的也少（窗口短了）。跳出去的话进“前面说过的”笔记。
RECENT_HIGH = 11000      # 开头不动时窗口最多长到这么多字……
RECENT_HIGH_MAX = 36     # ……或这么多条
RECENT_LOW = 4500        # 跳的时候跳到只剩这么多字……
RECENT_LOW_MAX = 12      # ……或这么多条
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


def msg_key(m: dict) -> str:
    """认出同一句话（窗口开头那句）：时间 + 角色 + 内容。"""
    return f'{m.get("t") or ""}|{m.get("role")}|{hashlib.sha1(str(m.get("content") or "").encode("utf-8")).hexdigest()[:12]}'


def split(history: list[dict], keep: str | None = None) -> tuple[list[dict], list[dict]]:
    """(更早的, 最近原样带着的)。最近的从一句“他说的”开始。
    keep：上一句窗口开头那句（msg_key）。还在、窗口没超过 RECENT_HIGH / RECENT_HIGH_MAX：开头不动（缓存接得上）；
    超了：跳到只剩 RECENT_LOW / RECENT_LOW_MAX。"""
    msgs = _plain(history)
    n = len(msgs)
    if keep:
        k = next((i for i in range(n - 1, -1, -1) if msg_key(msgs[i]) == keep), None)
        if k is not None:
            if _size(msgs[k:]) <= RECENT_HIGH and n - k <= RECENT_HIGH_MAX:
                return msgs[:k], msgs[k:]
            return _cut(msgs, RECENT_LOW, RECENT_LOW_MAX, align=False)
    return _cut(msgs, RECENT_CHARS, RECENT_MAX, align=True)


def _cut(msgs: list[dict], chars: int, most: int, align: bool) -> tuple[list[dict], list[dict]]:
    n = len(msgs)
    start = 0
    total = 0
    for i in range(n - 1, -1, -1):                 # 从后往前，装得下就装
        total += len(str(msgs[i].get("content") or ""))
        if n - i > most or (total > chars and n - i > RECENT_MIN):
            start = i + 1
            break
    if start:
        if align:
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
        stamp = float(t or 0)
        # 损坏的时间不能让 stamped/gap_note 在 localtime 处中断；取证仍能区分原始坏值。
        if stamp > 0:
            time.localtime(stamp)
            return stamp
        return 0.0
    except (TypeError, ValueError, OverflowError, OSError):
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


# ---------------------------------------------------------------- 每句话附的“此刻的背景”：只附新的（2026-11-17）
# 以前每句话都把整段背景（几点了、她在做什么、几十条相关的记忆……几千字）附在他这句话后面，下一句就把它拿掉、
# 换上新的一整段。这样发给模型的开头每句都在他上一句那里就和上次不一样了：本机模型（尤其 Qwen3.6 这种
# 一部分层是“循环”的混合模型，缓存只能从存过档的地方接着用）常常只能从头整段重读——他看到的就是
# 每句话都“正在读你们的对话和她记得的事 45%（8192/18122）”，几十秒。
# 现在：附过的背景跟着那句话留在对话里（发给模型的样子和当时一模一样），新的一句只附“新的和变了的”：
# 前面附过、原样还在窗口里的段落和记忆不再重复。发给模型的内容只在后面加长，前面一个字都不变，
# 引擎能接着上次读到的地方读，只读这一句和新的背景。
# “他对你的要求（这次回答前逐条对照）”每句都附：它要紧挨着要回答的地方才管用（见 memory.format_memory_prompt）。
# 附过的背景以后也拿掉：滑出窗口的话不带了；窗口里留的背景超过 CONTEXT_KEEP 字时从最早的拿掉一半。
KEEP_ALWAYS = ("## 他对你的要求（",)   # 只有后台挑出的“他对你的要求”（几条）；一般的喜好照样只附新的
CONTEXT_KEEP = 12000     # 窗口里留着的背景一共最多这么多字；超了从最早的拿掉，拿到一半（一次多拿点，之后好几轮不用再动）
JUMP_KEEP = 3000         # 窗口往后跳的那一句：反正整个窗口都要重读，顺便把背景减到这么多字（留最近的）
SAME_AS_BEFORE = "（前面几句话后面附过的背景照样有效，这里只写新的和变了的；前后不一样的，以这次的为准。）"


def seen_context(recent: list[dict]) -> str:
    """窗口里还留着的、以前附过的背景（拼在一起，用来查哪些已经给过了）。"""
    return "\n".join(str(m.get("context") or "") for m in recent if m.get("role") == "user" and m.get("context"))


def refresh_memory_contexts(recent: list[dict], active: set[str], inactive: set[str],
                            current: str | None = None, state: dict | None = None) -> None:
    """即使编号仍有效，作用、日期或限制变了也不能沿用旧背景。不动双方原话。
    state：这一轮全部记忆的规范写法；没入选这条记忆时，用它确认旧背景仍一字未变。"""
    # 相同原文从要求降为背景也要失效，不能只比较编号或字面。
    lines = set() if current is not None else None
    heading = ''
    for line in (current or '').splitlines():
        if line.startswith('## '):
            heading = line
        elif line.startswith('- ['):
            lines.add((heading, line))
    state_lines = state if isinstance(state, dict) else {}
    for msg in recent:
        if msg.get("role") != "user" or not msg.get("context"):
            continue
        historical = False
        heading = ''
        for line in msg["context"].splitlines():
            if line.startswith("## "):
                heading = line
                historical = False
            elif line.startswith(("以前的情况（", "他否定过下面这些", "用户否定过下面这些")):
                historical = True
            elif match := re.match(r"^- \[([^\]]+)\] ?[（(]", line):
                mid = match[1]
                if mid not in (inactive if historical else active):
                    msg.pop("context")
                    break
                if lines is None or (heading, line) in lines:
                    continue
                if mid not in state_lines or (heading, line) not in state_lines[mid]:
                    msg.pop("context")
                    break


def trim_contexts(earlier: list[dict], recent: list[dict], keep: int = CONTEXT_KEEP, jumped: bool = False) -> int:
    """滑出窗口的话不再带背景（不发给模型了，也不用存着）；窗口里的背景太多时从最早的拿掉，拿到 keep 的一半。
    jumped：窗口刚往后跳（前面的对话变了，引擎这一句本来就要把整个窗口重读一遍）——趁这时把背景减到 JUMP_KEEP，
    不另找一句去减（那样又多一次重读）。以后几句重读的少一半；拿掉的记忆这句要用到的，会附在这句后面（fresh_background）。
    #92 模拟 48 句：每 4 句有 1 句窗口往后跳，重读约 1.2 万字，其中一大半是以前几句附的背景。
    直接改对话记录里的那几条（下次发的样子要和这次一样）。返回拿掉了几段。"""
    n = 0
    for m in earlier:
        if m.pop("context", None) is not None:
            n += 1
    held = [m for m in recent if m.get("context")]
    total = sum(len(str(m["context"])) for m in held)
    if total > keep or (jumped and total > JUMP_KEEP):
        goal = min(keep // 2, JUMP_KEEP) if jumped else keep // 2
        for m in held:
            if total <= goal:
                break
            total -= len(str(m.pop("context")))
            n += 1
    return n


def _sections(text: str) -> list[str]:
    """背景按段分开：空行分段，段里再按“## ”标题分开。"""
    out: list[str] = []
    for block in text.split("\n\n"):
        cur: list[str] = []
        for line in block.split("\n"):
            if line.startswith("## ") and cur:
                out.append("\n".join(cur))
                cur = []
            cur.append(line)
        if cur:
            out.append("\n".join(cur))
    return [s for s in out if s.strip()]


def _fresh_section(sec: str, seen_lines: set[str]) -> str:
    """一段里的条目（“- ”开头）前面给过的去掉；一组条目全给过了，连它前面的说明一起去掉。"""
    lines = sec.split("\n")
    groups: list[tuple[list[str], list[str]]] = []      # (说明, 条目)
    for line in lines:
        item = line.startswith("- ")
        if not groups or (not item and groups[-1][1]):
            groups.append(([], []))
        (groups[-1][1] if item else groups[-1][0]).append(line)
    out: list[str] = []
    for i, (head, items) in enumerate(groups):
        if not items:
            out += head
            continue
        new = [x for x in items if x not in seen_lines]
        if new:
            out += head + new
    # 只剩标题和说明、没有一条新的：整段不要
    if not any(x.startswith("- ") for x in out) and any(x.startswith("- ") for x in lines):
        return ""
    return "\n".join(out)


def fresh_background(text: str, seen: str) -> str:
    """这句话要附的背景里，去掉前面附过、还在窗口里的（seen：seen_context 的结果）。一样都没去掉就原样返回。"""
    if not text or not seen:
        return text
    seen_lines = {x for x in seen.split("\n") if x.strip()}
    out, dropped = [], False
    for sec in _sections(text):
        if any(k in sec.split("\n", 1)[0] for k in KEEP_ALWAYS):
            out.append(sec)
            continue
        if sec in seen:
            dropped = True
            continue
        new = _fresh_section(sec, seen_lines)
        if new != sec:
            dropped = True
        if new:
            out.append(new)
    if not dropped:
        return text
    return "\n\n".join([SAME_AS_BEFORE] + out) if out else ""

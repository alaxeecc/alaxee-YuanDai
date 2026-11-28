"""他的作息：从他什么时候来找她说话，算出他大概的日子是怎么过的（2026-11-28）。

真朋友知道你的作息：知道你工作日白天在上班、一般十二点多睡，凌晨三点还在说话会问一句“怎么还没睡”，
想问你面试怎么样会挑你下班以后。以前远黛只知道“此刻几点”和“上一句话是多久以前”，不知道对他来说几点算晚。

全部由程序按聊天记录里他每句话的时间算（不调用模型、不用他填）：
- 一天从凌晨 5 点算起（熬夜到两点还算前一天）；工作日、周末分开算，各自够 3 天才单独算，不够就合在一起。
- 最近 4 周里有几天来过；一般几点第一次来、最晚几点还在；哪些钟点常在（那个钟点来过的天数占三成以上）。
- 用处：每句话的背景里放一小段“他的作息”；他这会儿比平时晚很多 / 早很多，那天第一次碰到时提醒她一句（顺口关心，别说教）；
  自动整理定“事后问问他”和她答应的事的时间时，挑他多半在的时候；她在房间里过日子时知道他一般几点来。
- 来过的天数不到 5 天就什么都不说（规律还看不出来，不瞎猜）。她只是自己留意到，不跟他说“我统计了你的作息”。
"""
from __future__ import annotations

import datetime as _dt
import json
import statistics
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

WINDOW_DAYS = 28        # 看最近几天
MIN_DAYS = 5            # 来过几天以上才说规律
GROUP_MIN = 3           # 工作日 / 周末各自够几天才分开说
DAY_START = 5           # 一天从几点算起（熬夜过了零点还算前一天）
OFTEN = 0.3             # 某个钟点来过的天数占几成以上算“常在”
REFRESH = 600           # 多久重新算一次（秒）；换了一天也会重算
LATE_MARGIN = 45        # 比他平时最晚的（八成的日子在这之前就不说话了）还晚多少分钟算“很晚”
EARLY_MARGIN = 60       # 比他平时最早的还早多少分钟算“很早”


def _shift(t: float) -> tuple[_dt.date, int]:
    """时间 → （按凌晨 5 点分界的那一天，从 5 点起的第几分钟）。"""
    d = _dt.datetime.fromtimestamp(t) - _dt.timedelta(hours=DAY_START)
    return d.date(), d.hour * 60 + d.minute


def _clock(minute: float) -> str:
    """从 5 点起的第几分钟 → “00:40”。"""
    m = (int(round(minute)) + DAY_START * 60) % (24 * 60)
    return f"{m // 60:02d}:{m % 60:02d}"


def _pct(values: list[int], q: float) -> float:
    s = sorted(values)
    if not s:
        return 0.0
    i = (len(s) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (i - lo)


@dataclass
class Group:
    """一类日子（工作日 / 周末 / 全部）的规律。分钟都是从凌晨 5 点算起。"""
    name: str
    days: int
    first: float          # 一般第一次来（中位数）
    last: float           # 一般最晚（中位数）
    early: float          # 两成的日子比这更早来
    late: float           # 八成的日子在这之前就不说话了
    hours: list[int] = field(default_factory=list)    # 常在的钟点（按 5 点分界后的 0..23）

    def windows(self) -> str:
        """常在的钟点 → “12–14 点、20–01 点”。"""
        if not self.hours:
            return ""
        spans, start, prev = [], self.hours[0], self.hours[0]
        for h in self.hours[1:] + [None]:
            if h is not None and h == prev + 1:
                prev = h
                continue
            spans.append((start, prev + 1))
            if h is not None:
                start = prev = h
        fmt = lambda h: f"{(h + DAY_START) % 24:02d}"     # noqa: E731
        return "、".join(f"{fmt(a)}–{fmt(b)} 点" for a, b in spans[:4])


@dataclass
class Pattern:
    active_days: int
    window: int
    groups: dict[str, Group]          # "weekday" / "weekend" / "all"

    def group_for(self, day: _dt.date) -> Group | None:
        key = "weekend" if day.weekday() >= 5 else "weekday"
        return self.groups.get(key) or self.groups.get("all")


def compute(times: list[float], now: float, window: int = WINDOW_DAYS) -> Pattern | None:
    """他每句话的时间 → 规律；来过的天数不够就是 None。"""
    today, _ = _shift(now)
    start = today - _dt.timedelta(days=window - 1)
    per_day: dict[_dt.date, list[int]] = {}
    for t in times:
        day, minute = _shift(t)
        if start <= day <= today:
            per_day.setdefault(day, []).append(minute)
    # 今天还没过完：不拿来算“最晚”，免得把“今天才到下午”当成“今天很早就不说话了”
    done = {d: ms for d, ms in per_day.items() if d != today}
    if len(per_day) < MIN_DAYS or len(done) < MIN_DAYS - 1:
        return None

    def group(name: str, days: dict[_dt.date, list[int]]) -> Group | None:
        if not days:
            return None
        firsts = [min(ms) for ms in days.values()]
        lasts = [max(ms) for ms in days.values()]
        counts = [0] * 24
        for ms in days.values():
            for h in {m // 60 for m in ms}:
                counts[h] += 1
        often = {h for h in range(24) if counts[h] / len(days) >= OFTEN}
        # 中间空了一个钟点的连起来算（晚上 20 点、22 点都常在，21 点那会儿多半也在，只是没说话）
        hours = sorted(often | {h for h in range(1, 23) if h - 1 in often and h + 1 in often})
        return Group(name, len(days), statistics.median(firsts), statistics.median(lasts),
                     _pct(firsts, 0.2), _pct(lasts, 0.8), hours)

    groups: dict[str, Group] = {}
    weekday = {d: ms for d, ms in done.items() if d.weekday() < 5}
    weekend = {d: ms for d, ms in done.items() if d.weekday() >= 5}
    if len(weekday) >= GROUP_MIN and len(weekend) >= GROUP_MIN:
        groups["weekday"] = group("工作日", weekday)
        groups["weekend"] = group("周末", weekend)
    else:
        groups["all"] = group("平时", done)
    return Pattern(active_days=len(per_day), window=window, groups=groups)


def describe(p: Pattern | None) -> str:
    """背景里的“他的作息”一节；看不出规律就是空字符串。"""
    if p is None:
        return ""
    out = ["## 他的作息（你按最近几周他来找你的时间留意到的，只是大概）",
           f"- 最近 {p.window} 天里有 {p.active_days} 天来找过你。"]
    for g in p.groups.values():
        line = f"- {g.name}：一般 {_clock(g.first)} 前后第一次来，最晚一般到 {_clock(g.last)} 左右"
        if g.windows():
            line += f"；常在 {g.windows()}"
        out.append(line + "。")
    out.append("用来体会他的日子（这会儿他多半在忙、该睡了、刚下班……）；别跟他说你在留意他的作息，也别拿这个管他。")
    return "\n".join(out)


def windows_text(p: Pattern | None) -> str:
    """给自动整理挑时间用的一句：“工作日常在 12–13 点、20–01 点；周末常在 11–01 点”。"""
    if p is None:
        return ""
    parts = [f"{g.name}常在 {g.windows()}" for g in p.groups.values() if g.windows()]
    return "；".join(parts)


def unusual(p: Pattern | None, now: float) -> tuple[str, str]:
    """这会儿比他平时晚很多 / 早很多：（种类 "late"/"early"，给她看的一句）；不算就是 ("", "")。"""
    if p is None:
        return "", ""
    day, minute = _shift(now)
    g = p.group_for(day)
    if g is None or g.days < GROUP_MIN:
        return "", ""
    hm = time.strftime("%H:%M", time.localtime(now))
    if minute > g.late + LATE_MARGIN and minute - g.last >= 60:
        return "late", (f"现在 {hm}，比他平时晚不少（{g.name}一般 {_clock(g.last)} 左右就不说话了）。"
                        "可以顺口关心一句（怎么还没睡、是不是有事），别说教，也别说你是怎么知道的。")
    if minute < g.early - EARLY_MARGIN and g.first - minute >= 90:
        return "early", (f"现在 {hm}，比他平时早不少（{g.name}一般 {_clock(g.first)} 前后才来）。"
                         "可以顺口问一句（今天怎么这么早），别大惊小怪。")
    return "", ""


def read_times(path: Path, since: float) -> list[float]:
    """聊天记录里他每句话的时间（since 以后的）。"""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"t"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                    t = float(rec.get("t") or 0)
                except (ValueError, TypeError, AttributeError):
                    continue
                if t >= since and str(rec.get("user") or "").strip():
                    out.append(t)
    except OSError:
        return []
    return out


class Rhythm:
    """按聊天记录算他的作息，算一次用一阵（过了 REFRESH 秒或换了一天再算）。"""

    def __init__(self, chat_log: Path, clock: Callable[[], float] | None = None):
        self.chat_log = Path(chat_log)
        self.clock = clock or time.time
        self._lock = threading.Lock()
        self._key: tuple | None = None
        self._at = 0.0
        self._pattern: Pattern | None = None
        self._noted: set[tuple] = set()        # 这一天已经提醒过的（不每句话都说“这么晚”）

    def pattern(self) -> Pattern | None:
        now = self.clock()
        # 规律几分钟里不会变：每句话都会写聊天记录，不按文件变没变重算（记录大了每句话读一遍太慢），
        # 隔 REFRESH 秒、换了一天、或者记录从没有变成有，再算
        key = (_shift(now)[0], self.chat_log.exists())
        with self._lock:
            if key == self._key and abs(now - self._at) < REFRESH:   # 记忆考试会把时间往回拨
                return self._pattern
        times = read_times(self.chat_log, now - (WINDOW_DAYS + 1) * 86400)
        p = compute(times, now)
        with self._lock:
            self._key, self._at, self._pattern = key, now, p
        return p

    def describe(self) -> str:
        try:
            return describe(self.pattern())
        except Exception:  # noqa: BLE001 — 算不出来也不能影响聊天
            return ""

    def windows(self) -> str:
        try:
            return windows_text(self.pattern())
        except Exception:  # noqa: BLE001
            return ""

    def note_now(self, now: float | None = None) -> str:
        """他这会儿来找她，比平时晚 / 早很多：每天每种只提醒一次。"""
        now = self.clock() if now is None else now
        try:
            kind, text = unusual(self.pattern(), now)
        except Exception:  # noqa: BLE001
            return ""
        if not kind:
            return ""
        key = (_shift(now)[0], kind)
        with self._lock:
            if key in self._noted:
                return ""
            self._noted.add(key)
        return text

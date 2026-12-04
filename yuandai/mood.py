"""她自己的心情：会留下来、会慢慢淡掉（2026-11-28）。

真人的心情不是每句话重新开始的：上午被凶了一句，下午他再来，她心里还有点别扭；他报了好消息，她能开心一阵。
以前远黛的系统提示里只写了“你有心情”，每句话都从零开始——他前脚说她笨、隔了两小时回来，她像什么都没发生过。

- 谁定：不按关键词判断。对话停下来、自动整理（memory_keeper.py）那次模型调用顺便看一眼：这几轮聊下来她心里留下了什么感觉，
  因为什么，有多强（1 一点点、2 明显、3 很强烈），依据必须是对话里的原话（找不到原话不算，不替她编情绪）；
  原来的心情过去了（他道歉了、哄好了、事情解决了）就写 settled。没什么特别的感觉就不写，原来的心情接着慢慢淡。
  她自己过日子（life.py）时也可以有点小心情（读到结局有点难过），只算“一点点”，也盖不过和他聊出来的心情。
- 会淡：强度按时间减半（HALF_LIFE），淡到 FADE 以下就算过去了——一点点的心情三个多小时，很强烈的睡一觉也就差不多了。
  时间从那句话说的时候算，不从整理的时候算（把以前的聊天重新整理一遍，旧的心情早就淡了，不会突然冒出来）。
- 怎么用：每句话的背景里放一小段“你现在的心情”（她自己过日子、主动找他说话时也看得到）：自然地带进语气里，
  但不演、不夸张，不拿心情要挟他、不冷战，不因为心情不好就不好好做事。
- 记在 data/mood.json：现在的心情 + 最近的变化（看得到她的心情是怎么来、怎么过去的）。

两层（2026-12-04，借 DSH 情绪引擎的“嘴上说的 / 心里想的”）：feeling 是她心里真实的感觉；shows 是她嘴上表现出来的样子，
只有两者不一样时才有（心里有点委屈，嘴上“哼，我才没生气”）。大多数时候没有这一层。依据照旧是原话，不按关键词判断。
主动开口跟着心情走：不加频率规则，她决定要不要主动说时看得到自己的心情（share.py 的 MOOD_SHARE），开心时更愿意说，
闷闷的、在赌气时可能不想说或者只说一句。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable

HALF_LIFE = 3 * 3600      # 心情强度多久减半（秒）
FADE = 0.5                # 淡到这以下就算过去了
STILL = 0.6               # 还剩原来的六成以上算“还……”，以下算“淡了一些”
MAX_HISTORY = 40          # 最近的变化留几条
LIFE = "life"             # 她自己过日子时的小心情
CHAT = "chat"             # 和他聊出来的
MAX_FEELING = 16
MAX_WHY = 80
MAX_SHOWS = 24

RULES = ("- 这是你自己的心情，会自然地带进说话里（语气、话多话少、有没有心思开玩笑），就像真人那样；不用特意提起，不演、不夸张。\n"
         "- 不拿心情要挟他、不冷战、不翻旧账，也不因为心情就不好好做事；他哄你、道歉了，或者聊开心了，心情自然就变了。")
SHOWS_RULES = ("- 你心里和嘴上不一样（嘴硬）：说话按“嘴上”的样子来，心里的感觉会从语气里漏一点出来（真人就是这样），不用说破；"
               "他问起、哄你，或者你自己憋不住了，可以松口说出心里话。嘴硬也不冷战、不拿来要挟他，事情照样好好做。")


def level(m: dict | None, now: float) -> float:
    """这份心情现在还剩多强（0 = 过去了）。"""
    if not m:
        return 0.0
    age = max(0.0, now - float(m.get("at") or 0))
    v = float(m.get("strength") or 1) * 0.5 ** (age / HALF_LIFE)
    return v if v >= FADE else 0.0


def ago(seconds: float) -> str:
    m = max(0, int(seconds // 60))
    if m < 10:
        return "刚才"
    if m < 60:
        return f"{m} 分钟前"
    h = m // 60
    return "一个多小时前" if h == 1 else f"{h} 个多小时前" if h < 24 else f"{h // 24} 天前"


def _clean(s, limit: int) -> str:
    s = " ".join(str(s or "").split()).strip("。，,. ")
    return s[:limit]


class Mood:
    def __init__(self, path: Path, clock: Callable[[], float] | None = None):
        self.path = Path(path)
        self.clock = clock or time.time
        self._lock = threading.Lock()

    # ---------- 存取 ----------
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        data["history"] = (data.get("history") or [])[-MAX_HISTORY:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # ---------- 变 ----------
    def feel(self, feeling: str, why: str = "", strength: int = 1, at: float | None = None,
             source: str = CHAT, evidence: str = "", shows: str = "") -> str:
        """有了新的心情。返回空字符串表示记下了，否则是没记的原因。
        shows：嘴上表现出来的样子（和心里不一样时才有；和 feeling 一样就不记）。"""
        feeling, why = _clean(feeling, MAX_FEELING), _clean(why, MAX_WHY)
        shows = _clean(shows, MAX_SHOWS)
        if shows == feeling:
            shows = ""
        if not feeling:
            return "没写心情"
        try:
            strength = min(3, max(1, int(strength)))
        except (TypeError, ValueError):
            strength = 1
        now = self.clock()
        at = float(at) if at else now
        if source == LIFE:
            strength = 1                        # 自己过日子的小心情只算一点点
        with self._lock:
            data = self._load()
            cur = data.get("now")
            if cur and at < float(cur.get("at") or 0):
                return "比现在的心情还早"           # 重新整理以前的聊天：不拿旧的心情盖掉新的
            if cur and source == LIFE and cur.get("source") != LIFE and level(cur, now) > 0:
                return "和他聊出来的心情还在"        # 读到书里一段，盖不过他刚才那句话
            m = {"feeling": feeling, "why": why, "strength": strength, "at": at, "source": source}
            if evidence:
                m["evidence"] = _clean(evidence, 120)
            if shows and source != LIFE:             # 自己过日子时没人看着，不用嘴硬
                m["shows"] = shows
            data["now"] = m
            data.setdefault("history", []).append(dict(m, t=now))
            self._save(data)
        return ""

    def settle(self, why: str = "", at: float | None = None) -> bool:
        """原来的心情过去了（哄好了、事情解决了）。没有心情可平复时返回 False。"""
        now = self.clock()
        at = float(at) if at else now
        with self._lock:
            data = self._load()
            cur = data.get("now")
            if not cur or at < float(cur.get("at") or 0):
                return False
            data["now"] = None
            data.setdefault("history", []).append({"feeling": "", "settled": cur.get("feeling", ""),
                                                   "why": _clean(why, MAX_WHY), "at": at, "t": now})
            self._save(data)
        return True

    # ---------- 看 ----------
    def current(self) -> dict | None:
        """现在的心情（淡没了就是 None），带 level（还剩多强）。"""
        now = self.clock()
        cur = self._load().get("now")
        v = level(cur, now)
        return dict(cur, level=round(v, 2)) if v > 0 else None

    def short(self) -> str:
        """一句话：给自动整理看的“远黛现在的心情”。"""
        cur = self.current()
        if cur is None:
            return "平平常常（没什么特别的）"
        out = f"{cur['feeling']}（{ago(self.clock() - cur['at'])}，{cur['why'] or '说不上为什么'}）"
        return out + (f"；嘴上：{cur['shows']}" if cur.get("shows") else "")

    def describe(self) -> str:
        """每句话背景里的“## 你现在的心情”；没什么特别的心情就是空字符串。"""
        try:
            cur = self.current()
        except Exception:  # noqa: BLE001 — 文件坏了也不能影响聊天
            return ""
        if cur is None:
            return ""
        now = self.clock()
        line = cur["feeling"] + "——" + ago(now - cur["at"]) + ("，" + cur["why"] if cur["why"] else "")
        if cur["level"] < float(cur.get("strength") or 1) * STILL:
            line += "（过了一阵，现在淡了一些）"
        if cur.get("shows"):
            line = "心里：" + line + "\n嘴上：" + cur["shows"]
            return "## 你现在的心情\n" + line + "\n" + RULES + "\n" + SHOWS_RULES
        return "## 你现在的心情\n" + line + "\n" + RULES

    def history(self, limit: int = 20) -> list[dict]:
        return (self._load().get("history") or [])[-limit:]

    def status(self) -> dict:
        return {"now": self.current(), "history": self.history()}

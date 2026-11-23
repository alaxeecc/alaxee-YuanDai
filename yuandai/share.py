"""远黛主动找你说话（主动分享）。

她屏幕小世界里发生了值得一提的事（读完一本书、读到一半、花长出新叶子/开花……，见 world/room.yaml 的
milestones），或者想跟你说说她正在做的事时，可以自己转过头来跟你说一句。

分两层（AGENTS / 伙伴设计：底线写死，分寸交给模型）：
- 用户定的界线由代码强制：开关、频率（每天最多几次、至少隔多久）、安静时段、暂停；还有几条不打扰的底线——
  只在远黛的页面开着且在前台、你停下来没在聊的时候；正在回答/语音通话/评估时不说；她说了两次你都没回，
  就等你先开口；只说房间里真实发生过的事（实时发生的，不拿“离线推演”补算出来的事当新鲜事）。
- 要不要说、说什么、配什么动作由模型决定：它看得到这件事、最近的对话、之前主动说过的话和你有没有回，
  觉得不合适可以回答“【不说】”。

每次的结果（说了 / 想了想没说 / 模型没回答成功 / 你先开口了所以没说）都记在 data/world/shares.jsonl（只追加），
说了什么、依据的是哪几件事都查得到。世界里的事是虚构的：她的这句话进对话记录，但不进长期记忆的整理。
"""
from __future__ import annotations

import json
import time
from collections import deque
from dataclasses import asdict, dataclass

from .gestures import split_gesture

LEVELS = {
    # gap：两次之间至少隔多久；daily：一天最多几次；routine：没有特别的事时也会说说在做什么；idle：你停下来多久
    "low": {"label": "少", "gap": 4 * 3600, "daily": 2, "routine": False, "idle": 5 * 60},
    "normal": {"label": "适中", "gap": 2 * 3600, "daily": 4, "routine": True, "idle": 15 * 60},
    "high": {"label": "多", "gap": 45 * 60, "daily": 8, "routine": True, "idle": 8 * 60},
}
NOTABLE_IDLE = 3 * 60      # 有值得一提的事时：你停下来 3 分钟就可以说
PRESENT_FOR = 30.0         # 页面在前台至少这么久（秒），免得一打开就说
PRESENCE_TTL = 45.0        # 网页多久没报到就当它不在了
FRESH = 6 * 3600           # 超过 6 小时的事不再当新鲜事说
MAX_UNANSWERED = 2         # 连着说了两次你都没回：等你先开口
RETRY_AFTER = 15 * 60      # 模型没回答成功：过一会儿再试
PAUSE_TODAY_MIN = 6 * 3600 # “今天先别找我”：到下一个安静时段结束（至少 6 小时以后）
SKIP_MARK = "【不说】"


@dataclass
class ShareSettings:
    enabled: bool = True
    level: str = "normal"
    quiet_start: int = 23      # 安静时段 [开始, 结束) 点，可以跨午夜；开始 = 结束表示没有安静时段
    quiet_end: int = 8
    paused_until: float = 0.0

    @classmethod
    def from_local(cls, local: dict) -> "ShareSettings":
        d = local.get("share") if isinstance(local.get("share"), dict) else {}
        s = cls()
        s.enabled = bool(d.get("enabled", s.enabled))
        s.level = d.get("level") if d.get("level") in LEVELS else s.level
        for k in ("quiet_start", "quiet_end"):
            try:
                v = int(d.get(k, getattr(s, k)))
            except (TypeError, ValueError):
                continue
            if 0 <= v <= 23:
                setattr(s, k, v)
        try:
            s.paused_until = float(d.get("paused_until") or 0.0)
        except (TypeError, ValueError):
            pass
        return s

    def to_local(self) -> dict:
        return asdict(self)


def in_quiet(hour: int, start: int, end: int) -> bool:
    if start == end:
        return False
    return start <= hour < end if start < end else (hour >= start or hour < end)


def pause_today_until(now: float, quiet_end: int) -> float:
    """“今天先别找我”：暂停到下一次 quiet_end 点（至少 6 小时以后，凌晨点的也算到第二天早上）。"""
    lt = time.localtime(now)
    t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, quiet_end, 0, 0, 0, 0, -1))
    while t < now + PAUSE_TODAY_MIN:
        lt2 = time.localtime(t + 26 * 3600)       # 跨夏令时也落在第二天
        t = time.mktime((lt2.tm_year, lt2.tm_mon, lt2.tm_mday, quiet_end, 0, 0, 0, 0, -1))
    return t


def hm(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def _key(e: dict) -> str:
    return f"{e.get('t')}|{e.get('text')}"


class Sharer:
    def __init__(self, world, clock=None):
        self.world = world
        self.clock = clock or world.clock
        self.path = world.dir / "shares.jsonl"
        self.state_path = world.dir / "share_state.json"
        self.records: deque[dict] = deque(maxlen=300)
        self.next_try = 0.0
        self.last_user_at = self.clock()
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines()[-300:]:
                try:
                    self.records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except OSError:
            pass
        try:
            self.last_user_at = float(json.loads(self.state_path.read_text(encoding="utf-8"))["last_user_at"])
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            pass

    # ----------------------------------------------------- 记录
    @property
    def last_id(self) -> int:
        return int(self.records[-1]["id"]) if self.records else 0

    def note_user(self, now: float | None = None) -> None:
        """用户说话了（打字或语音）：之前主动说的都算“回过了”。"""
        self.last_user_at = self.clock() if now is None else now
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps({"last_user_at": self.last_user_at}), encoding="utf-8")
        except OSError:
            pass

    def record(self, outcome: str, cand: dict | None, text: str = "", gesture: str = "", error: str = "",
               forced: bool = False) -> dict:
        rec = {"id": self.last_id + 1, "t": round(self.clock(), 3), "outcome": outcome,
               "kind": (cand or {}).get("kind", ""), "about": (cand or {}).get("events", []),
               "text": text, "gesture": gesture, "error": error[:300], "forced": forced}
        self.records.append(rec)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return rec

    def said(self) -> list[dict]:
        return [r for r in self.records if r["outcome"] == "said"]

    def today_count(self, now: float) -> int:
        lt = time.localtime(now)
        midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        return sum(1 for r in self.said() if r["t"] >= midnight and not r.get("forced"))

    def unanswered(self) -> int:
        return sum(1 for r in self.said() if r["t"] > self.last_user_at and not r.get("forced"))

    # ----------------------------------------------------- 想说什么
    def candidate(self, now: float, routine: bool = True) -> dict | None:
        """现在想说的事：没说过的、实时发生的值得一提的事；没有的话（允许时）说说正在做的事。"""
        used = {_key(e) for r in self.records if r["outcome"] in ("said", "skipped") for e in r.get("about", [])}
        w = self.world
        with w.lock:
            notable = [{"t": e["t"], "text": e["text"], "kind": e["kind"]} for e in w.events
                       if e.get("notable") and e.get("mode") == "live" and now - e["t"] <= FRESH and _key(e) not in used]
            if notable:
                return {"kind": "notable", "events": notable[-3:]}
            if not routine or not w.opts.life_running:
                return None
            a = w.state["activity"]
            if a["id"] == "sleep":
                return None
            ev = {"t": a["started"], "text": w.activity_text(), "kind": "now", "activity": a["id"]}
            if any(e.get("kind") == "now" and e.get("activity") == a["id"] and e.get("t") == a["started"]
                   for r in self.records if r["outcome"] in ("said", "skipped") for e in r.get("about", [])):
                return None          # 这件事已经说过（或想过不说）了
            return {"kind": "routine", "events": [ev]}

    # ----------------------------------------------------- 能不能说
    def blocked(self, s: ShareSettings, ctx: dict, now: float | None = None) -> tuple[str, dict | None]:
        """返回 (不能说的原因, 想说的事)。原因为空表示现在可以说。

        ctx：world_enabled、busy（正在回答/评估/改进）、in_call（语音通话中）、present_since（网页在前台的起始时刻，
        没有就是 None）。"""
        now = self.clock() if now is None else now
        lv = LEVELS[s.level]
        if not s.enabled:
            return "你关掉了“主动找你说话”", None
        if s.paused_until > now:
            return f"暂停中，到 {time.strftime('%m-%d %H:%M', time.localtime(s.paused_until))}", None
        if not ctx.get("world_enabled"):
            return "屏幕小世界关着", None
        if in_quiet(time.localtime(now).tm_hour, s.quiet_start, s.quiet_end):
            return f"现在是安静时段（{s.quiet_start}:00–{s.quiet_end}:00）", None
        if self.world.state["activity"]["id"] == "sleep" and self.world.live.phase == "living":
            return "她在睡觉", None
        if ctx.get("busy"):
            return "她正在忙（回答你、评估或改进）", None
        if ctx.get("in_call"):
            return "正在语音通话", None
        if self.world.live.phase != "living":
            return "她正在跟你说话", None
        since = ctx.get("present_since")
        if since is None:
            return "远黛的页面没开着（或在后台）", None
        if now - since < PRESENT_FOR:
            return "页面刚打开", None
        if self.unanswered() >= MAX_UNANSWERED:
            return f"她主动说了 {MAX_UNANSWERED} 次你都没回，等你先开口", None
        n = self.today_count(now)
        if n >= lv["daily"]:
            return f"今天已经主动说了 {n} 次（“{lv['label']}”最多 {lv['daily']} 次）", None
        said = [r for r in self.said() if not r.get("forced")]
        if said and now - said[-1]["t"] < lv["gap"]:
            return f"上次 {hm(said[-1]['t'])} 刚说过，至少隔到 {hm(said[-1]['t'] + lv['gap'])}", None
        if now < self.next_try:
            return f"上次没想好，{hm(self.next_try)} 以后再看", None
        cand = self.candidate(now, routine=lv["routine"])
        if cand is None:
            return "现在没有想跟你说的事", None
        idle = NOTABLE_IDLE if cand["kind"] == "notable" else lv["idle"]
        if now - self.last_user_at < idle:
            return "你刚聊过，等你歇一会儿", None
        return "", cand

    def status(self, s: ShareSettings, ctx: dict) -> dict:
        now = self.clock()
        reason, cand = self.blocked(s, ctx, now)
        said = self.said()
        return {"can": not reason, "reason": reason or "可以主动说了（有想说的事时会说）",
                "today": self.today_count(now), "daily": LEVELS[s.level]["daily"],
                "last": said[-1]["t"] if said else None, "last_text": said[-1]["text"] if said else "",
                "unanswered": self.unanswered()}

    # ----------------------------------------------------- 让模型想一句
    def messages(self, agent, cand: dict, forced: bool = False) -> list[dict]:
        about = "\n".join(
            f"- {hm(e['t'])} {e['text']}" if e.get("kind") != "now" else f"- 你现在正{e['text']}"
            for e in cand["events"])
        past = []
        for r in self.said()[-3:]:
            replied = "用户后来说话了" if r["t"] <= self.last_user_at else "用户还没回"
            past.append(f"- {time.strftime('%m-%d %H:%M', time.localtime(r['t']))}：“{r['text'][:80]}”（{replied}）")
        lines = [
            "（这条不是用户发的，是远黛程序给你的提示，用户看不到。）",
            "现在用户没有在跟你说话。你可以主动跟用户说一句，说说你屏幕小世界里的事：",
            about,
        ]
        if past:
            lines += ["你之前主动说过：", *past]
        lines += [
            "要求：",
            "- 像随口分享，一两句，口语、自然，用你平时的语气；只说上面这些真的发生过的事，不要编房间里没发生的事；"
            "这是你虚构世界里的事，不要说成现实中发生的，也不要说成和用户一起做的。",
            "- 不要要求用户回复，不要说想用户、在等用户、怪用户不理你，不要用情绪让用户觉得必须回应。",
            "- 不要提“程序”“提示”“分享”这些词；可以按前面的说明在开头配一个动作。",
        ]
        if forced:
            lines.append("- 用户在设置里点了“让她现在说一句”想看看效果，这次请说一句。")
        else:
            lines.append(f"- 如果觉得现在说这个没意思、和最近的对话不搭，或者不想打扰用户，就只回答 {SKIP_MARK}。")
        from .agent import plain_context
        context = plain_context(agent.history[-6:])
        while context and context[0]["role"] != "user":     # 从用户的话开始（有的接口要求）
            context.pop(0)
        return ([{"role": "system", "content": agent.system_prompt(query=about)}] + context
                + [{"role": "user", "content": "\n".join(lines)}])

    @staticmethod
    def parse(content: str) -> tuple[str, str, bool]:
        """模型的回答 → (要说的话, 动作, 是否决定不说)。"""
        text, gesture = split_gesture(content or "")
        text = text.strip().strip("“”\"").strip()
        if not text or SKIP_MARK in text or text.strip("【】") == "不说":
            return "", "", True
        return text[:400], gesture, False

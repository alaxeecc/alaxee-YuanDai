"""远黛主动找你说话。

不按时间间隔、不限每天几次：她在自己房间里过日子时（life.py），遇到让她想跟你说的事，会记下一个念头
（world 的 state["urges"]）。你在的时候（远黛的页面开着且在前台；开了摄像头时还要摄像头看到你在电脑前），她停下来没在跟你说话、没在睡觉，
就自己想想要不要说、怎么说——觉得不合适（念头淡了、刚聊过、和最近的对话不搭）可以回答“【不说】”。
你不在的时候她先记着；念头会随时间慢慢变淡，太久了就忘了。

留下的几条底线（不是频率规则，是不打扰、不编造）：
- 正在回答你、语音通话、评估或改进时不说；她已经在跟你说话时不另外插一句；
- 她主动说了两次你都没回，就等你先开口（不用情绪催你回应）；
- 只说她真的想过、记下来的事（念头来自她在房间里的经历），不编房间里没发生过的事。

每次的结果（说了 / 想了想没说 / 模型没回答成功 / 你先开口了所以没说）都记在 data/world/shares.jsonl（只追加），
说了什么、依据的是哪个念头都查得到。世界里的事是虚构的：她的这句话进对话记录，但不进长期记忆的整理。
"""
from __future__ import annotations

import json
import time
from collections import deque

from .gestures import split_gesture

PRESENT_FOR = 3.0          # 页面在前台至少这么久（秒）才算你在（免得刚切过来又切走）
PRESENCE_TTL = 45.0        # 网页多久没报到就当它不在了
HALF_LIFE = 8 * 3600       # 念头每 8 小时淡一半
FORGET_BELOW = 0.2         # 淡到这个程度就忘了（大约 18 小时）
MAX_UNANSWERED = 2         # 连着说了两次你都没回：等你先开口
RETRY_AFTER = 5 * 60       # 模型没回答成功：过一会儿再试（这是出错后的等待，不是说话的频率）
SKIP_MARK = "【不说】"
# 主动开口跟着心情走（12-04，借情绪引擎）：不是频率规则，是让她决定时想到自己的心情（心情本身在系统提示里）
MOOD_SHARE = ("- 想不想说也跟着你现在的心情：开心的时候更愿意分享、话也多一点；闷闷的、在赌气（嘴上说没事）的时候，"
              "可能不太想主动开口，或者只说一句——跟着心情来就好，但不冷战、不拿心情要挟他。")


def hm(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def strength(urge: dict, now: float) -> float:
    """念头还有多强（1 = 刚想到）。"""
    return 0.5 ** (max(0.0, now - float(urge["t"])) / HALF_LIFE)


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

    def record(self, outcome: str, urges: list[dict] | None, text: str = "", gesture: str = "",
               error: str = "", back: str = "") -> dict:
        rec = {"id": self.last_id + 1, "t": round(self.clock(), 3), "outcome": outcome,
               "about": [{"t": u["t"], "text": u["tell"], "happened": u.get("happened", "")} for u in urges or []],
               "text": text, "gesture": gesture, "error": error[:300]}
        if back:
            rec["back"] = back      # 这次是因为你刚回到电脑前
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

    def unanswered(self) -> int:
        return sum(1 for r in self.said() if r["t"] > self.last_user_at)

    # ----------------------------------------------------- 想说什么
    def pending(self, now: float | None = None) -> list[dict]:
        """她还记着的念头（淡到忘了的就丢掉）。"""
        now = self.clock() if now is None else now
        urges = self.world.urges()
        gone = [u["id"] for u in urges if strength(u, now) < FORGET_BELOW]
        if gone:
            self.world.clear_urges(gone)
        return [u for u in urges if u["id"] not in gone]

    # ----------------------------------------------------- 现在能不能说
    def blocked(self, ctx: dict, now: float | None = None) -> str:
        """返回现在不说的原因；空字符串表示她可以想想要不要说了。

        ctx：world_enabled、busy（正在回答/评估/改进）、in_call（语音通话中）、present_since（网页在前台的起始时刻，
        没有就是 None）。"""
        now = self.clock() if now is None else now
        w = self.world
        if not ctx.get("world_enabled"):
            return "屏幕小世界关着"
        if not self.pending(now) and not ctx.get("back"):    # 你刚回到电脑前：没有想说的事也可以想想要不要打个招呼
            return "她现在没有特别想跟你说的事"
        if w.sleeping() and w.live.phase == "living":
            return "她在睡觉（想说的先记着）"
        if ctx.get("busy"):
            return "她正在忙（回答你、评估或改进）"
        if ctx.get("in_call"):
            return "正在语音通话"
        if w.live.phase != "living":
            return "她正在跟你说话"
        since = ctx.get("present_since")
        if since is None or now - since < PRESENT_FOR:
            if ctx.get("camera_absent"):
                return "摄像头没看到你在电脑前，她先记着，等你回来"
            return "你不在（远黛的页面没开着或在后台），她先记着，等你回来"
        if self.unanswered() >= MAX_UNANSWERED:
            return f"她主动说了 {MAX_UNANSWERED} 次你都没回，等你先开口"
        if now < self.next_try:
            return f"刚才没想好（模型没回答成功），{hm(self.next_try)} 以后再想"
        return ""

    def status(self, ctx: dict) -> dict:
        now = self.clock()
        reason = self.blocked(ctx, now)
        said = self.said()
        return {"can": not reason, "reason": reason or "她在想要不要跟你说",
                "urges": [{"t": u["t"], "text": u["tell"], "strength": round(strength(u, now), 2)}
                          for u in self.pending(now)],
                "last": said[-1]["t"] if said else None, "last_text": said[-1]["text"] if said else "",
                "unanswered": self.unanswered()}

    # ----------------------------------------------------- 让她想想怎么说
    def messages(self, agent, urges: list[dict], present_since: float | None = None, back_note: str = "",
                 first: bool = False) -> list[dict]:
        """back_note：摄像头刚看到你（“他刚回到电脑前（离开了大约 40 分钟）”），没有就是空的。
        first：不是离开后回来，是摄像头刚打开时你本来就在（back_note 里写着上次说话是多久以前）。"""
        now = self.clock()
        about = []
        for u in urges:
            ago = int((now - u["t"]) // 60)
            when = f"{ago} 分钟前" if ago < 60 else f"{ago // 60} 小时前"
            faded = "，这个念头已经淡了不少" if strength(u, now) < 0.5 else ""
            seen = f"（当时：{u['happened']}）" if u.get("happened") and u["happened"] != u["tell"] else ""
            real = ("（这是你真的上网看到的，真实的" + (f"，出处：{'、'.join(u['links'][:2])}" if u.get("links") else "") + "）"
                    if u.get("real") else "")
            about.append(f"- {hm(u['t'])}（{when}{faded}）想到：{u['tell']}{seen}{real}")
        past = []
        for r in self.said()[-3:]:
            replied = "用户后来说话了" if r["t"] <= self.last_user_at else "用户还没回"
            past.append(f"- {time.strftime('%m-%d %H:%M', time.localtime(r['t']))}：“{r['text'][:80]}”（{replied}）")
        back = present_since is not None and now - present_since < 120
        if not urges:      # 没有想说的事，只是你刚回来（摄像头看到的）
            lines = ["（这条不是他发的，是远黛程序给你的提示，他看不到。）",
                     f"{back_note}，现在没有在跟你说话。"]
            if past:
                lines += ["你之前主动说过：", *past]
            lines += [
                "你自己决定要不要跟用户打个招呼、怎么说。要求：",
                *(["- 他不是刚回来，你只是刚注意到他在：可以像抬头看见他那样轻轻打个招呼，或者接着上次聊的事；"
                    "刚刚还在聊，就别弄得像久别重逢；很久没说话了，可以多问候一句；不要每次都一样；一两句，口语，用你平时的语气。"]
                  if first else
                  ["- 像平时看到他回来那样自然：离开一小会儿，可以只是随口一句，或者不说；离开很久，可以说得多一点；"
                   "可以接着之前聊的事，不要每次都一样；一两句，口语，用你平时的语气。"]),
                "- 不知道他去做什么了就别猜成事实；不要要求用户回复，不要说想他、一直在等他、怪他走开，不要用情绪让他觉得必须回应。",
                "- 不要提“程序”“提示”“摄像头”这些词；可以按前面的说明在开头配一个动作。",
                f"- 现在不想说，就只回答 {SKIP_MARK}。",
            ]
            return self._wrap(agent, lines, back_note)
        lines = [
            "（这条不是他发的，是远黛程序给你的提示，他看不到。）",
            (back_note or ("他刚回到远黛的页面" if back else "他在远黛的页面上")) + "，现在没有在跟你说话。"
            "你在自己房间里时想跟用户说这些（还没说）：",
            *about,
        ]
        if past:
            lines += ["你之前主动说过：", *past]
        lines += [
            "现在你自己决定要不要说、怎么说。要求：",
            *([("- 你刚注意到他在，可以自然地先打个招呼。" if first else
                 "- 他刚回来，可以自然地先打个招呼（离开了多久你心里有数，不用每次都提）。")] if back_note else []),
            "- 像随口分享，一两句，口语、自然，用你平时的语气；只说上面这些你真的想过的事，不要编房间里没发生的事；"
            "这是你虚构世界里的事，不要说成现实中发生的，也不要说成和用户一起做的"
            + ("；标着“真的上网看到的”那些例外，是真实的，可以说是在网上看到的（他想看可以给网址）。" if any(u.get("real") for u in urges) else "。"),
            "- 不要要求用户回复，不要说想用户、在等用户、怪用户不理你，不要用情绪让用户觉得必须回应。",
            "- 不要提“程序”“提示”“念头”“分享”“虚构”“屏幕”“小世界”这些词；可以按前面的说明在开头配一个动作。",
            MOOD_SHARE,
            f"- 如果念头已经淡了、刚才聊天时已经说过、和最近的对话不搭，或者现在不想说，就只回答 {SKIP_MARK}。",
        ]
        return self._wrap(agent, lines, "；".join(u["tell"] for u in urges))

    @staticmethod
    def _wrap(agent, lines: list[str], query: str) -> list[dict]:
        from .agent import did_carry
        from .conversation import gap_note, short_context
        now = getattr(agent, "now", time.time)()
        context = short_context(agent.history, now)          # 标好时间，从用户的话开始（有的接口要求）
        gap = gap_note(agent.history, now, proactive=True)
        from .memory import as_him                 # 她看到的说明里不出现“用户”（#75；她会跟着叫）
        return ([{"role": "system", "content": agent.system_prompt(query=query)}] + context
                + [{"role": "user", "content": did_carry(agent.history) + as_him("\n".join(lines + ([gap] if gap else [])))}])

    @staticmethod
    def parse(content: str) -> tuple[str, str, bool]:
        """模型的回答 → (要说的话, 动作, 是否决定不说)。"""
        text, gesture = split_gesture(content or "")
        text = text.strip().strip("“”\"").strip()
        if not text or SKIP_MARK in text or text.strip("【】") == "不说":
            return "", "", True
        return text[:400], gesture, False

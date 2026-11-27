"""她答应你的事，到点了真的会说（2026-11-27）。

以前：你说“明天早上九点提醒我交报告”，她会说“好呀”——然后什么也不会发生（她没有闹钟，也不会自己开口），
这是在骗人。一个真的朋友答应了就会记着；她自己说“明天问问你面试怎么样”，第二天也会真的来问。

- 工具 set_reminder / list_reminders / cancel_reminder：到点要跟他说的事（提醒他做什么，或者她自己说好要来问的事）。
  时间写具体的本地时间（“2026-11-18 09:00”），或者“多少分钟后”。可以每天 / 每个工作日 / 每周重复。
- 存在 data/reminders.json；重启、换对话都还在。
- 到点了（服务里每两秒看一次，`AppState.reminders_once`）：她用自己的话说一句（日常模型，带着人设和最近的对话）；
  模型连不上就用一句固定的话——**到点一定要说出来**，不能因为模型出错就不说。说的话：
  进当前对话（她主动说的）、对话页马上显示、桌面右下角弹通知（窗口关着也能看到）、房间开着时她在房间里说。
- 电脑关着错过了：开机后马上补说，并告诉模型晚了多久（让她自然地道个歉）；重复的只补说一次，然后排到下一次。
- 每句话都附上“此刻”（几点、星期几）和她答应过、还没到点的事，她知道现在几点、答应过什么，不会重复定，也能回答“我明天有什么事”。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from .memory import day_label
from .tools import Tool, ToolRegistry

REPEATS = {"": "只这一次", "daily": "每天", "workdays": "每个工作日", "weekly": "每周"}
MAX_ACTIVE = 100             # 同时最多记着多少件（防止模型出错一直定）
LATE_NOTE = 10 * 60          # 晚了超过这么久，告诉她“晚了”
KEEP_DONE = 30 * 86400       # 说过的保留多久（list 里能看到“说过了”）
NOTE_SHOW = 5                # 每句话附上的“答应过的事”最多几件

_TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S",
                 "%Y/%m/%d %H:%M", "%Y-%m-%d")


def parse_when(at: str = "", in_minutes: float | int | str | None = None, now: float | None = None) -> float:
    """返回时间戳。at：本地时间 “2026-11-18 09:00”；in_minutes：多少分钟后。都给了以 in_minutes 为准。"""
    now = time.time() if now is None else now
    if in_minutes not in (None, "", 0, "0"):
        try:
            minutes = float(in_minutes)
        except (TypeError, ValueError):
            raise ValueError("in_minutes 要写数字（多少分钟后）")
        if minutes <= 0:
            raise ValueError("in_minutes 要大于 0")
        return now + minutes * 60
    text = re.sub(r"\s+", " ", str(at or "").strip().replace("：", ":"))
    if not text:
        raise ValueError("要写什么时候：at（本地时间，例如 2026-11-18 09:00）或 in_minutes（多少分钟后）")
    for fmt in _TIME_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if fmt == "%Y-%m-%d":
                dt = dt.replace(hour=9)                      # 只说了哪天：早上九点
            return dt.timestamp()
        except ValueError:
            continue
    raise ValueError(f"看不懂时间“{text}”：请写成 2026-11-18 09:00 这样的本地时间，或者用 in_minutes")


def next_time(due: float, repeat: str, after: float) -> float | None:
    """重复的提醒：after 之后的下一次。不重复返回 None。"""
    if not repeat:
        return None
    dt = datetime.fromtimestamp(due)
    step = timedelta(days=7 if repeat == "weekly" else 1)
    while True:
        dt += step
        if repeat == "workdays" and dt.weekday() >= 5:
            continue
        if dt.timestamp() > after:
            return dt.timestamp()


def when_text(ts: float, now: float | None = None) -> str:
    """“今天 21:00”“明天 09:00”“11-20 周五 09:00”。"""
    now = time.time() if now is None else now
    d, today = datetime.fromtimestamp(ts).date(), datetime.fromtimestamp(now).date()
    hm = time.strftime("%H:%M", time.localtime(ts))
    days = (d - today).days
    if days == 0:
        return f"今天 {hm}"
    if days == 1:
        return f"明天 {hm}"
    if days == 2:
        return f"后天 {hm}"
    return day_label(ts, with_time=True)


def ago_text(secs: float) -> str:
    m = secs / 60
    if m < 90:
        return f"{max(1, round(m))} 分钟"
    if m < 36 * 60:
        return f"{round(m / 60)} 小时"
    return f"{round(m / 1440)} 天"


class Reminders:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.RLock()
        self._items: list[dict] | None = None

    # ---------- 存取 ----------
    def _load(self) -> list[dict]:
        if self._items is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self._items = [x for x in data.get("items", []) if isinstance(x, dict) and x.get("id")]
            except (OSError, ValueError, AttributeError):
                self._items = []
        return self._items

    def _save(self) -> None:
        items = self._load()
        now = self.clock()
        items[:] = [x for x in items if x.get("status") == "pending" or now - float(x.get("done_at") or 0) < KEEP_DONE]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".reminders-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _new_id(self) -> str:
        ids = {x["id"] for x in self._load()}
        n = len(ids) + 1
        while f"r{n}" in ids:
            n += 1
        return f"r{n}"

    # ---------- 工具 ----------
    def add(self, what: str, at: str = "", in_minutes=None, repeat: str = "", said: str = "") -> str:
        what = " ".join(str(what or "").split())
        if not what:
            return "错误：what 不能为空（到点要跟他说什么）"
        if len(what) > 200:
            return "错误：what 写成一句话（200 字以内）"
        repeat = str(repeat or "").strip()
        if repeat not in REPEATS:
            return f"错误：repeat 只能是 {', '.join(k for k in REPEATS if k)}，或者不写（只这一次）"
        now = self.clock()
        try:
            due = parse_when(at, in_minutes, now)
        except ValueError as e:
            return f"错误：{e}"
        if due <= now + 5:
            if not repeat:
                return f"错误：{day_label(due, with_time=True)} 已经过去了（现在是 {day_label(now, with_time=True)}）。请写将来的时间"
            due = next_time(due, repeat, now) or due
        with self._lock:
            items = self._load()
            pending = [x for x in items if x.get("status") == "pending"]
            if len(pending) >= MAX_ACTIVE:
                return f"错误：已经记着 {MAX_ACTIVE} 件还没到点的事了，先用 cancel_reminder 取消不需要的"
            for x in pending:
                if x["what"] == what and abs(float(x["due"]) - due) < 60:
                    return f"这件事已经定好了 [{x['id']}]：{when_text(due, now)}，不用重复定。"
            item = {"id": self._new_id(), "what": what, "due": round(due, 1), "repeat": repeat,
                    "status": "pending", "created_at": round(now, 1), "said": str(said or "")[:300]}
            items.append(item)
            self._save()
        rep = f"，{REPEATS[repeat]}" if repeat else ""
        return (f"定好了 [{item['id']}]：{when_text(due, now)}（{day_label(due, with_time=True)}{rep}）跟他说“{what}”。"
                "到点你会主动开口（窗口关着也会在电脑右下角弹通知）。")

    def cancel(self, reminder_id: str) -> str:
        with self._lock:
            for x in self._load():
                if x["id"] == str(reminder_id).strip() and x.get("status") == "pending":
                    x["status"], x["done_at"] = "cancelled", round(self.clock(), 1)
                    self._save()
                    return f"取消了 [{x['id']}]：{x['what']}"
        return f"没有找到还没到点的 [{reminder_id}]，用 list_reminders 看看编号"

    def pending(self) -> list[dict]:
        with self._lock:
            return sorted((dict(x) for x in self._load() if x.get("status") == "pending"), key=lambda x: x["due"])

    def list_text(self) -> str:
        now = self.clock()
        items = self.pending()
        if not items:
            out = "现在没有定好的提醒。"
        else:
            out = "还没到点的（按时间排）：\n" + "\n".join(
                f"- [{x['id']}] {when_text(x['due'], now)}{('，' + REPEATS[x['repeat']]) if x.get('repeat') else ''}：{x['what']}"
                for x in items)
        with self._lock:
            done = [x for x in self._load() if x.get("status") == "done"][-5:]
        if done:
            out += "\n最近说过的：\n" + "\n".join(f"- {day_label(float(x['done_at']), with_time=True)}：{x['what']}" for x in done)
        return out

    # ---------- 到点 ----------
    def due(self) -> list[dict]:
        now = self.clock()
        with self._lock:
            return [dict(x) for x in self._load() if x.get("status") == "pending" and float(x["due"]) <= now]

    def mark_said(self, reminder_id: str, text: str) -> None:
        """说过了：不重复的标为说过；重复的排到下一次（错过的几次不一个个补）。"""
        now = self.clock()
        with self._lock:
            for x in self._load():
                if x["id"] != reminder_id or x.get("status") != "pending":
                    continue
                x["last_said"], x["last_text"], x["times"] = round(now, 1), text[:300], int(x.get("times") or 0) + 1
                nxt = next_time(float(x["due"]), x.get("repeat") or "", now)
                if nxt is None:
                    x["status"], x["done_at"] = "done", round(now, 1)
                else:
                    x["due"] = round(nxt, 1)
                self._save()
                return

    def note(self) -> str:
        """附在每句话后面：此刻几点，她答应过、还没到点的事。"""
        now = self.clock()
        out = f"此刻：{day_label(now, with_time=True)}"
        items = [x for x in self.pending() if x["due"] > now]     # 到点了的正在说，不算“还没到点”
        if items:
            shown = items[:NOTE_SHOW]
            more = f"（还有 {len(items) - len(shown)} 件，用 list_reminders 看）" if len(items) > len(shown) else ""
            out += "\n你答应到点跟他说的事（到点你会自动开口，不用现在说）：\n" + "\n".join(
                f"- [{x['id']}] {when_text(x['due'], now)}：{x['what']}" for x in shown) + more
        return out

    # ---------- 到点说什么 ----------
    def prompt_for(self, item: dict) -> str:
        now = self.clock()
        late = now - float(item["due"])
        lines = [f"现在是 {day_label(now, with_time=True)}。"]
        made = day_label(float(item.get("created_at") or now), with_time=True)
        lines.append(f"你在 {made} 答应过：到 {day_label(float(item['due']), with_time=True)} 跟他说——{item['what']}。")
        if item.get("said"):
            lines.append(f"（当时他的原话：{item['said']}）")
        if late > LATE_NOTE:
            lines.append(f"不过已经晚了 {ago_text(late)}（电脑关着或你没能准时开口），说的时候自然地带一句。")
        lines.append("现在主动跟他说。像朋友发消息那样，用你自己的话说一两句：口语、自然，接得上最近聊的；"
                     "别写成“提醒：……”这种通知格式，也别解释你是怎么记得的。只输出你要说的话。")
        return "\n".join(lines)

    def fallback_text(self, item: dict) -> str:
        late = self.clock() - float(item["due"])
        head = f"抱歉晚了 {ago_text(late)}——" if late > LATE_NOTE else "到点啦，"
        return f"{head}{item['what']}"


def register_reminder_tools(registry: ToolRegistry, reminders: Reminders) -> None:
    registry.register(Tool(
        name="set_reminder",
        description=(
            "定一件到点要主动跟他说的事：他让你提醒他做什么（“明早九点提醒我交报告”），或者你自己说好要来问的"
            "（“明天问问你面试怎么样”）。到点你会自己开口（窗口关着也会在电脑右下角弹通知）。"
            "你说“到时候提醒你/到时候来问你”之前，一定先用它定好——没定好就别这么说，你没有别的办法记着时间。"
            "时间用 at 写具体的本地时间（按“此刻”换算：“明早九点”→ 明天的日期 09:00），或者用 in_minutes 写多少分钟后。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "what": {"type": "string", "description": "到点跟他说什么，一句话，例如“该交季度报告了”“问他面试怎么样”"},
                "at": {"type": "string", "description": "本地时间，格式 2026-11-18 09:00"},
                "in_minutes": {"type": "number", "description": "多少分钟后（“半小时后提醒我”= 30）；给了就不用 at"},
                "repeat": {"type": "string", "enum": [k for k in REPEATS if k],
                           "description": "要重复才写：daily 每天，workdays 每个工作日，weekly 每周"},
                "said": {"type": "string", "description": "他当时的原话（摘最关键的一句）"},
            },
            "required": ["what"],
        },
        fn=lambda what="", at="", in_minutes=None, repeat="", said="": reminders.add(what, at, in_minutes, repeat, said),
        bookkeeping=True,
    ))
    registry.register(Tool(
        name="list_reminders",
        description="看你答应过、还没到点的事，和最近说过的。他问“我明天有什么事”“你要提醒我什么”时用。",
        parameters={"type": "object", "properties": {}},
        fn=lambda: reminders.list_text(),
        read_only=True,
        bookkeeping=True,
    ))
    registry.register(Tool(
        name="cancel_reminder",
        description="取消一件还没到点的事（他说不用提醒了、事情已经做完了、时间改了——改时间就先取消再重新定）。",
        parameters={"type": "object", "properties": {"id": {"type": "string", "description": "编号，例如 r3"}},
                    "required": ["id"]},
        fn=lambda id="": reminders.cancel(id),
        bookkeeping=True,
    ))


BUSY_WAIT = 120              # 到点时她正在回答你：等她答完再说，最多等这么久


def compose(agent, item: dict, reminders: "Reminders", timeout: float = 60.0) -> tuple[str, str, bool]:
    """到点说的话：(话, 动作, 是不是她自己说的)。模型出错 / 超时就用固定的一句——到点一定要说出来。"""
    from .agent import plain_context, wait_for
    from .gestures import split_gesture
    from .usage import as_purpose
    try:
        context = plain_context(agent.history[-6:])
        while context and context[0]["role"] != "user":
            context.pop(0)
        msgs = ([{"role": "system", "content": agent.system_prompt(query=item["what"])}] + context
                + [{"role": "user", "content": "（这条不是用户发的，是远黛程序给你的提示，用户看不到。）\n"
                    + reminders.prompt_for(item)}])
        llm = agent.llm
        how, resp = wait_for(lambda: as_purpose("到点说的话", lambda: llm.chat(msgs, None)), timeout, lambda: False)
        if how == "ok":
            text, gesture = split_gesture((resp or {}).get("content") or "")
            text = text.strip().strip("“”\"").strip()
            if text:
                return text[:400], gesture, True
    except Exception:  # noqa: BLE001 — 模型出错：照样说
        pass
    return reminders.fallback_text(item), "", False


__all__ = ["Reminders", "register_reminder_tools", "parse_when", "next_time", "when_text"]

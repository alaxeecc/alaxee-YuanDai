"""远黛的屏幕小世界：世界状态、连续生活线、和用户交流时的原地转头、走近凑近、回去（与渲染无关）。

- 生活按规则推进（world/room.yaml），不调用模型；状态和事件存在 data/world/。
- 世界时间 = 现实的本地时间。远黛没在运行的时段，重新打开时按规则补算，事件标为“离线推演”；
  已经记下的事件不会被改写或重新生成（种子 + 事件发生时刻决定随机选择，补算只往后追加）。
- 交流（打字聊天、语音通话、在房间窗口里点她）是真实发生的事：她暂停手上的活动、原地转过头来说，
  说完一会儿后回去继续原来的活动，进度不丢。要不要走到屏幕前身体前倾凑近、挥手、笑……由她自己按说的话决定
  （回答开头的【动作：…】，见 gestures.py），不按聊了多少条来触发。
- 渲染端（现在是网页临时窗口，以后是 UE5）只通过 snapshot() 这份状态来画，协议见 docs/WORLD.md。
- 世界里的事是虚构的：不进长期记忆，不当作现实证据；提示词里也这样告诉远黛。
"""
from __future__ import annotations

import asyncio
import json
import math
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from . import gestures
from .config import PROJECT_ROOT

PROTOCOL_VERSION = 3            # 3：动作由她自己决定（state.gesture）；凑近只在她选了“凑近”时发生；去掉 approach 设置
DEFAULT_DEFINITION = PROJECT_ROOT / "world" / "room.yaml"
SCREEN_SPOT = "screen_front"
OFFLINE_GAP = 120.0            # 两次推进相隔超过这么久（秒），认为中间远黛没在运行（或电脑睡眠了）→ 离线推演
MAX_CATCHUP = 3 * 24 * 3600    # 最多补算最近 3 天
SAVE_EVERY = 30.0              # 至少每 30 秒存一次“推进到哪了”，离线判断才准
EVENT_MEMORY = 400
GESTURE_HOLD = 2.5             # 原地的动作（挥手、笑……）说完后再保持一会儿


class DefinitionError(ValueError):
    pass


# ---------------------------------------------------------------- 世界定义


def load_definition(path: Path | None = None) -> dict:
    path = Path(path or DEFAULT_DEFINITION)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    problems = lint_definition(data)
    if problems:
        raise DefinitionError("；".join(problems))
    return data


def lint_definition(d: dict) -> list[str]:
    out = []
    spots = d.get("spots") or {}
    if SCREEN_SPOT not in spots:
        out.append(f"缺少屏幕前的位置 {SCREEN_SPOT}")
    for sid, s in spots.items():
        if not (0 <= float(s.get("x", -1)) <= 1 and 0 <= float(s.get("z", -1)) <= 1):
            out.append(f"位置 {sid} 的坐标要在 0–1 之间")
    acts = d.get("activities") or []
    if not acts:
        out.append("没有活动")
    seen = set()
    for a in acts:
        aid = a.get("id")
        if not aid or aid in seen:
            out.append(f"活动 id 缺失或重复：{aid}")
        seen.add(aid)
        if a.get("spot") not in spots:
            out.append(f"活动 {aid} 的地点 {a.get('spot')} 不存在")
        lo, hi = (a.get("minutes") or [0, 0])[:2]
        if not (0 < lo <= hi):
            out.append(f"活动 {aid} 的时长不对")
        for h in a.get("hours") or []:
            if len(h) != 2 or not all(0 <= x <= 24 for x in h):
                out.append(f"活动 {aid} 的时间段不对：{h}")
    if not d.get("books"):
        out.append("没有书")
    for need, items in ((d.get("milestones") or {}).items()):
        for m in items or []:
            if not isinstance(m, dict) or not str(m.get("text") or "").strip() or not 0 < float(m.get("at", -1)) <= 100:
                out.append(f"小事 {need} 写得不对：{m}")
    # 每个小时都至少有一个活动可做，否则生活会卡住
    for hour in range(24):
        if not any(_in_hours(a, hour) for a in acts):
            out.append(f"{hour} 点没有可做的活动")
            break
    return out


def _in_hours(act: dict, hour: int) -> bool:
    for lo, hi in act.get("hours") or [[0, 24]]:
        if (lo <= hour < hi) if lo <= hi else (hour >= lo or hour < hi):
            return True
    return False


# ---------------------------------------------------------------- 世界


@dataclass
class WorldOptions:
    closeup: bool = True          # 允许她走过来凑近屏幕（什么时候由她自己决定；用户可以关掉，只原地转头说）
    life_running: bool = True     # 生活推进（关掉后她停在当前活动，时间不推进她的日常）
    return_delay: float = 15.0    # 说完多久没有新的交流就回去继续活动（秒）


@dataclass
class _Live:
    """交流时的实时状态（不需要存盘：重启后她就在原来的活动里）。"""
    phase: str = "living"         # living / turned（原地转头说话）/ approaching / at_screen / returning
    move_from: str = ""
    move_to: str = ""
    move_start: float = 0.0
    move_end: float = 0.0
    paused_at: float | None = None
    hold: bool = False            # 语音通话中：一直待在屏幕前
    thinking: bool = False
    speaking: bool = False
    utterance: dict | None = None
    lean: bool = False            # 这句话她选了“凑近”
    gesture: str = ""             # 这句话配的动作 id
    gesture_until: float = 0.0
    turn_on_arrival: bool = False # 往回走的路上又被叫：走到了就转过头来
    release_at: float | None = None
    source: str = ""
    sources: set = field(default_factory=set)


class World:
    def __init__(self, data_dir: Path, definition: dict | None = None, clock: Callable[[], float] = time.time,
                 options: WorldOptions | None = None, seed: int | None = None):
        self.dir = Path(data_dir) / "world"
        self.defn = definition or load_definition()
        self.clock = clock
        self.opts = options or WorldOptions()
        self.lock = threading.RLock()
        self.acts = {a["id"]: a for a in self.defn["activities"]}
        self.spots = self.defn["spots"]
        self.needs_cfg = self.defn.get("needs") or {}
        self.events: deque[dict] = deque(maxlen=EVENT_MEMORY)
        self.seq = 0
        self.live = _Live()
        self._last_save = 0.0
        self._utt = 0
        self.state = self._load(seed)
        if "life_paused_at" in self.state:   # 上次关掉时日常是暂停的：保持暂停，不补算
            self.opts.life_running = False

    # ----------------------------------------------------- 存取
    def _load(self, seed: int | None) -> dict:
        now = self.clock()
        try:
            st = json.loads((self.dir / "state.json").read_text(encoding="utf-8"))
            if st.get("activity", {}).get("id") not in self.acts:
                raise ValueError("活动在新的世界定义里不存在")
        except (OSError, ValueError, json.JSONDecodeError):
            st = None
        try:
            for line in (self.dir / "events.jsonl").read_text(encoding="utf-8").splitlines()[-EVENT_MEMORY:]:
                try:
                    self.events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except OSError:
            pass
        if st is not None:
            return st
        books = self.defn["books"]
        st = {
            "version": 1, "seed": seed if seed is not None else random.randrange(1 << 30),
            "created": now, "last_tick": now, "needs_at": now,
            "needs": {"plant_water": 70.0, "plant_growth": 20.0, "desk_tidy": 60.0},
            "book": {"title": books[0]["title"], "pages": books[0]["pages"], "page": 0.0},
            "books_done": [], "activity": None,
        }
        self.state = st
        first = self._choose(now)
        self._start(first, now, "live", announce=True)
        self._save(force=True)
        return st

    def _save(self, force: bool = False) -> None:
        now = self.clock()
        if not force and now - self._last_save < SAVE_EVERY:
            return
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / ".state.tmp"
            tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
            for attempt in range(3):     # Windows 上杀毒软件/索引偶尔占着文件，稍等再试
                try:
                    tmp.replace(self.dir / "state.json")
                    break
                except PermissionError:
                    if attempt == 2:
                        raise
                    time.sleep(0.05)
        except OSError:
            return                       # 这次没存上：下次再存（世界出错不能影响聊天）
        self._last_save = now

    def _log(self, t: float, kind: str, text: str, mode: str, **extra) -> dict:
        ev = {"t": round(t, 3), "recorded": round(self.clock(), 3), "kind": kind, "text": text, "mode": mode,
              "world": kind != "interaction", **extra}
        self.events.append(ev)
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / "events.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return ev

    def _changed(self) -> None:
        self.seq += 1

    # ----------------------------------------------------- 生活推进
    def _choose(self, t: float) -> dict:
        """在时刻 t 选下一个活动：同样的种子和时刻总是选同一个（补算可重复、不会换一个过去）。"""
        rng = random.Random(f"{self.state['seed']}:{int(t)}")
        hour = time.localtime(t).tm_hour
        prev = (self.state.get("activity") or {}).get("id")
        needs = self.state["needs"]
        choices, weights = [], []
        for a in self.defn["activities"]:
            if not _in_hours(a, hour) or (a["id"] == prev and a["id"] != "sleep"):
                continue
            w = float(a.get("weight", 1))
            if a.get("effect") == "water":
                w *= 12 if needs["plant_water"] < 35 else (0 if needs["plant_water"] > 85 else 1)
            if a.get("effect") == "tidy":
                w *= 8 if needs["desk_tidy"] < 40 else (0 if needs["desk_tidy"] > 90 else 1)
            if w > 0:
                choices.append(a)
                weights.append(w)
        if not choices:   # 只有上一个活动能做（例如夜里继续睡）
            return self.acts[prev] if prev in self.acts else self.defn["activities"][0]
        return rng.choices(choices, weights)[0]

    def _start(self, act: dict, t: float, mode: str, announce: bool = True) -> None:
        rng = random.Random(f"{self.state['seed']}:len:{int(t)}")
        lo, hi = act["minutes"][:2]
        minutes = rng.uniform(lo, hi)
        prev_spot = (self.state.get("activity") or {}).get("spot")
        self.state["activity"] = {"id": act["id"], "spot": act["spot"], "started": t, "ends": t + minutes * 60,
                                  "credited": t}
        if announce:
            self._log(t, "activity", self.describe(act, start=True), mode, activity=act["id"])
        if mode == "live" and prev_spot and prev_spot != act["spot"] and self.live.phase == "living":
            self._move(prev_spot, act["spot"], self.clock())
        self._changed()

    def _decay(self, until: float, mode: str = "live") -> None:
        hours = max(0.0, until - self.state["needs_at"]) / 3600
        if hours <= 0:
            return
        n, c = self.state["needs"], self.needs_cfg
        if n["plant_water"] > 30:
            before = n["plant_growth"]
            n["plant_growth"] = min(100.0, n["plant_growth"] + c.get("plant_growth_per_hour", 0.15) * hours)
            for m in (self.defn.get("milestones") or {}).get("plant_growth") or []:
                if before < float(m["at"]) <= n["plant_growth"]:
                    self._log(until, "moment", str(m["text"]), mode, notable=True)
        n["plant_water"] = max(0.0, n["plant_water"] + c.get("plant_water_per_hour", -2.5) * hours)
        n["desk_tidy"] = max(0.0, n["desk_tidy"] + c.get("desk_tidy_per_hour", -1.5) * hours)
        self.state["needs_at"] = until

    def _credit(self, until: float, mode: str, finished: bool) -> None:
        """把活动从上次记账到 until 的效果算进去（读书进度、浇花、整理）。"""
        a = self.state["activity"]
        act = self.acts[a["id"]]
        minutes = max(0.0, until - a["credited"]) / 60
        a["credited"] = until
        effect = act.get("effect")
        if effect == "read" and minutes > 0:
            b = self.state["book"]
            before = b["page"]
            b["page"] = min(float(b["pages"]), b["page"] + minutes * self.needs_cfg.get("read_pages_per_minute", 0.8))
            if before < b["pages"] / 2 <= b["page"] < b["pages"]:
                self._log(until, "moment", f"《{b['title']}》读到一半了", mode, notable=True)
            if b["page"] >= b["pages"]:
                self.state["books_done"].append(b["title"])
                self._log(until, "goal", f"读完了《{b['title']}》", mode, notable=True)
                nxt = self._next_book()
                self.state["book"] = {"title": nxt["title"], "pages": nxt["pages"], "page": 0.0}
        elif effect == "water" and finished:
            self.state["needs"]["plant_water"] = 100.0
        elif effect == "tidy" and finished:
            self.state["needs"]["desk_tidy"] = 100.0

    def _next_book(self) -> dict:
        done = self.state["books_done"]
        books = self.defn["books"]
        for b in books:
            if b["title"] not in done:
                return b
        return books[len(done) % len(books)]   # 都读过了：按顺序重读

    def advance(self, now: float | None = None) -> list[dict]:
        """把生活推进到 now，返回新产生的事件。"""
        with self.lock:
            now = self.clock() if now is None else now
            st = self.state
            before = len(self.events)
            gap = now - st["last_tick"]
            if not self.opts.life_running or self.live.paused_at is not None:
                if self.opts.life_running:      # 交流中：活动暂停，但花照样会干
                    self._decay(now)
                st["last_tick"] = now
                self._save()
                return []
            mode = "offline_inferred" if gap > OFFLINE_GAP else "live"
            if mode == "offline_inferred":
                start = st["last_tick"]
                if gap > MAX_CATCHUP:   # 太久没打开：只补算最近 3 天，前面那段如实说明没有推演
                    start = now - MAX_CATCHUP
                    self._log(st["last_tick"], "offline", f"远黛有 {gap / 86400:.0f} 天没在运行，只按规则补算了最近 3 天", mode,
                              span=[st["last_tick"], now])
                    a = st["activity"]
                    shift = start - a["credited"]
                    a["started"] += shift
                    a["ends"] += shift
                    a["credited"] = start
                    st["needs_at"] = max(st["needs_at"], start)
                else:
                    # 事件时间记在没运行那段的开头（时间线保持有序），记录时间是现在
                    self._log(st["last_tick"], "offline", "远黛这段时间没在运行，下面的日常是重新打开时按规则补算的（离线推演）",
                              mode, span=[st["last_tick"], now])
            guard = 0
            while st["activity"]["ends"] <= now and guard < 2000:
                guard += 1
                t = st["activity"]["ends"]
                self._decay(t, mode)
                self._credit(t, mode, finished=True)
                self._start(self._choose(t), t, mode)
            self._decay(now, mode)
            self._credit(now, mode, finished=False)
            st["last_tick"] = now
            new = list(self.events)[before:] if len(self.events) > before else []
            self._save(force=bool(new))
            if new:
                self._changed()
            return new

    # ----------------------------------------------------- 交流
    def _pos(self, spot: str) -> tuple[float, float]:
        s = self.spots[spot]
        return float(s["x"]), float(s["z"])

    def _move(self, a: str, b: str, now: float) -> None:
        (x1, z1), (x2, z2) = self._pos(a), self._pos(b)
        dist = math.hypot(x2 - x1, (z2 - z1) * 1.4)
        lv = self.live
        lv.move_from, lv.move_to, lv.move_start = a, b, now
        lv.move_end = now + 0.8 + dist * 3.2     # 走路时间：大约按距离算（渲染端照这个时间走完）

    def configure(self, closeup: bool | None = None, life_running: bool | None = None) -> None:
        """改设置。暂停生活期间她停在当前活动；恢复后接着做，暂停的时间不算进去（不会一下子补出一串活动）。"""
        with self.lock:
            now = self.clock()
            if closeup is not None and closeup != self.opts.closeup:
                self.opts.closeup = closeup
                self._changed()
            if life_running is not None and life_running != self.opts.life_running:
                st = self.state
                if not life_running:
                    self.advance(now)
                    st["life_paused_at"] = now
                else:
                    paused = now - float(st.pop("life_paused_at", now))
                    st["activity"]["ends"] += paused
                    st["activity"]["credited"] = now
                    st["needs_at"] = now
                    st["last_tick"] = now
                self.opts.life_running = life_running
                self._save(force=True)
                self._changed()

    def _where(self, now: float) -> str:
        lv = self.live
        if lv.move_to and now < lv.move_end:   # 还在路上：按走到一半前后算从哪出发
            return lv.move_from if now < (lv.move_start + lv.move_end) / 2 else lv.move_to
        if lv.phase in ("approaching", "at_screen"):
            return SCREEN_SPOT
        return self.state["activity"]["spot"]

    def call(self, source: str = "chat") -> None:
        """用户来找她（或她主动找用户，source="share"）：暂停活动，原地转过头来（已经在屏幕前就待着）。
        重复调用只是延长停留。"""
        with self.lock:
            now = self.clock()
            lv = self.live
            lv.release_at = None
            lv.sources.add(source)
            lv.source = source
            if lv.phase in ("approaching", "at_screen", "turned"):
                self._changed()
                return
            if lv.phase == "returning":       # 正往回走：走到了就转过头来
                lv.turn_on_arrival = True
                self._changed()
                return
            self.advance(now)
            act = self.acts[self.state["activity"]["id"]]
            if lv.paused_at is None:
                self._credit(now, "live", finished=False)
                lv.paused_at = now
            turn = "醒过来，坐起来转过头" if act["id"] == "sleep" else "转过头来"
            if source == "share":
                text = f"她想跟你说件事，{turn}"
            else:
                how = {"chat": "你发来消息", "voice": "你打来语音", "window": "你在窗口里叫她"}.get(source, "你来找她")
                text = f"{how}，她{turn}"
            self._log(now, "interaction", text, "live", source=source)
            lv.phase = "turned"
            self._changed()

    def _come_over(self, now: float) -> None:
        """她自己想凑近说（选了“凑近”）：走到屏幕前。"""
        lv = self.live
        if lv.phase in ("approaching", "at_screen"):
            return
        if lv.paused_at is None:
            self._credit(now, "live", finished=False)
            lv.paused_at = now
        self._log(now, "interaction", "她想凑近了说，走到屏幕前", "live")
        self._move(self._where(now), SCREEN_SPOT, now)
        lv.phase = "approaching"

    def set_thinking(self, on: bool) -> None:
        with self.lock:
            if self.live.thinking != on:
                self.live.thinking = on
                self._changed()

    def say(self, text: str, voice: bool = False, gesture: str = "") -> None:
        """她开口说一段话，配上她自己选的动作。

        打字聊天：按字数估计说多久（渲染端据此动嘴、显示字幕）；她选了“凑近”就先走到屏幕前，到了再开口。
        语音：声音已经在放，嘴型由 set_speaking 控制；选了“凑近”就边说边走过来。
        """
        with self.lock:
            now = self.clock()
            lv = self.live
            text = " ".join((text or "").split())
            if not text:
                return
            lean = gesture == "lean_in" and self.opts.closeup
            if lean:
                self._come_over(now)
            start = now
            if lean and not voice and lv.phase == "approaching":
                start = max(now, lv.move_end)          # 走到了再说
            self._utt += 1
            dur = 0.0 if voice else min(30.0, max(1.5, len(text) / 6.5))
            lv.utterance = {"id": self._utt, "text": text[:600], "started": start, "duration": dur,
                            "voice": voice, "gesture": gesture if (lean or gesture != "lean_in") else ""}
            lv.lean = lean
            lv.gesture = "" if gesture == "lean_in" else gesture
            lv.gesture_until = start + (dur or 4.0) + GESTURE_HOLD
            lv.thinking = False
            if not voice:
                lv.speaking = start <= now
            self._changed()

    def set_speaking(self, on: bool) -> None:
        with self.lock:
            if self.live.speaking != on:
                self.live.speaking = on
                if on:
                    self.live.thinking = False
                    self.live.release_at = None
                self._changed()

    def hold(self, on: bool) -> None:
        """语音通话期间一直待在屏幕前。"""
        with self.lock:
            self.live.hold = on
            if on:
                self.live.release_at = None
            self._changed()

    def release(self, delay: float | None = None) -> None:
        """这次交流说完了：过一会儿（没有新的交流）就回去。"""
        with self.lock:
            now = self.clock()
            u = self.live.utterance
            end = now
            if u and not u.get("voice"):
                end = max(now, u["started"] + u["duration"])
            self.live.thinking = False
            self.live.release_at = end + (self.opts.return_delay if delay is None else delay)
            self._changed()

    def tick(self, now: float | None = None) -> None:
        """推进交流状态（到达、说完、回去）。由后台每零点几秒调用。"""
        with self.lock:
            now = self.clock() if now is None else now
            lv = self.live
            u = lv.utterance
            if u and not u.get("voice"):
                talking = u["started"] <= now < u["started"] + u["duration"]
                if talking != lv.speaking and not (talking and u.get("done")):
                    lv.speaking = talking
                    if not talking:
                        u["done"] = True
                    self._changed()
            if lv.gesture and now >= lv.gesture_until and not lv.speaking:
                lv.gesture = ""
                self._changed()
            if lv.phase == "approaching" and now >= lv.move_end:
                lv.phase = "at_screen"
                self._changed()
            elif (lv.phase == "at_screen" and not lv.hold and not lv.speaking and lv.release_at is not None
                  and now >= lv.release_at):
                lv.phase = "returning"
                lv.release_at = None
                lv.utterance = None
                lv.lean = False
                lv.gesture = ""
                self._move(SCREEN_SPOT, self.state["activity"]["spot"], now)
                self._changed()
            elif lv.phase == "returning" and now >= lv.move_end:
                if lv.turn_on_arrival:
                    lv.turn_on_arrival = False
                    lv.phase = "turned"
                    lv.move_to = ""
                    self._changed()
                else:
                    self._resume(now)
            elif (lv.phase == "turned" and not lv.hold and not lv.speaking and lv.release_at is not None
                  and now >= lv.release_at):
                lv.release_at = None
                lv.utterance = None
                lv.gesture = ""
                self._resume(now)

    def _resume(self, now: float) -> None:
        lv = self.live
        a = self.state["activity"]
        if lv.paused_at is not None:
            paused = now - lv.paused_at
            a["ends"] += paused           # 被打断的时间不算进活动：回来接着做，进度不丢
            a["credited"] = now
            self.state["needs_at"] = max(self.state["needs_at"], lv.paused_at)
            lv.paused_at = None
        act = self.acts[a["id"]]
        back = "转回去" if lv.phase == "turned" else "回去"
        self._log(now, "interaction", f"说完话，她{back}继续{self.bare(act)}", "live")
        lv.phase = "living"
        lv.sources.clear()
        lv.move_to = ""
        self.state["last_tick"] = now
        self._save(force=True)
        self._changed()

    # ----------------------------------------------------- 给渲染端和远黛看的
    def describe(self, act: dict, start: bool = False, short: bool = False) -> str:
        book = self.state["book"]["title"] if self.state else ""
        if short:
            return {"read": "手里的书", "write": "笔", "water_plant": "水壶", "tidy_desk": "手里的东西",
                    "pick_book": "挑书", "window": "窗边的风景", "rest": "休息", "sleep": "睡觉"}.get(act["id"], act["name"])
        if act["id"] == "read" and book:
            return f"在{self.spots[act['spot']]['name']}读《{book}》" if start else f"读《{book}》"
        return act["name"]

    def bare(self, act: dict) -> str:
        """不带地点的活动说法：“读《小王子》”“写东西”“看外面”。"""
        if act["id"] == "read":
            return f"读《{self.state['book']['title']}》"
        return act["name"].removeprefix("在" + self.spots[act["spot"]]["name"])

    def activity_text(self) -> str:
        a = self.state["activity"]
        act = self.acts[a["id"]]
        b = self.state["book"]
        if act["id"] == "read":
            return f"在{self.spots[act['spot']]['name']}读《{b['title']}》（第 {int(b['page'])}/{b['pages']} 页）"
        return f"在{self.spots[act['spot']]['name']}{self.bare(act)}"

    def snapshot(self) -> dict:
        with self.lock:
            now = self.clock()
            lv = self.live
            a = self.state["activity"]
            act = self.acts[a["id"]]
            moving = bool(lv.move_to) and now < lv.move_end
            base = "sit_rest" if act["id"] == "sleep" else act["pose"]   # 原地说话时的身体姿势（睡着时先坐起来）
            if lv.phase == "at_screen":
                pose = "lean_in" if lv.lean and self.opts.closeup else "stand_talk"
            elif moving or lv.phase in ("approaching", "returning"):
                pose = "walk"
            elif lv.phase == "turned":
                pose = "turn_talk"
            else:
                pose = act["pose"]
            spot = lv.move_to if moving else (SCREEN_SPOT if lv.phase in ("approaching", "at_screen") else a["spot"])
            n = self.state["needs"]
            return {
                "type": "state", "protocol": PROTOCOL_VERSION, "seq": self.seq, "now": now,
                "scene": self.defn["scene"]["id"], "definition_version": self.defn.get("version", 1),
                "phase": lv.phase, "spot": spot, "pose": pose, "base_pose": base,
                "look": "viewer" if lv.phase in ("turned", "at_screen") else "",
                "move": {"from": lv.move_from, "to": lv.move_to, "start": lv.move_start, "end": lv.move_end}
                if moving else None,
                "prop": "" if lv.phase != "living" else act.get("prop", ""),
                "activity": {"id": act["id"], "name": act["name"], "spot": a["spot"], "pose": act["pose"],
                             "started": a["started"], "ends": a["ends"], "paused": lv.paused_at is not None,
                             "text": self.activity_text()},
                "gesture": "lean_in" if lv.lean else lv.gesture,
                "closeup": self.opts.closeup, "life_running": self.opts.life_running,
                "thinking": lv.thinking, "speaking": lv.speaking, "utterance": lv.utterance,
                "needs": {k: round(v, 1) for k, v in n.items()},
                "book": {"title": self.state["book"]["title"], "page": int(self.state["book"]["page"]),
                         "pages": self.state["book"]["pages"]},
                "books_done": len(self.state["books_done"]),
            }

    def recent_events(self, limit: int = 30, since: float | None = None) -> list[dict]:
        with self.lock:
            evs = [e for e in self.events if since is None or e["t"] >= since]
            return evs[-limit:]

    def today_events(self, limit: int = 30) -> list[dict]:
        lt = time.localtime(self.clock())
        midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        return self.recent_events(limit, since=midnight)

    def prompt_block(self) -> str:
        """给远黛的系统提示：她自己世界此刻的状态和今天的事（明确标为虚构）。"""
        with self.lock:
            n = self.state["needs"]
            lines = []
            for e in self.today_events(40):
                if e["kind"] not in ("activity", "goal", "moment"):
                    continue
                mark = "（离线推演）" if e["mode"] == "offline_inferred" else ""
                lines.append(f"- {time.strftime('%H:%M', time.localtime(e['t']))} {e['text']}{mark}")
            lines = lines[-10:]
            return (
                "## 你的屏幕小世界（虚构）\n"
                "你在屏幕里有一个自己的房间（书架、书桌、窗、花架、沙发），平时在里面过自己的日常。"
                "下面是那个世界此刻的状态和今天发生过的事。用户问起你在做什么、今天做了什么时，照这些自然地说，不要另外编；"
                "这些是虚构世界里的事，不要说成现实中发生的，也不要说成和用户一起做的；"
                "你看不见用户，也不知道用户在哪里、在做什么。"
                "标着“离线推演”的，是你没在运行的时段、重新打开后按规则补算的。\n"
                f"现在：{self.activity_text()}（用户来找你时你会暂停，说完再回去继续）；"
                f"花的水分 {n['plant_water']:.0f}%，书桌整洁度 {n['desk_tidy']:.0f}%；"
                f"读完的书 {len(self.state['books_done'])} 本。\n"
                + ("今天：\n" + "\n".join(lines) if lines else "今天还没有记录。")
                + "\n" + gestures.prompt(allow_lean=self.opts.closeup)
            )


# ---------------------------------------------------------------- 后台推进 + 推送给渲染端


class WorldHub:
    """后台线程：每 0.25 秒推进交流状态、每 5 秒推进生活；状态一变就推给所有连着的渲染端。"""

    def __init__(self, world: World, tick: float = 0.25, life_every: float = 5.0):
        self.world = world
        self.tick_s = tick
        self.life_every = life_every
        self._subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._subs_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sent = -1

    def start(self) -> None:
        if self._thread is None:
            self.world.advance()
            self._thread = threading.Thread(target=self._run, name="yuandai-world", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        with self.world.lock:
            self.world._save(force=True)

    def _run(self) -> None:
        last_life = 0.0
        while not self._stop.wait(self.tick_s):
            try:
                now = time.monotonic()
                if now - last_life >= self.life_every:
                    last_life = now
                    self.world.advance()
                self.world.tick()
                self.push_if_changed()
            except Exception:  # noqa: BLE001 — 世界出错不能拖垮聊天
                import traceback
                traceback.print_exc()

    def push_if_changed(self) -> None:
        if self.world.seq != self._sent:
            self._sent = self.world.seq
            self.broadcast(self.world.snapshot())

    def broadcast(self, msg: dict) -> None:
        with self._subs_lock:
            subs = list(self._subs)
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(q.put_nowait, msg)
            except RuntimeError:   # 那个连接的事件循环已经关了
                self.unsubscribe(q)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._subs_lock:
            self._subs.append((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._subs_lock:
            self._subs = [(lp, x) for lp, x in self._subs if x is not q]

    def hello(self) -> dict:
        d = self.world.defn
        return {"type": "hello", "protocol": PROTOCOL_VERSION, "scene": d["scene"],
                "definition_version": d.get("version", 1), "spots": d["spots"],
                "activities": [{k: a.get(k) for k in ("id", "name", "spot", "pose", "prop")} for a in d["activities"]]}

    # ----- 和对话、语音的衔接
    def on_chat_start(self) -> None:
        self.world.call("chat")
        self.world.set_thinking(True)
        self.push_if_changed()

    def on_chat_done(self, answer: str, gesture: str = "") -> None:
        self.world.say(answer or "", gesture=gesture)
        self.world.release()
        self.push_if_changed()

    def on_voice_event(self, ev: dict) -> None:
        """语音通话里的事件（voice_pipeline 的 notify）。"""
        w = self.world
        t = ev.get("type")
        if t == "voice_state":
            s = ev.get("state")
            if w.live.phase not in ("approaching", "at_screen", "turned") or not w.live.hold:
                w.call("voice")
                w.hold(True)
            if s == "speaking":
                w.set_speaking(True)
            elif s in ("listening", "hearing"):
                w.set_speaking(False)
                w.set_thinking(False)
            elif s == "thinking":
                w.set_thinking(True)
        elif t == "done" and ev.get("answer"):
            w.say(ev["answer"], voice=True, gesture=ev.get("gesture") or "")
        elif t == "call_ended":
            w.set_speaking(False)
            w.hold(False)
            w.release()
        self.push_if_changed()

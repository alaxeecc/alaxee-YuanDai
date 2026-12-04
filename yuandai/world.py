"""远黛的屏幕小世界：世界状态、她自己过的日子、和用户交流时的原地转头、走近凑近、回去（与渲染无关）。

- 她的日子不是写好的剧本：每做完一件事，她（模型，见 life.py）自己想刚才遇到了什么、想不想跟你说、
  接下来做什么、做多久。房间只提供地点、姿势和书（world/room.yaml），以及自己的变化规律：
  花会干、会长、会开花，书桌会乱，读书会翻页——这些按规则算，是她会遇到的“情况”的一部分。
- 她想跟你说的念头记在 state["urges"]，等你在的时候她再说（share.py）。
- 世界时间 = 现实的本地时间。远黛没在运行的时段，重新打开时她回想一下“这段时间大概做了什么”（一次模型调用），
  记下的事件标为“离线推演”；接不上模型就如实记“没有补算”。已经记下的事件不会被改写或重新生成，只往后追加。
- 交流（打字聊天、语音通话、在房间窗口里点她）是真实发生的事：她暂停手上的事、原地转过头来说，
  说完一会儿后回去继续，进度不丢。要不要走到屏幕前身体前倾凑近、挥手、笑……由她自己按说的话决定
  （回答开头的【动作：…】，见 gestures.py）。
- 渲染端（现在是网页临时窗口，以后是 UE5）只通过 snapshot() 这份状态来画，协议见 docs/WORLD.md。
- 世界里的事是虚构的：不进长期记忆，不当作现实证据；提示词里也这样告诉远黛。
"""
from __future__ import annotations

import asyncio
import json
import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

from . import gestures
from .config import PROJECT_ROOT

PROTOCOL_VERSION = 5            # 5：整套房子（hello 里有 rooms，地点带房间和米制坐标；state 里有 room）
                                # 4：日子由她自己决定（activity.doing 是她自己说的事，hello 里是地点和姿势）
DEFAULT_DEFINITION = PROJECT_ROOT / "world" / "room.yaml"
SCREEN_SPOT = "screen_front"
OFFLINE_GAP = 120.0            # 两次推进相隔超过这么久（秒），认为中间远黛没在运行（或电脑睡眠了）→ 离线推演
MAX_CATCHUP = 3 * 24 * 3600    # 房间的变化最多补算最近 3 天
SAVE_EVERY = 30.0              # 至少每 30 秒存一次“推进到哪了”，离线判断才准
EVENT_MEMORY = 400
GESTURE_HOLD = 2.5             # 原地的动作（挥手、笑……）说完后再保持一会儿
RETRY_MIND = 10 * 60           # 想下一件事时接不上模型：先接着做手上的事，过一会儿再想
MAX_URGES = 5                  # 想跟你说、还没说的念头最多记几个（再多就忘掉最早的）
MINUTES = (1, 720)             # 一件事做多久（分钟）的范围：最短 1 分钟，最长 12 小时（睡一整夜）
WALK_SPEED = 1.1               # 在家里走路的速度（米/秒）；跨房间时绕门，路程按直线 × DETOUR 算
DETOUR = 1.35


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
    poses = d.get("poses") or {}
    if SCREEN_SPOT not in spots:
        out.append(f"缺少屏幕前的位置 {SCREEN_SPOT}")
    if not poses:
        out.append("没有姿势")
    rooms = d.get("rooms") or {}
    for rid, r in rooms.items():
        try:
            x0, y0, x1, y1 = (float(v) for v in r["rect"])
            sx, sy = (float(v) for v in r["screen"])
            if not (x0 < x1 and y0 < y1 and x0 <= sx <= x1 and y0 <= sy <= y1):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            out.append(f"房间 {rid} 的 rect / screen 不对（screen 要在房间里）")
    out += _lint_passages(d.get("passages") or [], rooms)
    for sid, s in spots.items():
        if not (0 <= float(s.get("x", -1)) <= 1 and 0 <= float(s.get("z", -1)) <= 1):
            out.append(f"位置 {sid} 的坐标要在 0–1 之间")
        if rooms and sid != SCREEN_SPOT:
            # 整套房子：每个地点要说在哪个房间、站 / 坐在哪（米，户型图坐标：x 朝东，y 朝北）、面朝哪（度，0 = 北，90 = 东）
            r = rooms.get(s.get("room")) or {}
            try:
                px, py = (float(v) for v in s["pos"])
                float(s.get("face", 0))
                x0, y0, x1, y1 = (float(v) for v in r["rect"])
                if not (x0 <= px <= x1 and y0 <= py <= y1):
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                out.append(f"位置 {sid} 的 room / pos / face 不对（pos 要在那个房间里）")
        for p in s.get("poses") or []:
            if p not in poses:
                out.append(f"位置 {sid} 的姿势 {p} 没有定义")
    for pid, p in poses.items():
        if not any(pid in (s.get("poses") or []) for s in spots.values()):
            out.append(f"姿势 {pid} 在哪里都摆不了")
        if (p or {}).get("effect") not in (None, "", "read", "water", "tidy"):
            out.append(f"姿势 {pid} 的 effect 不认识：{p.get('effect')}")
        try:
            lo, hi = (p or {}).get("usual") or MINUTES
            top = float((p or {}).get("max") or MINUTES[1])
            if not MINUTES[0] <= float(lo) <= float(hi) <= top <= MINUTES[1]:
                raise ValueError
        except (TypeError, ValueError):
            out.append(f"姿势 {pid} 的 usual / max 不对（要 {MINUTES[0]} ≤ 下限 ≤ 上限 ≤ max ≤ {MINUTES[1]}）")
    st = d.get("start") or {}
    if st.get("spot") not in spots or st.get("pose") not in (spots.get(st.get("spot")) or {}).get("poses", []):
        out.append("开始时的地点或姿势不对")
    if not d.get("books"):
        out.append("没有书")
    for need, items in ((d.get("milestones") or {}).items()):
        for m in items or []:
            if not isinstance(m, dict) or not str(m.get("text") or "").strip() or not 0 < float(m.get("at", -1)) <= 100:
                out.append(f"小事 {need} 写得不对：{m}")
    return out


# ---------------------------------------------------------------- 世界


@dataclass
class WorldOptions:
    closeup: bool = True          # 允许她走过来凑近屏幕（什么时候由她自己决定；用户可以关掉，只原地转头说）
    life_running: bool = True     # 生活推进（关掉后她停在当前的事上，时间不推进她的日子）
    return_delay: float = 15.0    # 说完多久没有新的交流就回去继续（秒）

def _on_edge(p: tuple[float, float], rect, tol: float = 0.06) -> bool:
    """点在房间的边上（门、开敞的口子都在两个房间的分界线上）。"""
    x0, y0, x1, y1 = (float(v) for v in rect)
    x, y = p
    inside = x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol
    return inside and min(abs(x - x0), abs(x - x1), abs(y - y0), abs(y - y1)) <= tol


def _lint_passages(passages: list, rooms: dict) -> list[str]:
    """房间之间的门 / 口子：两个房间都存在、点在两个房间的分界上、所有房间都走得到。"""
    out = []
    if not passages:
        return out
    links: dict[str, set] = {r: set() for r in rooms}
    for i, ps in enumerate(passages):
        try:
            a, b = ps["between"]
            p = (float(ps["pos"][0]), float(ps["pos"][1]))
            if a not in rooms or b not in rooms or a == b or not (_on_edge(p, rooms[a]["rect"]) and _on_edge(p, rooms[b]["rect"])):
                raise ValueError
        except (KeyError, TypeError, ValueError, IndexError):
            out.append(f"第 {i + 1} 个 passages 不对（between 两个房间，pos 要在它们的分界上）：{ps}")
            continue
        links[a].add(b)
        links[b].add(a)
    if rooms and not out:
        seen, todo = set(), [next(iter(rooms))]
        while todo:
            r = todo.pop()
            if r not in seen:
                seen.add(r)
                todo += list(links[r])
        if len(seen) < len(rooms):
            out.append(f"这些房间走不到：{', '.join(sorted(set(rooms) - seen))}（passages 里少了门）")
    return out


def route(a: tuple[float, float], room_a: str, b: tuple[float, float], room_b: str,
          passages: list) -> list[tuple[float, float]]:
    """从 a 走到 b 的路线（经过哪些门），包含起点和终点。同一个房间或者没写门：直线。
    房间都是长方形，房间里两点连线不会穿墙；家具不绕（以后要绕再加）。"""
    if room_a == room_b or not passages:
        return [a, b]
    nodes = [(float(p["pos"][0]), float(p["pos"][1])) for p in passages]
    rooms_of = [set(p["between"]) for p in passages]
    dist = {i: math.dist(a, nodes[i]) for i in range(len(nodes)) if room_a in rooms_of[i]}
    prev: dict[int, int | None] = {i: None for i in dist}
    done: set[int] = set()
    best, last = math.inf, None
    while True:
        cand = [(d_, i) for i, d_ in dist.items() if i not in done]
        if not cand:
            break
        d_, i = min(cand)
        if d_ >= best:
            break
        done.add(i)
        if room_b in rooms_of[i] and d_ + math.dist(nodes[i], b) < best:
            best, last = d_ + math.dist(nodes[i], b), i
        for j in range(len(nodes)):
            if j not in done and rooms_of[i] & rooms_of[j]:
                nd = d_ + math.dist(nodes[i], nodes[j])
                if nd < dist.get(j, math.inf):
                    dist[j], prev[j] = nd, i
    if last is None:
        return [a, b]
    path = [b]
    i: int | None = last
    while i is not None:
        path.append(nodes[i])
        i = prev[i]
    path.append(a)
    return path[::-1]


def path_length(path: list) -> float:
    return sum(math.dist(path[k], path[k + 1]) for k in range(len(path) - 1))


@dataclass
class _Live:
    """交流时的实时状态（不需要存盘：重启后她就在原来的事上）。"""
    phase: str = "living"         # living / turned（原地转头说话）/ approaching / at_screen / returning
    move_from: str = ""
    move_to: str = ""
    move_start: float = 0.0
    move_end: float = 0.0
    move_path: list = field(default_factory=list)   # 整套房子：走的路线（米，经过的门），给渲染端
    paused_at: float | None = None
    hold: bool = False            # 语音通话中：不走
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
                 options: WorldOptions | None = None):
        self.dir = Path(data_dir) / "world"
        self.defn = definition or load_definition()
        self.clock = clock
        self.opts = options or WorldOptions()
        self.lock = threading.RLock()
        self.spots = self.defn["spots"]
        self.poses = self.defn["poses"]
        self.rooms = self.defn.get("rooms") or {}
        self.books = {b["title"]: b for b in self.defn["books"]}
        self.needs_cfg = self.defn.get("needs") or {}
        self.events: deque[dict] = deque(maxlen=EVENT_MEMORY)
        self.seq = 0
        self.live = _Live()
        self._last_save = 0.0
        self._utt = 0
        # 她想下一件事（或回想离线那段）：waiting = 该想了；inflight = 已经在问模型；recall = 离线那段 [开始, 结束]
        self.waiting = False
        self.inflight = False
        self.recall: list[float] | None = None
        self.notice: list[str] = []          # 做事时遇到的事（花开了、读完了……）：她可以停下来想想
        self.asking = ""                     # 正在想的是哪种：next / notice / recall
        self.stashed: dict | None = None     # 交流中想好的下一件事：说完话再去做
        self.mind_error = ""
        self.mind_error_at = 0.0
        self.state = self._load()
        if "life_paused_at" in self.state:   # 上次关掉时日常是暂停的：保持暂停，不补算
            self.opts.life_running = False

    # ----------------------------------------------------- 存取
    def _load(self) -> dict:
        now = self.clock()
        old = None
        try:
            st = json.loads((self.dir / "state.json").read_text(encoding="utf-8"))
            a = st.get("activity") or {}
            if st.get("version") != 2 or a.get("pose") not in self.poses or a.get("spot") not in self.spots:
                old = st if isinstance(st, dict) else None
                raise ValueError("旧版本或对不上新的房间定义")
        except (OSError, ValueError, json.JSONDecodeError, AttributeError):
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
            st.setdefault("urges", [])
            return st
        first = self.defn["books"][0]
        st = {
            "version": 2, "created": now, "last_tick": now, "needs_at": now,
            "needs": {"plant_water": 70.0, "plant_growth": 20.0, "desk_tidy": 60.0},
            "book": {"title": first["title"], "pages": first["pages"], "page": 0.0},
            "shelf": {}, "books_done": [], "activity": None, "urges": [],
        }
        self.state = st
        s = self.defn["start"]
        if self._migrate(old, st):
            # 旧版本（按活动表过日子）的房间：花、书、读到哪接着用；她从上次推进到的时刻接着过，中间那段重开后回想
            st["activity"] = {"doing": s["doing"], "spot": s["spot"], "pose": s["pose"],
                              "started": st["last_tick"], "ends": st["last_tick"], "credited": st["last_tick"]}
            self._save(force=True)
            return st
        self._start({"doing": s["doing"], "spot": s["spot"], "pose": s["pose"], "minutes": s.get("minutes", 2)},
                    now, "live")
        self._save(force=True)
        return st

    def _migrate(self, old: dict | None, st: dict) -> bool:
        try:
            if not old or old.get("version") != 1:
                return False
            book = old["book"]
            if book["title"] not in self.books or not isinstance(old["needs"], dict):
                return False
            st["needs"] = {k: float(old["needs"].get(k, v)) for k, v in st["needs"].items()}
            st["book"] = {"title": book["title"], "pages": self.books[book["title"]]["pages"], "page": float(book["page"])}
            st["shelf"] = {k: float(v) for k, v in (old.get("shelf") or {}).items() if k in self.books}
            st["books_done"] = [b for b in old.get("books_done") or [] if isinstance(b, str)]
            for k in ("created", "last_tick", "needs_at"):
                st[k] = min(float(old[k]), st[k])
            return True
        except (KeyError, TypeError, ValueError, AttributeError):
            return False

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

    # ----------------------------------------------------- 她做的事
    def sleeping(self) -> bool:
        return self.state["activity"]["pose"] == "lie_sleep"

    def normalize(self, d: dict) -> dict:
        """把她（模型）想做的事对上房间：地点、姿势必须是房间里有的；对不上就找最接近的。"""
        d = d if isinstance(d, dict) else {}
        pose = d.get("pose") if d.get("pose") in self.poses else None
        spot = d.get("spot") if d.get("spot") in self.spots and d.get("spot") != SCREEN_SPOT else None
        if pose and (spot is None or pose not in self.spots[spot].get("poses", [])):
            spot = next(s for s, v in self.spots.items() if pose in (v.get("poses") or []))
        if spot and not pose:
            pose = self.spots[spot]["poses"][0]
        if not pose:
            spot, pose = self.defn["start"]["spot"], self.defn["start"]["pose"]
        usual = self.poses[pose].get("usual") or [10, 30]
        try:
            minutes = float(d.get("minutes"))
            if not math.isfinite(minutes):
                raise ValueError
        except (TypeError, ValueError):
            minutes = (float(usual[0]) + float(usual[1])) / 2     # 没说做多久：按这种事一般的时长
        top = float(self.poses[pose].get("max") or MINUTES[1])   # 发呆、伸懒腰这类事不会一做几个小时
        minutes = min(top, MINUTES[1], max(MINUTES[0], minutes))
        doing = " ".join(str(d.get("doing") or "").split())[:40] or self.poses[pose]["name"]
        book = str(d.get("book") or "").strip("《》 ")
        out = {"doing": doing, "spot": spot, "pose": pose, "minutes": minutes}
        if self.poses[pose].get("effect") == "read" and book in self.books:
            out["book"] = book
        return out

    def _start(self, d: dict, t: float, mode: str) -> None:
        prev_spot = (self.state.get("activity") or {}).get("spot")
        if d.get("book") and d["book"] != self.state["book"]["title"]:      # 换一本书读：这本读到哪记着
            cur = self.state["book"]
            self.state["shelf"][cur["title"]] = cur["page"]
            b = self.books[d["book"]]
            self.state["book"] = {"title": b["title"], "pages": b["pages"], "page": float(self.state["shelf"].pop(b["title"], 0.0))}
        self.state["activity"] = {"doing": d["doing"], "spot": d["spot"], "pose": d["pose"], "started": t,
                                  "ends": t + d["minutes"] * 60, "credited": t}
        self._log(t, "activity", d["doing"], mode, pose=d["pose"], spot=d["spot"])
        if mode == "live" and prev_spot and prev_spot != d["spot"] and self.live.phase == "living":
            self._move(prev_spot, d["spot"], self.clock())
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

    def _effect(self, pose: str, minutes: float, until: float, mode: str, finished: bool) -> None:
        """一件事对房间的影响：读书翻页；浇完花、收拾完书桌。"""
        effect = self.poses[pose].get("effect")
        if effect == "read" and minutes > 0:
            b = self.state["book"]
            before = b["page"]
            b["page"] = min(float(b["pages"]), b["page"] + minutes * self.needs_cfg.get("read_pages_per_minute", 0.8))
            if before < b["pages"] / 2 <= b["page"] < b["pages"]:
                self._log(until, "moment", f"《{b['title']}》读到一半了", mode, notable=True)
            if b["page"] >= b["pages"]:
                self.state["books_done"].append(b["title"])
                self._log(until, "goal", f"读完了《{b['title']}》", mode, notable=True)
                b["page"] = 0.0           # 读完了：书还在书架上，想重读就从头开始
        elif effect == "water" and finished:
            self.state["needs"]["plant_water"] = 100.0
        elif effect == "tidy" and finished:
            self.state["needs"]["desk_tidy"] = 100.0

    def _credit(self, until: float, mode: str, finished: bool) -> None:
        a = self.state["activity"]
        minutes = max(0.0, until - a["credited"]) / 60
        a["credited"] = until
        self._effect(a["pose"], minutes, until, mode, finished)

    def advance(self, now: float | None = None) -> list[dict]:
        """把房间推进到 now（花、书桌、读书进度），到点了就标记“该想下一件事了”。返回新产生的事件。"""
        with self.lock:
            now = self.clock() if now is None else now
            st = self.state
            before = len(self.events)
            gap = now - st["last_tick"]
            if not self.opts.life_running or self.live.paused_at is not None:
                if self.opts.life_running and self.recall is None:   # 交流中：手上的事暂停，但花照样会干
                    self._decay(now)
                st["last_tick"] = now
                self._save()
                return []
            if gap > OFFLINE_GAP and self.recall is None:
                # 远黛这段时间没在运行：等她回想一下（life.py），想好之前房间先不动
                self.recall = [st["last_tick"], now]
                st["activity"]["credited"] = now
                st["activity"]["ends"] = now
                self.waiting = True
                st["last_tick"] = now
                self._save(force=True)
                self._changed()
                return []
            if self.recall is None:
                self._decay(now, "live")
                self._credit(now, "live", finished=False)
                if st["activity"]["ends"] <= now and not self.waiting and not self.inflight:
                    self.waiting = True
            st["last_tick"] = now
            new = list(self.events)[before:] if len(self.events) > before else []
            seen = [e["text"] for e in new if e.get("notable")]
            if seen and not self.sleeping() and not self.waiting and not self.inflight:
                self.notice = seen                # 正做着事遇到了：她可以停下来想想（也可以接着做）
                self.waiting = True
            self._save(force=bool(new))
            if new:
                self._changed()
            return new

    # ----------------------------------------------------- 她自己想（life.py 里问模型）
    def take_request(self) -> dict | None:
        """该她想下一件事了（或回想离线那段）：返回要问她的事，并标记“正在想”。"""
        with self.lock:
            if not self.waiting or self.inflight or not self.opts.life_running:
                return None
            if self.live.paused_at is not None and self.recall is None:
                return None              # 正在跟你说话：说完再想
            self.inflight = True
            self.asking = "recall" if self.recall else ("notice" if self.notice else "next")
            req = {"kind": self.asking, "span": list(self.recall) if self.recall else None,
                   "notice": list(self.notice), "now": self.clock()}
            self.notice = []
            return req

    def apply_decision(self, res: dict) -> None:
        """她想好了：res = {"happened", "tell", "next": {...}, "away": [...]（回想离线那段时）}。"""
        with self.lock:
            now = self.clock()
            self.inflight = False
            self.waiting = False
            self.mind_error = ""
            res = res if isinstance(res, dict) else {}
            keep = self.asking == "notice" and not isinstance(res.get("next"), dict)   # 想了想，接着做手上的事
            if self.recall is not None:
                self._apply_recall(res.get("away"), now)
            else:
                self._credit(now, "live", finished=not keep and self.state["activity"]["ends"] <= now + 1)
                happened = " ".join(str(res.get("happened") or "").split())[:120]
                tell = " ".join(str(res.get("tell") or "").split())[:120]
                if happened or tell:
                    self._log(now, "moment", happened or tell, "live", tell=bool(tell))
                if tell:
                    self.add_urge(tell, happened, now)
                online = " ".join(str(res.get("online") or "").split())[:80]
                if online and not self.state.get("online"):        # 想真的上网（outing.py 会去）
                    self.state["online"] = {"what": online, "t": round(now, 3)}
            self.asking = ""
            if keep:
                self._save(force=True)
                self._changed()
                return
            nxt = self.normalize(res.get("next") or {})
            if self.live.paused_at is not None:
                self.stashed = nxt
            else:
                self._start(nxt, now, "live")
            self._save(force=True)
            self._changed()

    def decision_failed(self, error: str) -> None:
        """接不上模型：先接着做手上的事，过一会儿再想；离线那段如实记“没有补算”。"""
        with self.lock:
            now = self.clock()
            self.inflight = False
            self.waiting = False
            self.mind_error = (error or "接不上模型")[:200]
            self.mind_error_at = now
            if self.recall is not None:
                self._apply_recall(None, now)
            if self.asking != "notice":
                self.state["activity"]["ends"] = max(self.state["activity"]["ends"], now + RETRY_MIND)
            self.asking = ""
            self._save(force=True)
            self._changed()

    def retry_soon(self) -> None:
        """上次想下一件事时没接上模型：设置改了之后马上再想。"""
        with self.lock:
            if self.mind_error and not self.inflight and self.recall is None:
                self.state["activity"]["ends"] = min(self.state["activity"]["ends"], self.clock())
                self._changed()

    def _apply_recall(self, away, now: float) -> None:
        start, end = self.recall
        self.recall = None
        gap = end - start
        span = f"{time.strftime('%m-%d %H:%M', time.localtime(start))}–{time.strftime('%m-%d %H:%M', time.localtime(end))}"
        if gap > MAX_CATCHUP:
            self._log(start, "offline", f"远黛有 {gap / 86400:.0f} 天没在运行（{span}），房间的变化只补算了最近 3 天",
                      "offline_inferred", span=[start, end])
            self.state["needs_at"] = max(self.state["needs_at"], end - MAX_CATCHUP)
        items = [x for x in (away or []) if isinstance(x, dict)][:8]
        if not items:
            self._log(start, "offline", f"远黛这段时间没在运行（{span}），没有补算她做了什么", "offline_inferred",
                      span=[start, end])
            self._decay(end, "offline_inferred")
            return
        self._log(start, "offline", f"远黛这段时间没在运行（{span}），下面是重新打开时她回想的（离线推演）",
                  "offline_inferred", span=[start, end])
        # 按她说的先后，均匀摆在这段时间里；房间的变化（花、读书）跟着算
        step = gap / (len(items) + 1)
        for i, x in enumerate(items, 1):
            t = start + step * i
            d = self.normalize(x)
            self._decay(t, "offline_inferred")
            self._log(t, "activity", d["doing"], "offline_inferred", pose=d["pose"], spot=d["spot"])
            minutes = min(d["minutes"], step / 60)
            if d.get("book") and d["book"] != self.state["book"]["title"]:
                cur = self.state["book"]
                self.state["shelf"][cur["title"]] = cur["page"]
                b = self.books[d["book"]]
                self.state["book"] = {"title": b["title"], "pages": b["pages"], "page": float(self.state["shelf"].pop(b["title"], 0.0))}
            self._effect(d["pose"], minutes, t, "offline_inferred", finished=True)
            happened = " ".join(str(x.get("happened") or "").split())[:120]
            if happened:
                self._log(t, "moment", happened, "offline_inferred")
        self._decay(end, "offline_inferred")

    def add_urge(self, tell: str, happened: str = "", t: float | None = None, real: bool = False,
                 links: list[str] | None = None) -> None:
        """real：她真的在网上看到的（outing.py），不是虚构房间里的；links：出处网址。"""
        urges = self.state.setdefault("urges", [])
        u = {"id": (urges[-1]["id"] + 1) if urges else int((t or self.clock()) * 1000) % 10**9,
             "t": round(t or self.clock(), 3), "tell": tell, "happened": happened}
        if real:
            u["real"] = True
            u["links"] = [x for x in (links or []) if isinstance(x, str)][:3]
        urges.append(u)
        del urges[:-MAX_URGES]

    # ----------------------------------------------------- 真的上网（outing.py）
    def online_wish(self) -> str:
        with self.lock:
            return str((self.state.get("online") or {}).get("what") or "")

    def take_online(self) -> str:
        with self.lock:
            w = self.state.pop("online", None) or {}
            self._save(force=True)
            return str(w.get("what") or "")

    def outing_done(self, text: str, tell: str = "", links: list[str] | None = None, t: float | None = None) -> None:
        """上完网：屋里的“今天”记一笔（真实的），想说的变成念头（标着真的）。"""
        with self.lock:
            now = t or self.clock()
            self._log(now, "online", text[:120], "real", tell=bool(tell))
            if tell:
                self.add_urge(tell, text[:120], now, real=True, links=links)
            self._save(force=True)
            self._changed()

    def urges(self) -> list[dict]:
        with self.lock:
            return [dict(u) for u in self.state.get("urges", [])]

    def clear_urges(self, ids) -> None:
        with self.lock:
            ids = set(ids)
            self.state["urges"] = [u for u in self.state.get("urges", []) if u["id"] not in ids]
            self._save(force=True)

    def _pose_hint(self, pid: str) -> str:
        p = self.poses[pid]
        usual, top = p.get("usual"), p.get("max")
        hint = f"一般 {usual[0]}–{usual[1]} 分钟" if usual else ""
        if top:
            hint += f"，最多 {top}"
        return f"{pid}（{p['name']}" + (f"，{hint}" if hint else "") + "）"

    def _awake_since(self) -> float | None:
        """她上次睡醒的时刻（从事件里找；找不到就是 None）。"""
        woke = None
        asleep = False
        for e in self.events:
            if e["kind"] != "activity":
                continue
            if e.get("pose") == "lie_sleep":
                asleep = True
            elif asleep:
                woke, asleep = e["t"], False
        return None if asleep else woke

    def life_context(self) -> dict:
        """给 life.py 的：她此刻的处境（房间、书、花、最近的事、还没说的念头）。"""
        with self.lock:
            now = self.clock()
            a = self.state["activity"]
            room = "\n".join(
                f"- {sid}（{s['name']}）：{s.get('does') or ''}；姿势：" + "、".join(self._pose_hint(p)
                                                                                for p in s.get("poses") or [])
                for sid, s in self.spots.items() if sid != SCREEN_SPOT)
            cur = self.state["book"]
            books = []
            for b in self.defn["books"]:
                page = cur["page"] if b["title"] == cur["title"] else self.state["shelf"].get(b["title"], 0.0)
                done = self.state["books_done"].count(b["title"])
                books.append(f"《{b['title']}》{b['pages']} 页" + (f"，读到第 {int(page)} 页" if page else "")
                             + (f"，读完过 {done} 次" if done else ""))
            evs = []
            for e in list(self.events)[-14:]:
                if e["kind"] in ("activity", "goal", "moment", "interaction", "offline", "online"):
                    mark = "（离线推演）" if e["mode"] == "offline_inferred" else ("（真的上网）" if e["kind"] == "online" else "")
                    evs.append(f"- {time.strftime('%m-%d %H:%M', time.localtime(e['t']))} {e['text']}{mark}")
            n = self.state["needs"]
            return {
                "now": now, "doing": a["doing"], "since": a["started"], "pose": a["pose"], "spot": a["spot"],
                "room": room, "books": "\n".join(f"- {x}" for x in books),
                "reading": cur["title"],
                "needs": f"{self.defn['scene'].get('plant') or '花'}：花的水分 {n['plant_water']:.0f}%（0 是干透），花的长势 {n['plant_growth']:.0f}/100，书桌整洁度 {n['desk_tidy']:.0f}%",
                "recent": "\n".join(evs),
                "awake": self._awake_since(),
                "urges": [u["tell"] + ("（真的在网上看到的）" if u.get("real") else "") for u in self.state.get("urges", [])],
                "online": str((self.state.get("online") or {}).get("what") or ""),
            }

    # ----------------------------------------------------- 交流
    def _pos(self, spot: str) -> tuple[float, float]:
        s = self.spots[spot]
        return float(s["x"]), float(s["z"])

    def room_of(self, spot: str) -> str:
        """地点在哪个房间（没有分房间时是空的）。屏幕前 = 她正在做的事所在的房间（凑近你说话时走到那个房间的镜头前）。"""
        if spot == SCREEN_SPOT:
            spot = self.state["activity"]["spot"]
        return str(self.spots.get(spot, {}).get("room") or "")

    def _pos_m(self, spot: str) -> tuple[float, float] | None:
        """地点在户型图里的位置（米）；屏幕前是那个房间镜头前的位置。没有米制坐标时返回 None。"""
        if not self.rooms:
            return None
        if spot == SCREEN_SPOT:
            r = self.rooms.get(self.room_of(spot))
            return (float(r["screen"][0]), float(r["screen"][1])) if r else None
        pos = self.spots[spot].get("pos")
        return (float(pos[0]), float(pos[1])) if pos else None

    def _at(self, spot: str) -> dict:
        """地点在户型图里的位置和朝向（给 UE：她该站在哪、面朝哪）。屏幕前没有朝向：渲染端让她面对那个房间的镜头。"""
        pos = self._pos_m(spot)
        face = None if spot == SCREEN_SPOT else self.spots.get(spot, {}).get("face")
        return {"pos": [round(pos[0], 3), round(pos[1], 3)] if pos else None,
                "face": float(face) if face is not None else None}

    def layout(self) -> dict:
        """房间（范围、镜头）给 UE 里切镜头用；没有分房间时是空的。"""
        return {rid: {"rect": [float(v) for v in r["rect"]], "camera": r.get("camera", "")}
                for rid, r in self.rooms.items()}

    def _nav(self):
        """户型图上的走路格子（room.yaml 的 floorplan，相对 world/ 目录）；没写或读不了是 None。"""
        fp = self.defn.get("floorplan")
        if not fp:
            return None
        from . import home_nav
        path = Path(fp)
        return home_nav.load(path if path.is_absolute() else DEFAULT_DEFINITION.parent / path)

    def _move(self, a: str, b: str, now: float) -> None:
        lv = self.live
        pa, pb = self._pos_m(a), self._pos_m(b)
        lv.move_path = []
        if pa and pb:
            # 整套房子：按米算，跨房间沿着门走（没写门时按直线 × DETOUR 估）
            passages = self.defn.get("passages") or []
            ra, rb = self.room_of(a), self.room_of(b)
            nav = self._nav()
            path = nav.route(pa, pb) if nav is not None else None     # 按户型图绕开墙、窗、家具
            if path is None:
                path = route(pa, ra, pb, rb, passages)
            dist = path_length(path)
            if ra != rb and not passages and nav is None:
                dist *= DETOUR
            secs = 0.8 + dist / WALK_SPEED
            lv.move_path = [[round(x, 3), round(y, 3)] for x, y in path]
        else:
            (x1, z1), (x2, z2) = self._pos(a), self._pos(b)
            secs = 0.8 + math.hypot(x2 - x1, (z2 - z1) * 1.4) * 3.2
        lv.move_from, lv.move_to, lv.move_start = a, b, now
        lv.move_end = now + secs                 # 走路时间：大约按距离算（渲染端照这个时间走完）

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
                    self.mind_error = ""           # 暂停期间不会再想：旧的“没接上模型”不再挂着
                else:
                    since = float(st.pop("life_paused_at", now))
                    # 和你交流的那段（还没结束）由 _resume 算：这里只算交流开始之前暂停的部分，不重复
                    if self.live.paused_at is not None:
                        paused = max(since, self.live.paused_at) - since
                    else:
                        paused = now - since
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
            if lv.paused_at is None:
                self._credit(now, "live", finished=False)
                lv.paused_at = now
            pose = self.state["activity"]["pose"]
            turn = ("醒过来，坐起来转过头" if self.sleeping() else "坐起来转过头" if pose.startswith("lie_")
                    else "转过头来")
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
            if self.mind_error and not self.inflight and self.recall is None:
                # 她刚用模型回答了你：模型又接得上了，说完话就想下一件事，不用等满 10 分钟
                a = self.state["activity"]
                a["ends"] = min(a["ends"], lv.paused_at if lv.paused_at is not None else now)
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
            # 被打断的时间不算进这件事：回来接着做，进度不丢。日常同时也暂停着的那段由 configure 算，这里不重复算
            life_paused = self.state.get("life_paused_at")
            until = min(now, float(life_paused)) if life_paused is not None else now
            a["ends"] += max(0.0, until - lv.paused_at)
            a["credited"] = now
            lv.paused_at = None
        back = "转回去" if lv.phase == "turned" else "回去"
        lv.phase = "living"
        lv.sources.clear()
        lv.move_to = ""
        nxt, self.stashed = self.stashed, None
        if nxt is not None:               # 说话时她已经想好了下一件事：说完就去做
            self._log(now, "interaction", f"说完话，她去{nxt['doing']}", "live")
            self._start(nxt, now, "live")
        else:
            self._log(now, "interaction", f"说完话，她{back}继续{a['doing']}", "live")
        self.state["last_tick"] = now
        self._save(force=True)
        self._changed()

    # ----------------------------------------------------- 给渲染端和远黛看的
    def activity_text(self) -> str:
        a = self.state["activity"]
        b = self.state["book"]
        text = a["doing"]
        if self.poses[a["pose"]].get("effect") == "read":
            # 正在读的是第 int(page)+1 页（刚翻开时 page 是 0，不能显示“第 0 页”）
            text += f"（《{b['title']}》第 {min(int(b['pages']), int(b['page']) + 1)}/{b['pages']} 页）"
        return text

    def snapshot(self) -> dict:
        with self.lock:
            now = self.clock()
            lv = self.live
            a = self.state["activity"]
            pose_def = self.poses[a["pose"]]
            moving = bool(lv.move_to) and now < lv.move_end
            base = "sit_rest" if a["pose"].startswith("lie_") else a["pose"]   # 原地说话时的身体姿势（躺着时先坐起来）
            if lv.phase == "at_screen":
                pose = "lean_in" if lv.lean and self.opts.closeup else "stand_talk"
            elif moving or lv.phase in ("approaching", "returning"):
                pose = "walk"
            elif lv.phase == "turned":
                pose = "turn_talk"
            else:
                pose = a["pose"]
            spot = lv.move_to if moving else (SCREEN_SPOT if lv.phase in ("approaching", "at_screen") else a["spot"])
            n = self.state["needs"]
            return {
                "type": "state", "protocol": PROTOCOL_VERSION, "seq": self.seq, "now": now,
                "scene": self.defn["scene"]["id"], "definition_version": self.defn.get("version", 1),
                "phase": lv.phase, "spot": spot, "room": self.room_of(spot), "pose": pose, "base_pose": base,
                "look": "viewer" if lv.phase in ("turned", "at_screen") else "",
                "move": {"from": lv.move_from, "to": lv.move_to, "start": lv.move_start, "end": lv.move_end,
                         "path": lv.move_path, "then": a["pose"] if lv.phase == "living" else ""}
                if moving else None,
                "at": self._at(spot),
                # 原地转头说话时手里的东西还拿着（躺着的先坐起来，手机放下）；走去屏幕前就放下
                "prop": pose_def.get("prop", "") if lv.phase == "living"
                else self.poses.get(base, {}).get("prop", "") if lv.phase == "turned" else "",
                "activity": {"doing": a["doing"], "spot": a["spot"], "pose": a["pose"],
                             "started": a["started"], "ends": a["ends"], "paused": lv.paused_at is not None,
                             "text": self.activity_text()},
                "mind": {"thinking": self.inflight, "recalling": self.recall is not None, "error": self.mind_error,
                         "error_at": self.mind_error_at, "urges": len(self.state.get("urges", []))},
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
        rules, state = self.prompt_parts()
        return rules.replace("\n" + gestures.prompt(allow_lean=self.opts.closeup), "") + "\n" + state + "\n" + \
            gestures.prompt(allow_lean=self.opts.closeup)

    def prompt_parts(self) -> tuple[str, str]:
        """(不变的说明 + 怎么配动作, 此刻的状态和今天的事)。不变的放系统提示（缓存能用），变的附在用户这句话后面。"""
        rules = (
            "## 你的屏幕小世界（虚构）\n"
            f"你在屏幕里有一个自己的家（{self.defn['scene'].get('about') or '书架、书桌、窗、花、沙发'}），"
            "平时在里面过自己的日子，做什么、做多久都是你自己定的。"
            "“此刻的背景”里会写那个世界此刻的状态和今天发生过的事。用户问起你在做什么、今天做了什么时，照这些自然地说，不要另外编；"
            "这些是虚构世界里的事，不要说成现实中发生的，也不要说成和用户一起做的；"
            "你看不见用户，也不知道用户在哪里、在做什么。"
            "标着“离线推演”的，是你没在运行的时段、重新打开后你回想的。"
            "标着“真的上网”的例外：那是你真的坐到电脑前上网看到的（真实的网站和内容），聊起来照实说是在网上看到的。"
            "聊起这些就像说自己的日常一样自然（“刚在看书呢”），不要说“虚构”“屏幕”“小世界”“推演”这些词。\n"
            + gestures.prompt(allow_lean=self.opts.closeup)
        )
        return rules, self._state_text()

    def _state_text(self) -> str:
        with self.lock:
            n = self.state["needs"]
            lines = []
            for e in self.today_events(60):
                if e["kind"] not in ("activity", "goal", "moment", "online"):
                    continue
                mark = "（离线推演）" if e["mode"] == "offline_inferred" else ("（真的上网）" if e["kind"] == "online" else "")
                lines.append(f"- {time.strftime('%H:%M', time.localtime(e['t']))} {e['text']}{mark}")
            lines = lines[-12:]
            urges = [u["tell"] + ("（真的在网上看到的）" if u.get("real") else "") for u in self.state.get("urges", [])]
            return (
                "## 你的屏幕小世界此刻（虚构）\n"
                f"现在：{self.activity_text()}（用户来找你时你会暂停，说完再回去继续）；"
                f"花的水分 {n['plant_water']:.0f}%，书桌整洁度 {n['desk_tidy']:.0f}%；"
                f"读完的书 {len(self.state['books_done'])} 本。\n"
                + ("今天：\n" + "\n".join(lines) if lines else "今天还没有记录。")
                + ("\n你记着想跟用户说、还没说的：" + "；".join(urges) if urges else "")
            )


# ---------------------------------------------------------------- 后台推进 + 推送给渲染端


class WorldHub:
    """后台线程：每 0.25 秒推进交流状态、每 5 秒推进房间；状态一变就推给所有连着的渲染端。
    她想下一件事（问模型）不在这里，在 server 的 mind 线程（life.py），免得模型慢了卡住画面。"""

    def __init__(self, world: World, tick: float = 0.25, life_every: float = 5.0):
        self.world = world
        self.tick_s = tick
        self.life_every = life_every
        self._subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._subs_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sent = -1
        self.on_state: Callable[[dict], None] | None = None   # 状态变了也告诉它（UE5 里的脸，server 接上）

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
                from .diagnostics import report_exc
                report_exc("房间")

    def push_if_changed(self) -> None:
        if self.world.seq != self._sent:
            self._sent = self.world.seq
            snap = self.world.snapshot()
            self.broadcast(snap)
            if self.on_state is not None:
                try:
                    self.on_state(snap)
                except Exception:  # noqa: BLE001 — 脸出错不影响世界
                    pass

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
        out = {"type": "hello", "protocol": PROTOCOL_VERSION, "scene": d["scene"],
               "definition_version": d.get("version", 1), "spots": d["spots"],
               "poses": d["poses"]}
        if d.get("rooms"):
            out["rooms"] = d["rooms"]
        if d.get("passages"):
            out["passages"] = d["passages"]
        return out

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

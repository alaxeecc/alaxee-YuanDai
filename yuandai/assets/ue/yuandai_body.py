"""远黛的身体动作：在 Unreal 编辑器里收远黛发来的“她现在在干什么”，给角色播动画。

远黛那边（face.py 的 FaceSender）每秒 10 次用 UDP 发一小段 JSON 到 127.0.0.1:11112：
  {"v": 1, "src": "...", "state": "speaking", "gesture": "wave", "gesture_seq": 3, "greet": "", "greet_seq": 1}
这个脚本在编辑器里每帧看一眼收到没有，按这些播动画：
- 她配了动作（gesture_seq 变了）：播 wave / laugh / shy / pout / lean_in 开头的动画，会打断正在播的。
- 看到你了（greet_seq 变了）：播 greet 开头的动画。
- 在想：播一次 think 开头的；说话时：每隔几秒播一个 talk 开头的；平时：每隔十几秒播一个 idle 开头的。
  这一类没有动画就什么都不做（脸照样动）。

动画放在 /Game/YuanDai/Motions（子文件夹也行），按名字开头分类，大小写随意，前面可以带 A_ / AM_ / AS_：
  wave_01、Laugh、AM_shy_cover_face、idle_look_around、talk_2 ……
同一类有好几个就随机挑。动画序列（AnimSequence）和蒙太奇（AnimMontage）都行，骨架要和角色一样。
整套房子（远黛的消息里带着 world）：点了“运行 / 模拟”时把她挪到远黛说的位置、沿路线走，按房间切 CAM_ 镜头；
走路时循环播 walk*，在做事时循环播 pose_<姿势>（没有就 pose_sit / pose_lie / pose_squat / pose_stand 这类通用的）。
新放进去的动画 10 秒内自动认出来，不用重启。

角色这边只要一件事：动画蓝图的 AnimGraph 里有一个 Slot 'DefaultSlot' 节点（接在原来的待机动画后面、
Live Link Pose 前面）。动画会在这个插槽里播，播完自动回到待机；脸还是 Live Link 在动。

装法（在远黛目录里）：python -m yuandai.ue_body install <UE 项目目录>
它把这个文件复制到项目的 Content/Python，并在 init_unreal.py 里加一行启动，以后每次打开 UE 自动运行。
不想重启 UE：在 UE 的输出日志里切到 Python，输入 import yuandai_body; yuandai_body.start()

远黛（用 ue_python 工具）可以用 yuandai_body.status() 看现在的情况。

另外一条（给远黛运行 Python 用，UE 自带的 Unreal MCP 里没有这个工具）：TCP 127.0.0.1:11113，
远黛发一行 JSON {"token": 口令, "code": "..."}，这里在编辑器主线程 exec，回一行 {"ok", "output"}。
口令在同目录的 yuandai_token.txt（安装时写的，和远黛 data/ue_token.txt 一样）；没有口令文件就不开这条。
每次运行之间变量保留（同一个字典）。
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import os
import random
import socket
import time
import traceback

try:
    import unreal  # 只有在 UE 编辑器里才有
except ImportError:  # 测试 / 不在 UE 里：只能用 Brain 和 category
    unreal = None

PORT = 11112
BIND = "127.0.0.1"          # UE 和远黛不在一台电脑上：改成 "0.0.0.0"
ACTOR = "YuanDai"           # 关卡里角色的名字（大纲里显示的）
MOTIONS = "/Game/YuanDai/Motions"
SLOT = "DefaultSlot"
BLEND = 0.3                 # 淡入淡出秒数
GESTURES = ("lean_in", "wave", "laugh", "shy", "pout")
CATEGORIES = GESTURES + ("greet", "idle", "talk", "think", "walk", "pose")
POSE_GROUPS = ("sit", "lie", "stand", "squat")   # 姿势 id 的第一段：没有这个姿势专门的动画时，用同一类的通用动画
NO_POSE_LOOP = ("walk", "stand_talk", "lean_in")    # 这些时候不循环姿势动画（走路另放，屏幕前站着用待机）
_PREFIXES = ("am_", "as_", "a_", "anim_", "mm_")
_ALIASES = {"lean": "lean_in", "waving": "wave", "bashful": "shy", "embarrass": "shy"}  # Mixamo 的名字也认
PLAY_IN_EDITOR_WORLD = False   # 不点“模拟”也在编辑器世界里播（先关着，见 Body._anim）
STALE = 5.0                 # 这么久没收到远黛的消息：当她不在说话（远黛关了）
RECV_MAX = 65536            # 一条消息最多多大（整套房子时带房间和路线，比以前大）
PY_MAX = 2 * 1024 * 1024    # 一次最多收多少字节的代码
OUT_MAX = 200_000           # 输出最多回多少字


def _token() -> str:
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yuandai_token.txt")
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, NameError):
        return ""


def run_code(code: str, env: dict) -> dict:
    """运行一段 Python，收集 print 的输出和报错（不会抛出来）。"""
    buf = io.StringIO()
    ok = True
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exec(compile(code, "<远黛>", "exec"), env)
    except BaseException:  # noqa: BLE001 — 包括 SystemExit：不能让一段代码关掉编辑器
        ok = False
        buf.write(traceback.format_exc())
    out = buf.getvalue()
    if len(out) > OUT_MAX:
        out = out[:OUT_MAX] + f"\n…（输出太长，截掉了，共 {len(out)} 字）"
    return {"ok": ok, "output": out}


def _strip(name: str) -> str:
    n = name.lower()
    for p in _PREFIXES:
        if n.startswith(p):
            return n[len(p):]
    return n


def pose_key(name: str) -> str:
    """姿势动画的名字 → 姿势：pose_sit_write → sit_write，AM_pose_lie_02 → lie_02；不是姿势动画就是空。"""
    n = _strip(name)
    return n[5:] if n.startswith("pose_") else ""


def _matches(key: str, base: str) -> bool:
    return key == base or (key.startswith(base + "_") and key[len(base) + 1:].isdigit())


def pose_choices(pose: str, keyed: dict) -> list:
    """这个姿势能循环播的动画：先找这个姿势专门的（pose_sit_write、pose_sit_write_2），
    没有就用同一类的通用动画（pose_sit、pose_sit_2），再没有就是空（站着待机）。keyed：姿势 → 动画列表。"""
    if not pose:
        return []
    exact = [a for k, lst in keyed.items() if _matches(k, pose) for a in lst]
    if exact:
        return exact
    group = pose.split("_")[0]
    if group not in POSE_GROUPS:
        return []
    return [a for k, lst in keyed.items() if _matches(k, group) for a in lst]


def category(name: str) -> str:
    """动画名字 → 分类（不认识就是空）。"""
    n = name.lower()
    for p in _PREFIXES:
        if n.startswith(p):
            n = n[len(p):]
            break
    for c in sorted(CATEGORIES, key=len, reverse=True):
        if n.startswith(c):
            return c
    for a, c in _ALIASES.items():
        if n.startswith(a):
            return c
    return ""


class Brain:
    """决定什么时候播哪一类动画（不碰 UE，方便测试）。"""

    IDLE_EVERY = (12.0, 25.0)
    TALK_EVERY = (4.0, 8.0)

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.seen: dict[str, tuple[int, int]] = {}     # 每个发送端上次的（动作序号, 打招呼序号）
        self.state = "idle"
        self.last_msg = -1e9
        self.next_idle = 0.0
        self.next_talk = 0.0
        self.started = False

    def _enter(self, state: str, now: float) -> None:
        self.state = state
        if state == "speaking":
            self.next_talk = now + self.rng.uniform(0.8, 2.0)
        elif state in ("idle", "listening", "away"):
            self.next_idle = now + self.rng.uniform(6.0, 12.0)

    def decide(self, msg: dict | None, now: float, busy: bool, have: set[str]) -> str:
        """msg：这一帧收到的最新一条（没有就是 None）；busy：正在播；have：有动画的分类。返回要播的分类。"""
        pick = ""
        if not self.started:                            # 刚开始：别一上来就播小动作
            self.started = True
            self._enter(self.state, now)
        if msg is not None:
            self.last_msg = now
            src = str(msg.get("src", ""))
            seqs = (int(msg.get("gesture_seq") or 0), int(msg.get("greet_seq") or 0))
            old = self.seen.get(src)
            self.seen[src] = seqs
            state = str(msg.get("state") or "idle")
            if state != self.state:
                self._enter(state, now)
                if state == "thinking" and "think" in have and not busy:
                    pick = "think"
            if old is not None:                         # 第一条消息只记下序号：不补播刚打开前的动作
                g = str(msg.get("gesture") or "")
                if seqs[0] != old[0] and g in have:
                    return g                            # 她配的动作：马上播，打断别的
                if seqs[1] != old[1] and "greet" in have and not busy:
                    return "greet"
            if pick:
                return pick
        elif now - self.last_msg > STALE and self.state != "idle":
            self._enter("idle", now)                    # 远黛关了：回到平时
        if busy:
            return ""
        if self.state == "speaking" and now >= self.next_talk:
            self.next_talk = now + self.rng.uniform(*self.TALK_EVERY)
            return "talk" if "talk" in have else ""
        if self.state in ("idle", "listening", "away") and now >= self.next_idle:
            self.next_idle = now + self.rng.uniform(*self.IDLE_EVERY)
            return "idle" if "idle" in have else ""
        return ""


# ---------------------------------------------------------------- 在家里走动、按房间切镜头

CAM_PREFIX = "CAM_"          # 关卡里每个房间的镜头叫 CAM_<镜头名>（例如 CAM_bedroom_main）
# 同目录；远黛可以用 configure() 改，改了记住。内容是 JSON，但扩展名用 .txt：
# Content 里出现 .json 时 UE 会弹“检测到源内容文件的变更，要导入吗”，把它当数据表导入（用户 2026-11-27 遇到）
CONFIG_FILE = "yuandai_body_cfg.txt"
OLD_CONFIG_FILE = "yuandai_body_cfg.json"
DEFAULT_CONFIG = {
    "walk": True,            # 跟着远黛在家里走动（只在点了“模拟 / 运行”时）
    "cameras": True,         # 按她所在的房间切镜头
    "scale": 100.0,          # 户型图 1 米 = UE 100 厘米
    "y_sign": None,          # 户型图的 y（朝北）在 UE 里是 +Y 还是 -Y；None = 按 CAM_bedroom_main 的位置自动认
    "yaw_offset": None,      # 角色模型本身朝哪：None = 自动（Character 蓝图 0；直接摆的骨骼网格体 -90）
    "turn_speed": 300.0,     # 转身多快（度/秒）
    "walk_rate": 1.0,        # 走路动画播放速度
}
# 对位用：Blender 里每个房间镜头的位置（米，户型图坐标；和 design/home/blender/build_home.py 的 CAMERAS 一致）
CALIBRATION = {"CAM_bedroom_main": (3.45, 4.15), "CAM_living_main": (3.05, 7.3), "CAM_kitchen_main": (3.55, 7.3),
               "CAM_bath_main": (4.75, 2.35), "CAM_hall_entry": (0.35, 4.0), "CAM_closet_main": (2.75, 2.55)}
FIT_TOLERANCE = 30.0     # 厘米：对位后镜头平均差超过这个就报“对不上”


def fit_plan_to_ue(pairs: list, mirror: int | None = None) -> dict | None:
    """从“户型图位置（米）↔ UE 里的位置（厘米）”几对点算出怎么换算：缩放、旋转、平移，以及是不是镜像。
    以前只假设“1 米 = 100 厘米、y 可能反过来”，房子导进 UE 时被转了 90°（glTF 导入常见）或挪了位置，她就会走进墙里、窗户上。
    3 对以上自己判断镜像；有一对偏得厉害（镜头被手动挪过）就去掉它再算，最多去到剩 3 对。
    pairs = [(名字, (x, y) 米, (x, y) 厘米)]；返回 {"m", "a", "t", "rms", "scale", "rot", "used", "dropped"}。"""
    def solve(ps, m):
        zs = [complex(p[1][0], m * p[1][1]) for p in ps]
        us = [complex(p[2][0], p[2][1]) for p in ps]
        zc, uc = sum(zs) / len(zs), sum(us) / len(us)
        den = sum(abs(z - zc) ** 2 for z in zs)
        if den < 1e-9:
            return None
        a = sum((u - uc) * (z - zc).conjugate() for z, u in zip(zs, us)) / den
        t = uc - a * zc
        errs = [abs(a * z + t - u) for z, u in zip(zs, us)]
        return {"m": m, "a": a, "t": t, "errs": errs, "rms": math.sqrt(sum(e * e for e in errs) / len(errs))}

    used, dropped = list(pairs), []
    while True:
        if len(used) < 2:
            return None
        ms = [mirror] if mirror in (1, -1) else ([1, -1] if len(used) >= 3 else [-1])
        fits = [f for f in (solve(used, m) for m in ms) if f]
        if not fits:
            return None
        best = min(fits, key=lambda f: f["rms"])
        if best["rms"] <= FIT_TOLERANCE or len(used) <= 3:
            break
        worst = max(range(len(used)), key=lambda i: best["errs"][i])
        dropped.append(used.pop(worst)[0])
    a = best["a"]
    return {"m": best["m"], "a": a, "t": best["t"], "rms": best["rms"], "scale": abs(a),
            "rot": math.degrees(math.atan2(a.imag, a.real)), "used": [p[0] for p in used], "dropped": dropped}


def plan_to_ue(fit: dict, pos) -> tuple[float, float]:
    u = fit["a"] * complex(float(pos[0]), fit["m"] * float(pos[1])) + fit["t"]
    return u.real, u.imag


def plan_yaw(fit: dict, b: float) -> float:
    """户型图的方位角（0 = 北 / +y，90 = 东 / +x）→ UE 的 yaw（0 = +X，90 = +Y）。"""
    r = math.radians(b)
    d = fit["a"] * complex(math.sin(r), fit["m"] * math.cos(r))
    return math.degrees(math.atan2(d.imag, d.real))


def point_on_path(path: list, frac: float) -> tuple[tuple[float, float], float | None]:
    """沿路线走到 frac（0…1）时的位置（米）和这一段的方位角（度，0 = 北，90 = 东）。"""
    pts = [(float(p[0]), float(p[1])) for p in path]
    if len(pts) < 2:
        return (pts[0] if pts else (0.0, 0.0)), None
    segs = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(segs)
    d = max(0.0, min(1.0, frac)) * total
    for i, L in enumerate(segs):
        if L <= 1e-9:
            continue
        if d <= L or i == len(segs) - 1:
            k = min(1.0, d / L)
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            return (x0 + (x1 - x0) * k, y0 + (y1 - y0) * k), bearing((x0, y0), (x1, y1))
        d -= L
    return pts[-1], None


def bearing(a, b) -> float:
    """从 a 看向 b 的方位角（户型图：0 = 北 / +y，90 = 东 / +x）。"""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360.0


def room_at(pos, rooms: dict, prefer: str = "") -> str:
    """这个位置在哪个房间（在两个房间的分界上时，优先原来那个）。"""
    hits = [rid for rid, r in rooms.items()
            if r.get("rect") and r["rect"][0] - 0.01 <= pos[0] <= r["rect"][2] + 0.01
            and r["rect"][1] - 0.01 <= pos[1] <= r["rect"][3] + 0.01]
    if prefer in hits:
        return prefer
    return hits[0] if hits else prefer


class Walker:
    """她在家里此刻该在哪、面朝哪、是不是在走、画面该用哪个房间的镜头（只算数，不碰 UE，方便测试）。
    远黛每次发来：world = {spot, room, pose, at: {pos, face}, move: {path, dur, left} 或 null}，rooms = {房间: {rect, camera}}。"""

    START, STOP = 0.4, 0.4    # 远黛算的走路时间里，起步、停下各占这么多秒（站着转身），中间匀速走

    def __init__(self):
        self.world: dict = {}
        self.rooms: dict = {}
        self.got = -1e9           # 收到这条的时间
        self.room = ""

    def feed(self, msg: dict | None, now: float) -> None:
        if msg is None or not isinstance(msg.get("world"), dict):
            return
        self.world, self.got = msg["world"], now
        if isinstance(msg.get("rooms"), dict):
            self.rooms = msg["rooms"]

    def where(self, now: float) -> dict | None:
        """{"pos": (x, y) 米, "face": 方位角或 None（None = 面对镜头）, "walking", "room", "camera", "spot"}；
        还没收到远黛的家（没开小世界 / 旧版远黛）时是 None。"""
        w = self.world
        at = w.get("at") or {}
        if not at.get("pos"):
            return None
        mv = w.get("move")
        pose = str(w.get("pose") or "")
        if pose == "turn_talk":                       # 原地转头说话：身体还是原来的姿势（躺着的先坐起来）
            pose = str(w.get("base_pose") or "")
        walking = False
        face = at.get("face")
        pos = (float(at["pos"][0]), float(at["pos"][1]))
        if mv and mv.get("path"):
            dur = max(0.1, float(mv.get("dur") or 0.1))
            elapsed = dur - float(mv.get("left") or 0.0) + (now - self.got)
            if elapsed >= dur and pose == "walk":
                pose = str(mv.get("then") or "")     # 走到了、远黛的新状态还没来：先摆到了以后要做的姿势
            if elapsed < dur:
                span = max(0.1, dur - self.START - self.STOP)
                frac = (elapsed - self.START) / span
                pos, seg = point_on_path(mv["path"], frac)
                walking = 0.0 < frac < 1.0
                if seg is not None and frac < 1.0:
                    face = seg            # 起步前先转向要走的方向，走的时候朝着前面
        self.room = room_at(pos, self.rooms, self.room) if self.rooms else str(w.get("room") or "")
        cam = str((self.rooms.get(self.room) or {}).get("camera") or "")
        return {"pos": pos, "face": None if face is None else float(face), "walking": walking,
                "room": self.room, "camera": cam, "spot": str(w.get("spot") or ""),
                "dest_camera": str((self.rooms.get(str(w.get("room") or "")) or {}).get("camera") or "") if walking else "",
                "pose": "walk" if walking else ("" if pose in NO_POSE_LOOP else pose)}


def in_view(loc, fwd, right, up, hfov: float, vfov: float, target, margin: float = 0.9) -> bool:
    """target 在不在镜头的画面里（只看视锥，不管有没有被挡住）。向量都是 (x, y, z)，视角是度。"""
    d = [target[i] - loc[i] for i in range(3)]
    f = sum(d[i] * fwd[i] for i in range(3))
    if f < 30.0:                                        # 在镜头后面或者贴着镜头
        return False
    r = sum(d[i] * right[i] for i in range(3))
    u = sum(d[i] * up[i] for i in range(3))
    return abs(r / f) <= math.tan(math.radians(hfov / 2)) * margin and abs(u / f) <= math.tan(math.radians(vfov / 2)) * margin


def choose_camera(current: str, sees: dict, room_cam: str, dest_cam: str, walking: bool) -> str:
    """挑用哪个镜头（固定机位，按房间）：
    走路时：现在这个还看得到她就不切（不跳来跳去）→ 目的地房间的看得到 → 她所在房间的看得到 → 别的看得到的；
    停下来时：她所在房间的看得到就用它 → 现在这个看得到 → 别的看得到的。都看不到：她所在房间的。"""
    order = [current, dest_cam, room_cam] if walking else [room_cam, current]
    for c in order:
        if c and sees.get(c):
            return c
    for c, ok in sees.items():
        if ok:
            return c
    return room_cam or current


def turn_toward(cur: float, want: float, max_step: float) -> float:
    """从 cur 转向 want（度），一次最多转 max_step，走近的那边。"""
    diff = (want - cur + 180.0) % 360.0 - 180.0
    return want if abs(diff) <= max_step else cur + math.copysign(max_step, diff)


def _migrate_config(folder: str) -> None:
    """旧版存成 .json：搬到 .txt 并删掉旧文件（新文件已有就只删旧的）。"""
    old, new = os.path.join(folder, OLD_CONFIG_FILE), os.path.join(folder, CONFIG_FILE)
    try:
        if not os.path.exists(old):
            return
        if not os.path.exists(new):
            with open(old, encoding="utf-8") as f:
                text = f.read()
            with open(new, "w", encoding="utf-8") as f:
                f.write(text)
        os.remove(old)
    except OSError:
        pass


def load_config(folder: str | None = None) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        folder = folder or os.path.dirname(os.path.abspath(__file__))
        _migrate_config(folder)
        with open(os.path.join(folder, CONFIG_FILE), encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            cfg.update({k: v for k, v in saved.items() if k in DEFAULT_CONFIG})
    except (OSError, ValueError, NameError):
        pass
    return cfg


class Body:
    """在 UE 编辑器里：每帧收消息、找角色、播动画，并把情况回给远黛。"""

    def __init__(self, port: int = PORT, py_port: int | None = None, token: str | None = None):
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((BIND, port))
        self.sock.setblocking(False)
        self.token = _token() if token is None else token
        self.py = None
        self.py_conns: list = []
        self.py_env: dict = {"unreal": unreal, "__name__": "__yuandai__"}
        if self.token:
            try:
                self.py = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.py.bind((BIND, (port + 1 if port else 0) if py_port is None else py_port))
                self.py.listen(4)
                self.py.setblocking(False)
            except OSError as e:
                self.py = None
                unreal.log_warning(f"[远黛] 运行 Python 的通道没开起来：{e}")
        self.brain = Brain()
        self.rng = random.Random()
        self.assets: dict[str, list] = {}
        self.scanned = -1e9
        self.world = None
        self.world_kind = ""
        self.actor = None
        self.anim = None
        self.looked = -1e9
        self.peer = None
        self.replied = 0.0
        self.played, self.played_at, self.last_asset = "", -1e9, None
        self.slot_ok: bool | None = None
        self.error = ""
        self.in_tick = False
        self.skipped: dict[str, str] = {}     # 骨架对不上、没播的动画 → 原因
        self.cfg = load_config()
        self.walker = Walker()
        self.walk_info: dict = {}             # 回给远黛的情况（在哪个房间、用哪个镜头、有什么问题）
        self._reset_walk()
        self.handle = unreal.register_slate_post_tick_callback(self._tick)
        unreal.log(f"[远黛] 身体动作：在 UDP {BIND}:{port} 等远黛；动画放在 {MOTIONS}，角色名 {ACTOR}"
                   + (f"；运行 Python 的通道 TCP {self.py.getsockname()[1]}" if self.py else "；没有口令，不开运行 Python 的通道"))

    def _reset_walk(self) -> None:
        self.walk_z = None                    # 她原来的高度（不改）
        self.walk_yaw = None                  # 现在的朝向（方位角）
        self.walking = False
        self.loop_key, self.loop_name = "", ""   # 正在循环播的（walk / 姿势）
        self.mobility_checked = False
        self.move_problem = ""
        self.cam_room = None
        self.view_name = ""                   # 现在画面用的镜头（镜头名，不带 CAM_）
        self.view_checked = -1e9
        self.trace_ok = True
        self.cam_actor = None
        self.cams: dict = {}
        self.y_sign = self.cfg.get("y_sign")
        self.fit = None                       # 户型图 → UE 的换算（_calibrate 算）
        self.fit_note = ""
        self.walk_problem = ""
        self.last_walk = None

    def stop(self) -> None:
        try:
            unreal.unregister_slate_post_tick_callback(self.handle)
        finally:
            self.sock.close()
            if self.py is not None:
                self.py.close()
            for c in self.py_conns:
                c[0].close()

    # ----- 给远黛运行 Python
    def _serve_python(self, now: float) -> None:
        if self.py is None:
            return
        while True:
            try:
                conn, _ = self.py.accept()
            except OSError:
                break
            conn.setblocking(False)
            self.py_conns.append([conn, b"", now])
        keep = []
        for item in self.py_conns:
            conn, buf, since = item
            try:
                while b"\n" not in buf and len(buf) <= PY_MAX:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
            except BlockingIOError:
                pass
            except OSError:
                conn.close()
                continue
            item[1] = buf
            if b"\n" not in buf:
                if len(buf) > PY_MAX or now - since > 30:
                    conn.close()
                else:
                    keep.append(item)
                continue
            try:
                req = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                req = {}
            if not isinstance(req, dict) or not req.get("token") or req.get("token") != self.token:
                res = {"ok": False, "output": "口令不对：重新运行 python -m yuandai.ue_body install 并重启 UE"}
            else:
                res = run_code(str(req.get("code") or ""), self.py_env)
            try:
                conn.setblocking(True)
                conn.settimeout(5)
                conn.sendall(json.dumps(res, ensure_ascii=False).encode("utf-8") + b"\n")
            except OSError:
                pass
            finally:
                conn.close()
        self.py_conns = keep

    # ----- 每帧
    def _tick(self, _dt: float) -> None:
        # 不重入：运行的代码里有导入资产这类会弹进度条的操作时，UE 在里面还会再跑 Slate 的每帧回调，
        # 这时再进来收消息、播动画、跑下一段代码，可能把编辑器弄崩
        if self.in_tick:
            return
        self.in_tick = True
        try:
            try:
                self._serve_python(time.monotonic())
            except Exception as e:  # noqa: BLE001
                unreal.log_warning(f"[远黛] 运行 Python 的通道出错：{type(e).__name__}: {e}")
            try:
                self._step(time.monotonic())
                if self.error:
                    self.error = ""
            except Exception as e:  # noqa: BLE001 — 出错不能拖垮编辑器；同样的错只记一次日志
                msg = f"{type(e).__name__}: {e}"
                if msg != self.error:
                    unreal.log_warning(f"[远黛] 身体动作出错：{msg}")
                self.error = msg
        finally:
            self.in_tick = False

    def _step(self, now: float) -> None:
        msg = None
        while True:
            try:
                data, addr = self.sock.recvfrom(RECV_MAX)
            except OSError:          # 没有更多了（Windows 上对方端口关着时也会报错，一样当没有）
                break
            try:
                m = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(m, dict) and m.get("v") == 1:
                msg, self.peer = m, addr
        self.walker.feed(msg, now)
        if now - self.scanned > 10.0:
            self._scan()
            self.scanned = now
        anim = self._anim(now)
        if self.world_kind.startswith("运行") and self.actor is not None:
            self._walk(anim, now)
        busy = bool(anim is not None and anim.is_any_montage_playing()) or self.walking or bool(self.loop_name)
        cat = self.brain.decide(msg, now, busy, set(self.assets))
        if cat and anim is not None:
            self._play(anim, cat, now)
            busy = True
        if anim is not None and busy and 0.4 < now - self.played_at < 2.0:
            try:
                self.slot_ok = bool(anim.is_slot_active(SLOT))
            except Exception:  # noqa: BLE001
                pass
        if self.peer is not None and now - self.replied > 1.0:
            self.replied = now
            try:
                self.sock.sendto(json.dumps(self.status(), ensure_ascii=False).encode("utf-8"), self.peer)
            except OSError:
                pass

    def _scan(self) -> None:
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        found: dict[str, list] = {}
        for d in reg.get_assets_by_path(MOTIONS, recursive=True):
            cat = category(str(d.asset_name))
            if not cat:
                continue
            obj = d.get_asset()
            if isinstance(obj, unreal.AnimSequenceBase):
                found.setdefault(cat, []).append(obj)
        if {k: len(v) for k, v in found.items()} != {k: len(v) for k, v in self.assets.items()}:
            self.loop_key = None              # 新放进来动画：重新挑要循环播的
        self.assets = found

    def _anim(self, now: float):
        ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        world, kind = ues.get_game_world(), "运行/模拟"
        if world is None and not PLAY_IN_EDITOR_WORLD:
            # 只在“模拟 / 运行”时播：2026-11 用户反馈 UE 跑着跑着闪退，怀疑是在编辑器世界里给角色播动画；
            # 先不碰编辑器世界（只找角色、回报情况），确认没事了再说
            world, kind = ues.get_editor_world(), "编辑器（点“模拟”后才播动作）"
            if world != self.world:
                self.world, self.world_kind, self.actor, self.anim, self.looked = world, kind, None, None, -1e9
                self._reset_walk()
            self._find_actor(world, now)
            return None
        if world is None:
            world, kind = ues.get_editor_world(), "编辑器"
        if world != self.world:
            self.world, self.world_kind, self.actor, self.anim, self.looked = world, kind, None, None, -1e9
            self._reset_walk()
        if self.actor is not None and not unreal.SystemLibrary.is_valid(self.actor):
            self.actor = self.anim = None
        self._find_actor(world, now)
        if self.actor is None:
            return None
        if self.anim is None or not unreal.SystemLibrary.is_valid(self.anim):
            comp = self.actor.get_component_by_class(unreal.SkeletalMeshComponent)
            if comp is None:
                return None
            if kind == "编辑器":
                try:
                    comp.set_update_animation_in_editor(True)   # 不点“模拟”时也让动画动起来
                except Exception:  # noqa: BLE001
                    pass
            self.anim = comp.get_anim_instance()
        return self.anim

    def _find_actor(self, world, now: float) -> None:
        if self.actor is not None and not unreal.SystemLibrary.is_valid(self.actor):
            self.actor = self.anim = None
        if self.actor is None and world is not None and now - self.looked > 2.0:
            self.looked = now
            for a in unreal.GameplayStatics.get_all_actors_of_class(world, unreal.Actor):
                if ACTOR in (a.get_actor_label(), a.get_name()):
                    self.actor = a
                    break

    # ----- 在家里走动、切镜头（只在“模拟 / 运行”的世界里：不改编辑器里的关卡）
    def _label(self, a) -> str:
        try:
            return a.get_actor_label()
        except Exception:  # noqa: BLE001 — 打包后的游戏里没有 label
            return a.get_name()

    def _camera(self, name: str):
        if not name:
            return None
        cam = self.cams.get(name)
        if cam is not None and unreal.SystemLibrary.is_valid(cam):
            return cam
        want = (CAM_PREFIX + name, name)
        for a in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.CameraActor):
            if self._label(a) in want:
                self._fix_filmback(a)
                self.cams[name] = a
                return a
        return None

    @staticmethod
    def _fix_filmback(cam) -> None:
        """电影相机的感光片改成和 Blender 一样（36 × 20.25 毫米），焦距不变，视野才和 Blender 的图一样宽。"""
        try:
            comp = cam.get_cine_camera_component()
        except Exception:  # noqa: BLE001 — 普通相机：不用改
            return
        fb = comp.get_editor_property("filmback")
        fb.set_editor_property("sensor_width", 36.0)
        fb.set_editor_property("sensor_height", 20.25)
        comp.set_editor_property("filmback", fb)

    def _calibrate(self) -> None:
        """户型图（米）怎么换成 UE 的位置：用关卡里各房间的镜头（CAM_*）在户型图里和在 UE 里的位置对位
        （缩放、旋转、平移、镜像都算出来）。认不出镜头时按 1 米 = 100 厘米、glTF 导入的惯例（y → -Y）。"""
        if self.fit is not None:
            return
        scale = float(self.cfg["scale"])
        pairs = []
        for a in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.CameraActor):
            ref = CALIBRATION.get(self._label(a))
            if ref is not None:
                loc = a.get_actor_location()
                pairs.append((self._label(a), ref, (loc.x, loc.y)))
        forced = self.cfg.get("y_sign")
        fit = fit_plan_to_ue(pairs, forced if forced in (1, -1) else None)
        if fit is None:
            m = forced if forced in (1, -1) else -1
            self.fit = {"m": m, "a": complex(scale, 0.0), "t": 0j, "rms": 0.0, "scale": scale, "rot": 0.0,
                        "used": [], "dropped": []}
            self.fit_note = "对位：关卡里认不出房间的镜头（CAM_bedroom_main 这些），按默认方向"
        else:
            self.fit = fit
            self.fit_note = (f"对位：用了 {len(fit['used'])} 个镜头，平均差 {fit['rms']:.0f} 厘米，"
                             f"转了 {fit['rot']:.0f}°，{'不' if fit['m'] < 0 else ''}镜像"
                             f"（户型 y → UE {'-' if fit['m'] < 0 else '+'}），1 米 = {fit['scale']:.0f} 厘米")
            bad = []
            if fit["dropped"]:
                bad.append(f"这些镜头好像被挪过，没用来对位：{'、'.join(fit['dropped'])}")
            if fit["rms"] > FIT_TOLERANCE:
                bad.append(f"镜头的位置和房子对不上（平均差 {fit['rms']:.0f} 厘米）：房子或镜头是不是挪过？")
            if abs(fit["scale"] - scale) > 0.15 * scale:
                bad.append(f"镜头的位置和房子对不上：算出来 1 米 = {fit['scale']:.0f} 厘米（应该是 {scale:.0f}）")
            self.walk_problem = "；".join(bad)
        self.y_sign = self.fit["m"]

    def _to_ue(self, pos) -> tuple[float, float]:
        return plan_to_ue(self.fit, pos)

    def _yaw(self, b: float) -> float:
        """户型图的方位角 → UE 的 yaw（0 = +X，90 = +Y）。"""
        return plan_yaw(self.fit, b)

    def _yaw_offset(self) -> float:
        off = self.cfg.get("yaw_offset")
        if off is not None:
            return float(off)
        return 0.0 if isinstance(self.actor, unreal.Character) else -90.0   # 骨骼网格体本身朝 +Y

    def _walk(self, anim, now: float) -> None:
        if not self.cfg.get("walk"):
            return
        w = self.walker.where(now)
        if w is None:
            self.walk_info = {"home": False}
            return
        self._calibrate()
        x, y = self._to_ue(w["pos"])
        if self.walk_z is None:
            self.walk_z = self.actor.get_actor_location().z
        cam = self._camera(w["camera"]) if self.cfg.get("cameras") else None
        face = w["face"]
        if face is None and cam is not None:      # 屏幕前：面对这个房间的镜头
            c = cam.get_actor_location()
            want_yaw = math.degrees(math.atan2(c.y - y, c.x - x))
        else:
            want_yaw = self._yaw(face) if face is not None else None
        dt = 0.0 if self.last_walk is None else min(0.2, now - self.last_walk)
        self.last_walk = now
        if want_yaw is not None:
            self.walk_yaw = want_yaw if self.walk_yaw is None else \
                turn_toward(self.walk_yaw, want_yaw, float(self.cfg["turn_speed"]) * dt)
        yaw = (self.walk_yaw if self.walk_yaw is not None else self.actor.get_actor_rotation().yaw - self._yaw_offset())
        self._ensure_movable()
        # 这是按时间摆放，不做 sweep 碰撞检测；坐卧端点可能位于家具内。
        # 不应在未设计上下床/入座过渡前盲目开启 sweep，以免卡住或与时间线脱节。
        self.actor.set_actor_location_and_rotation(unreal.Vector(x, y, self.walk_z),
                                                   unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaw + self._yaw_offset()),
                                                   False, True)
        got = self.actor.get_actor_location()
        if math.hypot(got.x - x, got.y - y) > 5.0:       # 挪了没挪动（静态的、被别的东西拽回去了……）
            self.move_problem = (f"挪不动她：要到 ({x:.0f}, {y:.0f})，她还在 ({got.x:.0f}, {got.y:.0f})"
                                 + (f"；{self.mobility_note}" if self.mobility_note else ""))
        else:
            self.move_problem = ""
        self.walking = w["walking"]
        self._loop(anim, w["pose"], now)
        if self.cfg.get("cameras") and now - self.view_checked >= 0.25:
            self.view_checked = now
            self._pick_view(w, x, y)
        problems = [p for p in (self.walk_problem, self.move_problem,
                                "" if cam or not self.cfg.get("cameras") else f"关卡里没有镜头 {CAM_PREFIX}{w['camera']}") if p]
        missing = ""
        if w["pose"] and not self.loop_name:
            missing = f"没有 {w['pose']} 的动画（放 walk*）" if w["pose"] == "walk" else \
                f"没有 {w['pose']} 的动画（放 pose_{w['pose']} 或 pose_{w['pose'].split('_')[0]}）"
        self.walk_info = {"home": True, "room": w["room"], "camera": CAM_PREFIX + self.view_name if self.view_name else "",
                          "spot": w["spot"], "walking": w["walking"], "pose": w["pose"], "playing": self.loop_name,
                          "missing": missing, "at": [round(got.x), round(got.y)], "y_sign": self.y_sign, "fit": self.fit_note,
                          "collision_sweep": False, "problem": "；".join(problems)}

    mobility_note = ""

    def _ensure_movable(self) -> None:
        """她得是“可移动”的才挪得动（静态 / 固定的，UE 不报错、直接不动）。只改运行时的这一份，不改关卡。"""
        if self.mobility_checked:
            return
        self.mobility_checked = True
        try:
            root = self.actor.get_editor_property("root_component")
            mob = root.get_editor_property("mobility")
            if mob != unreal.ComponentMobility.MOVABLE:
                root.set_mobility(unreal.ComponentMobility.MOVABLE)
                self.mobility_note = f"她原来是 {mob}，运行时改成了可移动（关卡里最好也改成“可移动”）"
        except Exception as e:  # noqa: BLE001
            self.mobility_note = f"查不了她能不能移动：{type(e).__name__}: {e}"

    def _loop(self, anim, pose: str, now: float) -> None:
        """一直循环播的动画：走路时 walk，在做事时这件事的姿势（坐着写东西、躺着……）。
        配的动作（挥手、笑）会打断它，播完自动接着循环。"""
        if anim is None:
            return
        key = pose or ""
        playing = bool(anim.is_any_montage_playing())
        if key == self.loop_key and (playing or not key or not self.loop_name):
            return
        if key != self.loop_key or not playing:
            if key == "walk":
                choices = self.assets.get("walk") or []
            else:
                keyed: dict[str, list] = {}
                for a in self.assets.get("pose") or []:
                    keyed.setdefault(pose_key(a.get_name()), []).append(a)
                choices = pose_choices(key, keyed)
            choices = [c for c in choices if self._skeleton_ok(c)]
            self.loop_key = key
            if not choices:
                if self.loop_name and playing:
                    anim.montage_stop(0.25)
                self.loop_name = ""
                return
            asset = self.rng.choice(choices)
            rate = float(self.cfg["walk_rate"]) if key == "walk" else 1.0
            anim.play_slot_animation_as_dynamic_montage(asset, SLOT, 0.3, 0.3, rate, 100000)
            self.loop_name = asset.get_name()
            self.played, self.played_at = f"{key}：{asset.get_name()}", now

    def _cam_view(self, cam):
        """镜头的位置、朝向和视角（水平、竖直，度）。"""
        loc = cam.get_actor_location()
        f, r, u = cam.get_actor_forward_vector(), cam.get_actor_right_vector(), cam.get_actor_up_vector()
        hfov = 90.0
        try:
            comp = cam.get_cine_camera_component()
            fb = comp.get_editor_property("filmback")
            hfov = math.degrees(2 * math.atan(fb.get_editor_property("sensor_width") / 2.0
                                              / max(1.0, comp.get_editor_property("current_focal_length"))))
        except Exception:  # noqa: BLE001 — 普通相机
            try:
                hfov = float(cam.get_editor_property("camera_component").get_editor_property("field_of_view"))
            except Exception:  # noqa: BLE001
                pass
        vfov = math.degrees(2 * math.atan(math.tan(math.radians(hfov) / 2) * 9.0 / 16.0))
        return (loc.x, loc.y, loc.z), (f.x, f.y, f.z), (r.x, r.y, r.z), (u.x, u.y, u.z), hfov, vfov

    def _blocked(self, a, b) -> bool:
        """镜头到她之间有没有墙挡着（射线检测）。检测不了就当没挡，但只用她所在房间的镜头。"""
        try:
            hit = unreal.SystemLibrary.line_trace_single(
                self.world, unreal.Vector(*a), unreal.Vector(*b), unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
                True, [self.actor], unreal.DrawDebugTrace.NONE, True)
        except Exception:  # noqa: BLE001
            self.trace_ok = False
            return False
        if isinstance(hit, tuple):
            hit = hit[-1] if hit and not isinstance(hit[0], bool) else (hit[1] if len(hit) > 1 and hit[0] else None)
        if hit is None:
            return False
        try:
            parts = unreal.GameplayStatics.break_hit_result(hit)
            blocking, dist = bool(parts[0]), float(parts[3])
        except Exception:  # noqa: BLE001
            return False
        return blocking and dist < math.dist(a, b) - 40.0

    def _sees(self, cam, x: float, y: float) -> bool:
        loc, f, r, u, hfov, vfov = self._cam_view(cam)
        for h in (150.0, 95.0):                          # 头、腰：看得到一处就算
            t = (x, y, (self.walk_z or 0.0) + h)
            if in_view(loc, f, r, u, hfov, vfov, t) and not self._blocked(loc, t):
                return True
        return False

    def _pick_view(self, w: dict, x: float, y: float) -> None:
        """按她在哪、看不看得到她，挑一个房间的固定镜头（见 choose_camera）。"""
        names = {str(r.get("camera") or "") for r in self.walker.rooms.values()} - {""}
        sees = {}
        for n in sorted(names):
            cam = self._camera(n)
            if cam is not None:
                sees[n] = self._sees(cam, x, y)
        if not self.trace_ok:                            # 检测不了墙：只信她所在房间的镜头
            sees = {n: ok for n, ok in sees.items() if n in (w["camera"], w.get("dest_camera"))}
        name = choose_camera(self.view_name, sees, w["camera"], w.get("dest_camera", ""), w["walking"])
        cam = self._camera(name)
        if cam is not None and name != self.view_name:
            self.view_name = name
            self._view(cam)

    def _view(self, cam) -> None:
        """画面切到这个镜头：运行时让玩家看这个镜头；模拟时把视口挪到镜头的位置。"""
        pc = unreal.GameplayStatics.get_player_controller(self.world, 0)
        if pc is not None:
            pc.set_view_target_with_blend(cam, 0.0)
        else:
            unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(
                cam.get_actor_location(), cam.get_actor_rotation())
        self.cam_actor = cam

    def _skeleton_ok(self, asset) -> bool:
        """动画的骨架和她的一样才播（骨架不对的动画硬播可能把编辑器弄崩）。查不出来也不播。"""
        try:
            comp = self.actor.get_component_by_class(unreal.SkeletalMeshComponent)
            mesh = comp.get_skeletal_mesh_asset() if hasattr(comp, "get_skeletal_mesh_asset") \
                else comp.get_editor_property("skeletal_mesh")
            want = mesh.get_editor_property("skeleton")
            have = asset.get_skeleton() if hasattr(asset, "get_skeleton") else asset.get_editor_property("skeleton")
        except Exception as e:  # noqa: BLE001
            self.skipped[asset.get_name()] = f"查不出骨架：{type(e).__name__}: {e}"
            return False
        if want is None or have is None or want.get_path_name() != have.get_path_name():
            self.skipped[asset.get_name()] = (f"骨架是 {have.get_name() if have else '?'}，"
                                              f"她的是 {want.get_name() if want else '?'}：要先重定向")
            return False
        self.skipped.pop(asset.get_name(), None)
        return True

    def _play(self, anim, cat: str, now: float) -> None:
        choices = [c for c in (self.assets.get(cat) or []) if self._skeleton_ok(c)]
        if not choices:
            return
        if len(choices) > 1 and self.last_asset in choices:
            choices = [c for c in choices if c != self.last_asset]   # 同一类别连着播同一个
        asset = self.rng.choice(choices)
        if isinstance(asset, unreal.AnimMontage):
            anim.montage_play(asset, 1.0)
        else:
            anim.play_slot_animation_as_dynamic_montage(asset, SLOT, BLEND, BLEND, 1.0, 1)
        self.played, self.played_at, self.last_asset = f"{cat}：{asset.get_name()}", now, asset

    def status(self) -> dict:
        return {"v": 1, "type": "ue_body", "actor": self.actor is not None, "actor_name": ACTOR,
                "world": self.world_kind, "motions": {k: len(v) for k, v in sorted(self.assets.items())},
                "folder": MOTIONS, "played": self.played, "slot": self.slot_ok, "error": self.error,
                "state": self.brain.state, "python": self.py is not None, "walk": self.walk_info,
                "skipped": dict(list(self.skipped.items())[:10])}


_BODY: Body | None = None


def start(port: int = PORT, py_port: int | None = None, token: str | None = None) -> Body | None:
    """开始（已经在跑就重开一次，改了这个文件后也用它重新加载）。
    同目录有 yuandai_body_off.txt 就不开（UE 出问题时先关掉它，不用删文件）。"""
    global _BODY
    stop()
    try:
        if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "yuandai_body_off.txt")):
            unreal.log("[远黛] 身体动作：有 yuandai_body_off.txt，没开")
            return None
    except NameError:
        pass
    _BODY = Body(port, py_port, token)
    return _BODY


def stop() -> None:
    global _BODY
    if _BODY is not None:
        _BODY.stop()
        _BODY = None


def configure(**changes) -> dict:
    """改走动 / 切镜头的设置并记住（例如 configure(yaw_offset=0) 她走路时侧着身子的话；configure(cameras=False) 不切镜头）。
    不认识的项会报错。返回改完的全部设置。"""
    bad = [k for k in changes if k not in DEFAULT_CONFIG]
    if bad:
        raise KeyError(f"没有这些设置：{bad}；能改的：{list(DEFAULT_CONFIG)}")
    folder = os.path.dirname(os.path.abspath(__file__))
    cfg = load_config(folder)
    cfg.update(changes)
    with open(os.path.join(folder, CONFIG_FILE), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in cfg.items() if v != DEFAULT_CONFIG[k]}, f, ensure_ascii=False, indent=1)
    if _BODY is not None:
        _BODY.cfg = cfg
        _BODY._reset_walk()
    return cfg


def status() -> dict:
    """现在的情况：找到角色没有、有哪些动画、刚播了什么、Slot 节点在不在。"""
    if _BODY is None:
        return {"running": False}
    return {"running": True, **_BODY.status(), "last_message_seconds_ago": round(time.monotonic() - _BODY.brain.last_msg, 1)}

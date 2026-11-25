"""远黛的脸：给 UE5 里的 MetaHuman 发表情、口型和头的动作（Live Link Face 协议）。

做法：每秒 60 次算出 ARKit 的 52 个表情参数 + 头和眼睛的转动（一共 61 个数），按 iPhone 应用
“Live Link Face” 的格式用 UDP 发给 Unreal（默认 127.0.0.1:11111）。MetaHuman 本来就认这种数据，
所以 UE 那边不用写代码、不用买插件，按 docs/UE5.md 勾几个选项就行；不需要 iPhone。

脸上有什么全由这里决定（UE 只负责画）：
- 状态：在想（视线往上飘、抿嘴）、你说话时专心听（眉毛微抬、头微歪）、说话、她在房间里做自己的事
  （看着别处，屏幕小世界开着时）、睡着（闭眼）。
- 她自己配的动作（gestures.py）：笑、害羞、嘟嘴、挥手、凑近 → 对应的表情。
- 口型：语音通话时跟着真实播放出去的声音（每 10 毫秒的音量 + 是不是“嘶嘶”声，每个音节换一种嘴型）；
  打字聊天没有声音，按字数和标点估计（和屏幕小世界一样每秒约 6.5 个字）。
- 活着的感觉：眨眼、视线小幅移动、头的微动和呼吸。

协议格式来自 UE 源码 AppleARKitLiveLinkSource.cpp（网络字节序，和 PyLiveLinkFace 等开源实现一致）：
  uint8 版本(6) | int32 长度 + 设备 id | int32 长度 + 主体名 | int32 帧号, float 子帧, int32 帧率分子, int32 分母
  | uint8 数量(61) | 61 个 float

身体动作（另一条通道）：同一个线程每秒 10 次再发一小段 JSON 到 UDP 11112（她的状态、配的动作和序号），
UE 编辑器里的 yuandai_body.py（yuandai/assets/ue/，用 python -m yuandai.ue_body install 装）收到后给角色播
对应的动画，并每秒回一条它那边的情况（找到角色没有、有哪些动画），显示在设置页。

**未在真机上验证**：头的转动在 MetaHuman 上的方向和幅度（正负号、弧度还是别的单位）——
所以幅度很小，并且可以在设置里调（head_motion，0 = 头不动）。
"""
from __future__ import annotations

import json
import math
import random
import re
import socket
import struct
import sys
import threading
import time
import uuid
from array import array
from bisect import bisect_right
from collections import deque

CURVES = [
    "EyeBlinkLeft", "EyeLookDownLeft", "EyeLookInLeft", "EyeLookOutLeft", "EyeLookUpLeft", "EyeSquintLeft",
    "EyeWideLeft", "EyeBlinkRight", "EyeLookDownRight", "EyeLookInRight", "EyeLookOutRight", "EyeLookUpRight",
    "EyeSquintRight", "EyeWideRight", "JawForward", "JawLeft", "JawRight", "JawOpen", "MouthClose", "MouthFunnel",
    "MouthPucker", "MouthLeft", "MouthRight", "MouthSmileLeft", "MouthSmileRight", "MouthFrownLeft",
    "MouthFrownRight", "MouthDimpleLeft", "MouthDimpleRight", "MouthStretchLeft", "MouthStretchRight",
    "MouthRollLower", "MouthRollUpper", "MouthShrugLower", "MouthShrugUpper", "MouthPressLeft", "MouthPressRight",
    "MouthLowerDownLeft", "MouthLowerDownRight", "MouthUpperUpLeft", "MouthUpperUpRight", "BrowDownLeft",
    "BrowDownRight", "BrowInnerUp", "BrowOuterUpLeft", "BrowOuterUpRight", "CheekPuff", "CheekSquintLeft",
    "CheekSquintRight", "NoseSneerLeft", "NoseSneerRight", "TongueOut",
    "HeadYaw", "HeadPitch", "HeadRoll", "LeftEyeYaw", "LeftEyePitch", "LeftEyeRoll", "RightEyeYaw",
    "RightEyePitch", "RightEyeRoll",
]
IDX = {n: i for i, n in enumerate(CURVES)}
N_SHAPES = 52                 # 前 52 个是表情（0–1），后 9 个是头和眼睛的转动
PACKET_VERSION = 6
FPS = 60
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 11111          # Live Link Face 的默认端口，UE 的 Apple ARKit Face Support 插件在这里收
DEFAULT_SUBJECT = "YuanDai"   # UE 的 Live Link 窗口里显示的名字
DEFAULT_BODY_PORT = 11112     # 身体动作（JSON）发到这个端口，UE 里的 yuandai_body.py 在这里收
BODY_EVERY = 6                # 每发几帧脸发一次身体（60 帧 → 每秒 10 次）
BODY_FRESH = 3.0              # UE 那边这么多秒内回过话就算连上了
CHARS_PER_SEC = 6.5           # 打字聊天的回答按每秒多少字“说”（和 world.py 一致）
VOICE_CHARS_PER_SEC = 4.5     # 语音朗读大约的语速（只用来估计动作保持多久）
GESTURE_HOLD = 2.5            # 动作的表情说完后再保持一会儿（和 world.py 一致）
JAW_MAX = 0.42                # 张嘴最大到多少（MetaHuman 的 JawOpen=1 张得非常大）
LIP_DELAY = 0.08              # 声音发出去到你听到大约晚多少秒（浏览器的缓冲），嘴型跟着往后挪

# ---------------------------------------------------------------- 协议


def _pack_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack(">i", len(b)) + b


def encode_packet(values: list[float], subject: str = DEFAULT_SUBJECT, device_id: str = "yuandai",
                  frame: int | None = None, fps: int = FPS) -> bytes:
    """61 个数 → 一个 Live Link Face 的 UDP 包。"""
    if len(values) != len(CURVES):
        raise ValueError(f"需要 {len(CURVES)} 个数，收到 {len(values)} 个")
    if frame is None:
        frame = int(time.time() * fps) % (fps * 86400)
    return (struct.pack(">B", PACKET_VERSION) + _pack_str(device_id) + _pack_str(subject)
            + struct.pack(">ifii", frame, 0.0, fps, 1)
            + struct.pack(">B", len(CURVES)) + struct.pack(f">{len(CURVES)}f", *values))


def decode_packet(data: bytes) -> dict | None:
    """解析一个包（测试和 `python -m yuandai.face listen` 用）。格式不对返回 None。"""
    try:
        off = 0
        (ver,) = struct.unpack_from(">B", data, off)
        off += 1
        if ver != PACKET_VERSION:
            return None
        strs = []
        for _ in range(2):
            (n,) = struct.unpack_from(">i", data, off)
            off += 4
            if n < 0 or off + n > len(data):
                return None
            strs.append(data[off:off + n].decode("utf-8"))
            off += n
        frame, sub, num, den = struct.unpack_from(">ifii", data, off)
        off += 16
        (count,) = struct.unpack_from(">B", data, off)
        off += 1
        if count != len(CURVES) or off + 4 * count != len(data):
            return None
        vals = list(struct.unpack_from(f">{count}f", data, off))
    except (struct.error, UnicodeDecodeError):
        return None
    return {"device_id": strs[0], "subject": strs[1], "frame": frame, "subframe": sub, "fps": (num, den),
            "values": dict(zip(CURVES, vals))}


# ---------------------------------------------------------------- 表情

_SMILE = lambda v: {"MouthSmileLeft": v, "MouthSmileRight": v}  # noqa: E731

EXPRESSIONS: dict[str, dict[str, float]] = {
    "idle": _SMILE(0.07),
    "away": _SMILE(0.04),                       # 在房间里做自己的事
    "listening": _SMILE(0.1),                   # 通话中，等你说
    "hearing": {**_SMILE(0.12), "BrowInnerUp": 0.22, "BrowOuterUpLeft": 0.12, "BrowOuterUpRight": 0.12,
                "EyeWideLeft": 0.12, "EyeWideRight": 0.12},   # 你在说话：专心听
    "thinking": {"BrowDownLeft": 0.18, "BrowDownRight": 0.1, "BrowInnerUp": 0.12, "MouthPressLeft": 0.25,
                 "MouthPressRight": 0.25, "MouthLeft": 0.08, "EyeSquintLeft": 0.1, "EyeSquintRight": 0.1},
    "speaking": _SMILE(0.1),
    "sleep": {"EyeBlinkLeft": 1.0, "EyeBlinkRight": 1.0, "JawOpen": 0.03},
}

GESTURE_FACES: dict[str, dict[str, float]] = {
    "laugh": {**_SMILE(0.75), "CheekSquintLeft": 0.45, "CheekSquintRight": 0.45, "EyeSquintLeft": 0.35,
              "EyeSquintRight": 0.35, "JawOpen": 0.12, "MouthDimpleLeft": 0.2, "MouthDimpleRight": 0.2},
    "shy": {"MouthSmileLeft": 0.35, "MouthSmileRight": 0.3, "MouthPressLeft": 0.2, "MouthPressRight": 0.2,
            "BrowInnerUp": 0.3, "CheekSquintLeft": 0.2, "CheekSquintRight": 0.2},
    "pout": {"MouthPucker": 0.65, "MouthFunnel": 0.2, "MouthRollLower": 0.1, "BrowDownLeft": 0.25,
             "BrowDownRight": 0.25, "EyeSquintRight": 0.5, "CheekPuff": 0.15},
    "wave": {**_SMILE(0.45), "BrowOuterUpLeft": 0.2, "BrowOuterUpRight": 0.2, "CheekSquintLeft": 0.15,
             "CheekSquintRight": 0.15},
    "lean_in": {**_SMILE(0.4), "BrowInnerUp": 0.2, "EyeSquintLeft": 0.15, "EyeSquintRight": 0.15},
}

# 视线（yaw > 0 看向她自己的左边，pitch > 0 往上看，-1…1）和头（yaw, pitch, roll，弧度量级）
GAZE = {"idle": (0.0, 0.0), "listening": (0.0, 0.0), "hearing": (0.0, 0.0), "speaking": (0.0, 0.0),
        "thinking": (0.35, 0.45), "away": (-0.25, -0.4), "sleep": (0.0, -0.3)}
HEAD = {"idle": (0.0, 0.0, 0.0), "listening": (0.0, 0.0, 0.02), "hearing": (0.0, -0.02, 0.05),
        "speaking": (0.0, 0.0, 0.0), "thinking": (0.05, -0.03, -0.04), "away": (-0.12, 0.08, 0.0),
        "sleep": (0.0, 0.15, 0.06)}
GESTURE_HEAD = {"shy": (0.06, 0.08, 0.05), "pout": (0.08, 0.0, -0.06), "lean_in": (0.0, 0.0, 0.08),
                "laugh": (0.0, -0.04, 0.03)}
GESTURE_GAZE = {"shy": (-0.1, -0.5)}
# 摄像头看到你时（camera.py）：在这些状态下视线和头朝着你。你的位置是摄像头画面里的 -1…1，
# 摄像头在屏幕上方、面对你，所以你在画面右边 = 在她的右手边（她往自己的右边看，gy 为负）。
TRACK_STATES = ("idle", "listening", "hearing", "speaking")
VIEW_YAW, VIEW_PITCH = 0.55, 0.35          # 眼睛
VIEW_HEAD_YAW, VIEW_HEAD_PITCH = 0.12, 0.06   # 头跟着转一点
GREET_SECS = 2.5
GREET_FACE = {**_SMILE(0.35), "BrowInnerUp": 0.15, "BrowOuterUpLeft": 0.12, "BrowOuterUpRight": 0.12,
              "EyeWideLeft": 0.1, "EyeWideRight": 0.1}
# 不同的“看到你”：你离开后回来——抬头、眉眼一亮、笑开；摄像头刚打开时你本来就在——看向你、轻轻笑一下
GREET_FACES = {"back": GREET_FACE,
               "first": {**_SMILE(0.18), "BrowInnerUp": 0.06, "BrowOuterUpLeft": 0.05, "BrowOuterUpRight": 0.05}}
GREET_TIMES = {"back": GREET_SECS, "first": 1.8}

# 每个音节的嘴型：jaw 乘在张嘴程度上，其余按张嘴程度缩放
VOWELS: list[tuple[float, dict[str, float]]] = [
    (0.32, {"jaw": 1.0}),                                                                  # a
    (0.24, {"jaw": 0.7, "MouthStretchLeft": 0.22, "MouthStretchRight": 0.22, **_SMILE(0.08)}),   # e
    (0.14, {"jaw": 0.45, "MouthStretchLeft": 0.3, "MouthStretchRight": 0.3, **_SMILE(0.14)}),    # i
    (0.15, {"jaw": 0.8, "MouthFunnel": 0.45}),                                              # o
    (0.15, {"jaw": 0.35, "MouthPucker": 0.5, "MouthFunnel": 0.2}),                          # u
]
SIBILANT = {"jaw": 0.3, "MouthStretchLeft": 0.3, "MouthStretchRight": 0.3}               # s、sh、x 这类嘶嘶声

_GROUP_TAU = {"mouth": 0.045, "eyes": 0.06, "face": 0.22, "head": 0.35}


def _group(name: str) -> str:
    if name.startswith(("Jaw", "Mouth", "Tongue")):
        return "mouth"
    if name.startswith("EyeLook") or name.endswith(("EyeYaw", "EyePitch", "EyeRoll")):
        return "eyes"
    if name.startswith("Head"):
        return "head"
    return "face"


_TAUS = [_GROUP_TAU[_group(n)] for n in CURVES]
_BLINK = (IDX["EyeBlinkLeft"], IDX["EyeBlinkRight"])


def _pick_vowel(rng: random.Random) -> dict[str, float]:
    r = rng.random()
    for w, shape in VOWELS:
        r -= w
        if r <= 0:
            return shape
    return VOWELS[0][1]


# ---------------------------------------------------------------- 口型：真实声音


class _AudioMouth:
    """语音通话时播放出去的声音 → 每 10 毫秒一个（时刻, 音量 dB, 过零率）。"""

    def __init__(self):
        self.q: deque[tuple[float, float, float]] = deque()
        self.cur: tuple[float, float, float] | None = None
        self.peak = -30.0
        self.peak_t = 0.0

    def clear(self) -> None:
        self.q.clear()
        self.cur = None

    def add(self, pcm: bytes, rate: int, now: float, delay: float) -> None:
        if rate <= 0 or len(pcm) < 2:
            return
        s = array("h")
        s.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if sys.byteorder == "big":
            s.byteswap()
        step = max(1, rate // 100)
        # 这一段刚刚发出去（Pipecat 播放端写完才往下传）：它的结尾是“现在”
        start = now - len(s) / rate + delay
        for i in range(0, len(s), step):
            seg = s[i:i + step]
            n = len(seg)
            rms = math.sqrt(sum(x * x for x in seg) / n)
            db = 20 * math.log10(rms / 32768 + 1e-9)
            zc = sum(1 for a, b in zip(seg, seg[1:]) if (a < 0) != (b < 0)) / n
            self.q.append((start + (i + n) / rate, db, zc))
        while len(self.q) > 600:          # 最多 6 秒
            self.q.popleft()

    def sample(self, now: float) -> tuple[float, float]:
        """（张嘴程度 0–1, 是不是嘶嘶声 0/1）。"""
        while self.q and self.q[0][0] <= now:
            self.cur = self.q.popleft()
        if self.cur is None or now - self.cur[0] > 0.08:   # 没声音了（说完了、被打断了）
            return 0.0, 0.0
        _, db, zc = self.cur
        # 参考音量：最近的最大值，每秒降 6 dB（不同朗读服务音量不一样）
        self.peak = max(db, self.peak - 6.0 * max(0.0, now - self.peak_t))
        self.peak_t = now
        ref = max(self.peak, -40.0)
        if db < -55:
            return 0.0, 0.0
        open_ = min(1.0, max(0.0, (db - (ref - 30.0)) / 26.0))
        sib = 1.0 if zc > 0.22 and open_ > 0.15 else 0.0
        return open_, sib


# ---------------------------------------------------------------- 口型：打字聊天（没有声音）

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]")
_PAUSE = {**dict.fromkeys("，、；：,;:", 1.5), **dict.fromkeys("。！？!?…\n", 2.5), **dict.fromkeys(".", 2.0)}
_MD = re.compile(r"[*_`#>|~\[\]()]")


def syllables(text: str, start: float, duration: float, rng: random.Random) -> list[tuple[float, float, float, dict]]:
    """把一段话排成音节：[(开始, 结束, 力度, 嘴型)]。汉字/假名/韩文一个字一个音节，英文按元音数，标点停顿。"""
    text = _MD.sub("", text or "")
    units: list[tuple[str, float]] = []   # ("s", 长度) 音节 / ("p", 长度) 停顿
    for tok in re.findall(r"[A-Za-z']+|\d|\s+|.", text):
        if _CJK.match(tok) or tok.isdigit():
            units.append(("s", 1.0))
        elif tok[0].isalpha():
            n = max(1, len(re.findall(r"[aeiouyAEIOUY]+", tok)))
            units += [("s", 0.8)] * n
        elif tok.isspace():
            units.append(("p", 2.0 if "\n" in tok else 0.3))
        elif tok in _PAUSE:
            units.append(("p", _PAUSE[tok]))
    while units and units[-1][0] == "p":
        units.pop()
    total = sum(u for _, u in units)
    if not total or duration <= 0:
        return []
    k = duration / total
    out, t = [], start
    for kind, u in units:
        if kind == "s":
            out.append((t, t + u * k, rng.uniform(0.7, 1.0), _pick_vowel(rng)))
        t += u * k
    return out


# ---------------------------------------------------------------- 驱动


class FaceDriver:
    """把对话、语音、屏幕小世界里发生的事变成每一帧的 61 个数。所有方法都可以从别的线程调用。"""

    def __init__(self, clock=time.monotonic, seed: int | None = None, lip_delay: float = LIP_DELAY,
                 head_motion: float = 1.0):
        self.clock = clock
        self.rng = random.Random(seed)
        self.lock = threading.RLock()
        self.lip_delay = lip_delay
        self.head_motion = head_motion
        now = clock()
        self.mode = "idle"            # idle / listening / hearing / thinking / speaking（后四个是通话里的）
        self.in_call = False
        self.thinking_since = 0.0
        self.gesture, self.gesture_until = "", 0.0
        self.gesture_seq = 0          # 每配一次动作加一（UE 那边看到变了就播一次动画）
        self.greet_seq = 0
        self.text: list[tuple[float, float, float, dict]] = []
        self._text_starts: list[float] = []
        self.text_end = 0.0
        self.audio_mouth = _AudioMouth()
        self.world: dict = {}
        self.body_world: dict = {}    # 整套房子里她在哪、往哪走（发给 UE 让身体走过去、切镜头）
        self.layout: dict = {}        # 房间范围和镜头名
        self.viewer_pos: tuple[float, float] | None = None
        self.greet_until = 0.0
        self.greet_kind = "back"
        self.cur = [0.0] * len(CURVES)
        self.last: float | None = None
        self.next_blink = now + self.rng.uniform(1.0, 3.5)
        self.blink_start = -10.0
        self.gaze_off = (0.0, 0.0)
        self.next_saccade = now
        self.think_side, self.think_down, self.next_think = 1.0, False, now
        self.shape = VOWELS[0][1]
        self._opened = False
        self.energy = 0.0
        self.phase = [self.rng.uniform(0, 2 * math.pi) for _ in range(4)]

    # ----- 发生的事
    def chat_started(self) -> None:
        with self.lock:
            self.mode = "thinking"
            self.thinking_since = self.clock()
            self.text, self._text_starts, self.text_end = [], [], 0.0

    def chat_done(self, answer: str, gesture: str = "") -> None:
        """打字聊天的回答出来了：按字数“说”出来（没有声音，嘴型是估计的）。"""
        with self.lock:
            now = self.clock()
            if self.mode == "thinking":
                self.mode = "listening" if self.in_call else "idle"
            if answer:
                dur = min(30.0, max(1.5, len(answer) / CHARS_PER_SEC))
                self.text = syllables(answer, now, dur, self.rng)
                self._text_starts = [s[0] for s in self.text]
                self.text_end = now + dur
            if gesture:
                self.gesture = gesture
                self.gesture_seq += 1
                self.gesture_until = (self.text_end if answer else now + 4.0) + GESTURE_HOLD

    def voice_event(self, ev: dict) -> None:
        """语音通话里的事件（和屏幕小世界收到的一样，见 voice_pipeline 的 notify）。"""
        with self.lock:
            now = self.clock()
            t = ev.get("type")
            if t == "voice_state":
                s = ev.get("state")
                if s in ("listening", "hearing", "thinking", "speaking"):
                    self.in_call = True
                    if s == "thinking" and self.mode != "thinking":
                        self.thinking_since = now
                    self.mode = s
            elif t == "done" and ev.get("gesture"):
                self.gesture = ev["gesture"]
                self.gesture_seq += 1
                self.gesture_until = now + len(ev.get("answer") or "") / VOICE_CHARS_PER_SEC + GESTURE_HOLD
            elif t == "call_ended":
                self.in_call = False
                self.mode = "idle"
                self.audio_mouth.clear()

    def audio(self, pcm: bytes, sample_rate: int) -> None:
        """刚播放出去的一段声音（16 位单声道 PCM）。"""
        with self.lock:
            self.audio_mouth.add(pcm, sample_rate, self.clock(), self.lip_delay)

    def world_state(self, snap: dict | None, layout: dict | None = None) -> None:
        """屏幕小世界的状态：她在做自己的事时看着别处，睡着时闭眼。小世界关着时传空的。
        整套房子（snap 里有 at）时也记下她在哪、往哪走，随身体动作一起发给 UE；layout = 房间范围和镜头（World.layout()）。"""
        with self.lock:
            snap = snap or {}
            self.world = {"phase": snap.get("phase", ""), "pose": snap.get("pose", "")}
            if layout is not None:
                self.layout = layout
            at = snap.get("at") or {}
            if not at.get("pos"):
                self.body_world = {}
                return
            mv = snap.get("move") or {}
            move = None
            if mv.get("path"):
                # 世界的时钟和这边不一样：记下还要走多久，换成这边的时钟
                left = max(0.0, float(mv.get("end", 0)) - float(snap.get("now", mv.get("end", 0))))
                move = {"path": mv["path"], "dur": max(0.1, float(mv["end"]) - float(mv["start"])),
                        "end": self.clock() + left, "then": mv.get("then", "")}
            self.body_world = {"spot": snap.get("spot", ""), "room": snap.get("room", ""), "pose": snap.get("pose", ""),
                               "base_pose": snap.get("base_pose", ""), "phase": snap.get("phase", ""), "look": snap.get("look", ""), "at": at, "move": move}

    def viewer(self, pos: tuple[float, float] | None) -> None:
        """摄像头看到的你在哪（-1…1；None = 没看到你）。"""
        with self.lock:
            self.viewer_pos = None if pos is None else (max(-1.0, min(1.0, pos[0])), max(-1.0, min(1.0, pos[1])))

    def greet(self, kind: str = "back") -> None:
        """看到你了（只是表情，说不说话是另一回事）：back 你离开后回来，抬头笑一下；first 你本来就在，轻轻笑一下。"""
        kind = kind if kind in GREET_FACES else "back"
        with self.lock:
            self.greet_kind = kind
            self.greet_seq += 1
            self.greet_until = self.clock() + GREET_TIMES[kind]

    def demo(self) -> None:
        """设置页的“试一下”：笑着说一句话（看 UE 里的她有没有动）。"""
        self.chat_done("你好，我是远黛。能看到我在说话吗？眨眼、笑、张嘴，都是从远黛这边发过去的。", "laugh")

    def status(self) -> dict:
        with self.lock:
            now = self.clock()
            return {"state": self._state(now), "gesture": self.gesture if now < self.gesture_until else "",
                    "in_call": self.in_call, "sees_you": self.viewer_pos is not None,
                    "greeting": now < self.greet_until}

    def body_message(self, src: str = "") -> dict:
        """发给 UE 里 yuandai_body.py 的一条（她现在的状态、配的动作和序号）。"""
        with self.lock:
            now = self.clock()
            return {"v": 1, "src": src, "state": self._state(now),
                    "gesture": self.gesture if now < self.gesture_until else "", "gesture_seq": self.gesture_seq,
                    "greet": self.greet_kind if now < self.greet_until else "", "greet_seq": self.greet_seq,
                    "in_call": self.in_call, **self._body_world(now)}

    def _body_world(self, now: float) -> dict:
        """整套房子里她在哪：{"world": {spot, room, pose, phase, look, at: {pos, face},
        move: {path, dur, left} 或 null}, "rooms": {房间: {rect, camera}}}。小世界关着 / 没有分房间时不带。"""
        if not self.body_world:
            return {}
        w = dict(self.body_world)
        mv = w.get("move")
        if mv:
            left = mv["end"] - now
            w["move"] = {"path": mv["path"], "dur": round(mv["dur"], 2), "left": round(left, 2),
                         "then": mv.get("then", "")} if left > 0 else None
            if left <= 0 and w.get("pose") == "walk":
                w["pose"] = mv.get("then", "")     # 走到了、世界的新状态还没来：先按到了以后要做的姿势
        return {"world": w, "rooms": self.layout}

    # ----- 每一帧
    def _state(self, now: float) -> str:
        if self.mode in ("thinking", "hearing"):
            return self.mode
        if self.mode == "speaking" or now < self.text_end:
            return "speaking"
        if self.in_call:
            return "listening"
        if self.world.get("phase") == "living":
            return "sleep" if self.world.get("pose") == "lie_sleep" else "away"
        return "idle"

    def _text_open(self, now: float) -> float:
        i = bisect_right(self._text_starts, now) - 1
        if i < 0 or now >= self.text_end:
            return 0.0
        t0, t1, strength, shape = self.text[i]
        if now >= t1:
            return 0.0
        self.shape = shape
        x = (now - t0) / (t1 - t0) / 0.7      # 前 70% 张开再合上，后 30% 闭着（声母、换气）
        return strength * math.sin(math.pi * x) ** 0.8 if x < 1.0 else 0.0

    def _mouth(self, now: float) -> dict[str, float]:
        open_, sib = self.audio_mouth.sample(now)
        if open_ <= 0 and now < self.text_end:
            open_ = self._text_open(now)
        elif open_ > 0:   # 真实声音：张开时（新的音节）换一种嘴型
            if open_ > 0.3 and not self._opened:
                self.shape = _pick_vowel(self.rng)
                self._opened = True
            elif open_ < 0.18:
                self._opened = False
        self.energy += (open_ - self.energy) * 0.08
        if open_ <= 0.01:
            return {}
        shape = SIBILANT if sib else self.shape
        out = {"JawOpen": JAW_MAX * open_ * shape.get("jaw", 1.0),
               "MouthLowerDownLeft": 0.25 * open_, "MouthLowerDownRight": 0.25 * open_,
               "MouthUpperUpLeft": 0.1 * open_, "MouthUpperUpRight": 0.1 * open_}
        for k, v in shape.items():
            if k != "jaw":
                out[k] = max(out.get(k, 0.0), v * open_)
        return out

    def _blink(self, now: float, state: str) -> float:
        if state == "sleep":
            return 0.0
        if now >= self.next_blink:
            self.blink_start = now
            lo, hi = {"speaking": (1.8, 4.5), "thinking": (3.0, 7.0)}.get(state, (2.2, 6.0))
            self.next_blink = now + (0.32 if self.rng.random() < 0.12 else self.rng.uniform(lo, hi))
        e = now - self.blink_start
        if e < 0.06:
            return e / 0.06
        if e < 0.10:
            return 1.0
        if e < 0.22:
            return 1.0 - (e - 0.10) / 0.12
        return 0.0

    def tick(self, now: float | None = None) -> list[float]:
        with self.lock:
            now = self.clock() if now is None else now
            dt = 1.0 / FPS if self.last is None else min(0.1, max(0.0, now - self.last))
            self.last = now
            state = self._state(now)
            tgt = [0.0] * len(CURVES)

            def put(d: dict[str, float]) -> None:
                for k, v in d.items():
                    i = IDX[k]
                    tgt[i] = max(tgt[i], v)

            put(EXPRESSIONS[state])
            greeting = now < self.greet_until and state in ("idle", "away") and self.viewer_pos is not None
            if greeting:
                put(GREET_FACES[self.greet_kind])
            gesture = self.gesture if now < self.gesture_until and state != "sleep" else ""
            if gesture:
                put(GESTURE_FACES.get(gesture, {}))
            mouth = self._mouth(now)
            put(mouth)
            open_ = mouth.get("JawOpen", 0.0) / JAW_MAX
            if open_ > 0.05:   # 说话时嘴唇要分开
                for k in ("MouthPressLeft", "MouthPressRight", "MouthClose"):
                    tgt[IDX[k]] *= 1.0 - min(1.0, open_ * 2)
            if state == "speaking":   # 说到重音时眉毛跟着动一点
                put({"BrowInnerUp": 0.12 * self.energy, "BrowOuterUpLeft": 0.1 * self.energy,
                     "BrowOuterUpRight": 0.1 * self.energy})

            # 视线
            gy, gp = GESTURE_GAZE.get(gesture) or GAZE[state]
            if state == "thinking":
                if now >= self.next_think:
                    self.think_side = -self.think_side
                    self.think_down = now - self.thinking_since > 4.0 and self.rng.random() < 0.4
                    self.next_think = now + self.rng.uniform(2.5, 4.0)
                gy, gp = (gy * self.think_side, -0.45) if self.think_down else (gy * self.think_side, gp)
            v = self.viewer_pos
            tracking = v is not None and (state in TRACK_STATES or greeting) and gesture not in GESTURE_GAZE
            if tracking:
                if greeting:
                    gy, gp = 0.0, 0.0
                gy -= VIEW_YAW * v[0]
                gp -= VIEW_PITCH * v[1]
            if now >= self.next_saccade:
                sigma = 0.15 if state in ("thinking", "away") and not tracking else (0.035 if tracking else 0.06)
                self.gaze_off = (self.rng.gauss(0, sigma), self.rng.gauss(0, sigma * 0.6))
                self.next_saccade = now + self.rng.uniform(0.6, 2.8)
            gy = max(-1.0, min(1.0, gy + self.gaze_off[0]))
            gp = max(-1.0, min(1.0, gp + self.gaze_off[1]))
            if gy > 0:
                tgt[IDX["EyeLookOutLeft"]] = tgt[IDX["EyeLookInRight"]] = gy
            else:
                tgt[IDX["EyeLookInLeft"]] = tgt[IDX["EyeLookOutRight"]] = -gy
            if gp > 0:
                tgt[IDX["EyeLookUpLeft"]] = tgt[IDX["EyeLookUpRight"]] = gp
            else:
                tgt[IDX["EyeLookDownLeft"]] = tgt[IDX["EyeLookDownRight"]] = -gp
            for side in ("Left", "Right"):
                tgt[IDX[side + "EyeYaw"]] = 0.5 * gy
                tgt[IDX[side + "EyePitch"]] = 0.4 * gp

            # 头：状态 + 动作 + 微动和呼吸 + 说话时随重音点一点
            hy, hp, hr = GESTURE_HEAD.get(gesture) or HEAD[state]
            if tracking:
                if greeting:
                    hy, hp, hr = 0.0, 0.0, 0.03
                hy -= VIEW_HEAD_YAW * v[0]
                hp -= VIEW_HEAD_PITCH * v[1]
            p = self.phase
            hy += 0.025 * math.sin(2 * math.pi * 0.13 * now + p[0]) + 0.012 * math.sin(2 * math.pi * 0.31 * now + p[1])
            hp += 0.015 * math.sin(2 * math.pi * 0.17 * now + p[2]) + 0.006 * math.sin(2 * math.pi * 0.25 * now)
            hr += 0.015 * math.sin(2 * math.pi * 0.11 * now + p[3])
            if state == "speaking":
                hp += 0.035 * self.energy
            m = self.head_motion
            tgt[IDX["HeadYaw"]], tgt[IDX["HeadPitch"]], tgt[IDX["HeadRoll"]] = hy * m, hp * m, hr * m

            # 平滑（嘴快、表情慢、头更慢）；眨眼不平滑
            for i, tau in enumerate(_TAUS):
                self.cur[i] += (tgt[i] - self.cur[i]) * (1.0 - math.exp(-dt / tau))
            blink = self._blink(now, state)
            vals = list(self.cur)      # 眨眼只加在输出上，不进平滑（不然眨完眼会慢慢才睁开）
            for i in _BLINK:
                vals[i] = max(vals[i], blink)
            out = [min(1.0, max(0.0, v)) for v in vals[:N_SHAPES]]
            out += [min(0.6, max(-0.6, v)) for v in vals[N_SHAPES:]]
            return out


# ---------------------------------------------------------------- 发送


class FaceSender:
    """后台线程：每秒 60 次把 FaceDriver 算出的脸发给 UE。"""

    def __init__(self, driver: FaceDriver, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 subject: str = DEFAULT_SUBJECT, fps: int = FPS, body_port: int | None = DEFAULT_BODY_PORT):
        self.driver = driver
        self.host, self.port, self.subject, self.fps = host, int(port), subject or DEFAULT_SUBJECT, fps
        self.body_port = int(body_port) if body_port else None      # None = 不发身体动作
        self.body: dict = {}                  # UE 那边最近回的情况
        self.body_at = 0.0
        self.device_id = "yuandai-" + uuid.uuid5(uuid.NAMESPACE_DNS, f"{host}:{port}:{subject}").hex[:12]
        self.sent = 0
        self.error = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if not self.running:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="yuandai-face", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def status(self) -> dict:
        fresh = self.body_at > 0 and time.monotonic() - self.body_at < BODY_FRESH
        return {"running": self.running, "sent": self.sent, "error": self.error,
                "target": f"{self.host}:{self.port}", "subject": self.subject,
                "body": {"port": self.body_port, "connected": fresh, **(self.body if fresh else {})}}

    def _body_io(self, sock: socket.socket, addr) -> None:
        """发一条身体动作；顺便收 UE 那边的回话（没有就算了）。出错不影响脸。"""
        try:
            sock.sendto(json.dumps(self.driver.body_message(self.device_id), ensure_ascii=False).encode("utf-8"), addr)
        except OSError:
            pass
        while True:
            try:
                data, _ = sock.recvfrom(8192)
            except OSError:          # 没有回话（Windows 上 UE 没在收时会报“连接被重置”，一样当没有）
                return
            try:
                m = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(m, dict) and m.get("type") == "ue_body":
                self.body = {k: m.get(k) for k in ("actor", "actor_name", "world", "motions", "folder", "played",
                                                   "slot", "error", "python", "skipped", "walk")}
                self.body_at = time.monotonic()

    def _run(self) -> None:
        try:
            addr = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_DGRAM)[0][4]
        except OSError as e:
            self.error = f"地址不对：{self.host}（{e}）"
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        body_sock, body_addr = None, None
        if self.body_port:
            body_addr = (addr[0], self.body_port)
            body_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            body_sock.setblocking(False)
        period = 1.0 / self.fps
        nxt = time.monotonic()
        n = 0
        try:
            while not self._stop.is_set():
                try:
                    vals = self.driver.tick()
                    sock.sendto(encode_packet(vals, self.subject, self.device_id, fps=self.fps), addr)
                    self.sent += 1
                    self.error = ""
                    if body_sock is not None and n % BODY_EVERY == 0:
                        self._body_io(body_sock, body_addr)
                    n += 1
                except OSError as e:   # 发不出去（网络问题）：记下原因，接着试
                    self.error = f"{type(e).__name__}: {e}"
                except Exception as e:  # noqa: BLE001 — 脸出错不能拖垮远黛
                    self.error = f"{type(e).__name__}: {e}"
                nxt += period
                wait = nxt - time.monotonic()
                if wait < -0.5:      # 电脑卡了一下：不追帧
                    nxt = time.monotonic()
                elif wait > 0:
                    self._stop.wait(wait)
        finally:
            sock.close()
            if body_sock is not None:
                body_sock.close()


# ---------------------------------------------------------------- 排查用的小工具


def _main(argv: list[str]) -> int:
    """python -m yuandai.face listen [端口]   看收到的包（先关掉 UE，端口不能同时被占用）
    python -m yuandai.face demo [地址] [端口]  不开远黛，直接给 UE 发 8 秒：笑着说一句话"""
    cmd = argv[0] if argv else ""
    if cmd == "listen":
        port = int(argv[1]) if len(argv) > 1 else DEFAULT_PORT
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("0.0.0.0", port))
        print(f"在 UDP {port} 上等 Live Link Face 的包（Ctrl+C 退出）…", flush=True)
        n = 0
        while True:
            data, src = s.recvfrom(4096)
            p = decode_packet(data)
            n += 1
            if p is None:
                print(f"{src}: 看不懂的包（{len(data)} 字节）", flush=True)
            elif n % 30 == 1:
                v = p["values"]
                print(f"{src} {p['subject']} 第 {n} 个：张嘴 {v['JawOpen']:.2f} 眨眼 {v['EyeBlinkLeft']:.2f} "
                      f"笑 {v['MouthSmileLeft']:.2f} 头 {v['HeadYaw']:+.2f}/{v['HeadPitch']:+.2f}", flush=True)
    if cmd == "demo":
        host = argv[1] if len(argv) > 1 else DEFAULT_HOST
        port = int(argv[2]) if len(argv) > 2 else DEFAULT_PORT
        d = FaceDriver()
        sender = FaceSender(d, host, port)
        sender.start()
        d.demo()
        print(f"正在给 {host}:{port} 发 8 秒（主体名 {DEFAULT_SUBJECT}）…", flush=True)
        time.sleep(8)
        sender.stop()
        print(f"发了 {sender.sent} 个包。" + (f" 出错：{sender.error}" if sender.error else ""), flush=True)
        return 0
    print(_main.__doc__, flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))

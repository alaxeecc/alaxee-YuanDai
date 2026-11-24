"""远黛的眼睛：用摄像头知道你在不在、坐在屏幕前的哪个位置（只在本机算，不存图、不上传）。

用来做两件事：
- 你在不在：坐下了她知道，走开了她不会对着空屋子说话；你每次离开再回来，她都知道（也知道离开了多久），
  UE5 里的她会抬头看你、笑一下，要不要跟你打招呼、怎么说由她自己决定。
- 看着你：UE5 里她的视线和头跟着你在屏幕前的位置转。

怎么看：每秒几帧，缩小到 320×240，用 YuNet（OpenCV 自带的人脸检测，模型 230 KB，见 assets/）找脸，
只留下几个数：有没有脸、脸在画面里的位置和大小、是不是正对着屏幕。画面本身不保存，只在内存里留最后一帧，
设置页点“看看画面”时才给你看（排查摄像头用）。

画面从哪来：
- 普通摄像头（OpenCV）；
- Windows Hello 的红外摄像头（Windows 自带的接口 MediaFrameReader，只在 Windows 上；自带补光，关灯也看得见。
  补光灯是一帧亮一帧暗地闪的，暗的那一帧丢掉）；
- 自动：平时用普通摄像头，画面太暗（关灯了）就换红外，之后每两分钟看一眼普通摄像头亮了没有。
"""
from __future__ import annotations

import math
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parent / "assets" / "yunet_s_640_640.onnx"
WIDTH, HEIGHT = 320, 240
FPS_ACTIVE = 8.0          # 你在的时候每秒看几次（视线要跟得上）
FPS_IDLE = 2.0            # 没人的时候
ARRIVE_FRAMES = 2         # 连着几帧看到脸才算你来了（免得一闪而过的误判）
AWAY_AFTER = 20.0         # 多少秒看不到脸算你走了（低头看手机、转身拿东西时脸会暂时找不到）
DARK = 35.0               # 普通摄像头的画面平均亮度低于这个（0–255）算太暗
DARK_FOR = 5.0            # 暗了多少秒换红外
RECHECK_RGB = 120.0       # 用红外时每隔多久看一眼普通摄像头亮了没有


@dataclass
class Face:
    x: float          # 脸中心在画面里的位置：-1 最左 … 1 最右（摄像头拍到的原样画面，没有镜像）
    y: float          # -1 最上 … 1 最下
    size: float       # 脸宽占画面宽度的比例（近大远小）
    score: float
    looking: bool     # 是不是大致正对着屏幕（看鼻尖相对两眼的位置）
    box: tuple[int, int, int, int] = (0, 0, 0, 0)


def _has_module(name: str) -> bool:
    """有没有这个模块（尽量不导入）。带点的名字（a.b.c）在 a 没装时 find_spec 会直接报错，这里当作“没有”。"""
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def installed() -> dict:
    """摄像头组件装好了没有（只查找，不导入）。"""
    missing = [p for p, m in {"opencv-python-headless": "cv2", "numpy": "numpy"}.items() if not _has_module(m)]
    if sys.platform == "win32" and not _has_module("winrt.windows.media.capture.frames"):
        missing.append("winrt（红外摄像头、Windows Hello）")
    return {"installed": not [m for m in missing if not m.startswith("winrt")], "missing": missing}


# ---------------------------------------------------------------- 找脸


def _quiet(cv2) -> None:
    """OpenCV 只打印错误（不然每次打开都有几条无关的警告）。"""
    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    except AttributeError:
        if hasattr(cv2, "setLogLevel"):
            cv2.setLogLevel(2)


class Detector:
    def __init__(self, model: Path = MODEL_PATH, threshold: float = 0.6):
        import cv2
        _quiet(cv2)
        self.cv2 = cv2
        self.net = cv2.FaceDetectorYN.create(str(model), "", (WIDTH, HEIGHT), threshold, 0.3, 50)

    def detect(self, frame) -> list[Face]:
        """frame：BGR 或灰度（红外）的 numpy 图像，任意大小。返回找到的脸，最大的（离屏幕最近的）在前。"""
        cv2 = self.cv2
        if frame.ndim == 2:
            frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        img = cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
        self.net.setInputSize((WIDTH, HEIGHT))
        _, rows = self.net.detect(img)
        faces = []
        for r in ([] if rows is None else rows):
            x, y, w, h = (float(v) for v in r[:4])
            rex, rey, lex, ley, nx, ny = (float(v) for v in r[4:10])   # 右眼、左眼、鼻尖（画面里的）
            eye_d = math.hypot(lex - rex, ley - rey) or 1.0
            off = (nx - (rex + lex) / 2) / eye_d        # 鼻尖偏离两眼中间多少（侧脸时变大）
            faces.append(Face(x=(x + w / 2) / WIDTH * 2 - 1, y=(y + h / 2) / HEIGHT * 2 - 1, size=w / WIDTH,
                              score=float(r[14]), looking=abs(off) < 0.28,
                              box=(int(x), int(y), int(w), int(h))))
        faces.sort(key=lambda f: -f.size)
        return faces


# ---------------------------------------------------------------- 你在不在、在哪


@dataclass
class Presence:
    present: bool = False
    since: float | None = None       # 这次来了多久（time.time()）
    last_seen: float | None = None
    away_for: float = 0.0            # 这次来之前离开了多久（秒）
    viewer: tuple[float, float] | None = None   # 平滑后的位置
    looking: bool = False
    events: list = field(default_factory=list)


class PresenceTracker:
    """把每一帧“有没有脸”变成“你来了 / 你走了 / 你在哪”。不碰摄像头，方便测试。"""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.state = Presence()
        self.streak = 0
        self.left_at: float | None = None

    def feed(self, faces: list[Face], now: float | None = None) -> list[tuple[str, float]]:
        """返回这一帧发生的事：("arrived", 离开了多少秒) / ("left", 在了多少秒)。"""
        now = self.clock() if now is None else now
        s, events = self.state, []
        if faces:
            f = max(faces, key=lambda x: x.size)     # 好几张脸时跟离屏幕最近（最大）的那张
            self.streak += 1
            s.last_seen = now
            s.looking = f.looking
            if s.viewer is None:
                s.viewer = (f.x, f.y)
            else:
                k = 0.35
                s.viewer = (s.viewer[0] + (f.x - s.viewer[0]) * k, s.viewer[1] + (f.y - s.viewer[1]) * k)
            if not s.present and self.streak >= ARRIVE_FRAMES:
                s.present, s.since = True, now
                s.away_for = (now - self.left_at) if self.left_at is not None else 0.0
                events.append(("arrived", s.away_for))
        else:
            self.streak = 0
            s.looking = False
            if s.present and (s.last_seen is None or now - s.last_seen >= AWAY_AFTER):
                stayed = now - (s.since or now)
                s.present, s.since, s.viewer = False, None, None
                self.left_at = s.last_seen or now
                events.append(("left", stayed))
        return events

    def lost(self) -> None:
        """摄像头断了：不知道你在不在，按“不在”处理（不会因为看不见就一直以为你在）。"""
        if self.state.present:
            self.left_at = self.clock()
        self.state = Presence()
        self.streak = 0


# ---------------------------------------------------------------- 画面从哪来


class OpenCVSource:
    kind = "rgb"

    def __init__(self, index: int = 0):
        import cv2
        _quiet(cv2)
        self.cv2 = cv2
        self.index = index
        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY   # Windows 上 DirectShow 打开得快
        self.cap = cv2.VideoCapture(index, api)
        if not self.cap.isOpened():
            self.cap.release()
            raise OSError(f"打不开摄像头 {index}（没有这个摄像头，或者被别的程序占着）")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    def read(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            raise OSError("摄像头没有画面了（被拔掉，或者被别的程序占用）")
        return frame

    def close(self) -> None:
        self.cap.release()


class WinIRSource:
    """Windows Hello 的红外摄像头。只能用 Windows 自带的 MediaFrameReader 读（OpenCV、浏览器都拿不到红外画面）。

    **未在真机上验证**（开发环境没有 Windows）：不同电脑的红外摄像头格式不一样，读不了的话状态里会写原因。"""
    kind = "ir"

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("红外摄像头只在 Windows 上能用")
        try:
            import asyncio

            from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
            from winrt.windows.media.capture import (MediaCapture, MediaCaptureInitializationSettings,
                                                     MediaCaptureMemoryPreference, MediaCaptureSharingMode,
                                                     StreamingCaptureMode)
            from winrt.windows.media.capture.frames import MediaFrameSourceGroup, MediaFrameSourceKind
        except ImportError as e:
            raise OSError("缺少读红外摄像头的组件（winrt），请在设置里点“安装摄像头组件”") from e
        import numpy as np
        self.np, self.SoftwareBitmap, self.Gray8 = np, SoftwareBitmap, BitmapPixelFormat.GRAY8
        self.loop = asyncio.new_event_loop()
        run = self.loop.run_until_complete
        group = info = None
        for g in run(MediaFrameSourceGroup.find_all_async()):
            for i in g.source_infos:
                if i.source_kind == MediaFrameSourceKind.INFRARED:
                    group, info = g, i
                    break
            if group:
                break
        if group is None:
            self.loop.close()
            raise OSError("这台电脑上没找到红外摄像头")
        self.name = group.display_name
        last = None
        # 先用“只读共享”（不和 Windows Hello 抢摄像头），不行再独占
        for mode in (MediaCaptureSharingMode.SHARED_READ_ONLY, MediaCaptureSharingMode.EXCLUSIVE_CONTROL):
            try:
                st = MediaCaptureInitializationSettings()
                st.source_group = group
                st.sharing_mode = mode
                st.memory_preference = MediaCaptureMemoryPreference.CPU
                st.streaming_capture_mode = StreamingCaptureMode.VIDEO
                self.mc = MediaCapture()
                run(self.mc.initialize_async(st))
                self.reader = run(self.mc.create_frame_reader_async(self.mc.frame_sources[info.id]))
                run(self.reader.start_async())
                break
            except Exception as e:  # noqa: BLE001
                last = e
                self.reader = None
        if self.reader is None:
            self.loop.close()
            raise OSError(f"打不开红外摄像头：{type(last).__name__}: {last}")
        self.peak = 0.0

    def read(self):
        np = self.np
        for _ in range(40):
            ref = self.reader.try_acquire_latest_frame()
            vmf = ref.video_media_frame if ref is not None else None
            bmp = vmf.software_bitmap if vmf is not None else None
            if bmp is None:
                time.sleep(0.02)
                continue
            if bmp.bitmap_pixel_format != self.Gray8:
                bmp = self.SoftwareBitmap.convert(bmp, self.Gray8)
            w, h = bmp.pixel_width, bmp.pixel_height
            buf = bytearray(w * h)          # 任何可写的缓冲区都行（winrt.system.WriteableBuffer）
            bmp.copy_to_buffer(buf)
            img = np.frombuffer(buf, dtype=np.uint8)[: w * h].reshape(h, w).copy()
            m = float(img.mean())
            self.peak = max(m, self.peak * 0.98)
            if m < 0.55 * self.peak:     # 补光灯没亮的那一帧：太暗，丢掉
                time.sleep(0.02)
                continue
            return img
        raise OSError("红外摄像头没有画面")

    def close(self) -> None:
        try:
            self.loop.run_until_complete(self.reader.stop_async())
            self.mc.close()
        except Exception:  # noqa: BLE001
            pass
        self.loop.close()


def brightness(frame) -> float:
    return float(frame.mean())


# ---------------------------------------------------------------- 一直看着的线程


class CameraWatcher:
    """开一个线程：读画面 → 找脸 → 更新你在不在 → 通知远黛（on_event、on_viewer）。

    source：auto / rgb / ir；index：普通摄像头的编号（0 是第一个）；mirror：左右反过来。"""

    def __init__(self, source: str = "auto", index: int = 0, mirror: bool = False,
                 on_event=None, on_viewer=None, open_rgb=None, open_ir=None, detector=None,
                 clock=time.time, sleep=None):
        self.source, self.index, self.mirror = source, index, mirror
        self.on_event = on_event or (lambda kind, secs: None)
        self.on_viewer = on_viewer or (lambda v: None)
        self.open_rgb = open_rgb or (lambda: OpenCVSource(self.index))
        self.open_ir = open_ir or WinIRSource
        self.detector = detector
        self.clock = clock
        self.tracker = PresenceTracker(clock)
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._sleep = sleep or self._stop.wait
        self.thread: threading.Thread | None = None
        self.cur = None                       # 正在用的画面来源
        self.error = ""
        self.ir_error = ""
        self.last_frame = None
        self.last_faces: list[Face] = []
        self.frames = 0
        self.fps_log: deque[float] = deque(maxlen=20)
        self.dark_since: float | None = None
        self.next_rgb_check = 0.0
        self.mean = 0.0

    # ----- 开关
    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self.thread = threading.Thread(target=self._run, name="yuandai-camera", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self.thread is not None:
            self.thread.join(timeout=3)
        self.thread = None
        self._close()

    def presence(self) -> Presence | None:
        """摄像头正常工作时返回你在不在；没开、出错时返回 None（远黛退回按网页判断）。"""
        with self.lock:
            if not self.running or self.cur is None or self.error or self.frames == 0:
                return None
            return replace(self.tracker.state, events=[])

    def status(self) -> dict:
        with self.lock:
            p = self.tracker.state
            t = list(self.fps_log)
            fps = (len(t) - 1) / (t[-1] - t[0]) if len(t) > 1 and t[-1] > t[0] else 0.0
            return {"running": self.running, "source": self.cur.kind if self.cur else "", "error": self.error,
                    "ir_error": self.ir_error, "frames": self.frames, "fps": round(fps, 1),
                    "brightness": round(self.mean), "face": bool(self.last_faces), "present": p.present,
                    "present_since": p.since, "looking": p.looking,
                    "viewer": [round(v, 2) for v in p.viewer] if p.viewer else None}

    def snapshot_jpeg(self) -> bytes | None:
        """最后一帧画面（框出找到的脸），给设置页排查用。只在内存里，不保存。"""
        with self.lock:
            frame, faces = self.last_frame, list(self.last_faces)
        if frame is None:
            return None
        import cv2
        img = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR) if frame.ndim == 2 else frame.copy()
        img = cv2.resize(img, (WIDTH, HEIGHT))
        if self.mirror:
            img = cv2.flip(img, 1)
        for f in faces:
            x, y, w, h = f.box
            if self.mirror:
                x = WIDTH - x - w
            cv2.rectangle(img, (x, y), (x + w, y + h), (80, 200, 120) if f.looking else (0, 170, 255), 2)
        ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        return data.tobytes() if ok else None

    # ----- 线程
    def _close(self) -> None:
        if self.cur is not None:
            try:
                self.cur.close()
            except Exception:  # noqa: BLE001
                pass
            self.cur = None

    def _open(self, kind: str) -> None:
        self._close()
        self.cur = self.open_ir() if kind == "ir" else self.open_rgb()
        self.dark_since = None

    def _first(self) -> None:
        if self.source == "ir":
            self._open("ir")
            return
        try:
            self._open("rgb")
        except OSError as e:
            if self.source == "rgb":
                raise
            try:
                self._open("ir")       # 自动：没有普通摄像头就用红外
            except OSError as e2:
                raise OSError(f"{e}；也没有能用的红外摄像头（{e2}）") from e2

    def _run(self) -> None:
        try:
            if self.detector is None:
                self.detector = Detector()
            self._first()
        except Exception as e:  # noqa: BLE001 — 打不开：状态里写原因，远黛照常（按网页判断你在不在）
            with self.lock:
                if isinstance(e, ImportError):
                    self.error = "还没装摄像头组件：在“设置 → 摄像头与 Windows Hello”里点“安装摄像头组件”"
                else:
                    self.error = str(e) if isinstance(e, OSError) else f"{type(e).__name__}: {e}"
            self._close()
            return
        fails = 0
        while not self._stop.is_set():
            t0 = self.clock()
            try:
                frame = self.cur.read()
                fails = 0
            except Exception as e:  # noqa: BLE001
                fails += 1
                if fails >= 3:
                    with self.lock:
                        self.error = str(e)
                        self.tracker.lost()
                    self.on_viewer(None)
                    self._close()
                    return
                self._sleep(0.5)
                continue
            try:
                faces = self.detector.detect(frame)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.error = f"找脸出错：{type(e).__name__}: {e}"
                self._close()
                return
            if self.mirror:
                for f in faces:
                    f.x = -f.x
            now = self.clock()
            with self.lock:
                self.last_frame, self.last_faces = frame, faces
                self.frames += 1
                self.fps_log.append(now)
                self.mean = brightness(frame)
                events = self.tracker.feed(faces, now)
                viewer = self.tracker.state.viewer
                present = self.tracker.state.present
            for kind, secs in events:
                self.on_event(kind, secs)
            self.on_viewer(viewer if present else None)
            self._maybe_switch(now)
            period = 1.0 / (FPS_ACTIVE if present or faces else FPS_IDLE)
            self._sleep(max(0.0, period - (self.clock() - t0)))

    def _maybe_switch(self, now: float) -> None:
        """自动模式：太暗了换红外；用红外时隔一阵看一眼普通摄像头亮了没有。"""
        if self.source != "auto" or self.cur is None:
            return
        if self.cur.kind == "rgb":
            if self.mean < DARK:
                self.dark_since = self.dark_since or now
                if now - self.dark_since >= DARK_FOR and not self.ir_error:
                    try:
                        self._open("ir")
                        self.next_rgb_check = now + RECHECK_RGB
                    except Exception as e:  # noqa: BLE001 — 没有红外：继续用普通摄像头
                        self.ir_error = str(e)
                        self._open("rgb")
            else:
                self.dark_since = None
        elif now >= self.next_rgb_check:
            self.next_rgb_check = now + RECHECK_RGB
            try:
                rgb = self.open_rgb()
            except Exception:  # noqa: BLE001
                return
            try:
                frames = [rgb.read() for _ in range(3)]    # 刚打开的几帧可能偏暗，取最后一帧
                bright = brightness(frames[-1]) >= DARK + 10
            except Exception:  # noqa: BLE001
                bright = False
            if bright:
                self._close()
                self.cur, self.dark_since = rgb, None
            else:
                rgb.close()


# ---------------------------------------------------------------- 排查用的小工具


def _main(argv: list[str]) -> int:
    """python -m yuandai.camera list              看看有哪些摄像头
    python -m yuandai.camera watch [rgb|ir|auto] [编号]   每秒打印一次看到了什么（Ctrl+C 退出）"""
    cmd = argv[0] if argv else ""
    if cmd == "list":
        for i in range(5):
            try:
                s = OpenCVSource(i)
                f = s.read()
                print(f"普通摄像头 {i}：能用，画面 {f.shape[1]}×{f.shape[0]}，亮度 {brightness(f):.0f}", flush=True)
                s.close()
            except Exception as e:  # noqa: BLE001
                print(f"普通摄像头 {i}：{e}", flush=True)
        try:
            s = WinIRSource()
            f = s.read()
            print(f"红外摄像头（{s.name}）：能用，画面 {f.shape[1]}×{f.shape[0]}", flush=True)
            s.close()
        except Exception as e:  # noqa: BLE001
            print(f"红外摄像头：{e}", flush=True)
        return 0
    if cmd == "watch":
        src = argv[1] if len(argv) > 1 else "auto"
        idx = int(argv[2]) if len(argv) > 2 else 0
        w = CameraWatcher(src, idx, on_event=lambda k, s: print(
            {"arrived": f"→ 你来了（离开了 {s:.0f} 秒）", "left": f"→ 你走了（在了 {s:.0f} 秒）"}[k], flush=True))
        w.start()
        try:
            while w.running:
                time.sleep(1)
                st = w.status()
                print(f"{st['source'] or '-'} {st['fps']} 帧/秒 亮度 {st['brightness']} "
                      f"{'有脸' if st['face'] else '没脸'} {'在' if st['present'] else '不在'} "
                      f"{'看着屏幕' if st['looking'] else ''} 位置 {st['viewer']}", flush=True)
            print("停了：" + (w.status()["error"] or "?"), flush=True)
        except KeyboardInterrupt:
            pass
        w.stop()
        return 0
    print(_main.__doc__, flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))

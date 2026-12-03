"""叫她的时候不用等（12-03 他说：喊了“云宝”以后不能还要等模型加载，要无感）。

两种：
- 随时待命（warm，默认）：远黛一开就把本机识别（SenseVoice，约几百 MB 内存）加载好，一直留着；本机朗读的
  引擎本来就一直开着（local_tts.tick）。喊名字、按快捷键、点“语音”，接起来就能听、能说。
- 释放内存（free）：一段时间（FREE_AFTER）没用语音（打电话、喊名字、语音条），就把识别模型卸掉、本机朗读的
  引擎关掉，内存和显存还给别的程序。下次叫她时马上在后台重新加载——头一两句会慢一点（朗读没开好时先用
  备用声音，和以前一样）。

听名字的小模型（wake.py，约 5 MB）不卸：喊名字开着时它要一直听。
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

READY_MODES = (
    {"id": "warm", "name": "随时待命",
     "hint": "识别和朗读的模型一直在内存里：叫她马上就接，不用等加载（多占几百 MB 内存，本机朗读另占显存）"},
    {"id": "free", "name": "释放内存",
     "hint": "十分钟没用语音就把模型卸掉，内存和显存让给别的程序；下次叫她要先加载，头一两句会慢一点"},
)
READY_IDS = tuple(m["id"] for m in READY_MODES)
DEFAULT_READY = "warm"
FREE_AFTER = 600.0          # 释放内存：多久没用语音就卸


class VoiceReady:
    """brain_loop 每隔几秒调一次 tick()；喊名字、接电话、录语音条时调 use()。"""

    def __init__(self, clock: Callable[[], float] = time.monotonic, background: bool = True):
        self.clock = clock
        self.background = background
        self.last_use = clock()             # 刚打开远黛算用过：释放模式下也先留十分钟
        self.loading = False
        self.warmed_at = 0.0                # 上次加载好用了多久（秒），开发者在云端看值不值得一直留着
        self.released = 0                   # 卸过几次（测试、排查用）
        self._lock = threading.Lock()

    def use(self) -> None:
        self.last_use = self.clock()

    def idle(self) -> float:
        return self.clock() - self.last_use

    def keep(self, mode: str) -> bool:
        """模型该不该在内存里：随时待命一直留；释放内存只在最近用过时留。"""
        return mode != "free" or self.idle() < FREE_AFTER

    def tick(self, mode: str, stt_local: bool, data_dir: Path, factory=None) -> str:
        """返回这次做了什么："load" / "release" / ""（测试用）。"""
        from . import local_stt
        if not stt_local or not local_stt.available() or not local_stt.ready(data_dir):
            return ""
        loaded = local_stt.loaded(data_dir)
        if self.keep(mode):
            if not loaded:
                self.warm(data_dir, factory)
                return "load"
            return ""
        if loaded and not self.loading:
            local_stt.release(data_dir)
            self.released += 1
            return "release"
        return ""

    def warm(self, data_dir: Path, factory=None) -> None:
        """在后台把本机识别加载好（已经在加载 / 已经好了就不做）。"""
        with self._lock:
            if self.loading:
                return
            self.loading = True

        def run() -> None:
            from . import local_stt
            t0 = time.monotonic()
            try:
                if not local_stt.loaded(data_dir):
                    local_stt.recognizer(data_dir, factory)
                    self.warmed_at = round(time.monotonic() - t0, 2)
            except Exception:  # noqa: BLE001 — 真识别时还会再试、再报错（LocalSTT._warm）
                pass
            finally:
                self.loading = False

        if self.background:
            threading.Thread(target=run, daemon=True, name="voice-ready").start()
        else:
            run()

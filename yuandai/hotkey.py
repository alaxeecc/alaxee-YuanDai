"""全局快捷键（12-03 启动方式之一）：按 Ctrl+Alt+空格 叫她接电话，再按一次挂断——远黛的窗口收起来、在别的程序里也行。

Windows 的 RegisterHotKey：在一个自己的线程里注册、收消息（WM_HOTKEY 发给注册它的线程）。
别的系统、或者这个组合键被别的程序占了：start() 返回 False 和原因，页面上照样能按空格 / 点“语音”。
"""
from __future__ import annotations

import sys
import threading
from collections.abc import Callable

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
VK_SPACE = 0x20
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
HOTKEY_ID = 0x5944          # "YD"
TEXT = "Ctrl+Alt+空格"


class GlobalHotkey:
    def __init__(self, on_press: Callable[[], None], user32=None, kernel32=None):
        self.on_press = on_press
        self._user32 = user32
        self._kernel32 = kernel32
        self._thread: threading.Thread | None = None
        self._tid = 0
        self.on = False
        self.why = ""

    def _api(self):
        if self._user32 is None:
            if sys.platform != "win32":
                raise OSError("只有 Windows 版能用全局快捷键")
            import ctypes
            self._user32, self._kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        return self._user32, self._kernel32

    def start(self, timeout: float = 3.0) -> tuple[bool, str]:
        if self.on:
            return True, ""
        try:
            self._api()
        except Exception as e:  # noqa: BLE001
            self.why = str(e)
            return False, self.why
        ready = threading.Event()
        self.why = ""
        self._thread = threading.Thread(target=self._run, args=(ready,), daemon=True, name="hotkey")
        self._thread.start()
        ready.wait(timeout)
        return self.on, self.why

    def _run(self, ready: threading.Event) -> None:
        user32, kernel32 = self._user32, self._kernel32
        try:
            self._tid = int(kernel32.GetCurrentThreadId())
            if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE):
                self.why = f"{TEXT} 被别的程序占用了"
                return
            self.on = True
        finally:
            ready.set()
        try:
            msg = _msg()
            while user32.GetMessageW(msg.ref, None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wparam == HOTKEY_ID:
                    try:
                        self.on_press()
                    except Exception:  # noqa: BLE001 — 按一下没反应也不能让这个线程退出
                        pass
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.on = False

    def stop(self) -> None:
        if self._thread is not None and self._tid:
            try:
                self._user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            except Exception:  # noqa: BLE001
                pass
            self._thread.join(timeout=2)
        self._thread, self._tid, self.on = None, 0, False


class _msg:
    """MSG 结构（只用到 message 和 wParam）。测试里换成假的 user32 时，GetMessageW 直接往这里写。"""

    def __init__(self):
        try:
            import ctypes
            from ctypes import wintypes

            class MSG(ctypes.Structure):
                _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM),
                            ("lParam", wintypes.LPARAM), ("time", wintypes.DWORD), ("pt", wintypes.POINT)]
            self._m = MSG()
            self.ref = ctypes.byref(self._m)
        except Exception:  # noqa: BLE001
            self._m, self.ref = None, self

    @property
    def message(self) -> int:
        return int(self._m.message) if self._m is not None else int(getattr(self, "_message", 0))

    @property
    def wparam(self) -> int:
        return int(self._m.wParam) if self._m is not None else int(getattr(self, "_wparam", 0))

"""远黛窗口不要标题栏（12-03 他说：上面那条标签栏要隐藏，“改成类似的颜色也不行”）。

做法：窗口还是普通的可调大小窗口（Windows 的贴边分屏、拖边改大小、阴影、圆角都照旧），
只是接管 WM_NCCALCSIZE，把顶上那条标题栏也算进页面里——页面一直铺到窗口最上沿。
没有了标题栏以后：
- 拖动窗口：页面顶上空白的地方按住拖（网页告诉这里 → 这里替它发一个“按住了标题栏”的消息，
  所以贴边分屏、拖到顶上最大化都和原来一样）；双击最大化 / 还原；
- 最小化、最大化、关闭三个按钮画在页面的右上角（网页里，和远黛的界面一个样式）；
- 顶上这条边改大小：页面最上面几个像素同样替它发“按住了上边框”的消息。

只在 Windows + 远黛自己的窗口（pywebview）里用；哪一步不成功就保留原来的标题栏，照常能用。
"""
from __future__ import annotations

import sys
from typing import Any, Callable

WM_NCCALCSIZE = 0x0083
WM_SETCURSOR = 0x0020
MAX_GAP = 1          # 最大化时下沿让出的像素（见 WM_NCCALCSIZE 里的说明）
HTCLIENT = 1
IDC_ARROW = 32512
WM_NCLBUTTONDOWN = 0x00A1
HT = {"caption": 2, "left": 10, "right": 11, "top": 12, "topleft": 13, "topright": 14,
      "bottom": 15, "bottomleft": 16, "bottomright": 17}
SWP_FRAMECHANGED = 0x0020
SWP_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | SWP_FRAMECHANGED     # 不挪、不改大小、不换层次、不抢焦点，只重算边框
SM_CYSIZEFRAME, SM_CXPADDEDBORDER = 33, 92
SUBCLASS_ID = 0x59440001


def point_lparam(x: int, y: int) -> int:
    """WM_NCLBUTTONDOWN 的坐标：低 16 位 x、高 16 位 y（多屏时可以是负数）。"""
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


VK_LBUTTON, VK_RBUTTON, SM_SWAPBUTTON = 0x01, 0x02, 23


def button_down(user32: Any) -> bool:
    """主键（左键；左右手互换时是右键）现在是不是按着。"""
    vk = VK_RBUTTON if user32.GetSystemMetrics(SM_SWAPBUTTON) else VK_LBUTTON
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def cursor_probe(hwnd: int) -> dict:
    """系统里的光标现在什么样：显示着没有（CURSOR_SHOWING）、是不是空光标、指着哪个窗口（是不是远黛的窗口 / 里面的页面）、远黛是不是在前台、最大化没有。
    只用来记日志查问题（12-03：最大化后鼠标看不见），出错就返回 error。"""
    if sys.platform != "win32":
        return {}
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32

        class CURSORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hCursor", ctypes.c_void_p), ("pt", wintypes.POINT)]
        ci = CURSORINFO()
        ci.cbSize = ctypes.sizeof(CURSORINFO)
        user32.GetCursorInfo(ctypes.byref(ci))
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        under = user32.WindowFromPoint(ci.pt)
        name = ctypes.create_unicode_buffer(80)
        if under:
            user32.GetClassNameW(under, name, 80)
        rc = wintypes.RECT()
        user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(rc))
        state = ctypes.c_int(0)
        try:                       # Windows 觉得现在是不是有全屏程序：2 = 忙（全屏）、3 = D3D 全屏、5 = 正常……
            ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        except Exception:  # noqa: BLE001
            pass
        user32.LoadCursorW.restype = ctypes.c_void_p
        user32.LoadCursorW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        arrow = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        return {"showing": bool(ci.flags & 1), "suppressed": bool(ci.flags & 2), "null": not ci.hCursor,
                "arrow": bool(ci.hCursor) and int(ci.hCursor) == int(arrow or 0), "notify": state.value, "gap": MAX_GAP,
                "pt": [ci.pt.x, ci.pt.y], "under": name.value, "ours": bool(under) and (int(under) == hwnd or bool(user32.IsChild(wintypes.HWND(hwnd), under))),
                "front": int(user32.GetForegroundWindow() or 0) == hwnd, "max": bool(user32.IsZoomed(wintypes.HWND(hwnd))),
                "client": [rc.right - rc.left, rc.bottom - rc.top]}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}


class Frame:
    """一个窗口的“没有标题栏”。install() 要在窗口自己的线程里调（pywebview 的 before_show 事件就在那个线程）。"""

    def __init__(self, hwnd: int):
        self.hwnd = int(hwnd)
        self.installed = False
        self._proc = None            # ctypes 回调：必须一直留着引用，不然被回收后 Windows 一调就崩

    # -- 窗口线程
    def install(self) -> bool:
        if sys.platform != "win32" or self.installed:
            return self.installed
        try:
            import ctypes
            from ctypes import wintypes
            user32, comctl32 = ctypes.windll.user32, ctypes.windll.comctl32
            LRESULT = ctypes.c_ssize_t
            WPARAM, LPARAM = ctypes.c_size_t, ctypes.c_ssize_t
            PROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM, ctypes.c_size_t, ctypes.c_size_t)
            comctl32.SetWindowSubclass.argtypes = [wintypes.HWND, PROC, ctypes.c_size_t, ctypes.c_size_t]
            comctl32.SetWindowSubclass.restype = wintypes.BOOL
            comctl32.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
            comctl32.DefSubclassProc.restype = LRESULT
            user32.IsZoomed.argtypes = [wintypes.HWND]

            class NCCALCSIZE_PARAMS(ctypes.Structure):
                _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]

            inset = self._max_inset
            user32.LoadCursorW.restype = ctypes.c_void_p
            user32.LoadCursorW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            user32.SetCursor.argtypes = [ctypes.c_void_p]
            arrow = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))

            def proc(hwnd, msg, wp, lp, _uid, _ref):
                if msg == WM_NCCALCSIZE and wp:
                    try:
                        p = ctypes.cast(lp, ctypes.POINTER(NCCALCSIZE_PARAMS)).contents
                        top = p.rgrc[0].top
                        r = comctl32.DefSubclassProc(hwnd, msg, wp, lp)   # 左、右、下的边框照系统算（拖边改大小）
                        # 最大化的窗口会比屏幕大一圈边框：顶上留出这一圈，不然页面最上面一条被切掉
                        zoomed = user32.IsZoomed(hwnd)
                        p.rgrc[0].top = top + (inset() if zoomed else 0)
                        # 最大化时页面正好铺满整块屏幕：Windows / 显卡驱动会当它是全屏游戏，走“直接翻转 / 叠加层”，
                        # 有的驱动（AMD 常见）这时候不画鼠标——12-03 他说最大化后鼠标在界面上完全看不见，云端记录里光标却是“显示着”、
                        # 页面也一直收到鼠标移动。下沿让出 1 像素，就不算全屏了（有标题栏时页面本来就不铺满，所以以前没这个问题）
                        if zoomed:
                            p.rgrc[0].bottom -= MAX_GAP
                        return r
                    except Exception:  # noqa: BLE001 — 回调里不能抛错
                        pass
                # 光标停在窗口自己身上（不是页面那个子窗口；最大化 / 改大小的一瞬间页面还没铺满时会这样）：给个普通箭头，
                # 不让它落成“没有光标”（12-03 他说最大化以后鼠标在界面上看不见）
                if msg == WM_SETCURSOR and wp == hwnd and (lp & 0xFFFF) == HTCLIENT:
                    try:
                        user32.SetCursor(arrow)
                        return 1
                    except Exception:  # noqa: BLE001
                        pass
                return comctl32.DefSubclassProc(hwnd, msg, wp, lp)

            self._proc = PROC(proc)
            if not comctl32.SetWindowSubclass(self.hwnd, self._proc, SUBCLASS_ID, 0):
                self._proc = None
                return False
            user32.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_FLAGS)
            self.installed = True
        except Exception as e:  # noqa: BLE001
            print(f"窗口的标题栏没能藏起来（照常能用）：{type(e).__name__}: {e}", flush=True)
            self.installed = False
        return self.installed

    def refresh(self) -> bool:
        """窗口重新显示或恢复后，重新计算客户区，让已安装的无标题栏样式继续生效。"""
        if sys.platform != "win32" or not self.installed:
            return False
        try:
            import ctypes
            ctypes.windll.user32.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_FLAGS)
            return True
        except Exception:  # noqa: BLE001
            return False

    def _max_inset(self) -> int:
        import ctypes
        user32 = ctypes.windll.user32
        try:
            dpi = user32.GetDpiForWindow(self.hwnd) or 96
            return user32.GetSystemMetricsForDpi(SM_CYSIZEFRAME, dpi) + user32.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi)
        except Exception:  # noqa: BLE001 — 老系统
            return user32.GetSystemMetrics(SM_CYSIZEFRAME) + user32.GetSystemMetrics(SM_CXPADDEDBORDER)

    def press(self, edge: str = "caption") -> bool:
        """“按住了标题栏 / 上边框”：之后的拖动由 Windows 自己做（贴边分屏、拖到顶上最大化都照旧）。窗口线程里调。"""
        ht = HT.get(edge)
        if ht is None or sys.platform != "win32":
            return False
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        # 左键已经松开了就不进去：不然 Windows 一直等松开、把鼠标抓走，页面上看就是光标卡住（最大化时最明显）
        if not button_down(user32):
            return False
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.ReleaseCapture()
        return bool(user32.PostMessageW(self.hwnd, WM_NCLBUTTONDOWN, ht, point_lparam(pt.x, pt.y)))

    def is_max(self) -> bool:
        if sys.platform != "win32":
            return False
        import ctypes
        return bool(ctypes.windll.user32.IsZoomed(self.hwnd))


class WindowApi:
    """页面右上角的三个按钮、顶上拖动用（pywebview 的 js_api：页面里是 window.pywebview.api.*）。
    pywebview 在别的线程里调这些方法；碰窗口的事交给 on_ui 放到窗口自己的线程里做。"""

    def __init__(self, owner: Any):
        self._owner = owner          # NativeWindow：有 frame / window / on_ui

    def _frame(self) -> Frame | None:
        if getattr(self._owner, "_quitting", False):
            return None
        f = getattr(self._owner, "frame", None)
        return f if f is not None and f.installed else None

    def _active(self) -> bool:
        return not getattr(self._owner, "_quitting", False) and getattr(self._owner, "window", None) is not None

    def state(self) -> dict:
        f = self._frame()
        if f is None:
            return {"frameless": False, "max": False}
        state = self._owner.on_ui(lambda: {"frameless": True, "max": bool(f.is_max())})
        return state if isinstance(state, dict) else {"frameless": False, "max": False}

    def drag(self, edge: str = "caption") -> bool:
        f = self._frame()
        if f is None or edge not in HT:
            return False
        return bool(self._owner.on_ui(lambda: f.press(edge)))

    def minimize(self) -> None:
        w = self._owner.window
        if self._active() and w is not None:
            self._owner.on_ui(lambda: w.minimize())

    def toggle_max(self) -> dict:
        w, f = self._owner.window, self._frame()
        if not self._active() or w is None:
            return {"frameless": False, "max": False}

        def toggle() -> dict:
            if f is not None and f.is_max():
                w.restore()
            else:
                w.maximize()
            return {"frameless": f is not None, "max": bool(f and f.is_max())}

        state = self._owner.on_ui(toggle)
        return state if isinstance(state, dict) else {"frameless": False, "max": False}

    def close(self) -> None:
        """和原来标题栏上的 × 一样：只是收起来（托盘里再打开）。"""
        if self._active():
            self._owner.hide_to_tray()

    def hotkey(self, on: bool = True) -> dict:
        """全局快捷键（Ctrl+Alt+空格 叫她接电话）开 / 关：页面按语音设置调。"""
        fn = getattr(self._owner, "set_hotkey", None)
        if fn is None:
            return {"on": False, "why": "这个窗口不支持全局快捷键"}
        ok, why = fn(bool(on))
        return {"on": ok, "why": why}

    def pick_folder(self, start: str = "") -> str | None:
        """设置里“工作文件夹”的“选择文件夹…”：弹系统的选择框，返回选中的路径（取消 = ""；弹不出来 = None，页面换别的办法）。"""
        w = getattr(self._owner, "window", None)
        if not self._active() or w is None:
            return None
        try:
            import webview  # type: ignore
            kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG", 20)
            got = self._owner.on_ui(lambda: w.create_file_dialog(kind, directory=start or ""))
        except Exception:  # noqa: BLE001 — 弹不出来：页面换别的办法
            return None
        if not got:
            return ""
        return str(got[0] if isinstance(got, (list, tuple)) else got)


def run_on(form: Any) -> Callable[[Callable[[], Any]], Any]:
    """把一个函数放到 WinForms 窗口自己的线程里跑，等它跑完拿结果。"""
    def call(fn: Callable[[], Any]) -> Any:
        from System import Func, Object  # type: ignore
        box: list[Any] = [None]

        def run():
            box[0] = fn()
            return None
        form.Invoke(Func[Object](run))
        return box[0]
    return call

"""远黛自己的程序窗口（Windows）：不再借 Edge 的“应用窗口”。

以前双击打开的是 Edge 的 --app 窗口：标题栏、右键菜单、Ctrl+F / F5、缩放都是浏览器的，一看就是网页；
托盘里点“退出远黛”时它也不会跟着关（它是另一个程序）。

现在用 pywebview：窗口是远黛自己的（WinForms + 系统自带的 WebView2 内核），
- 没有标题栏（12-03 他说要隐藏，换成相近的颜色也不行；window_frame.py）：页面铺到最上沿，最小化 / 最大化 / 关闭在页面右上角，
  贴边分屏、拖边改大小照旧；没有浏览器的菜单、右键、快捷键、状态栏；
- 点窗口的 × 只是收起来（远黛照常在家里过日子），托盘里点“打开远黛”再拿出来；
- 托盘里点“退出远黛”，窗口和远黛一起关掉；
- 外部链接（例如“去哪里拿 Key ↗”）用你平时的浏览器打开。

装不上 pywebview（或者这台电脑的 WebView2 有问题）时，自动退回以前的 Edge 应用窗口，不影响使用。
pywebview 要求 GUI 占着主线程，所以桌面版有它时：窗口在主线程，托盘在后台线程（pystray 在 Windows 上支持）。
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable

TITLE = "远黛"
BACKGROUND = "#141012"            # 页面加载出来之前窗口的底色：和房间的深色接上，不闪白
CAPTION = (0x1A, 0x15, 0x17)      # 标题栏底色（和面板 rgba(20,16,18,.76) 叠在房间上的颜色接近）
CAPTION_TEXT = (0xF3, 0xED, 0xE7)  # 标题文字：象牙白，和界面的字一个颜色
APP_ID = "Alaxee.YuanDai"         # 任务栏上单独一组、用远黛的图标（不和别的 Python 程序挤在一起）
# 默认窗口：16:10，兼顾对话和设置页的纵向空间；用户仍可自由拖动、改大小或最大化。
# 首次打开按工作区计算（宽度目标为 62%，并限制高度），放在屏幕正中；以后尊重已保存的窗口位置。
# SIZE 是创建窗口的初始大小，也是无法取得工作区时的退路，不强制覆盖用户自行调整过的大小。
SIZE = (1280, 800)
RATIO = 16 / 10
MIN_SIZE = (420, 560)


def available() -> bool:
    """这台电脑能不能用远黛自己的窗口。"""
    if sys.platform != "win32":
        return False
    return importlib.util.find_spec("webview") is not None


def colorref(rgb: tuple[int, int, int]) -> int:
    """Windows 的颜色写法是 0x00BBGGRR。"""
    r, g, b = rgb
    return (b << 16) | (g << 8) | r


def set_app_id(app_id: str = APP_ID) -> None:
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:  # noqa: BLE001
        pass


def dark_caption(hwnd: int) -> bool:
    """标题栏换成深色、颜色和面板接上（Windows 11；Windows 10 只认“深色”那一项，其余忽略）。"""
    try:
        import ctypes
        dwm = ctypes.windll.dwmapi

        def put(attr: int, value: int) -> None:
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
        put(20, 1)                        # DWMWA_USE_IMMERSIVE_DARK_MODE
        put(35, colorref(CAPTION))        # DWMWA_CAPTION_COLOR
        put(36, colorref(CAPTION_TEXT))   # DWMWA_TEXT_COLOR
        put(34, colorref(CAPTION))        # DWMWA_BORDER_COLOR：边框也不要一圈亮色
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- 窗口放在哪、多大（12-04：他说每次重启都跑到屏幕左上角）
SW_NORMAL, SW_MINIMIZED, SW_MAXIMIZED = 1, 2, 3
WPF_RESTORETOMAXIMIZED = 2


def _placement_struct():
    import ctypes
    from ctypes import wintypes

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                    ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                    ("rcNormalPosition", wintypes.RECT)]
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    return wp


def get_placement(hwnd: int) -> dict | None:
    """窗口现在的位置：{"rect": [左, 上, 右, 下]（还原时的大小，最大化着也记得原来多大）, "max": 是否最大化}。"""
    try:
        import ctypes
        wp = _placement_struct()
        if not ctypes.windll.user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            return None
        r = wp.rcNormalPosition
        maxed = wp.showCmd == SW_MAXIMIZED or (wp.showCmd == SW_MINIMIZED and wp.flags & WPF_RESTORETOMAXIMIZED)
        return {"rect": [r.left, r.top, r.right, r.bottom], "max": bool(maxed)}
    except Exception:  # noqa: BLE001
        return None


def set_placement(hwnd: int, place: dict) -> bool:
    """放回上次的位置。屏幕换了 / 拔了副屏，Windows 会自己挪回看得见的地方。"""
    try:
        import ctypes
        left, top, right, bottom = (int(v) for v in place["rect"])
        if right - left < MIN_SIZE[0] // 2 or bottom - top < MIN_SIZE[1] // 2:
            return False
        wp = _placement_struct()
        wp.showCmd = SW_MAXIMIZED if place.get("max") else SW_NORMAL
        wp.rcNormalPosition.left, wp.rcNormalPosition.top = left, top
        wp.rcNormalPosition.right, wp.rcNormalPosition.bottom = right, bottom
        return bool(ctypes.windll.user32.SetWindowPlacement(hwnd, ctypes.byref(wp)))
    except Exception:  # noqa: BLE001
        return False


PLACE_V = 3       # 记下的位置是哪一版默认大小之后的。默认大小改了就加一：老版本记下的不用，换成新默认（他说“窗口大小是记住的，看不出新的初始大小”）


def default_rect(work: tuple[int, int, int, int], scale: float) -> list[int]:
    """屏幕工作区（物理像素，去掉任务栏）里的默认窗口：16:10、宽是工作区的 62%（逻辑像素 1100～1600）、高不超过工作区 86%，正中。"""
    left, top, right, bottom = work
    ww, wh = (right - left) / scale, (bottom - top) / scale
    w = max(1100.0, min(1600.0, ww * 0.62))
    w = min(w, ww - 40)
    h = w / RATIO
    if h > wh * 0.86:
        h = wh * 0.86
        w = h * RATIO
    pw, ph = round(w * scale), round(h * scale)
    x, y = left + (right - left - pw) // 2, top + (bottom - top - ph) // 2
    return [x, y, x + pw, y + ph]


def monitor_work(hwnd: int) -> tuple[tuple[int, int, int, int], float] | None:
    """窗口所在屏幕的工作区（物理像素）和缩放比例。"""
    try:
        import ctypes
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        mon = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)          # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi)):
            return None
        r = mi.rcWork
        dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd)) or 96
        return (r.left, r.top, r.right, r.bottom), dpi / 96
    except Exception:  # noqa: BLE001
        return None


def refit(place: dict | None, default: list[int] | None) -> dict | None:
    """要放到哪：新版本记下的（他用新默认以后自己拖的）原样用；老版本记的 / 没记过：用新默认大小、放正中（最大化着的照样最大化）。"""
    if place and int(place.get("v") or 0) >= PLACE_V:
        return place
    if not default:
        return place
    return {"rect": list(default), "max": bool(place and place.get("max")), "v": PLACE_V}


def _icon_note(where: str, key: str, error: str) -> None:
    """图标换没换成记到云端（ui.icon_applied）：12-04 他说托盘没变、页面卡黑，本机的日志开发者看不到。"""
    try:
        from . import diagnostics as diag
        diag.event("ui.icon_applied", where=where, key=key, error=error[:200])
    except Exception:  # noqa: BLE001
        pass


def set_window_icon(hwnd: int, ico: Path) -> None:
    """窗口左上角 / 任务栏 / Alt+Tab 的图标换成这个 .ico（大小两种）。"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.LoadImageW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p]
    user32.PostMessageW.restype = wintypes.BOOL
    for which, metric in ((1, 11), (0, 49)):                 # ICON_BIG / SM_CXICON，ICON_SMALL / SM_CXSMICON
        size = user32.GetSystemMetrics(metric)
        h = user32.LoadImageW(None, str(ico), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
        if h:
            # PostMessage，不用 SendMessage：从别的线程 SendMessage 要等窗口线程处理完才回来，
            # 12-04 他在设置里点新图标时请求一直没回来、页面卡黑。投递过去让窗口线程自己换，谁也不等谁
            user32.PostMessageW(wintypes.HWND(hwnd), 0x0080, which, ctypes.c_void_p(h))   # WM_SETICON


class NativeWindow:
    """一个远黛窗口：关掉 = 收起来；quit() 才真的关。"""

    def __init__(self, url: str, data_dir: Path, hidden: bool = False, icon: Path | None = None,
                 webview_module: Any = None):
        self.url = url.rstrip("/")
        self.data_dir = Path(data_dir)
        self.hidden = hidden
        self.icon = icon
        self.window = None
        self._webview = webview_module
        self._quitting = False
        self._styled = False
        self._mic_hooked = False
        self._loaded = False
        # 只在启动器已显示透明开场时推迟首次显示。托盘静默启动仍由用户唤起。
        self._await_room = bool(os.environ.get("YUANDAI_SPLASH")) and not hidden
        self._starting = self._await_room
        self._room_timer: threading.Timer | None = None
        self._reveal_lock = threading.Lock()
        self._window_lock = threading.RLock()
        self._ui_lock = threading.RLock()
        self.hwnd: int | None = None           # 窗口句柄：卡顿记录（desktop.HangWatch）用来问窗口还响不响应
        self.placed = False                    # 放回上次的位置了没有（只在第一次显示时放）
        self.frame = None                      # window_frame.Frame：标题栏藏起来了（拖动、三个按钮在页面里）
        self._save_timer: threading.Timer | None = None
        self._probes = 0
        self._icon_key = ""
        self.hotkey = None                     # hotkey.GlobalHotkey：按 Ctrl+Alt+空格 叫她接电话（窗口收起来也行）

    @property
    def placement_file(self) -> Path:
        return self.data_dir / "desktop" / "window.json"

    def load_placement(self) -> dict | None:
        try:
            place = json.loads(self.placement_file.read_text(encoding="utf-8"))
            return place if isinstance(place, dict) and len(place.get("rect") or []) == 4 else None
        except (OSError, ValueError):
            return None

    def save_placement(self) -> None:
        """记下窗口在哪、多大（收起来、退出、拖动 / 改大小停下来时）。还没放回上次的位置之前不记，免得把默认位置记成上次的。"""
        if self.hwnd is None or not self.placed:
            return
        place = get_placement(self.hwnd)
        if not place:
            return
        place["v"] = PLACE_V
        try:
            self.placement_file.parent.mkdir(parents=True, exist_ok=True)
            self.placement_file.write_text(json.dumps(place), encoding="utf-8")
        except OSError:
            pass

    def _save_soon(self, *_a) -> None:
        if self._save_timer is not None:
            self._save_timer.cancel()
        self._save_timer = threading.Timer(1.0, self.save_placement)
        self._save_timer.daemon = True
        self._save_timer.start()

    # -- 主线程：显示窗口，直到 quit()
    def run(self, on_start: Callable[[], None] | None = None) -> None:
        webview = self._webview
        if webview is None:
            import webview  # type: ignore
            self._webview = webview
        set_app_id()
        # 喊名字叫醒她（wake.py）：打开窗口就能听，不用先点一下页面（Chromium 默认要有一次点击才处理声音）。
        # 环境变量会盖掉 pywebview 自己设的参数，所以把它那一条也带上
        os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
                              "--disable-features=ElasticOverscroll --autoplay-policy=no-user-gesture-required")
        from .window_frame import WindowApi
        # WinForms 创建隐藏窗口也会短暂 Show/Hide。启动器轮询同名可见窗口，等交接时再恢复正式标题。
        title = TITLE + " · 正在启动" if self._starting else TITLE
        self.window = webview.create_window(
            title, self.url, width=SIZE[0], height=SIZE[1], min_size=MIN_SIZE, hidden=self.hidden or self._await_room,
            background_color=BACKGROUND, text_select=True, js_api=WindowApi(self))
        before = getattr(self.window.events, "before_show", None)
        if before is not None and os.environ.get("YUANDAI_WINDOW_CAPTION") != "1":
            before += self._hide_caption           # 窗口第一次显示之前（窗口自己的线程里）就把标题栏藏掉，不闪一下
        self.window.events.closing += self._on_closing
        self.window.events.shown += self._on_shown_event
        self.window.events.loaded += self._on_loaded
        for name in ("moved", "resized", "maximized", "restored"):     # 拖动、改大小停下一秒后记下位置
            ev = getattr(self.window.events, name, None)
            if ev is not None:
                ev += self._save_soon
        ev = getattr(self.window.events, "maximized", None)
        if ev is not None:
            ev += self._probe_cursor
        storage = self.data_dir / "desktop" / "webview"
        storage.mkdir(parents=True, exist_ok=True)
        kw: dict[str, Any] = {"gui": "edgechromium", "private_mode": False, "storage_path": str(storage)}
        if self.icon is not None and Path(self.icon).exists():
            kw["icon"] = str(self.icon)
        webview.start(on_start, **kw)          # 一直到窗口被 quit() 关掉才返回

    # -- 托盘线程调用（不能卡住、不能抛错：托盘的菜单回调里出错或卡住，整个远黛会卡死甚至闪退）
    def show(self, mode: str = "") -> None:
        """把窗口拿出来。mode="her"：同一个页面切到“她的房间”（不换页面、不重新加载）。
        以前“她的房间”是让窗口整页换成旧的 /world 小世界页面：要先等 WebView2 准备好、再整页重新加载，
        托盘就在那里等着，用户反馈“托盘区右键打开房间卡死闪退”。"""
        w = self.window
        if w is None:
            return
        with self._reveal_lock:
            if self._quitting:
                return
            self._await_room = False
            self.hidden = False
            if self._room_timer is not None:
                self._room_timer.cancel()
        if self._starting:
            self.on_ui(self._finish_paint)
        def show_window() -> bool:
            self._hide_caption()
            w.show()
            unminimize(w)
            self._hide_caption()
            if self.hwnd is None:
                self._on_shown()
            return True

        if self.on_ui(show_window) is None:
            return
        if mode:
            threading.Thread(target=self._switch, args=(mode,), daemon=True, name="window-mode").start()

    def _switch(self, mode: str) -> None:
        try:
            script = f"window.yuandaiOpen && window.yuandaiOpen({json.dumps(mode)})"
            self.evaluate_js(script)
        except Exception as e:  # noqa: BLE001 — 页面还没准备好：就停在原来的样子，不影响别的
            print(f"切到“{mode}”没成功：{type(e).__name__}: {e}", flush=True)


    # -- 全局快捷键（页面按语音设置开关）
    def set_hotkey(self, on: bool) -> tuple[bool, str]:
        if not on:
            if self.hotkey is not None:
                self.hotkey.stop()
            return False, ""
        if self.hotkey is None:
            from .hotkey import GlobalHotkey
            self.hotkey = GlobalHotkey(self._hotkey_pressed)
        return self.hotkey.start()

    def _hotkey_pressed(self) -> None:
        """按了快捷键：窗口拿出来（收着的话），页面里接 / 挂电话。在快捷键自己的线程里，不能卡住。"""
        def go() -> None:
            try:
                self.show()
                self.evaluate_js("window.yuandaiCall && window.yuandaiCall('hotkey')")
            except Exception as e:  # noqa: BLE001
                print(f"快捷键没接上：{type(e).__name__}: {e}", flush=True)
        threading.Thread(target=go, daemon=True, name="hotkey-call").start()

    def quit(self) -> None:
        with self._window_lock:
            self._quitting = True
        if self._room_timer is not None:
            self._room_timer.cancel()
        if self.hotkey is not None:
            self.hotkey.stop()
        self.save_placement()
        # 关闭原生窗口后服务可能还在收尾，卡顿检查不能继续向失效句柄发消息。
        self.hwnd = None
        w = self.window
        if w is not None:
            self.on_ui(lambda: w.destroy(), allow_quitting=True)

    # -- 没有标题栏（12-03 他说标题栏要隐藏，换成相近的颜色也不行）
    def _hide_caption(self) -> None:
        if os.environ.get("YUANDAI_WINDOW_CAPTION") == "1":
            return
        try:
            from .window_frame import Frame
            hwnd = int(self.window.native.Handle.ToInt64())
            if self.frame is not None and self.frame.installed and self.frame.hwnd == hwnd:
                if self.frame.refresh():
                    return
            frame = Frame(hwnd)
            if frame.install():
                self.frame = frame
                print("远黛的窗口：标题栏藏起来了（拖动、最小化 / 最大化 / 关闭在页面右上角）", flush=True)
        except Exception as e:  # noqa: BLE001 — 藏不掉就留着原来的标题栏
            print(f"标题栏没能藏起来（照常能用）：{type(e).__name__}: {e}", flush=True)

    def _on_shown_event(self) -> None:
        """pywebview 的 shown 事件在后台回调线程执行，初始化必须回窗口线程。"""
        self.on_ui(self._on_shown)

    def _run_on_window(self, fn: Callable[[Any], Any], *, allow_quitting: bool = False) -> Any:
        with self._ui_lock:
            with self._window_lock:
                window = self.window
                if window is None or (self._quitting and not allow_quitting):
                    return None
                form = getattr(window, "native", None)
            if form is None:
                return None
            from .window_frame import run_on
            try:
                return run_on(form)(lambda: fn(window))
            except Exception as e:  # noqa: BLE001
                print(f"窗口操作没成功：{type(e).__name__}: {e}", flush=True)
                return None

    def on_ui(self, fn: Callable[[], Any], *, allow_quitting: bool = False) -> Any:
        """在窗口自己的线程里做一件事（页面右上角的按钮、顶上拖动从别的线程调过来）。"""
        return self._run_on_window(lambda _window: fn(), allow_quitting=allow_quitting)

    def evaluate_js(self, script: str, callback: Callable[[Any], None] | None = None) -> Any:
        """从调用线程调用页面脚本，避免阻塞窗口线程等待 WebView2 的结果。"""
        with self._window_lock:
            window = self.window
            if window is None or self._quitting:
                return None
        if callback is None:
            return window.evaluate_js(script)
        return window.evaluate_js(script, callback)

    # -- 12-03 他说：最大化以后鼠标在界面上完全看不见。这边测不到他的电脑：最大化后看几次系统里的光标
    #    （显不显示、是不是空的、指着的是不是页面那个窗口），记进日志和云端（ui.cursor），开发者照着查。一次运行最多看 3 回
    def _probe_cursor(self, *_a) -> None:
        if self._probes >= 3 or self.hwnd is None or sys.platform != "win32":
            return
        self._probes += 1
        threading.Thread(target=self._probe_run, daemon=True, name="cursor-probe").start()

    def _probe_run(self) -> None:
        import time
        from .window_frame import cursor_probe
        samples = []
        for wait in (0.4, 1.2, 3.0, 6.0):
            time.sleep(wait - (samples[-1]["t"] if samples else 0))
            row = cursor_probe(self.hwnd)
            row["t"] = wait
            samples.append(row)
        print(f"最大化后的光标：{json.dumps(samples, ensure_ascii=False)}", flush=True)
        try:
            from . import diagnostics as diag
            diag.event("ui.cursor", samples=samples, n=self._probes)
        except Exception:  # noqa: BLE001
            pass

    # -- 桌面图标（远山，desk_icon）：任务栏 / Alt+Tab / 窗口图标跟着一天四时换天色，十分钟看一次时段
    def _icon_setup(self) -> None:
        self.apply_icon()

        def tick() -> None:
            import time
            while not self._quitting:
                time.sleep(600)
                self.apply_icon()
        threading.Thread(target=tick, daemon=True, name="icon-period").start()

    def apply_icon(self) -> bool:
        if self.hwnd is None or sys.platform != "win32":
            return False
        try:
            import time
            from . import desk_icon
            from .desktop import icon_period
            period = icon_period(time.localtime().tm_hour)
            ico = desk_icon.ico(period)
            if not ico.exists():
                ico, period = (Path(self.icon) if self.icon else None), "app"
            if ico is None or not ico.exists() or period == self._icon_key:
                return False
            set_window_icon(self.hwnd, ico)
            self._icon_key = period
            _icon_note("taskbar", f"yuanshan-{period}", "")
            return True
        except Exception as e:  # noqa: BLE001
            print(f"任务栏图标没换成：{type(e).__name__}: {e}", flush=True)
            _icon_note("taskbar", "", f"{type(e).__name__}: {e}")
            return False

    def hide_to_tray(self) -> None:
        """点 × 只是收起来：远黛照常在家里过日子，托盘里再打开（和以前一样）。"""
        with self._reveal_lock:
            if self._await_room:
                self._await_room = False
                self.hidden = True
                if self._room_timer is not None:
                    self._room_timer.cancel()
                from . import paths
                paths.close_splash()
        self.save_placement()
        w = self.window
        if w is not None:
            self.on_ui(lambda: w.hide(), allow_quitting=False)

    # -- 窗口事件
    def _on_closing(self) -> bool | None:
        if self._quitting:
            return None
        self.hide_to_tray()
        return False

    def _place(self, hwnd: int) -> None:
        mw = monitor_work(hwnd)
        place = refit(self.load_placement(), default_rect(*mw) if mw else None)
        if place and not set_placement(hwnd, place):
            print("窗口没能放回上次的位置", flush=True)

    def _prepare_paint(self) -> None:
        """运行在 WinForms 线程。隐藏窗口不合成画面，先在完全透明的窗口里按最终尺寸绘制。"""
        if not self._await_room or self._quitting or self.placed:
            return
        form = self.window.native
        form.Opacity = 0
        form.Show()
        self._place(int(form.Handle.ToInt64()))
        self.placed = True

    def _finish_paint(self) -> None:
        form = self.window.native
        form.Opacity = 1
        form.Text = TITLE
        self._starting = False

    def _on_shown(self) -> None:
        # WinForms 创建 hidden 窗口也会触发 Shown。此时恢复窗口位置会把空白窗口提前显示。
        if self.hidden or self._quitting:
            return
        with self._reveal_lock:
            if self._await_room:
                if self._room_timer is None:
                    self._room_timer = threading.Timer(self.ROOM_WAIT, self._reveal_room, args=(False,))
                    self._room_timer.daemon = True
                    self._room_timer.start()
                return
        self._hide_caption()
        if self.hwnd is None:
            try:
                self.hwnd = int(self.window.native.Handle.ToInt64())
                print("远黛的窗口显示出来了", flush=True)
                if not self.placed:
                    self._place(self.hwnd)
                self.placed = True
                try:
                    from . import paths
                    paths.close_splash()            # 远黛.exe 的启动画面淡出，窗口接上
                except Exception:  # noqa: BLE001
                    pass
                threading.Thread(target=self._watch_load, daemon=True, name="window-load").start()
                self._icon_setup()
            except Exception:  # noqa: BLE001
                pass
        if self._styled:
            return
        try:
            self._styled = dark_caption(int(self.window.native.Handle.ToInt64()))   # 边框颜色（标题栏藏不掉时也是深色的）
        except Exception as e:  # noqa: BLE001
            print(f"标题栏换深色没成功：{e}", flush=True)

    ROOM_WAIT = 6.0
    LOAD_WAIT = 45.0

    def _reveal_room(self, ready: bool) -> None:
        """首张房间图已绘制或等待超时。刷新、迟到的回调不能再次弹出窗口。"""
        with self._reveal_lock:
            if not self._await_room or self._quitting:
                return
            self._await_room = False
        self.show()
        if ready is not True:
            from . import checkup
            checkup.fell_back("room_first_paint", "房间首帧未就绪，先显示主窗口")

    def _watch_load(self) -> None:
        """窗口显示出来了，页面却迟迟没载入（窗口内核卡住）：记一行，排查时知道是这一步。"""
        import time
        end = time.monotonic() + self.LOAD_WAIT
        while time.monotonic() < end:
            if self._loaded:
                return
            time.sleep(0.5)
        print(f"远黛的窗口显示出来 {self.LOAD_WAIT:.0f} 秒了，页面还没载入（窗口内核可能卡住了）", flush=True)

    def _on_loaded(self) -> None:
        self._loaded = True
        print("远黛的窗口：页面载入了", flush=True)
        if self._await_room:
            try:
                self.on_ui(self._prepare_paint)
                self.evaluate_js("Promise.resolve(window.yuandaiRoomReady || false)", self._reveal_room)
            except Exception:  # WebView2 脚本桥尚不可用，仍要让用户看到窗口
                self._reveal_room(False)
        elif not self._styled:
            self.on_ui(self._on_shown)
        if not self._mic_hooked:
            self._mic_hooked = allow_local_media(self.window, self.url)


def unminimize(window: Any) -> None:
    """最小化着的拿出来、放到最前面；最大化着的保持最大化（不能用 restore，它会把最大化也还原掉）。"""
    try:
        import ctypes
        hwnd = int(window.native.Handle.ToInt64())
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001
        pass


def allow_local_media(window: Any, url: str) -> bool:
    """远黛自己的地址要用麦克风（语音对话）、摄像头（刷脸）时直接允许，不再弹 WebView2 的询问框。
    别的地址照常问。只在 WebView2 里有用；失败了最多就是第一次问一下。"""
    try:
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState  # type: ignore
        from System import Func, Type  # type: ignore

        form = window.native
        origin = url.rstrip("/")

        def on_request(_sender, args) -> None:
            try:
                if str(args.Uri).startswith(origin):
                    args.State = CoreWebView2PermissionState.Allow
            except Exception:  # noqa: BLE001
                pass

        def hook():
            # CoreWebView2 只能在窗口自己的线程里碰（以前在别的线程里取，日志里每次都是
            # “CoreWebView2 can only be accessed from the UI thread”）
            form.browser.webview.CoreWebView2.PermissionRequested += on_request
            return None
        form.Invoke(Func[Type](hook))
        return True
    except Exception as e:  # noqa: BLE001
        print(f"麦克风自动允许没接上（第一次用语音时会问一下）：{e}", flush=True)
        return False

"""远黛自己的程序窗口（native_window.py）：用假的 pywebview 测窗口的行为（真窗口只在 Windows 上有）。"""
from __future__ import annotations

import threading
import time

from yuandai import desktop
from yuandai import native_window as nw


class Event(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self

    def fire(self):
        return [fn() for fn in self]


class FakeWindow:
    def __init__(self, **kw):
        self.kw = kw
        self.calls: list[str] = []
        self.destroyed = threading.Event()
        self.events = type("E", (), {})()
        for name in ("before_show", "closing", "shown", "loaded"):
            setattr(self.events, name, Event())

    def show(self):
        self.calls.append("show")

    def hide(self):
        self.calls.append("hide")

    def restore(self):
        self.calls.append("restore")

    def load_url(self, url):
        self.calls.append("load " + url)

    def evaluate_js(self, script):
        self.calls.append("js " + script)

    def destroy(self):
        self.calls.append("destroy")
        self.destroyed.set()


class FakeWebview:
    def __init__(self):
        self.window = None
        self.start_kw = None

    def create_window(self, title, url, **kw):
        self.window = FakeWindow(title=title, url=url, **kw)
        return self.window

    def start(self, func=None, **kw):
        self.start_kw = kw
        if func:
            threading.Thread(target=func, daemon=True).start()
        assert self.window.destroyed.wait(5), "窗口一直没关"


def _run(win: nw.NativeWindow, during):
    """在后台“开窗口”，during() 模拟用户 / 托盘的操作，最后等窗口真的关掉。"""
    # 离线假窗口没有 WinForms，直接把测试回调当作窗口线程执行。
    win.on_ui = lambda fn, **_kwargs: fn()
    t = threading.Thread(target=win.run, daemon=True)
    t.start()
    for _ in range(100):
        if win.window is not None:
            break
        time.sleep(0.01)
    during(win.window)
    t.join(5)
    assert not t.is_alive()


def test_window_looks_like_an_app_and_keeps_data(tmp_path):
    fake = FakeWebview()
    win = nw.NativeWindow("http://127.0.0.1:8765/", tmp_path, icon=None, webview_module=fake)
    _run(win, lambda w: win.quit())
    kw = fake.window.kw
    assert kw["title"] == "远黛" and kw["url"] == "http://127.0.0.1:8765"
    assert kw["background_color"] == nw.BACKGROUND          # 加载前不闪白
    assert kw["text_select"] is True                        # 聊天里的字还能选中复制
    assert fake.start_kw["gui"] == "edgechromium" and fake.start_kw["private_mode"] is False
    assert (tmp_path / "desktop" / "webview").is_dir()      # 设置、登录状态留在远黛自己的文件夹里


def test_close_button_only_hides_quit_really_closes(tmp_path):
    fake = FakeWebview()
    win = nw.NativeWindow("http://127.0.0.1:8765", tmp_path, webview_module=fake)

    def during(w):
        assert w.events.closing.fire() == [False]           # 点 ×：不关
        time.sleep(0.05)
        assert "hide" in w.calls and not w.destroyed.is_set()
        win.show("her")                                     # 托盘里“她的房间”：同一个页面切过去，不整页换
        time.sleep(0.1)
        assert w.calls[-2:] == ["show", 'js window.yuandaiOpen && window.yuandaiOpen("her")']
        assert not any(c.startswith("load") for c in w.calls)
        win.quit()                                          # 托盘里“退出远黛”
        assert w.events.closing.fire() == [None]            # 这次真的关

    _run(win, during)
    assert fake.window.destroyed.is_set()


def test_hidden_when_started_quietly(tmp_path):
    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, hidden=True, webview_module=fake)
    def during(w):
        w.events.shown.fire()
        w.events.loaded.fire()
        assert not w.calls and not win.placed
        win.quit()
    _run(win, during)
    assert fake.window.kw["hidden"] is True                 # 开机自启：只在托盘里


def test_desktop_waits_for_room_and_late_signals_do_not_reopen(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from yuandai import checkup, paths

    monkeypatch.setenv("YUANDAI_SPLASH", "1234")
    monkeypatch.setattr(nw, 'unminimize', lambda w: None)
    monkeypatch.setattr(nw, 'dark_caption', lambda hwnd: True)
    monkeypatch.setattr(nw.NativeWindow, '_icon_setup', lambda self: None)
    for first in ("painted", "timeout", "tray", "quit", "hide"):
        fake = FakeWebview()
        win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
        events = []
        monkeypatch.setattr(win, 'on_ui', lambda fn: fn())
        monkeypatch.setattr(paths, 'close_splash', lambda: events.append('splash closed'))
        monkeypatch.setattr(checkup, 'fell_back', lambda cap, why: events.append(cap))

        def during(w):
            callbacks = []
            w.native = SimpleNamespace(Handle=SimpleNamespace(ToInt64=lambda: 1), Text=w.kw['title'], Opacity=1)
            w.native.Show = lambda: events.append(('paint', w.native.Opacity))
            win._place = lambda hwnd: events.append(('place', w.native.Opacity))
            win.save_placement = lambda: None
            w.evaluate_js = lambda script, callback: callbacks.append(callback)
            assert w.kw["hidden"]
            w.events.shown.fire()
            w.events.loaded.fire()
            assert len(callbacks) == 1 and not w.calls
            assert events == [('paint', 0), ('place', 0)] and w.native.Text != nw.TITLE
            if first == "tray":
                win.show()
            elif first == "quit":
                win.quit()
            elif first == "hide":
                win.hide_to_tray()
                callbacks[0](True)
                assert 'show' not in w.calls
                win.show()
            elif first == "timeout":
                win._room_timer.function(*win._room_timer.args)
            else:
                callbacks[0](True)
            if first != 'quit':
                assert w.calls.count('show') == 1 and w.native.Opacity == 1 and w.native.Text == nw.TITLE
                assert events.count(('place', 0)) == 1 and ('place', 1) not in events
                assert 'splash closed' in events
                assert ('room_first_paint' in events) == (first == 'timeout')
            else:
                assert w.calls == ['destroy']
            w.hide()
            callbacks[0](True)
            win._reveal_room(False)
            assert w.calls[-1] == "hide"
            win.quit()
        _run(win, during)


def test_window_comes_back_where_he_left_it(tmp_path, monkeypatch):
    """12-04：他说每次重启都跑到屏幕左上角。收起来 / 退出 / 拖动停下时记下位置，下次显示时放回去。"""
    screen = {"place": {"rect": [100, 100, 1380, 920], "max": False}}
    put = []
    monkeypatch.setattr(nw, "get_placement", lambda hwnd: dict(screen["place"]))
    monkeypatch.setattr(nw, "set_placement", lambda hwnd, place: put.append(place) or True)
    monkeypatch.setattr(nw, "dark_caption", lambda hwnd: True)

    class Handle:
        def ToInt64(self):
            return 42

    def opened(fake):
        fake.window.native = type("N", (), {"Handle": Handle()})()
        fake.window.events.moved = Event()
        return fake.window

    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)

    def during(w):
        opened(fake)
        w.events.shown.fire()
        assert put == []                                    # 第一次开：没记过，就用默认位置
        screen["place"] = {"rect": [1900, 200, 3000, 1000], "max": True}   # 他拖到副屏、最大化
        w.events.closing.fire()                             # 点 ×：收起来时记下
        win.quit()
        assert win.hwnd is None                            # 关闭后不再检测已销毁的窗口
    _run(win, during)
    assert win.load_placement() == {"rect": [1900, 200, 3000, 1000], "max": True, "v": nw.PLACE_V}

    fake2 = FakeWebview()
    win2 = nw.NativeWindow("http://x", tmp_path, webview_module=fake2)

    def during2(w):
        opened(fake2)
        w.events.shown.fire()
        win2.quit()
    _run(win2, during2)
    assert put == [{"rect": [1900, 200, 3000, 1000], "max": True, "v": nw.PLACE_V}]     # 重启后放回原处


def test_caption_colors_are_windows_colorrefs():
    assert nw.colorref((0x1A, 0x15, 0x17)) == 0x17151A
    assert nw.colorref((0xF3, 0xED, 0xE7)) == 0xE7EDF3


def test_window_calls_use_ui_dispatch_and_stop_after_quit(tmp_path, monkeypatch):
    from yuandai import window_frame

    dispatched = []

    def dispatch(form):
        dispatched.append(form)
        return lambda fn: fn()

    monkeypatch.setattr(window_frame, "run_on", dispatch)
    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    win.window.native = object()

    assert win.on_ui(lambda: "ok") == "ok"
    assert dispatched == [win.window.native]
    win.quit()
    assert "destroy" in win.window.calls
    assert win.on_ui(lambda: "late") is None
    assert win.evaluate_js("window.late") is None
    assert "js window.late" not in win.window.calls


def test_show_runs_post_show_handle_initialization_on_ui_thread(tmp_path, monkeypatch):
    from yuandai import window_frame

    class Handle:
        def __init__(self):
            self.threads = []

        def ToInt64(self):
            self.threads.append(threading.current_thread().name)
            return 42

    def dispatch(_form):
        def call(fn):
            result = []
            errors = []

            def invoke():
                try:
                    result.append(fn())
                except BaseException as exc:  # pragma: no cover - test bridge
                    errors.append(exc)

            thread = threading.Thread(target=invoke, name="window-ui")
            thread.start()
            thread.join()
            if errors:
                raise errors[0]
            return result[0] if result else None

        return call

    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    handle = Handle()
    win.window.native = type("Native", (), {"Handle": handle})()
    win.save_placement = lambda: None
    win._place = lambda _hwnd: None
    win._icon_setup = lambda: None
    win._watch_load = lambda: None
    monkeypatch.setattr(nw, "unminimize", lambda _window: None)
    monkeypatch.setattr(nw, "dark_caption", lambda _hwnd: True)
    monkeypatch.setattr(window_frame, "run_on", dispatch)

    caller = threading.Thread(target=win.show, name="tray-thread")
    caller.start()
    caller.join()

    assert handle.threads and set(handle.threads) == {"window-ui"}
    win.quit()


def test_caption_hide_uses_window_ui_handle(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from yuandai import window_frame

    class Handle:
        def __init__(self):
            self.threads = []

        def ToInt64(self):
            self.threads.append(threading.current_thread().name)
            return 42

    class InstalledFrame:
        installed = False

        def __init__(self, hwnd):
            self.hwnd = hwnd

        def install(self):
            self.installed = True
            return True

    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    handle = Handle()
    win.window.native = SimpleNamespace(Handle=handle)
    monkeypatch.setattr(window_frame, "Frame", InstalledFrame)

    def dispatch(fn, **_kwargs):
        result = []

        def invoke():
            result.append(fn())

        thread = threading.Thread(target=invoke, name="window-ui")
        thread.start()
        thread.join()
        return result[0] if result else None

    monkeypatch.setattr(win, "on_ui", dispatch)
    caller = threading.Thread(target=lambda: win.on_ui(win._hide_caption), name="tray-thread")
    caller.start()
    caller.join()
    assert handle.threads == ["window-ui"]
    assert win.frame is not None and win.frame.installed
    win.quit()


def test_tray_wake_reapplies_caption_before_and_after_restore(tmp_path, monkeypatch):
    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    win.window.native = object()
    steps = []

    win._hide_caption = lambda: steps.append("caption")
    win._on_shown = lambda: steps.append("shown")
    monkeypatch.setattr(nw, "unminimize", lambda _window: steps.append("unminimize"))
    monkeypatch.setattr(win, "on_ui", lambda fn, **_kwargs: fn())

    win.show()

    assert steps == ["caption", "unminimize", "caption", "shown"]


def test_shown_event_marshals_handle_initialization_to_window_ui(tmp_path, monkeypatch):
    class Handle:
        def __init__(self):
            self.threads = []

        def ToInt64(self):
            self.threads.append(threading.current_thread().name)
            return 42

    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    win.window.native = type("Native", (), {"Handle": Handle()})()
    win._place = lambda _hwnd: None
    win._icon_setup = lambda: None
    win._watch_load = lambda: None
    monkeypatch.setattr(nw, "dark_caption", lambda _hwnd: True)

    def dispatch(fn, **_kwargs):
        result = []

        def invoke():
            result.append(fn())

        thread = threading.Thread(target=invoke, name="window-ui")
        thread.start()
        thread.join()
        return result[0] if result else None

    monkeypatch.setattr(win, "on_ui", dispatch)
    caller = threading.Thread(target=win._on_shown_event, name="shown-callback")
    caller.start()
    caller.join()

    assert win.window.native.Handle.threads and set(win.window.native.Handle.threads) == {"window-ui"}
    win.quit()


def test_loaded_room_probe_does_not_dispatch_evaluate_js_to_window_ui(tmp_path, monkeypatch):
    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    win._await_room = True
    ui_calls = []
    js_calls = []
    paint_calls = []
    win.window.evaluate_js = lambda script, callback: js_calls.append((script, callback, threading.current_thread().name))

    def dispatch(fn, **_kwargs):
        ui_calls.append(threading.current_thread().name)
        result = []

        def invoke():
            result.append(fn())

        thread = threading.Thread(target=invoke, name="window-ui")
        thread.start()
        thread.join()
        return result[0] if result else None

    monkeypatch.setattr(win, "on_ui", dispatch)
    win._prepare_paint = lambda: paint_calls.append(threading.current_thread().name)

    callback_thread = threading.Thread(target=win._on_loaded, name="loaded-callback")
    callback_thread.start()
    callback_thread.join()

    assert ui_calls == ["loaded-callback"]
    assert paint_calls == ["window-ui"]
    assert js_calls[0][0] == "Promise.resolve(window.yuandaiRoomReady || false)"
    assert js_calls[0][2] == "loaded-callback"
    win.quit()


def test_caption_hide_replaces_frame_for_a_new_window_handle(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from yuandai import window_frame

    class Handle:
        def __init__(self):
            self.threads = []

        def ToInt64(self):
            self.threads.append(threading.current_thread().name)
            return 84

    class InstalledFrame:
        def __init__(self, hwnd):
            self.hwnd = hwnd
            self.installed = True
            self.refreshed = False

        def refresh(self):
            self.refreshed = True
            return True

        def install(self):
            return True

    fake = FakeWebview()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=fake)
    win.window = fake.create_window("远黛", "http://x")
    handle = Handle()
    win.window.native = SimpleNamespace(Handle=handle)
    stale = InstalledFrame(42)
    win.frame = stale
    created = []

    class NewFrame(InstalledFrame):
        def __init__(self, hwnd):
            created.append(hwnd)
            super().__init__(hwnd)

    monkeypatch.setattr(window_frame, "Frame", NewFrame)

    def dispatch(fn, **_kwargs):
        result = []

        def invoke():
            result.append(fn())

        thread = threading.Thread(target=invoke, name="window-ui")
        thread.start()
        thread.join()
        return result[0] if result else None

    monkeypatch.setattr(win, "on_ui", dispatch)
    caller = threading.Thread(target=lambda: win.on_ui(win._hide_caption), name="tray-thread")
    caller.start()
    caller.join()

    assert stale.refreshed is False
    assert created == [84]
    assert win.frame.hwnd == 84
    assert handle.threads == ["window-ui"]
    win.quit()


def test_desktop_uses_own_window_and_tray_quit_closes_it(tmp_path, monkeypatch):
    """托盘里点“退出远黛”：窗口跟着关（用户反馈：以前退出了，窗口还开着）。"""
    fake = FakeWebview()
    monkeypatch.setattr(nw, "available", lambda: True)
    real = nw.NativeWindow
    monkeypatch.setattr(real, "on_ui", lambda self, fn, **_kwargs: fn())
    monkeypatch.setattr(nw, "NativeWindow", lambda *a, **k: real(*a, webview_module=fake, **k))
    monkeypatch.setattr(desktop, "quit_mark", lambda: tmp_path / "quit-requested")
    d = desktop.Desktop()
    d.url = "http://127.0.0.1:8765"
    monkeypatch.setattr(d, "data_dir", lambda: tmp_path)
    trays = []
    monkeypatch.setattr(d, "run_tray", lambda detached=False: trays.append(detached) or True)
    opened = []
    monkeypatch.setattr(desktop, "open_window", lambda *a, **k: opened.append(a))

    def tray_quit():
        for _ in range(200):
            if d.native is not None and d.native.window is not None:
                break
            time.sleep(0.01)
        d.open()                                           # 托盘“打开远黛”：拿出自己的窗口，不开 Edge
        d.quit()
    threading.Thread(target=tray_quit, daemon=True).start()
    assert desktop._run_native(d, quiet=False) is True
    assert trays == [True]                                 # 托盘放后台，主线程留给窗口
    assert fake.window.destroyed.is_set() and "show" in fake.window.calls
    assert opened == []


def test_falls_back_to_edge_when_own_window_breaks(tmp_path, monkeypatch):
    class Broken(FakeWebview):
        def start(self, func=None, **kw):
            raise RuntimeError("WebView2 没装")

    monkeypatch.setattr(nw, "available", lambda: True)
    real = nw.NativeWindow
    monkeypatch.setattr(nw, "NativeWindow", lambda *a, **k: real(*a, webview_module=Broken(), **k))
    d = desktop.Desktop()
    d.url = "http://127.0.0.1:8765"
    monkeypatch.setattr(d, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(d, "run_tray", lambda detached=False: True)
    opened = []
    monkeypatch.setattr(desktop, "open_window", lambda url, data: opened.append(url))
    assert desktop._run_native(d, quiet=False) is True     # d.wait() 没有服务线程，马上返回
    assert d.native is None and opened == ["http://127.0.0.1:8765"]


def test_edge_mode_can_be_forced(monkeypatch):
    monkeypatch.setenv("YUANDAI_EDGE_WINDOW", "1")
    monkeypatch.setattr(nw, "available", lambda: True)
    assert desktop._run_native(desktop.Desktop(), quiet=False) is False


def test_tray_quit_closes_edge_app_window_of_our_profile_only(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    assert desktop.close_app_windows(tmp_path / "it's", run=lambda cmd, **k: seen.update(cmd=cmd)) is True
    script = seen["cmd"][-1]
    assert seen["cmd"][0] == "powershell" and "CloseMainWindow" in script and "Stop-Process" in script
    assert str(tmp_path / "it''s") in script                # 只认远黛的资料文件夹；单引号转义了

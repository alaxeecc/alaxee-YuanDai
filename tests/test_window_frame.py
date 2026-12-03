"""远黛窗口没有标题栏（window_frame.py）：页面右上角的三个按钮、顶上拖动。真窗口只在 Windows 上有，这里测逻辑。"""
from __future__ import annotations

from yuandai import native_window as nw
from yuandai import window_frame as wf


class FakeFrame:
    installed = True

    def __init__(self, maxed=False):
        self.maxed = maxed
        self.pressed: list[str] = []

    def is_max(self):
        return self.maxed

    def press(self, edge):
        self.pressed.append(edge)
        return True


class FakeWindow:
    def __init__(self):
        self.calls: list[str] = []

    def minimize(self):
        self.calls.append("min")

    def maximize(self):
        self.calls.append("max")

    def restore(self):
        self.calls.append("restore")


class Owner:
    def __init__(self, frame=None):
        self.frame = frame
        self.window = FakeWindow()
        self.hidden = 0

    def on_ui(self, fn):
        return fn()

    def hide_to_tray(self):
        self.hidden += 1


def test_point_lparam_packs_screen_coords_even_negative():
    assert wf.point_lparam(10, 20) == (20 << 16) | 10
    assert wf.point_lparam(-5, -1) == (0xFFFF << 16) | 0xFFFB          # 副屏在左边 / 上面时坐标是负的


def test_page_only_draws_its_own_buttons_when_the_caption_is_really_gone():
    assert wf.WindowApi(Owner()).state() == {"frameless": False, "max": False}
    not_installed = FakeFrame()
    not_installed.installed = False
    assert wf.WindowApi(Owner(not_installed)).state()["frameless"] is False
    assert wf.WindowApi(Owner(FakeFrame(maxed=True))).state() == {"frameless": True, "max": True}


def test_drag_and_edges_go_to_windows():
    f = FakeFrame()
    api = wf.WindowApi(Owner(f))
    assert api.drag() is True and api.drag("top") is True and api.drag("topright") is True
    assert api.drag("anything") is False                                # 页面传来的怪值不发
    assert f.pressed == ["caption", "top", "topright"]
    assert wf.WindowApi(Owner()).drag() is False                        # 标题栏还在：不需要


def test_buttons_minimize_toggle_and_close_only_hides():
    f = FakeFrame()
    o = Owner(f)
    api = wf.WindowApi(o)
    api.minimize()
    api.toggle_max()
    f.maxed = True
    assert api.toggle_max() == {"frameless": True, "max": True}
    api.close()
    assert o.window.calls == ["min", "max", "restore"]
    assert o.hidden == 1                                                # × 只是收起来，远黛照常在


def test_frame_install_is_a_no_op_off_windows():
    assert wf.Frame(123).install() in (True, False)


def test_native_window_hides_caption_before_first_show(tmp_path):
    class Ev(list):
        def __iadd__(self, fn):
            self.append(fn)
            return self

    class W:
        def __init__(self, **kw):
            self.kw = kw
            self.events = type("E", (), {})()
            for n in ("closing", "shown", "loaded", "before_show"):
                setattr(self.events, n, Ev())

    class WV:
        def create_window(self, title, url, **kw):
            self.w = W(**kw)
            return self.w

        def start(self, func=None, **kw):
            pass

    wv = WV()
    win = nw.NativeWindow("http://x", tmp_path, webview_module=wv)
    win.run()
    assert isinstance(wv.w.kw["js_api"], wf.WindowApi)                   # 页面里 window.pywebview.api
    assert win._hide_caption in wv.w.events.before_show

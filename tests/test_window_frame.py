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


def test_press_only_when_the_button_is_still_down():
    """12-03（#238 之后）：最大化时光标“卡住”——按键已经松开还让 Windows 进拖动，它会一直把鼠标抓着。松开了就不进。"""
    class U:
        def __init__(self, down, swap=0):
            self.down, self.swap, self.asked = down, swap, []

        def GetSystemMetrics(self, i):
            return self.swap if i == wf.SM_SWAPBUTTON else 0

        def GetAsyncKeyState(self, vk):
            self.asked.append(vk)
            return -32768 if self.down else 0
    assert wf.button_down(U(True)) is True
    assert wf.button_down(U(False)) is False
    u = U(True, swap=1)
    wf.button_down(u)
    assert u.asked == [wf.VK_RBUTTON]                                    # 左右手互换：主键是右键


def test_page_hands_drag_to_windows_only_after_moving():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")
    block = js[js.index("const winPress"):js.index('$("#winctl").addEventListener')]
    assert "e.buttons & 1" in block and "WIN.api.drag(edge)" in block
    assert block.count("WIN.api.drag(") == 1                             # 按下时不再直接拖，动了才拖


def test_old_saved_place_keeps_position_but_takes_the_new_default_size():
    """12-03：他说“窗口大小是记住的，看不出新的初始大小”。老版本记下的只用位置，大小用新默认；新版本记的原样用。"""
    assert nw.SIZE == (1280, 720)
    default = {"rect": [0, 0, 1600, 900], "max": False}                  # 新开窗口的默认大小（125% 缩放）
    old = {"rect": [300, 120, 1900, 1145], "max": False}
    assert nw.refit(old, default) == {"rect": [300, 120, 1900, 1020], "max": False, "v": nw.PLACE_V}
    assert nw.refit({"rect": [5, 6, 900, 700], "max": True}, default)["max"] is True
    mine = {"rect": [10, 10, 1110, 810], "max": False, "v": nw.PLACE_V}   # 用新默认以后他自己拖的
    assert nw.refit(mine, default) == mine
    assert nw.refit(old, None) == old


def test_cursor_is_no_longer_hidden_by_the_page():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
    css = (web / "style.css").read_text(encoding="utf-8")
    js = (web / "app.js").read_text(encoding="utf-8")
    assert "cursor: none" not in css                                     # 最大化后鼠标看不见：页面不再藏鼠标
    assert "function winProbe()" in js and 'yuandaiReport("window"' in js
    assert wf.cursor_probe(1) == {} or "error" in wf.cursor_probe(1) or "showing" in wf.cursor_probe(1)

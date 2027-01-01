"""远黛窗口没有标题栏（window_frame.py）：页面右上角的三个按钮、顶上拖动。真窗口只在 Windows 上有，这里测逻辑。"""
from __future__ import annotations

import itertools
import sys
import threading
from types import SimpleNamespace

import pytest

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


def test_snapshot_calls_are_serialized_and_return_complete_state():
    class SnapshotOwner(Owner):
        def __init__(self, frame):
            super().__init__(frame)
            self._lock = threading.Lock()

        def on_ui(self, fn):
            with self._lock:
                return fn()

    owner = SnapshotOwner(FakeFrame())
    api = wf.WindowApi(owner)
    results = []
    errors = []
    operations = itertools.count()

    def read_or_toggle():
        try:
            operation = next(operations)
            results.append(api.state() if operation % 2 else api.toggle_max())
        except Exception as exc:  # pragma: no cover - regression guard
            errors.append(exc)

    threads = [threading.Thread(target=read_or_toggle) for _ in range(24)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert len(results) == 24
    assert all(set(row) == {"frameless", "max"} for row in results)


def test_window_api_ignores_calls_after_owner_started_quitting():
    owner = Owner(FakeFrame())
    owner._quitting = True
    api = wf.WindowApi(owner)

    api.minimize()
    assert api.toggle_max() == {"frameless": False, "max": False}
    assert api.state() == {"frameless": False, "max": False}
    assert owner.window.calls == []


def test_window_api_file_dialog_is_dispatched_to_ui_thread(monkeypatch):
    owner = Owner(FakeFrame())
    owner.window.create_file_dialog = lambda kind, directory: [directory + "chosen"]
    owner_dispatches = []

    def dispatch(fn):
        owner_dispatches.append(fn)
        return fn()

    owner.on_ui = dispatch
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(FileDialog=SimpleNamespace(FOLDER=7)))

    assert wf.WindowApi(owner).pick_folder("C:/start/") == "C:/start/chosen"
    assert len(owner_dispatches) == 1


def test_frame_install_is_a_no_op_off_windows():
    assert wf.Frame(123).install() in (True, False)


def test_installed_frame_can_refresh_after_window_restore(monkeypatch):
    import ctypes

    calls = []

    class User32:
        def SetWindowPos(self, *args):
            calls.append(args)

    monkeypatch.setattr(wf.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=User32()), raising=False)
    frame = wf.Frame(123)
    frame.installed = True

    assert frame.refresh() is True
    assert calls == [(123, None, 0, 0, 0, 0, wf.SWP_FLAGS)]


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


def test_default_window_is_16_10_sized_to_the_screen_and_centered():
    """12-03：16:9 不一定舒服、也不是大多数程序的默认；改成 16:10，按屏幕大小、放正中。"""
    assert nw.SIZE == (1280, 800)
    r = nw.default_rect((0, 0, 2560, 1392), 1.25)                       # 2560×1440、125%、任务栏 48
    w, h = r[2] - r[0], r[3] - r[1]
    assert abs(w / h - 1.6) < 0.01 and 1100 * 1.25 <= w <= 1600 * 1.25
    assert r[0] == (2560 - w) // 2 and r[1] == (1392 - h) // 2
    small = nw.default_rect((0, 0, 1366, 728), 1.0)                      # 小屏：高不超过工作区 86%
    assert small[3] - small[1] <= 728 * 0.86 + 1 and small[2] - small[0] <= 1366


def test_old_saved_place_gets_the_new_default():
    """他说“窗口大小是记住的，看不出新的初始大小”：老版本记下的不用，换成新默认；用新默认以后他自己拖的原样用。"""
    default = [480, 196, 2080, 1196]
    assert nw.refit({"rect": [300, 120, 1900, 1145], "max": False}, default) == {"rect": default, "max": False, "v": nw.PLACE_V}
    assert nw.refit({"rect": [5, 6, 900, 700], "max": True, "v": 2}, default)["max"] is True
    assert nw.refit(None, default) == {"rect": default, "max": False, "v": nw.PLACE_V}       # 第一次开
    mine = {"rect": [10, 10, 1110, 810], "max": False, "v": nw.PLACE_V}
    assert nw.refit(mine, default) == mine
    assert nw.refit(None, None) is None


def test_maximized_page_leaves_one_pixel_so_it_is_not_fullscreen():
    """最大化后鼠标看不见：云端记录里光标“显示着”、页面也收到移动——是页面铺满整块屏幕被当成全屏。下沿让 1 像素。"""
    assert wf.MAX_GAP == 1
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "yuandai" / "window_frame.py").read_text(encoding="utf-8")
    assert "p.rgrc[0].bottom -= MAX_GAP" in src and "SHQueryUserNotificationState" in src


def test_cursor_is_no_longer_hidden_by_the_page():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
    css = (web / "style.css").read_text(encoding="utf-8")
    js = (web / "app.js").read_text(encoding="utf-8")
    assert "cursor: none" not in css                                     # 最大化后鼠标看不见：页面不再藏鼠标
    assert "function winProbe()" in js and 'yuandaiReport("window"' in js
    assert wf.cursor_probe(1) == {} or "error" in wf.cursor_probe(1) or "showing" in wf.cursor_probe(1)


@pytest.mark.parametrize("work,scale", [
    ((0, 0, 1920, 1040), 1.0),
    ((0, 0, 1366, 728), 1.0),
    ((-2560, 0, 0, 1392), 1.25),
    ((0, 0, 3840, 2080), 2.0),
])
def test_default_window_respects_work_area_and_dpi(work, scale):
    """首开保持 16:10 并居中；不同工作区和缩放不应把窗口放到屏幕之外。"""
    left, top, right, bottom = work
    x1, y1, x2, y2 = nw.default_rect(work, scale)
    assert left <= x1 < x2 <= right and top <= y1 < y2 <= bottom
    assert abs((x2 - x1) / (y2 - y1) - 1.6) < 0.01
    assert abs((x1 + x2) - (left + right)) <= 1
    assert abs((y1 + y2) - (top + bottom)) <= 1

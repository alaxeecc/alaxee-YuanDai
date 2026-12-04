"""桌面图标：C 远山（12-04 他挑定，“图标可以开始”）。任务栏 / 托盘 / 快捷方式 / 安装包都用它，跟着一天四时换天色。"""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from yuandai import desk_icon, desktop

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "yuandai" / "webui"


def _ico_sizes(path: Path) -> list[int]:
    b = path.read_bytes()
    n = struct.unpack("<HHH", b[:6])[2]
    return sorted((b[6 + 16 * k] or 256) for k in range(n))


def test_every_period_has_ico_tray_breathing_frames_and_sleep():
    for p in desk_icon.PERIODS:
        assert _ico_sizes(desk_icon.ico(p)) == [16, 20, 24, 32, 40, 48, 64, 128, 256], p
        assert desk_icon.tray(p).exists() and desk_icon.tray(p).name == f"yuanshan-{p}-64.png"
        frames = {desk_icon.tray(f"{p}-{k:02d}") for k in range(desktop.TrayLook.FRAMES)}
        assert len(frames) == desk_icon.FRAMES == desktop.TrayLook.FRAMES and all(f.exists() for f in frames)
    assert desk_icon.tray("night-sleep").exists()
    assert _ico_sizes(desk_icon.APP_ICO)[-1] == 256


def test_shortcut_exe_and_installer_use_the_new_icon(tmp_path):
    assert desktop.ICON_VERSION == "v14-yuanshan"           # 换了图标：老的快捷方式自动重建
    out = desktop.save_ico(tmp_path / "x.ico")
    assert out.read_bytes() == desk_icon.APP_ICO.read_bytes()
    assert 'icons" / "app.ico"' in (ROOT / "packaging" / "windows" / "art.py").read_text(encoding="utf-8")
    iss = (ROOT / "packaging" / "windows" / "yuandai.iss").read_text(encoding="utf-8-sig")
    assert "icons\\app.ico" in iss and "ie4uinit.exe" in iss


def test_tray_uses_yuanshan_breathes_and_dozes():
    pytest.importorskip("PIL")

    class Icon:
        icon = None
        title = ""
    icon = Icon()
    state = {"v": ("morning", "")}
    look = desktop.TrayLook(icon, lambda: state["v"])
    look.step()
    assert look.shown == "morning" and icon.icon.size == (64, 64)
    from PIL import Image
    assert icon.icon.tobytes() == Image.open(desk_icon.tray("morning")).convert("RGBA").tobytes()
    state["v"] = ("morning", "think")
    look.step()
    assert look.shown.startswith("morning-")
    state["v"] = ("morning", "sleep")
    look.step()
    assert look.shown == "night-sleep"


def test_trial_is_gone_and_panel_cannot_be_scrolled_by_focus():
    """12-04：在设置里换桌面图标——没效果（POST 把参数包错了，服务收到的一直是空），整张面板还往上跑了
    （藏起来的单选框被“滚进视野”，把 overflow: hidden 的面板外框滚走了）。试用撤掉，外框改成 clip，再加一道放回去。"""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    js = (WEB / "app.js").read_text(encoding="utf-8")
    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert "icon-try" not in html and "/api/icon-style" not in js and not (WEB / "icons" / "try").exists()
    assert 'id="desk-icon-card"' in html and html.count("/static/icons/desk/yuanshan-") == 4
    rule = css.split("body:not(.mode-her) .views, body:not([data-view=chat]) .views {", 1)[1].split("}", 1)[0]
    assert "overflow: clip" in rule and "overflow: hidden" not in rule
    assert '$(".views").scrollTop = 0' in js
    assert "api(\"/api/icon-style\", { method:" not in js

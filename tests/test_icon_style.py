"""桌面图标试用（icon_style.py）：12-03 他说现在的图标在桌面上不好看，让把几个方向大概做出来、在自己桌面上看效果。"""
from __future__ import annotations

import pytest

from yuandai import desktop, icon_style

PERIODS = ("night", "day", "morning", "noon")


@pytest.fixture(autouse=True)
def _file(tmp_path):
    icon_style.reset_for_tests(tmp_path / "icon-style.txt")
    yield
    icon_style.reset_for_tests(None)


def test_every_direction_has_all_four_periods_big_and_tray():
    for style in "ABCD":
        for p in PERIODS:
            assert icon_style.png(p, style=style) is not None, (style, p)
            assert icon_style.png(p, small=True, style=style) is not None, (style, p)


def test_choice_is_saved_and_tells_the_window(tmp_path):
    seen = []
    icon_style.on_change(seen.append)
    assert icon_style.current() == "" and icon_style.png("night") is None      # 不试用：用原来的图标
    assert icon_style.set_style("b") == "B" and seen == ["B"]
    assert (tmp_path / "icon-style.txt").read_text(encoding="utf-8") == "B"
    icon_style.reset_for_tests(tmp_path / "icon-style.txt")                    # 重启后还记得
    assert icon_style.current() == "B" and icon_style.png("noon").name == "B-noon.png"
    with pytest.raises(ValueError):
        icon_style.set_style("Z")


def test_tray_shows_the_trial_direction_for_this_period():
    pytest.importorskip("PIL")

    class Icon:
        icon = None
        title = ""
    icon = Icon()
    state = {"v": ("morning", "")}
    look = desktop.TrayLook(icon, lambda: state["v"])
    look.step()
    assert look.shown == "morning"
    icon_style.set_style("C")
    look.step()
    assert look.shown == "try:C:morning" and icon.icon.size == (64, 64)
    state["v"] = ("morning", "sleep")
    look.step()
    assert look.shown == "try:C:night"                                          # 睡着了：那个方向的守夜
    icon_style.set_style("")
    look.step()
    assert look.shown == "night-sleep"                                          # 换回现在的


def test_settings_page_has_the_trial_card():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
    html = (web / "index.html").read_text(encoding="utf-8")
    js = (web / "app.js").read_text(encoding="utf-8")
    assert 'id="icon-try-card"' in html and html.count('name="icon-try"') == 5
    assert '"/api/icon-style"' in js

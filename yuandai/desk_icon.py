"""远黛在桌面上的图标：C 远山（12-04 他从试用的 A～D 里挑定，design/ui/icon-yuanshan/make.py 画）。

远山如黛，晨星从山后升起；跟着一天四时换天色（守夜 / 破晓 / 晨曦 / 白昼）。
用在：任务栏 / Alt+Tab / 窗口（native_window，按时段换 .ico）、托盘（desktop.TrayLook：平常、在想事情星呼吸 12 帧、睡着了）、
远黛.exe / 安装包 / 桌面快捷方式（app.ico，固定破晓那张——Windows 不会按钟点换快捷方式的图标）。
软件里面照旧是无框的 V13 图标和动画（他定的：软件里的图标不要框）。
"""
from __future__ import annotations

from pathlib import Path

ICONS = Path(__file__).resolve().parent / "webui" / "icons"
DESK = ICONS / "desk"
APP_ICO = ICONS / "app.ico"
PERIODS = ("night", "day", "morning", "noon")
FRAMES = 12


def ico(period: str) -> Path:
    """任务栏 / 窗口用的多尺寸 .ico（16～256 每个尺寸单独画）。"""
    return DESK / f"yuanshan-{period if period in PERIODS else 'day'}.ico"


def tray(name: str) -> Path:
    """托盘 64 像素的图。name 和 TrayLook 一样：时段（"noon"）、在想事情的一帧（"noon-03"）、睡着了（"night-sleep"）。"""
    if name == "night-sleep":
        return DESK / "yuanshan-sleep-64.png"
    period, _, frame = name.partition("-")
    if frame.isdigit():
        return DESK / f"yuanshan-{period}-think-{int(frame) % FRAMES:02d}.png"
    return DESK / f"yuanshan-{period if period in PERIODS else 'day'}-64.png"

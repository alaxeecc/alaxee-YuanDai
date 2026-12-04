"""桌面图标试用（12-03 他说现在的图标在桌面上不好看，让先把几个方向“大概做出来看看效果”）。

设置里选一个方向（A 晨星 / B 月抱星 / C 远山 / D 无底，空 = 现在的图标），托盘和任务栏（窗口图标）就换成那个方向、
跟着一天四时换颜色——在他自己的桌面上看，不是看截图。挑定以后再做精、换安装包和快捷方式的图标。
图在 yuandai/webui/icons/try/（design/ui/icon-directions/make.py 生成）。选的方向记在 data/desktop/icon-style.txt。
托盘（desktop.TrayLook）每次换图前问 current()；窗口（native_window）在 on_change 里登记，换了马上换任务栏图标。
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

STYLES = {"": "现在的图标", "A": "晨星", "B": "月抱星", "C": "远山", "D": "无底"}
TRY_DIR = Path(__file__).resolve().parent / "webui" / "icons" / "try"

_lock = threading.Lock()
_cache: dict[str, str] = {}
_hooks: list[Callable[[str], None]] = []
_file: Path | None = None       # 测试里换成临时文件


def _path() -> Path:
    if _file is not None:
        return _file
    try:
        from .config import load_settings
        base = Path(load_settings().data_dir)
    except Exception:  # noqa: BLE001
        from . import paths
        base = paths.data_dir()
    return base / "desktop" / "icon-style.txt"


def current() -> str:
    with _lock:
        if "v" not in _cache:
            try:
                v = _path().read_text(encoding="utf-8").strip()
            except OSError:
                v = ""
            _cache["v"] = v if v in STYLES else ""
        return _cache["v"]


def set_style(style: str) -> str:
    style = (style or "").strip().upper()
    if style not in STYLES:
        raise ValueError(f"没有这个图标方向：{style}")
    with _lock:
        p = _path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(style, encoding="utf-8")
        except OSError:
            pass
        _cache["v"] = style
        hooks = list(_hooks)

    # 换图标放到后台线程里做，不在点选的那个请求里：12-04 他在设置里点 A～D 以后页面卡住、变黑，云端只记到点“现在的”
    # ——点新方向的请求一直没回来（换任务栏图标时等窗口线程等住了）。现在请求马上回，换不换得成另外记
    def run() -> None:
        for fn in hooks:
            try:
                fn(style)
            except Exception as e:  # noqa: BLE001 — 换不了图标不影响别的
                print(f"图标没换成：{type(e).__name__}: {e}", flush=True)
    if hooks:
        threading.Thread(target=run, daemon=True, name="icon-style").start()
    return style


def on_change(fn: Callable[[str], None]) -> None:
    with _lock:
        _hooks.append(fn)


def has_window() -> bool:
    """远黛自己的窗口登记过（任务栏图标跟着换）。"""
    with _lock:
        return bool(_hooks)


def png(period: str, small: bool = False, style: str | None = None) -> Path | None:
    """试用方向这个时段的图（small = 托盘用的 64 像素）；没在试用 / 图不在返回 None（用原来的图标）。"""
    style = current() if style is None else style
    if not style:
        return None
    p = TRY_DIR / f"{style}-{period}{'-64' if small else ''}.png"
    return p if p.exists() else None


def reset_for_tests(file: Path | None) -> None:
    global _file
    with _lock:
        _file = file
        _cache.clear()
        _hooks.clear()

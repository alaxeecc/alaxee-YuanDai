"""她的东西放在哪、第一次怎么搬过去（paths.py）。"""
from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import paths


@pytest.fixture
def win(tmp_path, monkeypatch):
    """装成 Windows：程序文件夹在 tmp/app，%LOCALAPPDATA% 是 tmp/local。"""
    app, local = tmp_path / "app", tmp_path / "local"
    app.mkdir()
    local.mkdir()
    monkeypatch.setattr(paths, "PROJECT_ROOT", app)
    monkeypatch.setattr(paths, "INSTALLED_FILE", app / "installed.json")
    monkeypatch.setattr(paths, "LEGACY_DATA", app / "data")
    monkeypatch.setattr(paths, "LEGACY_ENV", app / ".env")
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setattr(paths, "_cache", {})
    env = {"LOCALAPPDATA": str(local)}
    return app, local, env


def _old_data(app: Path) -> None:
    (app / "data" / "memory").mkdir(parents=True)
    (app / "data" / "memory" / "facts.jsonl").write_text("{}\n", encoding="utf-8")
    (app / "data" / "settings.local.yaml").write_text("provider: deepseek\n", encoding="utf-8")
    (app / ".env").write_text("DEEPSEEK_API_KEY=sk-1\n", encoding="utf-8")


def test_dev_checkout_off_windows_stays_in_project(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setattr(paths, "INSTALLED_FILE", tmp_path / "installed.json")
    monkeypatch.setattr(paths, "_cache", {})
    where = paths.locate({}, refresh=True)
    assert where["data_dir"] == paths.LEGACY_DATA and where["home"] is None and not where["moved"]


def test_override_home_never_moves(win):
    app, local, env = win
    _old_data(app)
    where = paths.locate({**env, "YUANDAI_HOME": str(local / "elsewhere")}, refresh=True)
    assert where["data_dir"] == local / "elsewhere" / "data"
    assert (app / "data" / "memory" / "facts.jsonl").exists()              # 指定了位置：老的不动


def test_first_run_moves_data_and_key(win):
    app, local, env = win
    _old_data(app)
    where = paths.locate(env, refresh=True)
    new = local / "YuanDai" / "data"
    assert where["data_dir"] == new and where["env_path"] == new / ".env" and where["moved"]
    assert (new / "memory" / "facts.jsonl").read_text(encoding="utf-8") == "{}\n"
    assert (new / ".env").read_text(encoding="utf-8").startswith("DEEPSEEK_API_KEY")
    assert not (app / ".env").exists()
    assert (app / "data" / paths.MOVED_NOTE).exists()                      # 老地方留了句话
    assert "搬到了" in (new / "logs" / "move.log").read_text(encoding="utf-8")
    # 第二次：不再搬，老启动器又在老地方写了日志也不算
    (app / "data" / "logs").mkdir()
    (app / "data" / "logs" / "launcher.log").write_text("x", encoding="utf-8")
    again = paths.locate(env, refresh=True)
    assert again["data_dir"] == new and not again["moved"]
    assert (new / "memory" / "facts.jsonl").exists()


def test_new_place_already_has_data_wins(win):
    app, local, env = win
    _old_data(app)
    new = local / "YuanDai" / "data"
    new.mkdir(parents=True)
    (new / "settings.local.yaml").write_text("provider: kimi\n", encoding="utf-8")
    where = paths.locate(env, refresh=True)
    assert where["data_dir"] == new and not where["moved"]
    assert (new / "settings.local.yaml").read_text(encoding="utf-8") == "provider: kimi\n"
    assert (app / "data" / "settings.local.yaml").exists()                 # 老的不动


def test_locked_files_keep_old_place_this_time(win, monkeypatch):
    app, local, env = win
    _old_data(app)

    def busy(a, b):
        raise PermissionError(13, "另一个程序正在使用此文件")
    monkeypatch.setattr(paths.os, "rename", busy)
    where = paths.locate(env, refresh=True)
    assert where["data_dir"] == app / "data" and where["env_path"] == app / ".env"
    assert "搬不动" in where["problem"]
    assert (app / "data" / "memory" / "facts.jsonl").exists()


def test_other_drive_copies_then_renames(win, monkeypatch):
    app, local, env = win
    _old_data(app)
    real = os.rename

    def rename(a, b):
        if Path(a) == app / "data" and Path(b) == local / "YuanDai" / "data":
            raise OSError(errno.EXDEV, "不在一个盘")
        return real(a, b)
    monkeypatch.setattr(paths.os, "rename", rename)
    where = paths.locate(env, refresh=True)
    new = local / "YuanDai" / "data"
    assert where["moved"] and (new / "memory" / "facts.jsonl").exists()
    assert (app / "data.已搬走" / "memory" / "facts.jsonl").exists()         # 老的改了名留着
    assert not (local / "YuanDai" / "data.搬家中").exists()


def test_installed_flag(win):
    app, _local, _env = win
    assert paths.installed() == {}
    (app / "installed.json").write_text('{"version": "2026.1208.1", "repo": "a/b"}', encoding="utf-8")
    assert paths.installed()["version"] == "2026.1208.1"


# ---------------------------------------------------------------- 远黛.exe（安装文件夹最上面那个带她图标的程序）

def test_launcher_exe_only_for_installed_layout(win):
    app, _local, _env = win
    assert paths.launcher_exe() is None                                      # 开发用的仓库
    (app / "installed.json").write_text('{"version": "1"}', encoding="utf-8")
    assert paths.launcher_exe() is None                                      # 老的排法：没有 远黛.exe
    (app.parent / "远黛.exe").write_bytes(b"MZ")
    assert paths.launcher_exe() == app.parent / "远黛.exe"


def test_adopt_host_points_python_back_at_pythonw(win, monkeypatch):
    """在 远黛.exe 里跑：sys.executable 换回自带的 pythonw（装组件、她跑命令照旧），兜底用的环境变量拿掉。"""
    app, _local, _env = win
    exe = app.parent / "远黛.exe"
    pyw = app / "python" / "pythonw.exe"
    pyw.parent.mkdir()
    pyw.write_bytes(b"MZ")
    env = {"YUANDAI_EXE": str(exe), "PYTHONHOME": str(app / "python"), "PYTHONPATH": "x", "OTHER": "1"}
    monkeypatch.setattr(paths.sys, "executable", str(exe))
    assert paths.hosted(env)
    assert paths.adopt_host(env) is True
    assert paths.sys.executable == str(pyw) and not paths.hosted(env)
    assert env == {"YUANDAI_EXE": str(exe), "OTHER": "1"}
    # 普通的 python（开发、老的排法）：什么都不动，他自己设的 PYTHONPATH 也不碰
    mine = {"PYTHONPATH": "mine"}
    monkeypatch.setattr(paths.sys, "executable", "C:/py/python.exe")
    assert paths.adopt_host(mine) is False and mine == {"PYTHONPATH": "mine"}


class FakeUser32:
    def __init__(self, cls: str):
        self.cls, self.posted = cls, []

    def GetClassNameW(self, hwnd, buf, n):  # noqa: N802
        buf.value = self.cls
        return len(self.cls)

    def PostMessageW(self, hwnd, msg, wp, lp):  # noqa: N802
        self.posted.append((hwnd, msg))
        return 1


def test_close_splash_only_touches_the_splash():
    u = FakeUser32(paths.SPLASH_CLASS)
    assert paths.close_splash({"YUANDAI_SPLASH": "1234"}, user32=u) and u.posted == [(1234, 0x0010)]
    other = FakeUser32("Chrome_WidgetWin_1")        # 启动画面早关了，句柄成了别的程序的窗口：不碰
    assert not paths.close_splash({"YUANDAI_SPLASH": "1234"}, user32=other) and other.posted == []
    assert not paths.close_splash({}, user32=u) and not paths.close_splash({"YUANDAI_SPLASH": "x"}, user32=u)

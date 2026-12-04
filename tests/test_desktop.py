"""桌面版：找浏览器开应用窗口、开机自动启动、托盘菜单、启动器用 pythonw。不真的开窗口、不碰真注册表。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from yuandai import desktop


def test_find_app_browser_prefers_edge(tmp_path):
    edge = tmp_path / "x86" / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    chrome = tmp_path / "pf" / "Google" / "Chrome" / "Application" / "chrome.exe"
    for f in (edge, chrome):
        f.parent.mkdir(parents=True)
        f.write_text("", encoding="utf-8")
    env = {"YD_FAKE_WINDOWS": "1", "PROGRAMFILES(X86)": str(tmp_path / "x86"), "PROGRAMFILES": str(tmp_path / "pf")}
    assert desktop.find_app_browser(env) == str(edge)
    edge.unlink()
    assert desktop.find_app_browser(env) == str(chrome)
    chrome.unlink()
    assert desktop.find_app_browser(env) is None


def test_window_command_is_an_app_window_with_own_profile(tmp_path):
    cmd = desktop.window_command("msedge.exe", "http://127.0.0.1:8765", tmp_path / "p")
    assert cmd[0] == "msedge.exe" and "--app=http://127.0.0.1:8765" in cmd
    assert f"--user-data-dir={tmp_path / 'p'}" in cmd and "--no-first-run" in cmd


def test_open_window_uses_browser_or_falls_back(tmp_path, monkeypatch):
    got = {}
    used = desktop.open_window("http://127.0.0.1:8765/world", tmp_path, popen=lambda c, **k: got.setdefault("cmd", c),
                               finder=lambda: "edge")
    assert used == "edge" and "--app=http://127.0.0.1:8765/world" in got["cmd"]
    assert (tmp_path / "desktop" / "window-profile").is_dir()
    opened = []
    monkeypatch.setattr(desktop.webbrowser, "open", opened.append)
    assert desktop.open_window("http://x", tmp_path, finder=lambda: None) == "browser" and opened == ["http://x"]


class FakeReg:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def test_autostart_on_off_and_refresh(tmp_path):
    reg = FakeReg()
    assert not desktop.autostart_on(reg)
    cmd = desktop.autostart_command("C:/p/pythonw.exe", tmp_path / "远黛.pyw")
    assert cmd == f'"C:/p/pythonw.exe" "{tmp_path / "远黛.pyw"}" --quiet'
    assert desktop.set_autostart(True, reg, cmd) is True and reg.value == cmd
    desktop.refresh_autostart(reg, cmd.replace("C:/p", "D:/new"))       # 换了文件夹：跟着改
    assert reg.value.startswith('"D:/new/pythonw.exe"')
    assert desktop.set_autostart(False, reg) is False and reg.value is None
    desktop.refresh_autostart(reg, cmd)                                  # 没开着：不会自己打开
    assert reg.value is None


def test_menu_has_open_autostart_and_quit(monkeypatch):
    monkeypatch.delenv("YUANDAI_LAUNCHER", raising=False)
    d = desktop.Desktop()
    texts = [it[0] for it in d.menu_items() if it]
    assert texts[0] == "打开远黛" and "她的房间" in texts and "开机自动启动" in texts and texts[-1] == "退出远黛"
    assert not any("重启" in t for t in texts)
    monkeypatch.setenv("YUANDAI_LAUNCHER", "1")
    assert any("重启" in it[0] for it in d.menu_items() if it)
    opened = []
    monkeypatch.setattr(desktop, "open_window", lambda url, data: opened.append(url))
    d.url = "http://127.0.0.1:8765"
    dict((it[0], it[1]) for it in d.menu_items() if it)["她的房间"]()
    assert opened == ["http://127.0.0.1:8765/?mode=her"]           # 同一个界面里的房间，不是旧的 /world 页面


def test_tray_action_never_blocks_or_raises_in_the_tray(capsys):
    """用户反馈“托盘区右键打开房间卡死闪退”：菜单动作放到别的线程，出错只写日志。"""
    import threading as th
    import time as tm
    gate = th.Event()
    started = tm.time()
    t = desktop.tray_action("慢的", lambda: gate.wait(5))
    assert tm.time() - started < 0.5                                  # 托盘没被卡住
    gate.set()
    t.join(2)

    def boom():
        raise RuntimeError("Main window failed to start")
    desktop.tray_action("她的房间", boom).join(2)
    assert "托盘里点“她的房间”出错了" in capsys.readouterr().out


def test_icon_draws():
    pytest.importorskip("PIL")
    img = desktop.make_icon(64)
    assert img.size == (64, 64) and img.getpixel((32, 4))[3] == 255 and img.getpixel((0, 0))[3] == 0


def test_server_runs_in_background_and_quits(tmp_path, monkeypatch):
    """真的在后台起服务（换个端口），能连上，退出后线程结束。"""
    monkeypatch.chdir(tmp_path)
    mark = tmp_path / "logs" / "quit-requested"
    monkeypatch.setattr(desktop, "quit_mark", lambda: mark)
    d = desktop.Desktop(port=18765, quiet=True)
    assert d.start_server() is None
    import httpx
    assert httpx.get(d.url + "/api/ping", timeout=5).status_code == 200
    again = desktop.Desktop(port=18765, quiet=True)                     # 再开一个：认出已经在运行
    assert again.start_server() == d.url
    d.quit()
    d.wait()
    assert d.exit_code == 0
    assert mark.read_text(encoding="utf-8") == "quit"                    # 记下了：这次退出是你要的


def _launcher(monkeypatch, tmp_path, codes):
    """跑启动器（桌面版），远黛依次以 codes 里的代码退出；返回 (启动器结果, 弹框文字, 启动次数)。"""
    import launch
    mark = tmp_path / "quit-requested"
    monkeypatch.setattr(launch, "quit_mark", lambda: mark)
    monkeypatch.setattr(launch, "venv_python", lambda: Path(sys.executable))
    monkeypatch.setattr(launch, "venv_pythonw", lambda: Path("pythonw.exe"))
    monkeypatch.setattr(launch, "install_voice", lambda py: None)
    monkeypatch.setattr(launch, "install_window", lambda py: None)   # 不然在 Windows 上真的去装 pywebview
    monkeypatch.setattr(launch, "ensure_requirements", lambda py, desktop: True)
    monkeypatch.setattr(launch, "launcher_changed", lambda: False)
    monkeypatch.setattr(launch, "note", lambda text: None)
    popups, runs = [], []

    def call(cmd, **kw):
        intent, code = codes[len(runs)]
        runs.append(cmd)
        if intent:
            mark.write_text(intent, encoding="utf-8")
        return code

    monkeypatch.setattr(launch.subprocess, "call", call)
    monkeypatch.setattr(launch, "show_error", popups.append)
    return launch.main(["--desktop"]), popups, len(runs)


def test_tray_quit_that_crashes_at_the_end_is_not_reported(monkeypatch, tmp_path):
    """用户反馈：托盘右键“退出远黛”每次都弹“远黛意外退出了（代码 3221225477）”。
    退出是他点的：最后一刻崩了也不弹框；重启同理，照样重启。"""
    crash = 3221225477
    assert _launcher(monkeypatch, tmp_path, [("quit", crash)]) == (0, [], 1)
    assert _launcher(monkeypatch, tmp_path, [("restart", crash), ("quit", 0)]) == (0, [], 2)
    # 没点退出、自己崩的：照样告诉他
    code, popups, _ = _launcher(monkeypatch, tmp_path, [(None, crash)])
    assert code == crash and "意外退出" in popups[0]


def test_stale_quit_mark_does_not_hide_a_real_crash(monkeypatch, tmp_path):
    import os
    import time

    import launch
    mark = tmp_path / "quit-requested"
    monkeypatch.setattr(launch, "quit_mark", lambda: mark)
    mark.write_text("quit", encoding="utf-8")
    old = time.time() - 600
    os.utime(mark, (old, old))
    assert launch.requested_exit() is None and not mark.exists()


def test_launcher_desktop_uses_pythonw_without_window(monkeypatch, tmp_path):
    import launch
    calls = []
    monkeypatch.setattr(launch, "venv_python", lambda: Path(sys.executable))
    monkeypatch.setattr(launch, "venv_pythonw", lambda: Path("pythonw.exe"))
    monkeypatch.setattr(launch, "install_voice", lambda py: None)
    monkeypatch.setattr(launch, "install_window", lambda py: None)   # 不然在 Windows 上真的去装 pywebview
    digest = __import__("hashlib").sha256(launch.REQUIREMENTS.read_bytes()).hexdigest()
    stamp = tmp_path / "stamp"
    stamp.write_text(digest, encoding="utf-8")
    monkeypatch.setattr(launch, "STAMP", stamp)
    monkeypatch.setattr(launch.subprocess, "call", lambda cmd, **k: calls.append((cmd, k)) or 0)
    assert launch.main(["--desktop"]) == 0
    cmd, kw = calls[0]
    assert cmd[0] == "pythonw.exe" and cmd[1:] == ["-m", "yuandai", "--desktop"]
    calls.clear()
    assert launch.main([]) == 0
    assert calls[0][0][0] == sys.executable


def test_shortcut_points_at_pythonw_explicitly(tmp_path):
    """快捷方式写明用哪个 pythonw 打开 远黛.pyw：不靠 .pyw 文件关联（没关联时双击 .pyw 毫无反应）。"""
    s = desktop.shortcut_script(r"C:\A'b\.venv\Scripts\pythonw.exe", r'"C:\远黛\远黛.pyw"', r"C:\远黛", r"C:\远黛\i.ico")
    assert "GetFolderPath('Desktop')" in s and "GetFolderPath('Programs')" in s
    assert r"$l.TargetPath = 'C:\A''b\.venv\Scripts\pythonw.exe'" in s       # 单引号转义
    assert r"""$l.Arguments = '"C:\远黛\远黛.pyw"'""" in s and r"'C:\远黛\i.ico,0'" in s


def test_install_shortcuts_runs_powershell_with_encoded_script(tmp_path):
    import base64
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "C:\\Users\\a\\Desktop\\远黛.lnk\nC:\\x\\Programs\\远黛.lnk\n", ""

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return R()

    made = desktop.install_shortcuts("pyw.exe", tmp_path / "远黛.pyw", tmp_path / "data", run=run)
    assert made == ["C:\\Users\\a\\Desktop\\远黛.lnk", "C:\\x\\Programs\\远黛.lnk"]
    assert (tmp_path / "data" / "desktop" / f"yuandai-{desktop.ICON_VERSION}.ico").stat().st_size > 0
    script = base64.b64decode(seen["cmd"][-1]).decode("utf-16-le")
    assert seen["cmd"][0] == "powershell" and "'pyw.exe'" in script and "远黛.pyw" in script

    R.returncode, R.stdout, R.stderr = 1, "", "拒绝访问"
    with pytest.raises(RuntimeError, match="拒绝访问"):
        desktop.install_shortcuts("pyw.exe", tmp_path / "远黛.pyw", tmp_path / "data", run=run)


def test_launcher_setup_desktop_installs_then_starts(monkeypatch, tmp_path):
    import launch
    calls = []
    monkeypatch.setattr(launch, "ensure_requirements", lambda py, desktop=False: True)
    monkeypatch.setattr(launch, "install_voice", lambda py: None)
    monkeypatch.setattr(launch, "install_window", lambda py: None)   # 不然在 Windows 上真的去装 pywebview
    monkeypatch.setattr(launch.subprocess, "run", lambda cmd, **k: calls.append(("run", cmd)) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(launch.subprocess, "Popen", lambda cmd, **k: calls.append(("popen", cmd)))
    assert launch.setup_desktop(tmp_path / "py") == 0
    assert calls[0][0] == "run" and calls[0][1][-2:] == ["yuandai.desktop", "--install"]
    assert calls[1][0] == "popen" and calls[1][1][-1].endswith("远黛.pyw")


def test_window_has_no_unsupported_flag_and_media_is_preallowed(tmp_path):
    """--use-fake-ui-for-media-stream 会让 Edge 挂一条安全提示：去掉，改成在专用资料文件夹里预先允许麦克风。"""
    import json
    cmd = desktop.window_command("msedge.exe", "http://127.0.0.1:8765", tmp_path / "p")
    assert not any("fake-ui" in c for c in cmd)
    pref = tmp_path / "p" / "Default" / "Preferences"
    pref.parent.mkdir(parents=True)
    pref.write_text(json.dumps({"browser": {"x": 1}}), encoding="utf-8")
    assert desktop.allow_media(tmp_path / "p", "http://127.0.0.1:8765/world")
    data = json.loads(pref.read_text(encoding="utf-8"))
    assert data["browser"] == {"x": 1}
    ex = data["profile"]["content_settings"]["exceptions"]
    assert ex["media_stream_mic"]["http://127.0.0.1:8765,*"]["setting"] == 1
    assert ex["media_stream_camera"]["http://127.0.0.1:8765,*"]["setting"] == 1
    pref.write_text("{坏的", encoding="utf-8")
    assert desktop.allow_media(tmp_path / "p", "http://127.0.0.1:8765") is False


def test_shortcuts_rebuilt_once_when_icon_changes(tmp_path):
    """以前建过快捷方式（有旧图标文件）：换了图标后启动时重建一次；没建过的不自作主张去建。"""
    calls = []
    assert desktop.refresh_shortcuts(tmp_path, install=lambda data_dir: calls.append(data_dir)) is False   # 从没建过
    folder = tmp_path / "desktop"
    folder.mkdir()
    (folder / "yuandai.ico").write_bytes(b"old")
    def fake_install(data_dir):
        calls.append(data_dir)
        desktop.save_ico(folder / f"yuandai-{desktop.ICON_VERSION}.ico")
    assert desktop.refresh_shortcuts(tmp_path, install=fake_install) is True
    assert calls == [tmp_path] and not (folder / "yuandai.ico").exists()
    assert desktop.refresh_shortcuts(tmp_path, install=fake_install) is False   # 已经是新图标：不再重建


def test_hang_watch_notes_slow_or_dead_server_and_never_raises(capsys):
    from yuandai.desktop import HangWatch
    t = iter([0.0, 0.2, 10.0, 17.5, 20.0, 20.1])
    answers = iter([True, True, False])
    w = HangWatch("http://127.0.0.1:1", ping=lambda: next(answers), clock=lambda: next(t), out=object())
    assert w.once() == 0.2 and w.slow_count == 0               # 正常：不记
    assert w.once() == 7.5 and w.slow_count == 1               # 慢：记一行
    w.once()                                                   # 没回答：也记
    out = capsys.readouterr().out
    assert "回答得很慢（7.5 秒）" in out and "没回答" in out and w.slow_count == 2
    assert w.check_window() is None                            # 没有窗口 / 不是 Windows：不判断


def test_hang_watch_arms_faulthandler_with_a_real_file(tmp_path):
    from yuandai.desktop import HangWatch
    log = open(tmp_path / "desktop.log", "w", encoding="utf-8")
    w = HangWatch("http://127.0.0.1:1", ping=lambda: True, out=log, limit=30)
    assert w.once() < 1                                        # 闹钟定上又取消：不会写出线程信息
    log.close()
    assert "Thread" not in (tmp_path / "desktop.log").read_text(encoding="utf-8")


def _instance(tmp_path, pid=4242, port=8765):
    from yuandai.desktop import write_instance
    write_instance(tmp_path, port)
    p = tmp_path / "desktop" / "instance.json"
    import json as _j
    d = _j.loads(p.read_text(encoding="utf-8"))
    d["pid"] = pid
    p.write_text(_j.dumps(d), encoding="utf-8")


def test_previous_instance_that_answers_is_left_alone(tmp_path):
    from yuandai.desktop import settle_previous
    _instance(tmp_path)
    pings = iter([False, False, True])         # 刚重启、正忙：前两次没回答，第三次回答了
    killed = []
    out = settle_previous(tmp_path, ping=lambda port: next(pings), alive=lambda pid: True, kill=killed.append,
                          sleep=lambda s: None, wait=30)
    assert out == "alive" and killed == []


def test_previous_instance_that_never_answers_is_ended_not_doubled(tmp_path, capsys):
    from yuandai.desktop import settle_previous
    _instance(tmp_path)
    state = {"alive": True}
    out = settle_previous(tmp_path, ping=lambda port: False, alive=lambda pid: state["alive"],
                          kill=lambda pid: state.update(alive=False), port_free=lambda port: True,
                          sleep=lambda s: None, wait=0)
    assert out == "killed" and "像是卡死了" in capsys.readouterr().out


def test_no_or_dead_previous_instance_does_nothing(tmp_path):
    from yuandai.desktop import clear_instance, settle_previous, write_instance
    assert settle_previous(tmp_path, ping=lambda p: False, alive=lambda pid: True, kill=lambda pid: 1 / 0) == "none"
    _instance(tmp_path)
    assert settle_previous(tmp_path, ping=lambda p: False, alive=lambda pid: False, kill=lambda pid: 1 / 0) == "none"
    write_instance(tmp_path, 8765)                 # 自己写的，退出时自己清掉；别人的不清
    clear_instance(tmp_path)
    assert not (tmp_path / "desktop" / "instance.json").exists()
    _instance(tmp_path)
    clear_instance(tmp_path)
    assert (tmp_path / "desktop" / "instance.json").exists()


def test_icon_period_follows_the_day():
    assert [desktop.icon_period(h) for h in (0, 4, 5, 6, 7, 9, 10, 16, 17, 18, 19, 23)] == [
        "night", "night", "day", "day", "morning", "morning", "noon", "noon", "day", "day", "night", "night"]


def test_four_period_icons_exist():
    for p in ("night", "day", "morning", "noon"):
        for name in (f"icon-{p}.svg", f"icon-{p}-think.svg", f"icon-{p}-small.svg", f"icon-{p}-small-64.png", f"icon-{p}.ico"):
            assert (desktop.ICON_DIR / name).exists(), name
        assert len(list((desktop.ICON_DIR / "tray").glob(f"{p}-*.png"))) == desktop.TrayLook.FRAMES
    for name in ("icon-day-rise.svg", "icon-night-sleep.svg", "icon-night-sleep-small.svg", "icon-night-sleep-small-64.png"):
        assert (desktop.ICON_DIR / name).exists(), name


def test_tray_look_breathes_when_thinking_and_dozes_when_asleep():
    pytest.importorskip("PIL")

    class Icon:
        icon = None
        title = ""
        changes = 0

        def __setattr__(self, k, v):
            if k == "icon":
                type(self).changes += 1
            object.__setattr__(self, k, v)

    icon = Icon()
    state = {"v": ("noon", "")}
    look = desktop.TrayLook(icon, lambda: state["v"])
    assert look.step() == 2.0 and look.shown == "noon" and icon.title.endswith("在家")
    look.step()
    assert Icon.changes == 1                      # 没变就不重设图标
    state["v"] = ("noon", "think")
    waits = [look.step() for _ in range(13)]
    assert all(abs(w - look.CYCLE / look.FRAMES) < 1e-9 for w in waits)
    assert look.shown.startswith("noon-") and icon.title.endswith("在想事情") and Icon.changes == 14
    state["v"] = ("noon", "sleep")
    look.step()
    assert look.shown == "night-sleep" and icon.title.endswith("睡着了")

    def boom():
        raise RuntimeError("x")
    look.look = boom
    look.step()                                   # 出错只是按时间选，不抛


def test_installed_build_uses_launcher_exe(tmp_path, monkeypatch):
    """装好的远黛：开机自动启动指向安装文件夹最上面的 远黛.exe；快捷方式归安装包管，这里不再用 PowerShell 重建。"""
    from yuandai import paths
    exe = tmp_path / "远黛.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(paths, "launcher_exe", lambda: exe)
    monkeypatch.setattr(paths, "installed", lambda: {"version": "2026.1202.1337"})
    assert desktop.autostart_command() == f'"{exe}" --quiet'
    folder = tmp_path / "desktop"
    folder.mkdir()
    (folder / "yuandai.ico").write_bytes(b"old")
    calls = []
    assert desktop.refresh_shortcuts(tmp_path, install=lambda data_dir: calls.append(data_dir)) is False and not calls

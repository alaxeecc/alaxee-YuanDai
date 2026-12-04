"""远黛桌面版：不用开浏览器、不用开黑色窗口。

- 远黛在后台运行；屏幕右下角的托盘里有她的图标（粉色圆点）。双击图标或点“打开远黛”，弹出远黛自己的程序窗口
  （native_window.py：深色标题栏，没有浏览器的菜单和右键；装不上时退回 Edge 的“应用窗口”）。
  关掉窗口远黛不退出，她照常在家里过日子；要退出就在托盘菜单里点“退出远黛”（窗口一起关掉）。
- 托盘菜单里可以勾“开机自动启动”（写进当前用户的“启动”注册表项，不需要管理员权限；开机时只在托盘里，不弹窗口）。
- 网页上点“立即重启”（更新以后）照常能用：退出码交给启动器（launch.py），它重新启动远黛，窗口里的页面自己刷新。

双击仓库里的 远黛.pyw 打开（它调用 launch.py --desktop：没有运行环境时先装好）。
也可以：.venv\\Scripts\\pythonw -m yuandai --desktop
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "远黛.pyw"
APP_NAME = "远黛"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "YuanDai"
PINK = (233, 163, 180)          # 和房间里的丝绒粉一样（#e9a3b4）


# ---------------------------------------------------------------- 程序窗口

def find_app_browser(env: dict | None = None, exists=os.path.isfile) -> str | None:
    """能开“应用窗口”的浏览器（Edge 优先，Windows 11 都自带；其次 Chrome）。找不到是 None。"""
    real = env is None
    env = env if env is not None else dict(os.environ)
    if sys.platform == "win32" or env.get("YD_FAKE_WINDOWS") == "1":
        bases = [env.get("PROGRAMFILES(X86)") or env.get("ProgramFiles(x86)"), env.get("PROGRAMFILES")
                 or env.get("ProgramFiles"), env.get("LOCALAPPDATA")]
        rel = [("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe")]
        for parts in rel:
            for b in bases:
                if b:
                    p = os.path.join(b, *parts)
                    if exists(p):
                        return p
        if not real:
            return None                  # 传进来的环境（测试/模拟）不查真注册表
        for exe in ("msedge.exe", "chrome.exe"):
            p = _app_path(exe)
            if p and exists(p):
                return p
        return None
    for name in ("microsoft-edge", "microsoft-edge-stable", "google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _app_path(exe: str) -> str | None:
    try:
        import winreg  # type: ignore
    except ImportError:
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                return str(winreg.QueryValue(k, None))
        except OSError:
            continue
    return None


def window_command(browser: str, url: str, profile: Path, size: tuple[int, int] = (1180, 860)) -> list[str]:
    """应用窗口的命令。单独的用户资料文件夹：和你平时用的 Edge 分开（不混书签和登录），麦克风只问这一个窗口。"""
    return [browser, f"--app={url}", f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}",
            "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
    # 不用 --use-fake-ui-for-media-stream：Edge 会在窗口顶上挂一条“不受支持的命令行标志”的安全提示。
    # 麦克风改成事先在这个资料文件夹里写好“允许”（allow_media），写不进去最多就是第一次问一下。


def allow_media(profile: Path, url: str) -> bool:
    """在远黛窗口专用的资料文件夹里，预先允许远黛的地址用麦克风和摄像头（Chromium 的站点权限设置）。"""
    import json
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    pref = Path(profile) / "Default" / "Preferences"
    try:
        data = json.loads(pref.read_text(encoding="utf-8")) if pref.exists() else {}
        if not isinstance(data, dict):
            data = {}
        ex = data.setdefault("profile", {}).setdefault("content_settings", {}).setdefault("exceptions", {})
        changed = False
        for kind in ("media_stream_mic", "media_stream_camera"):
            slot = ex.setdefault(kind, {})
            key = f"{origin},*"
            if (slot.get(key) or {}).get("setting") != 1:
                slot[key] = {"setting": 1, "last_modified": "13300000000000000"}
                changed = True
        if changed:
            pref.parent.mkdir(parents=True, exist_ok=True)
            pref.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False


def window_profile(data_dir: Path) -> Path:
    return Path(data_dir) / "desktop" / "window-profile"


def close_app_windows(profile: Path, run=subprocess.run) -> bool:
    """关掉用远黛专用资料文件夹打开的 Edge / Chrome 应用窗口（托盘里点“退出远黛”时）。
    先像点 × 一样请它关（下次打开不会提示“意外关闭”），1.5 秒后还在的再结束掉。只认远黛自己的资料文件夹，不碰你平时的浏览器。"""
    if sys.platform != "win32":
        return False
    p = str(profile).replace("'", "''")
    find = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | "
            f"Where-Object {{ $_.CommandLine -and $_.CommandLine.Contains('{p}') }}")
    script = (f"$ps = @({find}); if ($ps.Count -eq 0) {{ exit 0 }}; "
              "foreach ($x in $ps) { $g = Get-Process -Id $x.ProcessId -ErrorAction SilentlyContinue; "
              "if ($g -and $g.MainWindowHandle -ne 0) { [void]$g.CloseMainWindow() } }; "
              "Start-Sleep -Milliseconds 1500; "
              f"foreach ($x in @({find})) {{ Stop-Process -Id $x.ProcessId -Force -ErrorAction SilentlyContinue }}")
    try:
        run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception as e:  # noqa: BLE001
        print(f"关应用窗口没成功：{e}", flush=True)
        return False


def open_window(url: str, data_dir: Path, popen=subprocess.Popen, finder=find_app_browser) -> str:
    """打开远黛的窗口。返回用什么打开的（给日志 / 测试看）。"""
    browser = finder()
    if browser:
        profile = window_profile(data_dir)
        profile.mkdir(parents=True, exist_ok=True)
        allow_media(profile, url)
        try:
            popen(window_command(browser, url, profile), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, close_fds=True)
            print(f"打开窗口：{browser} --app={url}", flush=True)
            return browser
        except OSError as e:
            print(f"用 {browser} 打开窗口失败：{e}，改用默认浏览器", flush=True)
    else:
        print("没找到 Edge / Chrome，用默认浏览器打开", flush=True)
    webbrowser.open(url)
    return "browser"


# ---------------------------------------------------------------- 开机自动启动

def autostart_command(pythonw: str | None = None, entry: Path = ENTRY) -> str:
    """开机时运行的命令：装好的远黛用 远黛.exe；git 拿下来的用运行环境里的 pythonw（没有窗口）打开 远黛.pyw。
    --quiet = 只在托盘里，不弹窗口。"""
    from . import paths
    exe = paths.launcher_exe() if pythonw is None else None
    if exe is not None:
        return f'"{exe}" --quiet'
    if pythonw is None:
        exe = Path(sys.executable)
        cand = exe.with_name("pythonw.exe")
        pythonw = str(cand if cand.exists() else exe)
    return f'"{pythonw}" "{entry}" --quiet'


class WinRegistry:
    """当前用户的“启动”注册表项（HKCU\\...\\Run）。测试里换成假的。"""

    def get(self) -> str | None:
        import winreg  # type: ignore
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                return str(winreg.QueryValueEx(k, RUN_VALUE)[0])
        except OSError:
            return None

    def set(self, value: str | None) -> None:
        import winreg  # type: ignore
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if value is None:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except OSError:
                    pass
            else:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, value)


def autostart_on(reg=None) -> bool:
    reg = reg or WinRegistry()
    try:
        return bool(reg.get())
    except Exception:  # noqa: BLE001
        return False


def set_autostart(on: bool, reg=None, command: str | None = None) -> bool:
    """打开 / 关掉开机自动启动。返回现在的状态。"""
    reg = reg or WinRegistry()
    reg.set((command or autostart_command()) if on else None)
    return autostart_on(reg)


def refresh_autostart(reg=None, command: str | None = None) -> None:
    """已经开着自动启动、但路径变了（例如换了文件夹、重建了运行环境）：改成现在的。"""
    reg = reg or WinRegistry()
    try:
        old = reg.get()
        new = command or autostart_command()
        if old and old != new:
            reg.set(new)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- 托盘图标

ICON_DIR = ROOT / "yuandai" / "webui" / "icons"
ICON_VERSION = "v13-pink"      # 换了图标就改这个：快捷方式会自动重建，桌面上的图标跟着换


def icon_period(hour: int) -> str:
    """图标跟着一天走（和网页里一样）：守夜 19–5 点、破晓 5–7 点和傍晚 17–19 点、晨曦 7–10 点、白昼 10–17 点。
    文件名里破晓沿用原来的 day。"""
    if hour >= 19 or hour < 5:
        return "night"
    if hour < 7 or hour >= 17:
        return "day"
    return "morning" if hour < 10 else "noon"


def make_icon(size: int = 64, busy: bool = False, night: bool = False, period: str | None = None):
    """托盘图标：和窗口里一样的远黛图标（粉色版的静止画面）；图标文件不在时退回画一个粉色月牙。
    period 给了就用那个时段（night / day / morning / noon），不给按 night 选守夜或破晓。"""
    from PIL import Image, ImageDraw

    # 托盘里只有 16–24 像素：用只留月牙和晨星的小图标，不然会糊成一团
    kind = period or ('night' if night else 'day')
    src = ICON_DIR / (f"icon-{kind}-small-64.png" if size <= 64 else f"icon-{kind}-256.png")
    pad = max(1, size // 16)
    try:
        img = Image.open(src).convert("RGBA").resize((size, size), Image.LANCZOS)
        if busy:
            d = ImageDraw.Draw(img)
            dot = size * 0.13
            d.ellipse((size - 2 * dot - pad, pad, size - pad, pad + 2 * dot), fill=(255, 240, 120, 255))
        return img
    except OSError:
        pass
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((pad, pad, size - pad, size - pad), fill=PINK + (255,))
    r = size * 0.28
    cx, cy = size * 0.5, size * 0.5
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 255))
    off = r * 0.55
    d.ellipse((cx - r + off, cy - r - off * 0.35, cx + r + off, cy + r - off * 0.35), fill=PINK + (255,))
    if busy:
        dot = size * 0.13
        d.ellipse((size - 2 * dot - pad, pad, size - pad, pad + 2 * dot), fill=(255, 240, 120, 255))
    return img


# ---------------------------------------------------------------- 运行

def quit_mark() -> Path:
    """退出 / 重启是你要的：先在这里记一笔。万一退出的最后一刻出错（Windows 上关掉时偶尔会），
    启动器看到这一笔就知道不是意外，不再弹“远黛意外退出了”。路径和 launch.py 一致。"""
    from . import paths
    return paths.logs_dir() / "quit-requested"


def mark_quit(intent: str) -> None:
    from . import paths
    # 搬家那一次：还在跑的是老启动器（它看程序文件夹里的 data\logs），两个地方都记一笔
    marks = [quit_mark()]
    if paths.data_dir() != paths.LEGACY_DATA and (paths.LEGACY_DATA / "logs").is_dir():
        marks.append(paths.LEGACY_DATA / "logs" / "quit-requested")
    for p in marks:
        try:
            if True:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(intent, encoding="utf-8")
        except OSError:
            pass


def pid_alive(pid: int, started: float = 0.0) -> bool:
    """这个进程还在不在，而且是 Python（远黛）——进程号会被别的程序重用，不能只看号：
    给了 started（它记下的启动时间）时，进程要在那之前就已经开着，否则是后来别的程序用了同一个号。"""
    if not pid or pid == os.getpid():
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                code = wintypes.DWORD()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:   # STILL_ACTIVE
                    return False
                if started:
                    ft = [wintypes.FILETIME() for _ in range(4)]
                    if k32.GetProcessTimes(h, *[ctypes.byref(f) for f in ft]):
                        created = ((ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime) / 1e7 - 11644473600
                        if created > started + 5:
                            return False
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    return "python" in os.path.basename(buf.value).lower()
                return True
            finally:
                k32.CloseHandle(h)
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


INSTANCE_WAIT = 30.0     # 上一个远黛还开着但不回答：最多等它这么久，再判断它卡死了


def settle_previous(data_dir: Path, ping=None, alive=pid_alive, kill=None, port_free=None,
                    wait: float = INSTANCE_WAIT, sleep=time.sleep) -> str:
    """开新的远黛之前，看看上一个还在不在（data/desktop/instance.json 记着它的进程号和端口）：
    - 不在了 / 正常回答：什么都不做（正常回答的话，后面会直接请它把窗口拿出来，不开第二个）；
    - 还在但一直不回答（卡死了）：把它（连同它的窗口内核）结束掉，再开新的。
    以前它只等 1 秒：刚重启、正忙的远黛来不及回答，就会再开一个，两个远黛抢同一份数据和同一个窗口内核，
    窗口显示出来了却点什么都没反应，过一会儿闪退（用户的日志里 11:59 那次就是这样，第二个开在了 8766）。
    返回 "none" / "alive" / "killed" / "stuck"（关不掉）。"""
    from . import server as srv
    ping = ping or (lambda port: srv._ping(port, timeout=5))
    kill = kill or srv._kill
    port_free = port_free or (lambda port: srv._port_free("127.0.0.1", port))
    path = data_dir / "desktop" / "instance.json"
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
        pid, port = int(info.get("pid") or 0), int(info.get("port") or 0)
        started = float(info.get("started") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return "none"
    if alive is pid_alive:
        alive = lambda p: pid_alive(p, started)  # noqa: E731
    if not alive(pid):
        return "none"
    end = time.monotonic() + wait
    while True:
        if port and ping(port):
            return "alive"
        if not alive(pid):
            return "none"
        if time.monotonic() >= end:
            break
        sleep(1.0)
    print(f"上一个远黛（进程 {pid}，端口 {port}）{wait:.0f} 秒没回答，像是卡死了：把它关掉再打开新的", flush=True)
    kill(pid)
    for _ in range(80):
        if not alive(pid) and (not port or port_free(port)):
            return "killed"
        sleep(0.1)
    return "stuck"


def write_instance(data_dir: Path, port: int) -> None:
    try:
        d = data_dir / "desktop"
        d.mkdir(parents=True, exist_ok=True)
        (d / "instance.json").write_text(json.dumps({"pid": os.getpid(), "port": port, "started": time.time()}),
                                         encoding="utf-8")
    except OSError:
        pass


def clear_instance(data_dir: Path) -> None:
    try:
        path = data_dir / "desktop" / "instance.json"
        if int(json.loads(path.read_text(encoding="utf-8")).get("pid") or 0) == os.getpid():
            path.unlink()
    except (OSError, ValueError, TypeError, AttributeError):
        pass


class Desktop:
    """后台跑远黛的服务 + 托盘图标。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765, quiet: bool = False):
        self.host, self.port, self.quiet = host, port, quiet
        self.server = None
        self.app = None
        self.url = ""
        self.icon = None
        self.exit_code = 0
        self._thread: threading.Thread | None = None
        self.native = None                 # 远黛自己的窗口（native_window.NativeWindow）；没有就用 Edge 应用窗口
        self._edge_used = False

    # -- 服务
    def start_server(self) -> str | None:
        """启动服务（后台线程）。已经有同一版本的远黛在运行：返回它的地址，不再启动。"""
        import uvicorn

        from . import server as srv

        try:
            settle_previous(self.data_dir())        # 上一个还开着：等它回答；卡死了就关掉，不开第二个
        except Exception:  # noqa: BLE001
            pass
        chosen, existing, _old = srv.choose_port(self.host, self.port)
        if existing:
            return existing
        from . import mcp_client
        mcp_client.OAUTH_PORT = chosen          # 网页登录跳回这个端口
        self.app = srv.create_app()
        self.server = uvicorn.Server(uvicorn.Config(self.app, host=self.host, port=chosen, log_level="warning",
                                                    timeout_graceful_shutdown=5))   # 网页还连着也最多等 5 秒
        self.app.state.uvicorn_server = self.server
        self.app.state.desktop_show = self.open          # 再双击一次图标：让这个远黛把窗口拿出来
        if getattr(self.app.state, "yd", None) is not None:
            self.app.state.yd.desktop_notify = self.notify   # 到点说的事：右下角弹通知（窗口关着也看得到）
        self.url = f"http://127.0.0.1:{chosen}"
        self._thread = threading.Thread(target=self._serve, name="yuandai-server", daemon=True)
        self._thread.start()
        for _ in range(300):                       # 最多等 30 秒
            if srv._ping(chosen):
                break
            if not self._thread.is_alive():
                raise RuntimeError("远黛的服务没能启动，看 data/logs/desktop.log")
            time.sleep(0.1)
        write_instance(self.data_dir(), chosen)    # 下次双击时知道这个远黛是谁、在哪个端口
        return None

    def _serve(self) -> None:
        try:
            self.server.run()
        finally:
            from .server import RESTART_CODE
            self.exit_code = RESTART_CODE if getattr(self.app.state, "exit_code", 0) == RESTART_CODE else 0
            mark_quit("restart" if self.exit_code == RESTART_CODE else "quit")
            if self.native is not None:
                self.native.quit()                 # 服务停了：窗口也关掉（主线程接着收尾）
            if self.icon is not None:
                try:
                    self.icon.stop()               # 服务停了（重启 / 被新版本替换）：托盘也退出
                except Exception:  # noqa: BLE001
                    pass

    def data_dir(self) -> Path:
        try:
            from .config import load_settings
            return Path(load_settings().data_dir)
        except Exception:  # noqa: BLE001
            from . import paths
            return paths.data_dir()

    # -- 托盘动作
    def notify(self, text: str) -> None:
        """右下角弹一条通知（Windows 的托盘通知最多显示两百多字）。"""
        if self.icon is not None:
            text = " ".join(str(text or "").split())
            self.icon.notify(text if len(text) <= 200 else text[:199] + "…", APP_NAME)

    def open(self, mode: str = "") -> None:
        """打开窗口；mode="her" 直接到“她的房间”（同一个界面里的房间，不是旧的 /world 页面）。"""
        if self.native is not None and self.native.window is not None:
            self.native.show(mode)
            return
        self._edge_used = True
        open_window(self.url + (f"/?mode={mode}" if mode else ""), self.data_dir())

    def quit(self) -> None:
        if getattr(self, "tray_look", None) is not None:
            self.tray_look.stop()
        if getattr(self.app, "state", None) is None or getattr(self.app.state, "exit_code", 0) == 0:
            mark_quit("quit")
        st = getattr(getattr(self.app, "state", None), "yd", None)
        if getattr(st, "brain", None) is not None:
            # 先关本机模型（马上就关，不等网页断开）：等收尾超过 15 秒远黛会被直接结束，模型就留在显存里了
            threading.Thread(target=st.brain.shutdown, daemon=True, name="brain-shutdown").start()
        if self.server is not None:
            self.server.should_exit = True
        if self.native is not None:
            self.native.quit()
        if self._edge_used:
            self._edge_used = False
            threading.Thread(target=close_app_windows, args=(window_profile(self.data_dir()),), daemon=True).start()
        if self.icon is not None:
            self.icon.stop()

    def restart(self) -> None:
        from .server import RESTART_CODE
        if self.app is not None and os.environ.get("YUANDAI_LAUNCHER") == "1":
            self.app.state.exit_code = RESTART_CODE
        self.quit()

    def menu_items(self):
        """托盘菜单：(文字, 动作, 是否默认, 勾选状态函数或 None)。抽出来方便测试。"""
        items = [
            ("打开远黛", lambda: self.open(), True, None),
            ("她的房间", lambda: self.open("her"), False, None),
            None,
            ("开机自动启动", self.toggle_autostart, False, lambda: autostart_on()),
        ]
        if os.environ.get("YUANDAI_LAUNCHER") == "1":
            items.append(("重启远黛（更新以后用）", self.restart, False, None))
        items += [None, ("退出远黛", self.quit, False, None)]
        return items

    def her_look(self) -> tuple[str, str]:
        """托盘图标用：(现在的时段, 她在想事情 "think" / 睡着了 "sleep" / 平常 "")。"""
        period = icon_period(time.localtime().tm_hour)
        st = getattr(getattr(self.app, "state", None), "yd", None)
        if st is None:
            return period, ""
        hub = getattr(st, "world_hub", None)
        try:
            if hub is not None and hub.world.sleeping() and not st.busy:
                return period, "sleep"
        except Exception:  # noqa: BLE001
            pass
        return period, "think" if getattr(st, "busy", False) else ""

    def toggle_autostart(self) -> None:
        set_autostart(not autostart_on())

    def run_tray(self, detached: bool = False) -> bool:
        """显示托盘图标。detached=False 时一直占着主线程直到退出；True 时放到后台线程（主线程留给窗口）。
        没装 pystray 返回 False。"""
        try:
            import pystray  # type: ignore
        except Exception as e:  # noqa: BLE001
            print(f"托盘图标用不了：{type(e).__name__}: {e}", flush=True)
            return False
        entries = []
        for it in self.menu_items():
            if it is None:
                entries.append(pystray.Menu.SEPARATOR)
                continue
            text, fn, default, checked = it
            entries.append(pystray.MenuItem(text, (lambda f, t: lambda _i, _m: tray_action(t, f))(fn, text), default=default,
                                            checked=(lambda c: lambda _m: c())(checked) if checked else None))
        self.icon = pystray.Icon("yuandai", make_icon(period=icon_period(time.localtime().tm_hour)),
                                 f"{APP_NAME} · 在家", menu=pystray.Menu(*entries))

        def ready(icon) -> None:
            icon.visible = True
            self.tray_look = TrayLook(icon, self.her_look)
            self.tray_look.start()
            print("托盘图标已显示", flush=True)
            try:                                   # Windows 11 新图标常藏在“^”里：弹一条通知告诉他在哪
                icon.notify("远黛在右下角的托盘里（可能在“^”里面）。双击图标打开，右键可以退出、设开机启动。", APP_NAME)
            except Exception:  # noqa: BLE001
                pass
        if detached:
            self.icon.run_detached(setup=ready)
        else:
            self.icon.run(setup=ready)
        return True

    def wait(self, timeout: float | None = None) -> None:
        end = None if timeout is None else time.time() + timeout
        while self._thread is not None and self._thread.is_alive():
            if end is not None and time.time() >= end:
                print(f"服务 {timeout:.0f} 秒还没停完，直接退出", flush=True)
                return
            self._thread.join(0.5)


def tray_action(text: str, fn) -> threading.Thread:
    """托盘菜单的动作放到单独的线程里做，出错只写日志：
    菜单回调跑在托盘自己的消息循环里，在那里等窗口、或者抛出错误，托盘会卡死，严重时整个远黛闪退。"""
    def run() -> None:
        try:
            fn()
        except Exception:  # noqa: BLE001
            import traceback
            print(f"托盘里点“{text}”出错了：\n" + traceback.format_exc(), flush=True)
    t = threading.Thread(target=run, daemon=True, name=f"tray-{text}")
    t.start()
    return t


class TrayLook:
    """托盘图标跟着时间和她走：平常是这个时段的小图标；她在想事情，晨星在托盘里一下一下地呼吸
    （画好的 12 帧，1.6 秒一轮，和窗口里“在想”一样快）；她睡着了，换成守夜那颗打盹的星（冒着 z）。
    look() 返回 (时段, 状态)，状态是 "" / "think" / "sleep"。出任何错都只是不换图标。"""

    FRAMES = 12
    CYCLE = 1.62

    def __init__(self, icon, look, clock=time.monotonic, sleep=None):
        self.icon, self.look, self.clock = icon, look, clock
        self.stop_event = threading.Event()
        self.sleep = sleep or self.stop_event.wait
        self._cache: dict[str, object] = {}
        self.shown = None
        self.shown_try = False
        self._noted: set = set()
        self.frame = 0

    def image(self, name: str):
        if name not in self._cache and name.startswith("try:"):
            from PIL import Image
            from . import icon_style
            _, style, period = name.split(":")
            src = icon_style.png(period, small=True, style=style)
            try:
                self._cache[name] = Image.open(src).convert("RGBA") if src else make_icon(64, period=period)
            except OSError:
                self._cache[name] = make_icon(64, period=period)
        if name not in self._cache:
            from PIL import Image
            path = ICON_DIR / (f"tray/{name}.png" if "-" in name and name[-1].isdigit() else f"icon-{name}-small-64.png")
            try:
                self._cache[name] = Image.open(path).convert("RGBA")
            except OSError:
                self._cache[name] = make_icon(64, period=name.split("-")[0])
        return self._cache[name]

    def step(self) -> float:
        """换一次图标，返回下次多久以后再看。"""
        try:
            period, state = self.look()
        except Exception:  # noqa: BLE001
            period, state = icon_period(time.localtime().tm_hour), ""
        if state == "sleep":
            name, wait, title = "night-sleep", 2.0, f"{APP_NAME} · 睡着了"
        elif state == "think":
            self.frame = (self.frame + 1) % self.FRAMES
            name, wait, title = f"{period}-{self.frame:02d}", self.CYCLE / self.FRAMES, f"{APP_NAME} · 在想事情"
        else:
            name, wait, title = period, 2.0, f"{APP_NAME} · 在家"
        try:                                       # 设置里在试用别的图标方向（icon_style）：托盘换成那个方向这个时段的图（不呼吸）
            from . import icon_style
            style = icon_style.current()
        except Exception:  # noqa: BLE001
            style = ""
        if style:
            name, wait = f"try:{style}:{'night' if state == 'sleep' else period}", 2.0
        if name != self.shown:
            try:
                self.icon.icon = self.image(name)
                self.icon.title = title
                self.shown = name
                if name.startswith("try:") or (self.shown_try and not name.startswith("try:")):
                    self.shown_try = name.startswith("try:")
                    self._note(name, "")
            except Exception as e:  # noqa: BLE001
                self._note(name, f"{type(e).__name__}: {e}")
        return wait

    def _note(self, name: str, error: str) -> None:
        """试用图标时托盘换没换成：记到云端（12-04 他说切换以后托盘没变）。同一个名字只记一次。"""
        if (name, bool(error)) in self._noted:
            return
        self._noted.add((name, bool(error)))
        try:
            from . import diagnostics as diag
            diag.event("ui.icon_applied", where="tray", key=name, error=error[:200])
        except Exception:  # noqa: BLE001
            pass

    def run(self) -> None:
        while not self.stop_event.is_set():
            self.sleep(self.step())

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self.run, daemon=True, name="tray-look")
        t.start()
        return t

    def stop(self) -> None:
        self.stop_event.set()


class HangWatch:
    """卡住时留下“卡在哪”：每隔一会儿问一下自己的服务（/api/ping）。
    问之前先让 faulthandler 定个闹钟——它在 C 层面计时，Python 整个卡死（被某个线程占着不放）也照样响——
    超过 limit 秒没问完，就把所有线程正在做什么写进日志（data/logs/desktop.log）。
    问完了但慢（超过 slow 秒）也记一行。不改变任何行为，只记录。"""

    def __init__(self, url: str, every: float = 10.0, limit: float = 30.0, slow: float = 5.0,
                 out=None, ping=None, clock=time.monotonic, window=None):
        self.url, self.every, self.limit, self.slow = url.rstrip("/"), every, limit, slow
        self.window = window or (lambda: None)     # 返回远黛窗口的句柄（hwnd）；没有窗口返回 None
        self.window_hung = False
        self.out = out
        self.ping = ping or self._ping
        self.clock = clock
        self.stop_event = threading.Event()
        self.slow_count = 0
        self.thread: threading.Thread | None = None

    def _ping(self) -> bool:
        import httpx
        try:
            return httpx.get(self.url + "/api/ping", timeout=self.limit + 5, trust_env=False).status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def _stream(self):
        out = self.out or sys.stderr
        try:
            out.fileno()
            return out
        except Exception:  # noqa: BLE001 — 没有真的文件（测试 / 没有日志）：不定闹钟，只记慢
            return None

    def once(self) -> float:
        import faulthandler
        stream = self._stream()
        armed = False
        if stream is not None:
            try:
                faulthandler.dump_traceback_later(self.limit, repeat=False, file=stream, exit=False)
                armed = True
            except Exception:  # noqa: BLE001
                armed = False
        t0 = self.clock()
        ok = self.ping()
        spent = self.clock() - t0
        if armed:
            faulthandler.cancel_dump_traceback_later()
        self.check_window()
        if not ok or spent >= self.slow:
            self.slow_count += 1
            print(f"[卡顿 {time.strftime('%H:%M:%S')}] 远黛自己的服务{'没回答' if not ok else '回答得很慢'}"
                  f"（{spent:.1f} 秒）" + ("，超过 %d 秒时已把各线程在做什么写进日志" % self.limit if spent >= self.limit else ""),
                  flush=True)
        return spent

    def check_window(self) -> bool | None:
        """窗口还在处理消息吗（Windows 自己判断“未响应”的同一个办法：发一条空消息，5 秒内没处理就算卡住）。
        卡住时把各线程在做什么写进日志（每次卡住只写一次）。返回 True 正常 / False 卡住 / None 没法判断。"""
        hwnd = None
        try:
            hwnd = self.window()
        except Exception:  # noqa: BLE001
            hwnd = None
        if not hwnd or sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes
            result = wintypes.DWORD()
            ok = ctypes.windll.user32.SendMessageTimeoutW(wintypes.HWND(hwnd), 0, 0, 0, 0x0002, 5000,
                                                          ctypes.byref(result))      # WM_NULL, SMTO_ABORTIFHUNG
        except Exception:  # noqa: BLE001
            return None
        if ok:
            if self.window_hung:
                print(f"[卡顿 {time.strftime('%H:%M:%S')}] 窗口又能响应了", flush=True)
            self.window_hung = False
            return True
        if not self.window_hung:
            self.window_hung = True
            print(f"[卡顿 {time.strftime('%H:%M:%S')}] 远黛的窗口没响应（5 秒没处理消息），下面是各线程在做什么：", flush=True)
            stream = self._stream()
            if stream is not None:
                try:
                    import faulthandler
                    faulthandler.dump_traceback(file=stream, all_threads=True)
                except Exception:  # noqa: BLE001
                    pass
        return False

    def run(self) -> None:
        while not self.stop_event.wait(self.every):
            try:
                self.once()
            except Exception:  # noqa: BLE001 — 记录工具自己出错不能影响远黛
                pass

    def start(self) -> "HangWatch":
        self.thread = threading.Thread(target=self.run, daemon=True, name="hang-watch")
        self.thread.start()
        return self

    def stop(self) -> None:
        self.stop_event.set()


def _quiet_streams(data_dir: Path) -> None:
    """pythonw 没有黑窗口，print 和报错没地方去：写进 data/logs/desktop.log。"""
    # pythonw 从“创建桌面图标”那一步启动时，输出被接到了“空设备”（不是 None），以前那次的记录就丢了：pythonw 一律写日志
    pythonw = os.path.basename(sys.executable or "").lower() == "pythonw.exe"
    if sys.stdout is not None and sys.stderr is not None and not pythonw:
        return
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    f = open(logs / "desktop.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115 — 一直开着到退出
    f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} 远黛桌面版启动 =====\n")
    if sys.stdout is None or pythonw:
        sys.stdout = f
    if sys.stderr is None or pythonw:
        sys.stderr = f
    try:                                            # 真的崩了（不是 Python 报错）也留下是哪一行、哪个线程
        import faulthandler
        faulthandler.enable(file=f, all_threads=True)
    except Exception:  # noqa: BLE001
        pass


def main(host: str = "127.0.0.1", port: int = 8765, quiet: bool = False) -> int:
    d = Desktop(host, port, quiet)
    _quiet_streams(d.data_dir())
    try:
        return _run(d, quiet)
    except Exception:  # noqa: BLE001 — 没有黑窗口：报错写日志并弹框，不能悄悄退出
        import traceback
        err = traceback.format_exc()
        print(err, flush=True)
        _popup("远黛桌面版出错了：\n\n" + err[-1500:] + f"\n\n完整内容在 {Path(d.data_dir()) / 'logs' / 'desktop.log'}")
        return 1


def close_splash() -> None:
    """远黛.exe 的启动画面收起来（窗口出来了，或者要弹对话框了）。"""
    try:
        from . import paths
        paths.close_splash()
    except Exception:  # noqa: BLE001
        pass


def _popup(text: str) -> None:
    close_splash()
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
        except Exception:  # noqa: BLE001
            pass


def refresh_shortcuts(data_dir: Path, install=None) -> bool:
    """以前建过快捷方式、但图标换过了：重建一次，桌面上的图标跟着换（图标文件名带版本号，Windows 不会用旧缓存）。"""
    from . import paths
    if paths.installed():
        return False                    # 装好的远黛：快捷方式归安装包管（指向 远黛.exe），这里不动
    folder = data_dir / "desktop"
    if not any(folder.glob("yuandai*.ico")) or (folder / f"yuandai-{ICON_VERSION}.ico").exists():
        return False
    try:
        (install or install_shortcuts)(data_dir=data_dir)
        for old in folder.glob("yuandai*.ico"):
            if old.name != f"yuandai-{ICON_VERSION}.ico":
                old.unlink(missing_ok=True)
        print("图标换了：已重建桌面和开始菜单的快捷方式", flush=True)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"重建快捷方式没成功：{e}", flush=True)
        return False


def _run(d: Desktop, quiet: bool) -> int:
    if sys.platform == "win32":
        refresh_autostart()
        threading.Thread(target=refresh_shortcuts, args=(d.data_dir(),), daemon=True).start()
    existing = d.start_server()
    if existing:                                    # 已经开着：只打开窗口
        print(f"远黛已经在运行：{existing}，只打开窗口", flush=True)
        if not quiet and not ask_to_show(existing):
            open_window(existing, d.data_dir())
        close_splash()
        return 0
    print(f"远黛已在后台启动：{d.url}", flush=True)
    try:
        HangWatch(d.url, window=lambda: getattr(d.native, "hwnd", None)).start()   # 卡住时把“卡在哪”写进日志
    except Exception:  # noqa: BLE001
        pass
    if _run_native(d, quiet):
        d.quit()
        d.wait(timeout=15)
        clear_instance(d.data_dir())
        print(f"远黛正常退出（{'重启' if d.exit_code else '退出'}）", flush=True)
        return d.exit_code
    if not quiet and os.environ.get("YUANDAI_NO_BROWSER") != "1":
        d.open()
    close_splash()
    if not d.run_tray():
        print("没有托盘图标：远黛照常在后台运行，窗口关了用浏览器打开上面的地址。", flush=True)
        try:
            d.wait()
        except KeyboardInterrupt:
            d.quit()
    d.quit()
    d.wait(timeout=15)
    clear_instance(d.data_dir())
    print(f"远黛正常退出（{'重启' if d.exit_code else '退出'}）", flush=True)
    return d.exit_code


def ask_to_show(url: str) -> bool:
    """已经有一个远黛开着：请它把自己的窗口拿出来。它是旧版本（没有这个功能）就返回 False。"""
    try:
        import httpx
        r = httpx.post(url + "/api/desktop/show", headers={"x-yuandai": "1"}, timeout=3, trust_env=False)
        return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:  # noqa: BLE001
        return False


def _run_native(d: Desktop, quiet: bool) -> bool:
    """用远黛自己的窗口：窗口占主线程，托盘放后台。用不了返回 False（退回 Edge 应用窗口）。
    返回 True 时窗口已经关掉（托盘里点了退出 / 服务停了）。"""
    from . import native_window as nw
    if os.environ.get("YUANDAI_EDGE_WINDOW") == "1" or not nw.available():
        return False
    try:
        icon = save_ico(d.data_dir() / "desktop" / f"yuandai-{ICON_VERSION}.ico")
    except Exception:  # noqa: BLE001
        icon = None
    d.native = nw.NativeWindow(d.url, d.data_dir(), hidden=quiet, icon=icon)
    d.run_tray(detached=True)
    try:
        d.native.run()
        print("远黛的窗口关了", flush=True)
        return True
    except Exception:  # noqa: BLE001 — 这台电脑的 WebView2 / .NET 有问题：退回 Edge 应用窗口，照常能用
        import traceback
        print("远黛自己的窗口打不开，改用 Edge 应用窗口：\n" + traceback.format_exc(), flush=True)
        d.native = None
        if not quiet:
            d.open()
        close_splash()
        d.wait()                                    # 托盘在后台：等托盘里点退出（服务停下）
        return True


def hard_exit(code: int) -> None:
    """该关的都关好了以后直接结束进程，跳过 Python 最后的清理。
    Windows 上那一步会和还没停的后台线程（托盘、语音、模型库）撞上，偶尔崩掉（代码 3221225477），
    而那时候已经没有需要保存的东西了。"""
    for st in (sys.stdout, sys.stderr):
        try:
            st.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)


# ---------------------------------------------------------------- 桌面快捷方式

SHORTCUT_NAME = f"{APP_NAME}.lnk"


def save_ico(path: Path) -> Path:
    """快捷方式、任务栏用的 .ico：用图标目录里画好的那份（多尺寸），没有就用托盘图标现画。"""
    src = ICON_DIR / "icon-day.ico"
    if src.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(src.read_bytes())
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    make_icon(256).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path


def shortcut_script(target: str, arguments: str, workdir: str, icon: str) -> str:
    """PowerShell：在桌面和“开始”菜单各放一个“远黛”快捷方式。

    快捷方式直接写明用哪个 pythonw 打开 远黛.pyw——不依赖 Windows 有没有把 .pyw 文件关联到 Python
    （新版 Python 安装管理器不一定关联，那样双击 远黛.pyw 什么都不会发生）。
    """
    def q(s: str) -> str:
        return "'" + str(s).replace("'", "''") + "'"

    return "\n".join([
        "$ErrorActionPreference = 'Stop'",
        "$s = New-Object -ComObject WScript.Shell",
        "foreach ($f in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {",
        f"  $p = Join-Path $f {q(SHORTCUT_NAME)}",
        "  $l = $s.CreateShortcut($p)",
        f"  $l.TargetPath = {q(target)}",
        f"  $l.Arguments = {q(arguments)}",
        f"  $l.WorkingDirectory = {q(workdir)}",
        f"  $l.IconLocation = {q(icon + ',0')}",
        f"  $l.Description = {q(APP_NAME)}",
        "  $l.Save()",
        "  Write-Output $p",
        "}",
    ])


def install_shortcuts(pythonw: str | None = None, entry: Path = ENTRY, data_dir: Path | None = None,
                      run=subprocess.run) -> list[str]:
    """建桌面 / 开始菜单快捷方式，返回建好的路径。只在 Windows 上有用。"""
    import base64

    if pythonw is None:
        exe = Path(sys.executable)
        cand = exe.with_name("pythonw.exe")
        pythonw = str(cand if cand.exists() else exe)
    from . import paths
    icon = save_ico((data_dir or paths.data_dir()) / "desktop" / f"yuandai-{ICON_VERSION}.ico")
    script = shortcut_script(pythonw, f'"{entry}"', str(entry.parent), str(icon))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")   # 中文路径原样传过去，不受代码页影响
    r = run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or f"PowerShell 退出代码 {r.returncode}").strip())
    return [line.strip() for line in (r.stdout or "").splitlines() if line.strip().lower().endswith(".lnk")]


if __name__ == "__main__":       # python -m yuandai.desktop --install：建快捷方式（创建桌面图标.bat 调用）
    if "--install" in sys.argv:
        try:
            made = install_shortcuts()
        except Exception as e:  # noqa: BLE001
            print(f"快捷方式没建成：{e}")
            sys.exit(1)
        for p in made:
            print(f"已建好：{p}")
        sys.exit(0 if made else 1)

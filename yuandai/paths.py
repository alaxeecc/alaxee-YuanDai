"""远黛自己的东西（设置、Key、记忆、聊天、登录缓存……）放在哪（2026-12-08）。

为什么：以前都在程序文件夹里的 data/ 和 .env。程序文件夹一换（装新版、切 git 分支、重新下载），
这些就跟着有丢的风险（12-27 切分支丢过设置，才有了 keepsafe 的备份）。装成正式的程序以后，程序文件夹每次更新都会被覆盖，
更不能放在里面。所以：
- Windows：%LOCALAPPDATA%\\YuanDai\\data（Key 在 data\\.env）。不管是用安装包装的还是 git 拿下来的，都放这里，
  两种方式用的是同一份——以后从 git 版换成安装包，什么都不用搬。
  文件夹名用英文：语音、模型这些组件有的不认中文路径。
- 装好的程序（程序文件夹里有 installed.json）在别的系统上：macOS ~/Library/Application Support/YuanDai/data，
  其他 ~/.local/share/yuandai/data。
- 开发用的仓库（不是 Windows，也没装）：还和以前一样放在程序文件夹里的 data/。
- 环境变量 YUANDAI_HOME 可以指定放哪（测试用；指定了就不搬东西）。

第一次用新位置时把老的搬过去（`locate`）：
- 同一个盘（他的程序在 C:\\AData\\Projects 下，%LOCALAPPDATA% 也在 C 盘）就是改个名字，一瞬间，要么全过去要么不动；
- 不在一个盘：先整个拷到旁边的临时文件夹，拷完再改名成正式的，最后把老的改名成 data.已搬走（不删，万一呢）；
- 搬不动（有文件被占着，比如上次的窗口还没关干净）：这次先接着用老地方，下次打开再搬；
- 新位置已经有东西（搬过了 / 先装的安装包）：用新的，老的不动。
只用标准库：launch.py 在装依赖之前就要用它。
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INSTALLED_FILE = PROJECT_ROOT / "installed.json"      # 安装包装的才有：版本、从哪里更新（打包时写进去）
LEGACY_DATA = PROJECT_ROOT / "data"
LEGACY_ENV = PROJECT_ROOT / ".env"
MOVED_NOTE = "从这里搬走了.txt"

_cache: dict = {}


def installed() -> dict:
    """安装包装的：{"version", "tag", "sha", "repo", …}；git 拿下来的 / 开发用的：{}。"""
    try:
        d = json.loads(INSTALLED_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def default_home(environ=None) -> Path | None:
    """平台默认的位置；None = 开发用的仓库，还放在程序文件夹里。"""
    env = os.environ if environ is None else environ
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "YuanDai"
    if not installed():
        return None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "YuanDai"
    return Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "yuandai"


def _has_stuff(p: Path) -> bool:
    try:
        return p.is_dir() and any(p.iterdir())
    except OSError:
        return False


def _real_legacy(p: Path) -> bool:
    """程序文件夹里的 data/ 有没有她的东西（搬走后留的那句话、老启动器又写的日志不算）。"""
    try:
        return p.is_dir() and any(c.name not in (MOVED_NOTE, "logs") for c in p.iterdir())
    except OSError:
        return False


def _log(msg: str, home: Path) -> None:
    try:
        logs = home / "data" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "move.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


def _cross_device(e: OSError) -> bool:
    return e.errno == errno.EXDEV or getattr(e, "winerror", None) == 17      # ERROR_NOT_SAME_DEVICE


def _move_dir(old: Path, new: Path) -> str:
    """old → new。返回 "moved" / "copied" / 失败原因。"""
    new.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(old, new)
        return "moved"
    except OSError as e:
        if not _cross_device(e):
            return f"搬不动（{e}）"
    tmp = new.with_name(new.name + ".搬家中")
    try:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(old, tmp, symlinks=True)
        os.rename(tmp, new)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        return f"拷不过去（{e}）"
    try:
        os.rename(old, old.with_name(old.name + ".已搬走"))
    except OSError:
        pass                                   # 老的还在也没关系：新位置已经有东西，以后都用新的
    return "copied"


def _move_file(old: Path, new: Path) -> bool:
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(old, new)
        except OSError as e:
            if not _cross_device(e):
                raise
            shutil.copy2(old, new)
            try:
                old.unlink()
            except OSError:
                pass
        return True
    except OSError:
        return False


def locate(environ=None, refresh: bool = False) -> dict:
    """数据放在哪：{"data_dir", "env_path", "home", "moved"（这次刚从程序文件夹搬过来）, "problem"}。
    一个进程只算一次（搬家只在第一次）。"""
    if _cache and not refresh:
        return dict(_cache)
    env = os.environ if environ is None else environ
    out = {"data_dir": LEGACY_DATA, "env_path": LEGACY_ENV, "home": None, "moved": False, "problem": ""}
    if env.get("YUANDAI_HOME"):
        home = Path(env["YUANDAI_HOME"]).expanduser()
        out.update(data_dir=home / "data", env_path=home / "data" / ".env", home=home)
    else:
        home = default_home(env)
        if home is not None:
            out.update(_settle(home))
    _cache.clear()
    _cache.update(out)
    return dict(out)


def _settle(home: Path) -> dict:
    data, env_file = home / "data", home / "data" / ".env"
    out = {"data_dir": data, "env_path": env_file, "home": home, "moved": False, "problem": ""}
    if _real_legacy(LEGACY_DATA) and not _has_stuff(data):
        if data.exists():
            try:
                data.rmdir()                   # 空的：先去掉，才能整个改名过去
            except OSError:
                pass
        how = _move_dir(LEGACY_DATA, data)
        if how in ("moved", "copied"):
            out["moved"] = True
            _log(f"把 {LEGACY_DATA} 搬到了 {data}（{'改名' if how == 'moved' else '拷贝'}）", home)
            try:                               # 在老地方留句话：以后找东西知道去哪
                LEGACY_DATA.mkdir(exist_ok=True)
                (LEGACY_DATA / MOVED_NOTE).write_text(
                    f"远黛的设置、记忆、聊天记录（还有 API Key）已经搬到：\n{data}\n\n"
                    "这里以后不再用。为什么搬：程序文件夹换版本时不会再碰到她的东西。\n", encoding="utf-8")
            except OSError:
                pass
        else:
            # 搬不动（有文件被占着）：这次接着用老地方，下次打开再搬
            return {"data_dir": LEGACY_DATA, "env_path": LEGACY_ENV, "home": home, "moved": False, "problem": how}
    if LEGACY_ENV.is_file() and not env_file.exists():
        if _move_file(LEGACY_ENV, env_file):
            _log(f"把 {LEGACY_ENV} 搬到了 {env_file}", home)
        else:
            out["env_path"] = LEGACY_ENV       # Key 文件搬不动：先读老的
    return out


def data_dir() -> Path:
    return Path(locate()["data_dir"])


def env_path() -> Path:
    return Path(locate()["env_path"])


def logs_dir() -> Path:
    return data_dir() / "logs"


# ---------------------------------------------------------------- 安装文件夹最上面的 远黛.exe（packaging/windows/launcher）
# 装好的样子：%LOCALAPPDATA%\\Programs\\YuanDai\\远黛.exe，程序文件都在旁边的 app\\ 里（PROJECT_ROOT 就是 app）。
# 远黛.exe 在自己的进程里跑自带的 Python（任务管理器、麦克风提示里是“远黛”，不是“Python”），并告诉 Python：
#   YUANDAI_EXE     它自己在哪（远黛启动后台服务时也用它，见 launch.py）
#   YUANDAI_SPLASH  启动画面的窗口（远黛的窗口出来时请它收起）
#   PYTHONHOME / PYTHONPATH  万一自带的 Python 没认出自己的 ._pth 时兜底
LAUNCHER_NAME = "远黛.exe"
SPLASH_CLASS = "YuanDaiSplash"


def launcher_exe() -> Path | None:
    """装好的远黛的 远黛.exe（快捷方式、开机自动启动都指向它）；开发用的仓库 / 老的排法：None。"""
    if not installed():
        return None
    exe = PROJECT_ROOT.parent / LAUNCHER_NAME
    return exe if exe.is_file() else None


def hosted(environ=None) -> bool:
    """这个进程是不是 远黛.exe 本身（在它里面跑的 Python）。"""
    env = os.environ if environ is None else environ
    exe = env.get("YUANDAI_EXE") or ""
    try:
        return bool(exe) and os.path.normcase(os.path.abspath(sys.executable or "")) == os.path.normcase(os.path.abspath(exe))
    except (TypeError, ValueError):
        return False


def adopt_host(environ=None) -> bool:
    """在 远黛.exe 里跑的时候：sys.executable 换回自带的 pythonw——装组件（python -m pip）、她跑命令时 PATH 里的 python、
    Node / uv 这些都还和以前一模一样；兜底用的 PYTHONHOME / PYTHONPATH 从环境里拿掉，免得她跑你电脑上别的 Python 时被带偏。
    换了返回 True。"""
    env = os.environ if environ is None else environ
    for key in ("PYTHONHOME", "PYTHONPATH"):
        if env.get("YUANDAI_EXE"):
            env.pop(key, None)
    if not hosted(env):
        return False
    pyw = PROJECT_ROOT / "python" / ("pythonw.exe" if sys.platform == "win32" else "bin/python3")
    if not pyw.exists():
        return False
    sys.executable = str(pyw)
    if hasattr(sys, "_base_executable"):
        sys._base_executable = str(pyw)
    return True


def close_splash(environ=None, user32=None) -> bool:
    """请 远黛.exe 的启动画面收起来（远黛的窗口出来了 / 已经开着的远黛把窗口拿出来了 / 要弹出错的对话框了）。
    只碰类名对得上的窗口：启动画面早就关了的话，这个句柄可能已经是别的程序的窗口了。"""
    env = os.environ if environ is None else environ
    try:
        hwnd = int(env.get("YUANDAI_SPLASH") or 0)
    except ValueError:
        return False
    if not hwnd:
        return False
    if user32 is None:
        if sys.platform != "win32":
            return False
        try:
            import ctypes
            user32 = ctypes.windll.user32
        except Exception:  # noqa: BLE001
            return False
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        if buf.value != SPLASH_CLASS:
            return False
        return bool(user32.PostMessageW(hwnd, 0x0010, 0, 0))     # WM_CLOSE：启动画面淡出
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- 设置里装的可选组件（摄像头）放哪
# 装好的程序每次更新，安装包都把 app\\python 整个换新（yuandai.iss 的 [InstallDelete]），在设置里装进自带 Python 的组件
# 跟着就没了（12-06 他：摄像头与刷脸每次都显示“安装摄像头组件”，已经装过了）。所以装好的程序把它们装到程序文件夹外面的
# %LOCALAPPDATA%\\YuanDai\\components，启动时加到 sys.path 最后（自带的包优先，同名的用自带的）。
# git 拿下来的照旧装进自己的 .venv（不会被换掉）。


def extras_dir(environ=None) -> Path | None:
    """装好的程序：可选组件放的文件夹；git 版 / 开发用的：None（装进当前的 Python）。"""
    if not installed():
        return None
    env = os.environ if environ is None else environ
    home = Path(env["YUANDAI_HOME"]).expanduser() if env.get("YUANDAI_HOME") else default_home(env)
    return home / "components" if home is not None else None


def use_extras(environ=None) -> Path | None:
    """把可选组件的文件夹加到 sys.path 最后（有这个文件夹才加）。返回加上的那个。"""
    p = extras_dir(environ)
    if p is None or not p.is_dir():
        return None
    if str(p) not in sys.path:
        sys.path.append(str(p))
    return p


use_extras()       # 哪个入口（远黛.pyw、launch.py、python -m yuandai）都先 import 这里


__all__ = ["PROJECT_ROOT", "installed", "locate", "data_dir", "env_path", "logs_dir", "default_home",
           "launcher_exe", "hosted", "adopt_host", "close_splash", "extras_dir", "use_extras"]

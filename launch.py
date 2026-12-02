"""双击“启动远黛”时运行的脚本。

第一次运行会在项目里建一个独立的 Python 环境（.venv，已被 git 忽略）并安装依赖，
大约一分钟；以后依赖没变就直接启动，几秒钟就能在浏览器里打开远黛。
不会改动你电脑上的全局 Python。
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from yuandai import paths  # noqa: E402 — 只用标准库：她的东西放在哪（Windows：%LOCALAPPDATA%\YuanDai\data），第一次在这里搬家

paths.adopt_host()      # 在 远黛.exe 里跑：sys.executable 换回自带的 pythonw（装组件这些照旧）

VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = VENV / ".yuandai-requirements.sha256"
VOICE_REQUIREMENTS = ROOT / "requirements-voice.txt"   # 语音对话的组件：装不上也不影响打字聊天
VOICE_STAMP = VENV / ".yuandai-voice.sha256"
WINDOW_REQUIREMENTS = ROOT / "requirements-desktop.txt"   # 远黛自己的窗口（桌面版）：装不上就用 Edge 应用窗口
WINDOW_STAMP = VENV / ".yuandai-window.sha256"
RESTART_CODE = 75   # 远黛请求重启（网页上点了“立即重启”）时的退出码，和 yuandai/server.py 一致


BUNDLED = ROOT / "python"      # 安装包自带的 Python（组件打包时都装好了），有它就不建 .venv、不装依赖


def bundled() -> bool:
    return (BUNDLED / ("python.exe" if os.name == "nt" else "bin/python3")).exists()


def venv_python() -> Path:
    if bundled():
        return BUNDLED / ("python.exe" if os.name == "nt" else "bin/python3")
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def venv_pythonw() -> Path:
    """没有黑窗口的 Python（只有 Windows 有；别的系统就是普通的 python）。"""
    w = (BUNDLED if bundled() else VENV / "Scripts") / "pythonw.exe"
    return w if os.name == "nt" and w.exists() else venv_python()


def host_exe() -> Path | None:
    """装好的远黛：安装文件夹最上面的 远黛.exe（它告诉我们它在哪）。后台的远黛也用它跑——任务管理器里是“远黛”和她的图标，
    不是两个“Python”。没有就用 pythonw。"""
    exe = os.environ.get("YUANDAI_EXE") or ""
    return Path(exe) if bundled() and exe and Path(exe).is_file() else None


def run_pending_update() -> bool:
    """装好的程序点了“更新”：新版安装包已经下好（updates.ReleaseUpdates 记在 数据目录/updates/pending.json）。
    远黛已经退出了：悄悄运行安装包（覆盖程序文件夹，她的东西不在里面），装完它自己再打开远黛。运行了返回 True。

    安装包没跑起来时留着 pending.json，下次打开再试（最多 3 次），不会把更新悄悄丢掉。"""
    import json
    pending = paths.data_dir() / "updates" / "pending.json"
    try:
        info = json.loads(pending.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(info, dict):
        info = {}
    exe = Path(str(info.get("installer") or ""))
    if sys.platform != "win32" or not exe.is_file():
        note(f"启动器：新版安装包不见了（{exe}），照常启动")
        _drop_pending(pending)           # 没有安装包可装：删掉，别每次打开都试一遍
        return False
    note(f"启动器：运行新版安装包 {exe}（{info.get('version', '')}）")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        subprocess.Popen([str(exe), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                          f"/LOG={paths.logs_dir() / 'update-install.log'}"],
                         creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True)
    except OSError as e:
        tries = int(info.get("tries") or 0) + 1
        note(f"启动器：安装包运行不了（{e}），照常启动（第 {tries} 次）")
        if tries >= 3:
            _drop_pending(pending)       # 试了 3 次都不行：别一直卡在更新上
        else:
            info["tries"] = tries
            try:
                pending.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8", newline="\n")
            except OSError:
                pass
        return False
    _drop_pending(pending)               # 装起来了才删：只装一次
    return True


def _drop_pending(pending: Path) -> None:
    try:
        pending.unlink()
    except OSError:
        pass


def logs_dir() -> Path:
    return paths.logs_dir()


def note(text: str) -> None:
    """桌面版没有黑窗口：每一步记一行到 数据目录/logs/launcher.log，出问题时能看出卡在哪。"""
    try:
        logs = logs_dir()
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "launcher.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


def quit_mark() -> Path:
    """远黛退出 / 重启前记的一笔（yuandai/desktop.py 写）。"""
    return logs_dir() / "quit-requested"


def requested_exit(max_age: float = 120) -> str | None:
    """远黛刚才是不是按你的意思退出 / 重启 / 装新版的："quit" / "restart" / "update" / None。读完就删。"""
    mark = quit_mark()
    try:
        fresh = time.time() - mark.stat().st_mtime <= max_age
        intent = mark.read_text(encoding="utf-8").strip()
        mark.unlink()
    except OSError:
        return None
    return intent if fresh and intent in ("quit", "restart", "update") else None


def show_error(text: str) -> None:
    """桌面版没有黑窗口：出错时弹一个对话框，同时写进 data/logs/launcher.log。"""
    paths.close_splash()                 # 启动画面别挡着对话框
    try:
        logs = logs_dir()
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "launcher.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, "远黛", 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    print(text, flush=True)


# 依次尝试的软件包来源：官方源连不上时自动换国内镜像
PACKAGE_INDEXES = [
    ("官方源 PyPI", None),
    ("清华镜像", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("阿里云镜像", "https://mirrors.aliyun.com/pypi/simple/"),
]


def rank_indexes(indexes=None, timeout: float = 4.0) -> list:
    """几个来源各试一下（几秒），快的排前面：国内一般是镜像快，国外是官方源快。都没反应就按原来的顺序。"""
    import concurrent.futures
    import urllib.request
    indexes = list(indexes or PACKAGE_INDEXES)

    def one(item):
        url = (item[1] or "https://pypi.org/simple").rstrip("/") + "/pip/"
        t0 = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pip"}), timeout=timeout) as r:
                r.read(4096)
            return time.time() - t0
        except Exception:  # noqa: BLE001
            return None
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(indexes)) as ex:
        times = list(ex.map(one, indexes))
    ok = sorted((t, i) for i, t in enumerate(times) if t is not None)
    order = [i for _, i in ok] + [i for i, t in enumerate(times) if t is None]
    return [indexes[i] for i in order]


def install_requirements(py: Path, requirements: Path = REQUIREMENTS,
                         what: str = "远黛需要的组件（约 15 MB") -> bool:
    """安装依赖，显示进度；先比一下哪个来源快，连接卡住会在大约一分钟内超时，然后换下一个来源。"""
    base = [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary",
            "--timeout", "20", "--retries", "2", "-r", str(requirements)]
    indexes = rank_indexes()
    for i, (name, url) in enumerate(indexes):
        print()
        print(f"正在安装{what}，来源：{name}）。下面会显示下载进度：", flush=True)
        cmd = base + (["--index-url", url] if url else [])
        if subprocess.run(cmd).returncode == 0:
            print("组件安装完成。", flush=True)
            return True
        if i + 1 < len(indexes):
            print(f"从{name}安装没有成功，自动换下一个来源再试……", flush=True)
    return False


def install_voice(py: Path) -> None:
    """安装语音对话的组件。失败时只提醒、照常启动；同一天不重复尝试（网页上“设置 → 语音对话”可以直接安装）。"""
    if not VOICE_REQUIREMENTS.exists():
        return
    digest = hashlib.sha256(VOICE_REQUIREMENTS.read_bytes()).hexdigest()
    old = VOICE_STAMP.read_text(encoding="utf-8").strip() if VOICE_STAMP.exists() else ""
    if old == digest or old == f"failed:{digest}:{time.strftime('%Y-%m-%d')}":
        return
    if install_requirements(py, VOICE_REQUIREMENTS, "语音对话的组件（约 80 MB，只需要这一次"):
        VOICE_STAMP.write_text(digest, encoding="utf-8")
        return
    VOICE_STAMP.write_text(f"failed:{digest}:{time.strftime('%Y-%m-%d')}", encoding="utf-8")
    print()
    print("语音对话的组件没装上（不影响打字聊天，远黛照常启动）。")
    print("网络好了以后，在网页的“设置 → 语音对话”里点“安装语音组件”就会再装一次。")


def install_window(py: Path) -> None:
    """安装远黛自己的窗口（pywebview）。失败时照常启动（用 Edge 应用窗口），同一天不重复尝试。"""
    if os.name != "nt" or not WINDOW_REQUIREMENTS.exists():
        return
    digest = hashlib.sha256(WINDOW_REQUIREMENTS.read_bytes()).hexdigest()
    old = WINDOW_STAMP.read_text(encoding="utf-8").strip() if WINDOW_STAMP.exists() else ""
    if old == digest or old == f"failed:{digest}:{time.strftime('%Y-%m-%d')}":
        return
    note("启动器：安装远黛自己的窗口（pywebview）")
    if install_requirements(py, WINDOW_REQUIREMENTS, "远黛的程序窗口（约 10 MB，只需要这一次"):
        WINDOW_STAMP.write_text(digest, encoding="utf-8")
        note("启动器：程序窗口装好了")
        return
    WINDOW_STAMP.write_text(f"failed:{digest}:{time.strftime('%Y-%m-%d')}", encoding="utf-8")
    note("启动器：程序窗口没装上，先用 Edge 应用窗口")


_SELF_DIGEST = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def launcher_changed() -> bool:
    """这个启动器文件在运行期间被更新了（例如拉取了新版本）。"""
    try:
        return hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != _SELF_DIGEST
    except OSError:
        return False


def ensure_requirements(py: Path, desktop: bool = False) -> bool:
    """依赖有变（或还没装）就装上。安装包自带的 Python 打包时就装好了。"""
    if bundled():
        return True
    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if STAMP.exists() and STAMP.read_text(encoding="utf-8").strip() == digest:
        return True
    if desktop:
        note("启动器：组件有更新，正在安装（没有窗口，可能要一两分钟）")
    if not install_requirements(py):
        print()
        print("依赖安装失败：官方源和备用镜像都连不上。")
        print("请检查网络后重新双击启动。如果你用 Clash 等代理软件，请开启 TUN 模式并选“规则”模式")
        print("（只开“系统代理”时，命令行程序可能不走代理；“全局”模式下国内镜像可能连不上）；或者换个节点再试。")
        print("如果还是不行，把上面的文字复制给远黛的开发者。")
        if desktop:
            show_error("远黛需要的组件没装上：网络连不上官方源和备用镜像。请检查网络（代理）后再打开一次。")
        return False
    STAMP.write_text(digest, encoding="utf-8")
    if desktop:
        note("启动器：组件装好了")
    return True


def setup_desktop(py: Path) -> int:
    """“创建桌面图标.bat”：在看得见的窗口里装好组件，桌面和开始菜单放“远黛”图标，然后打开桌面版。"""
    note(f"创建桌面图标：Python {sys.version.split()[0]}（{sys.executable}）")
    if not ensure_requirements(py):
        return 1
    install_voice(py)
    install_window(py)
    print()
    print("正在桌面和“开始”菜单里放“远黛”图标……", flush=True)
    r = subprocess.run([str(venv_python()), "-m", "yuandai.desktop", "--install"], cwd=str(ROOT))
    if r.returncode != 0:
        print("图标没放成（上面是原因）。可以把这个窗口里的文字发给开发者。")
        note(f"创建桌面图标：失败，代码 {r.returncode}")
        return 1
    note("创建桌面图标：建好了，打开桌面版")
    print()
    print("好了。以后双击桌面上的“远黛”图标打开她（没有黑窗口）。现在先帮你打开一次……", flush=True)
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(venv_pythonw()), str(ROOT / "远黛.pyw")], cwd=str(ROOT), creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("她的粉色图标在屏幕右下角的托盘里（看不到就点任务栏右边的“^”）。这个窗口可以关了。")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    desktop = "--desktop" in argv
    if sys.version_info < (3, 10):
        print(f"远黛需要 Python 3.10 或更高版本，当前是 {sys.version.split()[0]}。")
        print("请到 https://www.python.org/downloads/ 安装新版本后再启动。")
        return 1

    py = venv_python()
    if desktop:
        note(f"启动器：运行环境 {py}（{'有' if py.exists() else '还没有，先建'}）")
    if paths.locate().get("moved"):
        note(f"启动器：她的东西从程序文件夹搬到了 {paths.data_dir()}")
    if not py.exists() and not bundled():
        print("第一次启动：正在准备远黛的运行环境（只需要这一次，大约一分钟）…", flush=True)
        try:
            import venv
            venv.EnvBuilder(with_pip=True).create(VENV)
        except Exception as e:  # noqa: BLE001
            print(f"创建运行环境失败：{e}")
            if sys.platform.startswith("linux"):
                print("Linux 上可能需要先安装：sudo apt install python3-venv")
            return 1

    os.chdir(ROOT)
    if "--setup-desktop" in argv:
        return setup_desktop(py)
    env = {**os.environ, "YUANDAI_LAUNCHER": "1"}
    while True:
        # 每次（包括网页上点“立即重启”之后）都检查依赖：更新后需要的新组件会自动装上
        if not ensure_requirements(py, desktop):
            return 1
        if not bundled():
            install_voice(py)
            if desktop:
                install_window(py)
        requested_exit()                  # 清掉上次留下的
        try:
            if desktop:
                # 桌面版：用没有黑窗口的 pythonw 跑远黛；她跑命令时也不弹窗口（tools.py）
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                runner = host_exe() or venv_pythonw()
                note(f"启动器：启动远黛 {runner} -m yuandai {' '.join(argv)}")
                code = subprocess.call([str(runner), "-m", "yuandai", *argv], env=env, cwd=str(ROOT),
                                       creationflags=flags)
            else:
                code = subprocess.call([str(py), "-m", "yuandai", *argv], env=env)
        except KeyboardInterrupt:
            return 0
        if desktop:
            note(f"启动器：远黛退出，代码 {code}")
            if code not in (0, None, RESTART_CODE):
                # 退出的最后一刻出错，但退出 / 重启本来就是你点的：照你的意思办，不弹“意外退出”
                intent = requested_exit()
                if intent:
                    note(f"启动器：代码 {code}，但这是按你的意思{'重启' if intent == 'restart' else '退出'}的，不算意外")
                    code = RESTART_CODE if intent == "restart" else 0
        if code != RESTART_CODE:
            if desktop and code not in (0, None):
                show_error(f"远黛意外退出了（代码 {code}）。详细情况在 {logs_dir() / 'desktop.log'}，可以发给开发者。")
            return code
        if bundled() and run_pending_update():
            return 0                      # 安装包装完自己再打开远黛
        print()
        print("正在重启远黛（加载更新后的版本）……", flush=True)
        env["YUANDAI_NO_BROWSER"] = "1"   # 网页会自己刷新，不用再开一个浏览器标签
        if launcher_changed():
            # 启动器自己也更新了：换成新版本的启动器接着运行（不然新加的组件不会安装）
            print("启动器也更新了，换成新版本……", flush=True)
            return subprocess.call([sys.executable, str(Path(__file__).resolve()), *argv], env=env)


if __name__ == "__main__":
    sys.exit(main())

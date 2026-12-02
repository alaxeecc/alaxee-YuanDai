"""打开远黛（桌面版）。双击没反应（Windows 没把 .pyw 关联到 Python）时，先双击一次“创建桌面图标.bat”，以后用桌面上的“远黛”图标。

没有黑色窗口，屏幕右下角托盘里有她的粉色图标，弹出一个独立的远黛窗口。

- 关掉窗口远黛不会退出；双击托盘图标再打开（Windows 11 新图标可能藏在任务栏右下角的“^”里）。退出：右键托盘图标 →“退出远黛”。
- 托盘菜单里可以勾“开机自动启动”。
- 第一次运行（还没有运行环境）或更新后有新组件时，会弹一个窗口装组件，装好就自己关。
- 每一步都记在 数据目录\\logs\\launcher.log（Windows：%LOCALAPPDATA%\\YuanDai\\data\\logs）；出错会弹对话框。想看文字输出（排查问题）就用原来的“启动远黛.bat”。
"""
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
try:
    sys.path.insert(0, str(ROOT))
    from yuandai import paths   # 她的东西放在哪（Windows：%LOCALAPPDATA%\YuanDai\data）

    LOG = paths.logs_dir() / "launcher.log"
except Exception:  # noqa: BLE001
    LOG = ROOT / "data" / "logs" / "launcher.log"


def note(text):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def popup(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "远黛", 0x10)
    except Exception:  # noqa: BLE001
        print(text)


note(f"双击 远黛.pyw：Python {sys.version.split()[0]}（{sys.executable}）")
try:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    import launch  # noqa: E402

    code = launch.main(["--desktop", *sys.argv[1:]])
    note(f"启动器结束，代码 {code}")
    sys.exit(code)
except SystemExit:
    raise
except BaseException:  # noqa: BLE001
    err = traceback.format_exc()
    note("出错了：\n" + err)
    popup("远黛没能启动：\n\n" + err[-1500:] + f"\n\n完整内容在 {LOG}")
    sys.exit(1)

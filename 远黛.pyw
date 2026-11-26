"""双击打开远黛（桌面版）：没有黑色窗口，屏幕右下角托盘里有她的粉色图标，弹出一个独立的远黛窗口。

- 关掉窗口远黛不会退出；双击托盘图标再打开。退出：右键托盘图标 →“退出远黛”。
- 托盘菜单里可以勾“开机自动启动”。
- 第一次运行（还没有运行环境）会弹一个窗口装组件，装好就自己关。
- 想看文字输出（排查问题）就用原来的“启动远黛.bat”。
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

import launch  # noqa: E402

sys.exit(launch.main(["--desktop", *sys.argv[1:]]))

#!/bin/bash
# macOS / Linux：双击（或在终端运行）启动远黛
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 launch.py "$@"
fi
echo "没有找到 Python 3。请先安装 Python 3.10 或更高版本：https://www.python.org/downloads/"
read -r -p "按回车键关闭…"

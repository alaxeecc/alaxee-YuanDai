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
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = VENV / ".yuandai-requirements.sha256"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main() -> int:
    if sys.version_info < (3, 10):
        print(f"远黛需要 Python 3.10 或更高版本，当前是 {sys.version.split()[0]}。")
        print("请到 https://www.python.org/downloads/ 安装新版本后再启动。")
        return 1

    py = venv_python()
    if not py.exists():
        print("第一次启动：正在准备远黛的运行环境（只需要这一次，大约一分钟）…", flush=True)
        try:
            import venv
            venv.EnvBuilder(with_pip=True).create(VENV)
        except Exception as e:  # noqa: BLE001
            print(f"创建运行环境失败：{e}")
            if sys.platform.startswith("linux"):
                print("Linux 上可能需要先安装：sudo apt install python3-venv")
            return 1

    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if not STAMP.exists() or STAMP.read_text(encoding="utf-8").strip() != digest:
        print("正在安装 / 更新依赖…", flush=True)
        r = subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check",
                            "-q", "-r", str(REQUIREMENTS)])
        if r.returncode != 0:
            print("依赖安装失败。请检查网络连接，然后重新双击启动。")
            return r.returncode
        STAMP.write_text(digest, encoding="utf-8")

    os.chdir(ROOT)
    try:
        return subprocess.call([str(py), "-m", "yuandai", *sys.argv[1:]])
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())

"""测试用的假模型文件工具。

Windows 上 Path.truncate() / f.truncate() 会把扩展出来的部分真正写成零，
动不动 40 GB，会把 C 盘塞满。这里先写少量文件头，再用 fsutil 标成稀疏文件，
只占用实际写入的字节，逻辑大小仍满足模型扫描器的阈值。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path


def write_sparse_bytes(path: Path, data: bytes, size: int) -> Path:
    """写入 data，并把文件大小扩到 size；Windows 上用 NTFS 稀疏文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
        if size <= len(data):
            return path
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        for args in (["fsutil", "sparse", "setflag", str(path)],
                     ["fsutil", "file", "seteof", str(path), str(size)]):
            r = subprocess.run(args, capture_output=True, creationflags=flags)
            if r.returncode:
                raise RuntimeError(f"{' '.join(args)} failed: {r.stderr.decode(errors='replace').strip()}")
    else:
        with open(path, "r+b") as f:
            f.truncate(size)
    return path


def resize_sparse(path: Path, size: int) -> Path:
    """把已有文件扩到 size；Windows 上用 NTFS 稀疏文件。"""
    with open(path, "rb") as f:
        data = f.read()
    return write_sparse_bytes(path, data, size)

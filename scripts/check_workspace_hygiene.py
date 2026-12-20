#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提交前自检：确认没有把不该进仓库的东西带进 Git（离线，只用标准库）。

用法：
    python scripts/check_workspace_hygiene.py              # 检查当前索引里的全部已跟踪文件
    python scripts/check_workspace_hygiene.py --staged     # 只检查已暂存、将进入下一次提交的文件
    python scripts/check_workspace_hygiene.py --repo PATH  # 指定仓库（默认当前目录）

检查四类问题：
1. 不该跟踪的路径：.worker-call-baseline/、.venv/、node_modules/、__pycache__/、.pytest_cache/、
   .playwright-mcp/、.idea/、.vscode/、backups/、credentials/、secrets/；
2. 不该跟踪的文件名/后缀：.env（.env.example/.env.template 例外）、*.pem、*.key、*.p12、*.pfx、
   *.ppk、*.keystore、*.gguf、*.bin、*.pth、*.onnx（仅保留摄像头小人脸模型）、*.sqlite*、*.db*、
   *.pyc、*.swp、*.log、*.secret、*.token；
3. 单个文件大于 8 MiB（大二进制按仓库规矩走 Releases，不进 Git）；
4. 高置信度密钥特征：ghp_/gho_/github_pat_/sk-（32 位以上）/AIza/xox/私钥头。

发现问题时逐条打印并以非零退出；全部通过打印“通过”。
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_PARTS = {
    ".worker-call-baseline", ".venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".playwright-mcp", ".idea", ".vscode",
    "backups", "credentials", "secrets", "private-keys",
}
FORBIDDEN_NAMES = {
    ".env", ".npmrc", ".pypirc", ".netrc", ".DS_Store", "Thumbs.db",
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa",
}
FORBIDDEN_SUFFIXES = (
    ".pem", ".key", ".p12", ".pfx", ".ppk", ".keystore", ".secret", ".token",
    ".gguf", ".bin", ".pth", ".onnx", ".sqlite", ".sqlite3", ".db",
    ".db-wal", ".db-shm", ".sqlite-wal", ".sqlite-shm", ".pyc", ".swp", ".log",
)
ALLOW_NAMES = {".env.example", ".env.template"}
ALLOW_PATHS = {"yuandai/assets/yunet_s_640_640.onnx"}
MAX_BYTES = 8 * 1024 * 1024
SCAN_LIMIT = 512 * 1024
SECRET_RE = re.compile(
    rb"ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    rb"|sk-[A-Za-z0-9]{32,}|AIza[0-9A-Za-z_-]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}"
    rb"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)


def staged_names(repo):
    out = git(repo, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").stdout
    return [p.decode("utf-8", "surrogateescape") for p in out.split(b"\0") if p]


def indexed_names(repo):
    out = git(repo, "ls-files", "-z").stdout
    return [p.decode("utf-8", "surrogateescape") for p in out.split(b"\0") if p]


def get_blob(repo, path, staged):
    if not staged:
        p = repo / path
        try:
            if p.is_file() and not p.is_symlink():
                return p.read_bytes()
        except OSError:
            pass
    return git(repo, "show", ":" + path).stdout


def check(repo, staged):
    issues = []
    names = staged_names(repo) if staged else indexed_names(repo)
    scanned = 0
    for path in names:
        parts = path.split("/")
        name = parts[-1]
        lower = name.lower()
        if path in ALLOW_PATHS or name in ALLOW_NAMES:
            continue
        bad_part = next((p for p in parts[:-1] if p in FORBIDDEN_PARTS), None)
        if bad_part:
            issues.append(f"[路径] {path}（在 {bad_part}/ 下，不应进 Git）")
            continue
        if name in FORBIDDEN_NAMES or lower.endswith(FORBIDDEN_SUFFIXES):
            issues.append(f"[文件类型] {path}（凭据/数据库/模型/缓存类文件不应进 Git）")
            continue
        data = get_blob(repo, path, staged)
        size = len(data)
        if size > MAX_BYTES:
            issues.append(f"[大文件] {path}（{size / 1048576:.1f} MiB > {MAX_BYTES // 1048576} MiB）")
            continue
        if size <= SCAN_LIMIT and b"\0" not in data[:4096]:
            scanned += 1
            m = SECRET_RE.search(data)
            if m:
                issues.append(f"[疑似密钥] {path}（命中 {m.group(0)[:24]!r}）")
    return len(names), scanned, issues


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="远黛提交前自检：索引里有没有不该进 Git 的东西")
    ap.add_argument("--staged", action="store_true", help="只检查已暂存的文件")
    ap.add_argument("--repo", default=".", help="仓库路径（默认当前目录）")
    args = ap.parse_args()
    top = git(args.repo, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        print("不是 Git 仓库:", args.repo)
        return 2
    repo = Path(top.stdout.decode("utf-8", "surrogateescape").strip())
    total, scanned, issues = check(repo, args.staged)
    if issues:
        print(f"自检未通过：{len(issues)} 项问题（检查了 {total} 个文件）")
        for i in issues[:80]:
            print(" -", i)
        return 1
    print(f"自检通过：{total} 个文件，其中 {scanned} 个文本文件做了密钥特征扫描；未发现不该进 Git 的路径、大文件或疑似密钥。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

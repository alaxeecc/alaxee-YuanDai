"""本地数据与凭据防误提交守门（D 窗口：工程质量与本地数据保护）。

背景：对照旧的 chore/harden-local-data-ignores 分支逐条核对现版 .gitignore，发现两类真实缺口：
1. 凭据：.env.production/.env.local 等变体、secrets/、*.token、*.secrets、*.p12/*.pfx/*.keystore/*.ppk、
   id_rsa/id_ed25519 等私钥名、.npmrc/.pypirc/.netrc/.aws//.ssh/ 之前都没挡住；
2. 本地运行库与日志：散落在仓库里的 *.db/*.sqlite/*.sqlite3 及其 -wal/-shm、*.log、logs/ 之前都没挡住。
同时确认并守住另一面：样本/模板（.env.example、.env.template）不被误伤，memory/data/ 下的 PI 历史
（json/jsonl/md）继续可跟踪，根 /data/ 仍是旧的运行数据目录，摄像头人脸模型例外仍有效。

只用合成路径 + `git check-ignore --no-index`，不读取、不创建任何真实数据文件。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# 必须被 .gitignore 挡住的合成路径（凭据 / 密钥 / 本地运行数据库与日志）
MUST_IGNORE = [
    # 凭据与密钥
    ".env",
    ".env.production",
    ".env.local",
    "config/app.env",
    "credentials/account.json",
    "secrets/api.txt",
    "certs/server.pem",
    "certs/server.key",
    "certs/client.p12",
    "certs/client.pfx",
    "android/release.keystore",
    "keys/deploy.ppk",
    "deploy/id_rsa",
    "deploy/id_ed25519",
    "deploy/id_ecdsa",
    "deploy/id_dsa",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".aws/credentials",
    ".ssh/id_rsa",
    "private-keys/a.txt",
    "state/session.token",
    "conf/auth.secret",
    "conf/auth.secrets",
    # 本地运行数据库与日志
    "x.db",
    "x.sqlite",
    "x.sqlite3",
    "x.db-wal",
    "x.db-shm",
    "x.sqlite-wal",
    "x.sqlite-shm",
    "app.log",
    "logs/run.txt",
    "logs/nested/x.db",
    "memory/data/foo.db",
    "memory/data/memory.db",
    # 根 /data/ 是旧的运行数据目录；machine_id 单独点名
    "data/agent/state.json",
    "data/foo.db",
    "memory/data/machine/machine_id.txt",
]

# 必须继续可跟踪（样本 / 模板 / 已入库的 PI 历史 / 人脸模型例外）
MUST_KEEP = [
    ".env.example",
    ".env.template",
    "yuandai/assets/yunet_s_640_640.onnx",
    "memory/data/machine/profile.json",
    "memory/data/memory/FACTS_SCHEMA.md",
    "memory/data/memory/facts.jsonl",
    "memory/data/models/MODELS_SCHEMA.md",
    "memory/data/models/active.jsonl",
    "memory/data/models/api_registry.jsonl",
    "memory/data/models/assets.jsonl",
    "memory/data/models/cline_registry.jsonl",
    "memory/data/models/verification.jsonl",
    "memory/data/knowledge/notes.md",
]


def _run_git(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    if shutil.which("git") is None:
        pytest.skip("git 不可用，跳过 .gitignore 检查")
    probe = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=ROOT, capture_output=True, text=True)
    if probe.returncode != 0:
        pytest.skip("不在 git 仓库里（例如源码压缩包），跳过 .gitignore 检查")
    return subprocess.run(
        ["git", *args], cwd=ROOT, input=stdin, capture_output=True, text=True, encoding="utf-8",
    )


def _ignored(paths: list[str]) -> set[str]:
    """批量问 git：这些合成路径里哪些被 .gitignore 忽略（不要求文件真实存在）。"""
    res = _run_git(["check-ignore", "--no-index", "-z", "--stdin"], stdin="\0".join(paths) + "\0")
    assert res.returncode in (0, 1), res.stderr
    return {p for p in res.stdout.split("\0") if p}


def test_credentials_and_runtime_files_are_ignored():
    ignored = _ignored(MUST_IGNORE)
    missing = [p for p in MUST_IGNORE if p not in ignored]
    assert not missing, "这些凭据 / 本地运行文件没被 .gitignore 挡住：" + ", ".join(missing)


def test_samples_and_tracked_pi_history_are_not_ignored():
    ignored = _ignored(MUST_KEEP)
    wrong = [p for p in MUST_KEEP if p in ignored]
    assert not wrong, "这些样本 / 已入库的 PI 历史被 .gitignore 误伤了：" + ", ".join(wrong)


def test_root_data_and_memory_data_boundary():
    ignored = _ignored([
        "data/agent/state.json",
        "memory/data/memory/facts.jsonl",
        "memory/data/models/active.jsonl",
        "memory/data/machine/profile.json",
        "memory/data/machine/machine_id.txt",
    ])
    assert "data/agent/state.json" in ignored                      # 根 /data/ 仍整体忽略
    assert "memory/data/machine/machine_id.txt" in ignored        # 本机 Machine ID 点名忽略
    for kept in ("memory/data/memory/facts.jsonl", "memory/data/models/active.jsonl",
                 "memory/data/machine/profile.json"):
        assert kept not in ignored, f"{kept} 是已跟踪的 PI 历史，不能被忽略"


def test_no_tracked_file_is_ignored():
    """规则再宽也不能把已经在库里的文件变成“被忽略”——否则后续改动静默丢失。"""
    ls = _run_git(["ls-files", "-z"])
    assert ls.returncode == 0, ls.stderr
    tracked = [p for p in ls.stdout.split("\0") if p]
    assert tracked, "git ls-files 没列出任何文件"
    bad = sorted(set(tracked) & _ignored(tracked))
    assert not bad, "这些已入库文件现在被 .gitignore 忽略了（规则过宽或名字冲突）：" + ", ".join(bad[:20])

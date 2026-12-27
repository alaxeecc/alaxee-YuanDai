#!/usr/bin/env python3
r"""批次合并预演与验证结果复用（decision 0025）。

预演合并、把树物化到临时目录，并写本机未跟踪账本；不创建分支、不改工作树、不推远端（预演会生成未引用的临时 commit/tree 对象）。

用法：
  python scripts/batch_verify.py combine --main origin/main \
      --pr 69b77bb --pr 5acdc7b --out %TEMP%\yd-batch \
      --venv-from .venv --node-modules-from tests/e2e
  python scripts/batch_verify.py record --tree <tree-oid> --suite L3 \
      --command "python -B scripts/verify.py --ui" --selection "tests + UI" \
      --result pass --summary "pytest 通过；UI 自检通过"
  python scripts/batch_verify.py check --tree <tree-oid> --suite L3 \
      --command "python -B scripts/verify.py --ui" --selection "tests + UI"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER_VERSION = 1


def _git(args: list[str], *, cwd: Path = ROOT, env: dict[str, str] | None = None,
         check: bool = True) -> subprocess.CompletedProcess:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=full_env)
    if check and proc.returncode:
        detail = (proc.stdout + proc.stderr).strip()
        raise SystemExit(f"git {' '.join(args)} 失败（{proc.returncode}）：{detail}")
    return proc


def _tree_oid(rev: str, *, repo: Path = ROOT) -> str:
    proc = _git(["--no-pager", "rev-parse", "--verify", f"{rev}^{{tree}}"], cwd=repo)
    return proc.stdout.strip()


def _commit_oid(rev: str, *, repo: Path = ROOT) -> str:
    proc = _git(["rev-parse", "--verify", f"{rev}^{{commit}}"], cwd=repo)
    return proc.stdout.strip()


def _common_dir(repo: Path = ROOT) -> Path:
    proc = _git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repo)
    return Path(proc.stdout.strip())


def _normalize_command(command: str) -> str:
    return " ".join(str(command).split())


def suite_digest(suite: str, command: str, selection: str) -> str:
    """同一层、同一命令和同一测试集才得到同一个摘要。"""
    payload = {
        "version": LEDGER_VERSION,
        "suite": str(suite).strip(),
        "command": _normalize_command(command),
        "selection": " ".join(str(selection).split()),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def combine_trees(main: str, prs: list[str], *, repo: Path = ROOT) -> tuple[str, list[dict[str, str]]]:
    """按顺序预演 main + PR 的合并树，不创建引用。

    中间结果只生成临时 commit/tree 对象（供下一次 merge-tree 找共同祖先），
    不移动任何分支，也不改工作树。冲突时抛 SystemExit。
    """
    if not prs:
        raise SystemExit("combine 至少需要一个 --pr")
    current_commit = _commit_oid(main, repo=repo)
    steps: list[dict[str, str]] = []
    ident = {
        "GIT_AUTHOR_NAME": "batch-verify", "GIT_AUTHOR_EMAIL": "batch-verify@local",
        "GIT_COMMITTER_NAME": "batch-verify", "GIT_COMMITTER_EMAIL": "batch-verify@local",
    }
    for ref in prs:
        pr_commit = _commit_oid(ref, repo=repo)
        merged = _git(["merge-tree", "--write-tree", current_commit, pr_commit], cwd=repo, check=False)
        if merged.returncode:
            detail = (merged.stdout + merged.stderr).strip()
            raise SystemExit(f"合并预演冲突（{ref}）：{detail}")
        tree = merged.stdout.splitlines()[0].strip() if merged.stdout.strip() else ""
        if len(tree) != 40 or any(c not in "0123456789abcdef" for c in tree):
            raise SystemExit(f"无法解析 merge-tree 结果：{merged.stdout!r}")
        steps.append({"ref": pr_commit, "tree": tree})
        # 真实流程是 squash。不要把 PR head 加作父提交，否则后续 PR 会把它
        # 当共同祖先，漏掉 squash 后 main 与后续 PR 之间实际会遇到的冲突。
        current_commit = _git(
            ["commit-tree", tree, "-p", current_commit, "-m", f"batch verify: {tree}"],
            cwd=repo, env=ident,
        ).stdout.strip()
    return _tree_oid(current_commit, repo=repo), steps


def _link_venv(out: Path, venv_from: str) -> None:
    src = Path(venv_from).resolve()
    if not (src / ("Scripts" if os.name == "nt" else "bin")).exists():
        raise SystemExit(f"不是可用的 .venv：{src}")
    dest = out / ".venv"
    if dest.exists() or dest.is_symlink():
        raise SystemExit(f"目标已有 .venv：{dest}")
    if os.name == "nt":
        _create_junction(dest, src)
    else:
        dest.symlink_to(src, target_is_directory=True)


def _create_junction(dest: Path, src: Path) -> None:
    # PowerShell 从环境变量接收路径，不把含空格、&、括号等值拼进脚本文本。
    env = {**os.environ, "YD_BATCH_LINK_DEST": str(dest), "YD_BATCH_LINK_SOURCE": str(src)}
    script = (
        "New-Item -ItemType Junction -Path $env:YD_BATCH_LINK_DEST "
        "-Target $env:YD_BATCH_LINK_SOURCE -ErrorAction Stop | Out-Null; "
        "if (-not (Test-Path $env:YD_BATCH_LINK_DEST)) { exit 1 }"
    )
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode:
        cleanup_error = ""
        if dest.exists():
            try:
                # rmdir 删除 junction 本身，不递归进入目标目录。
                os.rmdir(dest)
            except OSError as exc:
                cleanup_error = f"；清理残留 {dest} 失败：{exc}"
        raise SystemExit(f"创建 .venv 目录联接失败：{proc.stdout}{proc.stderr}{cleanup_error}")


def _copy_node_modules(out: Path, source: str) -> None:
    src = Path(source).resolve()
    node_modules = src if src.name == "node_modules" else src / "node_modules"
    if not node_modules.is_dir():
        raise SystemExit(f"找不到 node_modules：{src}")
    dest = out / "tests" / "e2e" / "node_modules"
    if dest.exists() or dest.is_symlink():
        raise SystemExit(f"目标已有 node_modules：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(node_modules, dest)


def materialize_tree(tree: str, out: str | Path, *, venv_from: str | None = None,
                     node_modules_from: str | None = None, repo: Path = ROOT) -> Path:
    """把给定树解到隔离目录（自带临时 .git，用 alternates 取对象）。"""
    dest = Path(out).resolve()
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"输出目录必须不存在或为空：{dest}")
    dest.mkdir(parents=True, exist_ok=True)
    objects = _common_dir(repo) / "objects"
    env = {"GIT_ALTERNATE_OBJECT_DIRECTORIES": str(objects)}
    _git(["init", "-q"], cwd=dest)
    _git(["read-tree", tree], cwd=dest, env=env)
    _git(["checkout-index", "-a"], cwd=dest, env=env)
    if venv_from:
        _link_venv(dest, venv_from)
    if node_modules_from:
        _copy_node_modules(dest, node_modules_from)
    return dest


def ledger_path(*, repo: Path = ROOT) -> Path:
    override = os.environ.get("YD_VERIFY_LEDGER")
    if override:
        return Path(override)
    return _common_dir(repo) / "verification-evidence.json"


def _read_ledger(path: Path) -> dict:
    if not path.exists():
        return {"version": LEDGER_VERSION, "records": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"验证账本不可读（未覆盖）：{path}：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("records"), dict):
        raise SystemExit(f"验证账本格式不对（未覆盖）：{path}")
    return data


def _entry_key(tree: str, digest: str, platform_name: str) -> str:
    return f"{tree}:{platform_name}:{digest}"


def record_evidence(*, tree: str, suite: str, command: str, selection: str, result: str,
                    summary: str = "", pr: str = "", ledger: Path | None = None,
                    platform_name: str | None = None, repo: Path = ROOT) -> dict:
    if result not in ("pass", "fail"):
        raise SystemExit("--result 只能是 pass 或 fail")
    if _git(["cat-file", "-t", tree], cwd=repo, check=False).stdout.strip() != "tree":
        raise SystemExit(f"不是仓库里的 tree 对象：{tree}")
    plat = platform_name or sys.platform
    digest = suite_digest(suite, command, selection)
    row = {
        "tree": tree,
        "suite": suite,
        "command": _normalize_command(command),
        "selection": " ".join(selection.split()),
        "digest": digest,
        "result": result,
        "summary": summary,
        "pr": pr,
        "platform": plat,
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    path = ledger or ledger_path(repo=repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _read_ledger(path)
    data["records"][_entry_key(tree, digest, plat)] = row
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return row


def check_evidence(*, tree: str, suite: str, command: str, selection: str,
                   ledger: Path | None = None, platform_name: str | None = None,
                   repo: Path = ROOT) -> dict | None:
    digest = suite_digest(suite, command, selection)
    plat = platform_name or sys.platform
    path = ledger or ledger_path(repo=repo)
    data = _read_ledger(path)
    row = data["records"].get(_entry_key(tree, digest, plat))
    return row if row and row.get("result") == "pass" else None


def _cli_repo() -> Path:
    proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=os.getcwd(),
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    return Path(proc.stdout.strip()) if proc.returncode == 0 else ROOT


def _cmd_combine(args: argparse.Namespace) -> int:
    repo = _cli_repo()
    tree, steps = combine_trees(args.main, args.pr, repo=repo)
    print(json.dumps({"tree": tree, "steps": steps}, ensure_ascii=False, indent=2))
    if args.out:
        dest = materialize_tree(tree, args.out, venv_from=args.venv_from,
                                node_modules_from=args.node_modules_from, repo=repo)
        print(f"已物化：{dest}")
    return 0


def _cmd_materialize(args: argparse.Namespace) -> int:
    repo = _cli_repo()
    if _git(["cat-file", "-t", args.tree], cwd=repo, check=False).stdout.strip() != "tree":
        raise SystemExit(f"不是仓库里的 tree 对象：{args.tree}")
    dest = materialize_tree(args.tree, args.out, venv_from=args.venv_from,
                            node_modules_from=args.node_modules_from, repo=repo)
    print(f"已物化：{dest}")
    return 0


def _evidence_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--tree", required=True)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--command", required=True)
    parser.add_argument("--selection", required=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    combine = sub.add_parser("combine", help="按顺序预演 main + PR 的合并树")
    combine.add_argument("--main", required=True)
    combine.add_argument("--pr", action="append", required=True)
    combine.add_argument("--out")
    combine.add_argument("--venv-from")
    combine.add_argument("--node-modules-from")
    combine.set_defaults(func=_cmd_combine)

    materialize = sub.add_parser("materialize", help="把树解到隔离目录")
    materialize.add_argument("--tree", required=True)
    materialize.add_argument("--out", required=True)
    materialize.add_argument("--venv-from")
    materialize.add_argument("--node-modules-from")
    materialize.set_defaults(func=_cmd_materialize)

    record = sub.add_parser("record", help="记录一次验证结果（本机未跟踪账本）")
    _evidence_args(record)
    record.add_argument("--result", required=True, choices=("pass", "fail"))
    record.add_argument("--summary", default="")
    record.add_argument("--pr", default="")
    record.set_defaults(func=_cmd_record)

    check = sub.add_parser("check", help="检查同一树 + 同一测试集是否有通过记录")
    _evidence_args(check)
    check.set_defaults(func=_cmd_check)

    args = parser.parse_args(argv)
    return args.func(args)


def _cmd_record(args: argparse.Namespace) -> int:
    repo = _cli_repo()
    row = record_evidence(tree=args.tree, suite=args.suite, command=args.command,
                          selection=args.selection, result=args.result,
                          summary=args.summary, pr=args.pr, repo=repo)
    print(f"已记录：{row['tree']} {row['suite']} {row['result']} ({row['digest'][:12]})")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    repo = _cli_repo()
    row = check_evidence(tree=args.tree, suite=args.suite, command=args.command,
                         selection=args.selection, repo=repo)
    if not row:
        print("没有可复用的通过记录。")
        return 1
    print(json.dumps(row, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import batch_verify as bv


def _git(repo: Path, *args: str, env: dict | None = None) -> str:
    full = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", **(env or {})}
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          encoding="utf-8", check=True, env=full)
    return proc.stdout.strip()


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "base.txt").write_text("base\n", encoding="utf-8")
    _git(r, "add", "base.txt")
    _git(r, "commit", "-q", "-m", "base")
    base = _git(r, "rev-parse", "HEAD")
    _git(r, "checkout", "-q", "-b", "main2")
    (r / "main.txt").write_text("main\n", encoding="utf-8")
    _git(r, "add", "main.txt")
    _git(r, "commit", "-q", "-m", "main")
    main = _git(r, "rev-parse", "HEAD")
    _git(r, "checkout", "-q", "-b", "pr", base)
    (r / "pr.txt").write_text("pr\n", encoding="utf-8")
    _git(r, "add", "pr.txt")
    _git(r, "commit", "-q", "-m", "pr")
    pr = _git(r, "rev-parse", "HEAD")
    return r, main, pr


def test_combine_and_materialize_do_not_touch_worktree(repo, tmp_path):
    r, main, pr = repo
    tree, steps = bv.combine_trees(main, [pr], repo=r)
    assert steps[-1]["tree"] == tree
    assert _git(r, "status", "--porcelain") == ""
    out = tmp_path / "out"
    bv.materialize_tree(tree, out, repo=r)
    assert (out / "base.txt").read_text(encoding="utf-8") == "base\n"
    assert (out / "main.txt").read_text(encoding="utf-8") == "main\n"
    assert (out / "pr.txt").read_text(encoding="utf-8") == "pr\n"


def test_combine_reports_conflict(repo, tmp_path):
    r, main, _pr = repo
    _git(r, "checkout", "-q", "main2")
    (r / "base.txt").write_text("changed by main\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "main change")
    main = _git(r, "rev-parse", "HEAD")
    _git(r, "checkout", "-q", "-b", "conflict", "pr")
    (r / "base.txt").write_text("changed by pr\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "pr change")
    pr = _git(r, "rev-parse", "HEAD")
    with pytest.raises(SystemExit, match="合并预演冲突"):
        bv.combine_trees(main, [pr], repo=r)


def test_dependent_prs_match_sequential_squash_conflict(repo):
    r, _main, _ = repo
    base = _git(r, "rev-parse", "main")
    _git(r, "switch", "-c", "dependent-pr-1", base)
    shared = r / "base.txt"
    shared.write_text("change by first PR\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "first PR")
    pr1 = _git(r, "rev-parse", "HEAD")
    shared.write_text("change by second PR\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "second PR")
    pr2 = _git(r, "rev-parse", "HEAD")

    first_tree = bv.combine_trees(base, [pr1], repo=r)[0]
    first_squash = _git(r, "commit-tree", first_tree, "-p", base, "-m", "squash PR1")
    actual = subprocess.run(["git", "merge-tree", "--write-tree", first_squash, pr2],
                            cwd=r, capture_output=True, text=True, encoding="utf-8")
    assert actual.returncode != 0, "顺序 squash 后 PR2 修改同一行应真实冲突"
    # GitHub squash merge leaves PR1's head out of main ancestry; PR2 therefore
    # merges against the original base and conflicts on the same edited line.
    with pytest.raises(SystemExit, match="合并预演冲突"):
        bv.combine_trees(base, [pr1, pr2], repo=r)


def test_junction_command_quotes_shell_metacharacters_and_cleans_failure(tmp_path, monkeypatch):
    src = tmp_path / "R&D venv"
    (src / "Scripts").mkdir(parents=True)
    dest = tmp_path / "output & checks" / ".venv"
    dest.parent.mkdir()
    calls = []

    class Result:
        returncode = 1
        stdout = "partial"
        stderr = "failed"

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        dest.mkdir()
        return Result()

    monkeypatch.setattr(bv.subprocess, "run", fake_run)
    with pytest.raises(SystemExit, match="创建 .venv 目录联接失败"):
        bv._create_junction(dest, src)
    args, kwargs = calls[0]
    assert args[:3] == ["powershell.exe", "-NoProfile", "-NonInteractive"]
    assert "$env:YD_BATCH_LINK_DEST" in args[4]
    assert "$env:YD_BATCH_LINK_SOURCE" in args[4]
    assert str(dest) not in args[4] and str(src) not in args[4]
    assert kwargs["env"]["YD_BATCH_LINK_DEST"] == str(dest)
    assert kwargs["env"]["YD_BATCH_LINK_SOURCE"] == str(src)
    assert not dest.exists()


def test_digest_separates_suite_command_and_selection():
    a = bv.suite_digest("L3", "python scripts/verify.py --ui", "tests + UI")
    assert a == bv.suite_digest("L3", " python   scripts/verify.py --ui ", "tests  +  UI")
    assert a != bv.suite_digest("L2", "python scripts/verify.py --ui", "tests + UI")
    assert a != bv.suite_digest("L3", "python scripts/verify.py", "tests + UI")
    assert a != bv.suite_digest("L3", "python scripts/verify.py --ui", "tests")


def test_ledger_reuses_only_same_tree_suite_and_platform(repo, tmp_path):
    r, main, pr = repo
    tree, _ = bv.combine_trees(main, [pr], repo=r)
    ledger = tmp_path / "evidence.json"
    kw = dict(tree=tree, suite="L3", command="python scripts/verify.py --ui",
              selection="tests + UI", ledger=ledger, platform_name="test-os")
    assert bv.check_evidence(**kw, repo=r) is None
    bv.record_evidence(**kw, result="fail", summary="failed", repo=r)
    assert bv.check_evidence(**kw, repo=r) is None
    bv.record_evidence(**kw, result="pass", summary="all good", pr="462", repo=r)
    row = bv.check_evidence(**kw, repo=r)
    assert row and row["summary"] == "all good" and row["pr"] == "462"
    assert bv.check_evidence(**{**kw, "selection": "tests"}, repo=r) is None
    assert bv.check_evidence(**{**kw, "platform_name": "other-os"}, repo=r) is None
    other_tree = _git(r, "rev-parse", "HEAD^{tree}")
    assert bv.check_evidence(**{**kw, "tree": other_tree}, repo=r) is None


def test_cli_record_and_check_roundtrip(repo, tmp_path):
    r, main, pr = repo
    tree, _ = bv.combine_trees(main, [pr], repo=r)
    env = {**os.environ, "YD_VERIFY_LEDGER": str(tmp_path / "ledger.json")}
    script = str(ROOT / "scripts" / "batch_verify.py")
    rec = subprocess.run([sys.executable, script, "record", "--tree", tree, "--suite", "L1",
                          "--command", "pytest tests/test_batch_verify.py",
                          "--selection", "tests/test_batch_verify.py",
                          "--result", "pass", "--summary", "ok"],
                         cwd=r, env=env, capture_output=True, text=True, encoding="utf-8")
    assert rec.returncode == 0, rec.stderr
    chk = subprocess.run([sys.executable, script, "check", "--tree", tree, "--suite", "L1",
                          "--command", "pytest tests/test_batch_verify.py",
                          "--selection", "tests/test_batch_verify.py"],
                         cwd=r, env=env, capture_output=True, text=True, encoding="utf-8")
    assert chk.returncode == 0, chk.stdout + chk.stderr

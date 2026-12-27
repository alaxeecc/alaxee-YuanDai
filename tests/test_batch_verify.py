from __future__ import annotations

import json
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
    _git(r, "switch", "-q", "-c", "main2")
    (r / "main.txt").write_text("main\n", encoding="utf-8")
    _git(r, "add", "main.txt")
    _git(r, "commit", "-q", "-m", "main")
    main = _git(r, "rev-parse", "HEAD")
    _git(r, "switch", "-q", "-c", "pr", base)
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
    _git(r, "switch", "-q", "main2")
    (r / "base.txt").write_text("changed by main\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "main change")
    main = _git(r, "rev-parse", "HEAD")
    _git(r, "switch", "-q", "-c", "conflict", "pr")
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
    assert actual.returncode == 1, "顺序 squash 后 PR2 修改同一行应真实冲突"
    # GitHub squash merge leaves PR1's head out of main ancestry; PR2 therefore
    # merges against the original base and conflicts on the same edited line.
    with pytest.raises(SystemExit, match="合并预演冲突"):
        bv.combine_trees(base, [pr1, pr2], repo=r)


def test_dependent_prs_without_conflict_match_sequential_squash(repo):
    r, _main, _ = repo
    base = _git(r, "rev-parse", "main")
    _git(r, "switch", "-c", "dependent-ok-1", base)
    (r / "first.txt").write_text("first\n", encoding="utf-8")
    _git(r, "add", "first.txt")
    _git(r, "commit", "-q", "-m", "first PR")
    pr1 = _git(r, "rev-parse", "HEAD")
    (r / "second.txt").write_text("second\n", encoding="utf-8")
    _git(r, "add", "second.txt")
    _git(r, "commit", "-q", "-m", "second PR")
    pr2 = _git(r, "rev-parse", "HEAD")

    predicted, _ = bv.combine_trees(base, [pr1, pr2], repo=r)
    first_squash = _git(r, "commit-tree", bv.combine_trees(base, [pr1], repo=r)[0],
                        "-p", base, "-m", "squash first")
    actual_merge = subprocess.run(["git", "merge-tree", "--write-tree", first_squash, pr2],
                                  cwd=r, capture_output=True, text=True, encoding="utf-8")
    assert actual_merge.returncode == 0, actual_merge.stdout + actual_merge.stderr
    actual = actual_merge.stdout.splitlines()[0].strip()
    assert predicted == actual


def test_materialize_validates_all_dependencies_before_creating_output(repo, tmp_path):
    r, main, _pr = repo
    source = tmp_path / "valid venv"
    scripts = source / ("Scripts" if os.name == "nt" else "bin")
    scripts.mkdir(parents=True)
    out = tmp_path / "not-created"
    with pytest.raises(SystemExit, match="找不到 node_modules"):
        bv.materialize_tree(main, out, venv_from=str(source),
                            node_modules_from=str(tmp_path / "missing"), repo=r)
    assert not out.exists()
    assert scripts.is_dir()


def test_materialize_rolls_back_venv_when_later_dependency_copy_fails(repo, tmp_path, monkeypatch):
    r, main, _pr = repo
    source = tmp_path / "R&D venv"
    (source / ("Scripts" if os.name == "nt" else "bin")).mkdir(parents=True)
    node_modules = tmp_path / "node_modules"
    node_modules.mkdir()
    out = tmp_path / "output & checks"

    def fail_copy(destination, _source):
        partial = destination / "tests" / "e2e" / "node_modules"
        partial.mkdir(parents=True)
        (partial / "partial.txt").write_text("partial", encoding="utf-8")
        raise OSError("simulated copy failure")

    monkeypatch.setattr(bv, "_copy_node_modules", fail_copy)
    with pytest.raises(OSError, match="simulated copy failure"):
        bv.materialize_tree(main, out, venv_from=str(source),
                            node_modules_from=str(node_modules), repo=r)
    assert not (out / ".venv").exists()
    assert (source / ("Scripts" if os.name == "nt" else "bin")).is_dir()
    assert not out.exists()


def test_junction_supports_literal_brackets_on_windows(tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junction behavior")
    src = tmp_path / "source [1] & venv"
    (src / "Scripts").mkdir(parents=True)
    dest = tmp_path / "output [2] & checks" / ".venv"
    dest.parent.mkdir()
    bv._create_junction(dest, src)
    try:
        assert dest.is_dir()
        assert (dest / "Scripts").is_dir()
        assert dest.samefile(src)
    finally:
        os.rmdir(dest)


def test_digest_preserves_command_and_selection_whitespace():
    a = bv.suite_digest("L3", "python scripts/verify.py --ui", "tests + UI")
    assert a != bv.suite_digest("L3", "python scripts/verify.py --ui", "tests  +  UI")
    assert bv.suite_digest("L0", '''python -c "assert len('  ') == 2"''', "a") != bv.suite_digest(
        "L0", '''python -c "assert len(' ') == 2"''', "a")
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


def test_ledger_resolves_tree_expressions_to_full_tree_oid(repo, tmp_path):
    r, main, _ = repo
    tree_a = _git(r, "rev-parse", "HEAD^{tree}")
    ledger = tmp_path / "evidence.json"
    args = dict(tree="HEAD^{tree}", suite="L0", command="check", selection="tree expr",
                ledger=ledger, platform_name="test", repo=r)
    bv.record_evidence(**args, result="pass")
    row = bv.check_evidence(**args)
    assert row and row["tree"] == tree_a

    _git(r, "switch", "--detach", main)
    (r / "new.txt").write_text("different tree\n", encoding="utf-8")
    _git(r, "add", "new.txt")
    _git(r, "commit", "-q", "-m", "new tree")
    assert bv.check_evidence(**args) is None


def test_ledger_lock_serializes_read_modify_write_transactions(tmp_path, monkeypatch):
    ledger = tmp_path / "evidence.json"
    events = []

    class FakeLock:
        def __enter__(self):
            events.append("lock")
        def __exit__(self, *exc):
            events.append("unlock")

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "f").write_text("x", encoding="utf-8")
    _git(repo, "add", "f")
    _git(repo, "commit", "-q", "-m", "tree")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    monkeypatch.setattr(bv, "_ledger_lock", lambda _path: FakeLock())
    # Verify the lock encloses the complete read-modify-write transaction.
    bv.record_evidence(tree=tree, suite="L0", command="cmd", selection="sel",
                       result="pass", ledger=ledger, repo=repo)
    assert events == ["lock", "unlock"]
    assert bv.check_evidence(tree=tree, suite="L0", command="cmd", selection="sel",
                             ledger=ledger, repo=repo)


def test_concurrent_ledger_writers_preserve_both_records(repo, tmp_path):
    r, main, pr = repo
    tree_a = _git(r, "rev-parse", f"{main}^{{tree}}")
    tree_b = _git(r, "rev-parse", f"{pr}^{{tree}}")
    assert tree_a != tree_b
    ledger = tmp_path / "shared-evidence.json"
    script = str(ROOT / "scripts" / "batch_verify.py")
    env = {**os.environ, "YD_VERIFY_LEDGER": str(ledger)}
    commands = [
        [sys.executable, script, "record", "--tree", tree, "--suite", "L0",
         "--command", f"verify tree {index}", "--selection", f"case {index}",
         "--result", "pass", "--pr", str(index)]
        for index, tree in enumerate((tree_a, tree_b))
    ]
    processes = [subprocess.Popen(cmd, cwd=r, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8")
                 for cmd in commands]
    for proc in processes:
        stdout, stderr = proc.communicate(timeout=30)
        assert proc.returncode == 0, stdout + stderr
    data = json.loads(ledger.read_text(encoding="utf-8"))
    assert len(data["records"]) == 2
    assert {row["tree"] for row in data["records"].values()} == {tree_a, tree_b}

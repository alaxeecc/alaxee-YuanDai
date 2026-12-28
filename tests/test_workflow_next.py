"""workflow_next 的最小行为测试：只在本机临时 Git 仓库里跑，不碰真实工作树。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from scripts import workflow_next as wf


def _git(cwd: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", check=True)
    return p.stdout.strip()


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "test")
    (repo / "base.txt").write_text("base", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


def _add_worktree(repo: Path, tmp_path: Path, name: str, handoff: dict | None) -> Path:
    wt = tmp_path / name
    _git(repo, "worktree", "add", str(wt), "-b", f"task/{name}")
    (wt / f"{name}.txt").write_text(name, encoding="utf-8")
    _git(wt, "add", f"{name}.txt")
    if handoff is not None:
        msg = "task: " + name + "\n\nYD-Handoff: " + json.dumps(handoff, ensure_ascii=False)
        _git(wt, "commit", "-m", msg)
    else:
        _git(wt, "commit", "-m", "legacy work")
    return wt


def _handoff(**overrides):
    data = {
        "task": "P1.2", "status": "review", "owner": "p12",
        "next_owner": "main", "next_action": "审阅并决定是否合并",
        "blocked_by": "", "trigger": "user-approved", "stop_point": "本地基线",
    }
    data.update(overrides)
    return data


def test_parse_handoff_accepts_valid_and_rejects_missing_fields():
    body = "title\n\nYD-Handoff: " + json.dumps(_handoff(), ensure_ascii=False)
    data, error = wf.parse_handoff(body)
    assert data and not error and data["task"] == "P1.2"
    assert wf.parse_handoff("YD-Handoff: {")[0] is None
    assert "status" in wf.parse_handoff('YD-Handoff: {"task":"x","status":"bad","next_action":"a"}')[1]
    assert "blocked_by" in wf.parse_handoff('YD-Handoff: {"task":"x","status":"blocked","next_action":"a"}')[1]


def test_review_worktree_is_next_and_blocked_is_not_dispatched(tmp_path):
    repo = _repo(tmp_path)
    _add_worktree(repo, tmp_path, "review", _handoff())
    _add_worktree(repo, tmp_path, "blocked", _handoff(task="D0", status="blocked", blocked_by="用户与 PI 确认"))
    data = wf.inspect_repo(repo, main_ref="main")
    kinds = {Path(r["path"]).name: r["kind"] for r in data["worktrees"]}
    assert kinds["review"] == "review"
    assert kinds["blocked"] == "blocked"
    assert data["next_action"]["kind"] == "review"
    assert data["next_action"]["task"] == "P1.2"


def test_dirty_review_needs_same_owner_before_review(tmp_path):
    repo = _repo(tmp_path)
    wt = _add_worktree(repo, tmp_path, "dirty", _handoff())
    (wt / "draft.txt").write_text("uncommitted", encoding="utf-8")
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "dirty")
    assert row["dirty"] and row["kind"] == "review_dirty"
    assert data["next_action"]["kind"] == "review_dirty"


def test_squash_merged_tree_is_detected_without_ancestor(tmp_path):
    repo = _repo(tmp_path)
    wt = _add_worktree(repo, tmp_path, "squash", _handoff(status="done"))
    (wt / "new.txt").write_text("new", encoding="utf-8")
    _git(wt, "add", "new.txt")
    msg = "work\n\nYD-Handoff: " + json.dumps(_handoff(status="done"), ensure_ascii=False)
    _git(wt, "commit", "-m", msg)
    _git(repo, "merge", "--squash", "task/squash")
    _git(repo, "commit", "-m", "squash task")
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "squash")
    assert row["merged"] and row["merge_reason"] == "tree-equal"
    assert row["kind"] == "done"


def test_unregistered_legacy_worktree_is_reported_but_not_dispatched(tmp_path):
    repo = _repo(tmp_path)
    _add_worktree(repo, tmp_path, "legacy", None)
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "legacy")
    assert row["kind"] == "unregistered"
    assert data["next_action"] is None


def test_priority_table_order_is_parsed(tmp_path):
    p = tmp_path / "PRIORITIES.md"
    p.write_text("| 顺序 | 结果 |\n|---|---|\n| P0 收尾 | x |\n| P1.2 认识你 | y |\n", encoding="utf-8")
    assert [x["id"] for x in wf.parse_priorities(p.read_text(encoding="utf-8"))] == ["P0", "P1.2"]

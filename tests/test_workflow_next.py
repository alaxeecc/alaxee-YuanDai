"""workflow_next 的最小行为测试：只在临时 Git 仓库里跑，不碰真实工作树。"""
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


def _card(repo: Path, task: str, status: str = "review", authorized: bool = True):
    folder = repo / "docs" / "tasks"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{task}.md").write_text(
        f"task: {task}\nstatus: {status}\nowner: t\nnext_owner: main\n"
        f"next_action: 审阅并决定是否合并\nstop_point: 本地基线\n"
        f"trigger: user-approved\nauthorized: {str(authorized).lower()}\n",
        encoding="utf-8",
    )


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


def test_parse_handoff_rejects_ambiguous_or_incomplete_notes():
    body = "title\n\nYD-Handoff: " + json.dumps(_handoff(), ensure_ascii=False)
    data, error = wf.parse_handoff(body)
    assert data and not error and data["task"] == "P1.2"
    assert wf.parse_handoff("YD-Handoff: {")[0] is None
    assert "status" in wf.parse_handoff('YD-Handoff: {"task":"x","status":"bad","next_action":"a","stop_point":"b"}')[1]
    assert "stop_point" in wf.parse_handoff('YD-Handoff: {"task":"x","status":"review","next_action":"a"}')[1]
    assert "blocked_by" in wf.parse_handoff('YD-Handoff: {"task":"x","status":"blocked","next_action":"a","stop_point":"b"}')[1]
    two = "\n".join("YD-Handoff: " + json.dumps(_handoff(task=t), ensure_ascii=False) for t in ("A", "B"))
    assert wf.parse_handoff(two)[0] is None
    only_trigger, err = wf.parse_handoff('YD-Handoff: {"task":"x","status":"blocked","next_action":"a","stop_point":"b","trigger":"等用户"}')
    assert only_trigger and not err


def test_review_is_next_but_blocked_legacy_and_unauthorized_are_not(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _card(repo, "D0", status="blocked", authorized=False)
    _add_worktree(repo, tmp_path, "review", _handoff())
    _add_worktree(repo, tmp_path, "blocked", _handoff(task="D0", status="blocked", blocked_by="用户与 PI 确认"))
    _add_worktree(repo, tmp_path, "legacy", None)
    data = wf.inspect_repo(repo, main_ref="main")
    kinds = {Path(r["path"]).name: r["kind"] for r in data["worktrees"]}
    assert kinds["review"] == "review" and kinds["blocked"] == "blocked"
    assert kinds["legacy"] == "unregistered"
    assert data["next_action"]["kind"] == "review" and data["next_action"]["task"] == "P1.2"


def test_dirty_review_recommends_resume_not_merge(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "dirty", _handoff())
    (wt / "draft.txt").write_text("uncommitted", encoding="utf-8")
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "dirty")
    assert row["dirty"] and row["kind"] == "review_dirty"
    assert data["next_action"]["kind"] == "review_dirty"
    assert "续派原负责人" in data["next_action"]["next_action"]


def test_receive_receipt_stops_recommending_same_head_until_new_commit(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    first = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    top = first["next_action"]
    wf.save_dispatch(dispatch, [], task=top["task"], head=top["head"], action=top["action"],
                     next_owner="reviewer", note="已派独立审")
    second = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert second["next_action"] is None
    row = next(r for r in second["worktrees"] if (r.get("handoff") or {}).get("task") == "P1.2")
    assert row["kind"] == "handled" and row["received_action"] == "review"


def test_squash_merge_is_detected_without_ancestor(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="done")
    wt = tmp_path / "squash"
    _git(repo, "worktree", "add", str(wt), "-b", "task/squash")
    (wt / "new.txt").write_text("new", encoding="utf-8")
    _git(wt, "add", "new.txt")
    msg = "work\n\nYD-Handoff: " + json.dumps(_handoff(status="done"), ensure_ascii=False)
    _git(wt, "commit", "-m", msg)
    _git(repo, "merge", "--squash", "task/squash")
    _git(repo, "commit", "-m", "squash task")
    # 主线再前进一个不同树的提交，仍应凭 patch-id 识别。
    (repo / "later.txt").write_text("later", encoding="utf-8")
    _git(repo, "add", "later.txt")
    _git(repo, "commit", "-m", "later main change")
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "squash")
    assert row["merged"] and row["merge_reason"] in {"patch-equivalent", "tree-equal-subject"}
    assert row["kind"] == "done"


def test_unrelated_same_tree_is_not_marked_done(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="done")
    wt = tmp_path / "empty"
    _git(repo, "worktree", "add", str(wt), "-b", "task/empty")
    msg = "empty\n\nYD-Handoff: " + json.dumps(_handoff(status="done"), ensure_ascii=False)
    _git(wt, "commit", "--allow-empty", "-m", msg)
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "empty")
    assert not row["merged"] and row["kind"] == "done_unmerged"


def test_missing_registered_worktree_does_not_break_scan(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "gone", _handoff())
    import shutil
    shutil.rmtree(wt)
    # Git 仍保留 worktree 登记，扫描不应让其他任务消失。
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "gone")
    assert row["kind"] == "missing"


def test_missing_card_is_invalid_not_dispatchable(tmp_path):
    repo = _repo(tmp_path)
    _add_worktree(repo, tmp_path, "review", _handoff())
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "invalid" and "任务卡" in row["card_error"]
    assert data["next_action"] is None


def test_priority_table_order_is_parsed():
    text = "| 顺序 | 结果 |\n|---|---|\n| P0 收尾 | x |\n| P1.2 认识你 | y |\n"
    assert [x["id"] for x in wf.parse_priorities(text)] == ["P0", "P1.2"]


def test_task_card_is_required_and_receipt_consumes_same_head(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", authorized=True)
    _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    first = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    top = first["next_action"]
    assert top["task"] == "P1.2"
    wf.save_dispatch(dispatch, [], task=top["task"], head=top["head"], action=top["action"],
                     next_owner="reviewer", note="已派审")
    second = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert second["next_action"] is None
    row = next(r for r in second["worktrees"] if (r.get("handoff") or {}).get("task") == "P1.2")
    assert row["kind"] == "handled"


def test_card_blocked_overrides_review_handoff(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="blocked", authorized=True)
    _add_worktree(repo, tmp_path, "review", _handoff())
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if (r.get("handoff") or {}).get("task") == "P1.2")
    assert row["kind"] == "blocked" and data["next_action"] is None
    assert not any(r["kind"] == "review" for r in data["worktrees"])


def test_task_card_requires_explicit_valid_authorization_and_no_duplicate_fields(tmp_path):
    card = tmp_path / "card.md"
    missing = "task: X\nstatus: review\nowner: t\nnext_owner: main\nnext_action: review\nstop_point: done\ntrigger: user\n"
    card.write_text(missing, encoding="utf-8")
    parsed, error = wf.parse_card(missing, card)
    assert parsed is None and "authorized" in error
    invalid = missing + "authorized: maybe\n"
    assert "true 或 false" in wf.parse_card(invalid, card)[1]
    duplicate = invalid + "authorized: true\n"
    assert "字段重复" in wf.parse_card(duplicate, card)[1]


def test_done_card_overrides_stale_review_handoff(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="done", authorized=True)
    _add_worktree(repo, tmp_path, "review", _handoff())
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if (r.get("handoff") or {}).get("task") == "P1.2")
    assert row["kind"] == "done_unmerged" and data["next_action"]["kind"] == "done_unmerged"


def test_merge_after_review_receipt_resurfaces_and_merge_check_closes(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    first = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    top = first["next_action"]
    wf.save_dispatch(dispatch, [], task=top["task"], head=top["head"], action="review",
                     next_owner="reviewer", note="已派独立审")
    early = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert early["next_action"] is None
    _git(repo, "merge", "--no-ff", "task/review", "-m", "merge review")
    second = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in second["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "merged" and second["next_action"]["kind"] == "merged"
    wf.save_dispatch(dispatch, wf.load_dispatch(dispatch), task=top["task"], head=top["head"],
                     action="merge-check", next_owner="main", note="核对合入并收口",
                     merge_verified=True, merge_sha=second["main_sha"], merge_reason=row["merge_reason"])
    third = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in third["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "done" and row["received_action"] == "merge-check"
    assert third["next_action"] is None


def test_dirty_after_receipt_resurfaces_for_owner(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    top = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)["next_action"]
    wf.save_dispatch(dispatch, [], task=top["task"], head=top["head"], action="review",
                     next_owner="reviewer", note="已派审")
    (wt / "late.txt").write_text("late edit", encoding="utf-8")
    data = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "review_dirty" and data["next_action"]["kind"] == "review_dirty"


def test_early_merge_check_receipt_does_not_close_future_merge(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    top = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)["next_action"]
    # 先在尚未合入时写 merge-check；回执不得预先授权未来合入自动收口。
    wf.save_dispatch(dispatch, [], task=top["task"], head=top["head"], action="merge-check",
                     next_owner="main", note="当时尚未合入", merge_verified=False)
    early = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert early["next_action"]["kind"] == "review"
    _git(repo, "merge", "--no-ff", "task/review", "-m", "merge review")
    after = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in after["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "merged" and after["next_action"]["kind"] == "merged"


def test_merge_check_receipt_requires_current_ancestor_proof(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    top = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)["next_action"]
    _git(repo, "merge", "--no-ff", "task/review", "-m", "merge review")
    merged = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    main_sha = merged["main_sha"]
    wf.save_dispatch(dispatch, [], task=top["task"], head=top["head"], action="merge-check",
                     next_owner="main", note="核对合入", merge_verified=True,
                     merge_sha=main_sha, merge_reason="ancestor")
    done = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in done["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "done"
    # 若 main 被重写/回退，原回执不再能证明当前 main 含该合入。
    _git(repo, "reset", "--hard", "HEAD~1")
    reopened = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in reopened["worktrees"] if Path(r["path"]).name == "review")
    assert row["kind"] == "review"


def test_cli_merge_check_records_verified_sha_only_after_merge(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    data = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    head = data["next_action"]["head"]
    monkeypatch.chdir(repo)
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", head, "--action", "merge-check",
                    "--next-owner", "main", "--note", "too early", "--json"]) == 0
    early = wf.load_dispatch(dispatch)[-1]
    assert early["merge_verified"] is False and early["merge_sha"] == ""
    _git(repo, "merge", "--no-ff", "task/review", "-m", "merge review")
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", head, "--action", "merge-check",
                    "--next-owner", "main", "--note", "verified", "--json"]) == 0
    checked = wf.load_dispatch(dispatch)[-1]
    assert checked["merge_verified"] is True and checked["merge_sha"] == _git(repo, "rev-parse", "main")

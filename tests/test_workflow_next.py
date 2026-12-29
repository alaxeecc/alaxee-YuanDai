"""workflow_next 的最小行为测试：只在临时 Git 仓库里跑，不碰真实工作树。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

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


def _card(repo: Path, task: str, status: str = "review", authorized: bool = True, *, branch: str = ""):
    folder = repo / "docs" / "tasks"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{task}.md").write_text(
        f"task: {task}\nstatus: {status}\nowner: t\nnext_owner: main\n"
        f"next_action: 审阅并决定是否合并\nstop_point: 本地基线\n"
        f"trigger: user-approved\nauthorized: {str(authorized).lower()}\nbranch: {branch}\n",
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


@pytest.mark.parametrize("status", ["review", "active"])
def test_dirty_resume_receipt_tracks_the_actual_changes(tmp_path, status):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status=status, branch="task/dirty")
    wt = _add_worktree(repo, tmp_path, "dirty", _handoff(status=status))
    head = _git(wt, "rev-parse", "HEAD")
    dispatch = tmp_path / "dispatch.json"
    args = ["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch), "--json"]
    receive = [*args, "--receive", "P1.2", "--head", head, "--action", "resume", "--next-owner", "p12"]
    tracked = wt / "base.txt"
    draft = wt / "new folder" / "draft file.txt"
    draft.parent.mkdir()
    draft.write_text("draft-A", encoding="utf-8")
    # 旧回执没有记录这份未提交的改动，不能消费本次续派。
    wf.save_dispatch(dispatch, [], task="P1.2", head=head, action="resume", next_owner="old", note="旧回执")
    assert wf.inspect_repo(repo, "main", dispatch_path=dispatch)["next_action"]["action"] == "resume"
    assert wf.main(receive) == 0
    after = json.loads(subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", wf.__file__, *args]))
    assert not after["actionable"] and after["next_action"] is None
    pending, = after["active_work"]
    assert pending["dirty"] and pending["next_owner"] == "p12" and pending["state"] == "check-receipt"
    assert wf.main(receive) == 2
    assert "draft-A" not in dispatch.read_text(encoding="utf-8")

    # 路径、文件数与长度都不变时，内容变化仍须重新处理。
    draft.write_text("draft-B", encoding="utf-8")
    assert wf.inspect_repo(repo, "main", dispatch_path=dispatch)["next_action"]["action"] == "resume"
    tracked.write_text("index-A", encoding="utf-8")
    _git(wt, "add", "base.txt")
    tracked.write_text("local-A", encoding="utf-8")
    assert wf.main(receive) == 0
    tracked.write_text("local-B", encoding="utf-8")
    assert wf.inspect_repo(repo, "main", dispatch_path=dispatch)["next_action"]["action"] == "resume"
    assert wf.main(receive) == 0
    tracked.write_text("index-B", encoding="utf-8")
    _git(wt, "add", "base.txt")
    tracked.write_text("local-B", encoding="utf-8")
    assert wf.inspect_repo(repo, "main", dispatch_path=dispatch)["next_action"]["action"] == "resume"
    assert wf.main(receive) == 0
    _git(wt, "restore", "--staged", "--worktree", "base.txt")
    draft.rename(tmp_path / "saved.txt")
    clean = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert clean["next_action"]["kind"] == ("review" if status == "review" else "resume")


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
    pending, = second["active_work"]
    assert pending["state"] == "check-receipt" and pending["next_owner"] == "reviewer"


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
    assert row["merged"] and row["merge_reason"] == "patch-equivalent"
    assert data["next_action"]["action"] == "merge-check"  # done 尾注不能代替核验。
    dispatch = tmp_path / "dispatch.json"
    _cli_merge_check(repo, wt, dispatch)
    assert wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)["counts"]["done"] == 1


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


def _multi_commit_review(repo: Path, tmp_path: Path, *, sync_main: bool = False) -> Path:
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "review", None)
    if sync_main:
        (repo / "base.txt").write_text("upstream", encoding="utf-8")
        _git(repo, "commit", "-am", "upstream change")
        _git(wt, "merge", "--no-ff", "main", "-m", "sync main")
    (wt / "finish.txt").write_text("finish", encoding="utf-8")
    _git(wt, "add", "finish.txt")
    _git(wt, "commit", "-m", "finish review\n\nYD-Handoff: " + json.dumps(_handoff(), ensure_ascii=False))
    return wt


def _cli_merge_check(repo: Path, wt: Path, dispatch: Path):
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", _git(wt, "rev-parse", "HEAD"), "--action", "merge-check",
                    "--next-owner", "main", "--note", "核对合入", "--json"]) == 0
    checked = wf.load_dispatch(dispatch)[-1]
    assert checked["merge_verified"] is True and checked["merge_sha"] == _git(repo, "rev-parse", "main")


def test_multicommit_squash_resurfaces_after_main_advances_and_reopens_on_rewind(tmp_path):
    repo = _repo(tmp_path)
    wt = _multi_commit_review(repo, tmp_path)
    dispatch = tmp_path / "dispatch.json"
    wf.save_dispatch(dispatch, [], task="P1.2", head=_git(wt, "rev-parse", "HEAD"), action="review",
                     next_owner="reviewer", note="已派审")
    _git(repo, "merge", "--squash", "task/review")
    _git(repo, "commit", "-m", "deliver feature (#471)")
    (repo / "base.txt").write_text("later", encoding="utf-8")
    _git(repo, "commit", "-am", "later main change")

    data = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if Path(r["path"]) == wt)
    assert row["kind"] == "merged" and row["merged"]
    assert data["next_action"]["action"] == "merge-check"
    _cli_merge_check(repo, wt, dispatch)
    done = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert done["counts"].get("done") == 1 and done["next_action"] is None

    _git(repo, "reset", "--hard", "HEAD~2")
    reopened = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert reopened["next_action"]["kind"] == "review"


def test_squash_with_unrelated_main_change_before_merge(tmp_path):
    repo = _repo(tmp_path)
    wt = _multi_commit_review(repo, tmp_path)
    (repo / "base.txt").write_text("upstream", encoding="utf-8")
    _git(repo, "commit", "-am", "upstream")
    _git(repo, "merge", "--squash", "task/review")
    _git(repo, "commit", "-m", "squash")
    data = wf.inspect_repo(repo, main_ref="main")
    assert data["main_tree"] != _git(wt, "rev-parse", "HEAD^{tree}")
    assert data["next_action"]["kind"] == "merged"


def test_multicommit_squash_after_unrelated_main_change_and_partial_pick_is_rejected(tmp_path):
    repo = _repo(tmp_path)
    wt = _multi_commit_review(repo, tmp_path)
    base = _git(repo, "rev-parse", "main")
    _git(repo, "cherry-pick", "task/review~1")
    partial = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in partial["worktrees"] if Path(r["path"]) == wt)
    assert not row["merged"] and row["kind"] == "review"

    _git(repo, "reset", "--hard", base)
    (repo / "base.txt").write_text("upstream", encoding="utf-8")
    _git(repo, "commit", "-am", "upstream")
    _git(repo, "merge", "--squash", "task/review")
    _git(repo, "commit", "-m", "unrelated subject")
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]) == wt)
    assert row["kind"] == "merged" and row["merge_reason"] == "aggregate-patch-equivalent"


def test_synced_squash_stays_verified_after_main_advances_but_not_when_dirty(tmp_path):
    repo = _repo(tmp_path)
    wt = _multi_commit_review(repo, tmp_path, sync_main=True)
    dispatch = tmp_path / "dispatch.json"
    _git(repo, "merge", "--squash", "task/review")
    _git(repo, "commit", "-m", "deliver feature (#472)")
    _cli_merge_check(repo, wt, dispatch)
    (repo / "base.txt").write_text("later", encoding="utf-8")
    _git(repo, "commit", "-am", "later main change")
    data = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if Path(r["path"]) == wt)
    assert row["kind"] == "done" and row["merged"] and data["next_action"] is None

    (wt / "finish.txt").write_text("late edit", encoding="utf-8")
    dirty = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    assert dirty["next_action"]["kind"] == "review_dirty"


def test_partial_pick_and_unrelated_same_tree_do_not_prove_squash(tmp_path):
    repo = _repo(tmp_path)
    wt = _multi_commit_review(repo, tmp_path)
    _git(repo, "cherry-pick", "task/review~1")
    partial = wf.inspect_repo(repo, main_ref="main")
    assert partial["next_action"]["kind"] == "review"

    # 最终树碰巧相同，但没有一个提交包含完整差异，第二个补丁也不等价。
    (repo / "base.txt").write_text("other", encoding="utf-8")
    _git(repo, "commit", "-am", "other work")
    _git(repo, "restore", "--source=task/review", "--staged", "--worktree", "base.txt", "finish.txt")
    _git(repo, "commit", "-m", "finish review")  # 同树同主题也不能替代完整补丁。
    assert _git(repo, "rev-parse", "HEAD^{tree}") == _git(wt, "rev-parse", "HEAD^{tree}")
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if Path(r["path"]) == wt)
    assert not row["merged"] and row["kind"] == "review"


def test_forged_verified_receipt_for_unrelated_main_sha_cannot_close_later_merge(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    wf.save_dispatch(dispatch, [], task="P1.2", head=_git(wt, "rev-parse", "HEAD"), action="merge-check",
                     next_owner="main", note="伪造核验", merge_verified=True, merge_sha=_git(repo, "rev-parse", "main"))
    # 该 SHA 仍在 main 历史里，但核验当时并不包含任务。
    _git(repo, "merge", "--no-ff", "task/review", "-m", "merge review")
    data = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if Path(r["path"]) == wt)
    assert row["kind"] == "merged" and data["next_action"]["action"] == "merge-check"

    for ref in ("main", "HEAD", data["main_sha"][:8]):
        wf.save_dispatch(dispatch, [], task="P1.2", head=row["head"], action="merge-check",
                         next_owner="main", note="可移动引用或短 SHA", merge_verified=True, merge_sha=ref)
        assert wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)["next_action"]["kind"] == "merged"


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


def test_active_card_without_handoff_survives_restart_and_blocks_new_direction(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="active", branch="task/worker")
    wt = _add_worktree(repo, tmp_path, "worker", None)
    _add_worktree(repo, tmp_path, "stale", _handoff())  # 旧分支不能遮住卡指定的新分支。
    data = wf.inspect_repo(repo, main_ref="main")

    assert data["next_action"] is None
    active, = data["active_work"]
    assert active["task"] == "P1.2" and active["state"] == "check-branch"
    assert Path(active["worktree"]) == wt and active["head"] == _git(wt, "rev-parse", "HEAD")
    assert "不能仅凭空队列开启下一项" in wf.render_text(data)
    (wt / "unfinished").write_text("draft", encoding="utf-8")
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", wf.__file__, "--repo", str(repo), "--main-ref", "main", "--json"]
    restarted = json.loads(subprocess.check_output(cmd))
    assert restarted["next_action"] is None and restarted["active_work"][0]["state"] == "worker-check-needed"
    assert restarted["active_work"][0]["dirty"] and not Path(restarted["dispatch_path"]).exists()


def test_new_branch_keeps_dirty_location_despite_inherited_handoff(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "OLD", status="done")
    _git(repo, "commit", "--allow-empty", "-m", "past\n\nYD-Handoff: " + json.dumps(_handoff(task="OLD")))
    _card(repo, "NOW", status="active", branch="task/new")
    wt = tmp_path / "new"
    _git(repo, "worktree", "add", "-b", "task/new", str(wt))
    (wt / "unfinished.txt").write_text("work in progress", encoding="utf-8")
    data = wf.inspect_repo(repo, "main")
    current, = data["active_work"]
    assert current["task"] == "NOW" and current["state"] == "worker-check-needed"
    assert current["dirty"] and Path(current["worktree"]) == wt
    assert current["head"] == _git(wt, "rev-parse", "HEAD")
    assert not data["actionable"] and data["next_action"] is None
    row = next(r for r in data["worktrees"] if r["branch"] == "task/new")
    assert row["kind"] == "blocked" and row["card_error"]
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--receive", "NOW", "--head", current["head"],
                    "--action", "merge-check", "--next-owner", "main"]) == 2


def test_no_handoff_allows_only_explicit_verified_merge_check(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", branch="task/worker")
    wt = _add_worktree(repo, tmp_path, "worker", None)
    head = _git(wt, "rev-parse", "HEAD")
    dispatch = tmp_path / "dispatch.json"
    args = ["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
            "--receive", "P1.2", "--next-owner", "main", "--head"]
    assert wf.main([*args, head, "--action", "merge-check"]) == 2
    _git(repo, "merge", "--squash", "task/worker")
    _git(repo, "commit", "-m", "integrate without footer")
    assert wf.main([*args, head, "--action", "review"]) == 2
    assert wf.main([*args, head[:10], "--action", "merge-check"]) == 2
    assert not dispatch.exists()
    pending = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert not pending["actionable"] and pending["next_action"] is None
    assert "merge-check" in wf.render_text(pending)
    _cli_merge_check(repo, wt, dispatch)
    done = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert done["counts"]["done"] == 1 and not done["active_work"] and not done["next_action"]
    _git(wt, "config", "status.showUntrackedFiles", "no")  # 本地显示偏好不能掩盖未交付内容。
    (wt / "draft").write_text("more work", encoding="utf-8")
    dirty = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert dirty["active_work"][0]["dirty"] and not dirty["next_action"]
    assert wf.main([*args, head, "--action", "merge-check"]) == 2
    (wt / "draft").rename(tmp_path / "saved")
    _git(repo, "reset", "--hard", "HEAD~1")
    reopened = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert reopened["active_work"][0]["state"] == "check-branch" and not reopened["counts"].get("done")


@pytest.mark.parametrize("branch,main_ref,primary", [
    ("main", "main", True),
    ("task/local", "main", True),
    ("main", "origin/main", False),
    ("team/stable", "refs/heads/team/stable", False),
    ("team/stable", "origin/team/stable", False),
])
def test_no_handoff_rejects_primary_and_mainline_even_with_same_head(tmp_path, branch, main_ref, primary):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", branch=branch)
    _git(repo, "add", "docs/tasks/P1.2.md")
    _git(repo, "commit", "-m", "project state, no delivery")
    head = _git(repo, "rev-parse", "HEAD")
    if branch != "main":
        _git(repo, "branch", branch)
    if primary:
        _git(repo, "switch", branch)
    else:
        _git(repo, "switch", "-c", "local")
        _git(repo, "worktree", "add", str(tmp_path / "second"), branch)
    if main_ref.startswith("origin/"):
        _git(repo, "update-ref", f"refs/remotes/{main_ref}", head)

    dispatch = tmp_path / "dispatch.json"
    args = ["--repo", str(repo), "--main-ref", main_ref, "--dispatch-file", str(dispatch),
            "--receive", "P1.2", "--head", head, "--action", "merge-check", "--next-owner", "main"]
    assert wf.main(args) == 2 and not dispatch.exists()
    wf.save_dispatch(dispatch, [], task="P1.2", head=head, action="merge-check", next_owner="main",
                     note="旧版本的错误回执", merge_verified=True, merge_sha=head)
    data = wf.inspect_repo(repo, main_ref, dispatch_path=dispatch)
    assert not data["counts"].get("manual_merge") and not data["counts"].get("done")
    assert not data["next_action"] and data["active_work"][0]["state"] == "check-branch"
    assert "--action merge-check" not in wf.render_text(data)


def test_no_handoff_allows_separate_delivery_branch_after_fast_forward(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", branch="task/worker")
    wt = _add_worktree(repo, tmp_path, "worker", None)
    _git(repo, "merge", "--ff-only", "task/worker")
    assert _git(repo, "rev-parse", "main") == _git(wt, "rev-parse", "HEAD")
    _cli_merge_check(repo, wt, tmp_path / "dispatch.json")


def test_no_handoff_never_guesses_card_or_overrides_authorization(tmp_path):
    repo = _repo(tmp_path)
    wt = _add_worktree(repo, tmp_path, "worker", None)
    _git(repo, "merge", "--ff-only", "task/worker")
    args = ["--repo", str(repo), "--main-ref", "main", "--receive", "P1.2", "--next-owner", "main",
            "--head", _git(wt, "rev-parse", "HEAD"), "--action", "merge-check"]
    for status, authorized, branch in [("review", True, ""), ("review", True, "task/other"),
                                       ("review", False, "task/worker"), ("blocked", True, "task/worker"),
                                       ("queued", True, "task/worker"), ("active", True, "task/worker")]:
        _card(repo, "P1.2", status=status, authorized=authorized, branch=branch)
        assert wf.main(args) == 2
    _card(repo, "P1.2", branch="task/worker")
    _card(repo, "OTHER", branch="task/worker")
    assert wf.main(args) == 2
    assert not wf.default_dispatch_path(repo).exists()


def test_authorized_active_card_without_worker_is_visible_not_silently_dropped(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="active", authorized=True)
    _add_worktree(repo, tmp_path, "unrelated", None)
    data = wf.inspect_repo(repo, main_ref="main")

    assert data["next_action"] is None
    active, = data["active_work"]
    assert active["state"] == "missing-worker" and active["worktree"] == ""
    assert "没有匹配的工作树" in wf.render_text(data)


def test_unauthorized_and_blocked_cards_are_not_resumed(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "BLOCKED", status="active", authorized=False)
    _card(repo, "WAIT", status="blocked", authorized=True)
    _card(repo, "QUEUE", status="queued", authorized=True)
    _add_worktree(repo, tmp_path, "queue", _handoff(task="QUEUE"))
    data = wf.inspect_repo(repo, main_ref="main")

    assert data["active_work"] == []
    assert data["next_action"] is None and not data["card_errors"]
    text = wf.render_text(data)
    assert "WAIT" in text and "BLOCKED" in text and "QUEUE" in text


def test_waiting_card_cannot_bank_a_verified_receipt(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="blocked")
    wt = _add_worktree(repo, tmp_path, "worker", _handoff())
    _git(repo, "merge", "--no-ff", "task/worker", "-m", "integrate")
    dispatch = tmp_path / "dispatch.json"
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", _git(wt, "rev-parse", "HEAD"), "--action", "merge-check",
                    "--next-owner", "main"]) == 2
    assert not dispatch.exists()
    _card(repo, "P1.2")
    assert wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)["next_action"]["kind"] == "merged"


def test_duplicate_handoffs_do_not_dispatch_two_owners(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _add_worktree(repo, tmp_path, "first", _handoff())
    _add_worktree(repo, tmp_path, "second", _handoff())
    data = wf.inspect_repo(repo, main_ref="main")
    assert data["next_action"] is None and data["card_errors"]
    _card(repo, "P1.2", branch="task/second")
    data = wf.inspect_repo(repo, main_ref="main")
    assert data["next_action"]["branch"] == "task/second" and len(data["actionable"]) == 1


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
    assert second["active_work"][0]["state"] == "check-receipt"
    assert "先核对在途任务" in wf.render_text(second)


def test_restart_prefers_receipted_worker_over_primary_with_same_handoff(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    _git(repo, "commit", "--allow-empty", "-m", "old\n\nYD-Handoff: " + json.dumps(_handoff()))
    wt = _add_worktree(repo, tmp_path, "review", _handoff())
    head = _git(wt, "rev-parse", "HEAD")
    args = ["--repo", str(repo), "--main-ref", "main", "--json"]
    assert wf.main([*args, "--receive", "P1.2", "--head", head, "--action", "review",
                    "--next-owner", "reviewer"]) == 0
    data = json.loads(subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", wf.__file__, *args]))
    assert data["next_action"] is None and not data["card_errors"]
    pending, = data["active_work"]
    assert pending["state"] == "check-receipt" and pending["next_owner"] == "reviewer"
    assert pending["head"] == head and Path(pending["worktree"]) == wt


def test_wrong_receipt_action_cannot_hide_review_handoff(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2")
    wt = _add_worktree(repo, tmp_path, "review", _handoff())
    dispatch = tmp_path / "dispatch.json"
    head = _git(wt, "rev-parse", "HEAD")
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", head, "--action", "resume", "--next-owner", "worker"]) == 2
    assert not dispatch.exists()
    wf.save_dispatch(dispatch, [], task="P1.2", head=head, action="resume", next_owner="worker", note="错误类型")
    data = wf.inspect_repo(repo, main_ref="main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if Path(r["path"]) == wt)
    assert row["kind"] == "review" and data["next_action"]["kind"] == "review"
    assert data["active_work"][0]["next_owner"] == "main"


def test_card_blocked_overrides_review_handoff(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status="blocked", authorized=True)
    _add_worktree(repo, tmp_path, "review", _handoff())
    data = wf.inspect_repo(repo, main_ref="main")
    row = next(r for r in data["worktrees"] if (r.get("handoff") or {}).get("task") == "P1.2")
    assert row["kind"] == "blocked" and data["next_action"] is None
    assert not any(r["kind"] == "review" for r in data["worktrees"])


def test_blocked_text_preserves_both_reasons_and_recheck_triggers(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "WAIT", status="blocked")
    card = repo / "docs/tasks/WAIT.md"
    card.write_text(card.read_text(encoding="utf-8") + "blocked_by: 缺少确认\n", encoding="utf-8")
    _add_worktree(repo, tmp_path, "wait", _handoff(task="WAIT", status="blocked", trigger="外部检查返回"))
    _card(repo, "LATER", status="blocked")
    _add_worktree(repo, tmp_path, "later", _handoff(task="LATER", status="blocked", blocked_by="等待依赖", trigger="依赖就绪"))
    data = wf.inspect_repo(repo, "main")
    text = wf.render_text(data)
    wait = next(line for line in text.splitlines() if line.startswith("[blocked] WAIT"))
    assert "缺少确认" in wait and "user-approved" in wait
    assert "外部检查返回" in text and "等待依赖" in text and "依赖就绪" in text
    assert not data["active_work"] and not data["next_action"]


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


def _squash_blocked_delivery(repo, tmp_path):
    wt = _add_worktree(repo, tmp_path, "delivery", None)
    note = _handoff(status="blocked", branch="task/delivery", blocked_by="等待旧验证")
    (wt / "delivery.txt").write_text("final", encoding="utf-8")
    _git(wt, "commit", "-am", "wait\n\nYD-Handoff: " + json.dumps(note, ensure_ascii=False))
    _git(repo, "merge", "--squash", "task/delivery")
    _git(repo, "commit", "-m", "integrate delivery")
    return wt


def test_blocked_delivery_rechecks_squash_then_recovers_across_processes(tmp_path):
    repo = _repo(tmp_path)
    wt = _squash_blocked_delivery(repo, tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    dispatch = tmp_path / "dispatch.json"
    args = [sys.executable, "-I", "-B", "-X", "utf8", wf.__file__, "--repo", str(repo),
            "--main-ref", "main", "--dispatch-file", str(dispatch), "--json"]

    def scan():
        data = json.loads(subprocess.check_output(args, encoding="utf-8"))
        row = next(r for r in data["worktrees"] if r["branch"] == "task/delivery")
        return data, row

    pending, row = scan()
    assert row["merge_reason"] == "aggregate-patch-equivalent"
    assert row["kind"] == "merged" and pending["next_action"]["action"] == "merge-check"
    assert "等待旧验证" not in wf.render_text(pending) and not dispatch.exists()
    _cli_merge_check(repo, wt, dispatch)
    receipt = dispatch.read_bytes()
    (repo / "base.txt").write_text("later", encoding="utf-8")
    _git(repo, "commit", "-am", "advance main")
    recovered, row = scan()
    assert row["kind"] == "done" and row["handoff"]["status"] == "blocked"
    assert not recovered["next_action"] and not recovered["active_work"]
    assert "等待旧验证" not in wf.render_text(recovered) and dispatch.read_bytes() == receipt
    _git(repo, "reset", "--hard", "HEAD~2")
    reverted, row = scan()
    assert not row["merged"] and row["kind"] == "blocked"
    assert "等待旧验证" in wf.render_text(reverted) and not reverted["next_action"]


def test_blocked_delivery_does_not_close_over_dirty_files(tmp_path):
    repo = _repo(tmp_path)
    wt = _squash_blocked_delivery(repo, tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    dispatch = tmp_path / "dispatch.json"
    head = _git(wt, "rev-parse", "HEAD")
    wf.save_dispatch(dispatch, [], task="P1.2", head=head, action="merge-check", next_owner="main",
                     note="此前已核验", merge_verified=True, merge_sha=_git(repo, "rev-parse", "HEAD"))
    before = dispatch.read_bytes()
    (wt / "notes.md").write_text("local notes", encoding="utf-8")
    data = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if r["branch"] == "task/delivery")
    assert row["kind"] == "merged_dirty" and row["dirty"] and row["merged"]
    assert not data["next_action"] and "等待旧验证" not in wf.render_text(data)
    assert wf.main(["--repo", str(repo), "--main-ref", "main", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", head, "--action", "merge-check", "--next-owner", "main"]) == 2
    assert dispatch.read_bytes() == before


@pytest.mark.parametrize("status,authorized,branch", [
    ("blocked", True, "task/delivery"), ("queued", True, "task/delivery"),
    ("active", True, "task/delivery"), ("review", True, "task/delivery"),
    ("done", False, "task/delivery"), ("done", True, "task/other"), ("done", True, ""),
])
def test_blocked_delivery_keeps_real_blocks_and_ambiguous_ownership(tmp_path, status, authorized, branch):
    repo = _repo(tmp_path)
    _squash_blocked_delivery(repo, tmp_path)
    _card(repo, "P1.2", status, authorized, branch=branch)
    data = wf.inspect_repo(repo, "main")
    assert data["counts"].get("blocked") == 1 and not data["next_action"]
    assert "等待旧验证" in wf.render_text(data)


@pytest.mark.parametrize("main_ref,note_branch", [
    ("refs/heads/task/delivery", "task/delivery"),
    ("origin/task/delivery", "task/delivery"),
    ("main", "task/other"),
])
def test_blocked_delivery_rejects_mainline_or_foreign_note_even_with_receipt(tmp_path, main_ref, note_branch):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    wt = _add_worktree(repo, tmp_path, "delivery", _handoff(status="blocked", branch=note_branch))
    _git(repo, "merge", "--ff-only", "task/delivery")
    head = _git(wt, "rev-parse", "HEAD")
    if main_ref.startswith("origin/"):
        _git(repo, "update-ref", f"refs/remotes/{main_ref}", head)
    dispatch = tmp_path / "dispatch.json"
    wf.save_dispatch(dispatch, [], task="P1.2", head=head, action="merge-check", next_owner="main",
                     note="旧回执", merge_verified=True, merge_sha=head)
    data = wf.inspect_repo(repo, main_ref, dispatch_path=dispatch)
    assert data["counts"].get("blocked") == 1 and not data["next_action"]
    assert not data["counts"].get("done")


@pytest.mark.parametrize("ref", ["task/delivery~0", "refs/tags/release"])
def test_blocked_delivery_cannot_use_own_revision_as_main(tmp_path, ref):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    wt = _add_worktree(repo, tmp_path, "delivery", _handoff(status="blocked", branch="task/delivery"))
    _git(repo, "tag", "release", "task/delivery")
    dispatch = tmp_path / "dispatch.json"
    data = wf.inspect_repo(repo, ref, dispatch_path=dispatch)
    assert data["counts"].get("blocked") == 1 and not data["next_action"]
    assert wf.main(["--repo", str(repo), "--main-ref", ref, "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", _git(wt, "rev-parse", "HEAD"),
                    "--action", "merge-check", "--next-owner", "main"]) == 2
    assert not dispatch.exists()


@pytest.mark.parametrize("status", ["done", "review"])
def test_done_delivery_cannot_check_itself_as_main(tmp_path, status):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", status, branch="task/delivery")
    wt = _add_worktree(repo, tmp_path, "delivery", _handoff(status=status, branch="task/delivery"))
    _git(repo, "merge", "--ff-only", "task/delivery")
    dispatch = tmp_path / "dispatch.json"
    assert wf.main(["--repo", str(repo), "--main-ref", "task/delivery~0", "--dispatch-file", str(dispatch),
                    "--receive", "P1.2", "--head", _git(wt, "rev-parse", "HEAD"),
                    "--action", "merge-check", "--next-owner", "main"]) == 2
    assert not dispatch.exists()
    data = wf.inspect_repo(repo, "task/delivery~0", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if r["branch"] == "task/delivery")
    assert not row["merged"] and row["kind"] == "blocked"


@pytest.mark.parametrize("delivery", ["squash", "single", "fast-forward"])
def test_blocked_delivery_reopens_after_full_revert(tmp_path, delivery):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    if delivery == "squash":
        wt = _squash_blocked_delivery(repo, tmp_path)
    else:
        wt = _add_worktree(repo, tmp_path, "delivery", _handoff(status="blocked", branch="task/delivery"))
        if delivery == "single":
            _git(repo, "merge", "--squash", "task/delivery")
            _git(repo, "commit", "-m", "single commit squash")
        else:
            _git(repo, "merge", "--ff-only", "task/delivery")
    dispatch = tmp_path / "dispatch.json"
    _cli_merge_check(repo, wt, dispatch)
    receipt = dispatch.read_bytes()
    _git(repo, "revert", "--no-edit", "HEAD")
    (repo / "base.txt").write_text("later", encoding="utf-8")
    _git(repo, "commit", "-am", "unrelated advance")
    reverted = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    row = next(r for r in reverted["worktrees"] if r["branch"] == "task/delivery")
    assert row["kind"] == "blocked" and not row["merged"] and not reverted["next_action"]
    _git(repo, "revert", "--no-edit", "HEAD~1")
    restored = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert restored["counts"].get("done") == 1 and dispatch.read_bytes() == receipt


@pytest.mark.parametrize("via", ["merge", "extra-path", "split-reapply", "multicommit-ff"])
def test_delivery_revert_and_restore_history(tmp_path, via):
    repo = _repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    _card(repo, "P1.2", "done", branch="task/delivery")
    wt = _add_worktree(repo, tmp_path, "delivery", None)
    note = _handoff(status="blocked", branch="task/delivery", base_sha=base)
    (wt / "delivery.txt").write_text("final", encoding="utf-8")
    (wt / "finish.txt").write_text("ready", encoding="utf-8")
    _git(wt, "add", "delivery.txt", "finish.txt")
    _git(wt, "commit", "-m", "wait\n\nYD-Handoff: " + json.dumps(note, ensure_ascii=False))
    head = _git(wt, "rev-parse", "HEAD")
    if via == "multicommit-ff":
        _git(repo, "merge", "--ff-only", "task/delivery")
    else:
        _git(repo, "merge", "--squash", "task/delivery")
        _git(repo, "commit", "-m", "integrate delivery")
    dispatch = tmp_path / "dispatch.json"
    _cli_merge_check(repo, wt, dispatch)
    receipt = dispatch.read_bytes()
    if via == "merge":
        _git(repo, "switch", "-c", "undo")
    _git(repo, "revert", "--no-commit", f"{base}..HEAD")
    if via == "extra-path":
        (repo / "base.txt").write_text("later", encoding="utf-8")
    _git(repo, "commit", "-am", "undo")
    undo = _git(repo, "rev-parse", "HEAD")
    if via == "merge":
        _git(repo, "switch", "main")
        _git(repo, "merge", "--no-ff", "undo", "-m", "integrate undo")
    data = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    row = next(r for r in data["worktrees"] if r["branch"] == "task/delivery")
    assert not row["merged"] and row["kind"] == "blocked" and not data["next_action"]
    if via == "split-reapply":
        _git(repo, "cherry-pick", head + "~1")
        assert wf.inspect_repo(repo, "main", dispatch_path=dispatch)["counts"].get("blocked") == 1
        _git(repo, "cherry-pick", head)
    elif via == "merge":
        _git(repo, "switch", "-c", "redo")
        _git(repo, "revert", "--no-edit", undo)
        _git(repo, "switch", "main")
        _git(repo, "merge", "--no-ff", "redo", "-m", "integrate redo")
    else:
        _git(repo, "revert", "--no-edit", undo)
    assert wf.inspect_repo(repo, "main", dispatch_path=dispatch)["counts"].get("done") == 1
    assert dispatch.read_bytes() == receipt


def test_blocked_delivery_rejects_unrelated_fast_forward_base(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    other = _add_worktree(repo, tmp_path, "other", None)
    card = repo / "docs/tasks/P1.2.md"
    card.write_text(card.read_text(encoding="utf-8") + f"base_sha: {_git(other, 'rev-parse', 'HEAD')}\n",
                    encoding="utf-8")
    _add_worktree(repo, tmp_path, "delivery", _handoff(status="blocked", branch="task/delivery"))
    _git(repo, "merge", "--ff-only", "task/delivery")
    data = wf.inspect_repo(repo, "main")
    assert data["counts"].get("blocked") == 1 and not data["next_action"]


def test_blocked_delivery_fast_forward_hides_only_matching_primary_note(tmp_path):
    repo = _repo(tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    note = _handoff(status="blocked", branch="task/delivery", blocked_by="旧检查")
    wt = _add_worktree(repo, tmp_path, "delivery", note)
    _git(repo, "merge", "--ff-only", "task/delivery")
    dispatch = tmp_path / "dispatch.json"
    _cli_merge_check(repo, wt, dispatch)
    data = wf.inspect_repo(repo, "main", dispatch_path=dispatch)
    assert data["counts"].get("done") == 1 and "旧检查" not in wf.render_text(data)
    assert "交接分支与任务卡不符" not in wf.render_text(data)
    _git(repo, "commit", "--allow-empty", "-m", "new\n\nYD-Handoff: " + json.dumps(note, ensure_ascii=False))
    assert "旧检查" in wf.render_text(wf.inspect_repo(repo, "main", dispatch_path=dispatch))


def test_blocked_delivery_renders_pending_check_alongside_review(tmp_path):
    repo = _repo(tmp_path)
    wt = _squash_blocked_delivery(repo, tmp_path)
    _card(repo, "P1.2", "done", branch="task/delivery")
    _card(repo, "NEW", "review", branch="task/new")
    _add_worktree(repo, tmp_path, "new", _handoff(task="NEW", branch="task/new"))
    data = wf.inspect_repo(repo, "main")
    assert data["next_action"]["task"] == "NEW"
    text = wf.render_text(data)
    assert f"--receive P1.2 --head {_git(wt, 'rev-parse', 'HEAD')} --action merge-check" in text
    assert text.count("--receive NEW ") == 1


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

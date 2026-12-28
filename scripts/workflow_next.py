"""主线调度：读取显式任务卡、Git 状态和尾注，给主窗口下一步。

只读仓库、工作树和谜踪/任务卡文件；不改分支、不提交、不推送、不合并、不启动进程。
- 已结束的 worker 在最后一条提交正文写 YD-Handoff JSON；旧 worktree 没有尾注只报告，不派工。
- 主窗口处理 review/active 后写 YD-Dispatch 回执（显式状态文件或本提交尾注均可），不再循环推荐旧 HEAD。
- 任务卡 `docs/tasks/<id>.md` 只保留本任务的授权、角色、停止点；已完成结果由当前工作证明，不靠历史永久截断。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

STATUSES = {"active", "blocked", "review", "done"}
CARD_FIELDS = {"task", "status", "owner", "next_owner", "next_action", "stop_point", "trigger", "authorized"}
ACTION_ORDER = {
    "review": 0,
    "review_dirty": 1,
    "resume_dirty": 2,
    "resume": 3,
    "merged": 4,
    "done_unmerged": 5,
    "invalid": 6,
}
LABELS = {
    "review": "待审查",
    "review_dirty": "工作树有未提交改动，先续派原负责人核对",
    "resume_dirty": "续派同一负责人（有未提交改动）",
    "resume": "续派同一负责人（仍为 active）",
    "merged": "已确认合入 main，待回写 done",
    "done_unmerged": "标记 done 但没有可核验的合入证据",
    "invalid": "交接尾注无效",
    "unregistered": "未登记交接尾注",
    "blocked": "阻塞，不派工",
    "done": "已完成",
    "primary": "主工作区",
    "missing": "工作树目录缺失（仅登记）",
    "handled": "主窗口已回执处理，等待下一提交或授权",
}


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=check,
    )


def parse_handoff(body: str) -> tuple[dict | None, str]:
    """每个提交只允许一条尾注；工具取正文最后一条，不猜第一条。"""
    lines = [line for line in (body or "").splitlines() if line.startswith("YD-Handoff:")]
    if not lines:
        return None, ""
    if len(lines) > 1:
        return None, "同一提交有多条 YD-Handoff，请保留一条"
    raw = lines[-1].split(":", 1)[1].strip()
    try:
        data = json.loads(raw)
    except Exception as exc:
        return None, f"YD-Handoff 不是合法 JSON：{exc}"
    if not isinstance(data, dict):
        return None, "YD-Handoff 必须是对象"
    task = str(data.get("task", "")).strip()
    status = str(data.get("status", "")).strip()
    action = str(data.get("next_action", "")).strip()
    stop = str(data.get("stop_point", "")).strip()
    if not task:
        return None, "YD-Handoff 缺少 task"
    if status not in STATUSES:
        return None, f"YD-Handoff status 无效：{status}"
    if not action:
        return None, "YD-Handoff 缺少 next_action"
    if not stop:
        return None, "YD-Handoff 缺少 stop_point"
    if status == "blocked" and not (str(data.get("blocked_by", "")).strip()
                                    or str(data.get("trigger", "")).strip()):
        return None, "blocked 必须写 blocked_by 或 trigger"
    return data, ""


def parse_worktrees(text: str) -> list[dict]:
    items: list[dict] = []
    current: dict = {}
    for line in (text or "").splitlines() + [""]:
        if not line:
            if current:
                items.append(current)
                current = {}
            continue
        if line.startswith("worktree "):
            current["path"] = line[len("worktree "):]
        elif line.startswith("HEAD "):
            current["head"] = line[len("HEAD "):]
        elif line.startswith("branch "):
            current["branch"] = line[len("branch "):].replace("refs/heads/", "")
        elif line == "detached":
            current["detached"] = True
        elif line.startswith("bare"):
            current["bare"] = True
    return items


def parse_priorities(text: str) -> list[dict]:
    rows = []
    for line in (text or "").splitlines():
        m = re.match(r"^\|\s*(P\d+(?:\.\d+)?)\s+([^|]+)\|", line)
        if m:
            rows.append({"id": m.group(1), "title": m.group(2).strip()})
    return rows


def parse_card(text: str, card_path: Path) -> tuple[dict | None, str]:
    """任务卡是显式控制面，不写默认授权，不用旧提交当当前状态。"""
    fields = {}
    for line in (text or "").splitlines():
        match = re.match(r"^([a-z_]+):\s*(.*?)\s*$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key in fields:
            return None, f"任务卡字段重复：{key}"
        fields[key] = value
    missing = CARD_FIELDS - set(fields)
    if missing:
        return None, f"任务卡缺少：{', '.join(sorted(missing))}"
    if fields["status"] not in STATUSES:
        return None, f"任务卡 status 无效：{fields['status']}"
    if not fields["next_action"] or not fields["stop_point"] or not fields["task"]:
        return None, "任务卡缺 task/next_action/stop_point"
    auth = fields["authorized"].lower()
    if auth not in {"true", "false"}:
        return None, "任务卡 authorized 必须是 true 或 false"
    fields["authorized"] = auth == "true"
    fields["path"] = str(card_path)
    return fields, ""


def default_dispatch_path(repo: Path) -> Path:
    common = git(repo, "rev-parse", "--git-common-dir").stdout.strip()
    root = (repo / common).resolve()
    return root / "yd-dispatch.json"


def load_dispatch(path: Path) -> list[dict] | None:
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError("dispatch 回执必须是数组")
    out = []
    for d in raw:
        if not isinstance(d, dict) or not all(str(d.get(k, "")).strip() for k in ("task", "head", "action", "next_owner")):
            raise ValueError("dispatch 回执缺 task/head/action/next_owner")
        out.append(d)
    return out


def save_dispatch(path: Path, rows: list[dict], *, task: str, head: str, action: str,
                  next_owner: str, note: str, merge_verified: bool = False,
                  merge_sha: str = "", merge_reason: str = "") -> list[dict]:
    """主窗口确认已处理后写本地回执；merge-check 必须绑定当时可见的合入证据。"""
    rows = [r for r in rows if not (r["task"] == task and r["head"] == head and r["action"] == action)]
    rows.append({"task": task, "head": head, "action": action,
                 "next_owner": next_owner, "note": note,
                 "merge_verified": bool(merge_verified), "merge_sha": merge_sha,
                 "merge_reason": merge_reason})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rows


def merge_evidence(p: Path, repo: Path, head: str, tree: str, main_sha: str, main_tree: str) -> tuple[bool, str]:
    """祖先、patch-id 等价或主线上有同树同主题提交；孤立同树不直接算已合入。"""
    if not tree or not head:
        return False, ""
    if git(p, "merge-base", "--is-ancestor", head, main_sha, check=False).returncode == 0:
        return True, "ancestor"
    cherry = git(p, "cherry", main_sha, head, check=False)
    lines = [line for line in cherry.stdout.splitlines() if line.strip()]
    if cherry.returncode == 0 and lines and all(line.startswith("-") for line in lines):
        return True, "patch-equivalent"
    if tree == main_tree:
        subject = git(p, "log", "-1", "--format=%s", head, check=False).stdout.strip()
        main_log = git(p, "log", main_sha, "--format=%s%x09%T", check=False).stdout.splitlines()
        if any(line == f"{subject}\t{tree}" for line in main_log):
            return True, "tree-equal-subject"
    return False, ""
def inspect_worktree(path: str, *, repo: Path, main_sha: str, main_tree: str,
                     main_path: str | None = None, cards: dict[str, dict] | None = None,
                     dispatch: list[dict] | None = None) -> dict:
    p = Path(path)
    base = {
        "path": str(p), "head": "", "tree": "", "branch": "(detached)", "dirty": False,
        "modified": 0, "untracked": 0, "subject": "", "handoff": None,
        "handoff_error": "", "merged": False, "merge_reason": "", "ahead": None,
        "behind": None, "kind": "unregistered", "label": LABELS["unregistered"],
        "card": None, "card_error": "", "received_action": "", "received_head": "",
    }
    if not p.exists():
        base.update(kind="missing", label=LABELS["missing"])
        return base
    try:
        head = git(p, "rev-parse", "HEAD").stdout.strip()
        tree = git(p, "rev-parse", "HEAD^{tree}").stdout.strip()
        branch = git(p, "branch", "--show-current").stdout.strip()
        status = git(p, "status", "--porcelain").stdout.splitlines()
        subject = git(p, "log", "-1", "--format=%s").stdout.strip()
        body = git(p, "log", "-1", "--format=%B").stdout
    except Exception as exc:
        base.update(kind="invalid", label="无法读取工作树", handoff_error=str(exc).strip())
        return base
    modified = sum(1 for line in status if line and not line.startswith("??"))
    untracked = sum(1 for line in status if line.startswith("??"))
    dirty = modified + untracked > 0
    handoff, error = parse_handoff(body)
    merged, merge_reason = merge_evidence(p, repo, head, tree, main_sha, main_tree)
    ahead = behind = None
    counts = git(p, "rev-list", "--left-right", "--count", f"{main_sha}...HEAD", check=False)
    if counts.returncode == 0:
        parts = counts.stdout.split()
        if len(parts) == 2:
            behind, ahead = int(parts[0]), int(parts[1])

    task = str((handoff or {}).get("task", "")).strip()
    card = (cards or {}).get(task) if task else None
    card_error = ""
    if task and card is None:
        card_error = f"找不到任务卡 docs/tasks/{task}.md"
    elif card is not None and handoff is not None and card.get("status") != handoff["status"]:
        # 当前任务卡的 blocked/done 是主线状态，旧提交尾注不可将其重开。
        if card.get("status") not in {"blocked", "done"}:
            card_error = f"任务卡 status={card.get('status')} 与尾注 status={handoff['status']} 不一致"

    received = ""
    received_head = ""
    received_merge_verified = False
    received_merge_sha = ""
    if handoff is not None:
        # 回执按时间追加；同一 HEAD 有多条时以最后一条为准，避免旧 review 回执遮住后续 merge-check。
        for d in dispatch or []:
            if d.get("task") == task and d.get("head") == head:
                received = d.get("action", "")
                received_head = d.get("head", "")
                received_merge_verified = d.get("merge_verified") is True
                received_merge_sha = d.get("merge_sha", "")

    kind = "unregistered"
    if main_path and p.resolve() == Path(main_path).resolve():
        kind = "primary"
    elif error:
        kind = "invalid"
    elif handoff is None:
        kind = "unregistered"
    else:
        status_value = handoff["status"]
        if status_value == "blocked":
            kind = "blocked"
        elif status_value == "done":
            kind = "done" if merged and not dirty else "done_unmerged"
        elif dirty:
            # 工作树在回执后出现新改动时重新进入队列，回执只消费当时的状态。
            if status_value == "review":
                kind = "review_dirty"
            elif status_value == "active":
                kind = "resume_dirty"
        else:
            # merge-check 回执只有绑定已核验、且仍属于当前 main 历史的 SHA 才能收口。
            receipt_still_on_main = bool(
                received == "merge-check" and received_merge_verified and received_merge_sha
                and git(p, "merge-base", "--is-ancestor", received_merge_sha, main_sha, check=False).returncode == 0
            )
            if merged:
                kind = "done" if receipt_still_on_main else "merged"
            elif received == "merge-check" and not receipt_still_on_main:
                # 早到或失效的 merge-check 不消费状态；未来合入仍需重新核验。
                kind = "review_dirty" if dirty else ("review" if status_value == "review" else "resume")
            elif received:
                kind = "handled"
            elif status_value == "review":
                kind = "review_dirty" if dirty else "review"
            elif status_value == "active":
                kind = "resume_dirty" if dirty else "resume"

    if card_error and kind in ACTION_ORDER:
        kind = "invalid"
    elif handoff is not None and card is not None and not card.get("authorized") and kind in ACTION_ORDER:
        kind = "blocked"
    elif handoff is not None and card is not None and card.get("status") == "blocked":
        kind = "blocked"
    elif handoff is not None and card is not None and card.get("status") == "done":
        kind = "done" if merged and not dirty else "done_unmerged"

    result = base
    result.update({
        "head": head, "tree": tree, "branch": branch or "(detached)",
        "dirty": dirty, "modified": modified, "untracked": untracked, "subject": subject,
        "handoff": handoff, "handoff_error": error, "merged": merged,
        "merge_reason": merge_reason, "ahead": ahead, "behind": behind,
        "kind": kind, "label": LABELS.get(kind, kind), "card": card,
        "card_error": card_error, "received_action": received, "received_head": received_head,
    })
    return result


def _action_for(row: dict) -> str:
    if row["kind"] == "review":
        return "review"
    if row["kind"] in {"review_dirty", "resume_dirty", "resume"}:
        return "resume"
    if row["kind"] in {"merged", "done_unmerged"}:
        return "merge-check"
    if row["kind"] == "invalid":
        return "fix-handoff"
    if row["kind"] == "missing":
        return "prune-worktree"
    return "inspect"


def inspect_repo(repo: Path, main_ref: str = "origin/main", *, dispatch_path: Path | None = None) -> dict:
    repo = repo.resolve()
    main_sha = git(repo, "rev-parse", main_ref).stdout.strip()
    main_tree = git(repo, "rev-parse", f"{main_ref}^{{tree}}").stdout.strip()
    worktrees = parse_worktrees(git(repo, "worktree", "list", "--porcelain").stdout)
    main_path = worktrees[0].get("path") if worktrees else None
    cards: dict[str, dict] = {}
    card_errors: list[str] = []
    tasks_dir = repo / "docs" / "tasks"
    if tasks_dir.exists():
        for card_path in sorted(tasks_dir.glob("*.md")):
            card, error = parse_card(card_path.read_text(encoding="utf-8"), card_path)
            if card:
                cards[card["task"]] = card
            else:
                card_errors.append(f"{card_path.name}: {error}")
    dispatch_file = dispatch_path or default_dispatch_path(repo)
    try:
        dispatch = load_dispatch(dispatch_file)
    except Exception as exc:
        dispatch = []
        card_errors.append(f"dispatch 回执无效：{exc}")
    rows = []
    for wt in worktrees:
        if wt.get("bare"):
            continue
        rows.append(inspect_worktree(
            wt["path"], repo=repo, main_sha=main_sha, main_tree=main_tree,
            main_path=main_path, cards=cards, dispatch=dispatch,
        ))
    priority_file = repo / "docs" / "PRIORITIES.md"
    priorities = parse_priorities(priority_file.read_text(encoding="utf-8")) if priority_file.exists() else []
    actionable = [r for r in rows if r["kind"] in ACTION_ORDER]
    # 只派显式授权、未完成的任务卡；同一任务只用一个窗口，脏树先回原负责人。
    actionable = [r for r in actionable if r.get("card") and r["card"].get("authorized")]
    actionable.sort(key=lambda r: (ACTION_ORDER[r["kind"]], r["path"]))
    next_action = None
    for top in actionable:
        base_action = (top["handoff"] or {}).get("next_action", _action_for(top))
        if top["kind"] in {"review_dirty", "resume_dirty", "resume"}:
            action_text = "续派原负责人核对并提交当前差异；" + base_action
        elif top["kind"] == "merged":
            action_text = "核对 main 树并回写 done/收尾；" + base_action
        elif top["kind"] == "done_unmerged":
            action_text = "核对未合入原因，不得标记完成；" + base_action
        elif top["kind"] == "invalid":
            action_text = "先修复任务卡/交接尾注；" + (top["handoff_error"] or top.get("card_error", ""))
        else:
            action_text = base_action
        next_action = {
            "kind": top["kind"], "label": top["label"],
            "task": (top["handoff"] or {}).get("task", ""),
            "path": top["path"], "branch": top["branch"], "head": top["head"],
            "next_action": action_text,
            "stop_point": (top["handoff"] or {}).get("stop_point", ""),
            "handoff_error": top["handoff_error"] or top.get("card_error", ""),
            "action": _action_for(top),
        }
        break
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    return {
        "main_ref": main_ref, "main_sha": main_sha, "main_tree": main_tree,
        "worktrees": rows, "counts": counts,
        "actionable": [r["path"] for r in actionable],
        "next_action": next_action, "priority_candidates": priorities,
        "dispatch_path": str(dispatch_file), "card_errors": card_errors,
    }


def render_text(data: dict) -> str:
    lines = [
        f"主线调度 · {data['main_ref']} {data['main_sha'][:12]} · tree {data['main_tree'][:12]}",
        f"工作树 {len(data['worktrees'])} 个；" + "，".join(
            f"{LABELS.get(k, k)} {v}" for k, v in sorted(data["counts"].items())
        ),
        "",
    ]
    for row in data["worktrees"]:
        task = (row["handoff"] or {}).get("task", "")
        tag = f"{row['kind']} {task}".strip()
        flags = []
        if row["dirty"]:
            flags.append(f"脏 +{row['modified']}/?{row['untracked']}")
        if row["merged"]:
            flags.append(f"已合入({row['merge_reason']})")
        if row["handoff_error"]:
            flags.append(row["handoff_error"])
        if row.get("card_error"):
            flags.append(row["card_error"])
        if row.get("received_action"):
            flags.append(f"已回执:{row['received_action']}")
        suffix = (" · " + " · ".join(flags)) if flags else ""
        lines.append(f"- [{tag}] {row['branch']} @ {row['head'][:10]} {row['path']}{suffix}")
        if row["handoff"]:
            h = row["handoff"]
            lines.append(f"    下一步：{h.get('next_action', '')}")
            if h.get("blocked_by"):
                lines.append(f"    阻塞：{h['blocked_by']}")
            if h.get("trigger"):
                lines.append(f"    触发：{h['trigger']}")
            if h.get("stop_point"):
                lines.append(f"    停止点：{h['stop_point']}")
    for error in data.get("card_errors", []):
        lines.append(f"配置问题：{error}")
    lines.append("")
    nxt = data.get("next_action")
    if nxt:
        lines.append(f"建议下一动作：[{nxt['kind']}] {nxt['task']} @ {nxt['path']}")
        lines.append(f"  {nxt['next_action']}")
        lines.append(f"  收口命令：--receive {nxt['task']} --head {nxt['head']} --action {nxt['action']} --next-owner <下一负责人> --note <结果>")
        if nxt.get("stop_point"):
            lines.append(f"  停止点：{nxt['stop_point']}")
    else:
        lines.append("没有待处理的已交接任务。按 docs/PRIORITIES.md 选择下一项（先确认授权与前置）：")
        for p in data.get("priority_candidates", []):
            lines.append(f"  - {p['id']} {p['title']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", default=".", help="仓库根目录")
    parser.add_argument("--task", help="查看指定任务卡（只读）")
    parser.add_argument("--main-ref", default="origin/main", help="主线引用")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--dispatch-file", help="本地回执账本（默认在 Git 公共目录）")
    parser.add_argument("--receive", help="主窗口处理完后回执 task，避免重复推荐同一 HEAD")
    parser.add_argument("--head", help="回执对应提交")
    parser.add_argument("--action", choices=("review", "resume", "merge-check", "fix-handoff", "prune-worktree", "inspect"))
    parser.add_argument("--next-owner", help="下一负责人")
    parser.add_argument("--note", default="", help="闭环说明")
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    try:
        dispatch_file = Path(args.dispatch_file) if args.dispatch_file else default_dispatch_path(repo)
        if args.task:
            card_path = repo / "docs" / "tasks" / f"{args.task}.md"
            if not card_path.exists():
                print(f"workflow_next: 任务卡不存在：{card_path}", file=sys.stderr)
                return 2
            card, error = parse_card(card_path.read_text(encoding="utf-8"), card_path)
            if error or not card:
                print(f"workflow_next: {error}", file=sys.stderr)
                return 2
            if args.json:
                print(json.dumps(card, ensure_ascii=False, indent=2))
            else:
                print(json.dumps(card, ensure_ascii=False, indent=2))
            return 0
        if args.receive:
            if not all((args.receive, args.head, args.action, args.next_owner)):
                print("workflow_next: --receive 需要 --head --action --next-owner（任务取 --receive）", file=sys.stderr)
                return 2
            current = load_dispatch(dispatch_file) or []
            before = inspect_repo(repo, args.main_ref, dispatch_path=dispatch_file)
            target = next((row for row in before["worktrees"]
                           if row["head"] == args.head
                           and (row.get("handoff") or {}).get("task") == args.receive), None)
            verified = bool(args.action == "merge-check" and target and target["merged"] and not target["dirty"])
            save_dispatch(
                dispatch_file, current, task=args.receive, head=args.head,
                action=args.action, next_owner=args.next_owner, note=args.note,
                merge_verified=verified,
                merge_sha=before["main_sha"] if verified else "",
                merge_reason=target["merge_reason"] if verified and target else "",
            )
        data = inspect_repo(repo, args.main_ref, dispatch_path=dispatch_file)
    except Exception as exc:
        print(f"workflow_next: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(render_text(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

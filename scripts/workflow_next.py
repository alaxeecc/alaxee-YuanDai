"""主线调度：读取显式任务卡、Git 状态和尾注，给主窗口下一步。

默认只读工作树、任务卡和回执；不提交、不推送、不合并、不唤醒会话。
- 已结束的 worker 在最后一条提交正文写 YD-Handoff JSON；旧 worktree 没有尾注只报告，不派工。
- 主窗口用 --receive 写本地回执，同一 HEAD 和未提交内容不重复建议已处理动作。
- 任务卡 `docs/tasks/<id>.md` 只保留本任务的授权、角色、停止点；已完成结果由当前工作证明，不靠历史永久截断。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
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
    "merged_dirty": "提交已合入，仍有本地改动待核对",
    "manual_merge": "无尾注，待人工核对合入",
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
            current["branch"] = line[len("branch "):].removeprefix("refs/heads/")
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


def matches_card(row: dict, card: dict) -> bool:
    return (row["card"] == card and (not card.get("branch") or row["branch"] == card["branch"]))


def matching_workers(rows: list[dict], card: dict) -> list[dict]:
    return [r for r in rows if r["kind"] != "primary" and matches_card(r, card)]


def active_work(cards: dict[str, dict], rows: list[dict]) -> list[dict]:
    """列出队列之外仍需主窗口核对的工作。分支只能帮助定位，不能触发派工。"""
    result = []
    for task, card in sorted(cards.items()):
        if not card["authorized"] or card["status"] not in {"active", "review"}:
            continue
        # 主工作区可能还保留同一任务的旧尾注。只有找不到 worker 才回看它。
        matches = matching_workers(rows, card) or [r for r in rows if r["kind"] == "primary" and matches_card(r, card)]
        next_owner = card["next_owner"]
        if matches:
            if len(matches) != 1 or matches[0]["kind"] not in {"handled", "primary", "review", "resume", "manual_merge"}:
                continue
            row = matches[0]
            if row["kind"] == "handled":
                state = "check-receipt"
                next_owner = row["received_owner"]
            elif row["kind"] == "manual_merge":
                state = "check-merge"
            else:
                state = "check-branch" if row["kind"] == "primary" else "check-handoff"
        else:
            # 新工作树的第一个提交可能沿用别的任务的尾注。仍须找回本卡指定的现场。
            matches = [r for r in rows if r["branch"] != "(detached)" and r["branch"] == card.get("branch")]
            row = matches[0] if len(matches) == 1 else None
            state = "check-branch" if row else "missing-worker"
        if row and row["dirty"] and state != "check-receipt":
            state = "worker-check-needed"
        result.append({"task": task, "status": card["status"], "owner": card["owner"],
                       "next_owner": next_owner,
                       "next_action": card["next_action"], "state": state,
                       "stop_point": card["stop_point"], "worktree": row["path"] if row else "",
                       "head": row["head"] if row else "", "dirty": bool(row and row["dirty"])})
    return result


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
    if fields["status"] not in STATUSES | {"queued"}:
        return None, f"任务卡 status 无效：{fields['status']}"
    if not fields["next_action"] or not fields["stop_point"] or not fields["task"]:
        return None, "任务卡缺 task/next_action/stop_point"
    auth = fields["authorized"].lower()
    if auth not in {"true", "false"}:
        return None, "任务卡 authorized 必须是 true 或 false"
    if fields["task"] != card_path.stem:
        return None, "任务卡 task 与文件名不符"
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
                  merge_sha: str = "", merge_reason: str = "", dirty_fingerprint: str = "") -> list[dict]:
    """主窗口确认已处理后写本地回执；merge-check 必须绑定当时可见的合入证据。"""
    rows = [r for r in rows if not (r["task"] == task and r["head"] == head and r["action"] == action)]
    rows.append({"task": task, "head": head, "action": action,
                 "next_owner": next_owner, "note": note,
                 "merge_verified": bool(merge_verified), "merge_sha": merge_sha,
                 "merge_reason": merge_reason})
    if dirty_fingerprint:
        rows[-1]["dirty_fingerprint"] = dirty_fingerprint
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rows


def dirty_fingerprint(p: Path, branch: str) -> str:
    """绑定分支、暂存对象和未暂存内容。无法可靠比对时不消费回执。"""
    try:
        raw = subprocess.check_output(
            ["git", "status", "--porcelain=v2", "-z", "--no-renames", "--untracked-files=all"],
            cwd=p, stderr=subprocess.PIPE,
        )
        if not raw:
            return ""
        digest = hashlib.sha256(os.fsencode(branch) + b"\0" + raw)
        for record in raw.rstrip(b"\0").split(b"\0"):
            if record.startswith(b"? "):
                name = record[2:]
            elif record.startswith(b"1 "):
                # v2 普通记录包含索引 blob ID。未暂存文件的内容要单独核对。
                fields = record.split(b" ", 8)
                xy, sub, name = fields[1], fields[2], fields[8]
                if sub != b"N...":
                    return ""
                if xy[1:] in (b".", b"D"):
                    continue
            else:
                return ""  # 冲突等特殊状态交人工处理。
            file = p / os.fsdecode(name)
            mode = file.lstat().st_mode
            content = hashlib.sha256()
            if stat.S_ISLNK(mode):
                content.update(os.fsencode(os.readlink(file)))
            elif stat.S_ISREG(mode):
                with file.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(65536), b""):
                        content.update(chunk)
            else:
                return ""
            digest.update(content.digest())
        return digest.hexdigest()
    except (OSError, subprocess.CalledProcessError):
        return ""


RAW_DIFF = ("--raw", "--no-abbrev", "--no-renames")


def first_parent_changes(p: Path, start: str, end: str) -> list[tuple[bool, set[str]]] | None:
    """从新到旧取每个提交对第一父提交的差异，合并提交也可带入撤销。"""
    history = git(p, "log", "--first-parent", "--diff-merges=first-parent", "--format=%x00%P",
                  *RAW_DIFF, f"{start}..{end}", check=False)
    if history.returncode:
        return None
    changes = []
    for entry in history.stdout.split("\0")[1:]:
        parents, _, raw = entry.partition("\n")
        if raw.strip():
            changes.append((len(parents.split()) > 1, set(raw.strip("\n").split("\n"))))
    return changes


def delivery_history(p: Path, base: str, head: str, since: str, main_sha: str) -> tuple[bool, bool]:
    """返回是否仍可核验、是否有完整 squash。恢复只能使用最近一次撤销之后的证据。"""
    source = git(p, "diff-tree", "-r", *RAW_DIFF, base, head, check=False)
    reverse = git(p, "diff-tree", "-r", *RAW_DIFF, head, base, check=False)
    changes = first_parent_changes(p, since, main_sha)
    if source.returncode or reverse.returncode or changes is None:
        return False, False
    # 比较路径、模式和前后完整对象 ID。单次 squash 仍须精确匹配，不能拼接零散提交。
    delta, inverse = set(source.stdout.splitlines()), set(reverse.stdout.splitlines())
    if not delta:
        return True, False
    squash = any(not merge and diff == delta for merge, diff in changes)
    for i, (_, diff) in enumerate(changes):
        if not inverse.issubset(diff):
            continue
        newer = changes[:i]
        if any(delta.issubset(change) for _, change in newer):
            return True, squash
        # 原交付也可能按原顺序逐笔重放。缺一笔都不能沿用撤销前的回执。
        original = first_parent_changes(p, base, head)
        pending = iter(newer)
        replayed = bool(original) and all(any(change == part for _, change in pending) for _, part in original)
        return replayed, squash
    return True, squash


def merge_evidence(p: Path, head: str, main_sha: str, base_sha: str = "") -> tuple[bool, str]:
    """先查祖先和逐提交等价，再查整段差异是否作为一个 squash 进入主线。"""
    if not head or not main_sha:
        return False, ""
    if git(p, "merge-base", "--is-ancestor", head, main_sha, check=False).returncode == 0:
        # 快进后 merge-base 已等于交付 HEAD。多提交交付用卡或尾注记录的分叉点。
        if base_sha and (not isinstance(base_sha, str) or not re.fullmatch(r"[0-9a-f]+", base_sha)
                         or len(base_sha) != len(head) or base_sha == head
                         or git(p, "merge-base", "--is-ancestor", base_sha, head, check=False).returncode):
            return False, ""
        if head != main_sha and not delivery_history(p, base_sha or f"{head}^1", head, head, main_sha)[0]:
            return False, ""
        return True, "ancestor"
    cherry = git(p, "cherry", main_sha, head, check=False)
    lines = [line for line in cherry.stdout.splitlines() if line.strip()]
    fork = git(p, "merge-base", head, main_sha, check=False)
    base = fork.stdout.strip()
    if fork.returncode or not base:
        return False, ""
    current, squash = delivery_history(p, base, head, base, main_sha)
    if not current:
        return False, ""
    if cherry.returncode == 0 and lines and all(line.startswith("-") for line in lines):
        # cherry 跳过合并提交，不能漏掉同步主线时另加的改动。
        merges = git(p, "rev-list", "--merges", "-1", f"{base}..{head}", check=False)
        if not merges.returncode and not merges.stdout:
            return True, "patch-equivalent"
    if squash:
        return True, "aggregate-patch-equivalent"
    return False, ""


def verified_receipt(p: Path, head: str, main_sha: str, receipt: dict, base_sha: str = "") -> bool:
    """仅在当前主线已检出合入时调用；旧回执必须证明当时也已合入。"""
    sha = receipt.get("merge_sha")
    if receipt.get("action") != "merge-check" or receipt.get("merge_verified") is not True:
        return False
    if not isinstance(sha, str) or len(sha) != len(main_sha) or not re.fullmatch(r"[0-9a-f]+", sha):
        return False
    if sha == main_sha:
        return True
    return (git(p, "merge-base", "--is-ancestor", sha, main_sha, check=False).returncode == 0
            and merge_evidence(p, head, sha, base_sha)[0])


def inspect_worktree(path: str, *, main_sha: str, main_branch: str = "main",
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
        status = git(p, "status", "--porcelain", "--untracked-files=normal").stdout.splitlines()
        subject = git(p, "log", "-1", "--format=%s").stdout.strip()
        body = git(p, "log", "-1", "--format=%B").stdout
    except Exception as exc:
        base.update(kind="invalid", label="无法读取工作树", handoff_error=str(exc).strip())
        return base
    modified = sum(1 for line in status if line and not line.startswith("??"))
    untracked = sum(1 for line in status if line.startswith("??"))
    dirty = modified + untracked > 0
    handoff, error = parse_handoff(body)
    ahead = behind = None
    counts = git(p, "rev-list", "--left-right", "--count", f"{main_sha}...HEAD", check=False)
    if counts.returncode == 0:
        parts = counts.stdout.split()
        if len(parts) == 2:
            behind, ahead = int(parts[0]), int(parts[1])

    task = str((handoff or {}).get("task", "")).strip()
    card = (cards or {}).get(task) if task else None
    independent = bool(main_branch and branch and branch not in {"main", main_branch})
    base_sha = (card or {}).get("base_sha") or (handoff or {}).get("base_sha", "")
    merged, merge_reason = (merge_evidence(p, head, main_sha, base_sha)
                            if handoff and independent else (False, ""))
    card_error = ""
    conflict = task and branch and any(
        c.get("branch") == branch and c["task"] != task for c in (cards or {}).values()
    )
    if conflict:
        card = None  # 不能把新分支的改动续派给旧尾注的负责人。
        card_error = "分支已由其他任务卡指定，请核对继承的尾注"
    elif task and card is None:
        card_error = f"找不到任务卡 docs/tasks/{task}.md"
    elif card and card.get("branch") and card["branch"] != branch:
        card_error = "交接分支与任务卡不符"
    elif card and card["status"] in {"active", "review"} and card["status"] != handoff["status"]:
        card_error = f"任务卡 status={card['status']} 与尾注 status={handoff['status']} 不一致"

    # 同一 HEAD 只看最后的回执，避免旧 review 遮住 merge-check。
    receipt = next((d for d in reversed(dispatch or [])
                    if d["task"] == task and d["head"] == head), {})

    kind = "unregistered"
    if main_path and p.resolve() == Path(main_path).resolve():
        kind = "primary"
    elif error:
        kind = "invalid"
    elif handoff is None:
        kind = "unregistered"
    elif conflict:
        kind = "blocked"
    elif card is None:
        kind = "invalid"
    elif (not independent or not card["authorized"] or card["status"] in {"queued", "blocked"}
          or (card.get("branch") and card["branch"] != branch)):
        kind = "blocked"
    # 仅已核实合入、卡片明确收尾的独立交付分支可以越过旧阻塞尾注。
    elif handoff["status"] == "blocked" and not (
        merged and card["status"] == "done"
        and card.get("branch") == branch and handoff.get("branch", branch) == branch
    ):
        kind = "blocked"
    elif card_error:
        kind = "invalid"
    elif dirty and handoff["status"] == "blocked":
        kind = "merged_dirty"
    elif dirty:
        kind = "review_dirty" if handoff["status"] == "review" else "resume_dirty"
        fingerprint = receipt.get("dirty_fingerprint")
        if receipt.get("action") == "resume" and fingerprint and fingerprint == dirty_fingerprint(p, branch or "(detached)"):
            kind = "handled"
    elif merged:
        kind = "done" if verified_receipt(p, head, main_sha, receipt, base_sha) else "merged"
    elif card["status"] == "done" or handoff["status"] == "done":
        kind = "done_unmerged"
    else:
        kind = "review" if handoff["status"] == "review" else "resume"
        if receipt.get("action") == kind and not receipt.get("dirty_fingerprint"):
            kind = "handled"

    result = base
    result.update({
        "head": head, "tree": tree, "branch": branch or "(detached)",
        "dirty": dirty, "modified": modified, "untracked": untracked, "subject": subject,
        "handoff": handoff, "handoff_error": error, "merged": merged,
        "merge_reason": merge_reason, "ahead": ahead, "behind": behind,
        "kind": kind, "label": LABELS.get(kind, kind), "card": card,
        "card_error": card_error, "received_action": receipt.get("action", ""),
        "received_head": receipt.get("head", ""), "received_owner": receipt.get("next_owner", ""),
    })
    return result


def _action_for(row: dict) -> str:
    if row["kind"] == "review":
        return "review"
    if row["kind"] in {"review_dirty", "resume_dirty", "resume"}:
        return "resume"
    if row["kind"] in {"merged", "manual_merge", "done_unmerged"}:
        return "merge-check"
    if row["kind"] == "invalid":
        return "fix-handoff"
    if row["kind"] == "missing":
        return "prune-worktree"
    return "inspect"


def check_unregistered_merge(row: dict, card: dict, main_sha: str, main_branch: str, dispatch: list[dict]) -> None:
    """只允许人工核对有明确归属的无尾注交付，不把它放入派工队列。"""
    # 主线自身总满足祖先检查。按工作区和分支排除，保留快进后与主线同 SHA 的交付分支。
    if (row["kind"] != "unregistered" or not main_branch or row["branch"] in {"main", main_branch}
            or row["handoff"] or row["handoff_error"]
            or row["dirty"] or not card["authorized"] or card["status"] not in {"review", "done"}):
        return
    p, head = Path(row["path"]), row["head"]
    base_sha = card.get("base_sha", "")
    merged, reason = merge_evidence(p, head, main_sha, base_sha)
    if not merged:
        return
    receipt = next((d for d in reversed(dispatch) if d["task"] == card["task"] and d["head"] == head), {})
    kind = "done" if verified_receipt(p, head, main_sha, receipt, base_sha) else "manual_merge"
    row.update(kind=kind, label=LABELS[kind], card=card, merged=True, merge_reason=reason,
               received_action=receipt.get("action", ""), received_head=receipt.get("head", ""),
               received_owner=receipt.get("next_owner", ""))


def inspect_repo(repo: Path, main_ref: str = "origin/main", *, dispatch_path: Path | None = None) -> dict:
    repo = repo.resolve()
    main_sha = git(repo, "rev-parse", main_ref).stdout.strip()
    ref = git(repo, "rev-parse", "--symbolic-full-name", "--verify", main_ref).stdout.strip()
    # 标签、裸 SHA 和 ~0 等表达式不能证明交付分支独立于主线。
    main_branch = (ref.removeprefix("refs/remotes/").partition("/")[2] if ref.startswith("refs/remotes/")
                   else ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else "")
    main_tree = git(repo, "rev-parse", f"{main_sha}^{{tree}}").stdout.strip()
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
            wt["path"], main_sha=main_sha, main_branch=main_branch,
            main_path=main_path, cards=cards, dispatch=dispatch,
        ))
    priority_file = repo / "docs" / "PRIORITIES.md"
    priorities = parse_priorities(priority_file.read_text(encoding="utf-8")) if priority_file.exists() else []
    for task, card in cards.items():
        # 无尾注的人工核对要求任务卡和实际工作树一一对应。
        branch = card.get("branch")
        if branch and branch != "(detached)":
            pinned = [r for r in rows if r["branch"] == branch]
            if len(pinned) == 1 and sum(c.get("branch") == branch for c in cards.values()) == 1:
                check_unregistered_merge(pinned[0], card, main_sha, main_branch, dispatch or [])
        # 没有明确分支时，同一任务出现多份交接必须由主窗口核对归属。
        matches = matching_workers(rows, card)
        if len(matches) > 1:
            card_errors.append(f"{task} 对应多个工作树，请核实任务卡 branch")
            for row in matches:
                row.update(kind="blocked", label=LABELS["blocked"])
    actionable = [r for r in rows if r["kind"] in ACTION_ORDER and r["card"] and r["card"]["authorized"]]
    actionable.sort(key=lambda r: (ACTION_ORDER[r["kind"]], r["path"]))
    next_action = None
    for top in actionable:
        base_action = top["card"]["next_action"]
        if top["kind"] in {"review_dirty", "resume_dirty", "resume"}:
            action_text = "续派原负责人核对差异和授权；" + base_action
        elif top["kind"] == "merged":
            action_text = "核对主线 SHA、树及交付证据，再回写 merge-check"
        elif top["kind"] == "done_unmerged":
            action_text = "核对未合入原因，不得标记完成；" + base_action
        elif top["kind"] == "invalid":
            action_text = "先修复任务卡/交接尾注；" + (top["handoff_error"] or top.get("card_error", ""))
        else:
            action_text = base_action
        next_action = {
            "kind": top["kind"], "label": top["label"],
            "task": top["card"]["task"],
            "path": top["path"], "branch": top["branch"], "head": top["head"],
            "next_action": action_text,
            "stop_point": top["card"]["stop_point"],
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
        "actionable": [r["path"] for r in actionable], "cards": cards,
        "active_work": active_work(cards, rows),
        "next_action": next_action, "priority_candidates": priorities,
        "dispatch_path": str(dispatch_file), "card_errors": card_errors,
    }


def blocked_details(fields: dict) -> str:
    return "；".join(f"{label}：{fields[key]}" for key, label in (("blocked_by", "阻塞原因"), ("trigger", "重查条件"))
                    if fields.get(key))


def render_text(data: dict) -> str:
    lines = [
        f"主线调度 · {data['main_ref']} {data['main_sha'][:12]} · tree {data['main_tree'][:12]}",
        f"工作树 {len(data['worktrees'])} 个；" + "，".join(
            f"{LABELS.get(k, k)} {v}" for k, v in sorted(data["counts"].items())
        ),
        "",
    ]
    nxt = data.get("next_action")
    deliveries = {(r["card"]["task"], r["head"]) for r in data["worktrees"]
                  if r["kind"] in {"merged", "done", "merged_dirty"}}
    for row in data["worktrees"]:
        task = (row["handoff"] or row["card"] or {}).get("task", "")
        inherited = row["kind"] == "primary" and (task, row["head"]) in deliveries
        tag = f"{row['kind']} {task}".strip()
        flags = []
        if row["dirty"]:
            flags.append(f"脏 +{row['modified']}/?{row['untracked']}")
        if row["merged"]:
            flags.append(f"已合入({row['merge_reason']})")
        if row["handoff_error"]:
            flags.append(row["handoff_error"])
        if row.get("card_error") and not inherited:
            flags.append(row["card_error"])
        if row.get("received_action"):
            flags.append(f"已回执:{row['received_action']}")
        suffix = (" · " + " · ".join(flags)) if flags else ""
        lines.append(f"- [{tag}] {row['branch']} @ {row['head'][:10]} {row['path']}{suffix}")
        if row["kind"] == "merged_dirty":
            lines.append("    先保护并核对未提交改动，工作树干净后重新扫描。")
        elif (row["kind"] not in {"merged", "done"} and (row["handoff"] or {}).get("status") == "blocked"
              and not inherited):
            lines.append(f"    尾注：{blocked_details(row['handoff'])}")
        if row["kind"] == "manual_merge" or (row["kind"] == "merged" and row["path"] != (nxt or {}).get("path")):
            lines.append(f"    人工核对 PR 和主线后：--receive {task} --head {row['head']} --action merge-check --next-owner main")
    for error in data.get("card_errors", []):
        lines.append(f"配置问题：{error}")
    for card in data["cards"].values():
        if not card["authorized"] or card["status"] in {"blocked", "queued"}:
            reason = blocked_details(card)
            label = card["status"] if card["authorized"] else "未授权"
            branch = f" @ {card['branch']}" if card.get("branch") else ""
            lines.append(f"[{label}] {card['task']} / {card['owner']}{branch}：{reason}；不派工。")
    lines.append("")
    active = data.get("active_work", [])
    if active:
        lines.append("在途任务，先核对现有结果：")
        for task in active:
            where = task["worktree"] or "没有匹配的工作树"
            lines.append(f"- [{task['state']}] {task['task']} / {task['owner']} → {task['next_owner']} @ {task['head'][:10]} {where}")
            lines.append(f"    {task['next_action']}；停止点：{task['stop_point']}")
        lines.append("")
    if nxt:
        lines.append(f"建议下一动作：[{nxt['kind']}] {nxt['task']} @ {nxt['path']}")
        lines.append(f"  {nxt['next_action']}")
        lines.append(f"  收口命令：--receive {nxt['task']} --head {nxt['head']} --action {nxt['action']} --next-owner <下一负责人> --note <结果>")
        if nxt.get("stop_point"):
            lines.append(f"  停止点：{nxt['stop_point']}")
    elif active or data["card_errors"] or data["counts"].get("invalid") or data["counts"].get("merged_dirty"):
        lines.append("先核对在途任务和交接证据，不能仅凭空队列开启下一项。")
    else:
        lines.append("暂无可派交接。核对用户目标、未完承诺与阻塞条件；新任务须有明确授权和任务卡。")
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
                           and (row["path"] in before["actionable"] or row["kind"] == "manual_merge")
                           and row["card"]["task"] == args.receive), None)
            if not target:
                print("workflow_next: 无匹配的可处理交接，请重新扫描", file=sys.stderr)
                return 2
            expected = {_action_for(target)}
            if target["kind"] == "review":
                expected.add("merge-check")  # 可记录提前核对；此时 merge_verified 必须为 false。
            if args.action not in expected:
                print(f"workflow_next: 回执 action={args.action} 与当前 {target['kind']} 所需 {','.join(sorted(expected))} 不符", file=sys.stderr)
                return 2
            verified = args.action == "merge-check" and target["kind"] in {"merged", "manual_merge"}
            fingerprint = ""
            if args.action == "resume" and target["dirty"]:
                fingerprint = dirty_fingerprint(Path(target["path"]), target["branch"])
                if not fingerprint:
                    print("workflow_next: 无法核对未提交改动，请检查工作树后重试", file=sys.stderr)
                    return 2
            save_dispatch(
                dispatch_file, current, task=args.receive, head=args.head,
                action=args.action, next_owner=args.next_owner, note=args.note,
                merge_verified=verified,
                merge_sha=before["main_sha"] if verified else "",
                merge_reason=target["merge_reason"] if verified else "",
                dirty_fingerprint=fingerprint,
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

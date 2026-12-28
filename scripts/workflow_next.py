"""主线调度：扫描隔离 worktree 与提交里的 YD-Handoff 尾注，给主窗口下一步。

只读 Git 和工作树状态，不改分支、不提交、不推送、不启动进程。
worker 结束一轮时在最后一条提交正文留下：
YD-Handoff: {"task":"P1.2","status":"review","owner":"p12","next_owner":"main","next_action":"...","blocked_by":"","trigger":"...","stop_point":"..."}
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

STATUSES = {"active", "blocked", "review", "done"}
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
    "review_dirty": "待审查但工作树脏",
    "resume_dirty": "续派同一负责人（有未提交改动）",
    "resume": "续派同一负责人（仍为 active）",
    "merged": "已合入 main，待回写收尾",
    "done_unmerged": "标记 done 但未合入 main",
    "invalid": "交接尾注无效",
    "unregistered": "未登记交接尾注",
    "blocked": "阻塞，不派工",
    "done": "已完成",
    "primary": "主工作区",
}


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=check,
    )


def parse_handoff(body: str) -> tuple[dict | None, str]:
    for line in (body or "").splitlines():
        if line.startswith("YD-Handoff:"):
            raw = line.split(":", 1)[1].strip()
            try:
                data = json.loads(raw)
            except Exception as exc:
                return None, f"YD-Handoff 不是合法 JSON：{exc}"
            if not isinstance(data, dict):
                return None, "YD-Handoff 必须是对象"
            task = str(data.get("task", "")).strip()
            status = str(data.get("status", "")).strip()
            action = str(data.get("next_action", "")).strip()
            if not task:
                return None, "YD-Handoff 缺少 task"
            if status not in STATUSES:
                return None, f"YD-Handoff status 无效：{status}"
            if not action:
                return None, "YD-Handoff 缺少 next_action"
            if status == "blocked" and not str(data.get("blocked_by", "")).strip():
                return None, "blocked 必须写 blocked_by"
            return data, ""
    return None, ""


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


def inspect_worktree(path: str, *, repo: Path, main_ref: str, main_tree: str,
                     main_path: str | None = None) -> dict:
    p = Path(path)
    head = git(p, "rev-parse", "HEAD").stdout.strip()
    tree = git(p, "rev-parse", "HEAD^{tree}").stdout.strip()
    branch = git(p, "branch", "--show-current").stdout.strip()
    status = git(p, "status", "--porcelain").stdout.splitlines()
    modified = sum(1 for line in status if line and not line.startswith("??"))
    untracked = sum(1 for line in status if line.startswith("??"))
    dirty = modified + untracked > 0
    subject = git(p, "log", "-1", "--format=%s").stdout.strip()
    body = git(p, "log", "-1", "--format=%B").stdout
    handoff, error = parse_handoff(body)

    ancestor = git(p, "merge-base", "--is-ancestor", "HEAD", main_ref, check=False).returncode == 0
    tree_equal = bool(main_tree) and tree == main_tree
    merged = ancestor or tree_equal
    merge_reason = "ancestor" if ancestor else ("tree-equal" if tree_equal else "")

    ahead = behind = None
    counts = git(p, "rev-list", "--left-right", "--count", f"{main_ref}...HEAD", check=False)
    if counts.returncode == 0:
        parts = counts.stdout.split()
        if len(parts) == 2:
            behind, ahead = int(parts[0]), int(parts[1])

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
        elif merged and not dirty:
            kind = "merged"
        elif status_value == "review":
            kind = "review_dirty" if dirty else "review"
        elif status_value == "active":
            kind = "resume_dirty" if dirty else "resume"

    return {
        "path": str(p),
        "head": head,
        "tree": tree,
        "branch": branch or "(detached)",
        "dirty": dirty,
        "modified": modified,
        "untracked": untracked,
        "subject": subject,
        "handoff": handoff,
        "handoff_error": error,
        "merged": merged,
        "merge_reason": merge_reason,
        "ahead": ahead,
        "behind": behind,
        "kind": kind,
        "label": LABELS.get(kind, kind),
    }


def inspect_repo(repo: Path, main_ref: str = "origin/main") -> dict:
    repo = repo.resolve()
    main_sha = git(repo, "rev-parse", main_ref).stdout.strip()
    main_tree = git(repo, "rev-parse", f"{main_ref}^{{tree}}").stdout.strip()
    worktrees = parse_worktrees(git(repo, "worktree", "list", "--porcelain").stdout)
    main_path = worktrees[0].get("path") if worktrees else None
    rows = []
    for wt in worktrees:
        if wt.get("bare"):
            continue
        rows.append(inspect_worktree(
            wt["path"], repo=repo, main_ref=main_ref, main_tree=main_tree,
            main_path=main_path,
        ))

    priority_file = repo / "docs" / "PRIORITIES.md"
    priorities = parse_priorities(priority_file.read_text(encoding="utf-8")) if priority_file.exists() else []

    actionable = [r for r in rows if r["kind"] in ACTION_ORDER]
    actionable.sort(key=lambda r: (ACTION_ORDER[r["kind"]], r["path"]))
    next_action = None
    if actionable:
        top = actionable[0]
        next_action = {
            "kind": top["kind"],
            "label": top["label"],
            "task": (top["handoff"] or {}).get("task", ""),
            "path": top["path"],
            "branch": top["branch"],
            "head": top["head"],
            "next_action": (top["handoff"] or {}).get("next_action", "补齐 YD-Handoff 尾注"),
            "stop_point": (top["handoff"] or {}).get("stop_point", ""),
            "handoff_error": top["handoff_error"],
        }
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    return {
        "main_ref": main_ref,
        "main_sha": main_sha,
        "main_tree": main_tree,
        "worktrees": rows,
        "counts": counts,
        "actionable": [r["path"] for r in actionable],
        "next_action": next_action,
        "priority_candidates": priorities,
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
    lines.append("")
    nxt = data.get("next_action")
    if nxt:
        lines.append(f"建议下一动作：[{nxt['kind']}] {nxt['task']} @ {nxt['path']}")
        lines.append(f"  {nxt['next_action']}")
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
    parser.add_argument("--main-ref", default="origin/main", help="主线引用")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = parser.parse_args(argv)
    try:
        data = inspect_repo(Path(args.repo), args.main_ref)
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

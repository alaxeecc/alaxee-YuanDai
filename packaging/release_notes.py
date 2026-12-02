"""发布新版时写“这一版改了什么”（GitHub Actions 里跑，.github/workflows/windows-installer.yml）。

远黛的“有新版本”提示（updates.ReleaseUpdates）把说明里以“- ”开头的行当成改动列表给他看，
所以这里每个合进 main 的 PR 写一行“- 标题（#编号）”。上一版是从哪个提交做的记在说明最后一行的注释里，
下一版从那里接着数；找不到（第一次发布、历史改写过）就列最近 10 个。

    python packaging/release_notes.py since -   （上一版的说明从标准输入给）→ 打印上一版的提交（没有就空）
    python packaging/release_notes.py notes <上一版的提交> <这一版的提交>  → 打印这一版的说明
"""
from __future__ import annotations

import re
import subprocess
import sys

MARK = re.compile(r"<!--\s*sha:([0-9a-f]{7,40})\s*-->")
MERGE = re.compile(r"^Merge pull request #(\d+) from ")
MAX_LINES = 30


def since_of(body: str) -> str:
    m = MARK.search(body or "")
    return m.group(1) if m else ""


def titles(log: str) -> list[str]:
    """git log --first-parent --format=%s%x1f%b%x1e 的输出 → 一行一个改动。"""
    out = []
    for rec in log.split("\x1e"):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        subject, _, body = rec.partition("\x1f")
        subject = subject.strip()
        m = MERGE.match(subject)
        if m:
            first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
            out.append(f"{first or subject}（#{m.group(1)}）")
        elif subject and not subject.startswith("Merge branch"):
            out.append(subject)
    return out


def git_log(since: str, head: str, run=subprocess.run) -> str:
    fmt = "--format=%s%x1f%b%x1e"
    if since:
        r = run(["git", "log", "--first-parent", fmt, f"{since}..{head}"], capture_output=True, text=True,
                encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return r.stdout
    r = run(["git", "log", "--first-parent", "-n", "10", fmt, head], capture_output=True, text=True,
            encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else ""


def notes(since: str, head: str, run=subprocess.run) -> str:
    lines = titles(git_log(since, head, run))[:MAX_LINES] or ["小的修改和修复"]
    sha = run(["git", "rev-parse", head], capture_output=True, text=True).stdout.strip() or head
    return "\n".join(f"- {t}" for t in lines) + f"\n\n<!-- sha:{sha} -->\n"


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "since":
        print(since_of(sys.stdin.read() if argv[1] == "-" else argv[1]))
        return 0
    if len(argv) >= 3 and argv[0] == "notes":
        sys.stdout.reconfigure(encoding="utf-8")
        print(notes(argv[1], argv[2]), end="")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

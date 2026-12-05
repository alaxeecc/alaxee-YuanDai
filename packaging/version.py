"""发布时定这一版的版本号（公开仓库的 Windows 机器上跑，packaging/windows/ci.ps1 调用）。

12-05 他说日期做版本号（v2026.1204.2309）“不够高级”，改成 主版本.次版本.修订号：

- 修 bug、小改：最后一位加 1          0.9.0 → 0.9.1
- 加了新本事：中间一位加 1、最后归零   0.9.3 → 0.10.0
- 大换代：第一位加 1                  0.12.4 → 1.0.0

怎么加由这一版包含的 PR 标题决定，不靠人记：标题以“功能：”开头算新本事，以“大版本：”开头算大换代，其余都算小改。
packaging/VERSION 里写的是“最低从几开始”：要直接定成 1.0.0，把它改成 1.0.0 就行（只会往上，不会往回）。

过渡：装着老版本的电脑只认日期号（老的比法 0.9.0 比 2026… 小）。所以 packaging/VERSION 不存在时照旧出日期号——
先发一版带新比法（yuandai/updates.version_key）的日期号版本，他装上以后再加 packaging/VERSION，从 0.9.0 开始。
（他装没装上：云端 task.started 记着他正在用的版本，docs/cloud_checks.sql 里有查法。）

    python packaging/version.py next <上一版的标签> <上一版的提交> <这一版的提交> <日期号>  → 打印这一版的版本号
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLOOR_FILE = HERE / "VERSION"
MAJOR = re.compile(r"^\s*大版本[：:]")
MINOR = re.compile(r"^\s*功能[：:]")


def parse(tag: str) -> tuple[int, int, int] | None:
    """“v0.9.3” → (0, 9, 3)；老的日期号、认不出的 → None。"""
    m = re.fullmatch(r"[vV]?(\d+)\.(\d+)\.(\d+)", str(tag or "").strip())
    if not m:
        return None
    v = tuple(int(x) for x in m.groups())
    return None if v[0] >= 1000 else v          # 2026.1204.2309 也是三段数字：那是日期号


def bump(prev: tuple[int, int, int], titles: list[str]) -> tuple[int, int, int]:
    if any(MAJOR.match(t) for t in titles):
        return (prev[0] + 1, 0, 0)
    if any(MINOR.match(t) for t in titles):
        return (prev[0], prev[1] + 1, 0)
    return (prev[0], prev[1], prev[2] + 1)


def fmt(v: tuple[int, int, int]) -> str:
    return ".".join(str(x) for x in v)


def next_version(prev_tag: str, titles: list[str], floor: str | None, date_build: str) -> str:
    """floor 为 None（还没有 packaging/VERSION）：过渡期，照旧用日期号。"""
    if floor is None:
        return date_build
    low = parse(floor)
    if low is None:
        raise ValueError(f"packaging/VERSION 写的不是 主.次.修订 的样子：{floor!r}")
    prev = parse(prev_tag)
    if prev is None:                             # 上一版还是日期号：从 VERSION 写的开始
        return fmt(low)
    return fmt(max(bump(prev, titles), low))


def read_floor(path: Path = FLOOR_FILE) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    line = next((ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")), "")
    return line or None


def pr_titles(since: str, head: str, run=subprocess.run) -> list[str]:
    sys.path.insert(0, str(HERE))
    import release_notes
    return [re.sub(r"（#\d+）$", "", t) for t in release_notes.titles(release_notes.git_log(since, head, run))]


def main(argv: list[str]) -> int:
    if len(argv) >= 5 and argv[0] == "next":
        _, prev_tag, since, head, date_build = argv[:5]
        floor = read_floor()
        titles = pr_titles(since, head) if floor is not None and parse(prev_tag) else []
        print(next_version(prev_tag, titles, floor, date_build))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

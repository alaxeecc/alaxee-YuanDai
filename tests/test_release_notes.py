"""发布新版的说明（packaging/release_notes.py）：远黛的“有新版本”提示读里面“- ”开头的行。"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))

import release_notes as rn  # noqa: E402

from yuandai.updates import ReleaseUpdates  # noqa: E402


LOG = ("Merge pull request #183 from alaxeecc/arena/x\x1f模型库：免费/能用一眼看到\n\nmore\x1e\n"
       "Merge branch 'main' into y\x1f\x1e\n"
       "修好提醒（#182）\x1f\x1e\n")


def test_titles_from_merge_and_squash_commits():
    assert rn.titles(LOG) == ["模型库：免费/能用一眼看到（#183）", "修好提醒（#182）"]


def test_notes_carry_the_commit_for_next_time_and_feed_the_update_banner():
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[1] == "rev-parse":
            return SimpleNamespace(returncode=0, stdout="abc1234def\n")
        return SimpleNamespace(returncode=0, stdout=LOG)

    body = rn.notes("1111111", "HEAD", run)
    assert calls[0][-1] == "1111111..HEAD"
    assert rn.since_of(body) == "abc1234def"
    assert [n["title"] for n in ReleaseUpdates._news(body)] == ["模型库：免费/能用一眼看到（#183）", "修好提醒（#182）"]


def test_unknown_previous_commit_falls_back_to_recent_ones():
    def run(cmd, **kw):
        if cmd[1] == "rev-parse":
            return SimpleNamespace(returncode=0, stdout="abc1234\n")
        if any(".." in c for c in cmd):
            return SimpleNamespace(returncode=128, stdout="")
        assert "-n" in cmd
        return SimpleNamespace(returncode=0, stdout="")

    body = rn.notes("deadbee", "HEAD", run)
    assert body.startswith("- 小的修改和修复") and rn.since_of("") == ""

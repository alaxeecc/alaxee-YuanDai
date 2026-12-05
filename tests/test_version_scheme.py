"""版本号规则（12-05 他定的：主版本.次版本.修订号，packaging/version.py）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

import version as ver  # noqa: E402

from yuandai.updates import version_key  # noqa: E402

DATE = "2026.1205.0930"


def test_without_floor_file_keeps_date_numbers_for_the_bridge_release():
    """过渡：还没有 packaging/VERSION 时照旧出日期号（装着老版本的电脑只认日期号）。"""
    assert ver.next_version("v2026.1204.2309", ["修好星海旋转"], None, DATE) == DATE


def test_first_release_after_bridge_starts_from_floor():
    assert ver.next_version("v2026.1205.0930", ["随便什么"], "0.9.0", DATE) == "0.9.0"


def test_bump_by_pr_titles():
    assert ver.next_version("v0.9.0", ["星海不再飞速旋转"], "0.9.0", DATE) == "0.9.1"
    assert ver.next_version("v0.9.3", ["修个错", "功能：每日体检"], "0.9.0", DATE) == "0.10.0"
    assert ver.next_version("v0.12.4", ["功能：x", "大版本：自己的内核"], "0.9.0", DATE) == "1.0.0"
    assert ver.next_version("v0.9.3", ["功能:半角冒号也算"], "0.9.0", DATE) == "0.10.0"
    assert ver.next_version("v0.9.3", ["顺便提一句功能：不在开头不算"], "0.9.0", DATE) == "0.9.4"


def test_floor_only_moves_up():
    assert ver.next_version("v0.12.4", ["修个错"], "1.0.0", DATE) == "1.0.0"
    assert ver.next_version("v1.0.2", ["修个错"], "1.0.0", DATE) == "1.0.3"


def test_every_new_number_is_newer_for_the_installed_app():
    """每一步定出来的版本号，装好的程序（updates.version_key）都要认作更新。"""
    seq = ["v2026.1204.2309", "v2026.1205.0930"]
    titles = [["x"], ["修"], ["功能：a"], ["修"], ["大版本：b"], ["修"]]
    for t in titles:
        seq.append("v" + ver.next_version(seq[-1], t, "0.9.0", DATE))
    assert seq[2:] == ["v0.9.0", "v0.9.1", "v0.10.0", "v0.10.1", "v1.0.0", "v1.0.1"]
    for a, b in zip(seq, seq[1:]):
        assert version_key(b) > version_key(a), (a, b)


def test_date_tags_are_not_mistaken_for_semver():
    assert ver.parse("v2026.1204.2309") is None
    assert ver.parse("v0.9.3") == (0, 9, 3)
    assert ver.parse("garbage") is None


def test_floor_file_parsing(tmp_path):
    f = tmp_path / "VERSION"
    assert ver.read_floor(f) is None
    f.write_text("# 最低从几开始\n0.9.0\n", encoding="utf-8")
    assert ver.read_floor(f) == "0.9.0"


def test_pr_titles_strip_number():
    class R:
        def __init__(self, out): self.stdout, self.returncode = out, 0
    log = "Merge pull request #280 from a/b\x1f功能：每日体检\n\x1e"
    assert ver.pr_titles("abc", "HEAD", run=lambda *a, **k: R(log)) == ["功能：每日体检"]




def test_repo_now_starts_from_0_9_0():
    """12-05 他同意换成 0.9.0：过渡版已经装上（他在用 2026.1205.1013），所以 packaging/VERSION 写上了。
    下一版从 0.9.0 开始，装着的程序（新比法）认它比日期号新。"""
    assert ver.read_floor() == "0.9.0"
    assert ver.next_version("v2026.1205.1123", ["功能：随便"], ver.read_floor(), DATE) == "0.9.0"
    assert version_key("v0.9.0") > version_key("v2026.1205.1123")

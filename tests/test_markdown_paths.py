"""回答里的路径链接（12-08 他：“她对话里提供的路径打开是错的”）。

以前裸路径（不在反引号里）到第一个空格就停：`C:\\Program Files\\app\\config.json` 被截成
`C:\\Program`，点开就去了别的地方。锁住：整条（含空格）都链上、句子尾巴裁掉但留在原文、
反引号里的完整路径照旧、两条路径只链前一条。
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "yuandai" / "webui"

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="没有 node")


def _html(cases: list[str]) -> list[str]:
    script = ("const m = require(%s); const out = %s.map(c => m.inlineMd(c));"
              "process.stdout.write(JSON.stringify(out));") % (json.dumps(str(WEB / "markdown.js")),
                                                               json.dumps(cases, ensure_ascii=False))
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _paths(cases: list[str]) -> list[str | None]:
    out = []
    for html in _html(cases):
        import re
        m = re.search(r'data-path="([^"]*)"', html)
        out.append(m.group(1) if m else None)
    return out


def test_bare_path_with_spaces_is_linked_whole():
    # 以前截成 C:\Program，点开就错了
    assert _paths(["打开 C:\\Program Files\\app\\config.json 试试"]) == ["C:\\Program Files\\app\\config.json"]
    assert _paths(["写到 C:\\Users\\me\\Desktop\\新建 文档.txt 里"]) == ["C:\\Users\\me\\Desktop\\新建 文档.txt"]


def test_bare_path_keeps_dots_in_filename():
    assert _paths(["看这个 C:\\Users\\me\\报告.pdf 就知道了",
                   "文件是 C:\\data\\out-2026.12.txt"]) == ["C:\\Users\\me\\报告.pdf", "C:\\data\\out-2026.12.txt"]


def test_sentence_tail_cut_but_stays_visible():
    html = _html(["结尾 C:\\data\\a.txt.", "C:\\a\\b.txt 然后 再做"])[0]
    assert 'data-path="C:\\data\\a.txt"' in html          # 句号不算路径
    assert html.endswith(".")                              # 句号留在原文里
    assert _paths(["C:\\a\\b.txt 然后 再做"]) == ["C:\\a\\b.txt"]


def test_two_paths_only_first_is_linked():
    html = _html(["两个：C:\\a\\b.txt 和 D:\\c\\d.log 都看"])[0]
    assert 'data-path="C:\\a\\b.txt"' in html
    assert html.count("data-path=") == 2                   # 链接和“在文件夹里显示”按钮各一次
    assert 'data-path="D:\\c\\d.log"' not in html


def test_backtick_path_and_plain_text_unchanged():
    assert _paths(["看 `C:\\Program Files\\app\\config.json` 这个"]) == ["C:\\Program Files\\app\\config.json"]
    assert _paths(["价格12.5元，没有路径"]) == [None]

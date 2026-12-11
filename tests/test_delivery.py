"""交付体验（12-07 他）：回答里的路径能点、长代码折起来、做出来的文件有卡片；想不想按问题定，不卡时间。"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

from yuandai.agent import Agent, small_talk
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.api.files import cards as _file_cards, open_path
from yuandai.tools import ToolRegistry

WEB = Path(__file__).resolve().parents[1] / "yuandai" / "webui"


def _md(cases: dict) -> dict:
    script = ("const m = require(%s); const c = %s; const out = {};"
              "for (const k in c) out[k] = m.renderMarkdown(c[k]); process.stdout.write(JSON.stringify(out));") % (
        json.dumps(str(WEB / "markdown.js")), json.dumps(cases, ensure_ascii=False))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_paths_in_her_answer_are_clickable():
    got = _md({
        "code": "文件在 `C:\\AData\\Projects\\YuanDai\\neon-rain-city.html`",
        "bare": "存到了 D:\\AData\\notes\\plan.md。",
        "url": "看 https://example.com/a:b 和 http://x.cn/C:/y",
        "spaces": "`C:\\Program Files\\App\\readme.txt`",
    })
    assert 'data-path="C:\\AData\\Projects\\YuanDai\\neon-rain-city.html"' in got["code"] and "path-reveal" in got["code"]
    assert 'data-path="D:\\AData\\notes\\plan.md"' in got["bare"]            # 句号不算路径
    assert "path-link" not in got["url"]                                       # 网址里的 a:b 不是路径
    assert 'data-path="C:\\Program Files\\App\\readme.txt"' in got["spaces"]  # 放在 `` 里的带空格也行


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_empty_list_item_never_crashes_render():
    # 12-12 他：界面 02:36 起刷屏 “Cannot read properties of undefined (reading 'match')”。
    # 草稿流式渲染时，一个空的列表项（“- ”）后面只跟缩进空行，mdList 里 body[0] 是 undefined 就崩了。
    # 崩一次 paintDraft 就断一次，整条回答都渲染不出来。
    cases = {
        "dash_space": "- \n   \n正文",
        "star_empty": "- *\n  \n正文",
        "ordered": "1. \n  \n正文",
        "after_item": "- a\n- \n  \n正文",
        "indented_only": "- \n   ",
    }
    got = _md(cases)
    for k, v in got.items():
        assert "<li" in v or "<p>" in v, (k, v)


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_long_code_is_folded_short_code_is_not():
    long = "```html\n" + "\n".join(f"<p>{i}</p>" for i in range(200)) + "\n```"
    got = _md({"long": long, "short": "```py\nprint(1)\n```"})
    assert got["long"].startswith('<details class="code-block code-fold">') and "200 行" in got["long"]
    assert "<details" not in got["short"] and "code-copy" in got["short"] and "1 行" in got["short"]


def test_open_path_opens_files_and_only_reveals_programs(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    calls = []
    page = tmp_path / "rain.html"
    page.write_text("<p>雨</p>", encoding="utf-8")
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"MZ")
    r = open_path(str(page), tmp_path, launch=lambda x, folder=False: calls.append(x))
    assert r["revealed"] is False and calls[-1] == page.resolve()
    r = open_path("rain.html", tmp_path, reveal=True, launch=lambda x, folder=False: calls.append(x))   # 相对工作区
    assert r["revealed"] is True and calls[-1] == ["explorer", f"/select,{page.resolve()}"]
    r = open_path(f"`{exe}`", tmp_path, launch=lambda x, folder=False: calls.append(x))               # 程序：不运行
    assert r["revealed"] is True and "不直接运行" in r["why"] and calls[-1][0] == "explorer"
    with pytest.raises(HTTPException) as e:
        open_path(str(tmp_path / "gone.html"), tmp_path, launch=lambda x, folder=False: calls.append(x))
    assert e.value.status_code == 404 and "找不到" in e.value.detail


def test_reveal_in_folder_quotes_paths_with_spaces_for_explorer(tmp_path, monkeypatch):
    """带空格的路径要拼成 explorer /select,"…"（引号紧跟逗号）。
    list2cmdline 的默认是把整个 /select,… token 包引号，explorer 解析不了 → 退回打开“文档”
    （12-08 他截图：项目文件夹“2026-12-08 股票小资金门槛”点“在文件夹里显示”开出来是文档）。"""
    monkeypatch.setattr(sys, "platform", "win32")
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.append(cmd))
    folder = tmp_path / "2026-12-08 股票小资金门槛"
    folder.mkdir()
    f = folder / "scan.py"
    f.write_text("print()\n", encoding="utf-8")
    open_path(str(f), tmp_path)                    # .py：只在文件夹里显示（不直接运行）
    open_path(str(folder), tmp_path, reveal=True)  # 文件夹本身：在文件夹里显示（选中它）
    assert seen == [f'explorer /select,"{f.resolve()}"',
                    f'explorer /select,"{folder.resolve()}"']


def test_files_she_made_come_back_as_cards(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8)
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "name": "write_file", "arguments": {"path": "rain/index.html", "content": "<p>雨</p>"}}]},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c2", "name": "write_file", "arguments": {"path": "a.docx", "content": "x"}}]},   # 写错了的不算
        {"role": "assistant", "content": "做好了：一个下雨的街道网页。", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'},
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    r = agent.chat("做一个下雨的街道网页")
    made = (work / "rain" / "index.html").resolve()
    assert r.ok and r.files == [str(made)]
    assert agent._history[-1]["files"] == [str(made)]                         # 翻回以前的对话也看得到
    cards = _file_cards(r.files + [str(work / "gone.txt")])
    assert cards == [{"path": str(made), "name": "index.html", "folder": str(made.parent), "size": len("<p>雨</p>".encode()),
                      "ext": "html"}]


def test_she_is_told_not_to_paste_whole_files():
    from yuandai import agent as a
    assert "文件全文" in a.SYSTEM_PROMPT and "文件卡片" in a.SYSTEM_PROMPT


def test_only_obvious_small_talk_skips_thinking():
    assert small_talk("早安～") and small_talk("嗯嗯") and small_talk("今天好累啊")
    assert not small_talk("这个报错怎么修") and not small_talk("几点了") and not small_talk("帮我看看")

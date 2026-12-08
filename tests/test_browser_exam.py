"""浏览器真用（场景考试第二批，CAPABILITY_TOP「电脑操作 / 浏览器真用」的评测量部分）：
离线小站起得来、题集合规、{site} 替换干净、run_task 真按 browser 题接 Playwright MCP（测试里用假服务
但走同一套 attach / start / 工具可见 / 关闭的路）、考场开不了时整场诚实中止写明原因。
真浏览器点击/填表本身不在这里考（要 Node + Edge，他机器上评估页跑），这里考的是考试机器本身。
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import browser_exam


# ---------------------------------------------------------------- 考场

def test_site_serves_the_pages_and_tokens():
    with browser_exam.serve_site() as site:
        def get(path: str) -> str:
            with urllib.request.urlopen(f"{site}/{path}", timeout=5) as r:
                return r.read().decode("utf-8", "ignore")

        assert "MOSS-7301" in get("index.html")
        assert "柳荫街 12 号" in get("news-2.html")
        assert "FORM-OK-55" in get("submitted.html")
        assert "BISC-88" in get("search.html")
        assert "WELCOME-BACK-42" in get("dashboard.html")


def test_every_page_the_tasks_point_at_exists():
    suite = browser_exam.load_browser_suite()
    for t in suite["tasks"]:
        prompt = str(t["prompt"])
        assert "{site}" in prompt, f"{t['id']} 的题面里没有 {{site}}"
        # 题面里点名的页面都要在考场里真有（跑的时候才发现 404 就晚了）
        import re
        for rel in re.findall(r"\{site\}/([\w.-]+)", prompt):
            assert (browser_exam.SITE_DIR / rel).is_file(), f"{t['id']} 指向的页面不存在：{rel}"


# ---------------------------------------------------------------- 题集

def test_suite_is_clean_and_every_task_declares_browser():
    suite = browser_exam.load_browser_suite()          # load_suite 内部 lint：重复 id / 不认识的检查都会报
    assert suite["version"] == 1 and len(suite["tasks"]) >= 8
    for t in suite["tasks"]:
        assert t.get("browser") is True, f"{t['id']} 没写 browser: true"
        checks = {k for c in t["checks"] for k in c}
        assert "tool_used" in checks and checks & {"answer_contains", "answer_contains_any", "answer_matches"}, \
            f"{t['id']} 要有 tool_used 和回答检查"
        used = next(c["tool_used"] for c in t["checks"] if "tool_used" in c)
        assert "browser__browser_navigate" in used, f"{t['id']} 没要求真开网页"


def test_with_site_substitutes_every_placeholder():
    suite = browser_exam.load_browser_suite()
    out = browser_exam.with_site(suite, "http://127.0.0.1:59999")
    assert all("{site}" not in t["prompt"] for t in out["tasks"])
    assert any("http://127.0.0.1:59999/index.html" in t["prompt"] for t in out["tasks"])


# ---------------------------------------------------------------- MCP 接线

def test_mcp_for_eval_writes_only_the_browser_server(tmp_path):
    try:
        ext = browser_exam.mcp_for_eval(tmp_path / "data", tmp_path / "work")
    except ValueError as e:
        pytest.skip(f"这台机器没有 Node：{e}")        # mcp_spec 找不到 npx 时的原话
    import json
    cfg = json.loads((tmp_path / "data" / "mcp.json").read_text(encoding="utf-8"))
    assert "browser" in cfg["mcpServers"]
    assert any("@playwright/mcp" in a for a in cfg["mcpServers"]["browser"]["args"])
    assert cfg["mcpServers"]["browser"]["args"][:2] == ["-y", "@playwright/mcp@latest"]
    assert ext.mcp.config_path == tmp_path / "data" / "mcp.json"


class _FakeBrowserExt:
    """假的浏览器服务：不真开 Edge，但走和真服务一样的 attach / start / 工具可见 / close 的路；
    navigate 工具真的去抓页面（考场是本地小站）——考的是考试机器接没接对，不是浏览器本身。"""

    def __init__(self, site: str):
        self.site = site
        self.started = False
        self.closed = False

        class _M:
            env_path = None          # Agent 建 Platforms 时要看（真服务有这个属性）

            @staticmethod
            def status() -> dict:
                return {"servers": [{"name": "browser", "status": "connected"}]}

        self.mcp = _M()

    def start(self, wait: bool = True) -> None:
        self.started = True

    def close(self) -> None:
        self.closed = True

    def prompt(self) -> str:
        return ""

    def attach(self, registry) -> None:
        from yuandai.tools import Tool

        def navigate(url: str) -> str:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.read().decode("utf-8", "ignore")[:8000]

        registry.register(Tool(name="browser__browser_navigate",
                               description="打开网页",
                               parameters={"type": "object", "properties": {"url": {"type": "string"}},
                                           "required": ["url"]},
                               fn=navigate, read_only=True, group="browser"))


def test_run_task_with_browser_task_uses_the_real_site_and_grading(tmp_path, monkeypatch):
    from yuandai.config import Settings
    from yuandai.evals import run_task
    from yuandai.models import MockLLM

    with browser_exam.serve_site() as site:
        fake = _FakeBrowserExt(site)
        monkeypatch.setattr(browser_exam, "mcp_for_eval", lambda data, work: fake)
        task = browser_exam.with_site(
            {"version": 1, "tasks": [t for t in browser_exam.load_browser_suite()["tasks"] if t["id"] == "b-home"]},
            site)["tasks"][0]
        llm = MockLLM([
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "name": "browser__browser_navigate", "arguments": {"url": f"{site}/index.html"}}]},
            {"role": "assistant", "content": "今日口令是 MOSS-7301。", "tool_calls": []},
        ])
        settings = Settings(working_dir=tmp_path / "w", data_dir=tmp_path / "d", max_steps=8)
        r = run_task(task, settings, llm_factory=lambda _s: llm)
        assert fake.started and fake.closed, "假服务要被 start 再 close（和真服务同一套生命周期）"
        assert r["passed"], r["checks"]
        assert "browser__browser_navigate" in r["tools"], "这道题没真开网页却过了？"


def test_run_task_says_so_when_browser_cannot_start(tmp_path, monkeypatch):
    from yuandai.config import Settings
    from yuandai.evals import run_task
    from yuandai.models import MockLLM

    def boom(data, work):
        raise ValueError("还没有 Node.js，先点“准备运行环境”")

    monkeypatch.setattr(browser_exam, "mcp_for_eval", boom)
    task = browser_exam.with_site(
        {"version": 1, "tasks": [t for t in browser_exam.load_browser_suite()["tasks"] if t["id"] == "b-home"]},
        "http://127.0.0.1:1")["tasks"][0]
    settings = Settings(working_dir=tmp_path / "w", data_dir=tmp_path / "d", max_steps=8)
    r = run_task(task, settings, llm_factory=lambda _s: MockLLM([]))
    assert not r["passed"] and r["status"] == "failed"
    assert "浏览器考场起不来" in r["error"] and "Node" in r["error"]
    assert r["tools"] == []                          # 没问模型（没有工具问了也白问），不浪费调用


# ---------------------------------------------------------------- 整场

def test_run_browser_suite_aborts_honestly_when_preflight_fails(tmp_path, monkeypatch):
    from yuandai.config import Settings

    monkeypatch.setattr(browser_exam, "preflight", lambda: "还没有 Node.js，先点“准备运行环境”")
    settings = Settings(working_dir=tmp_path / "w", data_dir=tmp_path / "d", max_steps=8)
    # 按 server 分发过来的同款 kwargs 调（lessons / skill_dirs 浏览器题不接，但签名要收得下）
    report = browser_exam.run_browser_suite(settings, suite=browser_exam.load_browser_suite(),
                                            lessons=[("m1", "方法")], skill_dirs=[tmp_path],
                                            check_first=True, planning=True, self_check=True)
    assert report["aborted"].startswith("浏览器考场没开起来") and "Node" in report["aborted"]
    assert report["results"] == [] and report["suite"] == "browser"
    assert report["summary"]["total"] == 0

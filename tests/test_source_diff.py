"""源变化监控（Diff Engine，12-08 CAPABILITY 缺口“监控连接源的变化并中途喂给任务”）：
任务里 web_fetch 读过的网页跑着的时候盯着，变了下一步之前喂进任务。
行级差异摘要、报过的一版不重复、抓失败不算变化、一个任务最多报几次、任务收摊。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.source_diff import MAX_NOTES, SourceWatcher, diff_lines


# ---------------------------------------------------------------- 行级差异

def test_diff_lines_reports_added_and_removed():
    old = "价格 99 元\n库存充足\n发货三天"
    new = "价格 79 元\n库存只剩 2 件\n发货次日\n支持自提"
    added, removed = diff_lines(old, new)
    assert "价格 79 元" in added and "支持自提" in added
    assert "价格 99 元" in removed and "库存充足" in removed


def test_diff_lines_caps_lines_and_width():
    added, removed = diff_lines("\n".join(f"旧{i}" for i in range(20)), "\n".join(f"新{i}" for i in range(20)))
    assert 0 < len(added) <= 4 and 0 < len(removed) <= 4
    assert all(len(x) <= 120 for x in added + removed)


# ---------------------------------------------------------------- 盯 / 报

def _watcher(pages: dict[str, str], notes: list) -> SourceWatcher:
    """pages: url → 当前页面文字（测试里改它模拟源变化）；抓不到返回错误串。"""
    w = SourceWatcher(fetch=lambda u: pages.get(u) or f"错误：无法访问 {u}", interval=9999)
    w.on_note = lambda u, n: notes.append((u, n))
    return w


def test_unchanged_source_says_nothing_and_change_reports_once():
    url = "https://example.com/rate"
    pages = {url: "汇率 7.1"}
    notes: list = []
    w = _watcher(pages, notes)
    w.set_task("t-1")
    w.watch("t-1", url, "汇率 7.1")
    assert w.recheck() == [] and notes == []               # 没变：不吭声
    pages[url] = "汇率 6.9\n（下午更新）"
    out = w.recheck()
    assert len(out) == 1 and url in out[0] and "6.9" in out[0] and "7.1" in out[0]
    assert w.recheck() == [] and len(notes) == 1            # 报过的那一版不重复说
    pages[url] = "汇率 6.8"
    assert len(w.recheck()) == 1 and len(notes) == 2        # 又出新变化才再说（对照她读到的版本）
    w.set_task("")
    w.stop()


def test_fetch_failure_is_not_a_change():
    url = "https://blocked.example.com/x"
    pages = {url: "正常内容"}
    notes: list = []
    w = _watcher(pages, notes)
    w.set_task("t-1")
    w.watch("t-1", url, "正常内容")
    pages.pop(url)                                           # 抓不到了（返回错误串）：不算变化
    assert w.recheck() == [] and notes == []
    w.set_task("")
    w.stop()


def test_only_current_task_is_watched_and_task_end_stops():
    url = "https://example.com/a"
    pages = {url: "v1"}
    notes: list = []
    w = _watcher(pages, notes)
    w.set_task("t-1")
    w.watch("t-2", url, "v1")                                # 不是当前任务的：不登记
    assert w._entries == {}
    w.watch("t-1", url, "v1")
    w.set_task("")                                           # 任务收摊：清空、不再盯
    pages[url] = "v2"
    assert w.recheck() == [] and notes == []
    w.stop()


def test_notes_are_capped_per_task():
    url = "https://example.com/feed"
    pages = {url: "v0"}
    notes: list = []
    w = _watcher(pages, notes)
    w.set_task("t-1")
    w.watch("t-1", url, "v0")
    for i in range(1, MAX_NOTES + 3):
        pages[url] = f"v{i}"
        w.recheck()
    assert len(notes) == MAX_NOTES                            # 不刷屏
    w.set_task("")
    w.stop()


# ---------------------------------------------------------------- 接线：web_fetch 登记 + 喂进任务

def test_web_fetch_registers_the_page_as_a_source(tmp_path, monkeypatch):
    import yuandai.net as netmod
    from yuandai.config import Settings
    from yuandai.tools import ToolRegistry

    class R:
        status_code = 200
        text = "<html><body><p>今天的汇率是 7.1</p></body></html>"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(netmod.NET, "get", lambda *a, **k: R())
    s = Settings(working_dir=tmp_path / "w", data_dir=tmp_path / "d", max_steps=8)
    tools = ToolRegistry(s)
    w = SourceWatcher(fetch=lambda u: "", interval=9999)
    w.on_note = lambda u, n: None
    tools.source_watch = w
    tools.task_id = "t-1"
    w.set_task("t-1")
    out = tools._web_fetch("https://example.com/rate")
    assert "汇率" in out and "https://example.com/rate" in w._entries   # 读到的页面登记成了源
    w.set_task("")
    w.stop()


def test_source_notes_are_fed_to_the_next_step(tmp_path):
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    from yuandai.tools import ToolRegistry

    class Run:
        def __init__(self):
            self.events: list = []
            self.ckpts = 0

        def event(self, kind, **data):
            self.events.append((kind, data))

        def checkpoint(self, messages):
            self.ckpts += 1

    s = Settings(working_dir=tmp_path / "w", data_dir=tmp_path / "d", max_steps=8)
    agent = Agent(s, MockLLM([]), ToolRegistry(s), FileMemoryService(s.memory_file))
    assert agent.tools.source_watch is agent.source_watch      # web_fetch 那头接上了
    run = Run()
    msgs = [{"role": "user", "content": "帮我看看汇率"}]
    agent._queue_source_note("https://example.com/rate", "【源变了】…6.9…")
    assert agent._take_source_notes(msgs, run) == 1            # 下一步之前喂进去
    assert "源变了" in msgs[-1]["content"] and run.events[0][0] == "source.changed"
    assert agent._take_source_notes(msgs, run) == 0            # 队列清空
    msgs.append({"role": "assistant", "content": "我先查一下"})  # 尾部不是他的话：另起一条
    agent._queue_source_note("https://example.com/rate", "【源变了】…又变了…")
    agent._take_source_notes(msgs, run)
    assert msgs[-1]["role"] == "user" and msgs[-1]["content"].endswith("…又变了…")

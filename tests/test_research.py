"""派出去查（research.py，12-07）：干净的上下文、只交回报告、照抄的原文程序核对、原文存在子任务里找得到、过程看得到、能停。"""
from __future__ import annotations

import json
import threading
import time

import pytest

from yuandai import research as rs
import yuandai.agent as agent_mod
import yuandai.tools as tools_mod
import yuandai.tasks as task_module
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.pulse import Pulse, bind
from yuandai.recall import recall
from yuandai.tasks import FAILED, TaskStore
from yuandai.tools import ToolRegistry
from yuandai.verify import UNKNOWN_OUTCOME

PAGE = ("Qwen4-35B 发布说明\n发布日期：2026-11-20\nQwen4-35B 支持 262144 个 token 的上下文。\n"
        "许可证为 Apache-2.0，可以商用。\n" + "其他介绍文字。\n" * 400)
URL = "https://qwen.example.com/blog/qwen4"


def web(tmp_path, pages=None, searches=None):
    st = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    reg = ToolRegistry(st)
    log = {"search": [], "fetch": []}
    pages = pages if pages is not None else {URL: PAGE}

    def search(query: str) -> str:
        log["search"].append(query)
        return searches or "\n".join(f"{i + 1}. 标题\n   {u}\n   摘要" for i, u in enumerate(pages))

    def fetch(url: str) -> str:
        log["fetch"].append(url)
        return pages.get(url, f"错误：无法访问 {url}：404")
    reg.all_tools()["web_search"].fn = search
    reg.all_tools()["web_fetch"].fn = fetch
    return reg, log


def call(i, name, **args):
    return {"id": f"c{i}", "name": name, "arguments": args}


REPORT = (f"结论：Qwen4-35B 的上下文是 262144 个 token，可以商用。\n要点：\n"
          f"- 上下文长度 ——「Qwen4-35B 支持 262144 个 token 的上下文。」 来源：{URL}\n"
          f"- 许可证 ——「许可证为 Apache-2.0，可以商用」 来源：{URL}\n没查到 / 不确定：无")


def test_a_researcher_reports_back_with_quotes_checked_and_keeps_the_pages(tmp_path):
    reg, log = web(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("查一下 Qwen4-35B")
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [call(1, "web_search", query="Qwen4-35B 上下文 许可证")]},
        {"role": "assistant", "content": "", "tool_calls": [call(2, "web_fetch", url=URL)]},
        {"role": "assistant", "content": REPORT, "tool_calls": []},
    ])
    events = []
    tool = rs.Research(reg, lambda: llm, store, lambda: parent.task_id, events=lambda t, **d: events.append((t, d)))
    pulse = Pulse()
    out = bind(pulse, lambda: tool(question="Qwen4-35B 的上下文多长、能不能商用"))()
    # 助手的上下文是干净的：只有它的说明和要查的事，没有她的对话
    first = llm.calls[0]
    assert [m["role"] for m in first] == ["system", "user"] and "Qwen4-35B 的上下文多长" in first[1]["content"]
    # 交回去的是报告，不是网页原文
    assert "262144" in out and "其他介绍文字" not in out and len(out) < 2000
    assert "照抄的原文 2 句，程序在原文里核对到 2 句" in out and "⚠️" not in out.split("用的时候")[0]
    assert log == {"search": ["Qwen4-35B 上下文 许可证"], "fetch": [URL]}
    # 过程看得到：每一步一行
    assert pulse.steps[0].startswith("搜索：") and any(s.startswith("读：") for s in pulse.steps) and "↳ 读了" in pulse.steps[-1]
    # 原文存在子任务里：任务列表里不出现，task_recall 找得到、取得回
    kids = store.children(parent.task_id)
    assert len(kids) == 1 and kids[0]["task_id"] == parent.task_id + "-r1" and kids[0]["status"] == "completed"
    assert [m["task_id"] for m in store.list()] == [parent.task_id]
    assert len(store.list(children=True)) == 2
    found = recall([], {"query": "Apache-2.0 商用"}, store, parent.task_id)
    assert "派出去查时读过的原文" in found and kids[0]["task_id"] in found
    whole = recall([], {"task": kids[0]["task_id"], "step": 2}, store, parent.task_id)
    assert "发布日期：2026-11-20" in whole
    assert events and events[0][0] == "research.done" and events[0][1]["quotes"] == 2 and events[0][1]["unverified"] == 0
    child_finished = [e for e in store.events(kids[0]["task_id"]) if e["type"] == "tool.finished"]
    assert [e["data"]["status"] for e in child_finished] == ["succeeded", "succeeded"]


def test_research_unknown_tool_result_has_unknown_status(tmp_path):
    reg, _log = web(tmp_path)
    reg.all_tools()["web_search"].fn = lambda query: f"{UNKNOWN_OUTCOME}搜索尚未确认"
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对结果不明的搜索")
    child = store.start_child(parent.task_id, "搜索")
    researcher = rs.Researcher(MockLLM([]), reg, "搜索", run=child)

    researcher._call("web_search", {"query": "q"})

    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["ok"] is False
    assert event["data"]["unknown"] is True
    assert event["data"]["status"] == "unknown"
    assert event["data"]["result_preview"].startswith(UNKNOWN_OUTCOME)


def test_research_tool_timeout_has_timed_out_status(tmp_path, monkeypatch):
    reg, _log = web(tmp_path)
    reg.settings.tool_timeout = 0.05
    monkeypatch.setattr(tools_mod, "TOOL_GRACE", 0)
    started, release = threading.Event(), threading.Event()

    def slow_search(query):
        started.set()
        release.wait(2)
        return "迟到的搜索结果"

    reg.all_tools()["web_search"].fn = slow_search
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对超时的搜索")
    child = store.start_child(parent.task_id, "搜索")
    researcher = rs.Researcher(MockLLM([]), reg, "搜索", run=child)

    try:
        researcher._call("web_search", {"query": "q"})
    finally:
        release.set()

    assert started.is_set()
    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["ok"] is False
    assert event["data"]["unknown"] is False
    assert event["data"]["status"] == "timed_out"


@pytest.mark.parametrize(("winds_down", "expected"), [(False, "cancelled"), (True, "wound_down")])
def test_research_stopped_tool_maps_terminal_status(tmp_path, winds_down, expected):
    reg, _log = web(tmp_path)
    reg.all_tools()["web_search"].winds_down = winds_down
    started, stop_requested, stop_observed, release = (threading.Event() for _ in range(4))

    def search(query):
        started.set()
        release.wait(2)
        return "已完成的搜索结果"

    def stopped():
        if stop_requested.is_set():
            stop_observed.set()
            return True
        return False

    reg.all_tools()["web_search"].fn = search
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对停止的搜索")
    child = store.start_child(parent.task_id, "搜索")
    researcher = rs.Researcher(MockLLM([]), reg, "搜索", stopped=stopped, run=child)

    call_thread = threading.Thread(target=researcher._call, args=("web_search", {"query": "q"}))
    call_thread.start()
    assert started.wait(1)
    stop_requested.set()
    assert stop_observed.wait(1)
    if winds_down:
        release.set()
    call_thread.join(1)
    release.set()
    assert not call_thread.is_alive()

    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["status"] == expected


def test_research_immediate_tool_uses_wait_result_for_stop_race(tmp_path, monkeypatch):
    reg, _log = web(tmp_path)
    after_wait = threading.Event()
    original_wait_for = agent_mod.wait_for

    def wrapped_wait_for(*args, **kwargs):
        result = original_wait_for(*args, **kwargs)
        after_wait.set()
        return result

    monkeypatch.setattr(agent_mod, "wait_for", wrapped_wait_for)
    reg.all_tools()["web_search"].fn = lambda query: "立即返回的搜索结果"
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对立即返回的搜索")
    child = store.start_child(parent.task_id, "搜索")
    researcher = rs.Researcher(MockLLM([]), reg, "搜索", stopped=after_wait.is_set, run=child)

    researcher._call("web_search", {"query": "q"})

    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["status"] == "succeeded"


@pytest.mark.parametrize("recovery", ["recover", "recover_stuck"])
def test_research_child_terminal_write_failure_recovers_without_redispatch(tmp_path, monkeypatch, recovery):
    reg, _log = web(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("调研子任务写失败")
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [call(1, "web_search", query="Qwen4-35B")]},
        {"role": "assistant", "content": "", "tool_calls": [call(2, "web_fetch", url=URL)]},
        {"role": "assistant", "content": REPORT, "tool_calls": []},
    ])
    original = task_module._write_atomic

    def fail_terminal(path, data):
        if path.name == "meta.json" and data.get("status") in {"completed", "failed"}:
            raise OSError("simulated child terminal meta write failure")
        return original(path, data)

    monkeypatch.setattr(task_module, "_write_atomic", fail_terminal)
    rs.Research(reg, lambda: llm, store, lambda: parent.task_id)(question="Qwen4-35B")

    child = store.children(parent.task_id)[0]
    child_id = child["task_id"]
    raw = json.loads((store.root / child_id / "meta.json").read_text(encoding="utf-8"))
    assert raw["status"] == "running"
    types = [event["type"] for event in store.events(child_id)]
    assert "research.finished" in types and "task.completed" in types
    assert "task.failed" not in types
    effective = store.meta(child_id)
    assert effective["status"] == "completed" and effective["meta_write_pending"] is True
    assert effective["model_calls"] == 3 and effective["tool_calls"] == 2

    raw["pid"] = -1
    if recovery == "recover_stuck":
        raw["updated"] = time.time() - 120
    (store.root / child_id / "meta.json").write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(task_module, "_write_atomic", original)
    restarted = TaskStore(tmp_path / "tasks")
    found = restarted.recover() if recovery == "recover" else restarted.recover_stuck(older_than=60)
    assert found == []
    repaired = restarted.meta(child_id)
    assert repaired["status"] == "completed"
    assert repaired["model_calls"] == 3 and repaired["tool_calls"] == 2
    assert "meta_write_pending" not in repaired
    assert "task.interrupted" not in [event["type"] for event in restarted.events(child_id)]


def test_failed_research_child_has_failed_terminal_event(tmp_path):
    reg, _log = web(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("调研子任务失败")

    class Broken:
        def chat(self, *_args, **_kwargs):
            raise RuntimeError("模型暂时失败")

    rs.Research(reg, lambda: Broken(), store, lambda: parent.task_id)(question="Qwen4-35B")
    child = store.children(parent.task_id)[0]
    types = [event["type"] for event in store.events(child["task_id"])]
    assert "research.finished" in types and "task.failed" in types
    assert "task.completed" not in types
    assert child["status"] == FAILED


def test_made_up_urls_and_quotes_are_flagged():
    pages = {"qwen.example.com/blog/qwen4": PAGE}
    text = ("结论：……\n要点：\n- 上下文 ——「Qwen4-35B 支持 262144 个 token 的上下文」 来源：https://qwen.example.com/blog/qwen4\n"
            "- 速度 ——「每秒能写 200 个 token」 来源：https://qwen.example.com/blog/qwen4\n"
            "- 价格 ——「每百万 token 一元」 来源：https://price.example.com/qwen\n"
            "- 排名 ——「排名第一」 来源：https://rank.example.com\n")
    marked, stats = rs.check_report(text, pages, {"rank.example.com"})
    lines = marked.splitlines()
    assert "⚠️" not in lines[2]
    assert "这句在它读到的原文里没找到" in lines[3]
    assert "这个网址它没打开过" in lines[4] and "这句在它读到的原文里没找到" in lines[4]
    assert "没读过这个网址的原文" in lines[5]                     # 搜索结果里有，但没读原文
    assert stats == {"quotes": 4, "found": 1, "missing": 3, "urls": 4, "unread": 2}


def test_older_pages_are_clipped_in_its_context_but_kept_whole_in_the_record(tmp_path):
    urls = [f"https://site{i}.example.com/a" for i in range(5)]
    reg, _log = web(tmp_path, {u: f"第 {i} 页\n" + "正文。" * 1500 for i, u in enumerate(urls)})
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("比较五家")
    script = [{"role": "assistant", "content": "", "tool_calls": [call(i, "web_fetch", url=u)]} for i, u in enumerate(urls)]
    script.append({"role": "assistant", "content": "结论：差不多。\n要点：\n没查到 / 不确定：无", "tool_calls": []})
    llm = MockLLM(script)
    rs.Research(reg, lambda: llm, store, lambda: parent.task_id)(question="比较五家")
    last = llm.calls[-1]
    tool_msgs = [m["content"] for m in last if m["role"] == "tool"]
    assert len(tool_msgs) == 5
    assert all("剪短了" in c for c in tool_msgs[:-rs.KEEP_FULL]) and not any("剪短了" in c for c in tool_msgs[-rs.KEEP_FULL:])
    kept = store.checkpoint(parent.task_id + "-r1")["messages"]
    assert all("剪短了" not in m["content"] and len(m["content"]) > 4000 for m in kept if m["role"] == "tool")


def test_when_the_steps_run_out_it_writes_the_report_from_what_it_has(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "STEPS", 2)
    reg, log = web(tmp_path)
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [call(1, "web_search", query="a")]},
        {"role": "assistant", "content": "", "tool_calls": [call(2, "web_fetch", url=URL)]},
        {"role": "assistant", "content": REPORT, "tool_calls": []},
    ])
    out = rs.Research(reg, lambda: llm)(question="q")
    assert "262144" in out and len(log["fetch"]) == 1
    assert "工具次数用完了" in llm.calls[-1][-1]["content"]


def test_stopping_hands_back_what_it_already_read(tmp_path):
    reg, _log = web(tmp_path)
    pulse = Pulse()

    class StopAfterReading(MockLLM):
        def chat(self, messages, tools=None, **kw):
            if any(m.get("role") == "tool" and "发布日期" in str(m.get("content")) for m in messages):
                pulse.cancel()                    # 他看到读完第一页就点了“停止这一步”
            return super().chat(messages, tools, **kw)
    llm = StopAfterReading([
        {"role": "assistant", "content": "", "tool_calls": [call(1, "web_fetch", url=URL)]},
        {"role": "assistant", "content": "", "tool_calls": [call(2, "web_search", query="more")]},
    ])
    out = bind(pulse, lambda: rs.Research(reg, lambda: llm)(question="q"))()
    assert "他点了停止" in out and URL.split("//")[1] in out and "原文都存着" in out


def test_several_angles_each_get_their_own_researcher(tmp_path):
    pages = {"https://a.example.com/x": "甲的价格是 10 元。\n" * 5, "https://b.example.com/y": "乙的价格是 12 元。\n" * 5}
    reg, _log = web(tmp_path, pages)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("比较甲乙")
    lock = threading.Lock()

    class ByAngle:
        """两个助手同时问：按它查的是哪一方面回。"""
        def __init__(self):
            self.n = {}

        def chat(self, messages, tools=None, **kw):
            who = "甲" if "这一方面：甲" in messages[1]["content"] else "乙"
            url = "https://a.example.com/x" if who == "甲" else "https://b.example.com/y"
            with lock:
                k = self.n[who] = self.n.get(who, 0) + 1
            if k == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    {"id": f"{who}1", "name": "web_fetch", "arguments": {"url": url}, "type": "function"}]}
            return {"role": "assistant", "content": f"结论：{who}的价格见下。\n要点：\n- 价格 ——「{who}的价格是 {10 if who == '甲' else 12} 元」 来源：{url}\n没查到 / 不确定：无",
                    "tool_calls": []}
    out = rs.Research(reg, ByAngle, store, lambda: parent.task_id)(question="甲乙哪个便宜", angles=["甲", "乙", ""])
    assert "【派出去查：甲】" in out and "【派出去查：乙】" in out and "⚠️（" not in out
    assert [k["goal"] for k in store.children(parent.task_id)] and len(store.children(parent.task_id)) == 2


def test_without_web_tools_it_says_so(tmp_path):
    reg, _log = web(tmp_path)
    reg.drop("web_search", "web_fetch")
    assert rs.Research(reg, lambda: MockLLM([]))(question="q").startswith("错误：现在不能上网")


def test_pulse_lists_the_steps_for_the_page():
    p = Pulse()
    assert "steps" not in p.state(1, 10)
    p.say("搜索：  Qwen4\n上下文")
    p.say("↳ 找到 6 个结果")
    s = p.state(3, 100)
    assert s["watched"] and s["steps"] == ["搜索： Qwen4 上下文", "↳ 找到 6 个结果"] and s["line"] == "↳ 找到 6 个结果"
    assert s["stuck"] is False


def test_she_can_send_a_researcher_from_a_real_turn(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8)
    reg, log = web(tmp_path)
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [call(1, "research", question="Qwen4-35B 上下文多长、能不能商用")]},
        {"role": "assistant", "content": "", "tool_calls": [call(2, "web_fetch", url=URL)]},          # 助手
        {"role": "assistant", "content": REPORT, "tool_calls": []},                                  # 助手的报告
        {"role": "assistant", "content": f"262144 个 token，Apache-2.0 可以商用。来源：{URL}", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'},
    ])
    agent = Agent(settings, llm, reg, FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    r = agent.chat("Qwen4-35B 上下文多长，能商用吗")
    assert r.ok and "262144" in r.answer and log["fetch"] == [URL]
    after = llm.calls[3]                                                   # 她拿到报告以后那一问
    tool_msg = next(m for m in after if m["role"] == "tool")
    assert "【派出去查】" in tool_msg["content"] and "其他介绍文字" not in tool_msg["content"]
    events = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert "research.done" in events
    assert agent.tasks.children(r.task_id)


def test_exams_that_need_the_web_count_research(tmp_path):
    from yuandai import evals
    task = {"checks": [{"tool_used": ["web_search", "web_fetch"]}]}
    got = evals.grade(task, tmp_path, "答案", ["research"], "completed", {})
    assert got and all(c["ok"] for c in got)
    assert not all(c["ok"] for c in evals.grade(task, tmp_path, "答案", ["read_file"], "completed", {}))


def test_stop_this_step_waits_for_the_researcher_to_hand_back(tmp_path):
    from yuandai import pulse as pulse_mod
    work = tmp_path / "work"
    work.mkdir()
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8)
    reg, _log = web(tmp_path)
    holder = {}

    class ClickStop(MockLLM):
        def chat(self, messages, tools=None, **kw):
            p = pulse_mod.current()
            if p is not None and any(m.get("role") == "tool" for m in messages) and messages[0]["content"].startswith("你是远黛派出去"):
                holder["agent"]._skip.set()                 # 他读完第一页就点了“停止这一步”
                for _ in range(100):
                    if p.cancelled.is_set():
                        break
                    threading.Event().wait(0.05)
            return super().chat(messages, tools, **kw)
    llm = ClickStop([
        {"role": "assistant", "content": "", "tool_calls": [call(1, "research", question="Qwen4")]},
        {"role": "assistant", "content": "", "tool_calls": [call(2, "web_fetch", url=URL)]},
        {"role": "assistant", "content": "", "tool_calls": [call(3, "web_search", query="更多")]},
        {"role": "assistant", "content": "先按读到的：262144 个 token。", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'},
    ])
    agent = Agent(settings, llm, reg, FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    holder["agent"] = agent
    r = agent.chat("查一下 Qwen4")
    tool_msg = next(m for m in llm.calls[3] if m["role"] == "tool")
    assert "他点了停止" in tool_msg["content"] and "qwen.example.com" in tool_msg["content"]
    events = agent.tasks.events(r.task_id)
    assert "tool.wound_down" in [e["type"] for e in events]
    finished = [e for e in events if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "wound_down"


def test_cloud_machine_commands_get_the_time_they_ask_for(tmp_path):
    """InstaBox 的 exec 一次最多 600 秒、开机最多等 600 秒：这边不能 120 秒就判超时。"""
    from yuandai import ext_catalog as ec
    from yuandai.mcp_client import CALL_TIMEOUT, call_timeout
    from yuandai.tools import TOOL_GRACE, Tool
    assert call_timeout({}) == CALL_TIMEOUT and call_timeout({"cmd": "ls"}) == CALL_TIMEOUT
    assert call_timeout({"timeout_seconds": 600}) == 630 and call_timeout({"wait_seconds": "300"}) == 330
    assert call_timeout({"timeout_seconds": 99999}) == 900 and call_timeout({"timeout_seconds": "x"}) == CALL_TIMEOUT
    reg, _ = web(tmp_path)
    reg.register(Tool(name="instabox__exec", description="", parameters={}, fn=lambda **k: "", group="instabox"))
    assert reg.deadline("instabox__exec", {"timeout_seconds": 600}) == 630 + TOOL_GRACE
    assert reg.deadline("instabox__exec", {}) == 120 + TOOL_GRACE
    box = ec.get("instabox")
    assert box["spec"]["url"] == "https://api.instabox.sh/mcp" and "${INSTABOX_API_KEY}" in box["spec"]["headers"]["X-API-Key"]
    assert box["secret"]["check"] == "https://api.instabox.sh/v1/me" and "Revoke" in box["secret"]["steps"]

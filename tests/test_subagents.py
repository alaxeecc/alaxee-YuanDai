"""分头干活的子代理（subagents.py，P0 并行子代理 12-08）：只读助手、并行跑、各交回短报告、轮数有界。"""
from __future__ import annotations

import threading

from yuandai import subagents as sa
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.pulse import Pulse, bind
from yuandai.tasks import TaskStore
from yuandai.tools import Tool, ToolRegistry


def reg_with(tmp_path):
    st = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    reg = ToolRegistry(st)
    reg.register(Tool(name="read_a", description="读A", parameters={"type": "object", "properties": {}},
                      fn=lambda path="": f"{path} 的内容：42", read_only=True))
    reg.register(Tool(name="write_thing", description="写东西", parameters={"type": "object", "properties": {}},
                      fn=lambda path="": "已写", read_only=False))
    reg.register(Tool(name="update_plan", description="假的共享计划工具", parameters={"type": "object", "properties": {}},
                      fn=lambda **_k: "动了计划", read_only=True, bookkeeping=True))
    return reg


class ByGoal:
    """两个助手同时开工：按 goal 是哪一件回。barrier 证明真的在同时跑（串行会超时炸）。"""

    def __init__(self, barrier: threading.Barrier | None = None):
        self.n: dict[str, int] = {}
        self.seen: dict[str, list[str]] = {}
        self.barrier = barrier
        self.lock = threading.Lock()

    def chat(self, messages, tools=None, **kw):
        goal = str(messages[1]["content"])
        who = "甲" if "甲" in goal else "乙"
        with self.lock:
            self.seen[who] = [t.get("function", {}).get("name") for t in (tools or [])]
            k = self.n[who] = self.n.get(who, 0) + 1
            if k == 1 and self.barrier is not None:
                barrier = self.barrier
            else:
                barrier = None
        if barrier is not None:
            barrier.wait(timeout=10)            # 两个助手都得到场，否则 BrokenBarrierError → 测试红
        if k == 1:
            return {"role": "assistant", "content": "", "tool_calls": [
                {"id": f"{who}1", "name": "read_a", "arguments": {"path": who}, "type": "function"}]}
        return {"role": "assistant", "content": f"做了什么：读了{who}\n结果：{who}的数是 42\n没做成 / 不确定：无",
                "tool_calls": []}


def call(i, name, **args):
    return {"id": f"c{i}", "name": name, "arguments": args, "type": "function"}


def test_subtasks_run_in_parallel_readonly_and_report_back(tmp_path):
    reg = reg_with(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("拆开查")
    fake = ByGoal(barrier=threading.Barrier(2))
    events = []
    tool = sa.Delegate(reg, lambda: fake, store, lambda: parent.task_id,
                       events=lambda t, **d: events.append((t, d)))
    out = tool(subtasks=[{"goal": "查甲的账目"}, {"goal": "查乙的库存"}])
    # 两件都干了、各交回报告（barrier 过了 = 真的同时在跑）
    assert "甲的数是 42" in out and "乙的数是 42" in out and "【派出去干" in out
    # 每个助手只拿到只读工具：写工具、共享计划工具、delegate 自己都不给
    for who in ("甲", "乙"):
        names = fake.seen[who]
        assert "read_a" in names and "write_thing" not in names and "update_plan" not in names
        assert sa.TOOL_NAME not in names
    # 各记成一个子任务（任务列表里不出现主任务之外的），事件记了 delegate.done
    kids = store.children(parent.task_id)
    assert len(kids) == 2 and all(k["status"] == "completed" for k in kids)
    assert [m["task_id"] for m in store.list()] == [parent.task_id]
    assert events and events[0][0] == "delegate.done" and events[0][1]["parallel"] is True


def test_one_task_gets_at_most_two_rounds(tmp_path):
    reg = reg_with(tmp_path)
    fake = ByGoal()
    tool = sa.Delegate(reg, lambda: fake, None, lambda: "task-1")
    first = tool(subtasks=[{"goal": "甲"}])
    second = tool(subtasks=[{"goal": "乙"}])
    assert "甲的数" in first and "乙的数" in second
    third = tool(subtasks=[{"goal": "甲"}])
    assert third.startswith("错误：") and "派过 2 轮" in third


def test_asking_for_a_write_tool_gets_readonly_only(tmp_path):
    reg = reg_with(tmp_path)
    fake = ByGoal()
    tool = sa.Delegate(reg, lambda: fake)
    out = tool(subtasks=[{"goal": "甲", "tools": ["write_thing", "read_a", "update_plan"]}])
    assert "读了甲" in out
    assert fake.seen["甲"] == ["read_a"]          # 点名要写工具也不给，共享计划工具也不给


def test_no_model_and_empty_subtasks_say_so(tmp_path):
    reg = reg_with(tmp_path)
    assert sa.Delegate(reg, lambda: None)(subtasks=[{"goal": "甲"}]).startswith("错误：现在没有能用的模型")
    assert sa.Delegate(reg, lambda: ByGoal())(subtasks=[]).startswith("错误：subtasks 是空的")


def test_local_brain_runs_subtasks_one_after_another(tmp_path):
    reg = reg_with(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("本机拆开查")
    fake = ByGoal()                                  # 不设 barrier：本机一次只能算一个，顺序跑
    events = []
    tool = sa.Delegate(reg, lambda: fake, store, lambda: parent.task_id,
                       local_getter=lambda: True, events=lambda t, **d: events.append((t, d)))
    out = tool(subtasks=[{"goal": "查甲的账目"}, {"goal": "查乙的库存"}])
    assert "甲的数是 42" in out and "乙的数是 42" in out
    assert events[0][1]["parallel"] is False and len(store.children(parent.task_id)) == 2


def test_stop_hands_back_immediately(tmp_path):
    reg = reg_with(tmp_path)
    fake = ByGoal()
    tool = sa.Delegate(reg, lambda: fake)
    pulse = Pulse()
    out = bind(pulse, lambda: (pulse.cancelled.set(), tool(subtasks=[{"goal": "甲"}]))[1])()
    assert "他点了停止" in out and "没有交回报告" in out


def test_she_can_send_subagents_from_a_real_turn(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8)
    reg = reg_with(tmp_path)
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [
            call(1, sa.TOOL_NAME, subtasks=[{"goal": "查甲的数"}])]},               # 她拆任务
        {"role": "assistant", "content": "做了什么：读了甲\n结果：甲的数是 42\n没做成 / 不确定：无",
         "tool_calls": []},                                                         # 助手交报告
        {"role": "assistant", "content": "甲的数是 42。", "tool_calls": []},         # 她拿到报告以后
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'},
    ])
    agent = Agent(settings, llm, reg, FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    r = agent.chat("把甲的数查一下")
    assert r.ok and "42" in r.answer
    after = llm.calls[2]                                                            # 她拿到报告后的那一问
    tool_msg = next(m for m in after if m["role"] == "tool")
    assert "【派出去干" in tool_msg["content"] and "只读不动手" in tool_msg["content"]
    events = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert "delegate.done" in events
    assert agent.tasks.children(r.task_id)

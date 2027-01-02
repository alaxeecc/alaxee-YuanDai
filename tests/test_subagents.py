"""分头干活的子代理（subagents.py，P0 并行子代理 12-08）：只读助手、并行跑、各交回短报告、轮数有界。"""
from __future__ import annotations

import json
import threading
import subprocess
import sys
import time
from textwrap import dedent
from pathlib import Path

import pytest

from yuandai import subagents as sa
import yuandai.agent as agent_mod
import yuandai.tools as tools_mod
import yuandai.tasks as task_module
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.pulse import Pulse, bind
from yuandai.tasks import TaskStore
from yuandai.tools import Tool, ToolRegistry
from yuandai.verify import UNKNOWN_OUTCOME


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
    finished = [e for kid in kids for e in store.events(kid["task_id"]) if e["type"] == "tool.finished"]
    assert [e["data"]["status"] for e in finished] == ["succeeded", "succeeded"]
    assert events and events[0][0] == "delegate.done" and events[0][1]["parallel"] is True


def test_subagent_unknown_tool_result_has_unknown_status(tmp_path):
    reg = reg_with(tmp_path)
    reg.all_tools()["read_a"].fn = lambda path="": f"{UNKNOWN_OUTCOME}读取尚未确认"
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对结果不明的子代理工具")
    child = store.start_child(parent.task_id, "读取")
    worker = sa.Worker(MockLLM([]), reg, "读取", {"read_a"}, run=child)

    worker._call("read_a", {"path": "甲"})

    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["ok"] is False
    assert event["data"]["unknown"] is True
    assert event["data"]["status"] == "unknown"
    assert event["data"]["result_preview"].startswith(UNKNOWN_OUTCOME)


def test_subagent_tool_timeout_has_timed_out_status(tmp_path, monkeypatch):
    reg = reg_with(tmp_path)
    reg.settings.tool_timeout = 0.05
    monkeypatch.setattr(tools_mod, "TOOL_GRACE", 0)
    started, release = threading.Event(), threading.Event()

    def slow_read(path=""):
        started.set()
        release.wait(2)
        return "迟到的读取结果"

    reg.all_tools()["read_a"].fn = slow_read
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对超时的子代理工具")
    child = store.start_child(parent.task_id, "读取")
    worker = sa.Worker(MockLLM([]), reg, "读取", {"read_a"}, run=child)

    try:
        worker._call("read_a", {"path": "甲"})
    finally:
        release.set()

    assert started.is_set()
    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["ok"] is False
    assert event["data"]["unknown"] is False
    assert event["data"]["status"] == "timed_out"


@pytest.mark.parametrize(("winds_down", "expected"), [(False, "cancelled"), (True, "wound_down")])
def test_subagent_stopped_tool_maps_terminal_status(tmp_path, winds_down, expected):
    reg = reg_with(tmp_path)
    reg.all_tools()["read_a"].winds_down = winds_down
    started, stop_requested, stop_observed, release = (threading.Event() for _ in range(4))

    def read(path=""):
        started.set()
        release.wait(2)
        return "已完成的读取结果"

    def stopped():
        if stop_requested.is_set():
            stop_observed.set()
            return True
        return False

    reg.all_tools()["read_a"].fn = read
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对停止的子代理工具")
    child = store.start_child(parent.task_id, "读取")
    worker = sa.Worker(MockLLM([]), reg, "读取", {"read_a"}, stopped=stopped, run=child)

    call_thread = threading.Thread(target=worker._call, args=("read_a", {"path": "甲"}))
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


def test_subagent_immediate_tool_uses_wait_result_for_stop_race(tmp_path, monkeypatch):
    reg = reg_with(tmp_path)
    after_wait = threading.Event()
    original_wait_for = agent_mod.wait_for

    def wrapped_wait_for(*args, **kwargs):
        result = original_wait_for(*args, **kwargs)
        after_wait.set()
        return result

    monkeypatch.setattr(agent_mod, "wait_for", wrapped_wait_for)
    reg.all_tools()["read_a"].fn = lambda path="": "立即返回的读取结果"
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("核对立即返回的子代理工具")
    child = store.start_child(parent.task_id, "读取")
    worker = sa.Worker(MockLLM([]), reg, "读取", {"read_a"}, stopped=after_wait.is_set, run=child)

    worker._call("read_a", {"path": "甲"})

    event = [e for e in store.events(child.task_id) if e["type"] == "tool.finished"][-1]
    assert event["data"]["status"] == "succeeded"


@pytest.mark.parametrize("recovery", ["recover", "recover_stuck"])
def test_subagent_child_terminal_write_failure_recovers_without_redispatch(tmp_path, monkeypatch, recovery):
    reg = reg_with(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("助手子任务写失败")
    original = task_module._write_atomic

    def fail_terminal(path, data):
        if path.name == "meta.json" and data.get("status") in {"completed", "failed"}:
            raise OSError("simulated child terminal meta write failure")
        return original(path, data)

    monkeypatch.setattr(task_module, "_write_atomic", fail_terminal)
    out = sa.Delegate(reg, lambda: ByGoal(), store, lambda: parent.task_id)(subtasks=[{"goal": "查甲"}])
    assert "甲的数是 42" in out

    child = store.children(parent.task_id)[0]
    child_id = child["task_id"]
    raw = json.loads((store.root / child_id / "meta.json").read_text(encoding="utf-8"))
    assert raw["status"] == "running"
    types = [event["type"] for event in store.events(child_id)]
    assert "subagent.finished" in types and "task.completed" in types
    effective = store.meta(child_id)
    assert effective["status"] == "completed" and effective["meta_write_pending"] is True
    assert effective["model_calls"] == 2 and effective["tool_calls"] == 1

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
    assert repaired["model_calls"] == 2 and repaired["tool_calls"] == 1
    assert "meta_write_pending" not in repaired
    assert "task.interrupted" not in [event["type"] for event in restarted.events(child_id)]


def test_one_task_gets_at_most_two_rounds(tmp_path):
    reg = reg_with(tmp_path)
    fake = ByGoal()
    tool = sa.Delegate(reg, lambda: fake, None, lambda: "task-1")
    first = tool(subtasks=[{"goal": "甲"}])
    second = tool(subtasks=[{"goal": "乙"}])
    assert "甲的数" in first and "乙的数" in second
    third = tool(subtasks=[{"goal": "甲"}])
    assert third.startswith("错误：") and "派过 2 轮" in third


def test_delegate_round_budget_survives_new_delegate_and_store(tmp_path):
    reg = reg_with(tmp_path)
    first_store = TaskStore(tmp_path / "tasks")
    parent = first_store.start("跨实例续接")

    def make_tool():
        return sa.Delegate(reg, lambda: ByGoal(), TaskStore(tmp_path / "tasks"), lambda: parent.task_id)

    assert "甲的数" in make_tool()(subtasks=[{"goal": "甲"}])
    assert "乙的数" in make_tool()(subtasks=[{"goal": "乙"}])
    assert make_tool()(subtasks=[{"goal": "丙"}]).startswith("错误：")
    assert TaskStore(tmp_path / "tasks").meta(parent.task_id)["delegate_rounds"] == 2

    # Agent/TaskStore 重建后的普通任务写回不能把已提交的预算覆盖掉。
    parent.update(answer="续接后的主任务写回")
    assert first_store.meta(parent.task_id)["delegate_rounds"] == 2


def test_delegate_round_budget_survives_process_restart(tmp_path):
    code = dedent("""
        from pathlib import Path
        import sys
        from yuandai import subagents as sa
        from yuandai.tasks import TaskStore
        from tests.test_subagents import reg_with, ByGoal

        root = Path(sys.argv[1])
        phase = sys.argv[2]
        reg = reg_with(root)
        store = TaskStore(root / "tasks")
        if phase == "start":
            parent = store.start("进程重启")
            sa.Delegate(reg, lambda: ByGoal(), store, lambda: parent.task_id)(subtasks=[{"goal": "甲"}])
            (root / "task_id").write_text(parent.task_id, encoding="utf-8")
            print(store.meta(parent.task_id)["delegate_rounds"])
        else:
            task_id = (root / "task_id").read_text(encoding="utf-8")
            out = sa.Delegate(reg, lambda: ByGoal(), store, lambda: task_id)(subtasks=[{"goal": "乙"}])
            print(store.meta(task_id)["delegate_rounds"], out.startswith("错误："))
    """)
    root = str(tmp_path)

    def run(phase):
        return subprocess.run([sys.executable, "-c", code, root, phase], cwd=Path(__file__).parents[1],
                              check=True, capture_output=True, text=True).stdout.strip()

    assert run("start") == "1"
    assert run("continue") == "2 False"
    assert run("continue") == "2 True"


def test_failed_delegate_does_not_consume_round(tmp_path):
    reg = reg_with(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("失败后重试")

    class Broken:
        def chat(self, *_args, **_kwargs):
            raise RuntimeError("模型暂时失败")

    failed = sa.Delegate(reg, lambda: Broken(), store, lambda: parent.task_id)(subtasks=[{"goal": "甲"}])
    assert "中途出错" in failed
    assert store.meta(parent.task_id)["delegate_rounds"] == 0
    child = store.children(parent.task_id)[0]
    child_events = [event["type"] for event in store.events(child["task_id"])]
    assert "subagent.finished" in child_events and "task.failed" in child_events
    assert child["status"] == "failed"
    assert "甲的数" in sa.Delegate(reg, lambda: ByGoal(), store, lambda: parent.task_id)(
        subtasks=[{"goal": "甲"}])
    assert store.meta(parent.task_id)["delegate_rounds"] == 1


def test_delegate_round_lock_serializes_instances(tmp_path):
    reg = reg_with(tmp_path)
    store = TaskStore(tmp_path / "tasks")
    parent = store.start("并发派发")
    tools = [sa.Delegate(reg, lambda: ByGoal(), TaskStore(tmp_path / "tasks"), lambda: parent.task_id)
             for _ in range(2)]
    gate = threading.Barrier(2)
    outputs = []

    def call(tool, goal):
        gate.wait()
        outputs.append(tool(subtasks=[{"goal": goal}]))

    threads = [threading.Thread(target=call, args=(tool, goal)) for tool, goal in zip(tools, ("甲", "乙"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(outputs) == 2 and all("的数是 42" in output for output in outputs)
    assert store.meta(parent.task_id)["delegate_rounds"] == 2
    assert sa.Delegate(reg, lambda: ByGoal(), store, lambda: parent.task_id)(
        subtasks=[{"goal": "丙"}]).startswith("错误：")


def test_delegate_rejects_missing_completed_and_failed_tasks(tmp_path):
    reg = reg_with(tmp_path)
    store = TaskStore(tmp_path / "tasks")

    missing = sa.Delegate(reg, lambda: ByGoal(), store, lambda: "missing-task")(
        subtasks=[{"goal": "甲"}])
    assert missing.startswith("错误：找不到任务")
    assert not (tmp_path / "tasks" / "missing-task").exists()

    for status in ("completed", "failed"):
        run = store.start(status)
        run.update(status=status)
        out = sa.Delegate(reg, lambda: ByGoal(), store, lambda: run.task_id)(
            subtasks=[{"goal": "乙"}])
        assert out.startswith("错误：") and store.meta(run.task_id)["status"] == status
        assert store.meta(run.task_id)["delegate_rounds"] == 0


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

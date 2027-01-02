"""任务可靠性自测：任务编号与事件记录、检查点与继续、完成检查与自我修正。不需要 API Key、不联网。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yuandai.tasks as task_module
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.memory_tools import correct, remember
from yuandai.models import MockLLM
from yuandai.tasks import (COMPLETED, FAILED, INTERRUPTED, PAUSED, RUNNING, STOPPED, TaskStore, check_sequence,
                           redact)
from yuandai.tools import Tool, ToolRegistry
from yuandai.verify import UNKNOWN_OUTCOME, objective_checks, parse_verdict, trace_from_messages

PASS = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=6)


def make_agent(settings, script):
    llm = MockLLM(script)
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent, llm


def call(name, args, cid="c1", content=""):
    return {"role": "assistant", "content": content, "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def answer(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


# ---------------------------------------------------------------- 任务编号与事件

def test_task_has_id_ordered_events_and_meta(settings):
    agent, _ = make_agent(settings, [call("write_file", {"path": "a.txt", "content": "你好"}),
                                     answer("写好了 a.txt"), PASS])
    steps = []
    r = agent.chat("写一个 a.txt", on_step=steps.append)
    assert r.ok and r.status == COMPLETED and r.task_id
    assert steps[0].kind == "task" and steps[0].data["task_id"] == r.task_id

    events = agent.tasks.events(r.task_id)
    types = [e["type"] for e in events]
    assert types == ["task.started", "cap.memory", "model.responded", "tool.called", "tool.finished",   # cap.memory：运行账本（checkup.py）
                     "model.responded", "verification.finished", "core.stages", "task.completed"]   # core.stages：分段账
    assert check_sequence(events) == []
    e0 = events[0]
    assert e0["schema"] == "yuandai.task_event/0.1" and e0["event_id"] == f"{r.task_id}:1"
    assert e0["session_id"] == agent.session_id and e0["actor"] == "user"
    assert all(e["task_id"] == r.task_id for e in events)
    completed = next(e for e in events if e["type"] == "task.completed")
    assert completed["data"]["progress"]["delivered_documents"] == [str(settings.working_dir / "a.txt")]
    assert completed["data"]["total_model_calls"] == 3
    assert completed["data"]["total_tool_calls"] == 1
    assert completed["data"]["verify_calls"] == 1

    meta = agent.tasks.meta(r.task_id)
    assert meta["status"] == COMPLETED and meta["goal"] == "写一个 a.txt"
    assert meta["tool_calls"] == 1 and meta["model_calls"] == 3  # 2 次远黛 + 1 次检查员
    assert meta["verification"]["verdict"] == "pass"
    assert agent.tasks.list()[0]["task_id"] == r.task_id
    tool_finished = next(e for e in events if e["type"] == "tool.finished")
    assert tool_finished["data"]["status"] == "succeeded"


def test_tool_finished_status_marks_gateway_failure(settings):
    agent, _ = make_agent(settings, [call("missing_tool", {}), answer("这个工具不可用。")])
    result = agent.chat("试一下不存在的工具")
    event = next(e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished")
    assert event["data"]["ok"] is False
    assert event["data"]["unknown"] is False
    assert event["data"]["status"] == "failed"


def test_tool_finished_status_marks_unknown_result(settings):
    agent, _ = make_agent(settings, [call("uncertain_tool", {}), answer("先检查状态。")])
    agent.tools.register(Tool(name="uncertain_tool", description="返回不确定结果", parameters={"type": "object", "properties": {}},
                              fn=lambda: f"{UNKNOWN_OUTCOME}动作可能已经生效", read_only=False))
    result = agent.chat("做一件结果不确定的事")
    event = next(e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished")
    assert event["data"]["ok"] is False
    assert event["data"]["unknown"] is True
    assert event["data"]["status"] == "unknown"


def test_events_redact_secrets(settings, tmp_path):
    assert redact({"api_key": "sk-abcdefghijklmnop", "note": "Bearer abcdefghijklmnopqrst 和 sk-zzzzzzzzzzzzzzzz"}) == \
        {"api_key": "***", "note": "*** 和 ***"}
    agent, _ = make_agent(settings, [call("write_file", {"path": "k.txt", "content": "key=sk-0123456789abcdefXYZ"}),
                                     answer("好了"), PASS])
    r = agent.chat("保存 key")
    raw = (settings.data_dir / "tasks" / r.task_id / "events.jsonl").read_text(encoding="utf-8")
    assert "sk-0123456789abcdefXYZ" not in raw


def test_password_he_says_in_chat_is_masked_in_the_record(settings):
    """12-03：他发“https://node.example/admin,密码是xxxx.”，原文进了任务记录和云端；她填表时 browser_type 的 text 也是原文。"""
    assert redact("后台 https://n.example/admin,密码是Dawn2867549.") == "后台 https://n.example/admin,密码是***"
    assert redact("password: hunter22x") == "password: ***"
    assert redact("密码是不是对的？") == "密码是不是对的？"        # 不是密码的话不动
    agent, _ = make_agent(settings, [call("write_file", {"path": "p.txt", "content": "填了 Dawn2867549"}),
                                     answer("好了"), PASS])
    r = agent.chat("登录 https://n.example/admin,密码是Dawn2867549.")
    raw = (settings.data_dir / "tasks" / r.task_id / "events.jsonl").read_text(encoding="utf-8")
    assert "Dawn2867549" not in raw and "***" in raw


def test_cloud_machine_keys_he_pastes_are_masked_everywhere(settings):
    """12-07：他把 InstaBox 的 API Key（ibk_…）和 SSH 连接（用户名 ibssh_… 本身就是凭证）贴给她，原样进了任务记录、
    她的回答和云端（以前只认 sk- 和 Bearer）。她拿去 ssh 的命令里也要打码。"""
    key, user = "ibk_" + "q7" * 24, "ibssh_" + "5td6qz" * 4
    goal = f"给你准备了个云电脑 https://dashboard.instabox.sh/\n{key}\nssh -p 2222 {user}@ssh.instabox.sh"
    assert key not in redact(goal) and user not in redact(goal) and "ssh.instabox.sh" in redact(goal)
    assert redact("Dashboard token 是 Abc123def456ghi789jkl") == "Dashboard token 是 ***"
    assert redact("最大 token: 4096，prompt token 是 19270") == "最大 token: 4096，prompt token 是 19270"   # 不是密钥不动
    for k in ("ghp_" + "a1" * 12, "github_pat_" + "B2" * 12, "hf_" + "c3" * 12, "AIza" + "d4" * 12):
        assert redact(f"x {k} y") == "x *** y"
    agent, _ = make_agent(settings, [call("write_file", {"path": "c.txt", "content": f"ssh {user}@ssh.instabox.sh"}),
                                     answer(f"连上了，token 是 {key}"), PASS])
    r = agent.chat(goal)
    raw = (settings.data_dir / "tasks" / r.task_id / "events.jsonl").read_text(encoding="utf-8")
    assert key not in raw and user not in raw and "***" in raw


def test_sequence_check_finds_gaps():
    evs = [{"seq": 1}, {"seq": 2}, {"seq": 4}, {"seq": 4}]
    problems = check_sequence(evs)
    assert len(problems) == 2


@pytest.mark.parametrize(("event_type", "status"), [("task.completed", COMPLETED), ("task.failed", FAILED)])
def test_terminal_event_recovers_meta_after_write_failure(settings, monkeypatch, event_type, status):
    store = TaskStore(settings.data_dir / "tasks")
    run = store.start("终态 meta 写入失败")
    assert run.update(model_calls=5, tool_calls=3)
    run.event(event_type, answer="结果", error="" if status == COMPLETED else "模型失败",
              model_calls=2, tool_calls=1, verify_calls=1,
              total_model_calls=8, total_tool_calls=4, progress={"done": ["一步"]})
    original = task_module._write_atomic

    def fail_meta(path, data):
        if path.name == "meta.json":
            raise OSError("simulated meta write failure")
        return original(path, data)

    monkeypatch.setattr(task_module, "_write_atomic", fail_meta)
    assert not run.update(status=status, answer="结果", error="" if status == COMPLETED else "模型失败",
                          model_calls=8, tool_calls=4, progress={"done": ["一步"]})

    raw = json.loads((run.dir / "meta.json").read_text(encoding="utf-8"))
    assert raw["status"] == RUNNING
    assert store.meta(run.task_id)["status"] == status
    assert store.meta(run.task_id)["model_calls"] == 8 and store.meta(run.task_id)["tool_calls"] == 4
    assert store.meta(run.task_id)["meta_write_pending"] is True

    raw["pid"] = -1
    run.dir.joinpath("meta.json").write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(task_module, "_write_atomic", original)
    restarted = TaskStore(settings.data_dir / "tasks")
    assert restarted.recover() == []
    repaired = restarted.meta(run.task_id)
    assert repaired["status"] == status
    assert repaired["model_calls"] == 8 and repaired["tool_calls"] == 4
    assert "meta_write_pending" not in repaired
    assert [e["type"] for e in restarted.events(run.task_id)].count("task.interrupted") == 0

    if status == COMPLETED:
        agent, _ = make_agent(settings, [answer("不应再次派发"), PASS])
        agent.tasks = restarted
        with pytest.raises(ValueError):
            agent.resume(run.task_id)


def test_child_terminal_event_is_reconciled_without_recovery_dispatch(settings, monkeypatch):
    store = TaskStore(settings.data_dir / "tasks")
    parent = store.start("父任务")
    child = store.start_child(parent.task_id, "子任务")
    child.event("task.completed", answer="子任务完成", model_calls=1, tool_calls=0, progress={})
    original = task_module._write_atomic

    def fail_meta(path, data):
        if path.name == "meta.json":
            raise OSError("simulated child meta write failure")
        return original(path, data)

    monkeypatch.setattr(task_module, "_write_atomic", fail_meta)
    assert not child.update(status=COMPLETED, answer="子任务完成", model_calls=1, tool_calls=0, progress={})
    raw = json.loads(child.dir.joinpath("meta.json").read_text(encoding="utf-8"))
    raw["pid"] = -1
    child.dir.joinpath("meta.json").write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(task_module, "_write_atomic", original)

    restarted = TaskStore(settings.data_dir / "tasks")
    assert restarted.recover() == []
    assert restarted.meta(child.task_id)["status"] == COMPLETED
    assert json.loads(child.dir.joinpath("meta.json").read_text(encoding="utf-8"))["status"] == COMPLETED
    assert "task.interrupted" not in [e["type"] for e in restarted.events(child.task_id)]


@pytest.mark.parametrize(("verify_calls", "expected_model_calls"), [(0, 7), (1, 8)])
def test_terminal_event_recovery_preserves_cumulative_calls_and_verifier(
        settings, monkeypatch, verify_calls, expected_model_calls):
    store = TaskStore(settings.data_dir / "tasks")
    run = store.start("跨轮累计计数")
    assert run.update(model_calls=5, tool_calls=3)
    run.event("task.completed", answer="完成", error="", model_calls=2, tool_calls=1,
              verify_calls=verify_calls, total_model_calls=expected_model_calls, total_tool_calls=4,
              progress={})
    original = task_module._write_atomic

    def fail_meta(path, data):
        if path.name == "meta.json":
            raise OSError("simulated meta write failure")
        return original(path, data)

    monkeypatch.setattr(task_module, "_write_atomic", fail_meta)
    assert not run.update(status=COMPLETED, model_calls=expected_model_calls, tool_calls=4,
                          answer="完成", progress={})

    recovered = store.meta(run.task_id)
    assert recovered["status"] == COMPLETED
    assert recovered["model_calls"] == expected_model_calls and recovered["tool_calls"] == 4
    assert recovered["meta_write_pending"] is True

    raw = json.loads(run.dir.joinpath("meta.json").read_text(encoding="utf-8"))
    raw["pid"] = -1
    run.dir.joinpath("meta.json").write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(task_module, "_write_atomic", original)
    restarted = TaskStore(settings.data_dir / "tasks")
    assert restarted.recover() == []
    repaired = restarted.meta(run.task_id)
    assert repaired["status"] == COMPLETED
    assert repaired["model_calls"] == expected_model_calls and repaired["tool_calls"] == 4
    assert "meta_write_pending" not in repaired
    assert "task.interrupted" not in [e["type"] for e in restarted.events(run.task_id)]


def test_historical_terminal_event_without_totals_does_not_replace_cumulative_counts(settings, monkeypatch):
    store = TaskStore(settings.data_dir / "tasks")
    run = store.start("历史事件计数")
    assert run.update(model_calls=5, tool_calls=3)
    run.event("task.failed", answer="失败", error="失败", model_calls=2, tool_calls=1, progress={})
    original = task_module._write_atomic

    def fail_meta(path, data):
        if path.name == "meta.json":
            raise OSError("simulated meta write failure")
        return original(path, data)

    monkeypatch.setattr(task_module, "_write_atomic", fail_meta)
    assert not run.update(status=FAILED, model_calls=7, tool_calls=4, answer="失败", error="失败", progress={})
    recovered = store.meta(run.task_id)
    assert recovered["status"] == FAILED
    assert recovered["model_calls"] == 5 and recovered["tool_calls"] == 3


def test_partial_last_line_is_tolerated(settings):
    store = TaskStore(settings.data_dir / "tasks")
    run = store.start("x")
    run.event("task.started")
    with open(run.dir / "events.jsonl", "a", encoding="utf-8") as f:
        f.write('{"seq": 2, "type": "tool.cal')  # 断电时写到一半
    assert [e["type"] for e in store.events(run.task_id)] == ["task.started"]


# ---------------------------------------------------------------- 停止、步数用完、继续

def test_stopped_task_can_be_resumed(settings):
    (settings.working_dir / "notes.txt").write_text("会议在周三", encoding="utf-8")
    agent, llm = make_agent(settings, [call("read_file", {"path": "notes.txt"})])
    flags = {"n": 0}

    def stop_after_first_step():
        flags["n"] += 1
        return flags["n"] > 1

    r = agent.chat("会议哪天？", should_stop=stop_after_first_step)
    assert not r.ok and r.status == STOPPED and "继续" in r.error
    assert agent.tasks.meta(r.task_id)["status"] == STOPPED
    # 没做成的这一轮也留在对话里（关掉再打开还看得到你说了什么、为什么没做成），但打了标记
    assert [m["role"] for m in agent.history] == ["user", "assistant"]
    assert {k: v for k, v in agent.history[0].items() if k != "t"} == {"role": "user", "content": "会议哪天？", "failed": True}
    said_at = agent.history[0]["t"]
    err = agent.history[1]
    assert err["error"] is True and err["task_id"] == r.task_id and err["resumable"] is True and err["status"] == STOPPED
    assert "继续" in err["content"]

    llm.script = [answer("会议在周三。"), PASS]
    steps = []
    r2 = agent.resume(r.task_id, on_step=steps.append)
    assert r2.ok and r2.task_id == r.task_id and r2.answer == "会议在周三。"
    assert steps[0].kind == "task" and steps[0].data["resumed"] is True
    # 继续时模型拿到的是完整的原始上下文（含之前的工具结果），而不是从头再来
    resumed_msgs = llm.calls[1]
    assert any(m["role"] == "tool" and "会议在周三" in m["content"] for m in resumed_msgs)
    # 出错说明不会被当成她说过的话发给模型
    assert not any("继续" in (m.get("content") or "") and m["role"] == "assistant" for m in resumed_msgs)
    meta = agent.tasks.meta(r.task_id)
    assert meta["status"] == COMPLETED and meta["runs"] == 2 and meta["tool_calls"] == 1
    types = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert "task.stopped" in types and "task.resumed" in types and types[-1] == "task.completed"
    assert check_sequence(agent.tasks.events(r.task_id)) == []
    assert {k: v for k, v in agent.history[-1].items() if k != "t"} == {"role": "assistant", "content": "会议在周三。", "task_id": r.task_id, "worked": True, "did": ["read_file「notes.txt」"]}
    # 接着做成了：之前那次“没做成”的记录换成结果，不会一句话出现两遍
    assert agent.history[0]["t"] == said_at                  # 他这句话的时间还是当初说的时候
    assert [{k: v for k, v in m.items() if k != "t"} for m in agent.history] == [
        {"role": "user", "content": "会议哪天？"}, {"role": "assistant", "content": "会议在周三。", "task_id": r.task_id, "worked": True, "did": ["read_file「notes.txt」"]}]


def test_paused_on_max_steps_then_resume(settings):
    settings.max_steps = 2
    (settings.working_dir / "a.txt").write_text("1", encoding="utf-8")
    agent, llm = make_agent(settings, [call("read_file", {"path": "a.txt"}, "c1"),
                                       call("read_file", {"path": "a.txt"}, "c2")])
    r = agent.chat("反复读")
    assert r.status == PAUSED and "继续" in r.error
    llm.script = [answer("读完了，内容是 1"), PASS]
    r2 = agent.resume(r.task_id)
    assert r2.ok and r2.status == COMPLETED


def test_completed_task_cannot_be_resumed(settings):
    agent, _ = make_agent(settings, [answer("你好")])
    r = agent.chat("你好")
    with pytest.raises(ValueError):
        agent.resume(r.task_id)
    with pytest.raises(KeyError):
        agent.resume("t-nope")


def _crash_after_tool_call(settings, name, args):
    """模拟远黛在发出工具调用之后、记下结果之前被关闭：只留下检查点里的 assistant 消息。"""
    store = TaskStore(settings.data_dir / "tasks")
    run = store.start("测试中断")
    run.event("task.started")
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "测试中断"},
                {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "x1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}]
    run.checkpoint(messages)
    run.update(pid=-1)  # 不是当前进程
    return run.task_id


def test_interrupted_side_effect_call_is_not_redone(settings):
    task_id = _crash_after_tool_call(settings, "write_file", {"path": "out.txt", "content": "A"})
    store = TaskStore(settings.data_dir / "tasks")
    assert store.recover() == [task_id]
    assert store.meta(task_id)["status"] == INTERRUPTED
    assert store.recover() == []  # 只标记一次

    agent, llm = make_agent(settings, [answer("我先检查了一下，文件还没写，需要重新写。"), PASS])
    agent.tasks = store
    r = agent.resume(task_id)
    assert r.ok
    assert not (settings.working_dir / "out.txt").exists()  # 有副作用的调用没有被自动重做
    tool_msg = [m for m in llm.calls[0] if m["role"] == "tool"][0]
    assert tool_msg["content"].startswith(UNKNOWN_OUTCOME) and tool_msg["tool_call_id"] == "x1"
    types = [e["type"] for e in store.events(task_id)]
    assert types[:4] == ["task.started", "task.interrupted", "task.resumed", "tool.unknown_outcome"]
    assert any(c["name"].endswith("结果不明") for c in r.verification["checks"])


def test_interrupted_remember_reconciles_existing_memory_without_duplicate(settings):
    mem = FileMemoryService(settings.memory_file)
    saved, memory = remember(mem, "用户对花生过敏", "fact", True, "我对花生过敏")
    assert memory is not None and saved.startswith("已记住")
    task_id = _crash_after_tool_call(settings, "remember", {
        "content": "用户对花生过敏", "kind": "fact", "said_by_user": True, "evidence": "我对花生过敏",
    })
    store = TaskStore(settings.data_dir / "tasks")
    store.recover()
    agent, llm = make_agent(settings, [answer("已经记着了。"), PASS])
    agent.memory = mem
    agent.tasks = store
    r = agent.resume(task_id)
    assert r.ok
    assert [m.id for m in mem.list_all() if m.status == "active"] == [memory.id]
    events = store.events(task_id)
    reconciled = next(e for e in events if e["type"] == "tool.reconciled")
    finished = next(e for e in events if e["type"] == "tool.finished")
    assert reconciled["data"]["ok"] is True
    assert finished["data"]["status"] == "succeeded"
    assert finished["data"]["source_refs"]["memory_ids"] == [memory.id]
    assert not any(m["role"] == "tool" and m["content"].startswith(UNKNOWN_OUTCOME) for m in llm.calls[0])


def test_interrupted_remember_without_observed_effect_stays_unknown(settings):
    task_id = _crash_after_tool_call(settings, "remember", {
        "content": "用户对花生过敏", "kind": "fact", "said_by_user": True, "evidence": "我对花生过敏",
    })
    store = TaskStore(settings.data_dir / "tasks")
    store.recover()
    agent, _ = make_agent(settings, [answer("先核对记忆状态。"), PASS])
    agent.tasks = store
    r = agent.resume(task_id)
    assert r.ok
    finished = [e for e in store.events(task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "unknown"
    assert finished["data"]["source_refs"]["task_id"] == task_id


def test_interrupted_correct_memory_reconciles_existing_replacement(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    _, new = correct(mem, old.id, "我搬到杭州了", "用户住在杭州")
    assert new is not None
    task_id = _crash_after_tool_call(settings, "correct_memory", {
        "memory_id": old.id, "reason": "我搬到杭州了", "new_content": "用户住在杭州",
    })
    store = TaskStore(settings.data_dir / "tasks")
    store.recover()
    agent, _ = make_agent(settings, [answer("已经改好了。"), PASS])
    agent.memory = mem
    agent.tasks = store
    r = agent.resume(task_id)
    assert r.ok
    assert [m.id for m in mem.list_all() if m.status == "active"] == [new.id]
    finished = [e for e in store.events(task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "succeeded"
    assert finished["data"]["source_refs"]["memory_ids"] == [old.id, new.id]


def test_interrupted_correct_memory_reconciles_existing_unlinked_replacement(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    assert mem.negate(old.id, "用户已经搬走了")
    _, new = remember(mem, "用户住在杭州", "fact", True, "我搬到杭州了")
    task_id = _crash_after_tool_call(settings, "correct_memory", {
        "memory_id": old.id, "reason": "我搬到杭州了", "new_content": "用户住在杭州",
    })
    store = TaskStore(settings.data_dir / "tasks")
    store.recover()
    agent, _ = make_agent(settings, [answer("已经改好了。"), PASS])
    agent.memory = mem
    agent.tasks = store
    r = agent.resume(task_id)
    assert r.ok
    finished = [e for e in store.events(task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "succeeded"
    assert finished["data"]["source_refs"]["memory_ids"] == [old.id, new.id]


def test_interrupted_read_only_call_is_redone(settings):
    (settings.working_dir / "n.txt").write_text("内容X", encoding="utf-8")
    task_id = _crash_after_tool_call(settings, "read_file", {"path": "n.txt"})
    agent, llm = make_agent(settings, [answer("内容X"), PASS])
    agent.tasks.recover()
    r = agent.resume(task_id)
    assert r.ok and r.tool_calls == 1
    tool_msg = [m for m in llm.calls[0] if m["role"] == "tool"][0]
    assert "内容X" in tool_msg["content"]


def test_running_task_of_current_process_is_not_marked_interrupted(settings):
    store = TaskStore(settings.data_dir / "tasks")
    run = store.start("正在做")
    assert store.recover() == [] and store.meta(run.task_id)["status"] == RUNNING


# ---------------------------------------------------------------- 完成检查

def test_objective_check_catches_file_changed_after_write(settings):
    agent, llm = make_agent(settings, [call("write_file", {"path": "r.md", "content": "报告"})])

    real_call = agent.tools.call

    def tamper(name, args):
        out = real_call(name, args)
        (settings.working_dir / "r.md").write_text("被改掉了", encoding="utf-8")
        return out

    agent.tools.call = tamper
    llm.script.append(answer("报告写好了"))
    llm.script.append(PASS)  # 检查员说通过，但客观核对不通过 → 结论仍是 fail
    agent.settings.repair_rounds = 0
    r = agent.chat("写报告")
    assert r.ok and r.verification["verdict"] == "fail"
    assert any("不一致" in p for p in r.verification["problems"])


def test_verifier_fail_triggers_one_repair_round(settings):
    (settings.working_dir / "todo.txt").write_text("买菜\n交电费", encoding="utf-8")
    fail = {"role": "assistant", "content": '好的：{"verdict": "fail", "reason": "漏了交电费", "problems": ["没有写交电费"]}'}
    agent, llm = make_agent(settings, [
        call("read_file", {"path": "todo.txt"}),
        answer("待办：买菜"),
        fail,
        answer("待办：买菜、交电费"),
        PASS,
    ])
    steps = []
    r = agent.chat("列出待办", on_step=steps.append)
    assert r.ok and r.answer == "待办：买菜、交电费" and r.verification["verdict"] == "pass"
    repair = llm.calls[3][-1]
    assert repair["role"] == "user" and "没有写交电费" in repair["content"]
    kinds = [s.kind for s in steps]
    assert kinds.count("verify") == 2 and steps[kinds.index("verify")].data["repairing"] is True
    assert r.verify_calls == 2 and r.model_calls == 3
    types = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert "task.repair_requested" in types


def test_repair_budget_is_limited(settings):
    fail = {"role": "assistant", "content": '{"verdict": "fail", "reason": "不对", "problems": ["不对"]}'}
    (settings.working_dir / "a.txt").write_text("1", encoding="utf-8")
    agent, llm = make_agent(settings, [call("read_file", {"path": "a.txt"}), answer("答1"), fail, answer("答2"), fail])
    r = agent.chat("问题")
    assert r.ok and r.answer == "答2" and r.verification["verdict"] == "fail"
    assert agent.tasks.meta(r.task_id)["verification"]["verdict"] == "fail"


def test_no_verification_without_tools_and_verify_off(settings):
    agent, llm = make_agent(settings, [answer("1000")])
    r = agent.chat("1 公里多少米")
    assert r.verification is None and len(llm.calls) == 1

    settings.verify = "off"
    (settings.working_dir / "a.txt").write_text("1", encoding="utf-8")
    agent, llm = make_agent(settings, [call("read_file", {"path": "a.txt"}), answer("内容是 1")])
    r = agent.chat("读 a.txt")
    assert len(llm.calls) == 2 and r.verify_calls == 0
    assert r.verification["verdict"] == "pass" and r.verification["by_model"] is False


def test_verifier_error_does_not_break_answer(settings):
    class Boom(MockLLM):
        def chat(self, messages, tools=None):
            if tools is None:
                raise RuntimeError("网络断了")
            return super().chat(messages, tools)

    (settings.working_dir / "a.txt").write_text("1", encoding="utf-8")
    llm = Boom([call("read_file", {"path": "a.txt"}), answer("内容是 1")])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    r = agent.chat("读")
    assert r.ok and r.answer == "内容是 1" and r.verification["verdict"] == "unsure"


def test_parse_verdict_and_trace():
    assert parse_verdict("```json\n{\"verdict\": \"PASS\", \"reason\": \"好\"}\n```")["verdict"] == "pass"
    assert parse_verdict("看不懂")["verdict"] == "unsure"
    assert parse_verdict('{"verdict": "maybe"}')["verdict"] == "unsure"
    msgs = [{"role": "assistant", "tool_calls": [
        {"id": "1", "function": {"name": "write_file", "arguments": '{"path": "x", "content": "y"}'}},
        {"id": "2", "function": {"name": "read_file", "arguments": "坏的"}}]},
        {"role": "tool", "tool_call_id": "1", "content": "已写入 x"}]
    tr = trace_from_messages(msgs)
    assert tr[0]["args"]["path"] == "x" and tr[0]["result"] == "已写入 x"
    assert tr[1]["args"] == {} and tr[1]["result"] is None


def test_objective_checks_failed_tool_recovery(tmp_path):
    trace = [{"name": "read_file", "args": {"path": "a"}, "result": "错误：文件不存在 a"},
             {"name": "read_file", "args": {"path": "b"}, "result": "1│ x"}]
    checks = objective_checks(trace, tmp_path)
    assert checks[0]["ok"] is None and "重试成功" in checks[0]["detail"]
    trace = [{"name": "write_file", "args": {"path": "w.txt", "content": "z"}, "result": "已写入"}]
    assert objective_checks(trace, tmp_path)[0]["ok"] is False  # 说写了，其实不存在


def test_system_prompt_states_identity_and_current_model(tmp_path):
    """有的模型被问“你是谁”时会自称模型名（用户实测：Agnes-3.0-flash）。提示词要明确：名字是远黛，模型只是大脑。"""
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.models import MockLLM
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", model="Agnes-3.0-flash")
    p = Agent(s, MockLLM([])).system_prompt()
    assert "你的名字是远黛" in p and "「Agnes-3.0-flash」" in p and "不要自称这个模型的名字" in p


def test_failed_turn_is_shown_but_not_sent_to_the_model(settings):
    """模型出错的那一轮：对话里看得到，下一句话发给模型的上下文里没有它。"""
    from yuandai.agent import plain_context
    agent, llm = make_agent(settings, [])
    agent._history.extend([{"role": "user", "content": "你好"}, {"role": "assistant", "content": "你好呀"},
                           {"role": "user", "content": "帮我查天气", "failed": True},
                           {"role": "assistant", "content": "模型调用失败：Key 不对", "error": True, "task_id": "t1"}])
    assert plain_context(agent.history) == [{"role": "user", "content": "你好"}, {"role": "assistant", "content": "你好呀"}]
    assert agent.mark_cut("模型调用失败：Key 不对", "模型") is False      # 语音打断不会去改出错说明


def test_checker_sees_the_lines_her_answer_quotes_from_long_results():
    """12-03 云端：她读了 Apify 收款页（几千字），回答“邮箱写成了 owner@gmal.com、状态 Identity verification pending”，
    页面上确实这样写着，可检查员每条结果只看到开头几百字，判她编造。现在截掉的部分里回答引用的原文也给检查员。"""
    from yuandai.verify import _evidence
    page = "- banner\n" * 400 + "- text: Identity verification pending\n" + "- row\n" * 200 + "- text: PayPal owner@gmal.com\n"
    trace = [{"id": str(i), "name": "read_file", "args": {"path": f"p{i}.yml"}, "result": page} for i in range(30)]
    ev = _evidence("收款信息对不对", trace, "邮箱写成了 owner@gmal.com，状态是 Identity verification pending", [])
    assert "owner@gmal.com" in ev and "Identity verification pending" in ev
    assert ev.count("owner@gmal.com") == 2 and len(ev) < 40_000             # 同一句只给一次（另一次在回答里）
    ev2 = _evidence("收款信息对不对", trace, "都对", [])
    assert "gmal" not in ev2                                                    # 回答没提到的不加


def test_plan_steps_for_the_task_card_progress_bar():
    """界面 F：任务卡上的进度条——第几步 / 共几步、眼下在做哪一步；放弃的步不算，没列计划的没有进度条。"""
    from yuandai.tasks import plan_steps, summarize
    plan = {"steps": [{"text": "看现在的介绍页", "status": "done"}, {"text": "列要补的地方", "status": "done"},
                      {"text": "不要的", "status": "dropped"}, {"text": "写示例截图说明", "status": "in_progress"},
                      {"text": "检查排版", "status": "pending"}]}
    assert plan_steps(plan) == {"done": 2, "total": 4, "now": "写示例截图说明"}
    assert plan_steps({"steps": [{"text": "a", "status": "pending"}]})["now"] == "a"      # 还没开始：眼下是第一步
    assert plan_steps(None) is None and plan_steps({"steps": []}) is None
    assert summarize({"task_id": "t", "goal": "g", "status": "running", "plan": plan})["steps"]["total"] == 4
    assert summarize({"task_id": "t", "goal": "g", "status": "running"})["steps"] is None

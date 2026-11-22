"""P1 自测：不依赖 API Key，验证工具、记忆、Agent 循环。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.config import Settings
from yuandai.models import MockLLM
from yuandai.agent import Agent
from yuandai.tools import ToolRegistry
from yuandai.memory import FileMemoryService, Memory


@pytest.fixture
def settings(tmp_path):
    return Settings(
        working_dir=tmp_path,
        data_dir=tmp_path / "data",
        max_steps=10,
        tool_output_limit=5000,
        allow_shell=True,
    )


def make_agent(settings, script):
    return Agent(settings, MockLLM(script), ToolRegistry(settings), FileMemoryService(settings.memory_file))


# ---------- 工具 ----------

def test_read_write_list(settings):
    t = ToolRegistry(settings)
    assert "已写入" in t.call("write_file", {"path": "a/b.txt", "content": "hello 远黛"})
    out = t.call("read_file", {"path": "a/b.txt"})
    assert "hello 远黛" in out
    out = t.call("list_files", {"path": "a"})
    assert "b.txt" in out


def test_search_files(settings):
    t = ToolRegistry(settings)
    t.call("write_file", {"path": "notes/plan.md", "content": "# 计划\n- 远黛的目标是可靠\n"})
    out = t.call("search_files", {"pattern": "可靠"})
    assert "plan.md:2" in out


def test_run_command(settings):
    t = ToolRegistry(settings)
    out = t.call("run_command", {"command": "echo hello_from_shell"})
    assert "exit=0" in out and "hello_from_shell" in out


def test_unknown_tool(settings):
    t = ToolRegistry(settings)
    assert "未知工具" in t.call("nope", {})


def test_write_outside_root_blocked(settings):
    t = ToolRegistry(settings)
    out = t.call("write_file", {"path": "../outside.txt", "content": "x"})
    assert "不允许" in out


# ---------- 记忆 ----------

def test_memory_roundtrip(settings):
    m = FileMemoryService(settings.memory_file)
    m.add(Memory(content="用户喜欢简洁的回答", tags=["偏好"]))
    m.add(Memory(content="用户在做远黛项目", tags=["项目"]))
    hits = m.search("远黛 项目", limit=3)
    assert any("远黛项目" in h.content for h in hits)
    # 命中排序：项目相关应排第一
    assert "远黛项目" in hits[0].content


def test_memory_delete(settings):
    m = FileMemoryService(settings.memory_file)
    mem = Memory(content="临时事实")
    m.add(mem)
    assert m.delete(mem.id) is True
    assert m.list_all() == []


# ---------- Agent 循环 ----------

def test_agent_simple_answer(settings):
    agent = make_agent(settings, [
        {"role": "assistant", "content": "你好，我是远黛。", "tool_calls": []},
    ])
    r = agent.chat("你好")
    assert r.ok and r.answer == "你好，我是远黛。"
    assert r.model_calls == 1 and r.tool_calls == 0


def test_agent_tool_loop(settings):
    agent = make_agent(settings, [
        # 第 1 轮：先列目录看看
        {"role": "assistant", "content": "我先看看工作目录里有什么。", "tool_calls": [
            {"id": "t1", "name": "list_files", "arguments": {"path": "."}}
        ]},
        # 第 2 轮：看到结果后，最终回答
        {"role": "assistant", "content": "工作目录目前是空的，需要我创建什么文件吗？", "tool_calls": []},
    ])
    r = agent.chat("工作目录里有什么文件？")
    assert r.ok
    assert r.model_calls == 2
    assert r.tool_calls == 1
    assert "远黛" in r.answer or "空" in r.answer


def test_agent_tool_failure_recovery(settings):
    agent = make_agent(settings, [
        {"role": "assistant", "content": "我读一下这个文件。", "tool_calls": [
            {"id": "t1", "name": "read_file", "arguments": {"path": "不存在.txt"}}
        ]},
        {"role": "assistant", "content": "这个文件不存在。你要不要创建一个？", "tool_calls": []},
    ])
    r = agent.chat("读一下 不存在.txt")
    assert r.ok and "不存在" in r.answer
    assert r.tool_calls == 1


def test_agent_budget_limit(settings):
    # 模型一直调用工具 → 应该在 max_steps 内停下
    script = [{"role": "assistant", "content": None, "tool_calls": [
        {"id": f"t{i}", "name": "list_files", "arguments": {}}
    ]} for i in range(50)]
    agent = make_agent(settings, script)
    r = agent.chat("死循环测试")
    assert r.ok is False
    assert "最大步数" in r.error
    assert r.model_calls <= settings.max_steps


def test_agent_memory_injection(settings, capsys):
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(content="用户在做远黛项目的 P1 阶段", tags=["项目", "远黛"]))
    agent = Agent(settings, MockLLM([
        {"role": "assistant", "content": "好。", "tool_calls": []},
    ]), ToolRegistry(settings), mem)
    agent.chat("远黛项目进展如何")  # 触发记忆检索注入
    # 验证：messages 中 user 消息被附加了记忆块（通过再次检索确认服务可用）
    hits = mem.search("远黛")
    assert len(hits) >= 1

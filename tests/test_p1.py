"""P1 自测：不依赖 API Key，也不联网，验证工具、记忆、配置、模型接口格式、Agent 循环。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.config import Settings, load_settings, read_env_file
from yuandai.models import MockLLM, OpenAICompatibleClient, parse_tool_call, to_wire_message
from yuandai.agent import Agent
from yuandai.tools import ToolRegistry
from yuandai.memory import FileMemoryService, Memory, NEGATED, ACTIVE
from yuandai.cli import parse_remember

def _prompt(messages) -> str:
    """发给模型的全部文字（系统提示 + 每句话前面附的“此刻的背景”）。"""
    return "\n".join(str(m.get("content") or "") for m in messages)



@pytest.fixture
def settings(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    return Settings(
        working_dir=root,
        data_dir=tmp_path / "data",
        max_steps=10,
        tool_output_limit=5000,
        allow_shell=True,
    )


def make_agent(settings, script):
    llm = MockLLM(script)
    return Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file)), llm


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


def test_shell_off_by_default(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    assert s.allow_shell is False
    out = ToolRegistry(s).call("run_command", {"command": "echo should_not_run"})
    assert "已关闭" in out and "should_not_run" not in out


def test_shipped_config_is_conservative():
    """仓库自带的 config.yaml：不开 shell，不允许越出工作目录。"""
    s = load_settings(env_path=Path("/nonexistent/.env"), environ={}, local_path=Path("/nonexistent/local.yaml"))
    assert s.allow_shell is False
    assert s.allow_read_outside_root is False
    assert s.allow_write_outside_root is False


def test_unknown_tool(settings):
    t = ToolRegistry(settings)
    assert "未知工具" in t.call("nope", {})


def test_write_outside_root_blocked(settings):
    t = ToolRegistry(settings)
    out = t.call("write_file", {"path": "../outside.txt", "content": "x"})
    assert "不允许" in out
    assert not (settings.working_dir.parent / "outside.txt").exists()


def test_read_list_search_outside_root_blocked(settings):
    outside = settings.working_dir.parent / "secret.txt"
    outside.write_text("TOP_SECRET_VALUE", encoding="utf-8")
    t = ToolRegistry(settings)
    for name, args in [
        ("read_file", {"path": "../secret.txt"}),
        ("read_file", {"path": str(outside)}),
        ("list_files", {"path": ".."}),
        ("search_files", {"pattern": "TOP_SECRET", "path": ".."}),
    ]:
        out = t.call(name, args)
        assert "不允许" in out, (name, args, out)
        assert "TOP_SECRET_VALUE" not in out


def test_read_outside_root_when_allowed(settings):
    outside = settings.working_dir.parent / "shared.txt"
    outside.write_text("shared content", encoding="utf-8")
    settings.allow_read_outside_root = True
    t = ToolRegistry(settings)
    assert "shared content" in t.call("read_file", {"path": "../shared.txt"})
    # 读放开不等于写放开
    assert "不允许" in t.call("write_file", {"path": "../x.txt", "content": "x"})


@pytest.mark.skipif(os.name == "nt", reason="Windows 创建符号链接需要额外权限")
def test_symlink_escape_blocked(settings):
    outside_dir = settings.working_dir.parent / "outside_dir"
    outside_dir.mkdir()
    (outside_dir / "secret.txt").write_text("LINKED_SECRET", encoding="utf-8")
    (settings.working_dir / "link").symlink_to(outside_dir, target_is_directory=True)
    (settings.working_dir / "ok.txt").write_text("fine", encoding="utf-8")
    t = ToolRegistry(settings)
    assert "不允许" in t.call("read_file", {"path": "link/secret.txt"})
    assert "不允许" in t.call("write_file", {"path": "link/new.txt", "content": "x"})
    assert "LINKED_SECRET" not in t.call("search_files", {"pattern": "LINKED_SECRET"})
    listing = t.call("list_files", {"path": "."})
    assert "ok.txt" in listing and "link" not in listing


# ---------- 记忆 ----------

def test_memory_roundtrip(settings):
    m = FileMemoryService(settings.memory_file)
    m.add(Memory(content="用户喜欢简洁的回答", tags=["偏好"]))
    m.add(Memory(content="用户在做远黛项目", tags=["项目"]))
    hits = m.search("远黛 项目", limit=3)
    assert any("远黛项目" in h.content for h in hits)
    # 命中排序：项目相关应排第一
    assert "远黛项目" in hits[0].content


def test_forget_negates_instead_of_deleting(settings):
    m = FileMemoryService(settings.memory_file)
    mem = Memory(content="用户住在北京")
    m.add(mem)
    assert m.negate(mem.id, "用户说搬家了") is True

    # 原文仍在，状态和经过都有记录
    all_ = m.list_all()
    assert len(all_) == 1
    assert all_[0].content == "用户住在北京"
    assert all_[0].status == NEGATED
    assert all_[0].events[-1]["action"] == "negated"
    assert all_[0].events[-1]["reason"] == "用户说搬家了"
    # 不再作为依据
    assert m.search("北京") == []

    # 可以撤回
    assert m.restore(mem.id) is True
    assert m.list_all()[0].status == ACTIVE
    assert [e["action"] for e in m.list_all()[0].events] == ["negated", "restored"]
    assert len(m.search("北京")) == 1

    assert m.negate("does-not-exist") is False


def test_memory_ids_unique_and_old_files_readable(settings):
    m = FileMemoryService(settings.memory_file)
    for i in range(20):
        m.add(Memory(content=f"事实{i}"))
    ids = [x.id for x in m.list_all()]
    assert len(set(ids)) == 20

    # 旧格式（没有 status/events，来源叫 user_confirmed）也能读
    with open(settings.memory_file, "a", encoding="utf-8") as f:
        f.write(json.dumps({"content": "旧记忆", "tags": [], "source": "user_confirmed",
                            "created_at": 1.0, "id": "old1"}, ensure_ascii=False) + "\n")
    old = [x for x in m.list_all() if x.id == "old1"][0]
    assert old.status == ACTIVE and old.source == "user_stated"


def test_parse_remember():
    assert parse_remember("我喜欢 喝茶 #偏好 #饮食") == ("我喜欢 喝茶", ["偏好", "饮食"])
    assert parse_remember("用户在做远黛项目") == ("用户在做远黛项目", [])
    assert parse_remember("#只有标签") == ("", ["只有标签"])


# ---------- 配置 ----------

def test_env_file_loading(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model:\n  base_url: http://localhost:11434/v1/\n  model: qwen3:14b\n"
        "  api_key_env: MY_KEY\n  temperature: 0.2\n", encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text("# 注释\nMY_KEY=\"from-dotenv\"\nexport OTHER=1\n", encoding="utf-8")

    s = load_settings(cfg, env, environ={}, local_path=tmp_path / "none.yaml")
    assert s.api_key == "from-dotenv"
    assert s.base_url == "http://localhost:11434/v1"
    assert s.model == "qwen3:14b"
    assert s.temperature == 0.2
    assert s.api_key_env == "MY_KEY"
    assert read_env_file(env)["OTHER"] == "1"

    # 真实环境变量优先于 .env
    assert load_settings(cfg, env, environ={"MY_KEY": "from-env"}, local_path=tmp_path / "none.yaml").api_key == "from-env"
    # 都没有：key 为空（本机模型可以不用 key）
    assert load_settings(cfg, tmp_path / "missing.env", environ={}, local_path=tmp_path / "none.yaml").api_key == ""


# ---------- 模型接口（用假的 HTTP 服务，不联网） ----------

def _fake_server(responses, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "headers": dict(request.headers),
                     "body": json.loads(request.content)})
        return responses.pop(0)
    return httpx.MockTransport(handler)


def test_client_parses_tool_calls_and_omits_auth_without_key(settings):
    seen = []
    resp = httpx.Response(200, json={"choices": [{"message": {
        "role": "assistant", "content": None,
        "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\": \"a.txt\"}"}},
            {"type": "function", "function": {"name": "list_files", "arguments": "{bad json"}},
        ]}}]})
    settings.base_url, settings.model, settings.api_key = "http://localhost:11434/v1", "local-model", ""
    client = OpenAICompatibleClient(settings, transport=_fake_server([resp], seen))
    out = client.chat([{"role": "user", "content": "hi"}], ToolRegistry(settings).schemas())

    req = seen[0]
    assert req["url"] == "http://localhost:11434/v1/chat/completions"
    assert "authorization" not in req["headers"]
    assert req["body"]["model"] == "local-model"
    assert req["body"]["temperature"] == settings.temperature
    assert req["body"]["tools"] and req["body"]["tool_choice"] == "auto"

    c1, c2 = out["tool_calls"]
    assert c1 == {"id": "c1", "name": "read_file", "arguments": {"path": "a.txt"},
                  "arguments_raw": "{\"path\": \"a.txt\"}", "arguments_error": None}
    assert c2["id"] == "call_1"                # 服务没给 id 时补上
    assert c2["arguments"] == {} and c2["arguments_error"]


def test_client_sends_key_and_reports_errors(settings):
    seen = []
    settings.api_key = "sk-test"
    client = OpenAICompatibleClient(settings, transport=_fake_server([
        httpx.Response(401, text="bad key"),
        httpx.Response(200, json={"choices": []}),
    ], seen))
    with pytest.raises(RuntimeError, match="401"):
        client.chat([{"role": "user", "content": "hi"}])
    assert seen[0]["headers"]["authorization"] == "Bearer sk-test"
    with pytest.raises(RuntimeError, match="choices"):
        client.chat([{"role": "user", "content": "hi"}])


def test_parse_tool_call_non_object_arguments():
    tc = parse_tool_call({"id": "x", "function": {"name": "f", "arguments": "[1, 2]"}}, 0)
    assert tc["arguments"] == {} and "对象" in tc["arguments_error"]
    tc = parse_tool_call({"id": "y", "function": {"name": "f", "arguments": {"a": 1}}}, 0)
    assert tc["arguments"] == {"a": 1} and tc["arguments_error"] is None


def test_to_wire_message_standard_format():
    msg = to_wire_message({"role": "assistant", "content": "看看", "tool_calls": [
        {"id": "c1", "name": "read_file", "arguments": {"path": "a"}, "arguments_raw": "{\"path\":\"a\"}"},
    ]})
    assert msg == {"role": "assistant", "content": "看看", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\":\"a\"}"}},
    ]}
    assert "tool_calls" not in to_wire_message({"role": "assistant", "content": "答"})


# ---------- Agent 循环 ----------

def test_agent_simple_answer(settings):
    agent, _ = make_agent(settings, [
        {"role": "assistant", "content": "你好，我是远黛。", "tool_calls": []},
    ])
    r = agent.chat("你好")
    assert r.ok and r.answer == "你好，我是远黛。"
    assert r.model_calls == 1 and r.tool_calls == 0


def test_agent_tool_loop_sends_standard_messages(settings):
    agent, llm = make_agent(settings, [
        {"role": "assistant", "content": "我先看看工作目录里有什么。", "tool_calls": [
            {"id": "t1", "name": "list_files", "arguments": {"path": "."}},
            {"id": "t2", "name": "list_files", "arguments": {}},
        ]},
        {"role": "assistant", "content": "工作目录目前是空的，需要我创建什么文件吗？", "tool_calls": []},
    ])
    r = agent.chat("工作目录里有什么文件？")
    assert r.ok and r.model_calls == 2 and r.tool_calls == 2

    # 第二次请求里：assistant 消息是标准格式，且每个 tool_call 都有对应的 tool 结果
    second = llm.calls[1]
    assistant = [m for m in second if m["role"] == "assistant" and m.get("tool_calls")][-1]
    assert set(assistant) == {"role", "content", "tool_calls"}
    for tc in assistant["tool_calls"]:
        assert tc["type"] == "function"
        assert isinstance(tc["function"]["arguments"], str)
    tool_ids = [m["tool_call_id"] for m in second if m["role"] == "tool"]
    assert tool_ids == ["t1", "t2"]


def test_agent_invalid_arguments_not_executed(settings):
    agent, llm = make_agent(settings, [
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "bad", "name": "write_file", "arguments": {}, "arguments_raw": "{\"path\": \"x.txt\", ",
             "arguments_error": "参数不是合法 JSON"},
        ]},
        {"role": "assistant", "content": "抱歉，我重新写。", "tool_calls": []},
    ])
    r = agent.chat("写个文件")
    assert r.ok and not (settings.working_dir / "x.txt").exists()
    tool_msg = [m for m in llm.calls[1] if m["role"] == "tool"][0]
    assert tool_msg["tool_call_id"] == "bad"
    assert "合法 JSON" in tool_msg["content"]
    # 原样回传模型给的参数字符串
    sent = [m for m in llm.calls[1] if m.get("tool_calls")][0]["tool_calls"][0]
    assert sent["function"]["arguments"] == "{\"path\": \"x.txt\", "


def test_agent_tool_failure_recovery(settings):
    agent, _ = make_agent(settings, [
        {"role": "assistant", "content": "我读一下这个文件。", "tool_calls": [
            {"id": "t1", "name": "read_file", "arguments": {"path": "不存在.txt"}}
        ]},
        {"role": "assistant", "content": "这个文件不存在。你要不要创建一个？", "tool_calls": []},
    ])
    r = agent.chat("读一下 不存在.txt")
    assert r.ok and "不存在" in r.answer
    assert r.tool_calls == 1


def test_agent_budget_limit(settings):
    # 默认不限步数；config.yaml 里明确写了 max_steps 才有上限：一直调用工具（每次参数不同，不算原地打转）→ 到上限停下
    script = [{"role": "assistant", "content": None, "tool_calls": [
        {"id": f"t{i}", "name": "list_files", "arguments": {"path": f"d{i}"}}
    ]} for i in range(50)]
    agent, _ = make_agent(settings, script)
    r = agent.chat("死循环测试")
    assert r.ok is False
    assert "最大步数" in r.error
    assert r.model_calls <= settings.max_steps


def test_agent_spinning_in_place_stops(settings):
    # 一直用完全一样的参数调用同一个工具、结果也一样 → 原地打转，停下（不管有没有步数上限）
    settings.max_steps = 0
    script = [{"role": "assistant", "content": None, "tool_calls": [
        {"id": f"t{i}", "name": "list_files", "arguments": {}}
    ]} for i in range(50)]
    agent, _ = make_agent(settings, script)
    r = agent.chat("死循环测试")
    assert r.ok is False and "原地打转" in r.error and r.model_calls == 6


def test_agent_memory_injection(settings):
    agent, llm = make_agent(settings, [
        {"role": "assistant", "content": "好。", "tool_calls": []},
        {"role": "assistant", "content": "好。", "tool_calls": []},
    ])
    m = agent.remember("用户在做远黛项目的 P1 阶段", ["项目", "远黛"])
    agent.chat("今天天气怎么样")            # 关键词对不上也要带上（记忆不多时全部放进系统提示）
    system = _prompt(llm.calls[0])
    assert "远黛项目的 P1 阶段" in system and f"[{m.id}]" in system
    # 记忆附在用户这句话后面（标明是远黛自己附的背景），系统提示每句都一样：缓存能用上
    said = llm.calls[0][-1]["content"]
    assert said.startswith("今天天气怎么样\n\n【此刻的背景") and "远黛项目的 P1 阶段" in said
    assert "远黛项目的 P1 阶段" not in llm.calls[0][0]["content"]

    # 被否定的记忆不再作为依据，但会列在“用户否定过”里提醒别再这样认为
    agent.forget(m.id, "已经做完了")
    agent.chat("远黛项目进展如何")
    system = _prompt(llm.calls[1])
    active, denied = system.split("用户否定过")
    assert "远黛项目的 P1 阶段" not in active.split("长期记忆")[-1]
    assert "远黛项目的 P1 阶段" in denied and "已经做完了" in denied

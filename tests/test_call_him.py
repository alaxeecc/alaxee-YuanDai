"""她看到的说明、记忆、工具说明里不叫他“用户”：本机模型会照着说明的用词，回话时叫他“用户”。"""
from __future__ import annotations

import re

import pytest

from yuandai import agent as agent_mod
from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService, Memory, as_him
from yuandai.memory_tools import register_memory_tools
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

# 允许留下的：引号里的（“不要叫‘用户’”）和“用户名”这类词
LEFT = re.compile(r"(?<![“\"'‘/\\])用户(?![”\"'’/\\]|名|协议|界面|体验|量|数|群|端|画像|ID|id|账号|帐号)")


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_as_him_keeps_quotes_paths_and_words():
    assert as_him("用户对花生过敏") == "他对花生过敏"
    assert as_him("【用户插话】用户说") == "【他插话】他说"
    assert as_him("叫他“你”，不要叫“用户”") == "叫他“你”，不要叫“用户”"
    assert as_him("用户名和密码") == "用户名和密码"
    assert as_him(r"D:\用户\文档") == r"D:\用户\文档"


def test_prompt_constants_do_not_call_him_user():
    for name in ("SYSTEM_PROMPT", "WORKFLOW_BASIC", "WORKFLOW_PLANNING", "DYNAMIC_NOTE", "BACKGROUND_HEAD",
                 "INTERJECTION_NOTE", "CUT_NOTE", "CUT_NOTE_NOTHING", "VOICE_HINT", "REPAIR_PROMPT"):
        assert not LEFT.search(getattr(agent_mod, name)), name
    assert "不要叫“用户”" in agent_mod.SYSTEM_PROMPT          # 这句要求本身留着


def test_what_she_reads_says_him_even_for_old_memories(settings):
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(content="用户对花生过敏", kind="fact"))        # 以前记下的写法
    mem.add(Memory(content="用户希望回答简短", kind="preference"))
    tools = ToolRegistry(settings)
    register_memory_tools(tools, mem)
    llm = MockLLM([{"role": "assistant", "content": "好", "tool_calls": []}])
    agent = Agent(settings, llm, tools, mem)
    agent.chat("晚饭吃什么")
    sent = llm.calls[0]
    text = "\n".join(str(m.get("content") or "") for m in sent)
    assert "他对花生过敏" in text and "他希望回答简短" in text
    assert not LEFT.search(text), LEFT.search(text) and text[max(0, LEFT.search(text).start() - 40):][:80]
    assert str(settings.working_dir) in text                      # 路径原样
    for t in tools.schemas():
        assert not LEFT.search(str(t)), t["function"]["name"]
    # 记下来的东西不改（文件里还是原话），只是给她看时换
    assert any(m.content == "用户对花生过敏" for m in mem.list_all())

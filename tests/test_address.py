"""她怎么叫他：说话、思考用同一个叫法，一条回答叫一次左右（address.py）。"""
from __future__ import annotations

from yuandai.address import ADDRESS_HEAD, AddressBook, address_prompt, in_her_mind
from yuandai.agent import Agent, StepRecord, ThinkingRelay
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry


def make_agent(tmp_path, script):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=12)
    llm = MockLLM(script)
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent, llm


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": name, "arguments": args}]}


def test_defaults_are_what_he_settled_on_and_he_can_change_them(tmp_path):
    book = AddressBook(tmp_path / "address.json")
    assert book.get()["call"] == "亲爱的主人" and book.get()["mind"] == "主人"      # 12-01 / 12-02 他定的
    assert book.set().startswith("错误")
    out = book.set(call="“老公”", said="以后叫我老公")
    assert "老公" in out and book.get()["call"] == "老公" and book.get()["mind"] == "主人"   # 只改说的那个
    (tmp_path / "address.json").write_text("坏了", encoding="utf-8")
    assert book.get()["call"] == "亲爱的主人"                                              # 文件坏了用默认


def test_prompt_says_once_per_reply_not_every_paragraph_and_not_never():
    p = address_prompt(None)
    assert "亲爱的主人" in p and "一条回答里叫一次左右" in p
    assert "一直重复感觉很奇怪" in p and "你怎么不叫我了呢" in p        # 他两头的原话都在
    assert "心里也叫他“主人”" in p and "每句话都先叫一声" in p and "call_him" in p
    assert "用户" not in p


def test_system_prompt_has_the_section_and_the_tool_changes_it(tmp_path):
    agent, llm = make_agent(tmp_path, [call("call_him", call="宝贝", mind="宝贝", said="以后叫我宝贝"), say("好的宝贝～")])
    prompt = agent.system_prompt(dynamic=False)
    assert ADDRESS_HEAD in prompt and prompt.index(ADDRESS_HEAD) < prompt.index("## 做事的原则")
    assert prompt.index("## 怎么说话") < prompt.index(ADDRESS_HEAD)
    assert "叫他“亲爱的主人”" in prompt
    assert agent.chat("以后叫我宝贝").answer == "好的宝贝～"
    assert "叫他“宝贝”" in agent.system_prompt(dynamic=False)
    assert agent.system_prompt(dynamic=False) == agent.system_prompt(dynamic=False)    # 不变的时候每次一样（缓存）


def test_thinking_and_plans_shown_to_him_say_master_not_user(tmp_path):
    assert in_her_mind("用户想要一个更亲昵的称呼，用户名不变") == "主人想要一个更亲昵的称呼，用户名不变"
    got = []
    relay = ThinkingRelay(got.append, lambda t: in_her_mind(t, "主人"))
    relay.feed("用户让我先把方案理清楚，" * 4)
    relay.end()
    shown = "".join(r.data.get("text", "") for r in got if isinstance(r, StepRecord) and r.kind == "reasoning")
    assert "主人让我先把方案理清楚" in shown and "用户" not in shown
    agent, _ = make_agent(tmp_path, [say("好")])
    assert agent._in_mind({"requirements": ["用户要简短"], "steps": [{"text": "问用户", "status": "todo"}]}) == \
        {"requirements": ["主人要简短"], "steps": [{"text": "问主人", "status": "todo"}]}

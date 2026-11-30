"""她每一轮实际做了什么跟着她说的话（agent.did_list / did_note / plain_context）：下一轮她自己看得到前面查没查过。不联网。"""
from __future__ import annotations

from yuandai.agent import Agent, did_list, did_note, plain_context, strip_did
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry


def call(name, cid="c1", **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def test_did_list_names_tools_with_their_key_argument():
    messages = [
        {"role": "system", "content": "x"}, {"role": "user", "content": "查查"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "a", "name": "web_search", "arguments": {"query": "闲鱼 Excel 代做 行情"}},
            {"id": "b", "name": "update_plan", "arguments": {"steps": []}},
            {"id": "c", "name": "web_fetch", "arguments": {"url": "https://example.com/a"}}]},
        {"role": "tool", "tool_call_id": "a", "content": "1. ..."},
        {"role": "tool", "tool_call_id": "c", "content": "错误：连不上"},
    ]
    assert did_list(messages) == ["web_search「闲鱼 Excel 代做 行情」", "web_fetch「https://example.com/a」（出错）"]
    assert did_list([{"role": "user", "content": "hi"}]) == []
    assert did_note([]) == "〔这一轮你没用工具〕"


def test_context_shows_what_each_turn_did_and_old_turns_stay_as_they_were():
    history = [{"role": "user", "content": "查查行情"},
               {"role": "assistant", "content": "好，查完给你一版。", "did": []},
               {"role": "user", "content": "那啥时候查完"},
               {"role": "assistant", "content": "查到了。", "did": ["web_search「行情」"]},
               {"role": "user", "content": "以前的"}, {"role": "assistant", "content": "以前的话（没有记录）"}]
    ctx = plain_context(history)
    assert ctx[1]["content"] == "好，查完给你一版。\n\n〔这一轮你没用工具〕"
    assert ctx[3]["content"].endswith("〔这一轮你实际做的：web_search「行情」〕")
    assert ctx[5]["content"] == "以前的话（没有记录）"


def test_her_imitation_of_the_record_is_dropped():
    assert strip_did("好的，查到了。\n\n〔这一轮你实际做的：web_search「x」〕") == "好的，查到了。"
    assert strip_did("嗯〔这一轮你没用工具〕") == "嗯"
    assert strip_did("〔他说的〕照常") == "〔他说的〕照常"


def test_next_turn_sees_what_the_last_turn_really_did(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "notes.txt").write_text("会议在周三", encoding="utf-8")
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8, verify="off")
    llm = MockLLM([say("好，我等下看。"), call("read_file", path="notes.txt"), say("周三。〔这一轮你实际做的：read_file「notes.txt」〕"),
                   say("你问的是会议？周三。")])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    agent.chat("会议哪天")
    r = agent.chat("看了吗")
    assert r.answer == "周三。"                                  # 她学着写的记录被去掉，记录由程序来写
    agent.chat("嗯")
    sent = "\n".join(str(m.get("content") or "") for m in llm.calls[-1] if m.get("role") == "assistant")
    assert "好，我等下看。\n\n〔这一轮你没用工具〕" in sent
    assert "周三。\n\n〔这一轮你实际做的：read_file「notes.txt」〕" in sent

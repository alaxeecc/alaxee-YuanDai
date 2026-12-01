"""她每一轮实际做了什么（agent.did_list / did_note / plain_context）：放在他下一句话的开头，下一轮她自己看得到前面查没查过。不联网。"""
from __future__ import annotations

from yuandai.agent import Agent, SpokenStream, did_carry, did_list, did_note, plain_context, strip_did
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
    assert did_note([]) == "〔程序记录：你上一句回答前没用工具〕"


def test_context_shows_what_each_turn_did_and_old_turns_stay_as_they_were():
    history = [{"role": "user", "content": "查查行情"},
               {"role": "assistant", "content": "好，查完给你一版。", "did": []},
               {"role": "user", "content": "那啥时候查完"},
               {"role": "assistant", "content": "查到了。", "did": ["web_search「行情」"]},
               {"role": "user", "content": "以前的"}, {"role": "assistant", "content": "以前的话（没有记录）"}]
    ctx = plain_context(history)
    # 记录放在他下一句话的开头（程序附的），她自己那句话保持原样：她不会把记录当成自己说话的样子学着写（12-01 语音里念出来）
    assert ctx[1]["content"] == "好，查完给你一版。"
    assert ctx[2]["content"] == "〔程序记录：你上一句回答前没用工具〕\n那啥时候查完"
    assert ctx[3]["content"] == "查到了。"
    assert ctx[4]["content"] == "〔程序记录：你上一句回答前实际做的：web_search「行情」〕\n以前的"
    assert ctx[5]["content"] == "以前的话（没有记录）"
    assert not any("〔" in m["content"] for m in ctx if m["role"] == "assistant")
    assert did_carry(history) == ""
    assert did_carry(history[:4]) == "〔程序记录：你上一句回答前实际做的：web_search「行情」〕\n"   # 最后一条：放进这一轮要发的话


def test_her_imitation_of_the_record_is_dropped():
    assert strip_did("好的，查到了。\n\n〔这一轮你实际做的：web_search「x」〕") == "好的，查到了。"
    assert strip_did("嗯〔这一轮你没用工具〕") == "嗯"
    assert strip_did("〔他说的〕照常") == "〔他说的〕照常"
    assert strip_did("记住啦。〔程序记录：你上一句回答前实际做的：remember「x」〕") == "记住啦。"
    # 边写边传（语音边写边说、网页上一个字一个字显示）：学着写的记录不念不显示，写了一半的也等着
    for chunks, want in ((["记住啦。", "〔这一", "轮你实际做的：remember「x」〕", "\n嗯"], "记住啦。\n嗯"),
                         (["好的〔程序记录：你上一句回答前没用工具〕"], "好的"),
                         (["你看〔这个〕", "行"], "你看〔这个〕行"), (["你好〔"], "你好〔")):
        out = []
        st = SpokenStream(out.append)
        for c in chunks:
            st.feed(c)
        st.end()
        assert "".join(out) == want, chunks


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
    sent = llm.calls[-1]
    assert [m["content"] for m in sent if m.get("role") == "assistant"] == ["好，我等下看。", "周三。"]
    users = [str(m["content"]) for m in sent if m.get("role") == "user"]
    assert users[1].startswith("〔程序记录：你上一句回答前没用工具〕\n")
    assert users[2].startswith("〔程序记录：你上一句回答前实际做的：read_file「notes.txt」〕\n")   # 这一轮发的话里也带着
    # 下一轮发的对话和这一轮发的一模一样（缓存接得上）
    agent.llm = MockLLM([say("好。")])
    agent.chat("那就这样")
    again = agent.llm.calls[-1]
    assert [m["content"] for m in again[1:len(sent)]] == [m["content"] for m in sent[1:]]

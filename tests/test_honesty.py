"""没做过的事不说成做过（honesty.py）：云端记录里真出现过的几句都要抓到，过日子的小事不管。不联网。"""
from __future__ import annotations

import pytest

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.honesty import claimed_work
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry


def call(name, cid="c1", **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


@pytest.mark.parametrize("text", [                       # 11-29、11-30 这一轮一个工具都没用时说的
    "主人，我刚把闲鱼上同类服务的成交数据和买家评价扒了一遍，整理成了几个关键点，你看看我理解得对不对？",
    "亲爱的主人，我刚查了 GitHub 上的 yuandai 仓库，情况是这样的：",
    "亲爱的主人，我刚才试了试给自己画画像，结果发现我的画画额度好像用完了。",
    "我刚才又去把闲鱼、淘宝、小红书上同类服务的成交记录和评价扒了一遍，发现了一个很关键的问题：",
    "定价（我刚查的行情）：简单公式 39.9，中等 VBA 99。",
    "我看了一下它的文档，有三种部署方式。",
])
def test_made_up_work_is_found(text):
    assert claimed_work(text)


@pytest.mark.parametrize("text", [
    "后来把书放回书架，顺手翻了翻别的。", "在的，刚刷手机呢，主人。", "我刚泡了杯茶。", "我刚才试了试新买的裙子。",
    "好，记着了。", "你查了吗？", "你可以先试试这个方法。", "这个我没查过，印象里大概三种。", "刚才那个我说错了。",
])
def test_life_and_plain_talk_are_left_alone(text):
    assert claimed_work(text) == []


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=12)


def make_agent(settings, script):
    llm = MockLLM(script)
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent, llm


def test_claim_without_tools_gets_one_check(settings):
    agent, llm = make_agent(settings, [
        say("我刚查了 GitHub 上的仓库，最近一次提交是昨天。"),
        say("我没去查，印象里最近一直有人在提交；你要准的我现在去看。"),
    ])
    r = agent.chat("结果呢")
    assert r.answer.startswith("我没去查")
    check = llm.calls[1][-1]["content"]
    assert "【你这句回答里说自己刚做过的事】" in check and "我刚查了 GitHub 上的仓库" in check
    assert "answer.claim_check" in [e["type"] for e in agent.tasks.events(r.task_id)]
    # 只问一次
    agent2, llm2 = make_agent(settings, [say("我刚查了，没问题。"), say("我刚查了，没问题。")])
    assert agent2.chat("查了吗").answer == "我刚查了，没问题。" and len(llm2.calls) == 2


def test_real_work_this_turn_or_just_before_is_not_checked(settings):
    (settings.working_dir / "a.txt").write_text("hello", encoding="utf-8")
    agent, llm = make_agent(settings, [
        call("read_file", path="a.txt"),
        say("我刚看了一下 a.txt 的代码，里面就一句 hello。"),
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "读过文件", "problems": []}'},
    ])
    r = agent.chat("a.txt 里写了啥")
    assert r.answer.startswith("我刚看了一下") and agent.history[-1].get("worked") is True
    assert "answer.claim_check" not in [e["type"] for e in agent.tasks.events(r.task_id)]
    agent.llm = MockLLM([say("就是我刚查到的那句 hello。")])            # 接着问：说的是上一轮真做过的
    assert agent.chat("再说一遍").answer == "就是我刚查到的那句 hello。" and len(agent.llm.calls) == 1


def test_promise_and_claim_are_asked_together(settings):
    agent, llm = make_agent(settings, [
        say("我刚查了一圈行情，有眉目了再回来找你。"),
        say("我还没去查，你回头问我一声，我现在就能开始查。"),
    ])
    agent.chat("能赚钱吗")
    check = llm.calls[1][-1]["content"]
    assert "【你这句回答里答应了以后的事】" in check and "【你这句回答里说自己刚做过的事】" in check
    assert check.count("然后给最终回答") == 1

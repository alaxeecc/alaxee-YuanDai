"""没做过的事不说成做过（honesty.py）：云端记录里真出现过的几句都要抓到，过日子的小事不管。不联网。"""
from __future__ import annotations

import pytest

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.honesty import claimed_work, misnamed, own_names, unsaid_quotes
from yuandai.memory import FileMemoryService, Memory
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
    "我专门看了几篇最近的接单复盘和淘宝、闲鱼的公开链接，先说清楚一点：",     # 12-02 说话违和检查里她的回答（她用了工具就不问）
    "我特意搜了一下，没找到。",
    "刚才在刷手机看视频，笑了一通就准备睡了；你一问，我这就爬起来继续查。",   # 11-30 23:10，一个工具都没用
])
def test_made_up_work_is_found(text):
    assert claimed_work(text)


@pytest.mark.parametrize("text", [
    "后来把书放回书架，顺手翻了翻别的。", "在的，刚刷手机呢，主人。", "我刚泡了杯茶。", "我刚才试了试新买的裙子。",
    "好，记着了。", "你查了吗？", "我前几天看了本小说，评论都说结局烂。", "你可以先试试这个方法。", "这个我没查过，印象里大概三种。", "刚才那个我说错了。",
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


# ---------------------------------------------------------------- 叫错人、编他的话

@pytest.mark.parametrize("text", [
    "停云，你问得好，我刚刚又去查了一圈行情。",            # 11-29 真出现过的开头
    "好呀，停云。", "嗯嗯，停云，我听你的。", "亲爱的停云，早呀！", "远黛，收到～",
])
def test_calling_him_by_her_own_name_is_found(text):
    assert misnamed(text)


@pytest.mark.parametrize("text", [
    "停云在呢，主人。", "主人，你问得好。", "我叫远黛，小名停云，是我自己取的。", "名字有两个：远黛，停云。",
    "亲爱的主人，早呀！", "晨曦，你回来啦。", "云停了，天也亮了。",
])
def test_her_name_in_other_places_is_left_alone(text):
    assert misnamed(text) == []


def test_name_he_mentions_himself_is_left_alone():
    assert misnamed("停云，是我自己取的呀。", user="停云这个名字是谁取的") == []
    assert misnamed("好的，云云。", ["远黛", "停云", "云云"])
    assert misnamed("停云，不忙呀。", user="停云，今天忙吗？")             # 他用小名叫她，她回叫他“停云”：照样是叫错


def test_own_names_from_memory_but_not_his():
    names = own_names(["远黛确认自己的名字有大名“远黛”和小名“停云”。", "她的小名“云云”", "他的小名“阿曦”"])
    assert names == ["远黛", "停云", "云云"]


def test_quotes_he_never_said_are_found():
    said = ["好啊给我看看", "你那个模型换了没"]
    assert unsaid_quotes("你刚插话说‘你那个 Ger’，我没听清。", ["好啊给我看看"]) == ["你那个 Ger"]
    assert unsaid_quotes("你刚才说“写东西慢、质量没法确保”，我懂。", said) == ["写东西慢、质量没法确保"]
    assert unsaid_quotes("你刚才说“好啊给我看看”，那我拿给你。", said) == []
    assert unsaid_quotes("你刚才问“那个模型换了没有”——还没换。", said) == []      # 换了个说法的复述不算编
    assert unsaid_quotes("你之前说“想去海边”，我一直记着。", said) == []          # 更早的聊天：这里不管


def test_misname_gets_one_check_with_her_names(settings):
    FileMemoryService(settings.memory_file).add(Memory(content="远黛确认自己的名字有大名“远黛”和小名“云云”。"))
    agent, llm = make_agent(settings, [say("云云，你问得好，这个我也想过。"), say("主人，你问得好，这个我也想过。")])
    r = agent.chat("你觉得呢")
    assert r.answer.startswith("主人")
    check = llm.calls[1][-1]["content"]
    assert "【称呼叫错了】" in check and "“云云”是你自己的名字" in check and check.count("然后给最终回答") == 1
    assert "answer.name_check" in [e["type"] for e in agent.tasks.events(r.task_id)]


def test_unsaid_quote_gets_one_check_and_real_quote_does_not(settings):
    agent, llm = make_agent(settings, [say("你刚插话说“你那个 Ger”，是想问 Gemini 吗？"), say("你是想问 Gemini 吗？")])
    agent._history.extend([{"role": "user", "content": "帮我看看模型", "t": 0},
                           {"role": "assistant", "content": "好，你想看哪个？", "t": 0}])
    r = agent.chat("嗯")
    assert r.answer == "你是想问 Gemini 吗？"
    assert "【你说他说过的话，他没说过】" in llm.calls[1][-1]["content"]
    assert "answer.quote_check" in [e["type"] for e in agent.tasks.events(r.task_id)]
    agent2, llm2 = make_agent(settings, [say("你刚才说“帮我看看模型”，我这就看。")])
    agent2._history.extend([{"role": "user", "content": "帮我看看模型", "t": 0},
                            {"role": "assistant", "content": "好。", "t": 0}])
    assert agent2.chat("快点").answer.startswith("你刚才说") and len(llm2.calls) == 1


def test_all_checks_share_one_reminder(settings):
    agent, llm = make_agent(settings, [say("停云，我刚查了一圈行情。"), say("主人，我没去查，凭印象说说。")])
    agent.chat("行情怎么样")
    check = llm.calls[1][-1]["content"]
    assert "【称呼叫错了】" in check and "【你这句回答里说自己刚做过的事】" in check
    assert check.count("然后给最终回答") == 1

"""她自己的心情（mood.py）：会留下来、会慢慢淡掉；自动整理按原话定，她过日子的小心情盖不过和他聊出来的。"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.mood import LIFE, Mood
from yuandai.tools import ToolRegistry

H = 3600.0


def test_mood_stays_then_fades(tmp_path):
    clock = {"now": 1_000_000.0}
    m = Mood(tmp_path / "mood.json", clock=lambda: clock["now"])
    assert m.describe() == "" and m.current() is None
    assert m.feel("有点委屈", "他说她连这都记不住", 2, evidence="你连这都记不住") == ""
    clock["now"] += H
    text = m.describe()
    assert text.startswith("## 你现在的心情\n有点委屈——一个多小时前，他说她连这都记不住")
    assert "淡了一些" not in text and "不冷战" in text
    clock["now"] += 3 * H                              # 四个小时以后：还在，淡了一些
    assert "淡了一些" in m.describe()
    clock["now"] += 3 * H                              # 七个小时以后：过去了
    assert m.describe() == "" and m.current() is None
    assert "平平常常" in m.short()
    # 很强烈的心情留得久一些，但睡一整夜也就过去了
    m.feel("特别开心", "他说考上研究生了", 3)
    clock["now"] += 6 * H
    assert m.current() is not None
    clock["now"] += 3 * H
    assert m.current() is None
    # 文件坏了也不出错
    (tmp_path / "mood.json").write_text("{坏的", encoding="utf-8")
    assert m.describe() == "" and m.current() is None


def test_life_feelings_are_small_and_do_not_cover_his(tmp_path):
    clock = {"now": 1_000_000.0}
    m = Mood(tmp_path / "mood.json", clock=lambda: clock["now"])
    assert m.feel("有点难过", "读到《小王子》的结局", 3, source=LIFE) == ""
    assert m.current()["strength"] == 1                     # 自己过日子的小心情只算一点点
    assert m.feel("挺开心的", "他夸她做的表很好看", 2) == ""     # 和他聊出来的盖过自己的
    clock["now"] += 60
    assert m.feel("有点闷", "下雨了", 1, source=LIFE) == "和他聊出来的心情还在"
    assert m.current()["feeling"] == "挺开心的"
    # 重新整理以前的聊天：旧的心情不盖掉新的
    assert m.feel("有点生气", "很久以前的事", 2, at=clock["now"] - 10 * H) == "比现在的心情还早"
    # 哄好了 / 事情过去了
    assert m.settle("他后来道歉了") and m.current() is None and not m.settle()
    hist = m.history()
    assert [h.get("feeling") for h in hist] == ["有点难过", "挺开心的", ""] and hist[-1]["settled"] == "挺开心的"


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def _keeper(settings, mood, reply):
    from yuandai.memory_keeper import MemoryKeeper
    prompts = []

    class LLM:
        def chat(self, messages, tools=None):
            prompts.append(messages[0]["content"])
            return {"role": "assistant", "content": json.dumps(reply, ensure_ascii=False)}
    keeper = MemoryKeeper(FileMemoryService(settings.memory_file), settings.chat_log,
                          settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: LLM(), delay=0.05,
                          mood=lambda: mood)
    return keeper, prompts


def _say(settings, t, user, assistant):
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": t, "user": user, "assistant": assistant}, ensure_ascii=False) + "\n")


def test_keeper_sets_mood_only_from_real_words(settings):
    now = time.time()
    mood = Mood(settings.data_dir / "mood.json")
    # 原话对不上：不替她编情绪
    keeper, prompts = _keeper(settings, mood, {"mood": {"feeling": "很生气", "why": "他骂她", "strength": 3,
                                                        "evidence": "你真是个废物"}})
    _say(settings, now - 600, "帮我看看这个表", "好呀，我看看")
    assert keeper.process_pending()["ok"]
    assert mood.current() is None and "远黛整理前的心情：平平常常" in prompts[-1]
    # 原话对得上：记下，时间按那句话说的时候
    keeper, prompts = _keeper(settings, mood, {"mood": {"feeling": "有点委屈", "why": "他说她连这都记不住",
                                                        "strength": 2, "evidence": "你连这都记不住？"}})
    keeper.skip_to_end()
    _say(settings, now - 300, "你连这都记不住？", "……我记错了嘛")
    assert keeper.process_pending()["ok"]
    cur = mood.current()
    assert cur["feeling"] == "有点委屈" and abs(cur["at"] - (now - 300)) < 1 and keeper.last_moods[-1]["skipped"] == ""
    # 下一次整理看得到她现在的心情；他道歉了 → 过去了
    keeper2, prompts2 = _keeper(settings, mood, {"mood": {"settled": True, "why": "他道歉了"}})
    keeper2.skip_to_end()
    _say(settings, now - 60, "刚才语气不好，对不起嘛", "哼，好吧原谅你了")
    assert keeper2.process_pending()["ok"]
    assert "远黛整理前的心情：有点委屈" in prompts2[-1]
    assert mood.current() is None and keeper2.last_moods[-1]["settled"]


def test_mood_in_her_background_and_life(settings):
    seen = []

    class LLM(MockLLM):
        def chat(self, messages, tools=None):
            seen.append(messages[-1]["content"])
            return {"role": "assistant", "content": "嗯……好吧", "tool_calls": []}
    agent = Agent(settings, LLM([]), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    assert "## 你现在的心情" not in agent.dynamic_context("你好")      # 平平常常：什么都不加
    agent.mood.feel("有点不服气", "他不听她的建议非要熬夜", 1)
    agent.chat("我今天还是要熬夜")
    assert "## 你现在的心情\n有点不服气——刚才，他不听她的建议非要熬夜" in seen[0]
    # 她自己过日子：问她的时候能写小心情；写了就记下（server._life_feeling）
    from yuandai import life
    from yuandai.server import AppState
    assert "feeling" in "\n".join(life.RULES)
    agent.mood.settle()
    AppState._life_feeling(SimpleNamespace(agent=agent), {"happened": "读完了《小王子》", "feeling": "有点舍不得"})
    assert agent.mood.current()["feeling"] == "有点舍不得" and agent.mood.current()["source"] == LIFE
    AppState._life_feeling(SimpleNamespace(agent=agent), {"happened": "", "feeling": ""})     # 平常：不变
    assert agent.mood.current()["feeling"] == "有点舍不得"


def test_mood_has_a_mouth_layer_when_she_is_stubborn(tmp_path, settings):
    """两层（12-04，借情绪引擎）：心里委屈、嘴上“我才没生气”——背景里两层都写，嘴硬的规矩跟着；心口一致就没有这层。"""
    clock = {"now": 2_000_000.0}
    m = Mood(tmp_path / "mood.json", clock=lambda: clock["now"])
    m.feel("有点委屈", "他说她笨", 2, shows="哼，我才没生气")
    text = m.describe()
    assert "心里：有点委屈" in text and "嘴上：哼，我才没生气" in text and "嘴硬" in text and "不冷战" in text
    assert "嘴上：哼，我才没生气" in m.short()
    m.feel("挺开心的", "他夸她", 1, shows="挺开心的")               # 和心里一样：不记这一层
    assert "shows" not in m.current() and "嘴上" not in m.describe() and "嘴硬" not in m.describe()
    m.feel("有点闷", "书里的结局", 1, source=LIFE, shows="没事")     # 自己过日子没人看着：不嘴硬
    assert "shows" not in (m.current() or {}) or m.current()["source"] != LIFE
    # 自动整理：shows 跟着原话一起记
    now = time.time()
    mood = Mood(settings.data_dir / "mood2.json")
    keeper, prompts = _keeper(settings, mood, {"mood": {"feeling": "有点委屈", "why": "他说她笨", "strength": 2,
                                                        "evidence": "你怎么这么笨", "shows": "随便你"}})
    _say(settings, now - 120, "你怎么这么笨", "随便你，反正我笨")
    assert keeper.process_pending()["ok"]
    assert mood.current()["shows"] == "随便你" and "shows" in prompts[-1]


def test_sharing_follows_her_mood():
    """主动开口跟着心情走：不是频率规则，是她决定要不要说时想到自己的心情。"""
    from yuandai import life, share
    assert "心情" in share.MOOD_SHARE and "不冷战" in share.MOOD_SHARE
    assert any("跟着你的心情" in r for r in life.RULES)

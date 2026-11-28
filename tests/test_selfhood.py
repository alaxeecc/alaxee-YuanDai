"""她自己（selfhood.py）：她说过的喜好、看法、答应他的事，自动记下、前后一致、做到了收起来。"""
from __future__ import annotations

import json
import time

import pytest

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import SELF, DeniedGuess, FileMemoryService, Memory
from yuandai.memory_keeper import MemoryKeeper
from yuandai.models import MockLLM
from yuandai.selfhood import DONE_MARK, PROMISE_TAG, format_self, is_promise, select_self, self_type
from yuandai.tools import ToolRegistry


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


class KeeperLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[0]["content"])
        return {"role": "assistant", "content": self.reply, "tool_calls": []}


def log(settings, user, assistant):
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "user": user, "assistant": assistant}, ensure_ascii=False) + "\n")


def keeper_for(settings, mem, reply):
    llm = KeeperLLM(json.dumps(reply, ensure_ascii=False))
    return MemoryKeeper(mem, settings.chat_log, settings.data_dir / "memory" / "keeper.json",
                        llm_getter=lambda: llm, delay=0.05), llm


def test_keeper_writes_down_what_she_said_about_herself(settings):
    mem = FileMemoryService(settings.memory_file)
    keeper, llm = keeper_for(settings, mem, {"self_notes": [
        {"kind": "taste", "content": "远黛说她喜欢下雨天窝着看书", "evidence": "我最喜欢下雨天了，窝着看书"},
        {"kind": "promise", "content": "远黛答应他，哪天他想接着做形象模型时陪他慢慢弄",
         "evidence": "哪天你又想试了，我陪你慢慢弄"},
        {"kind": "view", "content": "远黛说她讨厌香菜", "evidence": "我讨厌香菜"},          # 是他说的，不是她：不记
        {"kind": "about", "content": "远黛说她养了一只猫", "evidence": "我养了一只猫"},     # 她没说过：不记
    ]})
    log(settings, "做模型好难，先不弄了。我讨厌香菜", "我最喜欢下雨天了，窝着看书。哪天你又想试了，我陪你慢慢弄。")
    r = keeper.process_pending()
    assert r["ok"]
    mine = {m.content: m for m in mem.list_all() if m.kind == SELF}
    assert set(mine) == {"远黛说她喜欢下雨天窝着看书", "远黛答应他，哪天他想接着做形象模型时陪他慢慢弄"}
    rain, promise = mine["远黛说她喜欢下雨天窝着看书"], mine["远黛答应他，哪天他想接着做形象模型时陪他慢慢弄"]
    assert self_type(rain) == "喜好" and rain.source == "agent_inferred" and "下雨天" in rain.evidence
    assert is_promise(promise) and PROMISE_TAG in promise.tags
    assert any(a["kind"] == SELF for a in r["added"])
    # 提示里讲了怎么找她自己的话
    assert "self_notes" in llm.prompts[0] and "远黛自己的原话" in llm.prompts[0]


def test_changed_mind_retires_the_old_one_and_kept_promises_are_put_away(settings):
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(id="m1", content="远黛说她最喜欢晴天", kind=SELF, tags=["喜好"], source="agent_inferred"))
    mem.add(Memory(id="m2", content="远黛答应他下次给他讲完《小王子》", kind=SELF, tags=[PROMISE_TAG], source="agent_inferred"))
    mem.add(Memory(id="m3", content="远黛说她养的绿萝叫小绿", kind=SELF, tags=["她的事"], source="agent_inferred"))
    keeper, llm = keeper_for(settings, mem, {
        "self_notes": [{"kind": "taste", "content": "远黛现在更喜欢阴雨天", "evidence": "最近倒是更喜欢阴雨天", "replaces": "m1"}],
        "kept": [{"memory_id": "m2", "evidence": "《小王子》讲完啦"},
                 {"memory_id": "m3", "evidence": "《小王子》讲完啦"}]})     # 不是答应他的事：不收
    log(settings, "今天天气怎么样", "最近倒是更喜欢阴雨天。对了，《小王子》讲完啦")
    assert keeper.process_pending()["ok"]
    by_id = {m.id: m for m in mem.list_all()}
    assert by_id["m1"].status == "negated" and by_id["m2"].status == "negated" and by_id["m3"].status == "active"
    new = next(m for m in mem.list_all() if m.content == "远黛现在更喜欢阴雨天")
    assert new.replaces == "m1" and new.status == "active"
    assert keeper.last_kept[-1]["memory_id"] == "m2"
    # 她自己收起来的，下次整理时不会列进“用户否定过的”
    keeper2, llm2 = keeper_for(settings, mem, {})
    log(settings, "嗯", "嗯嗯")
    assert keeper2.process_pending()["ok"]
    denied = llm2.prompts[0].split("## 用户否定过的")[1].split("##")[0]
    assert "晴天" not in denied and "小王子" not in denied
    # 已有的“她自己”带着种类给模型看（才能写 replaces / kept）
    assert "（她自己·她的事）远黛说她养的绿萝叫小绿" in llm2.prompts[0]


def test_retired_ones_can_come_back_but_his_no_stays_no(tmp_path):
    mem = FileMemoryService(tmp_path / "m.jsonl")
    mem.add(Memory(id="m1", content="远黛答应陪他看日出", kind=SELF, tags=[PROMISE_TAG], source="agent_inferred"))
    mem.negate("m1", DONE_MARK + "看完了")
    again = mem.add_checked(Memory(content="远黛答应陪他看日出", kind=SELF, source="agent_inferred"))
    assert again is not None and again.status == "active"
    mem.add(Memory(id="m9", content="远黛说她怕黑", kind=SELF, source="agent_inferred"))
    mem.negate("m9", "她才不怕黑")                                   # 他在记忆页否定的
    with pytest.raises(DeniedGuess):
        mem.add_checked(Memory(content="远黛说她怕黑", kind=SELF, source="agent_inferred"))


def test_select_puts_promises_first_and_fits_the_budget():
    now = time.time()
    tastes = [Memory(id=f"t{i}", content=f"远黛说她喜欢第{i}样东西" + "很" * 40, kind=SELF, tags=["喜好"],
                     source="agent_inferred", created_at=now - 1000 + i) for i in range(30)]
    promise = Memory(id="p1", content="远黛答应他周末一起把房间重新布置一下", kind=SELF, tags=[PROMISE_TAG],
                     source="agent_inferred", created_at=now - 5000)
    other = Memory(id="f1", content="用户喜欢猫", kind="preference", created_at=now)
    done = Memory(id="p2", content="远黛答应过的旧事", kind=SELF, tags=[PROMISE_TAG], status="negated", created_at=now)
    chosen = select_self(tastes + [promise, other, done], "第29样东西")
    ids = [m.id for m in chosen]
    assert "p1" in ids and "f1" not in ids and "p2" not in ids
    assert sum(len(m.content) + 24 for m in chosen) <= 900 and len(chosen) < 31
    assert "t29" in ids                                  # 和这句话相关的挑进来了
    text = format_self(chosen, now=now)
    assert text.startswith("## 你自己（你以前说过的）") and "（" in text and "答应他的）远黛答应他周末" in text
    assert format_self([]) == ""


def test_agent_puts_her_self_first_and_not_among_facts_about_him(settings):
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(id="m1", content="用户对花生过敏", kind="fact"))
    mem.add(Memory(id="m2", content="远黛说她喜欢下雨天窝着看书", kind=SELF, tags=["喜好"], source="agent_inferred",
                   evidence="我最喜欢下雨天了"))
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    text, related = agent.memory_prompt("你喜欢什么天气")
    assert text.index("## 你自己") < text.index("## 你记得的关于用户的事")
    about_him = text.split("## 你记得的关于用户的事")[1]
    assert "下雨天" not in about_him and "花生" in about_him
    assert "远黛猜的" not in text.split("## 你记得的关于用户的事")[0]
    assert {m.id for m in related} >= {"m1", "m2"}
    # 背景（每句话附上的）里也有
    assert "## 你自己（你以前说过的）" in agent.dynamic_context("你喜欢什么天气")


def test_a_promise_with_a_time_comes_up_by_itself_and_goes_away_when_done(settings):
    from datetime import datetime

    from yuandai.reminders import OWN_LABEL, PROMISE, SKIP_MARK, Reminders, compose
    rem = Reminders(settings.data_dir / "reminders.json")
    mem = FileMemoryService(settings.memory_file)
    at = datetime.fromtimestamp(time.time() + 2 * 86400).strftime("%Y-%m-%d") + " 10:00"
    keeper, llm = keeper_for(settings, mem, {"self_notes": [
        {"kind": "promise", "content": "远黛答应他周六一起把房间重新布置一下", "evidence": "周六我陪你一起布置房间", "at": at},
        {"kind": "taste", "content": "远黛说她喜欢暖黄色的灯", "evidence": "我喜欢暖黄色的灯", "at": at}]})   # 不是答应的：不定时间
    keeper.followups = lambda: rem
    log(settings, "房间好乱", "周六我陪你一起布置房间吧！我喜欢暖黄色的灯")
    assert keeper.process_pending()["ok"]
    items = rem.pending()
    assert [(x["what"], x["by"]) for x in items] == [("远黛答应他周六一起把房间重新布置一下", PROMISE)]
    assert OWN_LABEL[PROMISE] in rem.list_text()
    # 到时候她收到的提示：是她自己答应的，引的是她的原话；不合适可以不说
    p = rem.prompt_for(items[0])
    assert "自己答应过他" in p and "周六我陪你一起布置房间" in p and SKIP_MARK in p

    class Agentish:
        history: list = []
        llm = MockLLM([{"role": "assistant", "content": SKIP_MARK, "tool_calls": []}])

        def system_prompt(self, query=""):
            return "你是远黛"
    assert compose(Agentish(), items[0], rem) == ("", "", True)          # 她想了想现在不说
    Agentish.llm = None                                                 # 模型坏了：不硬说
    assert compose(Agentish(), items[0], rem)[0] == ""
    # 做到了：那条收起来，定好的也取消
    promise = next(m for m in mem.list_all() if m.kind == SELF and is_promise(m))
    keeper2, _ = keeper_for(settings, mem, {"kept": [{"memory_id": promise.id, "evidence": "房间布置好啦"}]})
    keeper2.followups = lambda: rem
    log(settings, "房间布置好啦", "好看！")
    assert keeper2.process_pending()["ok"]
    assert rem.pending() == [] and next(m for m in mem.list_all() if m.id == promise.id).status == "negated"

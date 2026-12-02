"""答应他的事到点真的说（reminders.py）。"""
from __future__ import annotations

import json
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.reminders import Reminders, next_time, parse_when, when_text
from yuandai.server import AppState, create_app
from yuandai.tools import ToolRegistry


def ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


class Clock:
    def __init__(self, text: str):
        self.t = ts(text)

    def __call__(self) -> float:
        return self.t


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c-{name}", "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


# ---------------------------------------------------------------- 时间

def test_parse_when():
    now = ts("2026-11-17 20:00")
    assert parse_when("2026-11-18 09:00", now=now) == ts("2026-11-18 09:00")
    assert parse_when("2026-11-18T09:00", now=now) == ts("2026-11-18 09:00")
    assert parse_when("2026-11-18 9：30", now=now) == ts("2026-11-18 09:30")
    assert parse_when("2026-11-20", now=now) == ts("2026-11-20 09:00")       # 只说哪天：早上九点
    assert parse_when("", in_minutes=30, now=now) == now + 1800
    assert parse_when("2026-11-18 09:00", in_minutes="5", now=now) == now + 300
    for bad in ("明天早上", "9点"):
        with pytest.raises(ValueError):
            parse_when(bad, now=now)
    with pytest.raises(ValueError):
        parse_when("", in_minutes=-3, now=now)


def test_repeats_and_labels():
    fri = ts("2026-11-20 09:00")                      # 星期五
    assert next_time(fri, "daily", fri) == ts("2026-11-21 09:00")
    assert next_time(fri, "workdays", fri) == ts("2026-11-23 09:00")   # 跳过周末
    assert next_time(fri, "weekly", fri) == ts("2026-11-27 09:00")
    assert next_time(fri, "daily", ts("2026-11-25 10:00")) == ts("2026-11-26 09:00")   # 错过的几次不一个个补
    assert next_time(fri, "", fri) is None
    now = ts("2026-11-17 20:00")
    assert when_text(ts("2026-11-17 21:00"), now) == "今天 21:00"
    assert when_text(ts("2026-11-18 09:00"), now) == "明天 09:00"
    assert when_text(ts("2026-11-25 09:00"), now).startswith("2026-11-25 周三")


def test_add_list_cancel(tmp_path):
    clock = Clock("2026-11-17 20:00")
    r = Reminders(tmp_path / "reminders.json", clock=clock)
    out = r.add("该交季度报告了", at="2026-11-18 09:00", said="明天早上九点提醒我交季度报告")
    assert out.startswith("定好了 [r1]：明天 09:00") and "弹通知" in out
    assert "不用重复定" in r.add("该交季度报告了", at="2026-11-18 09:00")
    assert r.add("吃药", at="2026-11-17 08:00").startswith("错误：") and "已经过去" in r.add("吃药", at="2026-11-17 08:00")
    assert "定好了 [r2]" in r.add("吃药", at="2026-11-17 08:00", repeat="daily")   # 重复的：排到下一次
    assert r.pending()[0]["due"] == ts("2026-11-18 08:00")
    assert r.add("x", at="2026-11-18 09:00", repeat="hourly").startswith("错误：repeat")
    assert r.add("", at="2026-11-18 09:00").startswith("错误：what")
    listed = r.list_text()
    assert listed.index("[r2] 明天 08:00，每天：吃药") < listed.index("[r1] 明天 09:00：该交季度报告了")
    note = r.note()
    assert note.startswith("此刻：2026-11-17 周二 20:00") and "[r1] 明天 09:00：该交季度报告了" in note
    assert r.cancel("r2").startswith("取消了 [r2]") and "没有找到" in r.cancel("r2")
    # 存在磁盘上
    again = Reminders(tmp_path / "reminders.json", clock=clock)
    assert [x["id"] for x in again.pending()] == ["r1"]
    assert again.pending()[0]["said"] == "明天早上九点提醒我交季度报告"


def test_due_say_and_late(tmp_path):
    clock = Clock("2026-11-17 20:00")
    r = Reminders(tmp_path / "reminders.json", clock=clock)
    r.add("该交季度报告了", at="2026-11-18 09:00")
    r.add("喝水", in_minutes=60, repeat="daily")
    assert r.due() == []
    clock.t = ts("2026-11-18 09:00")
    assert sorted(x["what"] for x in r.due()) == sorted(["喝水", "该交季度报告了"])
    assert "此刻" in r.note() and "该交季度报告了" not in r.note()      # 到点了的不算“还没到点”
    item = next(x for x in r.due() if x["id"] == "r1")
    assert "晚了" not in r.prompt_for(item) and r.fallback_text(item) == "到点啦，该交季度报告了"
    clock.t = ts("2026-11-18 12:00")                                       # 电脑关着，晚了三小时
    assert "晚了 3 小时" in r.prompt_for(item) and r.fallback_text(item).startswith("抱歉晚了 3 小时")
    r.mark_said("r1", "报告交了没？")
    r.mark_said("r2", "喝口水")
    left = r.pending()
    assert [x["id"] for x in left] == ["r2"] and left[0]["due"] == ts("2026-11-18 21:00")
    assert "最近说过的" in r.list_text() and "该交季度报告了" in r.list_text()


# ---------------------------------------------------------------- 对话里定

@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_agent_sets_a_reminder_and_sees_the_time(settings):
    llm = MockLLM([call("set_reminder", what="该交季度报告了", at="2026-11-18 09:00", said="明天早上九点提醒我交季度报告"),
                   say("好，明早九点叫你～")])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.now = lambda: ts("2026-11-17 20:00")
    res = agent.chat("明天早上九点提醒我交季度报告")
    assert res.answer == "好，明早九点叫你～" and res.verification is None     # 记账类：不用检查员
    first = llm.calls[0][-1]["content"]
    assert "此刻：2026-11-17 周二 20:00" in first
    assert agent.reminders.pending()[0]["due"] == ts("2026-11-18 09:00")
    # 下一句：她知道自己答应过什么
    agent.llm = MockLLM([say("记着呢")])
    agent.chat("你明天要提醒我啥来着")
    assert "[r1] 明天 09:00：该交季度报告了" in agent.llm.calls[0][-1]["content"]


# ---------------------------------------------------------------- 到点开口

@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    return st, app


def test_when_due_she_says_it_in_her_own_words(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        st.agent.reminders.add("该交季度报告了", in_minutes=1, said="一会儿提醒我交报告")
        assert st.reminders_once(wait=True)["outcome"] == "idle"          # 还没到点
        item = st.agent.reminders._load()[0]
        item["due"] = time.time() - 1
        notes: list[str] = []
        st.desktop_notify = notes.append
        st.agent.llm = MockLLM([say("诶，季度报告该交啦，别忘了～")])
        r = st.reminders_once(wait=True)
        assert r["outcome"] == "said" and r["items"][0]["own"] is True
        prompt = st.agent.llm.calls[0][-1]["content"]
        assert "一会儿提醒我交报告" in prompt and "不是他发的" in prompt and "晚了" not in prompt
        assert notes == ["诶，季度报告该交啦，别忘了～"]
        h = c.get("/api/history").json()["messages"]
        assert h[-1]["content"] == "诶，季度报告该交啦，别忘了～" and h[-1]["proactive"]["reminder"] == "r1"
        feed = c.get("/api/feed?after=0").json()["items"]
        if st.sharer is not None:
            assert feed[-1]["text"] == "诶，季度报告该交啦，别忘了～" and feed[-1]["reminder"] is True
        assert st.agent.reminders.pending() == []
        assert st.reminders_once(wait=True)["outcome"] == "idle"          # 只说一次


def test_model_down_still_says_it(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        st.agent.reminders.add("吃药", in_minutes=1)
        st.agent.reminders._load()[0]["due"] = time.time() - 3 * 3600      # 电脑关了三小时

        class Down:
            def chat(self, *_a, **_k):
                raise httpx.ConnectError("连不上")
        st.agent.llm = Down()
        r = st.reminders_once(wait=True)
        assert r["items"][0] == {"id": "r1", "text": "抱歉晚了 3 小时——吃药", "own": False}
        assert st.agent.history[-1]["content"] == "抱歉晚了 3 小时——吃药"


def test_waits_while_she_is_answering(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        st.agent.reminders.add("喝水", in_minutes=1)
        st.agent.reminders._load()[0]["due"] = time.time() - 5
        st.busy = True
        assert st.reminders_once(wait=True)["outcome"] == "waiting"
        st.agent.reminders._load()[0]["due"] = time.time() - 300          # 等太久了：照样说
        st.agent.llm = MockLLM([say("喝口水歇一下")])
        assert st.reminders_once(wait=True)["outcome"] == "said"
        st.busy = False


# ---------------------------------------------------------------- 她自己想着要问的（自动整理替她记）

def test_followup_rules(tmp_path):
    clock = Clock("2026-11-17 20:00")
    r = Reminders(tmp_path / "reminders.json", clock=clock)
    assert r.add_followup("问问他面试怎么样了", "2026-11-20 20:00", "周五下午我要去面试") == ""
    assert r.pending()[0]["by"] == "keeper"
    assert r.add_followup("问问他面试结果", "2026-11-21 12:00", "周五下午我要去面试").startswith("和 [r1]")  # 同一件事
    assert r.add_followup("问问他看牙怎么样", "2026-11-20 21:00", "周五晚上去拔智齿") == "那天已经有一件想问的了"
    assert r.add_followup("问问考试", "2026-11-16 20:00", "昨天考试") == "时间已经过去了"
    assert r.add_followup("问问旅行", "2027-03-01 20:00", "明年三月去日本") == "太远了"
    assert r.add_followup("问问", "下周", "下周").startswith("看不懂")
    # 你让她提醒的事，她不再另外想着问
    r.add("该去拔智齿了", at="2026-11-22 14:00", said="周日下午两点提醒我去拔智齿")
    assert r.add_followup("问问他拔智齿疼不疼", "2026-11-22 20:00", "周日下午去拔智齿").startswith("和 [r2]")
    assert r.add_followup("问问搬家顺不顺利", "2026-11-23 20:00", "周一搬家") == ""
    assert r.add_followup("问问体检结果", "2026-11-24 20:00", "周二体检") == ""
    assert r.add_followup("问问比赛", "2026-11-25 20:00", "周三比赛") == "已经有 3 件想问的了"
    assert "（你自己想问的）" in r.list_text() and "（你自己想问的）" in r.note()


def test_keeper_writes_a_followup_only_from_the_users_words(settings):
    from yuandai.memory_keeper import MemoryKeeper
    rem = Reminders(settings.data_dir / "reminders.json")
    future = datetime.fromtimestamp(time.time() + 3 * 86400).strftime("%Y-%m-%d") + " 20:00"
    replies = [json.dumps({"memories": [], "follow_ups": [
                   {"at": future, "what": "问问他面试怎么样了", "evidence": "周五下午我要去字节面试"},
                   {"at": future, "what": "第二条不要", "evidence": "周五下午我要去字节面试"}]}, ensure_ascii=False),
               json.dumps({"memories": [], "follow_ups": [
                   {"at": future, "what": "问问他体检", "evidence": "我下周体检"}]}, ensure_ascii=False)]   # 原话里没有

    class LLM:
        def chat(self, messages, tools=None):
            assert "事后问问他" in messages[0]["content"]
            return {"role": "assistant", "content": replies.pop(0)}
    keeper = MemoryKeeper(FileMemoryService(settings.memory_file), settings.chat_log,
                          settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: LLM(), delay=0.05,
                          followups=lambda: rem)
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "user": "周五下午我要去字节面试，有点紧张", "assistant": "你可以的"},
                           ensure_ascii=False) + "\n")
    assert keeper.process_pending()["ok"]
    assert [(x["what"], x["by"]) for x in rem.pending()] == [("问问他面试怎么样了", "keeper")]
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "user": "好累", "assistant": "抱抱"}, ensure_ascii=False) + "\n")
    assert keeper.process_pending()["ok"]
    assert len(rem.pending()) == 1


def test_followup_she_may_decide_not_to_ask(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        rem = st.agent.reminders
        future = datetime.fromtimestamp(time.time() + 86400).strftime("%Y-%m-%d %H:%M")
        assert rem.add_followup("问问他面试怎么样了", future, "周五下午我要去面试") == ""
        assert rem.add_followup("问问他搬家顺不顺利", datetime.fromtimestamp(time.time() + 3 * 86400).strftime("%Y-%m-%d %H:%M"),
                                "下周一搬家") == ""
        for x in rem._load():
            x["due"] = time.time() - 1
        notes: list[str] = []
        st.desktop_notify = notes.append
        st.agent.llm = MockLLM([say("【不说】"), say("诶，面试怎么样啦？")])
        r = st.reminders_once(wait=True)
        assert [x["text"] for x in r["items"]] == ["", "诶，面试怎么样啦？"]
        assert "就只回答 【不说】" in st.agent.llm.calls[0][-1]["content"]
        assert notes == ["诶，面试怎么样啦？"]
        h = st.agent.history
        assert h[-1]["content"] == "诶，面试怎么样啦？" and "reminder" not in h[-1]["proactive"]
        feed = c.get("/api/feed?after=0").json()["items"]
        assert feed[-1]["reminder"] is False
        assert rem.pending() == [] and "最近说过的" in rem.list_text()


def test_followup_is_dropped_when_the_model_is_down(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        rem = st.agent.reminders
        rem.add_followup("问问他面试怎么样了", datetime.fromtimestamp(time.time() + 86400).strftime("%Y-%m-%d %H:%M"), "面试")
        rem._load()[0]["due"] = time.time() - 1

        class Down:
            def chat(self, *_a, **_k):
                raise httpx.ConnectError("连不上")
        st.agent.llm = Down()
        assert st.reminders_once(wait=True)["items"][0]["text"] == ""     # 不是答应过的事：不硬问
        assert st.agent.history == [] and rem.pending() == []


def test_a_promise_that_comes_out_as_tool_markup_is_never_sent_as_is(tmp_path):
    """2026-12-04：她答应到点说的话发出来是一串 <｜DSML｜function_calls>…（模型想直接开浏览器，可这会儿没给工具）。
    那串字剪掉、不发；她只能开口：再问一次，说的是人话。"""
    from yuandai.config import Settings
    from yuandai.models import OpenAICompatibleClient, Pacer
    from yuandai.reminders import PROMISE, compose
    clock = Clock("2026-12-04 19:00")
    r = Reminders(tmp_path / "reminders.json", clock=clock)
    r.add("帮他看看那家店的评价", in_minutes=30, said="八点我帮你看看那家店", by=PROMISE)
    clock.t += 31 * 60
    item = r.due()[0]
    markup = ("<｜DSML｜function_calls>\n<｜DSML｜invoke name=\"open_tools\">\n<｜DSML｜parameter name=\"name\" "
              "string=\"true\">browser</｜DSML｜parameter>\n</｜DSML｜invoke>\n</｜DSML｜function_calls>")
    answers = [markup, "八点啦～那家店的评价我现在帮你看？"]
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": answers.pop(0)}}]})

    class Agentish:
        history: list = []
        llm = OpenAICompatibleClient(Settings(base_url="http://m/v1"), transport=httpx.MockTransport(handler), pacer=Pacer())

        def system_prompt(self, query=""):
            return "你是远黛"
    text, _, own = compose(Agentish(), item, r)
    assert text == "八点啦～那家店的评价我现在帮你看？" and own and len(sent) == 2
    assert "用不了工具" in sent[1]["messages"][-1]["content"] and "tools" not in sent[1]
    # 再问还是只想去做：不发那串字（她自己答应的事，模型说不出话就不硬说）
    answers[:] = [markup, markup]
    assert compose(Agentish(), item, r)[:2] == ("", "")

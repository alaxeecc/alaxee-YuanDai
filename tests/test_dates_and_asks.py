"""记忆大考没过的两题（2026-11-28，18/20）：
1. “下周六”换成具体日期：9 月 3 日（周四）说的“下周六”，她两次都算成 9 月 5 日（这周六）。
   → 整理记忆和回答时都看日历（这周、下周每天几号）；没有歧义的说法（明天、下周六……）程序再对一遍。
2. 回答要简短：记得“回答简短”，还是写了 257 字。
   → 后台的模型把管长短的要求换成字数，回答前就知道这次写多少；写超了她自己回看时发现、出题练。
"""
from __future__ import annotations

import datetime as dt
import json
import time

import pytest

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.evolve import Evolver
from yuandai.memory import FileMemoryService, Memory, fix_relative_dates, format_memory_prompt, resolve_relative, week_calendar
from yuandai.memory_core import CoreIndex
from yuandai.memory_keeper import MemoryKeeper
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry


def ts(y, m, d, h=20):
    return time.mktime(dt.datetime(y, m, d, h).timetuple())


THU = ts(2026, 9, 3)          # 周四


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_calendar_lists_this_week_and_next_from_monday():
    cal = week_calendar(THU)
    assert cal.startswith("这周：周一 08-31") and "周六 09-05" in cal.split("；")[0]
    assert "下周：周一 09-07" in cal and "周六 09-12" in cal.split("；")[1]
    sun = week_calendar(ts(2026, 9, 6))                     # 周日还算这周
    assert sun.startswith("这周：周一 08-31") and "下周：周一 09-07" in sun


def test_resolve_only_unambiguous_relative_days():
    assert resolve_relative("下周六我要去釜山，明天先收拾", THU) == [("下周六", "2026-09-12"), ("明天", "2026-09-04")]
    assert resolve_relative("这周日、下下周一、后天、大后天", THU) == [
        ("这周日", "2026-09-06"), ("下下周一", "2026-09-14"), ("大后天", "2026-09-06"), ("后天", "2026-09-05")]
    assert resolve_relative("下个星期三", THU) == [("下个星期三", "2026-09-09")]
    assert resolve_relative("周六去釜山", THU) == []        # 单说“周六”有歧义，不管


def test_fix_dates_against_the_calendar():
    said = "下周六我要去釜山玩两天，从仁川坐 KTX 过去。"
    assert fix_relative_dates("用户 2026-09-05（周六）去釜山玩两天", said, THU) == "用户 2026-09-12（周六）去釜山玩两天"
    assert fix_relative_dates("用户9月5号去釜山", said, THU) == "用户9月12号去釜山"
    assert fix_relative_dates("用户下周六去釜山", said, THU) == "用户2026-09-12（周六）去釜山"
    assert fix_relative_dates("用户 2026-09-12（周六）去釜山", said, THU) == "用户 2026-09-12（周六）去釜山"
    # 拿不准的不动：原话里有好几个日子、记忆里写了好几个日期
    assert fix_relative_dates("用户 9月5日 去，9月6日 回", "这周六去，下周日回", THU) == "用户 9月5日 去，9月6日 回"
    assert fix_relative_dates("用户 2026-09-05 去釜山", "周六去釜山", THU) == "用户 2026-09-05 去釜山"
    # 星期跟着日期改
    assert fix_relative_dates("用户 2026-09-04（周五）面试", "下周三面试", THU) == "用户 2026-09-09（周三）面试"


class KeeperLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[0]["content"])
        return {"role": "assistant", "content": self.reply, "tool_calls": []}


def test_keeper_sees_the_calendar_and_wrong_dates_are_fixed(settings):
    mem = FileMemoryService(settings.memory_file)
    reply = json.dumps({"memories": [{"content": "用户 2026-09-05（周六）去釜山玩两天，从仁川坐 KTX", "kind": "plan",
                                      "said_by_user": True, "evidence": "下周六我要去釜山玩两天"}]}, ensure_ascii=False)
    llm = KeeperLLM(reply)
    keeper = MemoryKeeper(mem, settings.chat_log, settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: llm, delay=0.05)
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": THU, "user": "下周六我要去釜山玩两天，从仁川坐 KTX 过去。", "assistant": "好呀"},
                           ensure_ascii=False) + "\n")
    assert keeper.process_pending()["ok"]
    p = llm.prompts[0]
    assert "## 日历" in p and "2026-09-03 周四：这周：周一 08-31" in p and "周六 09-12" in p
    assert "釜山" not in p.split("## 已有的长期记忆")[0]        # 说明里不再带考题的答案当例子
    assert [m.content for m in mem.list_all()] == ["用户 2026-09-12（周六）去釜山玩两天，从仁川坐 KTX"]


def test_her_prompt_has_the_calendar(settings):
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.now = lambda: THU
    p = agent.system_prompt()
    assert "- 今天：2026-09-03（星期四）" in p and "- 日历（周一算一周的开始）：这周：周一 08-31" in p and "周六 09-12" in p


def test_length_asks_become_a_number_she_sees_every_time(tmp_path):
    mems = [Memory(id="a", content="用户希望回答简短，先说结论", kind="preference"),
            Memory(id="b", content="用户对花生过敏", kind="fact"),
            Memory(id="c", content="用户不喜欢表格", kind="preference")]
    idx = CoreIndex(tmp_path / "core.json")
    # 以前判断成“要求”、那时还没有字数的：补判一次
    idx._load()["items"].update(a={"core": True, "ask": True, "by": "model", "jv": 1}, b={"core": True, "ask": False, "by": "model", "jv": 1},
                                c={"core": True, "ask": True, "by": "model", "limit": 0, "jv": 1})   # jv：查过是不是垃圾（12-05）
    assert [m.id for m in idx.pending(mems)] == ["a"]

    class Judge:
        def __init__(self):
            self.prompt = ""

        def chat(self, messages, tools=None):
            self.prompt = messages[-1]["content"]
            return {"role": "assistant", "content": json.dumps(
                {"core": ["a", "b", "c"], "asks": ["a", "c"], "limits": {"a": 100, "c": "abc", "b": 80}}), "tool_calls": []}
    j = Judge()
    idx.classify(idx.pending(mems), lambda: j)
    assert "limits" in j.prompt and "80 到 120 字" in j.prompt
    assert idx.limits(mems) == {"a": 100} and idx.pending(mems) == []     # 不是要求的、看不懂的数都不收
    text = format_memory_prompt(mems, [], 3, asks=idx.asks(mems), limits=idx.limits(mems))
    tail = text.split("## 他对你的要求", 1)[1]
    assert "他希望回答简短，先说结论（照这条：这次回答 100 字以内" in tail and "不喜欢表格（照这条" not in tail


def test_turn_log_records_the_limit_and_going_over_is_noticed_by_herself(settings, tmp_path):
    mem = FileMemoryService(settings.memory_file)
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    agent.last_reply_limit = 100
    agent.log_turn("日语长音怎么写", "写 ou/uu。")
    rec = json.loads(settings.chat_log.read_text(encoding="utf-8").splitlines()[-1])
    assert rec.get("limit") is None                         # 没给 result（不是一轮任务）就不记成绩
    from yuandai.agent import RunResult
    agent.log_turn("日语长音怎么写", "写 ou/uu。", RunResult(answer="写 ou/uu。", status="completed"))
    rec = json.loads(settings.chat_log.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["limit"] == 100

    ev = Evolver(tmp_path / "ev", llm_getter=lambda: None)
    now = time.time()
    ev.observe([{"t": now - 30, "user": "长音怎么写", "assistant": "长" * 257, "status": "completed", "limit": 100},
                {"t": now - 20, "user": "那促音呢", "assistant": "短" * 120, "status": "completed", "limit": 100},   # 差一点不算
                {"t": now - 10, "user": "帮我查下文件", "assistant": "长" * 400, "status": "completed", "limit": 100,
                 "tool_calls": 3}], [])                                                                        # 做事的不算
    cands = ev._state()["candidates"]
    assert len(cands) == 1 and cands[0]["problem"] == "没做到他对回答长短的要求：要 100 字以内，这次写了 257 字"
    assert cands[0]["source"] == "self"


def test_daily_review_says_it_in_plain_words(tmp_path):
    class CaseMaker:
        def __init__(self):
            self.prompts = []

        def chat(self, messages, tools=None):
            self.prompts.append(messages[-1]["content"])
            return {"role": "assistant", "tool_calls": [], "content": json.dumps({
                "title": "长音简短答", "prompt": "日语的长音在罗马音里一般怎么写？", "memories": ["用户希望回答简短，先说结论"],
                "checks": [{"answer_max_chars": 100}], "reference": "一般写成 ou、uu，或者 ō、ū。"}, ensure_ascii=False)}
    cm = CaseMaker()
    ev = Evolver(tmp_path, llm_getter=lambda: cm)
    now = time.time()
    ev.observe([{"t": now - 30, "user": "日语的长音在罗马音里一般怎么写？", "assistant": "长" * 257, "status": "completed",
                 "limit": 100}], [])
    told = []
    rec = ev.daily_review(None, notify=told.append, now=now)
    assert rec["self_made"] == 1 and "回答长短" in cm.prompts[0]
    assert len(told) == 1 and "说得太长了" in told[0] and "客服" not in told[0]


def test_episode_summaries_do_not_keep_relative_days(settings):
    mem = FileMemoryService(settings.memory_file)
    reply = json.dumps({"episodes": [{"date": "2026-09-03", "summary": "用户说下周六和妹妹去釜山，远黛推荐了海云台"}]},
                       ensure_ascii=False)
    llm = KeeperLLM(reply)
    keeper = MemoryKeeper(mem, settings.chat_log, settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: llm, delay=0.05)
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": THU, "user": "下周六我要去釜山", "assistant": "海云台不错"}, ensure_ascii=False) + "\n")
    assert keeper.process_pending()["ok"]
    assert [m.content for m in mem.list_all()] == ["用户说2026-09-12（周六）和妹妹去釜山，远黛推荐了海云台"]

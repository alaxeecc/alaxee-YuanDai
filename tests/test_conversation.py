"""这次聊天的上下文（conversation.py）：最近的话原样带着，更早的话变成她记的笔记，不会凭空消失。"""
from __future__ import annotations

import time

import pytest

from yuandai import conversation as conv
from yuandai.agent import Agent
from yuandai.chats import ChatStore
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def turns(n: int, size: int = 20) -> list[dict]:
    out = []
    for i in range(n):
        out.append({"role": "user", "content": f"第{i}句" + "话" * size})
        out.append({"role": "assistant", "content": f"回{i}" + "嗯" * size})
    return out


class NoteLLM:
    def __init__(self, text="- 他说他的猫叫年糕，三岁\n- 我答应周五提醒他交房租"):
        self.text, self.prompts = text, []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[-1]["content"])
        return {"role": "assistant", "content": self.text, "tool_calls": []}


def test_short_chat_is_kept_whole():
    h = turns(5)
    earlier, recent = conv.split(h)
    assert earlier == [] and recent == h


def test_long_chat_keeps_recent_by_size_and_the_window_start_moves_in_steps():
    h = turns(40)
    earlier, recent = conv.split(h)
    assert len(recent) <= conv.RECENT_MAX and recent[0]["role"] == "user"
    assert earlier + recent == h
    assert len(earlier) % conv.STEP == 0
    # 再说一来一回：窗口开头多半不动（接口缓存能用上），更早那段是原来的延续
    e2, r2 = conv.split(h + turns(1))
    assert e2[:len(earlier)] == earlier
    # 很长的话：按字数少带几条，但至少两来两回
    big = turns(10, size=3000)
    e3, r3 = conv.split(big)
    assert len(r3) == conv.RECENT_MIN and e3 + r3 == big


def test_failed_turns_are_left_out():
    h = turns(2) + [{"role": "user", "content": "坏的", "failed": True}, {"role": "assistant", "content": "", "error": "x"}]
    earlier, recent = conv.split(h)
    assert all("坏的" not in m["content"] for m in recent)


def test_without_notes_the_old_lines_are_still_there_as_openings():
    notes = conv.EarlierNotes()
    earlier = turns(6)
    text = notes.block(earlier)
    assert text.startswith(conv.HEAD) and "他：第0句" in text and "我：回5" in text
    assert notes.block([]) == ""
    # 太多的时候留最近的、标出前面没记全
    many = turns(200, size=60)
    text = notes.block(many)
    assert "第199句" in text and "没记全" in text and len(text) < conv.CLIP_BUDGET + 300


def test_notes_are_written_in_background_and_then_used():
    llm = NoteLLM()
    notes = conv.EarlierNotes(lambda: llm)
    earlier = turns(6)
    assert notes.due(earlier)
    assert notes.refresh(earlier)
    assert "第0句" in llm.prompts[0] and "（还没有）" in llm.prompts[0]
    text = notes.block(earlier)
    assert "年糕" in text and "第0句" not in text          # 已经记进笔记的不再重复
    # 又滑出去两条：笔记 + 这两条的开头
    extra = [{"role": "user", "content": f"新话{i}"} if i % 2 == 0 else {"role": "assistant", "content": f"新答{i}"} for i in range(6)]
    more = earlier + extra[:2]
    text = notes.block(more)
    assert "年糕" in text and "只记了开头" in text
    assert not notes.due(more)                               # 才两条，不急着写
    # 下一次是在原笔记上并
    longer = earlier + extra
    assert notes.due(longer) and notes.refresh(longer)
    assert "年糕" in llm.prompts[1] and "第0句" not in llm.prompts[1] and "新话4" in llm.prompts[1]


def test_notes_from_another_chat_are_not_used():
    notes = conv.EarlierNotes(lambda: NoteLLM())
    a = turns(6)
    notes.refresh(a)
    b = [{"role": "user", "content": "别的聊天"}, {"role": "assistant", "content": "好"}] * 3
    text = notes.block(b)
    assert "年糕" not in text and "别的聊天" in text
    assert notes.due(b)


def test_failing_note_model_falls_back_quietly():
    class Broken:
        def chat(self, messages, tools=None):
            raise RuntimeError("断网")
    notes = conv.EarlierNotes(lambda: Broken())
    earlier = turns(6)
    assert notes.refresh(earlier) is False
    assert "第0句" in notes.block(earlier)
    empty = conv.EarlierNotes(lambda: NoteLLM(text=""))
    assert empty.refresh(earlier) is False and empty.upto == 0


def test_overlong_notes_are_cut_at_a_line():
    notes = conv.EarlierNotes(lambda: NoteLLM(text="\n".join(f"- 第{i}件事" + "很长" * 30 for i in range(60))))
    notes.refresh(turns(6))
    assert len(notes.notes) <= conv.NOTE_CHARS * 1.5 and notes.notes.startswith("- 第")


def test_agent_sends_recent_raw_and_earlier_as_notes(settings):
    llm = MockLLM([{"role": "assistant", "content": "记得，年糕。"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent._history.extend([{"role": "user", "content": "我的猫叫年糕"}, {"role": "assistant", "content": "好可爱"}] + turns(30))
    agent.chat("我的猫叫什么？")
    sent = llm.calls[0]
    convo = sent[1:-1]
    assert all("我的猫叫年糕" != m["content"] for m in convo)      # 最早那句不在原样的对话里了……
    assert "他：我的猫叫年糕" in sent[-1]["content"]                 # ……但在“前面说过的”里
    assert sent[-1]["content"].startswith("我的猫叫什么？")
    assert len(convo) > 12                                           # 比以前的 12 条带得多


def test_agent_writes_notes_after_a_turn_and_reset_clears(settings):
    llm = MockLLM([{"role": "assistant", "content": "好。"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    note = NoteLLM()
    agent.earlier.llm_getter = lambda: note
    agent._history.extend(turns(30))
    agent.chat("嗯")
    for _ in range(50):
        if agent.earlier.notes:
            break
        time.sleep(0.05)
    assert "年糕" in agent.earlier.notes and note.prompts
    agent.reset()
    assert agent.earlier.notes == ""


def test_notes_are_saved_with_the_chat(tmp_path):
    store = ChatStore(tmp_path / "chats")
    cid = ChatStore.new_id()
    store.save(cid, turns(2), {"notes": "- 年糕", "upto": 4, "sig": "abc"})
    assert store.read(cid)["earlier"]["notes"] == "- 年糕"
    store.save(cid, turns(3))                                         # 没给：保留原来的
    assert store.read(cid)["earlier"]["upto"] == 4
    store.save(cid, turns(3), {"notes": "", "upto": 0, "sig": ""})    # 空的：不存
    assert "earlier" not in store.read(cid)


# ---------- 时间：同一段聊天隔了一阵、隔了一夜 ----------

import datetime as dt  # noqa: E402


def at(d, h, mi=0):
    return time.mktime(dt.datetime(2026, 11, d, h, mi).timetuple())


def test_gap_and_new_day_are_marked_with_absolute_time():
    h = [{"role": "user", "content": "明天上午面试", "t": at(27, 21, 0)},
         {"role": "assistant", "content": "加油", "t": at(27, 21, 1)},
         {"role": "user", "content": "我先去洗澡", "t": at(27, 21, 5)},          # 才隔几分钟：不标
         {"role": "assistant", "content": "去吧", "t": at(27, 21, 5)},
         {"role": "user", "content": "回来了", "t": at(28, 8, 30)},               # 隔了一夜：标
         {"role": "assistant", "content": "早", "t": at(28, 8, 31)}]
    out = conv.stamped(h, now=at(28, 8, 40))
    assert out[0]["content"] == "〔11-27 周五 21:00〕明天上午面试"              # 第一句是昨天的：标
    assert out[2]["content"] == "我先去洗澡"
    assert out[4]["content"] == "〔11-28 周六 08:30〕回来了"
    assert out[1]["content"] == "加油" and h[0]["content"] == "明天上午面试"     # 她的话不标；原来的不改
    # 刚开始聊的：第一句不标（没什么可说的）
    fresh = conv.stamped(h[:2], now=at(27, 21, 3))
    assert fresh[0]["content"] == "明天上午面试"
    # 以前没记时间的话：照旧
    assert conv.stamped(turns(2), now=at(28, 9)) == turns(2)


def test_gap_note_says_how_long_and_warns_about_old_relative_days():
    h = [{"role": "user", "content": "明天上午面试", "t": at(27, 21, 0)},
         {"role": "assistant", "content": "加油", "t": at(27, 21, 1)}]
    assert conv.gap_note(h, at(27, 21, 10)) == ""
    same_day = conv.gap_note(h, at(27, 23, 30))
    assert "隔了 2 小时" in same_day and "别当成现在" not in same_day
    next_day = conv.gap_note(h, at(28, 8, 30))
    assert "11-27 周五 21:01" in next_day and "别当成现在" in next_day
    assert conv.gap_note(turns(2), at(28, 9)) == ""
    # 她主动说的话也算一句（时间在 proactive.t）
    h2 = h + [{"role": "assistant", "content": "早呀", "proactive": {"t": at(28, 8, 20)}}]
    assert "10 分钟" not in conv.gap_note(h2, at(28, 8, 25)) and conv.gap_note(h2, at(28, 8, 25)) == ""


def test_notes_dialog_is_split_by_day():
    llm = NoteLLM()
    notes = conv.EarlierNotes(lambda: llm)
    h = [{"role": "user", "content": "明天面试", "t": at(27, 21)}, {"role": "assistant", "content": "加油", "t": at(27, 21)},
         {"role": "user", "content": "面完了", "t": at(28, 12)}, {"role": "assistant", "content": "怎么样", "t": at(28, 12)}]
    notes.refresh(h)
    p = llm.prompts[0]
    assert "（11-27 周五）\n他：明天面试" in p and "（11-28 周六）\n他：面完了" in p and "换成具体日期" in p


def test_agent_records_time_and_tells_her_after_a_night(settings):
    llm = MockLLM([{"role": "assistant", "content": "加油！"}, {"role": "assistant", "content": "早，今天面试加油。"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    clock = {"t": at(27, 21)}
    agent.now = lambda: clock["t"]
    agent.chat("明天上午面试")
    assert agent.history[0]["t"] == at(27, 21) and agent.history[1]["t"] == at(27, 21)
    clock["t"] = at(28, 8, 30)
    agent.chat("早")
    sent = llm.calls[1]
    assert sent[1]["content"].startswith("〔11-27 周五 21:00〕明天上午面试\n\n【此刻的背景")   # 当时附的背景原样跟着
    assert sent[1] == {**llm.calls[0][1], "content": "〔11-27 周五 21:00〕" + llm.calls[0][1]["content"]} \
        or sent[1]["content"].endswith(llm.calls[0][1]["content"].split("\n\n", 1)[1])
    bg = sent[-1]["content"]
    assert bg.startswith("〔程序记录：你上一句回答前没用工具〕\n〔11-28 周六 08:30〕早\n\n【此刻的背景")     # 隔了一夜：这句现在就标上时间，下一句不用改它
    assert "此刻：2026-11-28 周六 08:30\n他这句话离上一句隔了" in bg and "别当成现在" in bg


def test_when_she_speaks_up_yesterday_is_not_just_now():
    h = [{"role": "assistant", "content": "早呀", "proactive": {"t": at(27, 20)}},
         {"role": "user", "content": "明天上午面试", "t": at(27, 21)},
         {"role": "assistant", "content": "加油", "t": at(27, 21, 1)},
         {"role": "user", "content": "坏的", "failed": True, "t": at(27, 21, 2)},
         {"role": "assistant", "content": "出错了", "error": True, "t": at(27, 21, 2)}]
    ctx = conv.short_context(h, at(28, 9))
    assert ctx == [{"role": "user", "content": "〔11-27 周五 21:00〕明天上午面试"}, {"role": "assistant", "content": "加油"}]
    note = conv.gap_note(h, at(28, 9), proactive=True)
    assert note.startswith("你们上一句话是 12 小时前（11-27 周五 21:01）") and "别当成现在" in note


def test_reminder_prompt_carries_the_time(settings):
    from yuandai.reminders import Reminders, compose
    llm = MockLLM([{"role": "assistant", "content": "面试加油！"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.now = lambda: at(28, 8, 30)
    agent._history.extend([{"role": "user", "content": "明天上午面试", "t": at(27, 21)},
                           {"role": "assistant", "content": "加油", "t": at(27, 21)}])
    rem = Reminders(settings.data_dir / "r.json", clock=agent.now)
    item = {"id": "r1", "what": "提醒他面试", "due": at(28, 8, 30), "created_at": at(27, 21)}
    text, _, _ = compose(agent, item, rem, timeout=5)
    sent = llm.calls[0]
    assert sent[1]["content"].startswith("〔11-27 周五 21:00〕") and "不是“刚才”" in sent[-1]["content"]

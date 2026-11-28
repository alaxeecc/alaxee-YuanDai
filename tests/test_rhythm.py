"""他的作息（rhythm.py）：按他来找她的时间算规律，用在背景、“这么晚还没睡”、挑问候的时间、她自己过日子。"""
from __future__ import annotations

import datetime as dt
import json
import time

import pytest

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.rhythm import Rhythm, compute, describe, unusual, windows_text
from yuandai.tools import ToolRegistry


def ts(s: str) -> float:
    return dt.datetime.strptime(s, "%Y-%m-%d %H:%M").timestamp()


def schedule(end: str = "2026-11-27", days: int = 28) -> list[float]:
    """一个上班族：工作日 12:30 午休说两句、20:00 到 00:30 聊；周末 11:00 到 23:30。"""
    out = []
    last = dt.datetime.strptime(end, "%Y-%m-%d")
    for i in range(days):
        d = last - dt.timedelta(days=i)
        if i % 9 == 4:            # 偶尔一天没来
            continue
        if d.weekday() < 5:
            stamps = [d.replace(hour=12, minute=30), d.replace(hour=20, minute=5), d.replace(hour=22),
                      d.replace(hour=23, minute=40), d + dt.timedelta(days=1, minutes=30)]       # 00:30
        else:
            stamps = [d.replace(hour=11), d.replace(hour=15), d.replace(hour=21), d.replace(hour=23, minute=30)]
        out += [s.timestamp() for s in stamps]
    return out


def test_pattern_of_a_working_person():
    now = ts("2026-11-28 14:00")      # 周六下午
    p = compute(schedule(), now)
    assert p is not None and set(p.groups) == {"weekday", "weekend"}
    wd, we = p.groups["weekday"], p.groups["weekend"]
    text = describe(p)
    assert "## 他的作息" in text and "最近 28 天里有" in text
    assert "工作日：一般 12:30 前后第一次来，最晚一般到 00:30 左右" in text
    assert "周末：一般 11:00 前后第一次来，最晚一般到 23:30 左右" in text
    assert "12–13 点" in wd.windows() and "20–01 点" in wd.windows()          # 午休、晚上；过了零点还算前一天
    assert "11–12 点" in we.windows()
    assert windows_text(p).startswith("工作日常在 ")
    assert "别跟他说你在留意" in text


def test_too_few_days_says_nothing():
    now = ts("2026-11-28 14:00")
    assert compute(schedule(days=4), now) is None
    assert describe(None) == "" and windows_text(None) == "" and unusual(None, now) == ("", "")


def test_unusually_late_or_early_only_once_a_day(tmp_path):
    log = tmp_path / "chat.jsonl"
    log.write_text("".join(json.dumps({"t": t, "user": "在吗", "assistant": "在"}) + "\n" for t in schedule()),
                   encoding="utf-8")
    clock = {"now": ts("2026-11-28 03:10")}         # 周五夜里（还算周五）三点多
    r = Rhythm(log, clock=lambda: clock["now"])
    note = r.note_now()
    assert "03:10" in note and "晚不少" in note and "00:30" in note
    clock["now"] = ts("2026-11-28 03:40")
    assert r.note_now() == ""                         # 同一天不再说
    assert unusual(r.pattern(), ts("2026-11-26 21:00")) == ("", "")      # 平时的时候：不算
    kind, early = unusual(r.pattern(), ts("2026-11-26 07:00"))           # 工作日早上 7 点
    assert kind == "early" and "12:30" in early
    # 聊天记录没有或坏了：什么都不说，也不出错
    assert Rhythm(tmp_path / "none.jsonl").describe() == ""


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_agent_background_and_late_night_note(settings):
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    settings.chat_log.write_text("".join(json.dumps({"t": t, "user": "嗯", "assistant": "嗯"}) + "\n" for t in schedule()),
                                 encoding="utf-8")
    seen = []

    class LLM(MockLLM):
        def chat(self, messages, tools=None):
            seen.append(messages[-1]["content"])
            return {"role": "assistant", "content": "怎么还没睡呀", "tool_calls": []}
    agent = Agent(settings, LLM([]), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.now = lambda: ts("2026-11-28 03:10")
    assert "## 他的作息" in agent.dynamic_context("你好")
    agent.chat("睡不着")
    assert "比他平时晚不少" in seen[0] and "## 他的作息" in seen[0]
    agent.chat("还是睡不着")
    assert "比他平时晚不少" not in seen[-1]           # 这一天已经提醒过


def test_keeper_picks_times_when_he_is_usually_around(settings):
    from yuandai.memory_keeper import MemoryKeeper
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"t": t, "user": "嗯", "assistant": "嗯"}) for t in schedule(end=time.strftime("%Y-%m-%d"))]
    settings.chat_log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    prompts = []

    class LLM:
        def chat(self, messages, tools=None):
            prompts.append(messages[0]["content"])
            return {"role": "assistant", "content": "{}"}
    keeper = MemoryKeeper(FileMemoryService(settings.memory_file), settings.chat_log,
                          settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: LLM(), delay=0.05)
    keeper.rewind() if hasattr(keeper, "rewind") else None
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "user": "周五要面试", "assistant": "加油"}, ensure_ascii=False) + "\n")
    assert keeper.process_pending()["ok"]
    assert "他平时常在的时候" in prompts[-1] and "at 尽量挑他多半在的时候" in prompts[-1]

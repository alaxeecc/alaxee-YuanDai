"""记忆里的日子离今天多远（memory.when_note）：过去了的计划别再说成“你要去”。"""
from __future__ import annotations

import datetime as dt
import time

from yuandai.memory import Memory, format_memory_prompt, when_note


def at(y, m, d, h=12):
    return time.mktime(dt.datetime(y, m, d, h).timetuple())


def mem(text, kind="plan", made=(2026, 9, 3)):
    return Memory(id="m1", content=text, kind=kind, created_at=at(*made))


def test_plan_dates_are_counted_from_today():
    m = mem("用户 2026-09-12（周六）去釜山玩两天")
    assert when_note(m, at(2026, 9, 3)) == "（还有 9 天）"
    assert when_note(m, at(2026, 9, 11)) == "（就是明天）"
    assert when_note(m, at(2026, 9, 12)) == "（就是今天）"
    assert when_note(m, at(2026, 9, 13)) == "（那天是昨天）"
    assert when_note(m, at(2026, 9, 20)) == "（那天已经过去 8 天）"


def test_chinese_dates_ranges_and_year_rollover():
    assert when_note(mem("用户9月12日到9月14日去釜山"), at(2026, 9, 13)) == "（就是明天）"     # 按最后一天
    assert when_note(mem("用户2027年1月5号考雅思"), at(2026, 12, 30)) == "（还有 6 天）"
    # 12 月记下的“1月5日”：是下一年
    assert when_note(mem("用户1月5日考雅思", made=(2026, 12, 10)), at(2026, 12, 30)) == "（还有 6 天）"
    assert when_note(mem("用户在准备考研"), at(2026, 9, 3)) == ""
    assert when_note(mem("用户 2026-13-45 不是日子"), at(2026, 9, 3)) == ""


def test_yearly_days_count_to_the_next_one():
    b = mem("用户的生日是3月5日", kind="fact")
    assert when_note(b, at(2026, 3, 4)) == "（就是明天）"
    assert when_note(b, at(2026, 3, 6)) == "（下一次还有 364 天）"
    assert when_note(mem("用户和苏晴的纪念日是 2024-11-30", kind="fact"), at(2026, 11, 28)) == "（下一次还有 2 天）"


def test_episodes_and_lessons_are_not_marked():
    assert when_note(mem("用户 2026-09-12 去釜山", kind="episode"), at(2026, 9, 20)) == ""
    assert when_note(mem("约 9月12日 这种时间先确认", kind="lesson"), at(2026, 9, 20)) == ""


def test_prompt_shows_the_note_only_when_now_is_given():
    m = mem("用户 2026-09-12（周六）去釜山玩两天")
    with_now = format_memory_prompt([m], [], 1, now=at(2026, 9, 20))
    assert "去釜山玩两天（那天已经过去 8 天）" in with_now and "过去了的计划别再说成要去做" in with_now
    assert "已经过去" not in format_memory_prompt([m], [], 1)

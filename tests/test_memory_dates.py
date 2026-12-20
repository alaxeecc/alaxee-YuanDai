"""记忆里的日子离今天多远（memory.when_note）：过去了的计划别再说成“你要去”。"""
from __future__ import annotations

import datetime as dt
import time

from yuandai.memory import Memory, format_memory_prompt, plan_date_passed, when_note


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


def test_range_ending_in_a_bare_day_uses_the_same_month():
    for text in ('9月12日到14日出差', '2026年9月12号 至 14号', '9月12日—14日'):
        m = mem(text)
        assert when_note(m, at(2026, 9, 13)) == '（就是明天）'
        assert [plan_date_passed(m, at(2026, 9, d)) for d in (12, 13, 14, 15)] == [False, False, False, True]
    assert when_note(mem('1月2日到5日', made=(2026, 12, 10)), at(2027, 1, 5)) == '（就是今天）'
    assert when_note(mem('9月30日到10月2日'), at(2026, 10, 2)) == '（就是今天）'
    assert when_note(mem('9月12日到14点'), at(2026, 9, 12)) == '（就是今天）'
    for end in ('31日', '2日'):
        assert not plan_date_passed(mem('9月12日到' + end), at(2026, 9, 15))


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


# ---------- 说到以前的哪天：“上周三我们聊了什么” ----------
import json  # noqa: E402

from yuandai.memory import past_ranges, select_episodes  # noqa: E402
from yuandai.memory_tools import search_chats  # noqa: E402

SAT = at(2026, 11, 28)        # 周六


def ranges(q):
    return [(s.isoformat(), e.isoformat()) for s, e, _w in past_ranges(q, SAT)]


def test_past_day_phrases():
    assert ranges("上周三我们聊了什么") == [("2026-11-18", "2026-11-18")]
    assert ranges("这周一") == [("2026-11-23", "2026-11-23")]
    assert ranges("上上周五") == [("2026-11-13", "2026-11-13")]
    assert ranges("前天说的那本书") == [("2026-11-26", "2026-11-26")]
    assert ranges("大前天") == [("2026-11-25", "2026-11-25")]
    assert ranges("3天前") == ranges("三天前") == [("2026-11-25", "2026-11-25")]
    assert ranges("上周") == [("2026-11-16", "2026-11-22")]
    assert ranges("这周") == [("2026-11-23", "2026-11-28")]
    assert ranges("上个月 日语") == [("2026-10-01", "2026-10-31")]
    assert ranges("9月5号") == ranges("2026-09-05") == [("2026-09-05", "2026-09-05")]
    assert ranges("1月20日") == [("2026-01-20", "2026-01-20")]        # 没写年份、在以后一个多月：去年那天
    assert ranges("5号那天") == [("2026-11-05", "2026-11-05")]
    assert ranges("30号") == [("2026-10-30", "2026-10-30")]           # 这个月还没到：上个月
    # 不是日子的
    assert ranges("坐5号线") == [] and ranges("做 3-5 道题") == [] and ranges("周六去") == []


def test_episodes_of_the_day_he_asks_about_are_in_the_prompt():
    eps = [Memory(id=f"e{i}", content=f"第{i}天：聊了一些日常琐事" + "很长" * 40, kind="episode",
                  created_at=at(2026, 11, 1) + i * 86400) for i in range(27)]
    eps[17].content = "用户问日语入门书，远黛推荐了《大家的日语》，用户决定买"       # 11-18 上周三
    chosen = {m.id for m in select_episodes(eps, "上周三我们聊了什么", now=SAT)}
    assert "e17" in chosen
    assert "e17" not in {m.id for m in select_episodes(eps, "上周三我们聊了什么")}   # 以前：没有关键词就挑不中


def write_log(path, recs):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for t, u, a in recs:
            f.write(json.dumps({"t": t, "user": u, "assistant": a}, ensure_ascii=False) + "\n")


def test_search_chats_by_day(tmp_path):
    log = tmp_path / "chat.jsonl"
    write_log(log, [(at(2026, 11, 18, 20), "推荐本日语入门书", "《大家的日语》初级"),
                    (at(2026, 11, 18, 21), "好，我买这本", "嗯嗯"),
                    (at(2026, 11, 20, 20), "日语难吗", "开头不难"),
                    (at(2026, 11, 26, 9), "今天面试", "加油")])
    out = search_chats(log, "上周三我们聊了什么", now=SAT)
    assert "上周三的聊天（共 2 轮" in out and "大家的日语" in out and "面试" not in out and "开头不难" not in out
    # 日子 + 关键词：只在那几天里找
    out = search_chats(log, "上周 日语", now=SAT)
    assert "大家的日语" in out and "开头不难" in out and "面试" not in out
    assert "没有聊天记录" in search_chats(log, "上上周三", now=SAT)
    # 不带日子：和以前一样
    assert "加油" in search_chats(log, "面试", now=SAT)


def test_search_chats_long_day_is_trimmed(tmp_path):
    log = tmp_path / "chat.jsonl"
    write_log(log, [(at(2026, 11, 27, 8) + i * 60, f"第{i}句", "嗯") for i in range(30)])
    out = search_chats(log, "昨天", now=SAT)
    assert "共 30 轮" in out and "第0句" in out and "第29句" in out and "中间还有 18 轮" in out and "第15句" not in out

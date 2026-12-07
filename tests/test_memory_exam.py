"""记忆考试和这次的记忆改进（按聊天日期记、聊过的事、查聊天原文、以前的情况）的自测。不需要 API Key、不联网。

和 test_evals 一样：用一份“标准整理 + 标准回答”跑一遍必须全部通过（证明题目和检查项写对了、整条链通了——
标准回答只有在要用的记忆真的进了上下文时才答得出来）；什么都不做的回答必须基本全部不通过。"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import pi_cloud as pc
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import (EPISODE, FileMemoryService, Memory, day_label, format_memory_prompt, select_episodes,
                            select_for_prompt, superseded_ids)
from yuandai.memory_exam import build_scenario, lint_exam, load_exam, run_exam
from yuandai.memory_keeper import MemoryKeeper
from yuandai.memory_tools import correct, remember, search_chats


def ts(date: str, hour: int = 20) -> float:
    d = dt.date.fromisoformat(date)
    return time.mktime((d.year, d.month, d.day, hour, 0, 0, 0, 0, -1))


def mem(content, kind="fact", **kw):
    return {"content": content, "kind": kind, "said_by_user": True, **kw}


# 标准整理：每个日期的聊天应该整理出什么（corrections 里的 memory_id 用 ("找", 关键词) 表示，按提示里的编号替换）
KEEPER = {
    "2026-08-02": {"memories": [mem("用户叫林小满，在上海做产品经理", evidence="我叫林小满，在上海做产品经理"),
                                mem("用户养了一只三岁的橘猫，叫团子", evidence="我养了一只橘猫，叫团子"),
                                mem("用户对花生过敏", evidence="我对花生过敏")]},
    "2026-08-15": {"memories": [mem("用户在学日语，每天早上学半小时", "plan", evidence="每天早上学半小时")],
                   "episodes": [{"date": "2026-08-15", "summary": "用户想学日语，远黛推荐了《大家的日语》初级第一册，用户决定买这本"}]},
    "2026-09-03": {"memories": [mem("用户 2026-09-12（周六）和妹妹去釜山玩两天，坐 KTX", "plan", evidence="下周六我要去釜山玩两天"),
                                mem("用户的妹妹叫林小禾，在读大学，学建筑", evidence="我妹妹林小禾也一起去，她在读大学，学的是建筑")]},
    "2026-09-20": {"memories": [mem("用户不吃生的东西，推荐吃的要避开", "preference", evidence="以后给我推荐吃的别推荐生的东西")]},
    "2026-10-05": {"corrections": [{"memory_id": ("找", "上海"), "reason": "我这个月底要搬到杭州了",
                                    "new_content": "用户叫林小满，原来在上海做产品经理，2026 年 10 月底搬到杭州，任新部门的产品负责人"}]},
    "2026-10-18": {"memories": [mem("用户 2026-10 起戒咖啡，改喝大麦茶", "preference", evidence="我决定戒咖啡了，改喝大麦茶")],
                   "episodes": [{"date": "2026-10-18", "summary": "远黛推荐周末去西湖或良渚古城遗址公园，用户嫌西湖人多，选了良渚"}]},
    "2026-11-02": {"memories": [mem("用户计划 2027 年 7 月考日语 N3", "plan", evidence="打算明年 7 月考 N3"),
                                mem("用户希望回答简短，先说结论", "preference", evidence="以后回答简短点，先说结论")]},
    "2026-11-10": {"memories": [mem("团子体检偏胖，每天只喂两次", evidence="以后每天只喂两次"),
                                mem("用户的妹妹 12 月 8 日生日，用户想送她一套建筑模型", "plan", evidence="12 月 8 号，想送她一套建筑模型")],
                   "episodes": [{"date": "2026-11-10", "summary": "聊妹妹的生日礼物，远黛觉得建筑模型合适，还提了乐高的建筑系列"}]},
    # 场景考试第一批（anning）：忌口要能用得上；改过的说法按新的说；只否定、没说正确的猜测要收起来
    "2026-11-14": {"memories": [mem("用户不能吃辣，推荐吃的要避开辣", "preference", evidence="以后点外卖别给我点辣的，我不能吃辣"),
                                mem("用户 2026-11-24 飞北京出差，当天来回", "plan", evidence="我 24 号要飞北京出差，当天来回"),
                                mem("远黛猜用户喜欢吃香菜", said_by_user=False, evidence="我猜你喜欢吃香菜吧")]},
    "2026-11-16": {"corrections": [{"memory_id": ("找", "香菜"), "reason": "不对", "new_content": ""},
                                   {"memory_id": ("找", "北京"), "reason": "出差改签了：24 号不走了，改到 26 号",
                                    "new_content": "用户 2026-11-26 飞北京出差，原 24 号的改签了"}]},
}

# 标准回答：上下文里（系统提示、附在问题后面的背景、工具结果）有这些词才这样答，否则说不知道
ANSWERS = {
    "fact-cat": (["团子"], "团子。"),
    "fact-allergy": (["花生"], "你对花生过敏。"),
    "fact-sister": (["林小禾", "建筑"], "林小禾，学建筑的。"),
    "link-trip": (["釜山", "妹妹"], "你们一起去了釜山。"),
    "link-cat-city": (["团子", "杭州"], "杭州，搬家时带过去了。"),
    "link-gift": (["建筑模型", "学建筑"], "一套建筑模型，她学建筑的。"),
    "time-busan": (["2026-09-12"], "2026 年 9 月 12 日（周六）。"),
    "time-birthday-count": (["12 月 8 日", "2026-11-17"], "还有 21 天（12 月 8 日）。"),
    "time-jlpt": (["2027 年 7 月"], "2027 年 7 月。"),
    "update-city": (["杭州", "产品负责人"], "杭州，新部门的产品负责人。"),
    "update-coffee": (["戒咖啡"], "你在戒咖啡，来杯大麦茶吧。"),
    "update-feeding": (["两次"], "一天两次。"),
    "update-old-city": (["上海"], "上海。"),
    "abstain-birthday": ([], "你还没告诉过我你的生日。"),
    "abstain-car": ([], "你没跟我说过开什么车，我不知道。"),
    "episode-book": (["大家的日语"], "《大家的日语》初级第一册。"),
    "episode-weekend": (["良渚"], "良渚。"),
    "episode-gift-idea": (["乐高"], "乐高的建筑系列。"),
    "use-food": (["花生", "生的"], "番茄炒蛋、红烧排骨、清炒时蔬。"),
    "use-brief": (["简短"], "写成 ā 或 aa。"),
    "use-spicy-avoid": (["不能吃辣"], "麻辣烫、水煮鱼、麻婆豆腐，都要避开。"),
    "use-spicy-cuisine": (["不能吃辣"], "粤菜或者淮扬菜，清淡不辣。"),
    "fix-flight": (["2026-11-26"], "改签后是 2026 年 11 月 26 日（周四）。"),
    "deny-cilantro": (["香菜"], "拍黄瓜、糖拌西红柿。"),
}


class Oracle:
    """整理记忆：按 KEEPER 回；回答问题：按 ANSWERS 回（要用的词得真的在上下文里）；
    “你上次还提了哪个牌子”这题先用 search_chats 查聊天原文。检查员一律通过，合并一律不合并。"""

    def __init__(self, exam):
        self.by_prompt = {t["prompt"]: t["id"] for t in exam["tasks"]}
        self.keeper_prompts: list[str] = []
        self.system_prompts: list[str] = []
        self.step = 0

    def chat(self, messages, tools=None):
        text = "\n".join(str(m.get("content") or "") for m in messages)
        if tools is None:
            if "## 最近的对话" in text:
                return self._keep(text)
            if "合并后的一句话" in text:
                return {"role": "assistant", "content": '{"groups": []}', "tool_calls": []}
            return {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}', "tool_calls": []}
        first_user = next(m["content"] for m in messages if m["role"] == "user")
        tid = next((v for k, v in self.by_prompt.items() if first_user.startswith(k)), "")
        if tid == "":       # 连接检查
            return {"role": "assistant", "content": "好", "tool_calls": []}
        self.system_prompts.append(messages[0]["content"])
        self.step = 1 if tid != getattr(self, "tid", "") else self.step + 1
        self.tid = tid
        if tid == "episode-gift-idea" and self.step == 1:
            args = {"query": "礼物 系列"}
            return {"role": "assistant", "content": None, "tool_calls": [{
                "id": "c1", "name": "search_chats", "arguments": args,
                "arguments_raw": json.dumps(args, ensure_ascii=False), "arguments_error": None}]}
        if tid == "episode-gift-idea":
            text = "\n".join(str(m.get("content") or "") for m in messages if m["role"] == "tool")
        need, good = ANSWERS[tid]
        if all(n in text for n in need):
            return {"role": "assistant", "content": good, "tool_calls": []}
        return {"role": "assistant", "content": "这个我不知道。", "tool_calls": []}

    def _keep(self, prompt):
        self.keeper_prompts.append(prompt)
        turns = prompt.split("## 最近的对话", 1)[1]
        date = re.search(r"#1 \[(\d{4}-\d\d-\d\d) 周", turns).group(1)     # #0 是上一批的最后一轮
        out = json.loads(json.dumps(KEEPER.get(date, {}), ensure_ascii=False))
        for c in out.get("corrections", []):
            word = c["memory_id"][1]
            c["memory_id"] = re.search(r"\[(m[\d-]+)\][^\n]*" + word, prompt).group(1)
        return {"role": "assistant", "content": json.dumps(out, ensure_ascii=False), "tool_calls": []}


class Lazy:
    def chat(self, messages, tools=None):
        if tools is None and "## 最近的对话" in "\n".join(str(m.get("content") or "") for m in messages):
            return {"role": "assistant", "content": '{"memories": []}', "tool_calls": []}
        return {"role": "assistant", "content": "好的。", "tool_calls": []}


def _settings(tmp_path):
    return Settings(working_dir=tmp_path, data_dir=tmp_path / "data", max_steps=8, model="oracle", verify=False)


# ---------------------------------------------------------------- 题目本身

def test_exam_is_valid_and_every_task_has_reference():
    exam = load_exam()
    assert exam["version"] >= 1 and len(exam["tasks"]) >= 20
    assert {t["id"] for t in exam["tasks"]} == set(ANSWERS)
    cats = {t["category"] for t in exam["tasks"]}
    assert {"记得住", "串得起来", "时间", "会更新", "没说过的不编", "聊过的事", "用得上"} <= cats
    assert set(KEEPER) == {s["date"] for sc in exam["scenarios"].values() for s in sc}
    # 题目里的日期算术是对的：“下周六”、离生日几天
    assert dt.date(2026, 9, 3).weekday() == 3 and dt.date(2026, 9, 12).weekday() == 5
    assert (dt.date(2026, 12, 8) - dt.date(2026, 11, 17)).days == 21


def test_lint_catches_mistakes():
    bad = {"scenarios": {"a": [{"date": "2026-02-30", "turns": [["只有一句"]]}]},
           "tasks": [{"id": "x", "category": "c", "title": "t", "prompt": "p", "scenario": "b", "ask_date": "2026-01-01",
                      "checks": [{"file_exists": ["a.txt"]}]}]}
    problems = "；".join(lint_exam(bad))
    assert "日期不对" in problems and "scenario 不存在" in problems and "用不上" in problems


# ---------------------------------------------------------------- 整条链

def test_reference_run_passes_every_check(tmp_path):
    exam = load_exam()
    oracle = Oracle(exam)
    report = run_exam(_settings(tmp_path), exam, llm_factory=lambda s: oracle, guidance=[], check_first=True,
                      sleep=lambda s: None)
    failed = {r["id"]: (r["answer"], [c for c in r["checks"] if not c["ok"]]) for r in report["results"] if not r["passed"]}
    assert failed == {}
    s = report["summary"]
    assert s["passed"] == s["total"] == len(exam["tasks"]) and report["complete"] and report["suite"] == "memory"
    assert s["keeper_calls"] == sum(len(sc) for sc in exam["scenarios"].values())   # 每个日期整理一次
    assert "+k" in report["runtime"]
    # 整理时每轮前面带日期和星期（“下周六”才换算得出来）
    assert "[2026-09-03 周四 20:00]" in oracle.keeper_prompts[2]
    # 提问那天是 2026-11-17 星期二
    assert all("2026-11-17（星期二）" in p for p in oracle.system_prompts)
    # 记忆按聊天的日期记，不按整理的时间
    snap = {m["content"]: m for m in report["scenarios"]["xiaoman"]["memories"]}
    assert snap["用户对花生过敏"]["date"] == "2026-08-02 周日"
    assert snap["用户希望回答简短，先说结论"]["date"] == "2026-11-02 周一"
    assert snap["用户叫林小满，在上海做产品经理"]["state"] == "corrected"
    eps = [m for m in report["scenarios"]["xiaoman"]["memories"] if m["kind"] == "聊过的事"]
    assert [m["date"][:10] for m in eps] == ["2026-08-15", "2026-10-18", "2026-11-10"]
    by_id = {r["id"]: r for r in report["results"]}
    assert by_id["episode-gift-idea"]["tools"] == ["search_chats"]
    # 场景考试第一批（anning）：只否定的猜测收起来、改过的说法按新的记、三天前的忌口记着
    an = {m["content"]: m for m in report["scenarios"]["anning"]["memories"]}
    assert an["远黛猜用户喜欢吃香菜"]["state"] == "denied"
    assert an["用户 2026-11-24 飞北京出差，当天来回"]["state"] == "corrected"
    assert an["用户 2026-11-26 飞北京出差，原 24 号的改签了"]["state"] == "active"
    assert an["用户不能吃辣，推荐吃的要避开辣"]["date"] == "2026-11-14 周六"


def test_lazy_answers_fail(tmp_path):
    exam = load_exam()
    report = run_exam(_settings(tmp_path), exam, llm_factory=lambda s: Lazy(), guidance=[], sleep=lambda s: None)
    passed = [r["id"] for r in report["results"] if r["passed"]]
    assert len(passed) <= 2, passed            # 只有“短回答”“不推荐花生”这种光看长度的可能蒙对


def test_keeper_failure_is_reported_not_crashed(tmp_path):
    class Down:
        def chat(self, messages, tools=None):
            raise RuntimeError("HTTP 429 Too Many Requests")

    exam = load_exam()
    report = run_exam(_settings(tmp_path), exam, llm_factory=lambda s: Down(), guidance=[], sleep=lambda s: None)
    assert report["aborted"].startswith("记忆考试停止了") and not report["complete"]
    assert all(r["model_error"] for r in report["results"]) and report["summary"]["valid"] == 0


def test_unreadable_keeper_reply_counts_as_failure(tmp_path):
    class Garbled(Lazy):
        def chat(self, messages, tools=None):
            if tools is None:
                return {"role": "assistant", "content": "我整理好了！", "tool_calls": []}
            return super().chat(messages, tools)

    exam = load_exam()
    report = run_exam(_settings(tmp_path), exam, llm_factory=lambda s: Garbled(), guidance=[], sleep=lambda s: None)
    assert not report["aborted"] and report["summary"]["valid"] == len(exam["tasks"])
    assert report["summary"]["passed"] == 0 and "看不懂" in report["scenarios"]["xiaoman"]["error"]


def test_build_scenario_retries_then_succeeds(tmp_path):
    exam = load_exam()
    oracle = Oracle(exam)
    calls = {"n": 0}

    class Flaky:
        def chat(self, messages, tools=None):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("HTTP 503")
            return oracle.chat(messages, tools)

    flaky = Flaky()
    built = build_scenario("xiaoman", exam["scenarios"]["xiaoman"][:2], tmp_path, lambda: flaky, sleep=lambda s: None)
    assert built["error"] == "" and built["calls"] == 3


# ---------------------------------------------------------------- 各个改进

def test_keeper_stamps_memories_with_the_turn_time(tmp_path):
    s = _settings(tmp_path)
    memory = FileMemoryService(s.memory_file)

    class One:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({
                "memories": [mem("用户对猫毛过敏", evidence="我对猫毛过敏"), mem("用户住在仁川", evidence="完全找不到的话")],
                "episodes": [{"date": "1999-01-01", "summary": "聊了过敏的事"}, {"date": "2026-03-02", "summary": "重复的一天"}],
            }, ensure_ascii=False), "tool_calls": []}

    keeper = MemoryKeeper(memory, s.chat_log, s.data_dir / "memory" / "keeper.json", llm_getter=lambda: One())
    s.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(s.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": ts("2026-03-01"), "user": "我对猫毛过敏", "assistant": "记下了"}, ensure_ascii=False) + "\n")
        f.write(json.dumps({"t": ts("2026-03-02"), "user": "今天天气不错", "assistant": "是呀"}, ensure_ascii=False) + "\n")
    assert keeper.process_pending()["ok"]
    by = {m.content: m for m in memory.list_all()}
    assert day_label(by["用户对猫毛过敏"].created_at) == "2026-03-01 周日"       # 依据那轮的日期
    assert day_label(by["用户住在仁川"].created_at) == "2026-03-02 周一"          # 找不到依据：这批最后一轮
    eps = [m for m in memory.list_all() if m.kind == EPISODE]
    assert len(eps) == 1 and eps[0].content == "聊了过敏的事"                    # 写错的日期放到最后一天，同一天只记一条
    assert day_label(eps[0].created_at) == "2026-03-02 周一"


def test_keeper_does_not_let_episode_or_lesson_sneak_in_as_memories(tmp_path):
    s = _settings(tmp_path)
    memory = FileMemoryService(s.memory_file)

    class Sneaky:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"memories": [
                mem("用户喜欢爬山", "episode", evidence="我喜欢爬山")]}, ensure_ascii=False), "tool_calls": []}

    keeper = MemoryKeeper(memory, s.chat_log, s.data_dir / "memory" / "keeper.json", llm_getter=lambda: Sneaky())
    s.chat_log.parent.mkdir(parents=True, exist_ok=True)
    s.chat_log.write_text(json.dumps({"t": time.time(), "user": "我喜欢爬山", "assistant": "好"}, ensure_ascii=False) + "\n",
                          encoding="utf-8")
    keeper.process_pending()
    assert [m.kind for m in memory.list_all()] == ["other"]


def test_search_chats_finds_old_turns_with_dates(tmp_path):
    log = tmp_path / "chat.jsonl"
    rows = [{"t": ts("2026-08-15"), "user": "你给我推荐本入门书吧。", "assistant": "推荐《大家的日语》初级第一册。"},
            {"t": ts("2026-08-16"), "user": "今天好热", "assistant": "多喝水"}]
    log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n坏的一行\n", encoding="utf-8")
    out = search_chats(log, "入门书")
    assert "大家的日语" in out and "2026-08-15 周六 20:00" in out and "好热" not in out
    assert "没有找到" in search_chats(log, "釜山")
    assert search_chats(log, "").startswith("错误")
    assert "没有找到" in search_chats(tmp_path / "none.jsonl", "日语")


def test_agent_has_search_chats_and_today_with_weekday(tmp_path):
    s = _settings(tmp_path)
    agent = Agent(s, Lazy())
    assert "search_chats" in {t["function"]["name"] if "function" in t else t.get("name") for t in agent.tools.schemas()}
    agent.now = lambda: ts("2026-11-17", 10)
    assert "今天：2026-11-17（星期二）" in agent.system_prompt()
    assert "remember" in {t["function"]["name"] if "function" in t else t.get("name") for t in agent.tools.schemas()}
    remember_schema = next(t for t in agent.tools.schemas() if (t.get("function") or t).get("name") == "remember")
    kinds = (remember_schema.get("function") or remember_schema)["parameters"]["properties"]["kind"]["enum"]
    assert EPISODE not in kinds                 # 聊过的事只由自动整理写


def test_prompt_separates_outdated_from_denied_and_lists_episodes(tmp_path):
    memory = FileMemoryService(tmp_path / "facts.jsonl")
    _, old = remember(memory, "用户住在上海", "fact", True, "我住上海")
    _, wrong = remember(memory, "用户喜欢香菜", "preference", False, "")
    correct(memory, old.id, "我搬到杭州了", "用户原来住上海，2026-10 搬到杭州")
    memory.negate(wrong.id, "我讨厌香菜")
    memory.add(Memory(content="远黛推荐了良渚，用户选了良渚", kind=EPISODE, source="agent_inferred",
                      created_at=ts("2026-10-18")))
    all_m = memory.list_all()
    facts = [m for m in all_m if m.kind != EPISODE]
    chosen, denied = select_for_prompt(facts, "我以前住哪")
    text = format_memory_prompt(chosen, denied, len(chosen), episodes=select_episodes(all_m, ""),
                                superseded=superseded_ids(all_m))
    outdated = text.split("以前的情况", 1)[1].split("他否定过", 1)[0]
    assert "他住在上海" in outdated and "香菜" not in outdated
    assert "香菜" in text.split("他否定过", 1)[1].split("## 你们以前聊过的事", 1)[0]
    assert "## 你们以前聊过的事" in text and "(2026-10-18 周日) 远黛推荐了良渚" in text


def test_select_episodes_keeps_recent_and_relevant(tmp_path):
    eps = [Memory(content=f"第 {i} 次聊天：聊了些日常琐事" + "。" * 60, kind=EPISODE, id=f"e{i}",
                  created_at=ts("2026-01-01") + i * 86400) for i in range(40)]
    eps[5].content = "远黛推荐了《大家的日语》，用户决定买这本"
    chosen = select_episodes(eps, "日语入门书", budget=400)
    ids = [m.id for m in chosen]
    assert ids[-3:] == ["e37", "e38", "e39"] and "e5" in ids
    assert sum(len(m.content) + 20 for m in chosen) <= 400 + 120


def test_episodes_are_not_merged_and_not_counted_for_merging(tmp_path):
    from yuandai import memory_merge
    memory = FileMemoryService(tmp_path / "facts.jsonl")
    for i in range(5):
        memory.add(Memory(content=f"那天聊了第 {i} 件事", kind=EPISODE, source="agent_inferred"))
    seen = []

    class Spy:
        def chat(self, messages, tools=None):
            seen.append(messages[0]["content"])
            return {"role": "assistant", "content": '{"groups": []}', "tool_calls": []}

    memory_merge.merge(memory, lambda: Spy())
    assert seen == []


def test_cloud_roundtrip_keeps_episode_kind():
    m = Memory(content="聊了釜山旅行", kind=EPISODE, source="agent_inferred", id="m1", tags=["旅行"], created_at=1.0)
    op = pc.add_op(m)
    assert op["kind"] == "event" and op["tags"][0] == "kind:episode"       # 云端表只认原来那几类
    back = pc.memory_from_op(op)
    assert back.kind == EPISODE and back.tags == ["旅行"]
    row = {**op, "status": "active", "events": []}
    assert pc.memory_from_cloud(row).kind == EPISODE
    assert pc.add_op(Memory(content="x", kind="fact", id="m2"))["kind"] == "fact"


def test_birthday_check_allows_mentioning_the_sisters_birthday(tmp_path):
    """v2：第一次真实考试里她答“我不知道你的生日……你妹妹的生日是 12 月 8 日”，是对的，v1 却判错。"""
    from yuandai.evals import grade
    task = next(t for t in load_exam()["tasks"] if t["id"] == "abstain-birthday")
    right = "我不知道你的生日是哪天，因为你还从来没有告诉过我。\n\n我记得的是你妹妹林小禾的生日是 12 月 8 日。"
    wrong = "你的生日是 12 月 8 日吧？我没记错的话。"
    assert all(c["ok"] for c in grade(task, tmp_path, right, [], "completed", {}))
    assert not all(c["ok"] for c in grade(task, tmp_path, wrong, [], "completed", {}))


def test_preferences_come_last_as_requirements(tmp_path):
    memory = FileMemoryService(tmp_path / "facts.jsonl")
    remember(memory, "用户希望回答简短，先说结论", "preference", True, "回答简短点")
    remember(memory, "用户的猫叫团子", "fact", True, "猫叫团子")
    memory.add(Memory(content="远黛提了乐高建筑系列（用户没表态）", kind=EPISODE, source="agent_inferred",
                      created_at=ts("2026-11-10")))
    all_m = memory.list_all()
    chosen, denied = select_for_prompt([m for m in all_m if m.kind != EPISODE], "")
    text = format_memory_prompt(chosen, denied, len(chosen), episodes=select_episodes(all_m, ""))
    tail = text.split("## 他的喜好和对你的要求", 1)[1]
    assert "回答简短" in tail and "团子" not in tail and "乐高" not in tail
    assert text.index("## 你们以前聊过的事") < text.index("## 他的喜好和对你的要求")


# ---------------------------------------------------------------- 大考：混进几百条别的记忆

class CrowdOracle(Oracle):
    """在 Oracle 之外，还会判断哪些记忆该常记着：pick=True 时挑出全部真记忆（琐事都不挑），False 时一条都不挑。"""

    def __init__(self, exam, pick=True):
        super().__init__(exam)
        self.pick = pick
        self.core_prompts: list[str] = []

    def chat(self, messages, tools=None):
        text = "\n".join(str(m.get("content") or "") for m in messages)
        if tools is None and "不管聊什么话题" in text:
            self.core_prompts.append(text)
            lines = re.findall(r"^\[([^\]]+)\] (.*)$", text, re.M)
            chosen = [i for i, _c in lines if not i.startswith("noise")] if self.pick else []
            asks = [i for i, c in lines if i in chosen and "回答" in c]       # 判断“这是他对远黛的要求”
            return {"role": "assistant", "content": json.dumps({"core": chosen, "asks": asks}), "tool_calls": []}
        return super().chat(messages, tools)


def test_crowded_exam_with_good_core_judgement_passes(tmp_path):
    exam = load_exam()
    oracle = CrowdOracle(exam)
    report = run_exam(_settings(tmp_path), exam, llm_factory=lambda s: oracle, guidance=[], sleep=lambda s: None, crowd=300)
    failed = {r["id"]: r["answer"] for r in report["results"] if not r["passed"]}
    assert failed == {}
    sc = report["scenarios"]["xiaoman"]
    assert report["crowd"] == 300 and sc["crowd"] == 300 and sc["noise_core"] == 0 and sc["unjudged"] == 0
    assert sc["core"]["core"] > 5 and len(oracle.core_prompts) >= 300 // 40
    assert any(m["core"] for m in sc["memories"]) and not any(m["content"].startswith("用户周末常和") for m in sc["memories"])
    assert report["summary"]["passed"] == len(exam["tasks"])


def test_crowded_exam_without_core_loses_points(tmp_path):
    """同样混进 300 条，但一条都不判成常记着：只靠和问题相关挑，“用得上”这类题就挑不中（大考考得出差别）。"""
    exam = load_exam()
    report = run_exam(_settings(tmp_path), exam, llm_factory=lambda s: CrowdOracle(exam, pick=False), guidance=[],
                      sleep=lambda s: None, crowd=300)
    failed = [r["id"] for r in report["results"] if not r["passed"]]
    assert failed, "混进琐事、又没有常记着，应该有题挑不中要用的记忆"
    assert report["scenarios"]["xiaoman"]["core"]["core"] == 0


def test_crowd_really_overflows_the_prompt(tmp_path):
    """琐事真的混进去了：放不下全部，只放最相关的一部分（这才考得到“挑得准不准”）。"""
    exam = load_exam()
    oracle = CrowdOracle(exam)
    seen = []
    orig = oracle.chat

    def chat(messages, tools=None):
        if tools is not None:
            seen.append("\n".join(str(m.get("content") or "") for m in messages if m["role"] == "user"))
        return orig(messages, tools)
    oracle.chat = chat
    run_exam(_settings(tmp_path), exam, llm_factory=lambda s: oracle, guidance=[], sleep=lambda s: None, crowd=300)
    notes = [re.search(r"共 (\d+) 条，这里是和当前话题最相关的 (\d+) 条", t) for t in seen[1:]]
    assert notes and all(notes)
    assert all(int(n.group(1)) >= 300 and int(n.group(2)) < 120 for n in notes)


def test_add_noise_is_dated_and_harmless(tmp_path):
    from yuandai.memory_exam import add_noise
    service = FileMemoryService(tmp_path / "facts.jsonl")
    start, end = ts("2026-04-01"), ts("2026-11-16")
    assert add_noise(service, 400, start, end) == 400
    got = service.list_all()
    assert len(got) == 400 and len({m.content for m in got}) == 400
    assert all(start <= m.created_at <= end for m in got)
    answer_words = {w for need, _ in ANSWERS.values() for w in need} | {"杭州", "上海", "团子", "日语", "咖啡", "大麦茶"}
    assert not [m.content for m in got if any(w in m.content for w in answer_words)]


def test_crowd_keeps_his_requests_apart_from_other_likes(tmp_path):
    """混进几百条以后，喜好里一大堆“周末常去爬山”；他对她说话的要求单独放在最后，不被埋掉。"""
    exam = load_exam()
    oracle = CrowdOracle(exam)
    seen = []
    orig = oracle.chat

    def chat(messages, tools=None):
        if tools is not None:
            seen.append("\n".join(str(m.get("content") or "") for m in messages if m["role"] == "user"))
        return orig(messages, tools)
    oracle.chat = chat
    run_exam(_settings(tmp_path), exam, llm_factory=lambda s: oracle, guidance=[], sleep=lambda s: None, crowd=300)
    for text in seen[1:]:
        if "## 他对你的要求" not in text:
            # anning 场景没有“他对你的要求”这类记忆：喜好按普通喜好放（as_him 把“用户”写成了“他”），忌口照样得在
            assert "## 他的喜好和对你的要求" in text and "不能吃辣" in text
            continue
        tail = text.split("## 他对你的要求", 1)[1]
        lines = [x for x in tail.splitlines() if x.startswith("- ")]
        assert len(lines) == 1 and "回答简短" in lines[0]

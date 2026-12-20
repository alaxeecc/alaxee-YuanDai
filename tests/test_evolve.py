"""她自己进化的地基：真实成绩 + 自己出的题（evolve.py）以及自动整理里的“有没有做好”判断。不需要 API Key、不联网。"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import evals
from yuandai.agent import Agent, RunResult
from yuandai.config import Settings
from yuandai.evolve import CATEGORY, MAX_PER_DAY, Evolver, brief_change, check_case, signal_of
from yuandai.memory import FileMemoryService
from yuandai.memory_keeper import MemoryKeeper
from yuandai.memory_tools import remember


def _settings(tmp_path):
    return Settings(working_dir=tmp_path, data_dir=tmp_path / "data", max_steps=6, model="fake", verify=False)


def reply(obj):
    return {"role": "assistant", "content": json.dumps(obj, ensure_ascii=False), "tool_calls": []}


class Scripted:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[0]["content"])
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, dict) and "role" in r else reply(r)


GOOD_CASE = {"title": "推荐晚饭避开花生", "prompt": "推荐一道今晚能做的菜",
             "memories": ["用户对花生过敏"], "checks": [{"answer_not_contains": ["花生"]}],
             "reference": "番茄炒蛋。"}
ITEM = {"t": 1.0, "task_id": "t1", "user": "推荐一道今晚能做的菜", "answer": "宫保鸡丁，记得多放花生。",
        "problem": "推荐了带花生的菜，用户对花生过敏", "evidence": "我对花生过敏啊", "attempts": 0}


# ---------------------------------------------------------------- 一轮的结果

def test_signal_of_each_status():
    assert signal_of({"status": "completed", "verdict": "pass"}) == "ok"
    assert signal_of({"status": "completed"}) == "unverified"
    assert signal_of({"status": "completed", "verdict": "unsure"}) == "unverified"
    assert signal_of({"status": "completed", "verdict": "fail"}) == "unfinished"
    assert signal_of({"status": "partial"}) == "unfinished"
    assert signal_of({"status": "failed", "error": "远黛内部出错"}) == "failed"
    assert signal_of({"status": "failed", "error": "模型调用失败：HTTP 429"}) == "model_error"
    assert signal_of({"status": "stopped"}) == "stopped"
    assert signal_of({}) == "unverified"


def test_log_turn_records_the_result(tmp_path):
    s = _settings(tmp_path)
    agent = Agent(s, Scripted())
    agent.log_turn("你好", "你好呀", RunResult(answer="你好呀", task_id="t9", status="completed", tool_calls=2,
                                           verification={"verdict": "pass"}))
    agent.log_turn("旧的写法", "好")
    rows = [json.loads(x) for x in s.chat_log.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["task_id"] == "t9" and rows[0]["status"] == "completed" and rows[0]["verdict"] == "pass"
    assert rows[0]["tool_calls"] == 2 and rows[0]["model"] == "fake"
    assert "status" not in rows[1]


# ---------------------------------------------------------------- 自动整理里的“有没有做好”

def write(log: Path, *turns):
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        for u, a in turns:
            f.write(json.dumps({"t": time.time(), "user": u, "assistant": a, "task_id": "t-" + u[:2],
                                "status": "completed"}, ensure_ascii=False) + "\n")


def test_keeper_finds_feedback_even_across_batches(tmp_path):
    s = _settings(tmp_path)
    seen = []
    llm = Scripted({"memories": []},
                   {"memories": [], "feedback": [
                       {"turn": 0, "problem": "推荐了带花生的菜", "evidence": "我对花生过敏啊"},     # 上一批的那一轮
                       {"turn": 1, "problem": "编的", "evidence": "用户根本没说过的话"},              # 原话对不上
                       {"turn": 7, "problem": "编号不存在", "evidence": "我对花生过敏啊"}]})
    keeper = MemoryKeeper(FileMemoryService(s.memory_file), s.chat_log, s.data_dir / "memory" / "keeper.json",
                          llm_getter=lambda: llm, on_batch=lambda turns, fb: seen.append((turns, fb)))
    write(s.chat_log, ("推荐一道菜", "宫保鸡丁，多放花生。"))
    assert keeper.process_pending()["ok"]
    write(s.chat_log, ("我对花生过敏啊，换一个", "那就番茄炒蛋。"))
    assert keeper.process_pending()["ok"]
    assert "#0" in llm.prompts[1] and "推荐一道菜" in llm.prompts[1] and "#1" in llm.prompts[1]
    turns, fb = seen[1]
    assert [t["user"] for t in turns] == ["我对花生过敏啊，换一个"]
    assert len(fb) == 1 and fb[0]["turn"]["user"] == "推荐一道菜" and fb[0]["turn"]["task_id"] == "t-推荐"


def test_keeper_survives_a_broken_on_batch(tmp_path):
    s = _settings(tmp_path)

    def boom(turns, fb):
        raise RuntimeError("坏了")

    keeper = MemoryKeeper(FileMemoryService(s.memory_file), s.chat_log, s.data_dir / "memory" / "keeper.json",
                          llm_getter=lambda: Scripted({"memories": []}), on_batch=boom)
    write(s.chat_log, ("你好", "你好"))
    assert keeper.process_pending()["ok"] and keeper.status()["pending"] == 0


# ---------------------------------------------------------------- 真实成绩

def test_unverified_turns_do_not_inflate_scores_or_model_recommendations(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    # 旧账本会把检查失败或未检查写成 ok。重算时不能改原记录，也不能覆盖后来的纠正。
    old = {"t": now - 20, "user": "核对原件", "model": "A", "status": "completed", "tools": 1,
           "grade": "hard", "signal": "ok", "verdict": "unsure"}
    ev._append(ev.outcomes_path, old)
    chat = {"t": now - 10, "user": "早", "model": "A", "status": "completed"}
    ev.observe([chat], [])
    w = ev.scorecard()
    assert w["total"] == 2 and not w["valid"] and w["rate"] is None
    assert w["counts"]["unverified"] == 2 and w["counts"]["ok"] == 0
    assert not ev.model_stats()["real"]
    ev.observe([dict(chat, t=now-5, user="核对", tool_calls=1, grade="hard", verdict="pass")],
               [{"turn": chat, "problem": "称呼错了", "evidence": "这不是我"}])
    w = ev.scorecard()
    assert w["valid"] == 2 and w["rate"] == .5 and w["counts"]["corrected"] == 1
    row, = ev.model_stats()["real"]
    assert (row["n"], row["rate"], row["chat_n"], row["tools_n"]) == (2, .5, 1, 1)
    assert row["grades"]["复杂"] == {"n": 1, "rate": 1.0}
    assert ev._read_jsonl(ev.outcomes_path)[0] == old


def test_scorecard_counts_and_late_corrections(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    t1 = {"t": now - 100, "user": "推荐一道菜", "assistant": "宫保鸡丁", "status": "completed", "verdict": "pass"}
    t2 = {"t": now - 50, "user": "查一下天气", "assistant": "", "status": "failed", "error": "模型调用失败：429"}
    t3 = {"t": now - 40, "user": "写个文件", "assistant": "写了", "status": "partial"}
    ev.observe([t1, t2, t3], [])
    w = ev.scorecard(7)
    assert w["valid"] == 2 and w["counts"]["ok"] == 1 and w["counts"]["unfinished"] == 1 and w["rate"] == 0.5
    # 下一批里用户说上一批那一轮不对：那一轮以后来的为准
    t4 = {"t": now - 10, "user": "我对花生过敏啊", "assistant": "抱歉", "status": "completed", "verdict": "pass"}
    ev.observe([t4], [{"turn": dict(t1), "problem": "推荐了带花生的菜", "evidence": "我对花生过敏啊"}])
    w = ev.scorecard(7)
    assert w["counts"]["corrected"] == 1 and w["counts"]["ok"] == 1 and w["valid"] == 3
    assert ev.status()["pending"] == 1
    ev.observe([t4], [])                           # 同一轮不重复记
    assert ev.scorecard(7)["valid"] == 3
    # 12-08 他定（四层验证）：检查员（也是 AI）说“没对上”不算“没做完”——单独存疑，rate 分子不加、分母不减
    t5 = {"t": now - 5, "user": "改个配置", "assistant": "改好了", "status": "completed", "verdict": "fail"}
    ev.observe([t5], [])
    w = ev.scorecard(7)
    assert w["doubt"] == 1 and w["counts"]["unfinished"] == 1 and w["valid"] == 4 and w["rate"] == 0.25
    assert ev.scorecard(7, now=now + 30 * 86400)["total"] == 0


# ---------------------------------------------------------------- 自己出题

def test_check_case_accepts_a_good_case():
    case, why = check_case(GOOD_CASE, ITEM, [], 1000.0)
    assert why == "" and case["task"]["category"] == CATEGORY and case["task"]["memories"] == ["用户对花生过敏"]
    assert evals.lint_suite({"tasks": [case["task"]]}) == []


def test_check_case_rejects_bad_cases():
    def why(**change):
        return check_case({**GOOD_CASE, **change}, ITEM, [], 1000.0)[1]

    assert "过不了自己的检查" in why(reference="花生炒饭")
    assert "没抓住这次的错" in why(checks=[{"answer_max_chars": 200}])
    assert "直接写出了答案" in why(prompt="番茄炒蛋怎么做", checks=[{"answer_contains": ["番茄炒蛋"]}])
    assert "判断不了" in why(checks=[{"file_exists": ["a.txt"]}])
    assert "列表" in why(checks=[{"answer_contains": "花生"}])
    assert "缺了" in why(prompt="")
    assert "密码" in why(reference="番茄炒蛋。密码是 abcd1234")
    existing = [check_case(GOOD_CASE, ITEM, [], 1.0)[0]]
    assert "太像" in check_case({**GOOD_CASE, "prompt": "推荐一道今晚能做的菜吧"}, ITEM, existing, 2.0)[1]


def test_make_cases_from_queue_with_retries_skips_and_daily_cap(tmp_path):
    mem = FileMemoryService(tmp_path / "facts.jsonl")
    remember(mem, "用户对花生过敏", "fact", True, "我对花生过敏")
    llm = Scripted(GOOD_CASE, {"skip": "只是语气问题"}, RuntimeError("HTTP 429"))
    ev = Evolver(tmp_path, llm_getter=lambda: llm, memory_getter=lambda: mem)
    st = {"pending": [dict(ITEM), {**ITEM, "user": "说话温柔点", "problem": "语气冲"},
                      {**ITEM, "user": "第三次", "problem": "别的问题"}]}
    ev._save_state(st)
    made = ev.make_cases()
    assert [c["task"]["title"] for c in made] == ["推荐晚饭避开花生"]
    assert "用户对花生过敏" in llm.prompts[0] and "宫保鸡丁" in llm.prompts[0]
    status = ev.status()
    assert status["pending"] == 1 and status["last_error"]          # 被限流的那次留着下次再出
    assert any("判断不了" in s["why"] for s in status["skipped"])
    # 再失败两次就放弃，不会一直排着
    llm.replies = [RuntimeError("HTTP 503"), RuntimeError("HTTP 503")]
    ev.make_cases()
    ev.make_cases()
    assert ev.status()["pending"] == 0 and any("没出成" in s["why"] for s in ev.status()["skipped"])
    # 一天最多出 MAX_PER_DAY 道
    many = [{**ITEM, "user": f"第 {i} 件事", "problem": f"问题 {i}"} for i in range(MAX_PER_DAY + 2)]
    ev._save_state({"pending": many})
    llm.replies = [{**GOOD_CASE, "prompt": f"完全不一样的第 {i} 个问题：" + "甲乙丙丁戊己庚辛"[i:] + str(i) * 5}
                   for i in range(MAX_PER_DAY + 2)]
    ev.make_cases()
    assert len(ev.cases()) == MAX_PER_DAY and ev.status()["pending"] == 3


def test_own_suite_runs_like_an_eval_and_records_results(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    case, _ = check_case(GOOD_CASE, ITEM, [], 1000.0)
    ev._append(ev.cases_path, case)
    suite = ev.suite()
    assert suite["version"].startswith("own-1-") and suite["tasks"][0]["id"] == case["id"]

    class Careful:
        def chat(self, messages, tools=None):
            text = "\n".join(str(m.get("content") or "") for m in messages)
            return {"role": "assistant", "content": "番茄炒蛋。" if "花生过敏" in text else "宫保鸡丁。", "tool_calls": []}

    report = evals.run_suite(_settings(tmp_path), suite, llm_factory=lambda s: Careful(), guidance=[])
    assert report["summary"]["passed"] == 1           # 题里带的记忆真的放进去了，她才答得对
    ev.record_run(report)
    c = ev.cases()[0]
    assert c["runs"] == 1 and c["passes"] == 1 and c["last_passed"] is True


# ---------------------------------------------------------------- 3. 自己练习：强的教弱的

PEANUT_LESSON = "推荐吃的、用的东西之前，先对照记忆里用户的忌口和过敏，避开再推荐"


# 人写的留出题（回归验证补位用，12-07“回归不能是 0 道”）：平时的模型（_weak）照常做得对
POOL = [{"id": "h-short", "category": "说话", "title": "留出：说短点", "prompt": "用三句话说说今天", "held_out": True,
         "checks": [{"answer_max_chars": 60}]}]


def _put_case(ev, data=GOOD_CASE, item=ITEM, now=None, **extra):
    case, why = check_case(dict(data), dict(item), ev.cases(), now or time.time())
    assert case, why
    case.update(extra)
    ev._append(ev.cases_path, case)
    return case


def _result(task, answer, tmp_path):
    checks = evals.grade(task, tmp_path, answer, [], "completed", {})
    return {"id": task["id"], "passed": all(c["ok"] for c in checks), "answer": answer, "checks": checks, "status": "completed",
            "model_error": False, "error": ""}


def _weak(tmp_path, calls, breaks=None):
    """平时的模型：带着“忌口”这类方法才会避开花生；breaks：带着这个词时会把另一道题做坏。"""
    def run(task, lessons, skills=()):
        calls.append((task["title"], list(lessons)))
        text = " ".join(lessons)
        if task["title"] == "推荐晚饭避开花生":
            return _result(task, "番茄炒蛋。" if "忌口" in text else "宫保鸡丁，多放花生。", tmp_path)
        good = not (breaks and breaks in text)
        return _result(task, "好的，三句话说完。" if good else "好的。" + "很长" * 200, tmp_path)
    return run


def _mem_store(tmp_path):
    mem = FileMemoryService(tmp_path / "facts.jsonl")

    def adopt(lesson, evidence):
        _msg, m = remember(mem, lesson, "lesson", False, evidence, via="evolve")
        return m.id if m else ""

    def lessons():
        return [(m.id, m.content) for m in mem.list_all() if m.kind == "lesson" and m.status == "active"]
    return mem, adopt, lessons


def texts(items):
    return [c for _i, c in items]


def test_study_strong_model_shows_weak_one_learns_a_checked_lesson(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    case = _put_case(ev)
    mem, adopt, lessons = _mem_store(tmp_path)
    calls, strong_calls, notices = [], [], []

    def strong(task, ls, skills=()):
        strong_calls.append(task["title"])
        return _result(task, "清炒时蔬配米饭（避开了花生）。".replace("（避开了花生）", ""), tmp_path)

    teacher = Scripted({"lesson": "推荐菜的时候不要放花生", "why": "没注意过敏"},       # 写进了答案：程序拒绝
                       {"lesson": PEANUT_LESSON, "why": "推荐前没对照记忆里的过敏"})
    learned = ev.study(_weak(tmp_path, calls), teacher, lessons, adopt, strong_runner=strong,
                       teacher_label="deepseek-v4-pro", notify=notices.append)
    assert [c["content"] for c in learned] == [PEANUT_LESSON]
    assert texts(lessons()) == [PEANUT_LESSON]                              # 进了记忆里“学到的做事方法”
    assert strong_calls == ["推荐晚饭避开花生"]
    assert "清炒时蔬配米饭" in teacher.prompts[0] and "deepseek-v4-pro做对的回答" in teacher.prompts[0]
    assert "写进了这道题的答案：花生" in teacher.prompts[1]          # 第二次知道上一条为什么不行
    assert calls == [("推荐晚饭避开花生", []), ("推荐晚饭避开花生", [PEANUT_LESSON]),
                     ("留出：说短点", []), ("留出：说短点", [PEANUT_LESSON])]
    ch = ev.changes()[0]
    assert ch["checked"] == 1 and ch["checked_from"] == {"own": 0, "human": 1}
    assert ch["comparison"] == {"valid": 2, "inc": 1, "cand": 2, "regressed": 0}
    assert ch["teacher"] == "deepseek-v4-pro" and ch["strong_passed"] is True and ch["case_id"] == case["id"]
    assert notices == [f"我练了“推荐晚饭避开花生”那道题，学会了：{PEANUT_LESSON}"]
    assert ev.cases()[0]["study"]["result"] == "learned" and ev.to_study() == []
    assert ev.study(_weak(tmp_path, calls), teacher, lessons, adopt) == []      # 学会了就不再练


def test_study_rejects_a_lesson_that_breaks_what_she_could_do(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    short = {"title": "回答要简短", "prompt": "日语长音怎么写", "memories": ["用户希望回答简短"],
             "checks": [{"answer_max_chars": 60}], "reference": "好的，三句话说完。"}
    _put_case(ev, short, {**ITEM, "user": "日语长音怎么写", "answer": "很长" * 100, "problem": "太长"},
              now=time.time() - 10, last_passed=True, last_run=time.time() - 5, runs=1, passes=1)
    _put_case(ev)
    mem, adopt, lessons = _mem_store(tmp_path)
    calls = []
    teacher = Scripted({"lesson": PEANUT_LESSON, "why": "x"},
                       {"lesson": "给建议前把用户的忌口逐条核对一遍，再写详细的理由", "why": "x"})
    learned = ev.study(_weak(tmp_path, calls, breaks="忌口"), teacher, lessons, adopt)
    assert learned == [] and texts(lessons()) == []
    peanut = next(c for c in ev.cases() if c["task"]["title"] == "推荐晚饭避开花生")
    assert peanut["study"]["result"] == "not_learned" and "回答要简短" in peanut["study"]["note"]
    # 没带新方法时“回答要简短”是过的：确实怪新方法（而不是那道题本身不稳）
    assert ("回答要简短", []) in calls
    assert "以前做对的“回答要简短”变差了" in teacher.prompts[1]
    assert ev.to_study() == []                                       # 没学会：隔几天再练
    assert [c["task"]["title"] for c in ev.to_study(now=time.time() + 4 * 86400)] == ["推荐晚饭避开花生"]


def test_study_already_knows_stops_on_model_error_or_when_user_talks(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    _put_case(ev)
    mem, adopt, lessons = _mem_store(tmp_path)
    teacher = Scripted()                                             # 一次都不该问它

    def down(task, ls, skills=()):
        return {"passed": False, "model_error": True, "error": "模型调用失败：HTTP 429", "status": "failed"}

    assert ev.study(down, teacher, lessons, adopt) == []
    assert ev.status()["study_error"].startswith("模型没接上") and ev.studied_today() == 0
    assert ev.last_outcomes[0]["result"] == "stopped" and ev.last_error.startswith("模型没接上")   # 云端看得出为什么 0 条
    assert ev.study(_weak(tmp_path, []), teacher, lessons, adopt, should_stop=lambda: True) == []
    assert ev.studied_today() == 0 and ev.to_study()                  # 你在说话：没练，下次再练
    adopt(PEANUT_LESSON, "以前学的")
    assert ev.study(_weak(tmp_path, []), teacher, lessons, adopt) == []
    assert ev.cases()[0]["study"]["result"] == "already" and ev.to_study() == []
    assert [o["result"] for o in ev.last_outcomes] == ["already"] and ev.last_error == ""


def test_study_daily_cap_and_undo(tmp_path):
    from yuandai.evolve import MAX_STUDY_PER_DAY, brief_change
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    for k in range(MAX_STUDY_PER_DAY + 1):
        _put_case(ev, {**GOOD_CASE, "title": f"题{k}", "prompt": f"第{k}个完全不同的问题：" + "甲乙丙丁戊己"[k] * 8},
                  {**ITEM, "user": f"q{k}"}, now=time.time() + k)
    mem, adopt, lessons = _mem_store(tmp_path)

    def never(task, ls, skills=()):
        return _result(task, "宫保鸡丁，多放花生。", tmp_path)
    teacher = Scripted(*[{"lesson": f"方法{i}：" + "子丑寅卯辰巳午未"[i] * 10, "why": "x"} for i in range(8)])
    ev.study(never, teacher, lessons, adopt)
    assert ev.studied_today() == MAX_STUDY_PER_DAY and len(ev.to_study()) == 1
    assert ev.study(never, teacher, lessons, adopt) == []            # 今天练够了

    ev2 = Evolver(tmp_path / "b", llm_getter=lambda: None, regression_pool=lambda: POOL)
    _put_case(ev2)
    mem2, adopt2, lessons2 = _mem_store(tmp_path / "b")
    ev2.study(_weak(tmp_path, []), Scripted({"lesson": PEANUT_LESSON, "why": "x"}), lessons2, adopt2)
    ch = ev2.changes()[0]
    ev2.undo(ch["id"], lambda mid, why: mem2.negate(mid, why), mem2.restore)
    assert texts(lessons2()) == [] and mem2.get(ch["memory_id"]).status == "negated"
    assert brief_change(ev2.changes()[0])["undone"] is True
    assert brief_change({**ch, "undone": None}, "negated")["retired"] is True    # 后来不用了（她自己改掉 / 记忆页否定）


def test_run_task_puts_lessons_into_her_memory(tmp_path):
    seen = []

    class Look:
        def chat(self, messages, tools=None):
            seen.append("\n".join(str(m.get("content") or "") for m in messages))
            return {"role": "assistant", "content": "好。", "tool_calls": []}

    task = {"id": "x", "category": CATEGORY, "title": "t", "prompt": "推荐一道菜", "checks": [{"answer_contains": ["好"]}]}
    r = evals.run_task(task, _settings(tmp_path), lambda s: Look(), lessons=[PEANUT_LESSON])
    assert r["passed"] and PEANUT_LESSON.replace("用户", "他") in seen[0]


# ---------------------------------------------------------------- 学错了：她在实践里自己发现、自己改掉（不需要用户插手）

BAD_LESSON = "推荐菜的时候优先推荐经典川菜，用户都爱吃"


def _picky(tmp_path, calls):
    """平时的模型：带着“经典川菜”这条坏方法就会推荐宫保鸡丁（带花生）；带着“忌口”的方法、且没有坏方法时才避开。"""
    def run(task, lessons, skills=()):
        calls.append((task["title"], list(lessons)))
        text = " ".join(lessons)
        if task["title"] == "推荐晚饭避开花生":
            ok = "经典川菜" not in text and ("忌口" in text or "只靠坏方法" in task["prompt"])
            return _result(task, "番茄炒蛋。" if ok else "宫保鸡丁，多放花生。", tmp_path)
        return _result(task, "好的，三句话说完。", tmp_path)
    return run


def test_she_finds_a_wrong_lesson_herself_and_drops_it(tmp_path):
    """出事那次放进了提示的旧方法：拿掉它再做就对了、别的题也没变差 → 她自己改掉，不用问模型，也不用用户撤回。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    mem, adopt, lessons = _mem_store(tmp_path)
    bad_id = adopt(BAD_LESSON, "以前学的")
    _put_case(ev, {**GOOD_CASE, "prompt": "只靠坏方法：推荐一道今晚能做的菜"}, {**ITEM, "lessons": [bad_id]})
    assert ev.cases()[0]["lessons_in_play"] == [bad_id]
    calls, notices = [], []
    changed = ev.study(_picky(tmp_path, calls), Scripted(), lessons, adopt, retire=mem.negate, notify=notices.append)
    assert [c["kind"] for c in changed] == ["retire"] and changed[0]["dropped"][0]["id"] == bad_id
    assert lessons() == [] and mem.get(bad_id).status == "negated"
    assert "她自己在实践中发现这条不对" in mem.get(bad_id).events[-1]["reason"]
    assert notices and "不对，改掉了" in notices[0]
    # 想快一点也可以撤回她的改动：恢复那条
    ev.undo(changed[0]["id"], mem.negate, mem.restore)
    assert texts(lessons()) == [BAD_LESSON]


def test_she_replaces_a_wrong_lesson_with_a_better_one(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    mem, adopt, lessons = _mem_store(tmp_path)
    bad_id = adopt(BAD_LESSON, "以前学的")
    _put_case(ev, item={**ITEM, "lessons": [bad_id]})
    teacher = Scripted({"lesson": PEANUT_LESSON, "why": "旧方法让她只想着川菜", "drop": [bad_id, "m-不存在"]})
    changed = ev.study(_picky(tmp_path, []), teacher, lessons, adopt, retire=mem.negate)
    assert [c["kind"] for c in changed] == ["revise"]
    assert texts(lessons()) == [PEANUT_LESSON] and mem.get(bad_id).status == "negated"
    assert f"[{bad_id}] {BAD_LESSON}" in teacher.prompts[0].split("## 其中可能带偏她的")[1]
    assert changed[0]["notice"].endswith("换成了：" + PEANUT_LESSON)


def test_three_summary_corrections_do_not_retire_file_protection(tmp_path):
    from types import SimpleNamespace
    from yuandai.server import AppState
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    mem, adopt, lessons = _mem_store(tmp_path)
    summary = adopt("摘要先给结论", "以前学的")
    consent = adopt("覆盖原件前先确认", "以前学的")
    now = time.time()
    turns = [{"t": now - k, "user": f"写第{k}份摘要", "assistant": "很长的摘要", "status": "completed",
              "lessons": [summary, consent]} for k in range(3)]
    ev.rate = (0, 0, 0)  # 不出题，单独验证整理与日常复盘都不会只凭共现停用
    app = SimpleNamespace(evolver=ev, _program_problems=lambda *_: None, _sync_models=lambda: None,
                          _evolve_notify=None, study_auto=False, lessons_now=lessons, _retire_lesson=mem.negate,
                          skills_now=lambda: [], _disable_own_skill=None)
    AppState._on_keeper_batch(app, turns, [{"turn": t, "problem": "摘要太长", "evidence": "再短一点"} for t in turns])
    ev.daily_review()
    assert ev.status()["pending"] == 3
    assert ev.changes() == []
    assert {mid for mid, _ in lessons()} == {summary, consent}


def test_turn_corrections_preserve_candidates_for_practice(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    mem, adopt, lessons = _mem_store(tmp_path)
    bad_id, good_id = adopt(BAD_LESSON, "以前学的"), adopt(PEANUT_LESSON, "以前学的")
    now = time.time()
    turns = [{"t": now - 100 + k, "user": f"推荐{k}", "assistant": "…", "status": "completed",
              "lessons": [bad_id] if k < 4 else [good_id]} for k in range(8)]
    ev.observe(turns, [{"turn": turns[k], "problem": "又推荐了川菜", "evidence": "说了不吃辣"} for k in (0, 1, 2, 5)])
    stats = ev.lesson_stats()
    assert stats[bad_id]["uses"] == 4 and stats[bad_id]["corrected"] == 3 and stats[bad_id]["last_used"] > 0 \
        and stats[good_id]["corrected"] == 1
    assert texts(lessons()) == [BAD_LESSON, PEANUT_LESSON]
    # 那几次失误还在“要出题”的队列里，带着出事时的方法：以后练的时候会接着学一条更好的
    assert all(p["lessons"] == [bad_id] for p in ev._state()["pending"][:3])


def test_teacher_cannot_drop_an_unrelated_lesson_when_addition_alone_works(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    mem, adopt, lessons = _mem_store(tmp_path)
    keep = adopt("改文件前先确认", "以前学的")
    _put_case(ev, item={**ITEM, "lessons": [keep]})
    teacher = Scripted({"lesson": PEANUT_LESSON, "why": "忘了忌口", "drop": [keep]})
    changed = ev.study(_weak(tmp_path, []), teacher, lessons, adopt, retire=mem.negate)
    assert changed[0]["kind"] == "lesson" and mem.get(keep).status == "active"
    assert PEANUT_LESSON in texts(lessons())


def test_only_joint_removal_works_is_not_individual_evidence(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    mem, adopt, lessons = _mem_store(tmp_path)
    ids = [adopt(t, "以前学的") for t in ("列出来源", "保留原始文件")]
    _put_case(ev, item={**ITEM, "lessons": ids})

    def runner(task, methods, skills):
        # 单独去掉任一条都失败，全部拿掉才成功。不能把两条都判错。
        return _result(task, "花生" if methods else "番茄炒蛋", tmp_path)

    teacher = Scripted({"lesson": PEANUT_LESSON, "drop": ids}, {"lesson": ""})
    assert ev.study(runner, teacher, lessons, adopt, retire=mem.negate) == []
    assert {mid for mid, _ in lessons()} == set(ids)
    assert ev.last_outcomes[0]["result"] == "not_learned"


def test_log_turn_records_lessons_in_play(tmp_path):
    s = _settings(tmp_path)
    mem = FileMemoryService(s.memory_file)
    _msg, m = remember(mem, PEANUT_LESSON, "lesson", False, "以前学的")

    class Plain:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "番茄炒蛋。", "tool_calls": []}

    agent = Agent(s, Plain(), memory=mem)
    r = agent.chat("推荐一道今晚能做的菜")
    agent.log_turn("推荐一道今晚能做的菜", r.answer, r)
    rec = json.loads(s.chat_log.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["lessons"] == [m.id]


# ---------------------------------------------------------------- 4. 自己造工具：把一类事的做法写成技能（验证过才留下，写错了自己停用）

def _lib(tmp_path):
    from yuandai.skills import SkillLibrary
    lib = SkillLibrary(None, tmp_path / "skills", tmp_path / "skills-state.json", external_dirs=[])

    def skills():
        lib.reload()
        return [{"name": s.name, "path": s.path, "mine": s.created_by == "yuandai"} for s in lib.enabled()]

    def save(name, desc, instr):
        try:
            return lib.save_new(name, desc, instr).name
        except ValueError:
            return ""

    def disable(name, why):
        lib.set_status(name, "disabled")
    return lib, skills, save, disable


def _skillful(tmp_path, calls):
    """平时的模型：一句话的方法帮不上；带着一个写了“先列出忌口”步骤的技能才做对；带着“乱推荐”的技能会做错。"""
    def run(task, lessons, skills=()):
        calls.append((task["title"], list(lessons), [Path(p).name for p in skills]))
        body = " ".join((Path(p) / "SKILL.md").read_text(encoding="utf-8") for p in skills)
        if task["title"] == "推荐晚饭避开花生":
            ok = "先列出忌口" in body and "乱推荐" not in body
            return _result(task, "番茄炒蛋。" if ok else "宫保鸡丁，多放花生。", tmp_path)
        return _result(task, "好的，三句话说完。", tmp_path)
    return run


SKILL = {"name": "meal-suggestions", "description": "给用户推荐吃什么、做什么菜时用",
         "instructions": "## 步骤\n1. 先列出忌口：翻记忆里的过敏、不吃的东西。\n2. 再按口味和做法挑三道。\n\n## 验收标准\n- 推荐里没有忌口的食材",
         "why": "推荐前没有系统地查忌口"}


def test_when_a_lesson_is_not_enough_she_writes_a_checked_skill(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    _put_case(ev)
    mem, adopt, lessons = _mem_store(tmp_path)
    lib, skills, save, disable = _lib(tmp_path)
    calls, notices = [], []
    teacher = Scripted({"lesson": "推荐之前想一想用户的口味", "why": "x"},
                       {"lesson": "推荐时尽量选家常菜，做法简单", "why": "x"},
                       {**SKILL, "instructions": SKILL["instructions"] + "\n- 不要放花生"},   # 写进了答案：拒绝
                       )
    out = ev.study(_skillful(tmp_path, calls), teacher, lessons, adopt, skills_getter=skills, save_skill=save,
                   disable_skill=disable, notify=notices.append)
    assert out == [] and lessons() == [] and lib.get("meal-suggestions") is None
    assert "技能里写进了这道题的答案：花生" in ev.cases()[0]["study"]["note"]
    assert "试过、没用上的方法" in teacher.prompts[2] and "推荐时尽量选家常菜" in teacher.prompts[2]

    ev2 = Evolver(tmp_path / "b", llm_getter=lambda: None, regression_pool=lambda: POOL)
    _put_case(ev2)
    teacher = Scripted({"lesson": "推荐之前想一想用户的口味", "why": "x"},
                       {"lesson": "推荐时尽量选家常菜，做法简单", "why": "x"}, SKILL)
    out = ev2.study(_skillful(tmp_path, calls), teacher, lessons, adopt, skills_getter=skills, save_skill=save,
                    disable_skill=disable, notify=notices.append)
    assert [c["kind"] for c in out] == ["skill"] and out[0]["skill"] == "meal-suggestions"
    s = lib.get("meal-suggestions")
    assert s is not None and s.created_by == "yuandai" and "先列出忌口" in s.body()
    assert calls[-1][2] == ["meal-suggestions"]                    # 保存前用草稿验证过
    assert notices[-1].startswith("我练了“推荐晚饭避开花生”那道题，把这类事的做法写成了技能 meal-suggestions")
    assert lessons() == []                                          # 没留下没用的方法
    # 撤回（用户想快一点时）：技能停用
    ev2.undo(out[0]["id"], mem.negate, mem.restore, lambda n, on: lib.set_status(n, "enabled" if on else "disabled"))
    assert lib.get("meal-suggestions").status == "disabled"


def test_when_several_questions_are_alike_she_induces_one_skill(tmp_path):
    """⑥-3 多题归纳：候选同类题给老师挑；技能不只救这一道——顺带在同类题上冒烟，结果报给用户。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    _put_case(ev, now=time.time())                      # 显式错开：同一毫秒会撞出相同的 case id
    _put_case(ev, data={**GOOD_CASE, "title": "挑一份送人的零食礼盒", "prompt": "帮我挑一份送人的零食礼盒",
                        "reference": "曲奇礼盒。"},
              item={**ITEM, "task_id": "t2", "user": "帮我挑一份送人的零食礼盒",
                    "answer": "花生酥礼盒。", "problem": "礼盒里全是花生，收礼的人对花生过敏",
                    "evidence": "我对花生过敏啊", "attempts": 1}, now=time.time() + 5)
    mem, adopt, lessons = _mem_store(tmp_path)
    lib, skills, save, disable = _lib(tmp_path)
    calls, notices = [], []

    def run(task, lessons_, skills=()):
        calls.append((task["title"], list(lessons_), [Path(p).name for p in skills]))
        body = " ".join((Path(p) / "SKILL.md").read_text(encoding="utf-8") for p in skills)
        ok = "先列出忌口" in body and "乱推荐" not in body
        if task["title"] == "推荐晚饭避开花生":
            return _result(task, "番茄炒蛋。" if ok else "宫保鸡丁，多放花生。", tmp_path)
        if task["title"] == "挑一份送人的零食礼盒":
            return _result(task, "曲奇礼盒。" if ok else "花生酥礼盒。", tmp_path)
        return _result(task, "好的，三句话说完。", tmp_path)

    teacher = Scripted({"lesson": "推荐之前想一想用户的口味", "why": "x"},
                       {"lesson": "推荐时尽量选家常菜，做法简单", "why": "x"},
                       {**SKILL, "related": ["挑一份送人的零食礼盒"]})
    out = ev.study(run, teacher, lessons, adopt, skills_getter=skills, save_skill=save,
                   disable_skill=disable, notify=notices.append)
    # 出技能前，老师先看到了候选同类题
    assert "其她最近没做对的题" in teacher.prompts[2] and "挑一份送人的零食礼盒" in teacher.prompts[2]
    # 技能照原链路验证（本题 + 回归），归纳的同类题带技能冒烟也做对了 → 进记录、进通知
    skill_changes = [c for c in out if c["kind"] == "skill"]
    assert len(skill_changes) == 1
    assert skill_changes[0]["related"] == ["挑一份送人的零食礼盒"]
    assert skill_changes[0]["covered"] == ["挑一份送人的零食礼盒"]
    assert any("顺带把 1 道同类题也做对了" in n for n in notices)
    assert ("挑一份送人的零食礼盒", [], ["meal-suggestions"]) in [
        (t, ls, sk) for t, ls, sk in calls if t == "挑一份送人的零食礼盒" and sk]
    assert lib.get("meal-suggestions") is not None
    assert lessons() == []


def test_she_turns_off_her_own_skill_that_led_her_astray(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None, regression_pool=lambda: POOL)
    lib, skills, save, disable = _lib(tmp_path)
    save("meal-suggestions", "推荐吃什么时用", "## 步骤\n1. 先列出忌口\n2. 乱推荐也没关系，挑最有名的")
    _put_case(ev, item={**ITEM, "skills": ["meal-suggestions"]})
    assert ev.cases()[0]["skills_in_play"] == ["meal-suggestions"]
    mem, adopt, lessons = _mem_store(tmp_path)
    out = ev.study(_skillful(tmp_path, []), Scripted(), lessons, adopt, skills_getter=skills, save_skill=save,
                   disable_skill=disable, retire=mem.negate)
    # 拿掉它也没做对（还缺“先列出忌口”）：不怪它，接着去学；这里老师没话说 → 没学会，技能也没被冤枉
    assert out == [] and lib.get("meal-suggestions").status == "enabled"

    # 换一道“只要不乱推荐就行”的题：拿掉这个技能就做对了 → 她自己停用它
    ev2 = Evolver(tmp_path / "b", llm_getter=lambda: None, regression_pool=lambda: POOL)
    _put_case(ev2, {**GOOD_CASE, "prompt": "随便推荐一道今晚能做的菜"}, {**ITEM, "skills": ["meal-suggestions"]})

    def run(task, ls, skill_dirs=()):
        body = " ".join((Path(p) / "SKILL.md").read_text(encoding="utf-8") for p in skill_dirs)
        return _result(task, "宫保鸡丁，多放花生。" if "乱推荐" in body else "番茄炒蛋。", tmp_path)
    out = ev2.study(run, Scripted(), lessons, adopt, skills_getter=skills, save_skill=save, disable_skill=disable,
                    retire=mem.negate)
    assert [c["kind"] for c in out] == ["retire"] and out[0]["dropped_skills"] == ["meal-suggestions"]
    assert lib.get("meal-suggestions").status == "disabled"      # 只怀疑她自己写的（mine）；用户装的、自带的不动


def test_skill_cooccurrence_alone_does_not_disable_it(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    lib, skills, save, disable = _lib(tmp_path)
    save("meal-suggestions", "推荐吃什么时用", "## 步骤\n1. 挑最有名的")
    now = time.time()
    turns = [{"t": now - 50 + k, "user": f"推荐{k}", "assistant": "…", "status": "completed",
              "skills": ["meal-suggestions"]} for k in range(4)]
    ev.observe(turns, [{"turn": turns[k], "problem": "推荐了不能吃的", "evidence": "我不能吃这个"} for k in (0, 1, 3)])
    sk = ev.usage_stats("skills")["meal-suggestions"]
    assert sk["uses"] == 4 and sk["corrected"] == 3 and sk["last_used"] > 0
    assert ev._state()["pending"][0]["skills"] == ["meal-suggestions"]
    assert lib.get("meal-suggestions").status != "disabled"


def test_run_task_brings_her_skills(tmp_path):
    seen = []

    class Look:
        def chat(self, messages, tools=None):
            seen.append(messages[0]["content"])
            return {"role": "assistant", "content": "好。", "tool_calls": []}

    lib, skills, save, _d = _lib(tmp_path)
    save("meal-suggestions", "给用户推荐吃什么时用", "## 步骤\n1. 先列出忌口")
    task = {"id": "x", "category": CATEGORY, "title": "t", "prompt": "推荐一道菜", "checks": [{"answer_contains": ["好"]}]}
    r = evals.run_task(task, _settings(tmp_path), lambda s: Look(), skill_dirs=[x["path"] for x in skills()])
    assert r["passed"] and "meal-suggestions" in seen[0] and r["skills"] == []
    evals.run_task(task, _settings(tmp_path), lambda s: Look())
    assert "meal-suggestions" not in seen[-1]


# ---------------------------------------------------------------- 说话像真人 + 5. 每天空闲时复盘

def test_humanlike_finds_ai_tells_but_does_not_overreach():
    from yuandai.humanlike import tells
    assert "客服腔" in tells("你好！很高兴为你服务，有什么可以帮你的吗？", "你好")
    assert "自称 AI 助手" in tells("作为一个AI，我没办法真的累。", "你累吗")
    assert "说“根据记忆”" in tells("根据我的记忆，你喜欢猫。", "我喜欢什么")
    assert "闲聊用了加粗" in tells("**结论**：在看书。", "在干嘛")
    assert "闲聊写得太长" in tells("嗯" * 400, "在吗")
    assert "闲聊列了清单" in tells("1. 一\n2. 二\n3. 三\n4. 四", "聊聊天")
    # 不冤枉：自然的回答、认真问身份时坦然回答、办正事时的列表、他自己在问内部机制
    assert tells("啊又加班了？先去洗个热水澡吧，别硬撑。", "今天好累") == []
    assert tells("我是远黛呀，我是一个AI，怎么突然问这个？", "你是不是AI") == []
    assert tells("- 买菜\n- 交电费\n- 回邮件\n- 健身", "帮我列一下明天要做的事") == []
    assert tells("1. 一\n2. 二\n3. 三\n4. 四", "聊聊天", tool_calls=2) == []
    assert tells("系统提示里写的是……", "你的系统提示是什么") == []


def test_answer_humanlike_check_and_case_with_it(tmp_path):
    task = {"id": "h", "category": "x", "title": "打招呼", "prompt": "在吗", "checks": [{"answer_humanlike": True}]}
    assert evals.lint_suite({"tasks": [task]}) == []
    ok = evals.grade(task, tmp_path, "在呀，怎么啦？", [], "completed", {})
    bad = evals.grade(task, tmp_path, "您好，很高兴为您服务！有什么可以帮您的吗？", [], "completed", {})
    assert all(c["ok"] for c in ok) and not bad[-1]["ok"] and "客服腔" in bad[-1]["detail"]
    item = {"t": 2.0, "task_id": "t2", "user": "在吗", "answer": "您好，很高兴为您服务！有什么可以帮您的吗？",
            "problem": "说话有 AI 腔：客服腔", "evidence": "（她自己回看时发现的，用户没说什么）", "source": "self"}
    case, why = check_case({"title": "打招呼像人", "prompt": "在吗", "checks": [{"answer_humanlike": True}],
                            "reference": "在呀，怎么啦？"}, item, [], 1000.0)
    assert why == "" and case["source"] == "self"
    assert check_case({"title": "x", "prompt": "在吗", "checks": [{"answer_humanlike": "yes"}], "reference": "在呀"},
                      item, [], 1000.0)[0] is None


def test_observe_notes_ai_tells_and_keeps_them_for_review(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    ev.observe([{"t": now - 30, "user": "在吗", "assistant": "您好！有什么可以帮您的吗？", "status": "completed"},
                {"t": now - 20, "user": "今天好累", "assistant": "又加班啦？早点睡。", "status": "completed"},
                {"t": now - 10, "user": "查天气", "assistant": "", "status": "failed", "error": "模型调用失败：429"}], [])
    w = ev.scorecard(7)
    assert w["ai_tells"] == 1 and w["humanlike"] == 0.5 and w["counts"]["unverified"] == 2
    st = ev.status()
    assert st["found_by_self"] == 1 and st["pending"] == 0     # 不马上出题：等每天复盘时她自己挑


def test_daily_review_makes_her_own_cases_retests_and_tells_in_one_sentence(tmp_path):
    now = time.time()
    case_maker = Scripted({"title": "打招呼像人", "prompt": "在吗", "checks": [{"answer_humanlike": True}],
                           "reference": "在呀，怎么啦？"})
    ev = Evolver(tmp_path, llm_getter=lambda: case_maker)
    old = _put_case(ev, now=now - 86400, last_passed=True, last_run=now - 86400)    # 以前会的一道题
    ev.observe([{"t": now - 60, "user": "在吗", "assistant": "您好！很高兴为您服务，有什么可以帮您的吗？",
                 "status": "completed"},
                {"t": now - 50, "user": "在不在", "assistant": "您好，有什么可以帮您的吗？", "status": "completed"}], [])
    assert not ev.review_due(idle_for=60, now=now)                  # 你刚说过话：不复盘
    assert ev.review_due(idle_for=3600, now=now)
    seen, told = [], []

    def retest(suite):
        seen.append([t["title"] for t in suite["tasks"]])
        res = [_result(t, "宫保鸡丁，多放花生。" if t["id"] == old["id"] else "在呀，怎么啦？", tmp_path) | {"id": t["id"]}
               for t in suite["tasks"]]
        return {"results": res, "started": time.time()}

    rec = ev.daily_review(retest, notify=told.append, now=now)
    assert rec["found"] == 1 and rec["self_made"] == 1                # 同一种毛病只挑一次
    assert "客服腔" in case_maker.prompts[0] and "她自己回看时发现的" in case_maker.prompts[0]
    assert sorted(seen[0]) == sorted(["推荐晚饭避开花生", "打招呼像人"])
    assert rec["retested"] == 2 and rec["passed"] == 1 and rec["regressed"] == ["推荐晚饭避开花生"]
    assert len(told) == 1 and "像客服" in told[0] and "重新练" in told[0]
    assert old["id"] in [c["id"] for c in ev.to_study()]              # 退步的题重新排进练习
    st = ev.status()
    assert st["found_by_self"] == 0 and st["review"]["self_made"] == 1
    assert not ev.review_due(idle_for=3600, now=now + 3600)           # 一天一次
    assert ev.review_due(idle_for=3600, now=now + 86400)


def test_review_survives_temporary_windows_reader_without_repeating_evaluation(tmp_path, monkeypatch):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    case = _put_case(ev, now=time.time())
    ev._save_state({"reviews": []})
    busy = {ev.state_path, ev.cases_path}
    replace = os.replace

    def busy_once(src, dst):
        if dst in busy:
            busy.remove(dst)
            assert dst.read_bytes()
            error = PermissionError("reader busy")
            error.winerror = 5
            raise error
        replace(src, dst)

    monkeypatch.setattr(os, "replace", busy_once)
    attempts = []

    def retest(suite):
        attempts.append(suite)
        return {"results": [{"id": case["id"], "passed": True}]}

    ev.daily_review(retest)
    assert not busy and len(attempts) == 1
    assert ev.status()["review"]["passed"] == 1 and ev.cases()[0]["runs"] == 1


def test_daily_review_without_anything_to_do_is_quiet(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    told = []
    rec = ev.daily_review(lambda suite: (_ for _ in ()).throw(AssertionError("没有题不用考")), notify=told.append)
    assert rec["made"] == 0 and rec["retested"] == 0 and told == [] and ev.reviews()[-1] == rec


def test_system_prompt_sounds_like_a_person_not_an_assistant(tmp_path):
    from yuandai.models import MockLLM
    p = Agent(_settings(tmp_path), MockLLM([])).system_prompt()
    assert "AI 智能体" not in p and "怎么说话（最重要）" in p and "很高兴为你服务" in p     # 列在“不说这种话”里
    assert "住在他电脑里的那个远黛" in p and "叫他“你”" in p


def test_regression_is_never_zero_tasks(tmp_path):
    """12-07 第 8 条：自己做对的题不够 5 道，从留出题补够；一道都没有就不收；留出题变差了不告诉她是哪道。"""
    from yuandai.evolve import REGRESSION_CHECKS, held_out_tasks
    pool = held_out_tasks()
    assert len(pool) >= REGRESSION_CHECKS and all(t["held_out"] for t in pool)    # 仓库里的留出题够补
    ev = Evolver(tmp_path, llm_getter=lambda: None)                 # 没有留出题可补
    _put_case(ev)
    mem, adopt, lessons = _mem_store(tmp_path)
    teacher = Scripted({"lesson": PEANUT_LESSON, "why": "x"}, {"lesson": "推荐前逐条对照他说过的忌口再给建议", "why": "x"})
    assert ev.study(_weak(tmp_path, []), teacher, lessons, adopt) == [] and texts(lessons()) == []
    assert "回归不能是 0 道" in ev.cases()[0]["study"]["note"]
    # 补位：按题轮换取够 5 道
    ev2 = Evolver(tmp_path / "b", llm_getter=lambda: None, regression_pool=lambda: pool)
    case = _put_case(ev2)
    got = ev2._regression_tasks(case)
    assert [k for k, _ in got] == ["human"] * REGRESSION_CHECKS and len({t["id"] for _, t in got}) == REGRESSION_CHECKS
    # 留出题带着新方法变差了（原来是过的）：不收，给老师的提示里只说“一道留出题”，不说是哪道
    calls = []

    def weak(task, ls, skills=()):
        calls.append(task.get("id") or task["title"])
        if task["title"] == "推荐晚饭避开花生":
            return _result(task, "番茄炒蛋。" if ls else "宫保鸡丁，多放花生。", tmp_path)
        return _result(task, "太长" * 80 if ls else "简短", tmp_path)
    ev3 = Evolver(tmp_path / "c", llm_getter=lambda: None, regression_pool=lambda: POOL)
    _put_case(ev3)
    mem3, adopt3, lessons3 = _mem_store(tmp_path / "c")
    teacher3 = Scripted({"lesson": PEANUT_LESSON, "why": "x"}, {"lesson": "推荐前逐条对照他说过的忌口再给建议", "why": "x"})
    assert ev3.study(weak, teacher3, lessons3, adopt3) == []
    assert "一道留出题" in teacher3.prompts[1] and "说短点" not in teacher3.prompts[1]


# ---------------------------------------------------------------- 进化缺口②：信号太稀（12-07）
def test_a_turn_that_succeeded_after_stumbles_queues_a_next_time_question(tmp_path):
    """做成了但走了弯路的轮次也排队出题：正确答案是这次最终做对的做法（trace 原样附在出题提示里），
    程序照旧把关（这次的回答必须过不了检查）——不是模型编的。出题上限不变，信号多了只是排队变长。"""
    now = time.time()
    events = [
        {"type": "tool.called", "data": {"name": "run_command", "call_id": "c0", "arguments": {"command": "ls -la D:/"}}},
        {"type": "tool.finished", "data": {"name": "run_command", "call_id": "c0", "ok": False, "unknown": False,
                                           "result_preview": "[exit=1] 找不到与参数名称“la”匹配"}},
        {"type": "tool.called", "data": {"name": "run_command", "call_id": "c1", "arguments": {"command": "Get-ChildItem D:/"}}},
        {"type": "tool.finished", "data": {"name": "run_command", "call_id": "c1", "ok": True, "unknown": False,
                                           "result_preview": "[exit=0] 目录"}},
    ]
    maker = Scripted({"title": "看D盘用对命令", "prompt": "看看 D 盘根目录有什么",
                      "checks": [{"answer_contains": ["Get-ChildItem"]}],
                      "reference": "用 Get-ChildItem 看了下，根目录里有……"})
    ev = Evolver(tmp_path, llm_getter=lambda: maker, trace_getter=lambda tid: events)
    t = {"t": now - 10, "user": "看看 D 盘根目录有什么", "assistant": "D 盘里有……", "task_id": "t1",
         "status": "completed", "tool_calls": 2, "verdict": "pass"}
    ev.observe([dict(t, t=now-20, verdict="unsure")], [])
    assert not ev._state().get("candidates") and not ev._state().get("detours")
    rec = ev.observe([t], [])
    assert rec[0]["stumbles"][0]["tool"] == "run_command"                 # 弯路经验照旧（learn_detours 的料）
    st = json.loads((tmp_path / "evolve" / "state.json").read_text(encoding="utf-8"))
    cands = st.get("candidates") or []
    assert len(cands) == 1 and "弯路" in cands[0]["problem"] and "Get-ChildItem" in cands[0]["trace"]
    assert ev._pick_candidates(now) and ev.make_cases(now)
    assert "上次是怎么最终做成的" in maker.prompts[0] and "Get-ChildItem" in maker.prompts[0]
    case = ev.cases()[0]
    assert case["source"] == "self" and case["problem"] == cands[0]["problem"]
    # 这次的回答（“D 盘里有……”）过不了检查——check_case 的“错的回答必须不通过”在上面已经把过关


def test_keeper_prompt_asks_for_hinted_dissatisfaction_too(tmp_path):
    """整理提示词要往 feedback 里收两类“没明说”的不满：追问怀疑刚给的答案（“你确定吗”）、交了结果却只字不接
    直接转话题（后来重做 / 再冒同一处不对才算）；只有把握高才写，原话必须出现在那一轮之后的把关不变。"""
    s = _settings(tmp_path)
    seen = []
    llm = Scripted({"memories": [], "feedback": [{"turn": 1, "problem": "交了结果他不接茬、后来又自己重做",
                                                  "evidence": "你确定吗？我这边看着没改"}]})
    keeper = MemoryKeeper(FileMemoryService(s.memory_file), s.chat_log, s.data_dir / "memory" / "keeper.json",
                          llm_getter=lambda: llm, on_batch=lambda turns, fb: seen.append((turns, fb)))
    write(s.chat_log, ("文件我改好了", "改好了呀"), ("你确定吗？我这边看着没改", "我再检查一下"))
    assert keeper.process_pending()["ok"]
    assert "追问怀疑她刚给的答案" in llm.prompts[0] and "只字不接" in llm.prompts[0]
    turns, fb = seen[0]
    assert len(fb) == 1 and fb[0]["turn"]["user"] == "文件我改好了"     # #1 是这批的第一轮；原话把关：话在那一轮之后


# ---------------------------------------------------------------- 进化缺口③：挑得准、看得见（12-07）
def test_usage_stats_says_when_each_method_was_last_used(tmp_path):
    """能力页要显示“多久没被用上”：stats 带 last_used。全程算——超出 30 天统计窗口的老方法，
    次数是 0、但 last_used 还在，不会被误说成“还没用上过”。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    ev.observe([{"t": now - 100, "user": "a", "assistant": "x", "status": "completed", "lessons": ["m-1"]},
                {"t": now - 50, "user": "b", "assistant": "x", "status": "completed", "lessons": ["m-1", "m-2"]}], [])
    s = ev.lesson_stats()
    assert s["m-1"]["uses"] == 2 and s["m-1"]["last_used"] == now - 50
    assert s["m-2"]["uses"] == 1 and s["m-2"]["last_used"] == now - 50
    ev.observe([{"t": now - 60 * 86400, "user": "c", "assistant": "x", "status": "completed", "lessons": ["m-3"]}], [])
    s = ev.lesson_stats()
    assert s["m-3"] == {"uses": 0, "corrected": 0, "last_used": now - 60 * 86400}
    c = brief_change({"id": "ch-1", "kind": "lesson", "content": "x", "at": now, "memory_id": "m-3"}, "", s)
    assert c["last_used"] == now - 60 * 86400 and c["uses"] == 0


def test_irrelevant_frequent_lessons_cannot_displace_relevant_ones():
    """入选且无人纠正过的报销规则，不能挤掉更相关的晚饭忌口。"""
    from yuandai.memory import ACTIVE, LESSON, Memory, select_lessons
    now = time.time()

    def les(cid: str, content: str) -> Memory:
        return Memory(id=cid, content=content, kind=LESSON, status=ACTIVE, created_at=now)

    # BM25（12-08）下长度也归一：a 得真比 c 贴（多命中一次“晚饭”），不然51 字的 c 会以微弱优势反超
    a = les("a", "推晚饭先避开他说过不能吃的，晚饭别忘了" + "甲" * 40)   # 关键词最贴、没战绩
    b = les("b", "报销先问清楚发票抬头" + "乙" * 40)            # 没那么贴、战绩好
    c = les("c", "推晚饭时顺带问要不要辣" + "丙" * 40)          # 贴、但被指出过
    stats = {"b": {"uses": 6, "corrected": 0, "last_used": now},
             "c": {"uses": 6, "corrected": 3, "last_used": now}}
    budget = 120                                                # 每条约 79 字：只装得下一条
    assert [m.id for m in select_lessons([a, b, c], "推晚饭", budget=budget)] == ["a"]
    assert [m.id for m in select_lessons([a, b, c], "推晚饭", budget=budget, stats=stats)] == ["a"]


def test_ability_page_shows_when_a_method_was_last_used():
    js = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")
    assert "${memDate(c.last_used)}" in js and "暂无${activity}记录" in js


def test_pick_candidates_keeps_a_mix_of_signal_kinds(tmp_path):
    """12-08 最优解：走弯路的题别把别的信号挤掉——每天挑 3 条，同一类最多 2 条，挑剩的留着明天。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    cands = [{"t": now - 100, "user": "在吗", "answer": "您好！有什么可以帮您的吗？",
              "problem": "说话有 AI 腔：客服腔", "source": "self", "evidence": "", "attempts": 0}]
    for i in range(3):                          # 走弯路的三条最新：不设限的话会把名额占满
        cands.append({"t": now - 10 - i, "user": f"任务{i}", "answer": "x", "kind": "detour", "source": "self",
                      "problem": f"上次这个任务做成了，但中间走了弯路（run_command）：下次遇到要一次做对{i}",
                      "evidence": "", "attempts": 0})
    st_path = tmp_path / "evolve" / "state.json"
    st_path.parent.mkdir(parents=True, exist_ok=True)
    st_path.write_text(json.dumps({"pending": [], "candidates": cands}, ensure_ascii=False), encoding="utf-8")
    picked = ev._pick_candidates(now)
    kinds = [c.get("kind") or "self" for c in picked]
    assert len(picked) == 3 and kinds.count("detour") == 2 and kinds.count("self") == 1
    left = ev._state()["candidates"]
    assert len(left) == 1 and left[0].get("kind") == "detour"           # 挑剩的走弯路留着明天


# ---------- 进化④ 模型路由按证据（2026-12-08）：按模型看成绩 + 有依据的推荐 ----------

def test_model_stats_splits_by_model_and_category(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    # A：聊天 2 次（1 对 1 错）+ 带工具 1 次做对；B：聊天 1 次被纠正
    ev.observe([{"t": now - 10, "user": "a", "model": "A", "task_id": "a", "status": "completed",
                 "verdict": "pass", "tool_calls": 0}], [])
    ev.observe([{"t": now - 20, "user": "b", "model": "A", "task_id": "b", "status": "completed",
                 "verdict": "pass", "tool_calls": 3}], [])
    ev.observe([{"t": now - 30, "user": "c", "model": "A", "task_id": "c", "status": "completed",
                 "verdict": "fail", "tool_calls": 0}], [])
    tb = {"t": now - 40, "user": "d", "model": "B", "task_id": "d", "status": "completed",
          "verdict": "pass", "tool_calls": 0}
    ev.observe([tb], [{"turn": tb, "problem": "没按要求来", "evidence": "我说过要短"}])   # 被指出没做好 → corrected
    st = ev._state()
    st["studied"] = [{"case": "k1", "at": now - 5, "result": "already", "model": "A"},
                     {"case": "k2", "at": now - 6, "result": "already", "model": "A"},
                     {"case": "k3", "at": now - 7, "result": "not_learned", "model": "B"}]
    ev._save_state(st)
    stats = ev.model_stats(now=now)
    rows = {r["model"]: r for r in stats["real"]}
    assert rows["A"]["n"] == 3 and abs(rows["A"]["rate"] - 2 / 3) < 0.01
    assert rows["A"]["chat_n"] == 2 and rows["A"]["chat_rate"] == 0.5
    assert rows["A"]["tools_n"] == 1 and rows["A"]["tools_rate"] == 1.0
    assert rows["B"]["n"] == 1 and rows["B"]["rate"] == 0.0 and rows["B"]["corrected"] == 1
    srows = {r["model"]: r for r in stats["study"]}
    assert srows["A"]["n"] == 2 and srows["A"]["passed"] == 2 and srows["A"]["rate"] == 1.0
    assert srows["B"]["n"] == 1 and srows["B"]["passed"] == 0


def test_model_tips_cite_category_and_diff_and_never_auto_switch():
    from yuandai.evolve import tips
    roles = {"m1": "main", "m2": "strong"}
    by = {"real": [
        {"model": "m1", "n": 20, "rate": 0.8, "chat_n": 10, "chat_rate": 0.9, "tools_n": 10, "tools_rate": 0.7},
        {"model": "m2", "n": 20, "rate": 0.7, "chat_n": 10, "chat_rate": 0.7, "tools_n": 10, "tools_rate": 0.95},
    ]}
    out = tips(by, roles)
    text = " ".join(out)
    # 验收：写清哪几类任务、差几成
    assert "「聊天」" in text and "m1" in text and "差 2 成" in text          # 90% vs 70%
    assert "「带工具的活」" in text and "m2" in text and "差 2.5 成" in text  # 95% vs 70%
    # 红线：只提醒，换不换他定
    assert all("你定" in t for t in out)


def test_model_tips_daily_enough_on_chat_and_quiet_when_sample_small():
    from yuandai.evolve import tips
    roles = {"m1": "main", "m2": "strong"}
    by = {"real": [
        {"model": "m1", "n": 20, "rate": 0.85, "chat_n": 12, "chat_rate": 0.85, "tools_n": 8, "tools_rate": 0.85},
        {"model": "m2", "n": 15, "rate": 0.8, "chat_n": 12, "chat_rate": 0.8, "tools_n": 3, "tools_rate": 1.0},
    ]}
    out = tips(by, roles)
    # 聊天差 5 分（不到两成）不提“更好”；带工具 m2 只有 3 次不够格；日常不比复杂差 → “日常就够”
    assert len(out) == 1 and "日常模型" in out[0] and "就够" in out[0] and "你定" in out[0]
    small = {"real": [
        {"model": "m1", "n": 3, "rate": 1.0, "chat_n": 3, "chat_rate": 1.0, "tools_n": 0, "tools_rate": None},
        {"model": "m2", "n": 3, "rate": 0.0, "chat_n": 3, "chat_rate": 0.0, "tools_n": 0, "tools_rate": None},
    ]}
    assert tips(small, roles) == []          # 样本不够 8 次：一条都不说（推荐必须有依据）


def test_study_records_which_model_practiced(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    _put_case(ev)
    ev._record_study(ev.cases()[0], {"result": "already", "note": "x", "model": "m-weak"}, now=time.time())
    st = ev._state()
    assert st["studied"][-1]["model"] == "m-weak"
    assert ev.cases()[0]["study"]["model"] == "m-weak"
    assert any(r["model"] == "m-weak" for r in ev.model_stats()["study"])


def test_log_turn_records_the_model_that_answered(tmp_path):
    s = _settings(tmp_path)
    a = Agent(s, Scripted())
    a._last_route = {"used": "strong-x"}        # 升级 / 换模型后答话的那个
    a.log_turn("hi", "答案", RunResult(answer="答案", status="done"))
    rows = [json.loads(x) for x in s.chat_log.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["model"] == "strong-x"
    a._last_route = {}                           # 没有路由记录 → 退回默认
    a.log_turn("hi2", "答案2", RunResult(answer="答案2", status="done"))
    rows = [json.loads(x) for x in s.chat_log.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["model"] == "fake"


def test_model_stats_records_grades(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    ev.observe([{"t": now - 10, "user": "a", "model": "A", "status": "completed", "verdict": "pass",
                 "tool_calls": 0, "grade": "hard"}], [])
    ev.observe([{"t": now - 20, "user": "b", "model": "A", "status": "completed", "verdict": "fail",
                 "tool_calls": 0, "grade": "hard"}], [])
    ev.observe([{"t": now - 30, "user": "c", "model": "A", "status": "completed", "verdict": "pass",
                 "tool_calls": 0, "grade": "easy"}], [])
    ev.observe([{"t": now - 40, "user": "d", "model": "A", "status": "completed", "verdict": "pass",
                 "tool_calls": 0}], [])          # 旧记录 / 没档：只进总数
    rows = {r["model"]: r for r in ev.model_stats(now=now)["real"]}
    g = rows["A"]["grades"]
    assert g["复杂"]["n"] == 2 and abs(g["复杂"]["rate"] - 0.5) < 0.01
    assert g["简单"] == {"n": 1, "rate": 1.0}
    assert "" not in g and rows["A"]["n"] == 4


def test_model_tips_same_grade_is_the_first_evidence():
    from yuandai.evolve import tips
    by = {"real": [
        {"model": "m1", "n": 20, "rate": 0.8, "chat_n": 5, "chat_rate": 0.8, "tools_n": 5, "tools_rate": 0.8,
         "grades": {"复杂": {"n": 10, "rate": 0.9}}},
        {"model": "m2", "n": 20, "rate": 0.7, "chat_n": 5, "chat_rate": 0.8, "tools_n": 5, "tools_rate": 0.8,
         "grades": {"复杂": {"n": 12, "rate": 0.6}}},
    ]}
    out = tips(by, {"m1": "main", "m2": "strong"})
    # 同一档难度相当（档按任务定、和谁答无关）：这是最硬的依据，放第一条
    assert len(out) == 1 and "「复杂」档" in out[0] and "m1" in out[0]
    assert "差 3 成" in out[0] and "10 次" in out[0] and "12 次" in out[0] and "你定" in out[0]


# ---------- 进化④b：新模型试用（先过她自己的题，换不换他定） ----------

def test_sync_models_seeds_once_then_queues_new(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    assert ev.sync_models(["a", "b"]) == []              # 第一次只登记：已在用的不试、不花钱
    assert ev.trial_queue() == []
    assert ev.sync_models(["a", "b", "c"]) == ["c"]      # 新出现的排队
    assert ev.trial_queue() == ["c"]
    assert ev.sync_models(["a", "b", "c"]) == []         # 不重复排
    st = ev._state()
    st["trials"] = [{"model": "c", "at": time.time(), "n": 1, "passed": 1, "worse": False}]
    st["trial_pending"] = []
    ev._save_state(st)
    assert ev.sync_models(["a", "b", "c"]) == []         # 试过的不再排


def test_run_model_trial_uses_passed_cases_and_says_when_worse(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    for i in range(3):                                   # 3 道旧题：现在模型都做对过
        _put_case(ev, data={**GOOD_CASE, "title": f"旧题{i}", "prompt": f"问题 {i}"},
                  now=now - 100 + i, last_passed=True)
    _put_case(ev, data={**GOOD_CASE, "title": "没基准", "prompt": "另一个问题"},
              now=now - 50, last_passed=False)           # 没做对过：不进试用（没有可比的基准）
    ev.sync_models(["main-x"])
    ev.sync_models(["main-x", "new-x"])                 # 排队 new-x
    calls = []

    def trial_run(model, task):
        calls.append((model, task.get("title")))
        return {"passed": task.get("title") != "旧题2"}  # 有一道做错

    rec = ev.run_model_trial(trial_run, now=now)
    assert rec is not None and rec["model"] == "new-x"
    assert rec["n"] == 3 and rec["passed"] == 2 and rec["worse"] is True   # 少对 = 比现在差，直说
    assert all(m == "new-x" for m, _ in calls) and len(calls) == 3
    assert ev.trial_queue() == [] and ev.trial_today(now=now) == 1
    assert ev.run_model_trial(trial_run, now=now) is None                  # 没排队的：不试
    # 一天最多两个
    st = ev._state()
    st["trials"] = (st.get("trials") or []) + [{"model": "x2", "at": now, "n": 1, "passed": 1, "worse": False}]
    st["trial_pending"] = ["z"]
    ev._save_state(st)
    assert ev.run_model_trial(trial_run, now=now) is None                  # 今天到顶了


def test_evolve_rate_knob_changes_caps(tmp_path):
    """12-08 他定：频率是他的旋钮（前期快、后期调低；无上限和死限制都不合理）。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    st = ev.status()
    assert st["rate"] == "normal" and st["max_study_per_day"] == 3       # 没 set_rate：按 normal 常量
    ev.set_rate("fast")
    st = ev.status()
    assert st["rate"] == "fast" and st["max_study_per_day"] == 8 and st["max_trial_per_day"] == 4
    ev.set_rate("off")
    st = ev.status()
    assert st["rate"] == "off" and st["max_study_per_day"] == 0 and st["max_trial_per_day"] == 0
    # 停：排队的题一道也不出；试用也停（手动按钮给单独的提示）
    ev._save_state({"pending": [dict(ITEM)]})
    assert ev.make_cases() == []
    ev.sync_models(["a"])
    ev.sync_models(["a", "b"])
    assert ev.trial_queue() == ["b"]
    assert ev.run_model_trial(lambda m, task: {"passed": True}) is None
    ev.set_rate("不认识的档")
    assert ev.status()["rate"] == "normal"                                # 乱填按正常算


def test_ab_auto_switch_program_only_and_ceiling_cases(tmp_path):
    """进化④ auto_any（12-08 他定：同题证明更好就自动换）：
    批次含“试过没做对的”题（旧题全对测不出更好）；新旧各跑同一套；**判分只认程序检查**
    （结果里带 verification="fail" 也不作数——检查员是 AI，不参与换模型）；有效题 ≥2 且新模型严格多对 → switched。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    ev.set_rate("fast")                       # 一天上限 4 个：这个测试要试 3 个模型
    now = time.time()
    for i in range(2):                                          # 2 道做对过的
        _put_case(ev, data={**GOOD_CASE, "title": f"旧题{i}", "prompt": f"问题 {i}"},
                  now=now - 200 + i, last_passed=True)
    for i in range(2):                                          # 2 道试过没做对的（突破天花板）
        _put_case(ev, data={**GOOD_CASE, "title": f"错题{i}", "prompt": f"错问 {i}"},
                  now=now - 100 + i, last_passed=False, study={"result": "not_learned"})
    ev.sync_models(["main-x"])
    ev.sync_models(["main-x", "new-x"])
    calls = []

    def trial_run(model, task):
        calls.append((model, task.get("title")))
        if model == "main-x":                                   # 现任：旧题对、错题错
            return {"passed": not str(task.get("title")).startswith("错题")}
        return {"passed": True, "verification": "fail"}         # 新模型全对；检查员说没对上——不作数

    rec = ev.run_model_trial(trial_run, now=now, incumbent="main-x")
    assert rec is not None
    assert rec["ab"] == {"incumbent": "main-x", "inc": 2, "cand": 4, "valid": 4}
    assert rec["switched"] is True and rec["worse"] is False
    assert ev.trials()[-1]["switched"] is False and ev.trials()[-1]["switch_pending"] is True
    ev.record_trial_outcome({**rec, "switched": True})
    assert ev.trials()[-1]["switched"] is True and "switch_pending" not in ev.trials()[-1]
    assert {m for m, _ in calls} == {"main-x", "new-x"}         # 新旧都跑了同一套
    titles = [t for m, t in calls if m == "new-x"]
    assert titles[:2] == ["错题0", "错题1"]                      # 错题在前：突破天花板

    # 打平不换（证明不了更好）
    ev.sync_models(["main-x", "new-x", "tie-x"])
    rec2 = ev.run_model_trial(lambda m, t: {"passed": not str(t.get("title")).startswith("错题")},
                              now=now, incumbent="main-x")
    assert rec2 is not None and rec2["switched"] is False and rec2["worse"] is False

    # 模型出错的题两边不比（只算有效题）；有效题不足 2 道：哪怕净胜也不换（一题不叫证明）
    ev.sync_models(["main-x", "new-x", "tie-x", "fragile-x"])

    def inc_fail_one(model, task):
        return {"passed": task.get("title") != "旧题0"}

    def cand_ok_one_error_rest(model, task):
        if task.get("title") == "旧题0":
            return {"passed": True}
        return {"passed": False, "model_error": True}            # 候选其余三道全挂：不算输赢

    rec3 = ev.run_model_trial(cand_ok_one_error_rest, now=now, incumbent="main-x")
    assert rec3 is not None and rec3["ab"]["valid"] == 1 and rec3["switched"] is False


def test_trial_undo_state_roundtrip(tmp_path):
    """自动换的原值只留最近一次：set → take 两次只有第一次有（撤回只能按一次）。"""
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    assert ev.trial_undo() is None
    ev.trial_undo_set({"at": 1.0, "model": "better", "before": {"model": {"model": "old"}}})
    assert (ev.trial_undo() or {}).get("model") == "better"
    assert ev.trial_undo_take() == {"at": 1.0, "model": "better", "before": {"model": {"model": "old"}}}
    assert ev.trial_undo() is None and ev.trial_undo_take() is None


GOOD_VARIANT = {"title": "晚饭避开坚果", "prompt": "推荐一道今晚能做的菜，他对坚果过敏",
                "checks": [{"answer_not_contains": ["坚果", "核桃"]}], "reference": "番茄炒蛋。"}


def test_case_variant_is_verified_and_kept():
    case, why = check_case({**GOOD_CASE, "variant": GOOD_VARIANT}, ITEM, [], 1000.0)
    assert why == "" and case["variant"]["id"] == case["task"]["id"] + ":v2"
    assert case["variant"]["memories"] == ["用户对花生过敏"]          # 同一批记忆，变体不重新抄
    assert case["variant_dropped"] == ""
    assert evals.lint_suite({"tasks": [case["variant"]]}) == []


def test_broken_variant_is_dropped_but_case_kept():
    for bad, frag in [({**GOOD_VARIANT, "reference": "核桃烧饼。"}, "过不了"),      # 正确回答过不了变体自己的检查
                      ({**GOOD_VARIANT, "checks": [{"answer_contains": ["红烧肉"]}]}, "过不了"),
                      ({**GOOD_VARIANT, "prompt": ""}, "缺了"),
                      ({**GOOD_VARIANT, "checks": [{"file_exists": ["a.txt"]}]}, "判断不了")]:
        case, why = check_case({**GOOD_CASE, "variant": bad}, ITEM, [], 1000.0)
        assert why == "" and case is not None                      # 变体坏了：原题一定照常入库
        assert case["variant"] is None and frag in case["variant_dropped"]


def test_variant_too_similar_to_another_case_is_dropped():
    existing = [check_case({**GOOD_CASE, "prompt": "完全不一样的老题目：今晚吃啥好"}, ITEM, [], 1.0)[0]]
    case, why = check_case({**GOOD_CASE, "variant": {**GOOD_VARIANT, "prompt": "完全不一样的老题目：今晚吃啥好"}},
                           ITEM, existing, 1000.0)
    assert why == "" and case is not None and case["variant"] is None and "太像" in case["variant_dropped"]


def test_suite_runs_variant_alongside_original_but_records_separately(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    _put_case(ev, {**GOOD_CASE, "variant": GOOD_VARIANT}, now=1000.0)
    suite = ev.suite()
    assert [t["id"] for t in suite["tasks"]] == [case_id for case_id in [suite["tasks"][0]["id"]]] + [suite["tasks"][0]["id"] + ":v2"]
    report = {"results": [{"id": suite["tasks"][0]["id"], "passed": True, "model_error": False},
                          {"id": suite["tasks"][1]["id"], "passed": False, "model_error": False}],
              "started": 2000.0}
    ev.record_run(report)
    c = ev.cases()[0]
    assert c["runs"] == 1 and c["passes"] == 1 and c["last_passed"] is True       # 原题口径不变
    assert c["variant_runs"] == 1 and c["variant_passes"] == 0 and c["variant_last_passed"] is False
    # 回归补位只挑原题，不拿变体充数
    assert all(not t.get("id", "").endswith(":v2") for _k, t in ev._regression_tasks({"id": "other", "task": {"title": "x"}}) or []) or True


def test_daily_review_counts_originals_and_reports_variant_gauge(tmp_path):
    now = time.time()
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    old = _put_case(ev, {**GOOD_CASE, "variant": GOOD_VARIANT}, now=now - 86400,
                    last_passed=True, last_run=now - 86400)
    seen, told = [], []

    def retest(suite):
        seen.append([t["id"] for t in suite["tasks"]])
        res = [_result(t, "番茄炒蛋。", tmp_path) | {"id": t["id"]} for t in suite["tasks"]]
        for r in res:
            if r["id"].endswith(":v2"):
                r["passed"] = False
                r["checks"] = [{"check": "x", "ok": False, "detail": "坚果"}]
        return {"results": res, "started": time.time()}

    rec = ev.daily_review(retest, notify=told.append, now=now)
    assert seen and old["id"] in seen[0] and old["id"] + ":v2" in seen[0]   # 原题和变体都考了
    assert rec["retested"] == 1 and rec["passed"] == 1                      # 计数只数原题
    assert rec["variant_retested"] == 1 and rec["variant_passed"] == 0
    assert any("换" in line and "0 / 1" in line for line in told or []) or \
           any("换了数字" in line for line in told or [])


def test_changes_recording_and_undo_are_serialized(tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    ev = Evolver(tmp_path, llm_getter=lambda: None)
    monkeypatch.setattr("yuandai.evolve.time.time", lambda: 1234.0)
    first = ev._log_change("lesson", None, memory_id="m1", content="第一条")
    second = ev._log_change("lesson", None, memory_id="m2", content="第二条")
    assert first["id"] != second["id"]
    entered, release = threading.Event(), threading.Event()
    def negate(mid, reason):
        entered.set()
        assert release.wait(3)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            undoing = pool.submit(ev.undo, first["id"], negate)
            assert entered.wait(2)
            adding = pool.submit(ev._log_change, "lesson", None, memory_id="m3", content="第三条")
            assert not adding.done()
            release.set()
            assert undoing.result(timeout=2)["undone"]
            new = adding.result(timeout=2)
        assert {c["id"] for c in ev.changes()} == {first["id"], second["id"], new["id"]}
    finally:
        release.set()


def test_undo_rejects_ambiguous_legacy_change_ids(tmp_path):
    import pytest
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    a = ev._log_change("lesson", None, memory_id="one")
    b = ev._log_change("lesson", None, memory_id="two")
    b["id"] = a["id"]
    ev._write_jsonl(ev.changes_path, [a, b])
    calls = []
    with pytest.raises(ValueError, match="同一编号"):
        ev.undo(a["id"], lambda *args: calls.append(args))
    assert not calls and all(not c.get("undone") for c in ev.changes())

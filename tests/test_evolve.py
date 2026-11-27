"""她自己进化的地基：真实成绩 + 自己出的题（evolve.py）以及自动整理里的“有没有做好”判断。不需要 API Key、不联网。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import evals
from yuandai.agent import Agent, RunResult
from yuandai.config import Settings
from yuandai.evolve import CATEGORY, MAX_PER_DAY, Evolver, check_case, signal_of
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
    assert signal_of({"status": "completed"}) == "ok"
    assert signal_of({"status": "completed", "verdict": "fail"}) == "unfinished"
    assert signal_of({"status": "partial"}) == "unfinished"
    assert signal_of({"status": "failed", "error": "远黛内部出错"}) == "failed"
    assert signal_of({"status": "failed", "error": "模型调用失败：HTTP 429"}) == "model_error"
    assert signal_of({"status": "stopped"}) == "stopped"
    assert signal_of({}) == "ok"                  # 以前的日志没有结果字段：当作做好了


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

def test_scorecard_counts_and_late_corrections(tmp_path):
    ev = Evolver(tmp_path, llm_getter=lambda: None)
    now = time.time()
    t1 = {"t": now - 100, "user": "推荐一道菜", "assistant": "宫保鸡丁", "status": "completed"}
    t2 = {"t": now - 50, "user": "查一下天气", "assistant": "", "status": "failed", "error": "模型调用失败：429"}
    t3 = {"t": now - 40, "user": "写个文件", "assistant": "写了", "status": "partial"}
    ev.observe([t1, t2, t3], [])
    w = ev.scorecard(7)
    assert w["valid"] == 2 and w["counts"]["ok"] == 1 and w["counts"]["unfinished"] == 1 and w["rate"] == 0.5
    # 下一批里用户说上一批那一轮不对：那一轮以后来的为准
    t4 = {"t": now - 10, "user": "我对花生过敏啊", "assistant": "抱歉", "status": "completed"}
    ev.observe([t4], [{"turn": dict(t1), "problem": "推荐了带花生的菜", "evidence": "我对花生过敏啊"}])
    w = ev.scorecard(7)
    assert w["counts"]["corrected"] == 1 and w["counts"]["ok"] == 1 and w["valid"] == 3
    assert ev.status()["pending"] == 1
    ev.observe([t4], [])                           # 同一轮不重复记
    assert ev.scorecard(7)["valid"] == 3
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

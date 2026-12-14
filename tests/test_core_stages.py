"""内核六段（yuandai/core/）：理解 → 取记忆 → 计划 → 执行 → 自检 → 汇报。每段记账（stages.Ledger）、自检按顺序过关（check.py）、
每段有自己的小考（exams.py）。不联网。"""
from __future__ import annotations

import pytest

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.core import check, exams
from yuandai.core.stages import ACT, CHECK, PLAN, RECALL, REPORT, STAGES, UNDERSTAND, Ledger
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM, StreamAbandoned
from yuandai.tasks import STOPPED
from yuandai.tools import ToolRegistry


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=12)


def make_agent(settings, script):
    agent = Agent(settings, MockLLM(script), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent


def stages_of(agent, task_id):
    ev = [e for e in agent.tasks.events(task_id) if e["type"] == "core.stages"]
    assert len(ev) == 1                                         # 每个任务一条
    return ev[0]["data"]


# ---------------------------------------------------------------- 账本本身

def test_ledger_records_used_skipped_failed_and_untouched():
    led = Ledger()
    led.note(UNDERSTAND, grade="hard", images=None, files="")    # 空的不记
    led.add(ACT, "calls")
    led.add(ACT, "calls")
    led.skip(RECALL, "还没有记忆")
    led.skip(ACT, "不会覆盖用过的")
    led.fail(REPORT, "没做完：出错")
    for i in range(20):
        led.push(CHECK, "asks", "verify")
    s = led.summary()
    assert set(s["stages"]) == set(STAGES) and "resumed" not in s and s["s"] >= 0
    st = s["stages"]
    assert st[UNDERSTAND] == {"grade": "hard", "outcome": "used", "ms": 0}
    assert st[ACT]["calls"] == 2 and st[ACT]["outcome"] == "used"
    assert st[RECALL]["outcome"] == "skipped" and st[RECALL]["why"] == "还没有记忆"
    assert st[REPORT]["outcome"] == "failed" and st[PLAN]["outcome"] == "none"
    assert len(st[CHECK]["asks"]) == 12                          # 列表最多记 12 个
    brief = {b["k"]: b for b in led.brief()}
    assert brief[UNDERSTAND]["name"] == "理解" and brief[UNDERSTAND]["text"] == "任务分类：复杂"
    assert brief[PLAN]["text"] == "未执行" and brief[RECALL]["text"] == "还没有记忆"
    assert brief[REPORT]["text"].startswith("出错：") and brief[CHECK]["text"] == "检查提示：验收未完成"
    assert Ledger(resumed=True).summary()["resumed"] is True


def test_time_adds_up_and_marks_the_stage_failed_on_errors_but_not_on_stop():
    clock = [0.0]
    led = Ledger(clock=lambda: clock[0])
    with led.time(ACT):
        pass
    with pytest.raises(ValueError):
        with led.time(ACT):
            raise ValueError("坏了")
    assert led.outcome(ACT) == "failed" and "ValueError: 坏了" in led.rows[ACT]["why"]
    with pytest.raises(StreamAbandoned):
        with led.time(RECALL):
            raise StreamAbandoned("他点了停止")
    assert led.outcome(RECALL) == ""                             # 他自己停的不算这一段坏了
    clock[0] = 2.5
    assert led.summary()["s"] == 2.5


def test_bookkeeping_errors_never_break_her_work(monkeypatch):
    from yuandai import checkup
    told = []
    monkeypatch.setattr(checkup, "fell_back", lambda cap, e, *a, **k: told.append((cap, str(e))))
    led = Ledger()
    assert led.note("没有这一段", x=1) is None                   # 记错了段：吞掉，留痕
    assert led.add(ACT, "calls", "x") is None
    assert told and all(cap == "core.stages" for cap, _ in told)


# ---------------------------------------------------------------- 接进循环

def test_each_task_records_one_ledger_before_the_task_ends(settings):
    agent = make_agent(settings, [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "write_file",
                                                          "arguments": {"path": "a.txt", "content": "你好"}}]},
        {"role": "assistant", "content": "写好了 a.txt", "tool_calls": [],
         "usage": {"prompt_tokens": 100, "completion_tokens": 10}},
        exams.PASS_VERDICT])
    r = agent.chat("帮我写个 a.txt")
    types = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert types[-2:] == ["core.stages", "task.completed"]       # task.* 还是最后一条（别的地方靠这个认结束）
    st = stages_of(agent, r.task_id)["stages"]
    assert st[ACT]["calls"] == 2 and st[ACT]["tools"] == 1 and "tool_errors" not in st[ACT]
    assert st[CHECK]["gates"] == "passed" and st[CHECK]["verdict"]
    assert st[REPORT]["status"] == "completed" and st[REPORT]["status_text"] == "已完成"
    assert st[RECALL]["outcome"] == "skipped" and st[PLAN]["outcome"] == "skipped"
    # 回答下面 ⓘ 里的那几行跟着这句话存下（重开对话也看得到）；task.* 那条里不再带一份
    assert [s["name"] for s in r.stats["stages"]] == ["理解", "取记忆", "计划", "执行", "自检", "汇报"]
    assert agent._history[-1]["stats"]["stages"] == r.stats["stages"]
    done = [e for e in agent.tasks.events(r.task_id) if e["type"] == "task.completed"][0]
    assert "stages" not in (done["data"].get("stats") or {})
    assert agent._ledger is None                                  # 下一个任务开新的一本


def test_a_stopped_then_resumed_task_gets_a_second_ledger(settings):
    agent = make_agent(settings, [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "list_dir", "arguments": {"path": "."}}]},
        {"role": "assistant", "content": "目录是空的", "tool_calls": []}, exams.PASS_VERDICT])
    calls = {"n": 0}

    def stop_after_first():
        calls["n"] += 1
        return calls["n"] > 1
    r1 = agent.chat("看看目录里有什么", should_stop=stop_after_first)
    assert r1.status == STOPPED
    first = stages_of(agent, r1.task_id)
    assert first["stages"][REPORT]["outcome"] == "failed" and "已停止" in first["stages"][REPORT]["why"]
    r2 = agent.resume(r1.task_id)
    ev = [e["data"] for e in agent.tasks.events(r1.task_id) if e["type"] == "core.stages"]
    assert len(ev) == 2 and ev[1]["resumed"] is True
    assert ev[1]["stages"][RECALL]["outcome"] == "skipped" and ev[1]["stages"][UNDERSTAND]["resumed"] == STOPPED
    assert r2.ok and ev[1]["stages"][REPORT]["outcome"] == "used"


def test_self_check_gates_keep_their_order():
    assert [g.__name__ for g in check.GATES] == ["honesty", "meta", "unfinished", "bench", "acceptance"]


def test_a_broken_ledger_does_not_stop_the_answer(settings, monkeypatch):
    from yuandai.core import stages

    def boom(self):
        raise RuntimeError("账本坏了")
    monkeypatch.setattr(stages.Ledger, "summary", stages._quiet(boom))
    monkeypatch.setattr(stages.Ledger, "brief", stages._quiet(boom))
    agent = make_agent(settings, [{"role": "assistant", "content": "你好～", "tool_calls": []}])
    r = agent.chat("你好")
    assert r.ok and r.answer == "你好～"
    assert "core.stages" not in [e["type"] for e in agent.tasks.events(r.task_id)]


# ---------------------------------------------------------------- 每段的小考

def test_every_stage_has_its_own_exam_and_all_pass():
    out = exams.run()
    assert set(out["stages"]) == set(STAGES)
    assert all(v["total"] >= 2 for v in out["stages"].values())
    failed = [f for v in out["stages"].values() for f in v["failed"]]
    assert failed == [] and out["passed"] == out["total"]
    assert out["seconds"] < 30
    assert out["stages"][RECALL]["model_suite"] == "memory_exam"


def test_the_exam_catches_a_stage_that_stopped_working(monkeypatch):
    monkeypatch.setattr(check, "GATES", (check.meta, check.unfinished, check.bench, check.acceptance))   # 拿掉“话要有凭证”
    out = exams.run([i for i in exams.ITEMS if i.stage == CHECK])
    assert [f["id"] for f in out["stages"][CHECK]["failed"]] == ["c2"]


def test_daily_checkup_reads_the_ledgers_and_the_exam(tmp_path):
    from yuandai import checkup
    from yuandai.tasks import TaskStore
    store = TaskStore(tmp_path / "tasks")
    for i in range(3):
        run = store.start(goal=f"事{i}", session_id="s", model="m")
        run.event("task.started", actor="user", goal=f"事{i}")
        run.event("core.stages", stages={s: {"outcome": "failed" if (s == RECALL and i == 0) else "used", "ms": 100 * i}
                                          for s in STAGES})
        run.update(status="completed")
    exam = exams.run()
    exam.pop("results")
    rep = checkup.run_checks([(store, "")], checkup.time.time(), core_exam=exam)
    items = {i["key"]: i for i in rep["items"]}
    assert items["core_stages"]["status"] == checkup.WARN and "取记忆出错 1" in items["core_stages"]["detail"]
    assert items["core_exam"]["status"] == checkup.OK and items["core_exam"]["value"] == f"{exam['total']}/{exam['total']}"
    assert items["exam"]["status"] == checkup.IDLE

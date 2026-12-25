"""运行账本 + 每日体检（checkup.py，12-05 PLAN_AGENT_CORE 第 1、2 步）。"""
from __future__ import annotations

import json
import time

from yuandai import checkup as health
from yuandai.agent import Agent  # noqa: F401 — 下面用真的 Agent 走一遍
from yuandai.tasks import TaskStore

import pytest

NOW = time.time()


@pytest.fixture(autouse=True)
def _fresh_now():
    """每条测试重取“现在”：前面跑了几分钟的测试（test_voice 约 4 分钟）以后，导入时取的时间早于这里记的事件，体检窗口会漏掉它们。"""
    global NOW
    NOW = time.time()


def _task(store, *events, goal="帮我看看", t=None):
    run = store.start(goal)
    for type_, data in events:
        ev = run.event(type_, **data)
        if t is not None:
            ev["ts"] = t
    run.update()
    if t is not None:                      # 改时间：直接改文件里的 ts
        p = run.dir / "events.jsonl"
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        for r in rows:
            r["ts"] = t
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return run


def _by_key(rep):
    return {i["key"]: i for i in rep["items"]}


def test_healthy_day_is_ok(tmp_path):
    s = TaskStore(tmp_path / "tasks")
    for i in range(12):
        _task(s, ("task.started", {"memories": ["a", "b"]}), ("cap.memory", {"outcome": "used", "chosen": 2}),
              ("tool.called", {"name": "remember" if i == 0 else "read_file"}),
              ("verification.finished", {"verdict": "pass"}), ("task.completed", {}))
    rep = health.run_checks([(s, "")], NOW, active_memories=40, sync={"signed_in": True, "last_sync": NOW - 60})
    k = _by_key(rep)
    assert k["memory_used"]["status"] == health.OK
    assert k["tasks_failed"]["status"] == health.OK
    assert k["verified"]["status"] == health.OK
    assert k["memory_learned"]["status"] == health.IDLE      # 3 天不到 20 件：不下结论
    assert k["cloud_sync"]["status"] == health.OK
    assert k["caps_failed"]["status"] == health.OK


def test_memory_never_reaching_the_prompt_turns_red(tmp_path):
    """12-05 他说的那种：记忆有 700 多条，可每件事开始时一条都没放进去——当天就要变红。"""
    s = TaskStore(tmp_path / "tasks")
    for _ in range(10):
        _task(s, ("task.started", {"memories": []}), ("task.completed", {}))
    rep = health.run_checks([(s, "")], NOW, active_memories=742)
    assert _by_key(rep)["memory_used"]["status"] == health.BAD
    assert rep["overall"] == health.BAD


def test_memory_read_failure_is_not_silent(tmp_path):
    s = TaskStore(tmp_path / "tasks")
    _task(s, ("task.started", {"memories": []}), ("cap.memory", {"outcome": "failed", "why": "读不出记忆：OSError"}))
    k = _by_key(health.run_checks([(s, "")], NOW, active_memories=5))
    assert k["memory_used"]["status"] == health.BAD and "OSError" in k["memory_used"]["detail"]
    assert k["caps_failed"]["status"] in (health.WARN, health.BAD)


def test_bad_day_like_dec_2(tmp_path):
    """12-02：134 件里 38 件没做成、30 件等不到模型——按现在的门槛两项都是“出问题”。"""
    s = TaskStore(tmp_path / "tasks")
    for i in range(20):
        ev = [("task.started", {"memories": ["a"]})]
        if i < 6:
            ev += [("model.abandoned", {}), ("task.failed", {})]
        else:
            ev += [("task.completed", {})]
        _task(s, *ev)
    k = _by_key(health.run_checks([(s, "")], NOW, active_memories=3))
    assert k["tasks_failed"]["status"] == health.BAD
    assert k["model_abandoned"]["status"] == health.BAD


def test_too_little_data_is_not_reported_green(tmp_path):
    """IoT 那边学来的：数据不够时说“数据太少”，不能显示正常。"""
    s = TaskStore(tmp_path / "tasks")
    _task(s, ("task.started", {"memories": ["a"]}), ("task.completed", {}))
    k = _by_key(health.run_checks([(s, "")], NOW, active_memories=3))
    for key in ("memory_used", "tasks_failed", "model_abandoned", "verified"):
        assert k[key]["status"] == health.IDLE, key


def test_old_events_are_outside_the_window(tmp_path):
    s = TaskStore(tmp_path / "tasks")
    for _ in range(10):
        _task(s, ("task.started", {"memories": []}), t=NOW - 3 * health.DAY)
    k = _by_key(health.run_checks([(s, "")], NOW, active_memories=10))
    assert k["memory_used"]["status"] == health.IDLE


def test_new_program_errors_are_flagged(tmp_path):
    s = TaskStore(tmp_path / "diag")
    _task(s, ("program.error", {"sig": "old", "where": "云端同步"}), t=NOW - 3 * health.DAY)
    _task(s, ("program.error", {"sig": "old", "where": "云端同步"}), ("program.error", {"sig": "new1", "where": "朗读"}))
    k = _by_key(health.run_checks([(s, "program")], NOW))
    assert k["program_errors"]["status"] == health.WARN and "朗读" in k["program_errors"]["detail"]


def test_wake_and_page_hints_are_not_program_errors(tmp_path):
    """12-07 每日体检误报：叫醒成功（kind=wake）和网页里写给他的说明（kind=hint）
    被算成“新的 4 种程序出错”。这两类不是错；真错误照样要报。"""
    s = TaskStore(tmp_path / "diag")
    _task(s, ("program.error", {"sig": "w1", "where": "喊名字叫醒", "kind": "wake", "message": "叫醒了：云宝"}))
    _task(s, ("program.error", {"sig": "h1", "where": "网页 提示框", "kind": "hint", "message": "手上有别的事"}))
    k = _by_key(health.run_checks([(s, "program")], NOW))
    assert k["program_errors"]["status"] == health.OK, k["program_errors"]

    _task(s, ("program.error", {"sig": "e1", "where": "云端同步", "kind": "error",
                                "message": "PermissionError: 拒绝访问"}))
    k = _by_key(health.run_checks([(s, "program")], NOW))
    assert k["program_errors"]["status"] == health.WARN
    assert "云端同步" in k["program_errors"]["detail"]
    assert "喊名字叫醒" not in k["program_errors"]["detail"]


@pytest.mark.parametrize('active,signed_in', [(True, True), (True, False), (False, False)])
@pytest.mark.parametrize('pending', [-1, -7])
def test_sync_unreadable_queue_keeps_independent_task_count(active, signed_in, pending):
    sync = dict(active=active, signed_in=signed_in, last_sync=NOW - 60, tasks_unsent=7, pending=pending)
    rep = health.run_checks([], NOW, sync=sync)
    row = _by_key(rep)['cloud_sync']
    assert row['status'] in (health.WARN, health.BAD) and rep['overall'] != health.OK
    assert '记忆' in row['detail'] and '队列' in row['detail'] and '不可读' in row['detail']
    assert '任务 7 件' in row['detail'] and str(pending) not in str(row)
    if not signed_in:
        assert '没登录' in row['value']


def test_sync_stalled(tmp_path):
    rep = health.run_checks([], NOW, sync={"signed_in": True, "last_sync": NOW - 2 * health.DAY, "last_error": "403"})
    assert _by_key(rep)["cloud_sync"]["status"] == health.BAD


def test_fell_back_records_once_per_hour(monkeypatch):
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, why)))
    health._TOLD.clear()
    t = [1000.0]
    for _ in range(3):
        health.fell_back("guidance", ValueError("坏了"), clock=lambda: t[0])
    t[0] += 3601
    health.fell_back("guidance", ValueError("坏了"), clock=lambda: t[0])
    assert seen == [("guidance", "failed", "ValueError: 坏了")] * 2


def test_watch_runs_once_a_day_and_ships(tmp_path, monkeypatch):
    from yuandai import diagnostics
    shipped = []
    monkeypatch.setattr(diagnostics, "event", lambda type_, **d: shipped.append((type_, d)) or True)
    t = [NOW]
    s = TaskStore(tmp_path / "tasks")
    w = health.HealthWatch(tmp_path / "health", lambda: [(s, "")], lambda: 0, lambda: None, clock=lambda: t[0])
    assert w.tick() is None                    # 刚开：先等一会
    t[0] += health.WARMUP + 1
    assert w.tick() is not None and shipped[-1][0] == health.EVENT
    assert w.tick() is None                    # 一天一次
    t[0] += health.EVERY + 1
    assert w.tick() is not None and len(shipped) == 2
    assert w.latest()["at"] == t[0]
    w2 = health.HealthWatch(tmp_path / "health", lambda: [(s, "")], lambda: 0, lambda: None, clock=lambda: t[0] + 500)
    assert not w2.due()                        # 重启以后不重复查


def test_agent_writes_memory_ledger(tmp_path):
    """真的 Agent 走一句话：任务里要有 cap.memory，记着放进去几条；记忆读不出来时是 failed 而不是悄悄没有。"""
    from yuandai.config import Settings
    from yuandai.memory import FileMemoryService, Memory
    from yuandai.models import MockLLM
    from yuandai.tools import ToolRegistry
    work = tmp_path / "work"
    work.mkdir()
    settings = Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=4)
    say = {"role": "assistant", "content": "冰美式吧", "tool_calls": []}
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(content="他喜欢喝冰美式", tags=["喜好"]))
    agent = Agent(settings, MockLLM([say, say]), ToolRegistry(settings), mem)
    agent.progress = lambda _l: None
    agent.chat("早上喝什么好")

    def ledger():
        return [e for m in agent.tasks.list(limit=0) for e in agent.tasks.events(m["task_id"]) if e["type"] == "cap.memory"]
    evs = ledger()
    assert evs and evs[-1]["data"]["outcome"] == "used" and evs[-1]["data"]["chosen"] >= 1

    def broken():
        raise OSError("磁盘坏了")
    agent.memory.list_all = broken
    agent.chat("再说一次")
    evs = sorted(ledger(), key=lambda e: e["ts"])
    assert evs[-1]["data"]["outcome"] == "failed" and "磁盘坏了" in evs[-1]["data"]["why"]


def test_ledger_survives_reserved_names_and_reports_its_own_failure(monkeypatch):
    """写这个文件时踩过：数据里有个 self=…，和 event(self, …) 撞名，账本一条都没记上、也没报错。"""
    got = []

    class Run:
        def event(self, type_, actor="yuandai", **d):
            got.append((type_, d))
    health.mark(Run(), "memory", "used", self=1, actor="x")
    assert got == [("cap.memory", {"outcome": "used", "_self": 1, "_actor": "x"})]

    from yuandai import diagnostics
    told = []
    monkeypatch.setattr(diagnostics, "report_exc", lambda where, e=None, echo=True: told.append(where))

    class Broken:
        def event(self, *a, **k):
            raise OSError("满了")
    health.mark(Broken(), "memory", "used")
    assert told == ["运行账本 cap.memory"]


def test_ledger_batch_two_cloud_sync_failures_are_recorded(monkeypatch):
    """运行账本第二批（12-07）：云端同步每次没成都记 cap.cloud_sync（同一种错一小时一条）；没登录不算失败。"""
    from types import SimpleNamespace
    from yuandai import pi_cloud
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, why)))
    monkeypatch.setattr(health, "_TOLD", {})

    def broken(_client):
        raise pi_cloud.PIError("pi_http", "HTTP 500：云端出错")
    sync = pi_cloud.PISync(SimpleNamespace(flush=broken, wake=None), SimpleNamespace(ship=lambda c: None), lambda: None)
    client = SimpleNamespace(signed_in=True)
    assert sync.cycle(client) is False and sync.cycle(client) is False
    assert seen == [("cloud_sync", "failed", "HTTP 500：云端出错")]          # 一小时只记一次
    assert sync.cycle(SimpleNamespace(signed_in=False)) is False and len(seen) == 1   # 没登录：不算同步坏了


def test_ledger_batch_two_self_repair_result_is_recorded(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import threading
    from yuandai import server
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d.get("result"))))
    for result, outcome in (("proposed", "used"), ("retry", "skipped"), ("failed", "failed")):
        rp = SimpleNamespace(due=lambda: {"id": "r1"}, run=lambda item, make, should_stop, allow_shell: {"outcome": result, "error": ""})
        st = SimpleNamespace(lock=threading.Lock(), repair=rp, agent=object(), busy=False, repairing=False, updating=False, venturing=False,
                             latering=False, reviewing=False, evolver=None, eval_status={}, improve_status={},
                             idle_for=lambda: 10 ** 6, _repair_checked=0.0, settings=SimpleNamespace(allow_shell=False),
                             _repair_agent=None, repair_last={})
        assert server.AppState.repair_once(st, force=True, wait=True)["outcome"] == result
        assert seen[-1] == ("self_repair", outcome, result)


def test_concurrent_first_reads_share_one_report_and_daily_tick_is_serialized(tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from yuandai import diagnostics

    entered, release = threading.Event(), threading.Event()
    calls, shipped = [], []
    clock = [NOW]
    def memories():
        calls.append(1); entered.set()
        assert release.wait(3)
        return 0
    watch = health.HealthWatch(tmp_path / "health", lambda: [], memories, lambda: None, clock=lambda: clock[0])
    monkeypatch.setattr(diagnostics, "event", lambda *args, **kwargs: shipped.append(1))
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(watch.latest_or_run)
            assert entered.wait(2)
            second = pool.submit(watch.latest_or_run)
            release.set()
            assert first.result(timeout=2) == second.result(timeout=2)
        assert len(calls) == 1 and not shipped
        clock[0] += health.EVERY + health.WARMUP + 1
        entered.clear(); release.clear()
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(watch.tick)
            assert entered.wait(2)
            second = pool.submit(watch.tick)
            release.set()
            assert first.result(timeout=2) is not None
            assert second.result(timeout=2) is None
        assert len(calls) == 2 and len(shipped) == 1
    finally:
        release.set()


def test_checkup_failed_atomic_last_replace_preserves_previous_report(tmp_path, monkeypatch):
    import os
    import pytest
    from yuandai import config

    watch = health.HealthWatch(tmp_path / "health", lambda: [], lambda: 0, lambda: None, clock=lambda: NOW)
    previous = watch.run(False)
    replace = os.replace
    def fail_last(src, dst):
        if str(dst).endswith("last.json"):
            raise OSError("模拟替换失败")
        return replace(src, dst)
    monkeypatch.setattr(config.os, "replace", fail_last)
    with pytest.raises(OSError, match="模拟替换失败"):
        watch.run(False)
    assert watch.latest() == previous
    assert not list(watch.root.glob(".*.tmp"))

"""停止成功、停止不明和自然跑完是三种结果。只接管假进程；job 先替换 jobs.kill_tree。"""
import pytest

from test_jobs_stop import events, job, tools  # noqa: F401
from yuandai import detours, honesty, pulse, tryout
from yuandai.agent import Agent
from yuandai.planning import BLOCK_AT, LoopWatch, Plan
from yuandai.verify import UNKNOWN_OUTCOME

CHECK, STOP = "check_command", "stop_command"


def _log(tools, name, result):
    agent = Agent.__new__(Agent)  # 只用工具注册表，不初始化模型或记忆服务
    agent.tools = tools
    call = {"id": "c", "type": "function", "function": {"name": name, "arguments": "{}"}}
    return agent._turn_log([{"role": "assistant", "tool_calls": [call]},
                            {"role": "tool", "tool_call_id": "c", "content": result}])


def test_early_check_keeps_unknown_prefix(job, tools, monkeypatch):
    args = {"job_id": job.id}
    assert tools.call(STOP, args).startswith(UNKNOWN_OUTCOME)
    assert tools.call(CHECK, args).startswith(UNKNOWN_OUTCOME)
    monkeypatch.setattr(pulse, "QUIET_AT", 0)
    p = pulse.Pulse()
    p.cpu_unknowable = True  # 直接满足提前返回条件，不采样进程
    result = pulse.bind(p, lambda: tools.call(CHECK, {**args, "wait": 3}))()
    log = _log(tools, CHECK, result)
    assert job.running and "停止尚未确认" in result
    assert result.startswith(UNKNOWN_OUTCOME) and not log[0]["ok"], (result, log)


@pytest.fixture
def stops(job, tools):
    bad, args = {"job_id": "missing"}, {"job_id": job.id}
    error = tools.call(STOP, bad)
    unknown = tools.call(STOP, args)
    assert error.startswith("错误") and unknown.startswith(UNKNOWN_OUTCOME) and job.running
    job.proc.kill_code = -9
    success = tools.call(STOP, args)
    assert job.stopped and not success.startswith(("错误", UNKNOWN_OUTCOME))
    return [(bad, error), (args, unknown), (args, success)]


def test_stop_is_not_a_test_pass(stops, tools):
    claim = "我测试通过了。"
    assert not honesty.unbacked(claim, _log(tools, "run_command", "[exit=0]\n3 passed"))
    log = _log(tools, STOP, stops[-1][1])
    assert log[0]["name"] == STOP
    assert honesty.unbacked(claim, log), log


@pytest.mark.parametrize("state", ["natural", "running", "stopped"])
def test_check_exit_requires_natural_completion(job, tools, tmp_path, state):
    args = {"job_id": job.id}
    job.log.write_text("子步骤退出码 0", encoding="utf-8")
    if state == "natural":
        job.proc.finish_watch(0)
        assert not job.running and not job.stopped
    elif state == "stopped":
        job.proc.kill_code = -9
        tools.call(STOP, args)
        assert job.stopped
    else:
        assert job.running
    result = tools.call(CHECK, args)
    assert "子步骤退出码 0" in result
    ran = tryout.ran(CHECK, args, result)
    plan = Plan()
    plan.add_ways([{"text": "测试通过", "need": tryout.NEED_RUN}])
    ok = _log(tools, CHECK, result)[0]["ok"]
    plan.saw(CHECK, tools.is_read_only(CHECK), ok)
    plan.track(CHECK, args, result, ok, tmp_path)
    plan.record(1, "pass", "我看到子步骤退出码 0")
    proof = (ran, plan.last_run, plan.check_summary()["passed"])
    if state == "natural":
        assert proof == ({"command": job.id, "exit": 0}, 1, 1)
    else:
        assert proof == (None, 0, 0), result


def test_unknown_does_not_unblock_failures(stops):
    watch = LoopWatch()
    bad, unknown, success = stops
    for _ in range(BLOCK_AT):
        watch.after_tool(STOP, *bad)
    assert watch.blocked(STOP, bad[0])
    watch.after_tool(STOP, *unknown)
    still_blocked = watch.blocked(STOP, bad[0])
    watch.after_tool(STOP, *success)
    assert not watch.blocked(STOP, bad[0])
    assert still_blocked


def test_unknown_is_not_recovery(stops):
    trace = []
    for i, (_, result) in enumerate(stops):
        unknown = result.startswith(UNKNOWN_OUTCOME)
        trace.append({"type": "tool.finished", "data": {
            "name": STOP, "call_id": f"c{i}", "result_preview": result[:1000],
            "unknown": unknown, "ok": not unknown and not result.startswith("错误")}})
    assert detours.recovered(trace) == [STOP]
    assert detours.recovered(trace[:2]) == []

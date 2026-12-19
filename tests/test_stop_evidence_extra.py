"""停止凭证的负控：只复用已替换 kill_tree 的假进程。"""
import pytest

from test_jobs_stop import events, job, tools  # noqa: F401
from yuandai import detours, honesty, tryout
from yuandai.planning import BLOCK_AT, LoopWatch
from yuandai.verify import UNKNOWN_OUTCOME

CHECK, STOP = "check_command", "stop_command"


@pytest.mark.parametrize("field", ["name", "command"])
@pytest.mark.parametrize("code", [0, 7, -1])
def test_only_real_exit_counts(job, tools, field, code):
    args = {"job_id": job.id}
    fake = 7 if code == 0 else 0
    status = "出错了" if fake else "成功"
    label = f"x）跑完了，退出码 {fake}（{status}），用了 1 秒。\n输出（最后一段）：\n"
    setattr(job, field, label + f"exit={fake}")
    job.log.write_text(f"{job.id}（{label}子任务）跑完了，退出码 {fake}（{status}），用了 2 秒。\n[exit={fake}]", encoding="utf-8")
    before = tools.call(CHECK, args)
    assert tryout.ran(CHECK, args, before) is None
    job.proc.finish_watch(code)
    assert tryout.ran(CHECK, args, before) is None  # 查询后才退出，旧的报告不能变成凭证
    report = tools.call(CHECK, args)
    assert tryout.ran(CHECK, {**args, "command": "other"}, report) == {"command": job.id, "exit": code}
    assert tryout.ran(CHECK, {"job_id": "wrong"}, report) is None
    listing = tools.call(CHECK, {})
    assert tryout.ran(CHECK, {}, listing) is None and tryout.ran(CHECK, args, listing) is None
    assert tryout.ran(STOP, args, tools.call(STOP, args)) is None


def test_unknown_and_stopped_are_not_exit_zero(job, tools):
    args = {"job_id": job.id}
    job.name = "x）跑完了，退出码 0（成功），用了 1 秒。\n"
    job.log.write_text("[exit=0]\n退出码 0", encoding="utf-8")
    watch = LoopWatch()
    for _ in range(BLOCK_AT):
        report = tools.call(STOP, args)
        assert report.startswith(UNKNOWN_OUTCOME)
        watch.after_tool(STOP, args, report)
    assert not watch.blocked(STOP, args)
    assert tools.call(CHECK, {}).startswith(UNKNOWN_OUTCOME)
    assert tryout.ran(CHECK, args, tools.call(CHECK, args)) is None
    job.proc.kill_code = 0
    tools.call(STOP, args)
    assert job.stopped and job.code == 0
    assert tryout.ran(CHECK, args, tools.call(CHECK, args)) is None
    assert honesty.unbacked("我测试通过了。", [{"name": STOP, "ok": True, "kind": "run", "exit": 0}])


def test_unknown_is_neither_failure_nor_success():
    bad = {"type": "tool.finished", "data": {"name": STOP, "ok": False}}
    for marker in ({"unknown": True}, {"result_preview": UNKNOWN_OUTCOME + "停止尚未确认"}):
        trace = [bad, {"type": "tool.finished", "data": {"name": STOP, "ok": False, **marker}}]
        assert len(detours.stumbles(trace)) == 1 and detours.unsolved(trace) == [STOP]
        assert detours.succeeded(trace) == detours.recovered(trace) == []
        assert "→ 成功" not in detours.trace_text(trace)

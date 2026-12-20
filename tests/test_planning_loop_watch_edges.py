"""LoopWatch 遇到不明结果时保留失败记忆，直到真正成功才清零。"""
from __future__ import annotations

from yuandai.planning import BLOCK_AT, LoopWatch
from yuandai.verify import UNKNOWN_OUTCOME

NAME = "check_command"
ARGS = {"job_id": "j1"}
BAD = "错误：任务还没跑完"
UNKNOWN = UNKNOWN_OUTCOME + "停止尚未确认"
OK = "完成"


def test_unknown_tool_result_keeps_failure_state_until_real_success():
    watch = LoopWatch()
    for _ in range(BLOCK_AT):
        watch.after_tool(NAME, ARGS, BAD)
    assert watch.fail_streak == BLOCK_AT
    assert watch.blocked(NAME, ARGS)
    failed_calls = dict(watch.failed_calls)
    same_errors = dict(watch.same_errors)

    watch.after_tool(NAME, ARGS, UNKNOWN)
    assert watch.fail_streak == BLOCK_AT
    assert watch.failed_calls == failed_calls
    assert watch.same_errors == same_errors
    assert watch.blocked(NAME, ARGS)

    watch.after_tool(NAME, ARGS, UNKNOWN + "，再等等")
    assert watch.fail_streak == BLOCK_AT
    assert watch.failed_calls == failed_calls
    assert watch.same_errors == same_errors

    watch.after_tool(NAME, ARGS, OK)
    assert watch.fail_streak == 0
    assert watch.failed_calls == {}
    assert watch.same_errors == {}
    assert not watch.blocked(NAME, ARGS)

"""结果不明的工具事件不能被当成成功或恢复。只用合成事件，不碰真实服务。"""
from __future__ import annotations

import pytest

from yuandai import detours
from yuandai.verify import UNKNOWN_OUTCOME


def ev(type_, **data):
    return {"type": type_, "data": data}


def finish(name, result, ok=False, **extra):
    return ev("tool.finished", name=name, result_preview=result, ok=ok, **extra)


FAILED = finish("run_command", "[exit=1]\n命令失败", ok=False)
SUCCESS = finish("run_command", "[exit=0]\n完成", ok=True)


@pytest.mark.parametrize("unknown", [
    finish("check_command", UNKNOWN_OUTCOME + "还没确认", ok=False),
    finish("check_command", "还在等", ok=False, unknown=True),
])
def test_unknown_outcome_does_not_count_as_recovery_or_success(unknown):
    only = [unknown]
    assert detours.stumbles(only) == []
    assert detours.recovered(only) == []
    assert detours.succeeded(only) == []
    assert detours.unsolved(only) == []
    text = detours.trace_text(only)
    assert "→ 结果不明" in text
    assert "→ 成功" not in text and "→ 出错" not in text

    before_success = [FAILED, unknown]
    assert [s["tool"] for s in detours.stumbles(before_success)] == ["run_command"]
    assert detours.recovered(before_success) == []
    assert detours.succeeded(before_success) == []
    assert detours.unsolved(before_success) == ["run_command"]

    after_success = [FAILED, unknown, SUCCESS]
    assert detours.recovered(after_success) == ["run_command"]
    assert detours.succeeded(after_success) == ["run_command"]
    assert detours.unsolved(after_success) == []
    trace = detours.trace_text(after_success)
    assert "→ 出错" in trace and "→ 结果不明" in trace and "→ 成功" in trace

    other_tool_success = [FAILED, unknown, finish("read_file", "内容", ok=True)]
    assert detours.recovered(other_tool_success) == []
    assert detours.succeeded(other_tool_success) == ["read_file"]

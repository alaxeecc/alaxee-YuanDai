"""只有最后一次匹配运行且退出码为 0 时，Plan.add_ways 才自动 PASS。"""
from __future__ import annotations

from yuandai.planning import CHECK_PASS, CHECK_PENDING, Plan

WAY = {"text": "样本跑过", "how": "python sample.py", "need": "run", "keys": ["sample.py"]}


def plan_with(runs):
    p = Plan()
    p.last_code = 5
    p.seq = 9
    p.runs = [{"command": cmd, "exit": code, "at": at} for cmd, code, at in runs]
    assert p.add_ways([WAY]) == 1
    return p.checks[0]


def test_auto_check_is_not_passed_by_unknown_or_superseded_run():
    cases = [
        ("unknown", [("python sample.py", 0, 6), ("python sample.py", None, 8)]),
        ("superseded", [("python sample.py", 0, 6), ("python sample.py", 1, 8)]),
        ("mismatch", [("python other.py", 0, 8)]),
        ("stale", [("python sample.py", 0, 4)]),
    ]
    for name, runs in cases:
        check = plan_with(runs)
        assert check["status"] == CHECK_PENDING, name
        assert "ran" not in check and check["evidence"] == "", name

    check = plan_with([("python sample.py", 1, 6), ("python other.py", 0, 7), ("python sample.py", 0, 8)])
    assert check["status"] == CHECK_PASS
    assert check["ran"] == {"command": "python sample.py", "exit": 0}
    assert check["evidence"] == "程序看到：改完以后跑了 python sample.py，退出码 0"

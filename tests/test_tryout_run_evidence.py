"""后台自然结束证据：只认当前任务严格匹配的自然完成报告头，错配或过期报告一律不算跑过。"""
from __future__ import annotations

from yuandai import jobs, tryout
from yuandai.verify import UNKNOWN_OUTCOME

CHECK = "check_command"
QUICK_END = "它很快就结束了：\n"


def test_job_exit_requires_matching_natural_report(tmp_path, monkeypatch):
    mgr = jobs.JobManager()
    monkeypatch.setattr(jobs, "JOBS", mgr)

    def add(jid, label, *, code=0, ended=100.0, stopped=False, command="python -m pytest -q", out="3 passed\n"):
        log = tmp_path / f"{jid}.log"
        log.write_text(out, encoding="utf-8")
        job = jobs.Job(jid, command, ".", log, None, started=10.0, name=label,
                       ended=ended, code=code, stopped=stopped)
        mgr._jobs[jid] = job
        return job

    good = add("job1-10001", "跑测试", code=0)
    failed = add("job2-10002", "跑测试（失败样例）", code=3)
    twin = add("job3-10003", "跑测试", code=0)          # 与 good 同标签、同退出码，只有编号不同
    multiline = add("job4-10004", "第一行\n第二行", code=0)
    running = add("job5-10005", "还在跑的任务", code=None, ended=None)
    stopped = add("job6-10006", "停下来的任务", code=-9, stopped=True)
    no_code = add("job7-10007", "退出码不明", code=None, ended=100.0)

    # 自然结束的真实报告：退出码 0 和非 0 都算证据
    good_report = mgr.report(good)
    failed_report = mgr.report(failed)
    assert good_report.startswith(f"{good.id}（跑测试）跑完了，退出码 0（成功），用了 ")
    assert tryout._job_exit(good.id, good_report) == 0
    assert tryout.ran(CHECK, {"job_id": good.id}, good_report) == {"command": good.id, "exit": 0}
    assert failed_report.startswith(f"{failed.id}（跑测试（失败样例））跑完了，退出码 3（出错了），用了 ")
    assert tryout._job_exit(failed.id, failed_report) == 3
    assert tryout.ran(CHECK, {"job_id": f" {failed.id} "}, failed_report) == {"command": failed.id, "exit": 3}

    # 标签带换行时也要整段匹配：只照抄第一行不算
    multi_report = mgr.report(multiline)
    assert tryout._job_exit(multiline.id, multi_report) == 0
    first_line_only = f"{multiline.id}（第一行）跑完了，退出码 0（成功），用了 1 分 30 秒。\n输出（最后一段）：\n3 passed"
    assert tryout._job_exit(multiline.id, first_line_only) is None
    assert tryout.ran(CHECK, {"job_id": multiline.id}, first_line_only) is None

    # 错配报告：别的任务、过期还在跑、标签 / 退出码 / 状态词 / 格式 / 前缀任一不符都返回 None
    stale_running = f"{good.id}（跑测试）还在跑，已经 3 秒。\n输出（最后一段）：\n3 passed"
    mismatches = {
        "别的任务报告（同标签同退出码，只有编号不同）": mgr.report(twin),
        "过期还在跑报告": stale_running,
        "标签不符": f"{good.id}（另一个标签）跑完了，退出码 0（成功），用了 1 分 30 秒。\n输出（最后一段）：\n3 passed",
        "退出码不符": f"{good.id}（跑测试）跑完了，退出码 1（出错了），用了 1 分 30 秒。\n输出（最后一段）：\n3 passed",
        "状态词不符": f"{good.id}（跑测试）跑完了，退出码 0（出错了），用了 1 分 30 秒。\n输出（最后一段）：\n3 passed",
        "括号形式不符": f"{good.id}(跑测试)跑完了，退出码 0（成功），用了 1 分 30 秒。\n输出（最后一段）：\n3 passed",
        "缺用时": f"{good.id}（跑测试）跑完了，退出码 0（成功）",
        "前面多了内容": QUICK_END + good_report,
        "带结果不明前缀": UNKNOWN_OUTCOME + good_report,
        "前面多了空白": " " + good_report,
        "空报告": "",
    }
    for name, report in mismatches.items():
        assert tryout._job_exit(good.id, report) is None, name
        assert tryout.ran(CHECK, {"job_id": good.id}, report) is None, name
    assert tryout._job_exit(failed.id, good_report) is None
    assert tryout.ran(CHECK, {"job_id": failed.id}, good_report) is None
    assert tryout._job_exit(twin.id, good_report) is None
    assert tryout.ran(CHECK, {"job_id": twin.id}, good_report) is None

    # 查询时还在跑、记账时恰好结束：旧报告不算退出凭证，结束后重新生成的报告才算
    racing = add("job8-10008", "刚好赶上的任务", code=None, ended=None)
    old_report = mgr.report(racing)
    assert "还在跑" in old_report
    racing.ended, racing.code = 100.0, 0
    assert tryout._job_exit(racing.id, old_report) is None
    assert tryout.ran(CHECK, {"job_id": racing.id}, old_report) is None
    fresh_report = mgr.report(racing)
    assert tryout._job_exit(racing.id, fresh_report) == 0
    assert tryout.ran(CHECK, {"job_id": racing.id}, fresh_report) == {"command": racing.id, "exit": 0}

    # 任务状态本身不对：还在跑、已停止、退出码不明、不存在的编号都不能凭报告文案通过
    running_natural = f"{running.id}（还在跑的任务）跑完了，退出码 0（成功），用了 1 秒。\n输出（最后一段）：\nok"
    assert tryout._job_exit(running.id, running_natural) is None
    assert tryout._job_exit(running.id, mgr.report(running)) is None
    assert tryout.ran(CHECK, {"job_id": running.id}, running_natural) is None
    stopped_natural = f"{stopped.id}（停下来的任务）跑完了，退出码 -9（出错了），用了 1 秒。\n输出（最后一段）：\nok"
    assert tryout._job_exit(stopped.id, stopped_natural) is None
    assert tryout._job_exit(stopped.id, mgr.report(stopped)) is None
    assert tryout.ran(CHECK, {"job_id": stopped.id}, stopped_natural) is None
    assert tryout._job_exit(no_code.id, mgr.report(no_code)) is None
    assert tryout._job_exit("job-missing", good_report) is None
    assert tryout.ran(CHECK, {"job_id": "job-missing"}, good_report) is None
    assert tryout.ran(CHECK, {"job_id": ""}, good_report) is None
    assert tryout.ran(CHECK, {}, good_report) is None

    # start_command 的背景命令当场结束：剥离固定开头后同样只认严格匹配的报告；
    # 报告对不上时退出码必须是 None（看不出退出码），不能凭空给出数字
    assert tryout.ran("start_command", {"command": "python  -m   pytest -q\n"}, QUICK_END + failed_report) == {
        "command": "python -m pytest -q", "exit": 3}
    tampered_quick = f"{failed.id}（跑测试（失败样例））跑完了，退出码 0（成功），用了 1 秒。\n输出（最后一段）：\nok"
    for name, result in {
        "带结果不明前缀": QUICK_END + UNKNOWN_OUTCOME + failed_report,
        "退出码被改写": QUICK_END + tampered_quick,
        "已停止任务": QUICK_END + mgr.report(stopped),
        "还在跑任务": QUICK_END + mgr.report(running),
        "不存在的编号": QUICK_END + "job-missing（不存在）跑完了，退出码 0（成功），用了 1 秒。",
        "没有报告": QUICK_END,
    }.items():
        got = tryout.ran("start_command", {"command": "python -m pytest -q"}, result)
        assert got is not None and got["exit"] is None, name

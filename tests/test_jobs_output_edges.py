"""后台日志读取失败（被删、被换掉、抛 OSError）不能推进 read_to：恢复可读后新输出仍是新的，report 不误报。"""
from __future__ import annotations

from pathlib import Path

from yuandai import jobs


def test_log_read_error_does_not_advance_read_to(tmp_path, monkeypatch):
    mgr = jobs.JobManager()
    log = tmp_path / "job1-20001.log"
    job = jobs.Job("job1-20001", "python -m pytest -q", str(tmp_path), log, None, started=10.0, name="跑测试")
    assert job.read_to == 0

    first = "第一段输出\n"
    log.write_bytes(first.encode("utf-8"))
    assert mgr.output(job) == ("第一段输出", True)
    seen = len(first.encode("utf-8"))
    assert job.read_to == seen
    assert mgr.output(job) == ("第一段输出", False)
    assert job.read_to == seen

    # 日志被删除：读取失败返回 ("", False)，read_to 不推进；运行中的 report 不声称有新输出
    log.unlink()
    assert mgr.output(job) == ("", False)
    assert job.read_to == seen
    report = mgr.report(job)
    assert "输出（没有新的）" in report and "输出（最后一段）" not in report
    assert "（还没有输出）" in report
    assert job.read_to == seen

    # 同一路径恢复可读：新输出仍算新的，read_to 推进到新长度；看过之后再 report 不再说有新的
    second = first + "第二段输出\n"
    log.write_bytes(second.encode("utf-8"))
    text, new = mgr.output(job)
    assert new is True and "第一段输出" in text and "第二段输出" in text
    seen = len(second.encode("utf-8"))
    assert job.read_to == seen
    report = mgr.report(job)
    assert "输出（没有新的）" in report and "输出（最后一段）" not in report
    assert "第二段输出" in report
    assert mgr.output(job) == ("第一段输出\n第二段输出", False)
    assert job.read_to == seen

    # 读取抛 OSError：磁盘上已经追加了新内容，但读失败不能推进 read_to，恢复后这部分仍是新的
    third = second + "第三段输出\n"
    log.write_bytes(third.encode("utf-8"))
    real_read_bytes = Path.read_bytes

    def refuse(self):
        raise PermissionError("日志暂时读不了")

    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", refuse)
        assert mgr.output(job) == ("", False)
        assert job.read_to == seen
        report = mgr.report(job)
        assert "输出（没有新的）" in report and "输出（最后一段）" not in report
        assert "（还没有输出）" in report
        assert job.read_to == seen
    assert Path.read_bytes is real_read_bytes
    text, new = mgr.output(job)
    assert new is True and "第三段输出" in text
    seen = len(third.encode("utf-8"))
    assert job.read_to == seen

    # 日志被换掉：同一路径先变成目录（读取抛 OSError）不推进；换回文件后新内容仍是新的
    fourth = third + "第四段输出\n"
    log.unlink()
    log.mkdir()
    assert mgr.output(job) == ("", False)
    assert job.read_to == seen
    report = mgr.report(job)
    assert "输出（没有新的）" in report and "输出（最后一段）" not in report
    assert "（还没有输出）" in report
    assert job.read_to == seen
    log.rmdir()
    log.write_bytes(fourth.encode("utf-8"))
    text, new = mgr.output(job)
    assert new is True and "第四段输出" in text
    assert job.read_to == len(fourth.encode("utf-8"))

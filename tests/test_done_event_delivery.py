"""done 事件交付字段的最小回归。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from yuandai.server import _done_event


def _result(*, ok: bool, files: list[str], progress: dict | None = None):
    return SimpleNamespace(
        ok=ok,
        answer="模型回答里提到了文件，但这不代表已经交付。",
        error="" if ok else "交付后续步骤失败",
        model_calls=1,
        tool_calls=1,
        verify_calls=1,
        task_id="task-test",
        status="completed" if ok else "failed",
        verification=None,
        gesture="",
        media=None,
        progress=progress,
        stats=None,
        files=files,
    )


def test_done_event_success_reports_delivered_file(tmp_path: Path):
    delivered = tmp_path / "success.docx"
    delivered.write_bytes(b"success")

    event = _done_event(_result(ok=True, files=[str(delivered)]), 0)

    assert event["files"] == [{
        "path": str(delivered),
        "name": delivered.name,
        "folder": str(tmp_path),
        "size": delivered.stat().st_size,
        "ext": "docx",
    }]
    assert event["progress"]["delivered_documents"] == [str(delivered)]


def test_done_event_failure_with_no_delivery_reports_empty_list():
    event = _done_event(_result(ok=False, files=[]), 0)

    assert event["files"] == []
    assert event["progress"]["delivered_documents"] == []


def test_done_event_failure_keeps_previously_delivered_file(tmp_path: Path):
    delivered = tmp_path / "before-failure.xlsx"
    delivered.write_bytes(b"delivered")

    event = _done_event(_result(ok=False, files=[str(delivered)]), 0)

    assert event["files"][0]["path"] == str(delivered)
    assert event["progress"]["delivered_documents"] == [str(delivered)]


def test_done_event_reports_only_existing_file_cards(tmp_path: Path):
    delivered = tmp_path / "partial.xlsx"
    delivered.write_bytes(b"delivered")
    missing = tmp_path / "not-delivered.docx"

    event = _done_event(_result(ok=False, files=[str(delivered), str(missing)]), 0)

    assert [card["path"] for card in event["files"]] == [str(delivered)]
    assert event["progress"]["delivered_documents"] == [str(delivered)]

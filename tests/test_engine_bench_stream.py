"""测速只认有文本且没报错的流；全程用内存响应，不开端口、不等真实时间。"""
import json
from contextlib import nullcontext
from itertools import count
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from yuandai import engine_bench as eb


COMBO = eb.Combo("fixture", "https://fixture.invalid/v1", "fake")
DONE = "data: [DONE]\n\n"
TEXT = 'data: {"choices":[{"delta":{"content":"你好"}}]}\n\n'
USAGE = 'data: {"choices":[],"usage":{"completion_tokens":7}}\n\n'
ERROR = 'data: {"error":{"message":"不应回显","code":"不应回显"}}\n\n'


@pytest.fixture
def stream(monkeypatch):
    ticks = count(10.0, 0.5)  # 成功时：开始、首字、结束，每次相差半秒
    monkeypatch.setattr(eb, "time", SimpleNamespace(perf_counter=ticks.__next__, sleep=lambda _: None))
    fake = Mock()
    monkeypatch.setattr(eb.httpx, "stream", fake)
    return fake


def _run(stream, body, status=200):
    stream.return_value = nullcontext(httpx.Response(status, text=body))
    return eb.run_one(COMBO, "offline", 16)


@pytest.mark.parametrize("body", [
    "", DONE, USAGE + DONE,
    ': keepalive\n\ndata: {"choices":[{"delta":{"role":"assistant"}}]}\n\n' + DONE,
    'data: {"choices":[{"delta":{"content":" \\n"}}]}\n\n' + USAGE + DONE,
    'data: {"choices":[{"delta":{"content":["不应回显"]}}]}\n\n' + DONE,
], ids=["empty", "done-only", "usage-only", "role-only", "blank", "non-text"])
def test_no_valid_text_is_not_a_sample(stream, body):
    sample = _run(stream, body)
    assert not sample.ok and "有效文本" in sample.err
    assert sample.out_tokens == sample.write_tok_s == 0
    assert not sample.estimated


@pytest.mark.parametrize("body", [
    ERROR, TEXT + USAGE + ERROR,
    TEXT + 'data: {"error":"不应回显"}\n\n',
    TEXT + 'event: error\ndata: 不应回显\n\n',
    TEXT + 'data: {"choices":[{"finish_reason":"error"}]}\n\n',
], ids=["error", "partial-with-usage", "string-error", "sse-error", "finish-error"])
def test_stream_error_invalidates_the_entire_sample(stream, body):
    sample = _run(stream, body + DONE)
    assert not sample.ok and "流内" in sample.err
    assert "不应回显" not in sample.err
    assert sample.out_tokens == sample.write_tok_s == 0


def test_http_and_parse_failures_do_not_echo_details(stream):
    http = _run(stream, "不应回显", status=503)
    assert not http.ok and "503" in http.err and "不应回显" not in http.err
    broken = _run(stream, TEXT + 'data: {"error":"不应回显\n\n')
    assert not broken.ok and "JSONDecodeError" in broken.err and "不应回显" not in broken.err


def test_interrupted_stream_does_not_keep_partial_result(stream):
    def interrupted():
        yield TEXT.encode()
        raise httpx.ReadTimeout("不应回显")

    stream.return_value = nullcontext(httpx.Response(200, content=interrupted()))
    sample = eb.run_one(COMBO, "offline", 16)
    assert not sample.ok and "ReadTimeout" in sample.err and "不应回显" not in sample.err
    assert sample.out_tokens == sample.write_tok_s == 0


@pytest.mark.parametrize("usage,tokens,estimated", [(USAGE, 7, False), ("", 2, True)])
def test_text_uses_reported_or_estimated_count(stream, usage, tokens, estimated):
    sample = _run(stream, TEXT + usage + DONE)
    assert sample.ok and not sample.err
    assert (sample.ttft, sample.wall) == (0.5, 1.0)
    assert sample.out_tokens == tokens and sample.write_tok_s == tokens / 0.5
    assert sample.estimated is estimated
    row = eb.score([sample])
    table = eb.render_table([("fixture", "fake", row)], use_est=row["estimated"])
    assert ("按字符估算" in table) is estimated


def test_only_the_sse_marker_ends_the_stream(stream):
    literal = 'data: {"choices":[{"delta":{"content":"[DONE]"}}]}\n\n'
    sample = _run(stream, literal + USAGE + DONE + ERROR)
    assert sample.ok and sample.out_tokens == 7


def test_only_successes_count_toward_means_and_estimates(stream):
    bad = [_run(stream, DONE), _run(stream, TEXT + ERROR + DONE)]
    good = _run(stream, TEXT + USAGE + DONE)
    assert eb.score([*bad, good]) == {
        "ok": True, "runs": 1, "write_tok_s": 14, "ttft_s": 0.5, "out_tokens": 7, "estimated": False,
    }
    estimated = _run(stream, TEXT + DONE)
    assert eb.score([good, *bad, estimated]) == {
        "ok": True, "runs": 2, "write_tok_s": 9, "ttft_s": 0.5, "out_tokens": 4.5, "estimated": True,
    }


def test_all_failed_reports_reason_instead_of_speed(stream):
    bad = [_run(stream, USAGE + DONE), _run(stream, ERROR + DONE)]
    result = eb.score(bad)
    assert result == {"ok": False, "err": bad[0].err}
    assert "| **失败** | — | — |" in eb.render_table([("fixture", "fake", result)], use_est=False)


@pytest.mark.parametrize("retry", [TEXT + USAGE + DONE, DONE], ids=["recovered", "both-failed"])
def test_cli_retry_records_first_failure_and_scores_only_the_retry(stream, tmp_path, capsys, retry):
    config = tmp_path / "combos.yaml"
    config.write_text("combos:\n  - {name: fixture, base_url: https://fixture.invalid/v1, model: fake}\n", encoding="utf-8")
    out = tmp_path / "report.jsonl"
    stream.side_effect = [nullcontext(httpx.Response(200, text=body)) for body in (TEXT + ERROR + DONE, retry)]
    assert eb.main(["--file", str(config), "-n", "1", "--jsonl", str(out)]) == 0
    console = capsys.readouterr().out
    assert "流内" in console and "重试" in console and "不应回显" not in console
    row = json.loads(out.read_text(encoding="utf-8"))
    assert stream.call_count == 2
    if retry == DONE:
        assert not row["ok"] and "有效文本" in row["err"] and "write_tok_s" not in row
    else:
        assert row["runs"] == 1 and row["write_tok_s"] == 14

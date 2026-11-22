"""模型调用出错时：临时错误自动重试；最终失败时给出看得懂的原因；评估不会把模型出错当成远黛没做好。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.config import Settings
from yuandai.evals import load_suite, run_suite
from yuandai.models import OpenAICompatibleClient, explain_error

OK = {"choices": [{"message": {"role": "assistant", "content": "1 公里等于 1000 米。"}}]}


def client(responses, settings=None):
    """按顺序返回 responses（httpx.Response 或异常）；记录等待了多久。"""
    seq = list(responses)

    def handler(req):
        item = seq.pop(0) if len(seq) > 1 else seq[0]
        if isinstance(item, Exception):
            raise item
        return item

    c = OpenAICompatibleClient(settings or Settings(base_url="http://m/v1"), transport=httpx.MockTransport(handler))
    c.waits = []
    c._sleep = c.waits.append
    return c


def test_rate_limit_is_retried_then_succeeds():
    c = client([httpx.Response(429, text="slow down"), httpx.Response(503, text="busy"), httpx.Response(200, json=OK)])
    assert c.chat([{"role": "user", "content": "hi"}])["content"].startswith("1 公里")
    assert c.waits == [2, 5]


def test_retry_after_header_is_respected_and_capped():
    c = client([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(429, headers={"Retry-After": "999"}),
                httpx.Response(200, json=OK)])
    c.chat([{"role": "user", "content": "hi"}])
    assert c.waits == [7.0, 30.0]


def test_persistent_rate_limit_gives_clear_reason():
    c = client([httpx.Response(429, text='{"error": "3 requests per minute"}')])
    with pytest.raises(RuntimeError) as e:
        c.chat([{"role": "user", "content": "hi"}])
    assert len(c.waits) == 3
    text = explain_error(str(e.value))
    assert "请求太频繁" in text and "3 requests per minute" in text


def test_network_error_retried_then_explained():
    c = client([httpx.ConnectError("refused")])
    with pytest.raises(RuntimeError) as e:
        c.chat([{"role": "user", "content": "hi"}])
    assert len(c.waits) == 3 and "连不上模型服务" in explain_error(str(e.value))


def test_client_errors_are_not_retried():
    for code, words in [(401, "Key"), (404, "模型名"), (400, "不支持工具调用")]:
        body = '{"error": "tools are not supported"}' if code == 400 else "x"
        c = client([httpx.Response(code, text=body)])
        with pytest.raises(RuntimeError) as e:
            c.chat([{"role": "user", "content": "hi"}])
        assert c.waits == [] and words in explain_error(str(e.value))


def test_openrouter_no_tool_support_is_explained():
    text = explain_error('RuntimeError: 模型接口返回 404: {"error":{"message":"No endpoints found that support tool use."}}')
    assert "不支持工具调用" in text


# ---------------------------------------------------------------- 评估里的模型出错

def factory(handler):
    def make(settings):
        c = OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler))
        c._sleep = lambda _s: None
        return c
    return make


def test_eval_does_not_start_when_model_unreachable(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1")
    report = run_suite(s, load_suite(), check_first=True,
                       llm_factory=factory(lambda r: httpx.Response(401, text="invalid api key")))
    assert report["results"] == [] and not report["complete"]
    assert report["aborted"].startswith("评估没有开始") and "Key" in report["aborted"]


def test_eval_stops_after_repeated_model_errors_and_says_why(tmp_path):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:  # 连接检查通过，之后被限流
            return httpx.Response(200, json=OK)
        return httpx.Response(429, text="quota exceeded")

    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1")
    report = run_suite(s, load_suite(), check_first=True, llm_factory=factory(handler))
    assert len(report["results"]) == 2 and all(r["model_error"] for r in report["results"])
    assert "连续 2 个任务" in report["aborted"] and "请求太频繁" in report["aborted"]
    assert report["summary"]["model_errors"] == 2 and "quota exceeded" in report["summary"]["model_error_example"]
    first = report["results"][0]["checks"][0]
    assert first["check"] == "任务正常结束" and "请求太频繁" in first["detail"]  # 原因写在结果里，不再只是“任务出错”


def test_eval_model_error_not_confused_with_wrong_answer(tmp_path):
    def handler(req):
        body = json.loads(req.content)
        if body["messages"][-1]["content"].startswith("1 公里"):
            return httpx.Response(200, json=OK)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "不知道"}}]})

    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1")
    report = run_suite(s, load_suite(), ids=["qa-units", "qa-intro"], check_first=True, llm_factory=factory(handler))
    assert [r["passed"] for r in report["results"]] == [True, False]
    assert not any(r["model_error"] for r in report["results"]) and report["aborted"] == ""
    assert report["complete"]


def test_eval_uses_the_same_key_and_model_as_chat(tmp_path):
    seen = []

    def handler(req):
        seen.append((req.headers.get("authorization"), json.loads(req.content)["model"], str(req.url)))
        if req.headers.get("authorization") != "Bearer sk-live":
            return httpx.Response(401, text="no key")
        return httpx.Response(200, json=OK)

    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1", model="free-model",
                 api_key="sk-live")
    report = run_suite(s, load_suite(), ids=["qa-units"], check_first=True, llm_factory=factory(handler))
    assert report["results"][0]["passed"], report["results"][0]["checks"]
    assert seen and all(a == ("Bearer sk-live", "free-model", "http://m/v1/chat/completions") for a in seen)

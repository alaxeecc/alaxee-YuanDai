"""回复的 token 用量、用时、生成速度，以及记录和计时来源。"""
from __future__ import annotations

import json
import pathlib
import re

import httpx

from yuandai import models
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.local_brain import short_model_name
from yuandai.models import (MockLLM, OpenAICompatibleClient, Pacer, new_stats, note_call_stats, stats_brief, stats_live,
                            with_stats)

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _client(resp, model="deepseek-v4-flash"):
    c = OpenAICompatibleClient(Settings(base_url="http://m/v1", model=model), transport=httpx.MockTransport(lambda r: resp),
                               pacer=Pacer())
    c._sleep = lambda _s: None
    return c


def _sse(*chunks):
    body = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def test_engine_timings_give_exact_speed_and_the_first_wait_counts():
    acc = new_stats()

    def ask():
        note_call_stats("yuandai-brain", True, None, 100.0, 200.0, 230.0, None,
                        {"prompt_n": 19269, "prompt_ms": 100000, "cache_n": 18000, "predicted_n": 300, "predicted_ms": 20000})
        note_call_stats("yuandai-brain", True, None, 300.0, 302.0, 310.0, None,
                        {"prompt_n": 500, "prompt_ms": 2500, "cache_n": 37000, "predicted_n": 52, "predicted_ms": 6000},
                        "stop")
    with_stats(acc, ask)
    b = stats_brief(acc, 135.0, tools=2)
    assert b["tps"] == round(352 / 26, 1) and b["out"] == 352      # 一句里问了两次：写的加起来算
    assert b["ttft"] == 100.0                                       # 等多久按第一次
    assert b["in"] == 19769 and b["in_tps"] == round(19769 / 102.5) and b["reused"] == 55000
    assert b["input_total"] == 74769
    assert b["used"] == 37569 and b["total"] == 135.0 and b["tools"] == 2 and b["calls"] == 2
    assert b["local"] is True and "approx" not in b and b["finish"] == "stop"


def test_calls_outside_a_turn_are_not_counted():
    note_call_stats("x", False, None, 1.0, 2.0, 3.0, {"completion_tokens": 10, "prompt_tokens": 5}, None)   # 后台的事
    acc = new_stats()
    with_stats(acc, lambda: None)
    assert stats_brief(acc) == {} and models.current_stats() is None


def test_total_only_usage_does_not_invent_output_or_dilute_measured_speed():
    acc = new_stats()
    with_stats(acc, lambda: note_call_stats("a", False, None, 1, 2, 9, {"total_tokens": 240}, None))
    brief = stats_brief(acc)
    assert brief["total_tokens"] == 240 and "out" not in brief and "tps" not in brief
    with_stats(acc, lambda: note_call_stats("b", True, None, 10, 11, 13, None,
                                          {"prompt_n": 20, "cache_n": 10, "predicted_n": 32, "predicted_ms": 2000}))
    brief = stats_brief(acc)
    assert brief["total_tokens"] == 302 and brief["tps"] == 16
    with_stats(acc, lambda: note_call_stats("b", True, None, 14, 15, 19, None, {"predicted_n": 70}))
    brief = stats_brief(acc)
    assert brief["total_tokens"] == 372 and "tps" not in brief


def test_cloud_streaming_records_real_model_wait_speed_and_cut_off():
    resp = _sse({"model": "deepseek-v4-flash", "choices": [{"delta": {"content": "好"}}]},
                {"choices": [{"delta": {"content": "的，"}}]},
                {"choices": [{"delta": {"content": "写完了"}, "finish_reason": "length"}]},
                {"choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": 120,
                                          "prompt_tokens_details": {"cached_tokens": 600},
                                          "completion_tokens_details": {"reasoning_tokens": 40}}})
    resp.headers["x-magpie-model"] = "deepseek/deepseek-v4-flash"
    acc = new_stats()
    out = with_stats(acc, lambda: _client(resp, "group/free").chat([{"role": "user", "content": "hi"}], on_text=lambda t: None))
    assert out["content"] == "好的，写完了" and "_finish" not in out
    b = stats_brief(acc)
    assert b["model"] == "deepseek/deepseek-v4-flash" and b["local"] is False   # magpie 派去答的真实模型
    assert b["out"] == 120 and b["approx"] is True and b["think"] == 40 and b["in"] == 900
    assert b["input_total"] == 900 and b["reused"] == 600
    assert b["finish"] == "length" and b["ttft"] is not None and b["tps"] > 0
    assert stats_live(acc) is None  # 三个网络片段不能代表 120 个输出 token 的实时生成速度


def test_whole_response_uses_request_duration_instead_of_json_parsing_time(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(models.time, "time", lambda: clock[0])

    def reply(request):
        assert json.loads(request.content)["stream"]
        clock[0] += 4
        return httpx.Response(200, json={"choices": [{"message": {"content": "回复"}}],
                                        "usage": {"prompt_tokens": 100, "completion_tokens": 40}})

    client = OpenAICompatibleClient(Settings(base_url="http://m/v1", model="demo"),
                                    transport=httpx.MockTransport(reply), pacer=Pacer())
    acc = new_stats()
    with_stats(acc, lambda: client.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None))
    b = stats_brief(acc)
    assert b["approx"] and b["tps"] == 10 and "ttft" not in b


def test_local_brain_asks_for_per_token_timings_and_shows_live_speed():
    sent = {}

    def handler(req):
        sent.update(json.loads(req.content))
        return _sse({"choices": [{"delta": {"content": "一"}}], "timings": {"predicted_per_second": 13.6}},
                    {"choices": [{"delta": {"content": "二"}}], "timings": {"predicted_per_second": 13.9}},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}],
                     "timings": {"prompt_n": 40, "prompt_ms": 200, "cache_n": 0, "predicted_n": 2, "predicted_ms": 150}})
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain"),
                               transport=httpx.MockTransport(handler), pacer=Pacer())
    old = models.local_label, models.local_ctx
    models.local_label, models.local_ctx = (lambda: "Qwen4-35B-A3B"), (lambda: 49152)
    try:
        acc = new_stats()
        with_stats(acc, lambda: c.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None))
    finally:
        models.local_label, models.local_ctx = old
    assert sent.get("timings_per_token") is True
    assert stats_live(acc) == {"tps": 13.9, "model": "Qwen4-35B-A3B"}
    b = stats_brief(acc)
    assert b["model"] == "Qwen4-35B-A3B" and b["local"] is True and b["ctx"] == 49152 and b["used"] == 42
    assert b["tps"] == round(2 / 0.15, 1)


def test_requests_without_a_turn_do_not_ask_for_per_token_timings():
    sent = {}

    def handler(req):
        sent.update(json.loads(req.content))
        return _sse({"choices": [{"delta": {"content": "好"}, "finish_reason": "stop"}]})
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain"),
                               transport=httpx.MockTransport(handler), pacer=Pacer())
    c.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None)
    assert "timings_per_token" not in sent


def test_a_turn_keeps_its_stats_in_the_result_and_the_chat_history(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    llm = MockLLM([{"content": "排好了。", "timings": {"prompt_n": 1200, "prompt_ms": 6000, "cache_n": 300,
                                                     "predicted_n": 136, "predicted_ms": 10000}, "finish": "stop"}])
    old = models.local_label
    models.local_label = lambda: "Qwen4-35B-A3B"
    try:
        agent = Agent(Settings(working_dir=work, data_dir=tmp_path / "data", verify="off"), llm=llm)
        r = agent.chat("今晚帮我把下周的会排一下")
    finally:
        models.local_label = old
    assert r.ok and r.stats["tps"] == 13.6 and r.stats["model"] == "Qwen4-35B-A3B" and r.stats["total"] >= 0
    last = agent.history[-1]
    assert last["role"] == "assistant" and last["stats"] == r.stats
    # 运行数据只给他看，不当上下文发给模型
    from yuandai.agent import plain_context
    assert "tok" not in json.dumps(plain_context(agent.history), ensure_ascii=False) and "13.6" not in \
        json.dumps(plain_context(agent.history), ensure_ascii=False)


def test_turns_with_no_numbers_have_no_stats(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    agent = Agent(Settings(working_dir=work, data_dir=tmp_path / "data", verify="off"), llm=MockLLM([{"content": "好"}]))
    r = agent.chat("在吗")
    assert r.stats == {} and "stats" not in agent.history[-1]


def test_short_model_names():
    assert short_model_name("Qwen4-35B-A3B-Uncensored-AD-IQ3_S.gguf") == "Qwen4-35B-A3B"
    assert short_model_name("Qwen3.8-27B-IQ3_S.gguf") == "Qwen3.8-27B"
    assert short_model_name("gemma-4-26b-it-Q4_K_M-00001-of-00002.gguf") == "gemma-4-26b"
    assert short_model_name("Phi-mini.gguf") == "Phi-mini"


def test_the_page_shows_the_numbers_people_care_about_first():
    js = (ROOT / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "yuandai" / "webui" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "yuandai" / "webui" / "style.css").read_text(encoding="utf-8")
    # 四档：<10 慢 · 10–25 能用 · 25–50 流畅 · ≥50 快
    assert re.search(r'tps < 10 \? \["slow", "慢"\] : tps < 25 \? \["mid", "能用"\] : tps < 50 \? \["ok", "流畅"\] : \["fast", "快"\]', js)
    # 固定三项的顺序、窄屏布局和历史记录由 ui_interactions.mjs 在正式页面验证。
    reply = js.split("function runStats(", 1)[1].split("\n}", 1)[0]
    assert "api(" not in reply and "st.stages" not in reply and "addRecall(" not in js
    for cls in ("spd-slow", "spd-mid", "spd-ok", "spd-fast"):
        assert f".{cls}" in css
    assert 'id="ui-model-name"' in html and 'id="ui-stats"' not in html
    assert "还要约" in js and "runStats(ev.stats" in js and "runStats(m.stats)" in js

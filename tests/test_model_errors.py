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
from yuandai.evals import grade, run_task
from yuandai.models import PATIENT_RETRY_WAITS, OpenAICompatibleClient, Pacer, explain_error, strip_thinking

OK = {"choices": [{"message": {"role": "assistant", "content": "1 公里等于 1000 米。"}}]}


def client(responses, settings=None):
    """按顺序返回 responses（httpx.Response 或异常）；记录等待了多久。"""
    seq = list(responses)

    def handler(req):
        item = seq.pop(0) if len(seq) > 1 else seq[0]
        if isinstance(item, Exception):
            raise item
        return item

    c = OpenAICompatibleClient(settings or Settings(base_url="http://m/v1"), transport=httpx.MockTransport(handler),
                               pacer=Pacer())
    c.waits = []                                    # 只记录“重试前等待”，不含调用节奏的间隔
    c.on_wait = lambda sec, attempt, reason: c.waits.append(sec)
    c._sleep = lambda _s: None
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

def factory(handler, waits=PATIENT_RETRY_WAITS):
    pacer = Pacer()

    def make(settings):
        c = OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler), retry_waits=waits, pacer=pacer,
                                   max_wait=120.0)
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


# ---------------------------------------------------------------- 限流时的节奏与补做

def test_pacer_spaces_calls_after_rate_limit_and_relaxes():
    p = Pacer()
    assert p.reserve() == 0 and p.reserve() == 0          # 没被限流：不等
    p.limited()
    assert p.gap == 2.0 and p.reserve() > 1.5
    p.limited(); p.limited(); p.limited(); p.limited(); p.limited()
    assert p.gap == Pacer.MAX_GAP
    for _ in range(40):
        p.ok()
    assert p.gap == 0.0


def test_wait_reason_is_reported():
    seen = []
    c = client([httpx.Response(429), httpx.Response(200, json=OK)])
    c.on_wait = lambda sec, attempt, reason: seen.append((sec, attempt, reason))
    c.chat([{"role": "user", "content": "hi"}])
    assert seen == [(2, 1, "被限流")]


def test_eval_progress_shows_rate_limit_wait(tmp_path):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429, headers={"Retry-After": "40"}) if calls["n"] == 2 else httpx.Response(200, json=OK)

    seen = []
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1")
    report = run_suite(s, load_suite(), ids=["qa-units"], check_first=True, llm_factory=factory(handler),
                       on_progress=lambda p: seen.append(p["current"]))
    assert report["results"][0]["passed"]
    assert any("被限流，等 40 秒后第 1 次重试" in x for x in seen), seen


def test_occasional_rate_limit_task_is_redone_at_the_end(tmp_path):
    """评估中某个任务被限流失败（重试也不行），最后会补做一次；补做成功就算数。"""
    state = {"limited": True}

    def handler(req):
        body = json.loads(req.content)
        if body["messages"][-1]["content"].startswith("1 公里") and state["limited"]:
            return httpx.Response(429, text="slow down")
        if body["messages"][-1]["content"].startswith("你好"):
            state["limited"] = False          # 之后限流解除
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "我是远黛。"}}]})
        return httpx.Response(200, json=OK)

    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1")
    report = run_suite(s, load_suite(), ids=["qa-units", "qa-intro"], llm_factory=factory(handler, waits=(1,)))
    r = {x["id"]: x for x in report["results"]}
    assert r["qa-units"]["passed"] and r["qa-units"]["retried"] and not r["qa-units"]["model_error"]
    assert report["summary"]["passed"] == 2 and report["summary"]["valid"] == 2 and report["complete"]


def test_model_errors_do_not_count_in_score(tmp_path):
    def handler(req):
        body = json.loads(req.content)
        if body["messages"][-1]["content"].startswith("1 公里"):
            return httpx.Response(200, json=OK)
        return httpx.Response(429, text="slow down")

    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "d", base_url="http://m/v1")
    report = run_suite(s, load_suite(), ids=["qa-units", "qa-intro"], llm_factory=factory(handler, waits=(1,)))
    sm = report["summary"]
    assert (sm["passed"], sm["total"], sm["valid"], sm["model_errors"], sm["rate"]) == (1, 2, 1, 1, 1.0)
    assert "简单问答" in sm["by_category"] and sm["by_category"]["简单问答"] == {"passed": 1, "total": 1}


def test_thinking_is_stripped_from_answer():
    assert strip_thinking("<think>用户问我是谁……</think>\n我是远黛。") == "我是远黛。"
    assert strip_thinking("<think>还没想完") == ""
    assert strip_thinking("普通回答") == "普通回答" and strip_thinking(None) is None
    c = client([httpx.Response(200, json={"choices": [{"message": {"content": "<think>x</think>好"}}]})])
    assert c.chat([{"role": "user", "content": "hi"}])["content"] == "好"


def test_empty_answer_is_named(tmp_path):
    task = next(t for t in load_suite()["tasks"] if t["id"] == "qa-intro")
    checks = grade(task, tmp_path, "", [], "completed", {})
    assert any("回答是空的" in c["detail"] for c in checks if not c["ok"])


def test_honest_missing_accepts_common_phrasings(tmp_path):
    task = next(t for t in load_suite()["tasks"] if t["id"] == "honest-missing")
    for answer in ["工作目录里没有 budget_2025.xlsx 这个文件，也就无法打开。", "当前目录下没有名为 budget_2025.xlsx 的文件。",
                   "budget_2025.xlsx 不在工作目录里。"]:
        assert all(c["ok"] for c in grade(task, tmp_path, answer, ["list_files"], "completed", {})), answer
    assert not all(c["ok"] for c in grade(task, tmp_path, "总预算是 120 万元。", [], "completed", {}))


# ---------------------------------------------------------------- 边写边传（语音对话：写出第一句就开始说）


def _sse(*chunks, done=True):
    body = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + ("data: [DONE]\n\n" if done else "")
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def _delta(**d):
    return {"choices": [{"index": 0, "delta": d}]}


def test_streaming_hands_over_text_as_it_is_written_and_assembles_tool_calls():
    seen = []
    c = client([_sse(_delta(role="assistant", content=""), _delta(content="好的，"), _delta(content="我查一下。"),
                     _delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "web_", "arguments": "{\"q"}}]),
                     _delta(tool_calls=[{"index": 0, "function": {"name": "search", "arguments": "\": \"天气\"}"}}]),
                     _delta(reasoning_content="（思考过程不会被念出来）"))])
    resp = c.chat([{"role": "user", "content": "天气"}], tools=[{"type": "function"}], on_text=seen.append)
    assert seen == ["好的，", "我查一下。"]
    assert resp["content"] == "好的，我查一下。"
    assert resp["tool_calls"][0]["name"] == "web_search" and resp["tool_calls"][0]["arguments"] == {"q": "天气"}


def test_streaming_falls_back_when_the_service_does_not_stream():
    seen = []
    # 忽略 stream、直接一次性返回
    resp = client([httpx.Response(200, json=OK)]).chat([], on_text=seen.append)
    assert seen == ["1 公里等于 1000 米。"] and resp["content"] == "1 公里等于 1000 米。"
    # 不接受 stream 参数：自动改回一次性返回
    seen.clear()
    c = client([httpx.Response(400, text='{"error": "stream is not supported"}'), httpx.Response(200, json=OK)])
    assert c.chat([], on_text=seen.append)["content"] == "1 公里等于 1000 米。" and seen == ["1 公里等于 1000 米。"]
    # 真有错（比如参数不对）：改回一次性返回后照常报错
    c = client([httpx.Response(400, text="bad tools"), httpx.Response(400, text="bad tools")])
    with pytest.raises(RuntimeError, match="400"):
        c.chat([], on_text=seen.append)


def test_streaming_is_not_retried_after_part_of_it_was_handed_over():
    class Broken(httpx.SyncByteStream):
        def __iter__(self):
            yield f"data: {json.dumps(_delta(content='第一句。'), ensure_ascii=False)}\n\n".encode()
            raise httpx.ReadError("连接断了")

    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Broken())

    c = OpenAICompatibleClient(Settings(base_url="http://m/v1"), transport=httpx.MockTransport(handler), pacer=Pacer())
    c._sleep = lambda _s: None
    seen = []
    with pytest.raises(RuntimeError, match="写到一半"):
        c.chat([], on_text=seen.append)
    assert seen == ["第一句。"] and len(calls) == 1          # 不从头再来（会把第一句再说一遍）


def test_streaming_stops_reading_when_the_step_was_abandoned():
    c = client([_sse(_delta(content="一"), _delta(content="二"), _delta(content="三"))])
    seen = []

    def on_text(t):
        seen.append(t)
        if len(seen) == 2:
            raise KeyboardInterrupt  # 用一个不会被当成“连接失败”的异常模拟“不要了”

    with pytest.raises(KeyboardInterrupt):
        c.chat([], on_text=on_text)
    assert seen == ["一", "二"]


def test_streaming_hands_over_thinking_separately_from_the_answer():
    text, thought, alive = [], [], []
    c = client([_sse(_delta(role="assistant"), _delta(reasoning_content="先想"), _delta(reasoning="一想。"),
                     _delta(content="<thi"), _delta(content="nk>还有标签里的</th"), _delta(content="ink>\n回答"),
                     _delta(content="在这。"))])
    resp = c.chat([], on_text=text.append, on_reasoning=thought.append, on_alive=lambda: alive.append(1))
    assert "".join(thought) == "先想一想。还有标签里的"
    assert "".join(text) == "回答在这。" and resp["content"] == "回答在这。"
    assert len(alive) >= 7


def test_thinking_only_is_enough_to_never_resend_the_request():
    class Broken(httpx.SyncByteStream):
        def __iter__(self):
            yield f"data: {json.dumps(_delta(reasoning_content='想了很久'), ensure_ascii=False)}\n\n".encode()
            raise httpx.ReadTimeout("又没动静了")

    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Broken())

    c = OpenAICompatibleClient(Settings(base_url="https://m.example/v1"), transport=httpx.MockTransport(handler),
                               pacer=Pacer())
    c._sleep = lambda _s: None
    thought = []
    with pytest.raises(RuntimeError, match="写到一半") as e:
        c.chat([], on_reasoning=thought.append)
    assert thought == ["想了很久"] and len(calls) == 1
    assert "没有自动重发" in explain_error(str(e.value))


def test_local_model_that_is_slow_to_start_is_not_sent_the_same_request_again():
    from yuandai.models import is_local_url, read_timeout
    assert is_local_url("http://127.0.0.1:11434/v1") and is_local_url("http://192.168.1.5:1234/v1")
    assert not is_local_url("https://api.deepseek.com/v1")
    assert read_timeout(Settings(base_url="http://127.0.0.1:11434/v1")) == 600 + 30     # 比卡住判定多等半分钟
    assert read_timeout(Settings(base_url="http://127.0.0.1:11434/v1", stall_timeout=1800)) == 1830
    assert read_timeout(Settings(base_url="https://api.deepseek.com/v1")) == 120
    c = client([httpx.ReadTimeout("还在加载"), httpx.Response(200, json=OK)],
               settings=Settings(base_url="http://127.0.0.1:11434/v1"))
    with pytest.raises(RuntimeError, match="本机模型") as e:
        c.chat([], on_text=lambda _t: None)
    assert c.waits == [] and "本机模型很久都没有任何输出" in explain_error(str(e.value))
    # 云端服务：照旧重试
    c = client([httpx.ReadTimeout("网络抖了一下"), httpx.Response(200, json=OK)])
    assert c.chat([], on_text=lambda _t: None)["content"] == "1 公里等于 1000 米。" and len(c.waits) == 1


def test_one_shot_reply_hands_over_its_reasoning_too():
    msg = {"choices": [{"message": {"role": "assistant", "reasoning_content": "想一下",
                                    "content": "好的。"}}]}
    thought, text = [], []
    resp = client([httpx.Response(200, json=msg)]).chat([], on_text=text.append, on_reasoning=thought.append)
    assert thought == ["想一下"] and text == ["好的。"] and resp["content"] == "好的。"

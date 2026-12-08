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


# ---------------------------------------------------------------- 他的电脑上真出过的两种 400（2026-11-30 的任务记录）


def _recording(responses, settings):
    """按顺序回 responses，记下每次发出去的请求内容。"""
    seq, sent = list(responses), []

    def handler(req):
        sent.append(json.loads(req.content))
        item = seq.pop(0) if len(seq) > 1 else seq[0]
        return item

    c = OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler), pacer=Pacer())
    c._sleep = lambda _s: None
    return c, sent


def test_deepseek_thinking_mode_gets_its_reasoning_back():
    """deepseek-v4-pro（思考模式）：用过工具的那几步，它想的内容要原样传回去，不然 400 “reasoning_content … must be
    passed back”。别的模型（比如 flash 先做的几步）写的没有，就给空的。"""
    from yuandai.models import to_wire_message
    reply = {"choices": [{"message": {"role": "assistant", "content": None, "reasoning_content": "先看看文件",
                                      "tool_calls": [{"id": "c1", "type": "function",
                                                      "function": {"name": "read_file", "arguments": "{}"}}]}}]}
    c, sent = _recording([httpx.Response(200, json=reply), httpx.Response(200, json=OK)],
                         Settings(base_url="https://api.deepseek.com/v1", model="deepseek-v4-pro"))
    resp = c.chat([{"role": "user", "content": "看看 a.txt"}])
    assert resp["reasoning_content"] == "先看看文件"
    wire = to_wire_message(resp)
    assert wire["reasoning_content"] == "先看看文件"
    flash_step = {"role": "assistant", "content": "我读一下",
                  "tool_calls": [{"id": "c0", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]}
    c.chat([{"role": "user", "content": "看看 a.txt"}, flash_step, {"role": "tool", "tool_call_id": "c0", "content": "a.txt"},
            wire, {"role": "tool", "tool_call_id": "c1", "content": "远黛你好"}])
    sent_assist = [m for m in sent[-1]["messages"] if m["role"] == "assistant"]
    assert [m["reasoning_content"] for m in sent_assist] == ["", "先看看文件"]


def test_other_services_do_not_get_reasoning_content():
    c, sent = _recording([httpx.Response(200, json=OK)], Settings(base_url="http://m/v1", model="glm-5"))
    c.chat([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "嗯", "reasoning_content": "想"},
            {"role": "user", "content": "再说"}])
    assert all("reasoning_content" not in m for m in sent[0]["messages"])


def test_reasoning_content_is_fixed_by_what_the_service_says():
    """名字里看不出来的（经别家转的 DeepSeek）：它报“要传回”就传回去，再问一次。"""
    need = httpx.Response(400, text='{"error":{"message":"The `reasoning_content` in the thinking mode must be passed back '
                                     'to the API.","type":"invalid_request_error"}}')
    c, sent = _recording([need, httpx.Response(200, json=OK)], Settings(base_url="http://relay/v1", model="free/v4"))
    msgs = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "嗯",
                                                "tool_calls": [{"id": "c", "type": "function",
                                                                "function": {"name": "x", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c", "content": "ok"}]
    assert c.chat(msgs)["content"].startswith("1 公里")
    assert "reasoning_content" not in sent[0]["messages"][1] and sent[-1]["messages"][1]["reasoning_content"] == ""


def test_local_model_context_overflow_is_trimmed_and_remembered():
    """本机大脑上下文 32768，她一次发了 39982 个 token（人设 + 记忆 + 很长的旧对话）：以前这一步就失败、换成云端模型；
    现在记下上下文多长，拿掉最早的几段对话再问一次；下一次发之前就先剪好，不再报错。"""
    from yuandai import models
    models._CTX_SEEN.clear()
    over = httpx.Response(400, text='{"error":{"code":400,"message":"request (39982 tokens) exceeds the available context '
                                    'size (32768 tokens), try increasing it","type":"exceed_context_size_error",'
                                    '"n_prompt_tokens":39982,"n_ctx":32768}}')
    c, sent = _recording([over, over, httpx.Response(200, json=OK)],
                         Settings(base_url="http://127.0.0.1:8090/v1", model="yuandai-brain"))
    old = []
    for i in range(30):
        old += [{"role": "user", "content": f"第{i}句" + "很长的旧话" * 300}, {"role": "assistant", "content": "好" * 1500}]
    msgs = [{"role": "system", "content": "人设" * 2000}] + old + [{"role": "user", "content": "现在这句"}]
    assert c.chat(msgs)["content"].startswith("1 公里")
    first, retry = sent[0]["messages"], sent[-1]["messages"]
    assert len(retry) < len(first) and retry[0] == first[0] and retry[-1]["content"] == "现在这句"
    assert len(json.dumps(retry, ensure_ascii=False)) * 39982 / len(json.dumps(first, ensure_ascii=False)) < 32768 - 8192
    n = len(sent)
    c.chat(msgs)                                          # 下一次：发之前就剪好，一次就过
    assert len(sent) == n + 1 and len(sent[-1]["messages"]) == len(retry)
    models._CTX_SEEN.clear()


def test_overflow_that_cannot_be_trimmed_is_reported():
    from yuandai import models
    models._CTX_SEEN.clear()
    over = httpx.Response(400, text='request (40000 tokens) exceeds the available context size (32768 tokens)')
    c, sent = _recording([over], Settings(base_url="http://127.0.0.1:8090/v1", model="yuandai-brain"))
    with pytest.raises(RuntimeError, match="exceeds the available context"):
        c.chat([{"role": "system", "content": "人设" * 30000}, {"role": "user", "content": "这句"}])
    models._CTX_SEEN.clear()


# ---------------------------------------------------------------- 写成文字的工具调用（2026-12-04：到点说的话发出来一串 <｜DSML｜…>）

DSML = ("<｜DSML｜function_calls>\n<｜DSML｜invoke name=\"open_tools\">\n"
        "<｜DSML｜parameter name=\"name\" string=\"true\">browser</｜DSML｜parameter>\n"
        "<｜DSML｜parameter name=\"limit\" string=\"false\">3</｜DSML｜parameter>\n"
        "</｜DSML｜invoke>\n</｜DSML｜function_calls>")


def test_tool_calls_written_as_text_never_reach_him_and_become_real_calls():
    from yuandai.models import split_text_tool_calls
    # 一次性返回：DeepSeek 的 DSML（他看到的就是这种，空格也照样认）
    resp = client([httpx.Response(200, json={"choices": [{"message": {
        "role": "assistant", "content": "好呀，我这就去看看。\n" + DSML}}]})]).chat([], None)
    assert resp["content"] == "好呀，我这就去看看。" and "DSML" not in json.dumps(resp, ensure_ascii=False).replace("call_text", "")
    assert [(c["name"], c["arguments"]) for c in resp["tool_calls"]] == [("open_tools", {"name": "browser", "limit": 3})]
    spaced = DSML.replace("｜function_calls", "｜ calls").replace("｜invoke", "｜ invoke").replace("｜parameter", "｜ parameter")
    assert split_text_tool_calls(spaced) == (None, [{"id": "call_text_0", "type": "function", "function": {
        "name": "open_tools", "arguments": json.dumps({"name": "browser", "limit": 3})}}])
    # 别的写法：DeepSeek V3 的 tool▁calls、Qwen 的 <tool_call>
    v3 = ("<｜tool▁calls▁begin｜><｜tool▁call▁begin｜>function<｜tool▁sep｜>web_search\n```json\n{\"q\": \"天气\"}\n```"
          "<｜tool▁call▁end｜><｜tool▁calls▁end｜>")
    v31 = "<｜tool▁calls▁begin｜><｜tool▁call▁begin｜>web_search<｜tool▁sep｜>{\"q\": \"天气\"}<｜tool▁call▁end｜><｜tool▁calls▁end｜>"
    qwen = "嗯\n<tool_call>\n{\"name\": \"web_search\", \"arguments\": {\"q\": \"天气\"}}\n</tool_call>"
    for text, before in [(v3, None), (v31, None), (qwen, "嗯")]:
        content, calls = split_text_tool_calls(text)
        assert content == before and [(c["function"]["name"], json.loads(c["function"]["arguments"])) for c in calls] \
            == [("web_search", {"q": "天气"})], text
    # 接口已经给了真正的调用：只剪掉正文里那串，不重复
    both = client([httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": DSML, "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}]}}]})]).chat([], None)
    assert both["content"] is None and [c["id"] for c in both["tool_calls"]] == ["c1"]
    # 平常的话里有 < 不受影响
    assert split_text_tool_calls("3 < 5，<b>好</b>") == ("3 < 5，<b>好</b>", [])


def test_streamed_tool_markup_is_held_back_from_the_chat():
    seen = []
    pieces = ["好呀，", "我去看看。<", "｜DS", "ML｜function_calls>\n<｜DSML｜invoke name=\"open_tools\">",
              "<｜DSML｜parameter name=\"name\" string=\"true\">browser</｜DSML｜parameter></｜DSML｜invoke>"]
    c = client([_sse(*[_delta(content=p) for p in pieces])])
    resp = c.chat([], None, on_text=seen.append)
    assert "".join(seen) == "好呀，我去看看。" and "<" not in "".join(seen)
    assert resp["content"] == "好呀，我去看看。" and resp["tool_calls"][0]["name"] == "open_tools"
    # 只是个 "<"：等下一段来了照样传出去
    seen.clear()
    client([_sse(_delta(content="3 <"), _delta(content=" 5"))]).chat([], None, on_text=seen.append)
    assert "".join(seen) == "3 < 5"


def test_old_leaked_markup_in_history_is_not_sent_back_to_the_model():
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json=OK)
    c = OpenAICompatibleClient(Settings(base_url="http://m/v1"), transport=httpx.MockTransport(handler), pacer=Pacer())
    c.chat([{"role": "user", "content": "到点了吗"}, {"role": "assistant", "content": "到点啦\n" + DSML},
            {"role": "user", "content": "嗯"}], None)
    assert [m["content"] for m in sent[0]["messages"]] == ["到点了吗", "到点啦", "嗯"]


def test_local_context_overflow_is_explained_as_too_short_a_context_not_a_weak_model():
    # 12-06 他看到的：“…超过了这个模型一次（或每分钟）能收的量。这个只适合小事…陪你聊天用不了”——那是给免费云端接口的话
    from yuandai.models import explain_error
    text = ('RuntimeError: 模型接口返回 400: {"error":{"code":400,"message":"request (31686 tokens) exceeds the available '
            'context size (16384 tokens), try increasing it","type":"exceed_context_size_error"}}')
    out = explain_error(text)
    assert "31,686" in out and "16,384" in out and "上下文" in out
    assert "只适合小事" not in out and "每分钟" not in out and "关掉" not in out


def test_origin_hint_points_at_where_it_raised():
    """12-08 他报的 TypeError 只有一句消息没有位置：失败文案要带出错的文件:行（她照着自己修）。"""
    from yuandai.agent import origin_hint
    tb = ('Traceback (most recent call last):\n'
          '  File "/x/yuandai/models.py", line 1446, in _stream\n'
          "    chunk['error']\n"
          "TypeError: string indices must be integers, not 'str'")
    assert origin_hint(tb) == "（出在 models.py:1446）"
    assert origin_hint("") == ""
    assert origin_hint("没有堆栈") == ""
    try:
        raise ValueError("boom")
    except ValueError:
        assert "test_model_errors.py" in origin_hint()   # 不传 tb：取当前正在处理的异常

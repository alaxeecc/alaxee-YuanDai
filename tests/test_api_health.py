"""接口用得怎么样（api_health.py）：为什么老失败（白话）、刚失败过的先跳过、免费额度体检、按结果排好后台和备用。不联网。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import api_health as ah
from yuandai.config import Settings
from yuandai.models import OpenAICompatibleClient, explain_error
from yuandai.routing import RoutedLLM
from yuandai.server import AppState, create_app

GEM = "https://generativelanguage.googleapis.com/v1beta/openai"
OR = "https://openrouter.ai/api/v1"
ZP = "https://open.bigmodel.cn/api/paas/v4"
SF = "https://api.siliconflow.cn/v1"
GROQ = "https://api.groq.com/openai/v1"


def test_classify_real_error_messages():
    """各家真实的报错长相 → 种类。"""
    cases = {
        # Gemini 免费档一天的次数用完（2026-11 一天只有约 20 次）
        '模型接口返回 429: {"error": {"code": 429, "message": "You exceeded your current quota. Quota exceeded for metric: '
        'generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20", "details": [{"quotaId": '
        '"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}], "status": "RESOURCE_EXHAUSTED"}}': "daily",
        '模型接口返回 429: {"error": {"message": "Quota exceeded ... GenerateRequestsPerMinutePerProjectPerModel-FreeTier", '
        '"status": "RESOURCE_EXHAUSTED"}}': "rate",
        '模型接口返回 400: [{"error": {"code": 400, "message": "User location is not supported for the API use.", '
        '"status": "FAILED_PRECONDITION"}}]': "region",
        # Groq：一次的请求超过每分钟能用的字数
        '模型接口返回 413: {"error":{"message":"Request too large for model `llama-3.3-70b-versatile` on tokens per minute '
        '(TPM): Limit 6000, Requested 9512"}}': "too_big",
        '模型接口返回 429: {"error":{"message":"Rate limit reached for model `x` on tokens per minute (TPM): Limit 6000, '
        'Used 5800, Requested 900"}}': "rate",
        '模型接口返回 429: {"error":{"message":"Rate limit reached ... on tokens per day (TPD): Limit 100000"}}': "daily",
        '模型接口返回 429: {"error":{"message":"Rate limit exceeded: free-models-per-day. Add 10 credits"}}': "daily",
        '模型接口返回 404: {"error":{"message":"No endpoints found that support tool use."}}': "no_tools",
        '模型接口返回 404: {"error":{"message":"No endpoints found for meta-llama/x:free."}}': "model_gone",
        '模型接口返回 402: {"error":{"message":"Insufficient Balance"}}': "balance",
        '模型接口返回 429: {"error":{"code":"insufficient_quota","message":"You exceeded your current quota"}}': "balance",
        '模型接口返回 403: {"code":30001,"message":"Sorry, your account balance is insufficient"}': "balance",
        '模型接口返回 429: {"error":{"code":"1302","message":"您当前使用该API的并发数过高，请降低并发"}}': "rate",
        '模型接口返回 400: {"error":{"code":"1301","message":"系统检测到输入或生成内容可能包含不安全或敏感内容"}}': "filter",
        '模型接口返回 401: {"error":{"message":"Invalid API Key"}}': "key",
        '模型接口返回 400: {"error":{"code":"model_not_found","message":"The model `x` does not exist"}}': "model_gone",
        '模型接口返回 400: {"error":{"message":"This model\'s maximum context length is 32768 tokens"}}': "too_big",
        "连不上模型服务（重试 3 次后仍失败）：ConnectError: [Errno 111]": "net",
        "连不上模型服务（重试 3 次后仍失败）：ReadTimeout: timed out": "timeout",
        "模型接口返回 503: upstream error": "server",
    }
    for text, kind in cases.items():
        assert ah.classify(text) == kind, (text, ah.classify(text))
    assert not ah.is_api_error("任务已经停下") and ah.is_api_error("模型接口返回 429: x")
    # 报错说明也用上这些：说清楚是今天的免费次数用完了，而不是笼统的“请求太频繁”
    assert "今天的免费次数用完了" in explain_error(next(iter(cases)))
    assert "代理" in explain_error('模型接口返回 400: User location is not supported for the API use.')


def test_free_notes_and_candidates():
    assert ah.free_note(OR, "qwen/qwen3-coder:free")["per_day"] == 50
    assert ah.free_note(OR, "qwen/qwen3-coder")["free"] == "paid"
    assert ah.free_note(GEM, "gemini-3-flash")["per_day"] == 20 and ah.free_note(GEM, "gemini-3.5-flash-lite")["per_day"] == 500
    assert ah.free_note(GEM, "gemini-3.1-pro")["free"] == "paid"
    assert ah.free_note(ZP, "glm-4.7-flash")["free"] == "free" and ah.free_note(ZP, "glm-4.7-flashx")["free"] == "paid"
    assert ah.free_note(SF, "Qwen/Qwen3-8B")["free"] == "free"
    assert ah.free_note(SF, "Qwen/Qwen3-30B-A3B")["free"] == "paid"          # A3B 是激活参数，不是 3B
    assert ah.free_note(SF, "Qwen/Qwen2.5-72B-Instruct")["free"] == "paid"
    assert ah.free_note(SF, "Pro/Qwen/Qwen2.5-7B-Instruct")["free"] == "paid"
    ids = ["openai/gpt-5", "qwen/qwen3-235b:free", "meta-llama/llama-3.3-70b:free", "x/embed:free", "deepseek/deepseek-v4:free",
           "z/thing:free"]
    assert ah.candidates(OR, ids) == ["deepseek/deepseek-v4:free", "qwen/qwen3-235b:free", "meta-llama/llama-3.3-70b:free"]
    assert ah.candidates(GEM, ["gemini-3-flash", "gemini-3.5-flash-lite", "gemini-3.1-pro", "text-embedding-004"])[0] \
        == "gemini-3.5-flash-lite"                                         # 一天 500 次的排前面
    assert ah.candidates("https://api.deepseek.com/v1", ["deepseek-flash"]) == []


def test_record_and_skip(tmp_path):
    h = ah.Health(tmp_path / "h.json")
    now = 1_800_000_000.0                                                  # UTC 某天
    # Gemini 今天的次数用完：到太平洋时间零点（UTC 8 点）前都跳过；服务说的“39 秒后再试”不信
    h.record(GEM, "gemini-3-flash", False, '模型接口返回 429: ... PerDay ... RESOURCE_EXHAUSTED', retry_after=39, now=now)
    why = h.skip_reason(GEM, "gemini-3-flash", now=now + 120)
    assert "今天的次数用完了" in why
    reset = ah._next_reset("pt0", now)
    assert time.gmtime(reset).tm_hour == 8 and not h.skip_reason(GEM, "gemini-3-flash", now=reset + 1)
    # 每分钟限流：按服务说的秒数；连着被限流越歇越久
    h.record(ZP, "glm-4.7-flash", False, "模型接口返回 429: 并发数过高", retry_after=20, now=now)
    assert h.skip_reason(ZP, "glm-4.7-flash", now=now + 10) and not h.skip_reason(ZP, "glm-4.7-flash", now=now + 21)
    h.record(ZP, "glm-4.7-flash", False, "模型接口返回 429: rate limit", now=now + 30)
    h.record(ZP, "glm-4.7-flash", False, "模型接口返回 429: rate limit", now=now + 200)
    assert h.data[ah.key_of(ZP, "glm-4.7-flash")]["cool"]["until"] == now + 200 + 240   # 第三次：60 → 120 → 240 秒
    h.record(ZP, "glm-4.7-flash", True, ms=900, now=now + 400)                  # 成了一次：不再跳过
    assert not h.skip_reason(ZP, "glm-4.7-flash", now=now + 401)
    # Key 不对：换了 Key 马上再试
    h.record(OR, "a:free", False, "模型接口返回 401: Invalid API Key", api_key="old", now=now)
    assert h.skip_reason(OR, "a:free", api_key="old", now=now + 60)
    assert not h.skip_reason(OR, "a:free", api_key="new", now=now + 60)
    # 话太长：只跳过差不多长的；不会用工具：只在要用工具时跳过
    h.record(GROQ, "llama", False, "模型接口返回 413: Request too large", chars=30000, now=now)
    assert h.skip_reason(GROQ, "llama", chars=29000, now=now + 5) and not h.skip_reason(GROQ, "llama", chars=3000, now=now + 5)
    h.record(OR, "b:free", False, "模型接口返回 404: No endpoints found that support tool use", tools=True, now=now)
    assert h.skip_reason(OR, "b:free", tools=True, now=now + 5) == "不会用工具"
    assert not h.skip_reason(OR, "b:free", tools=False, now=now + 5)
    # 存下来，重开远黛还在
    assert ah.Health(tmp_path / "h.json").skip_reason(OR, "b:free", tools=True, now=now + 5)


def _settings(base, model, key="k"):
    return Settings(base_url=base, model=model, api_key=key)


def test_client_records_and_does_not_wait_when_there_is_a_spare(tmp_path):
    h = ah.Health(tmp_path / "h.json")
    ah.set_health(h)
    hits = {"n": 0}

    def handler(req):
        hits["n"] += 1
        return httpx.Response(429, headers={"retry-after": "30"}, json={"error": {"message": "Rate limit exceeded"}})
    c = OpenAICompatibleClient(_settings(ZP, "glm-4.7-flash"), transport=httpx.MockTransport(handler), retry_waits=(5, 5))
    waits = []
    c._sleep = waits.append
    try:
        ah.with_spare(True, lambda: c.chat([{"role": "user", "content": "hi"}]))
    except RuntimeError as e:
        assert getattr(e, "retry_after", None) == 30
    assert hits["n"] == 1 and not waits                                    # 有别的可换：不在这里等 30 秒重试
    rec = h.data[ah.key_of(ZP, "glm-4.7-flash")]
    assert rec["log"][-1]["kind"] == "rate" and rec["cool"]["until"] - time.time() > 25

    def ok(req):
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    c2 = OpenAICompatibleClient(_settings(OR, "x:free"), transport=httpx.MockTransport(ok))
    c2.chat([{"role": "user", "content": "hi"}])
    assert h.data[ah.key_of(OR, "x:free")]["log"][-1]["ok"]
    # 本机模型不记
    c3 = OpenAICompatibleClient(_settings("http://127.0.0.1:8091/v1", "yuandai-brain"), transport=httpx.MockTransport(ok))
    c3.chat([{"role": "user", "content": "hi"}])
    assert not any("127.0.0.1" in k for k in h.data)


class Fake:
    def __init__(self, base, model, fail=None):
        self.settings = _settings(base, model)
        self.fail, self.calls = fail, 0

    def chat(self, messages, tools=None):
        self.calls += 1
        if self.fail:
            raise RuntimeError(self.fail)
        return {"role": "assistant", "content": "好", "tool_calls": []}


def test_routed_skips_what_just_failed_and_falls_back_to_it_last(tmp_path):
    h = ah.Health(tmp_path / "h.json")
    ah.set_health(h)
    h.record(GEM, "gemini-3-flash", False, "模型接口返回 429: PerDay RESOURCE_EXHAUSTED")
    gem, zp = Fake(GEM, "gemini-3-flash"), Fake(ZP, "glm-4.7-flash")
    r = RoutedLLM([("gemini-3-flash", gem), ("glm-4.7-flash", zp)], kind="background")
    r.chat([{"role": "user", "content": "hi"}])
    assert gem.calls == 0 and zp.calls == 1                                # 今天用完了的直接跳过，不白等
    assert "今天的次数用完了" in r.take_notice()
    zp.fail = "模型接口返回 503: down"
    r.chat([{"role": "user", "content": "hi"}])
    assert gem.calls == 1                                                  # 别的都不行：跳过的也试一下


def test_summary_explains_and_arranges(tmp_path):
    h = ah.Health(tmp_path / "h.json")
    now = time.time() // 86400 * 86400 + 20 * 3600                         # 固定在 UTC 20 点：离 Gemini 每天重置（太平洋时间 0 点）远一点
    for i in range(10):                                                    # Gemini：一天 20 次，早上就用完
        h.record(GEM, "gemini-3-flash", i < 3, "" if i < 3 else "模型接口返回 429: PerDay RESOURCE_EXHAUSTED",
                 ms=2000, now=now - 3000 + i)
    for i in range(6):
        h.record(ZP, "glm-4.7-flash", True, ms=1500, tools=True, chars=30000, now=now - 2000 + i)
    for i in range(5):
        h.record(SF, "Qwen/Qwen3-8B", True, ms=800, tools=True, chars=30000, now=now - 1000 + i)
    h.record(OR, "q:free", False, "模型接口返回 404: No endpoints found that support tool use", tools=True, now=now - 10)
    h.record(OR, "q:free", True, ms=900, now=now - 5)
    s = h.summary(now=now, names={GEM: "Google Gemini", ZP: "智谱 GLM", SF: "硅基流动"},
                  roles={ah.key_of(GEM, "gemini-3-flash"): ["后台的事"]}, demand={"background": 80})
    by = {m["model"]: m for m in s["models"]}
    g = by["gemini-3-flash"]
    assert g["verdict"] == "暂时用不了" and "今天的次数用完了" in g["why"] and g["roles"] == ["后台的事"]
    assert "一天只有约 20 次" in g["good_for"] and "80 次" in g["good_for"]
    assert by["Qwen/Qwen3-8B"]["verdict"] == "好用" and by["Qwen/Qwen3-8B"]["avg_s"] == 0.8
    assert "不用工具的事" in by["q:free"]["good_for"]
    assert "Google Gemini 的 gemini-3-flash" in s["headline"] and "80 次" in s["headline"]
    arr = ah.arrange(s["models"])
    assert arr["background"]["model"] == "Qwen/Qwen3-8B" and arr["spare"]["model"] == "glm-4.7-flash"   # 不同的两家
    assert "后台用" in arr["why"]


def test_free_check_endpoint_probes_and_applies(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("ZHIPU_API_KEY=zp\nOPENROUTER_API_KEY=or\nGEMINI_API_KEY=gm\n", encoding="utf-8")
    seen = []

    def handler(req: httpx.Request):
        url = str(req.url)
        if url.endswith("/models"):
            if "openrouter" in url:
                return httpx.Response(200, json={"data": [{"id": "qwen/qwen3-235b:free"}, {"id": "openai/gpt-5"}]})
            if "bigmodel" in url:
                return httpx.Response(200, json={"data": [{"id": "glm-4.7-flash"}, {"id": "glm-5"}]})
            return httpx.Response(400, json={"error": {"message": "User location is not supported for the API use."}})
        body = json.loads(req.content)
        seen.append(body["model"])
        assert body.get("tools")                                           # 体检带一个工具：看它会不会用
        if body["model"].endswith(":free"):
            return httpx.Response(404, json={"error": {"message": "No endpoints found that support tool use."}})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                  environ={})
    st.reload()
    c = TestClient(create_app(st, transport=httpx.MockTransport(handler)), base_url="http://127.0.0.1:8765")
    assert c.get("/api/free_check").json()["models"] == []
    info = c.post("/api/free_check", json={}).json()
    assert set(seen) >= {"glm-4.7-flash", "qwen/qwen3-235b:free"} and "glm-5" not in seen and "openai/gpt-5" not in seen
    by = {m["model"]: m for m in info["models"]}
    assert by["glm-4.7-flash"]["verdict"] == "好用" and by["qwen/qwen3-235b:free"]["tools"] is False
    prob = info["check"]["problems"][0]
    assert prob["provider"] == "Google Gemini" and prob["kind"] == "地区不支持"
    assert info["arrange"]["background"]["model"] == "glm-4.7-flash"
    r = c.post("/api/free_check/apply", json={}).json()
    assert r["routing"]["roles"]["background"]["model"] == "glm-4.7-flash" and r["routing"]["roles"]["background"]["enabled"]
    assert st.background_llm().label == "glm-4.7-flash"
    assert (tmp_path / "data" / "api_health.json").exists()


TR = "https://api.tokenrouter.com/v1"
IP_BODY = ('{"error":{"code":"IP_NOT_ALLOWED","message":"Forbidden. (request id: 20261201155637319982707yBFrDm0u)",'
           '"type":"api_error"}}')
PROXY = "http://127.0.0.1:7890"


def test_ip_not_allowed_is_its_own_kind_with_a_plain_fix():
    """12-02 他用 TokenRouter：获取模型列表 403 IP_NOT_ALLOWED。以前归成“没有权限”，说的是模型要实名，对不上。"""
    assert ah.classify(f"模型接口返回 403: {IP_BODY}") == "ip"
    word, why, fix = ah.KINDS["ip"]
    assert "IP" in word and "IP 限制清空" in fix and "代理" in fix
    assert ah.blocked_by_place(IP_BODY) and ah.blocked_by_place("User location is not supported")
    assert not ah.blocked_by_place('{"error":{"message":"model_not_allowed"}}')


def test_model_list_retries_through_the_other_route_when_the_ip_is_refused(monkeypatch):
    from yuandai import net, server
    monkeypatch.setattr(net.NET, "proxy", lambda: PROXY)
    monkeypatch.setattr(net.NET, "_pref", {})
    seen = []
    real = httpx.Client

    def client(**kw):
        via = kw.pop("proxy", None)
        kw.pop("transport", None)

        def handler(req):
            seen.append(via)
            return httpx.Response(403, text=IP_BODY) if via == PROXY else httpx.Response(200, json={"data": [{"id": "m1"}]})
        return real(transport=httpx.MockTransport(handler), **kw)
    monkeypatch.setattr(httpx, "Client", client)
    assert [m["id"] for m in server._list_models(TR, "sk-x")] == ["m1"]
    assert seen == [PROXY, None] and net.NET.route(TR) is None         # 代理被拒、直连可以：记住直连
    monkeypatch.setattr(net.NET, "_pref", {})
    seen.clear()

    def client2(**kw):
        via = kw.pop("proxy", None)
        kw.pop("transport", None)
        return real(transport=httpx.MockTransport(lambda req: seen.append(via) or httpx.Response(403, text=IP_BODY)), **kw)
    monkeypatch.setattr(httpx, "Client", client2)
    try:
        server._list_models(TR, "sk-x")
        raise AssertionError("应该报错")
    except RuntimeError as e:
        assert seen == [PROXY, None] and "都试过了" in str(e) and "IP 限制" in str(e)


def test_chat_switches_route_once_when_the_ip_is_refused(monkeypatch):
    from yuandai import net
    monkeypatch.setattr(net.NET, "proxy", lambda: "")                  # 没找到代理：只能直连
    monkeypatch.setattr(net.NET, "_pref", {})
    seen = []

    class C(OpenAICompatibleClient):
        def _make_http(self, via):
            self._via = via

            def handler(req):
                seen.append(via)
                return httpx.Response(403, text=IP_BODY) if via is None else httpx.Response(
                    200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
            return httpx.Client(base_url=self.settings.base_url, transport=httpx.MockTransport(handler))
    c = C(_settings(TR, "deepseek/deepseek-v4.1-flash"), retry_waits=(0,))
    try:
        c.chat([{"role": "user", "content": "hi"}])
        raise AssertionError("应该报错")
    except RuntimeError as e:
        assert "直连出去的" in str(e) and "要开着 Clash" in str(e) and seen == [None]
        assert ah.classify(str(e)) == "ip"
    monkeypatch.setattr(net.NET, "proxy", lambda: PROXY)              # 开了 Clash：自动走代理（这里假设第一次还是直连被拒）
    monkeypatch.setattr(net.NET, "_pref", {"api.tokenrouter.com": ("direct", time.time() + 60)})
    seen.clear()
    assert c.chat([{"role": "user", "content": "hi"}])["content"] == "好"
    assert seen == [None, PROXY] and net.NET.route(TR) == PROXY

"""花费与省钱（usage.py）：记账、估算、预算、本机模型让出显卡、云端边写边传要用量、工具多的外部服务按需打开。不联网。"""
from __future__ import annotations

import calendar
import json
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import routing, usage
from yuandai.agent import Agent
from yuandai.config import Settings, load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM, OpenAICompatibleClient
from yuandai.tools import LAZY_GROUP_MIN, Tool, ToolRegistry


@pytest.fixture(autouse=True)
def no_global_ledger():
    usage.set_ledger(None)
    yield
    usage.set_ledger(None)


def utc(y, mo, d, h):
    return float(calendar.timegm((y, mo, d, h, 0, 0)))


# ---------------------------------------------------------------- 读用量、估价
def test_read_usage_deepseek_and_openai_shapes():
    assert usage.read_usage({"prompt_tokens": 1000, "completion_tokens": 50, "prompt_cache_hit_tokens": 800,
                             "prompt_cache_miss_tokens": 200}) == {"in": 1000, "cached": 800, "out": 50}
    assert usage.read_usage({"prompt_tokens": 10, "completion_tokens": 2,
                             "prompt_tokens_details": {"cached_tokens": 4}}) == {"in": 10, "cached": 4, "out": 2}
    assert usage.read_usage(None) is None and usage.read_usage({"foo": 1}) is None


def test_prices_and_offpeak():
    flash = usage.price_of("deepseek-flash", False)
    pro = usage.price_of("deepseek-v4-pro", False)
    assert flash.inp == 0.30 and pro.out == 3.96
    assert usage.price_of("glm-4.7-flash", False).free
    assert usage.price_of("qwen/qwen3-coder:free", False).free
    assert usage.price_of("whatever", True).free and usage.price_of("whatever", True).source == "本机"
    unknown = usage.price_of("some-new-model", False)
    assert unknown.source == "未知" and not unknown.free
    mine = usage.price_of("some-new-model", False, usage.clean_prices({"some-new-model": {"in": 1, "out": 2}}))
    assert mine.source == "你填的" and mine.cached == 0.1

    u = {"in": 1_000_000, "cached": 800_000, "out": 100_000}
    peak = utc(2026, 11, 18, 2)            # 星期三 UTC 2 点 = 北京时间 10 点：高峰
    night = utc(2026, 11, 18, 14)          # 北京时间 22 点：半价
    assert usage.is_peak(peak) and not usage.is_peak(night) and not usage.is_peak(utc(2026, 11, 21, 2))  # 21 日是星期六
    full = 200_000 * 0.30 / 1e6 + 800_000 * 0.03 / 1e6 + 100_000 * 1.20 / 1e6
    assert usage.cost_of(u, flash, peak) == pytest.approx(full)
    assert usage.cost_of(u, flash, night) == pytest.approx(full / 2)
    assert usage.cost_of(u, unknown, peak) is None


def test_resolve_defaults_and_bad_values():
    c = usage.resolve(None)
    assert c["monthly_budget"] == 0 and c["local_yield"] is True and c["escalate"] == "think"
    assert "UnrealEditor.exe" in c["heavy_apps"]
    c = usage.resolve({"monthly_budget": "-3", "local_yield": "off", "escalate": "nope", "prices": {"x": {"in": "a"}}})
    assert c["monthly_budget"] == 0 and c["local_yield"] is False and c["escalate"] == "think" and c["prices"] == {}
    assert usage.resolve({"escalate": "stuck"})["escalate"] == "think"      # 以前的默认值按新默认算（不再换强模型做）


def test_settings_load_cost(tmp_path):
    local = tmp_path / "local.yaml"
    local.write_text("cost:\n  monthly_budget: 20\n  escalate: plan\n", encoding="utf-8")
    s = load_settings(tmp_path / "none.yaml", tmp_path / ".env", {}, local)
    assert s.cost["monthly_budget"] == 20 and s.cost["escalate"] == "plan"


# ---------------------------------------------------------------- 账本
def test_ledger_records_purpose_and_summarises(tmp_path):
    ledger = usage.UsageLedger(tmp_path / "usage")
    usage.set_ledger(ledger)
    u = {"prompt_tokens": 1000, "completion_tokens": 100, "prompt_cache_hit_tokens": 500}
    usage.as_purpose("过日子", lambda: usage.record("deepseek-flash", "https://api.deepseek.com/v1", False, u))
    usage.record("deepseek-flash", "https://api.deepseek.com/v1", False, u)             # 没标用途：其他
    usage.record("qwen3:14b", "http://127.0.0.1:11434/v1", True, u)
    usage.record("mystery", "https://x.ai/v1", False, u)
    usage.record("deepseek-flash", "https://api.deepseek.com/v1", False, None)          # 没报告用量
    rows = ledger.rows()
    assert [r["purpose"] for r in rows] == ["过日子", "其他", "其他", "其他", "其他"]
    assert rows[0]["host"] == "api.deepseek.com" and rows[0]["cached"] == 500
    assert rows[2]["cost"] == 0 and rows[3]["cost"] is None and rows[4]["unreported"]
    s = ledger.summary()
    assert s["month"]["calls"] == 5 and s["month"]["unpriced"] == 1 and s["month"]["unreported"] == 1
    assert s["month"]["in"] == 4000 and s["today"]["calls"] == 5
    assert s["by_model"][0]["model"] == "deepseek-flash"
    assert {p["purpose"] for p in s["by_purpose"]} == {"过日子", "其他"}
    assert ledger.month_cost() == pytest.approx(sum(r.get("cost") or 0 for r in rows))
    assert usage.current_purpose() == "其他"                        # as_purpose 做完会恢复


# ---------------------------------------------------------------- 守门
class Fake:
    def __init__(self, model, local=False, reply="好"):
        self.settings = Settings(model=model, base_url="http://127.0.0.1:1/v1" if local else "https://api.x.com/v1")
        self.local = local
        self.reply = reply
        self.calls = 0

    def chat(self, messages, tools=None):
        self.calls += 1
        return {"role": "assistant", "content": self.reply, "tool_calls": []}


def make_gate(tmp_path, spent=0.0, budget=0.0, running="", local_yield=True):
    ledger = usage.UsageLedger(tmp_path / "u")
    ledger.month_cost = lambda: spent
    heavy = usage.HeavyApps(lambda: ["UnrealEditor.exe"], runner=lambda: running)
    cost = usage.resolve({"monthly_budget": budget, "local_yield": local_yield})
    return usage.Gate(lambda: cost, ledger, heavy)


def test_gate_budget_levels(tmp_path):
    paid, free = Fake("deepseek-flash"), Fake("glm-4.7-flash")
    g = make_gate(tmp_path, spent=5, budget=0)
    assert g.check("background", paid) == ""                        # 没设预算：不管
    g = make_gate(tmp_path, spent=8.5, budget=10)
    assert g.check("main", paid) == "" and "后台的事只用免费" in g.check("background", paid)
    assert g.check("background", free) == ""
    g = make_gate(tmp_path, spent=10, budget=10)
    assert "用完了" in g.check("main", paid) and g.check("main", free) == ""


def test_gate_local_yields_gpu_to_unreal(tmp_path):
    local = Fake("qwen3:14b", local=True)
    assert "UnrealEditor.exe 开着" in make_gate(tmp_path, running='"UnrealEditor.exe","123"').check("main", local)
    assert make_gate(tmp_path, running='"explorer.exe"').check("main", local) == ""
    assert make_gate(tmp_path, running='"UnrealEditor.exe"', local_yield=False).check("main", local) == ""


def test_heavy_apps_checks_at_most_every_few_seconds():
    n = {"calls": 0}

    def runner():
        n["calls"] += 1
        return "UnrealEditor.exe"
    h = usage.HeavyApps(lambda: ["UnrealEditor.exe"], runner=runner, every=60)
    assert h.running() == "UnrealEditor.exe" and h.running() == "UnrealEditor.exe" and n["calls"] == 1


def test_routed_llm_skips_blocked_and_explains(tmp_path):
    local, spare = Fake("qwen3:14b", local=True, reply="本机"), Fake("glm-4.7-flash", reply="备用")
    gate = make_gate(tmp_path, running="UnrealEditor.exe")
    r = routing.RoutedLLM([("qwen3:14b", local), ("glm-4.7-flash", spare)], gate=gate)
    assert r.chat([{"role": "user", "content": "hi"}])["content"] == "备用"
    assert local.calls == 0 and "让给它" in r.take_notice()
    only = routing.RoutedLLM([("qwen3:14b", local)], gate=gate)
    with pytest.raises(usage.Blocked) as e:
        only.chat([{"role": "user", "content": "hi"}])
    assert "备用" in str(e.value) and "UnrealEditor.exe" in str(e.value)


def test_build_orders_spare(tmp_path):
    s = Settings(model="qwen3:14b", base_url="http://127.0.0.1:11434/v1")
    s.routes = {"spare": {"enabled": True, "model": "glm-4.7-flash", "base_url": "https://open.bigmodel.cn/api/paas/v4",
                          "api_key": "k"}}
    llms = routing.build(s, Fake("qwen3:14b", local=True), lambda st: Fake(st.model), gate=make_gate(tmp_path))
    assert [lab for lab, _ in llms["main"].chain] == ["qwen3:14b", "glm-4.7-flash"]
    assert [lab for lab, _ in llms["background"].chain] == ["glm-4.7-flash", "qwen3:14b"]
    assert llms["strong"] is None


# ---------------------------------------------------------------- 云端边写边传：要用量
def _sse(chunks):
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def test_stream_asks_for_usage_and_records(tmp_path):
    ledger = usage.UsageLedger(tmp_path / "usage")
    usage.set_ledger(ledger)
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return _sse([{"choices": [{"delta": {"content": "你好"}}]},
                     {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 5,
                                               "prompt_cache_hit_tokens": 60}}])
    c = OpenAICompatibleClient(Settings(base_url="https://api.deepseek.com/v1", model="deepseek-flash"),
                               transport=httpx.MockTransport(handler))
    out = usage.as_purpose("聊天", lambda: c.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None))
    assert out["content"] == "你好" and "_usage" not in out
    assert seen[0]["stream_options"] == {"include_usage": True}
    row = ledger.rows()[0]
    assert row["purpose"] == "聊天" and row["in"] == 100 and row["cached"] == 60 and row["cost"] > 0
    assert c.usage["prompt_tokens"] == 100


def test_stream_options_dropped_when_rejected():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        if "stream_options" in body:
            return httpx.Response(400, json={"error": "unknown field stream_options"})
        return _sse([{"choices": [{"delta": {"content": "好"}}]}])
    c = OpenAICompatibleClient(Settings(base_url="https://api.other.com/v1", model="m"),
                               transport=httpx.MockTransport(handler))
    assert c.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None)["content"] == "好"
    assert c.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None)["content"] == "好"
    assert ["stream_options" in b for b in seen] == [True, False, False]   # 被拒一次以后不再带
    assert all(b.get("stream") for b in seen)


def test_local_stream_has_no_stream_options():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return _sse([{"choices": [{"delta": {"content": "好"}}]}])
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:11434/v1", model="m"),
                               transport=httpx.MockTransport(handler))
    c.chat([{"role": "user", "content": "hi"}], on_text=lambda t: None)
    assert "stream_options" not in seen[0]


# ---------------------------------------------------------------- 工具多的外部服务：要用时再打开
def _unreal_tools(n=LAZY_GROUP_MIN + 2):
    return [Tool(name=f"unreal__t{i}", description=f"[MCP 服务 unreal] 工具 {i}", parameters={"type": "object"},
                 fn=lambda i=i: f"做了 {i}", group="unreal") for i in range(n)]


def test_lazy_groups_hidden_until_opened(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    reg = ToolRegistry(s)
    reg.add_provider(_unreal_tools)
    reg.add_provider(lambda: [Tool(name="small__a", description="小服务", parameters={"type": "object"},
                                   fn=lambda: "a", group="small")])
    names = lambda lazy: [t["function"]["name"] for t in reg.schemas(lazy=lazy)]   # noqa: E731
    assert "unreal__t0" in names(False) and "open_tools" not in names(False)        # 不按需：全部都在
    assert "unreal__t0" not in names(True) and "small__a" in names(True) and "open_tools" in names(True)
    assert "unreal：t0、t1" in reg.lazy_prompt()
    assert reg.call("open_tools", {"name": "nope"}).startswith("错误")
    assert "已打开 unreal" in reg.call("open_tools", {"name": "unreal"})
    assert "unreal__t0" in names(True)
    reg.opened = set()
    reg.reopen_from([{"role": "assistant", "tool_calls": [{"id": "1", "type": "function",
                                                           "function": {"name": "unreal__t3", "arguments": "{}"}}]}])
    assert reg.opened == {"unreal"}


def test_agent_opens_group_within_task_and_resets(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    llm = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [{"id": "o", "name": "open_tools", "arguments": {"name": "unreal"}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "u", "name": "unreal__t1", "arguments": {}}]},
        {"role": "assistant", "content": "做好了", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'},
        {"role": "assistant", "content": "在呢", "tool_calls": []},
    ])
    seen_tools = []
    real_chat = llm.chat

    def spy(messages, tools=None, **kw):
        seen_tools.append([t["function"]["name"] for t in tools or []])
        return real_chat(messages, tools, **kw)
    llm.chat = spy
    agent = Agent(s, llm, ToolRegistry(s), FileMemoryService(s.memory_file))
    agent.progress = lambda _l: None
    agent.tools.add_provider(_unreal_tools)
    assert "外部服务的工具" in agent.system_prompt()
    r = agent.chat("在 UE 里做点事")
    assert r.ok and r.answer == "做好了"
    assert "unreal__t1" not in seen_tools[0] and "unreal__t1" in seen_tools[1]
    agent.chat("在吗")
    assert "unreal__t1" not in seen_tools[-1]                        # 下一件事又收起来了


def test_system_prompt_puts_changing_parts_last(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    agent = Agent(s, MockLLM([]), ToolRegistry(s), FileMemoryService(s.memory_file))
    agent.world_prompt = lambda: "## 她此刻\n在窗边"
    agent.tools.add_provider(_unreal_tools)
    text = agent.system_prompt(voice=True)
    assert text.index("外部服务的工具") < text.index("她此刻")


def test_purpose_of_agent_calls(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    agent = Agent(s, MockLLM([]), ToolRegistry(s), FileMemoryService(s.memory_file))
    tc = lambda n: {"role": "assistant", "tool_calls": [{"function": {"name": n}}]}   # noqa: E731
    assert agent._purpose([{"role": "user", "content": "hi"}]) == "聊天"
    assert agent._purpose([tc("read_file")]) == "任务"
    assert agent._purpose([tc("read_file"), tc("ue_python")]) == "UE 里干活"
    assert agent._purpose([tc("unrealmcp__spawn_actor")]) == "UE 里干活"
    assert agent._purpose([tc("remember")]) == "聊天"                  # 只是记东西


def test_month_file_naming(tmp_path):
    ledger = usage.UsageLedger(tmp_path)
    at = time.mktime((2026, 3, 5, 12, 0, 0, 0, 0, -1))
    ledger.record("deepseek-flash", "https://api.deepseek.com/v1", False, {"prompt_tokens": 1, "completion_tokens": 1},
                  at=at)
    assert (tmp_path / "2026-03.jsonl").exists() and ledger.rows("2026-03")


# ---------------------------------------------------------------- 设置页 → 花费
def test_usage_api(tmp_path):
    from fastapi.testclient import TestClient

    from yuandai.server import AppState, create_app
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "local.yaml", environ={})
    c = TestClient(create_app(st), base_url="http://127.0.0.1:8765")
    assert usage.get_ledger() is st.ledger
    usage.as_purpose("过日子", lambda: usage.record("deepseek-flash", "https://api.deepseek.com/v1", False,
                                                  {"prompt_tokens": 200000, "completion_tokens": 100}))
    info = c.get("/api/usage").json()
    assert info["month"]["calls"] == 1 and info["by_purpose"][0]["purpose"] == "过日子"
    assert info["budget"]["level"] == "none" and info["settings"]["escalate"] == "think"
    assert any(p["model"] == "deepseek-flash" and p["source"] == "默认" for p in info["prices"])
    r = c.post("/api/usage/settings", json={"monthly_budget": 0.01, "local_yield": False, "escalate": "plan",
                                            "prices": {"my-model": {"in": 1, "out": 3}}}).json()
    assert r["ok"] and r["usage"]["budget"]["level"] == "over"
    assert st.settings.cost["escalate"] == "plan" and st.settings.cost["prices"]["my-model"]["out"] == 3
    assert st.settings.cost["local_yield"] is False
    # 预算用完：后台的事用的日常模型（付费）被挡下
    blocked = st.gate.check("background", st.agent.llm.chain[0][1])
    assert "用完了" in blocked
    assert c.post("/api/usage/settings", json={"escalate": "x"}).status_code == 400
    # 备用模型可以保存
    r = c.post("/api/routing", json={"spare": {"provider": "zhipu", "model": "glm-4.7-flash", "api_key": "k"}}).json()
    assert r["routing"]["roles"]["spare"]["enabled"] is True
    assert [lab for lab, _ in st.background_llm().chain] == ["glm-4.7-flash", "deepseek-flash"]
    st.ledger = None

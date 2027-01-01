"""远黛自己的模型路由，第一阶段（docs/PLAN_ROUTER.md 第 0、9 条；yuandai/router/）：
认清每次真正是哪个模型答的、每个模型多强、这件事难不难要不要紧；弱的往后放，要紧 / 复杂的换更强的。不联网。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import api_health as ah
from yuandai import routing
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM, OpenAICompatibleClient, Pacer, served_by
from yuandai.router import grade as rg
from yuandai.router import pick, rank
from yuandai.routing import RoutedLLM
from yuandai.tools import ToolRegistry

MAGPIE = "http://127.0.0.1:3425/v1"
ZP = "https://open.bigmodel.cn/api/paas/v4"
DS = "https://api.deepseek.com/v1"


@pytest.fixture
def health(tmp_path):
    h = ah.Health(tmp_path / "api_health.json")
    ah.set_health(h)
    yield h
    ah.set_health(None)


def named(llm, model, base_url=MAGPIE):
    llm.settings = SimpleNamespace(model=model, base_url=base_url, api_key="")
    return llm


def used(h, base_url, model, n=10, ok=True, served="", now=None):
    now = time.time() if now is None else now
    for i in range(n):
        h.record(base_url, model, ok, "" if ok else "模型接口返回 500: busy", 900, 1000, True,
                 now=now - (n - i), served=served)


# ---------------------------------------------------------------- 第 0 条：认清真实模型

def test_magpie_header_names_the_real_model_and_first_token_time():
    r = served_by({"x-magpie-model": "deepseek/deepseek-v4-pro", "x-magpie-provider": "deepseek-main"},
                  "group/smart-split", "group/smart-split", t0=100.0, first=101.25)
    assert r == {"served": "deepseek/deepseek-v4-pro", "provider": "deepseek-main", "ttft_ms": 1250}
    # 不是 magpie：看回答里的 model 字段；和问的一样就什么都不记
    assert served_by({}, "glm-5.3-flash-0412", "glm-5.3-flash") == {"served": "glm-5.3-flash-0412"}
    assert served_by({}, "glm-5.3-flash", "GLM-5.3-Flash") == {}


def test_streamed_reply_from_magpie_is_recorded_with_who_answered(health):
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in (
        {"model": "group/smart-split", "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]},
        {"choices": [{"index": 0, "delta": {"content": "在呢"}}]})) + "data: [DONE]\n\n"

    def handler(req):
        return httpx.Response(200, content=body.encode(), headers={
            "content-type": "text/event-stream", "X-Magpie-Model": "zhipu/glm-5.3-flash", "X-Magpie-Provider": "zp"})

    c = OpenAICompatibleClient(Settings(base_url=MAGPIE, model="group/smart-split"),
                               transport=httpx.MockTransport(handler), pacer=Pacer())
    resp = c.chat([{"role": "user", "content": "在吗"}], on_text=lambda _t: None)
    assert resp["content"] == "在呢"
    assert resp["_route"]["served"] == "zhipu/glm-5.3-flash" and resp["_route"]["provider"] == "zp"
    assert resp["_route"]["ttft_ms"] >= 0
    rec = health.data[ah.key_of(MAGPIE, "group/smart-split")]
    assert rec["served"]["zhipu/glm-5.3-flash"]["n"] == 1 and rec["log"][-1]["by"] == "zhipu/glm-5.3-flash"
    # 体检页里看得到：这一组最近实际是谁在答、第一个字多久、几档
    m = next(x for x in health.summary()["models"] if x["model"] == "group/smart-split")
    assert m["served"] == [{"model": "zhipu/glm-5.3-flash", "n": 1}] and m["tier"] in ("strong", "mid", "weak")


def test_each_step_records_the_real_model_and_grade(tmp_path):
    settings = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    main = MockLLM([{"role": "assistant", "content": "在呢", "tool_calls": [],
                     "_route": {"served": "zhipu/glm-5.3-flash", "provider": "zp", "ttft_ms": 420}}])
    agent = Agent(settings, main, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    r = agent.chat("在吗")
    ev = next(e for e in agent.tasks.events(r.task_id) if e["type"] == "model.responded")["data"]
    assert ev["served"] == "zhipu/glm-5.3-flash" and ev["provider"] == "zp" and ev["ttft_ms"] == 420
    assert ev["ok"] is True and ev["grade"] == "easy"
    assert "_route" not in json.dumps(agent.tasks.meta(r.task_id), ensure_ascii=False)   # 不带进对话


# ---------------------------------------------------------------- 第 9 条：能力分

def test_prior_reads_size_and_tier_words_not_vendor_names():
    assert rank.tier(None, "deepseek-v4-pro") == rank.STRONG
    assert rank.tier(None, "claude-opus-5") == rank.STRONG
    assert rank.tier(None, "glm-5.3-flash") == rank.MID
    assert rank.tier(None, "qwen4-35b-a3b") == rank.MID            # MoE：不按 3B 算
    assert rank.tier(None, "qwen3-4b") == rank.WEAK
    assert rank.tier(None, "allam-2-7b") == rank.WEAK
    assert rank.tier(None, "gemini-3-flash-lite") == rank.WEAK


def test_measured_record_moves_the_score(health):
    used(health, ZP, "glm-5.3-flash", 20)
    good = rank.score(health.data[ah.key_of(ZP, "glm-5.3-flash")], "glm-5.3-flash")
    used(health, DS, "deepseek-v4-pro", 20, ok=False)
    assert rank.tier(health.data[ah.key_of(DS, "deepseek-v4-pro")], "deepseek-v4-pro") == rank.WEAK   # 老失败：往后放
    for _ in range(4):
        health.judge(ZP, "glm-5.3-flash", False)                   # 检查员说做得不对
    assert rank.score(health.data[ah.key_of(ZP, "glm-5.3-flash")], "glm-5.3-flash") < good


def test_a_group_is_as_strong_as_the_models_it_really_sends(health):
    used(health, MAGPIE, "group/a", 10, served="deepseek/deepseek-v4-pro")
    used(health, MAGPIE, "group/b", 10, served="groq/qwen3-4b")
    a = rank.score(health.data[ah.key_of(MAGPIE, "group/a")], "group/a")
    b = rank.score(health.data[ah.key_of(MAGPIE, "group/b")], "group/b")
    assert a > 0.65 > 0.4 > b


# ---------------------------------------------------------------- 难不难、要不要紧

@pytest.mark.parametrize("text,want", [
    ("给张总发封邮件说一下进度", rg.IMPORTANT), ("把下载里的旧安装包都删掉", rg.IMPORTANT),
    ("帮我付一下这个月的房租", rg.IMPORTANT), ("帮我把这个 bug 修一下", rg.HARD),
    ("写一份关于新能源车的调研报告", rg.HARD), ("你好呀", rg.EASY), ("晚安~", rg.EASY), ("嗯嗯", rg.EASY),
    ("今天天气怎么样", rg.NORMAL), ("你觉得这部电影怎么样？", rg.NORMAL), ("为什么会这样呢", rg.NORMAL),
])
def test_grade(text, want):
    assert rg.grade(text)[0] == want


# ---------------------------------------------------------------- 弱的往后放

def test_weak_models_go_to_the_back_but_his_first_choice_stays_first(health):
    calls = []

    class Fake:
        def __init__(self, name, fail=False):
            self.name, self.fail = name, fail
            self.settings = SimpleNamespace(model=name, base_url=ZP, api_key="")

        def chat(self, messages, tools=None):
            calls.append(self.name)
            if self.fail:
                raise RuntimeError("模型接口返回 500: busy")
            return {"role": "assistant", "content": self.name, "tool_calls": []}

    llm = RoutedLLM([("glm-5.3-flash", Fake("glm-5.3-flash", fail=True)), ("qwen3-4b", Fake("qwen3-4b")),
                     ("deepseek-v4-flash", Fake("deepseek-v4-flash"))])
    resp = llm.chat([{"role": "user", "content": "在吗"}])
    assert calls == ["glm-5.3-flash", "deepseek-v4-flash"] and resp["content"] == "deepseek-v4-flash"
    assert resp["_route"]["used"] == "deepseek-v4-flash" and resp["_route"]["model"] == "deepseek-v4-flash"


def test_busy_provider_is_skipped_and_falls_back_without_calling_it():
    calls = []

    class Fake:
        def __init__(self, name):
            self.name = name
            self.settings = SimpleNamespace(model=name, base_url=f"http://{name}", api_key="")

        def chat(self, messages, tools=None):
            calls.append(self.name)
            return {"role": "assistant", "content": self.name, "tool_calls": []}

    class Gate:
        def check(self, kind, client):
            return "provider busy" if client.name == "busy" else ""

    llm = RoutedLLM([("busy", Fake("busy")), ("ready", Fake("ready"))], gate=Gate())
    resp = llm.chat([{"role": "user", "content": "在吗"}])

    assert calls == ["ready"]
    assert resp["content"] == "ready" and resp["_route"]["used"] == "ready"


def test_fallback_counts_one_model_step_and_failure_recovery_keeps_counters(tmp_path):
    class Fake:
        def __init__(self, name, fail=False):
            self.name, self.fail, self.calls = name, fail, 0
            self.settings = SimpleNamespace(model=name, base_url=f"http://{name}", api_key="")

        def chat(self, messages, tools=None):
            self.calls += 1
            if self.fail:
                raise RuntimeError(f"{self.name} unavailable")
            return {"role": "assistant", "content": self.name, "tool_calls": []}

    first, fallback = Fake("first", fail=True), Fake("fallback", fail=True)
    llm = RoutedLLM([("first", first), ("fallback", fallback)])
    agent = _agent(tmp_path, llm)

    failed = agent.chat("第一次")
    assert not failed.ok and failed.status == "failed" and failed.model_calls == 0
    failed_meta = agent.tasks.meta(failed.task_id)
    assert failed_meta["status"] == "failed" and failed_meta["model_calls"] == 0
    failed_events = agent.tasks.events(failed.task_id)
    assert [e for e in failed_events if e["type"] == "model.failed"]
    assert [e for e in failed_events if e["type"] == "task.failed"]
    assert not [e for e in agent.tasks.events(failed.task_id) if e["type"] == "model.responded"]
    assert llm.used == "" and llm.switched == ""

    fallback.fail = False
    recovered = agent.chat("第二次")
    assert recovered.ok and recovered.status == "completed" and recovered.answer == "fallback"
    assert recovered.model_calls == 1
    recovered_meta = agent.tasks.meta(recovered.task_id)
    assert recovered_meta["status"] == "completed" and recovered_meta["model_calls"] == 1
    fallback_events = [e for e in agent.tasks.events(recovered.task_id) if e["type"] == "model.fallback"]
    assert len(fallback_events) == 1 and fallback_events[0]["data"]["model"] == "fallback"
    responded = [e for e in agent.tasks.events(recovered.task_id) if e["type"] == "model.responded"]
    assert len(responded) == 1 and responded[0]["data"]["model"] == "fallback"
    assert responded[0]["data"]["tries"] == 2


def test_route_outcome_state_is_cleared_before_a_new_failed_request():
    class Fake:
        def __init__(self, name, fail=False):
            self.name, self.fail = name, fail
            self.settings = SimpleNamespace(model=name, base_url=f"http://{name}", api_key="")

        def chat(self, messages, tools=None):
            if self.fail:
                raise RuntimeError(f"{self.name} down")
            return {"role": "assistant", "content": self.name, "tool_calls": []}

    first, second = Fake("first", fail=True), Fake("second")
    llm = RoutedLLM([("first", first), ("second", second)])
    assert llm.chat([])["content"] == "second"
    assert llm.used == "second" and llm.switched

    second.fail = True
    with pytest.raises(RuntimeError, match="first down"):
        llm.chat([])
    assert llm.used == "" and llm.switched == "" and llm.notice == ""


# ---------------------------------------------------------------- 要紧 / 复杂的换更强的

def _agent(tmp_path, main, strong=None):
    settings = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    agent = Agent(settings, main, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.strong_llm, agent.verify_llm = strong, None
    agent.progress = lambda _l: None
    return agent


def test_important_work_goes_to_the_stronger_model_and_says_so(tmp_path, health):
    main = named(MockLLM([{"role": "assistant", "content": "好", "tool_calls": []}] * 2), "glm-5.3-flash", ZP)
    strong = named(MockLLM([{"role": "assistant", "content": "邮件草稿写好了，你看一下再发", "tool_calls": []}]),
                   "deepseek-v4-pro", DS)
    agent = _agent(tmp_path, main, strong)
    steps = []
    r = agent.chat("给张总发封邮件说一下进度", on_step=steps.append)
    assert r.ok and len(strong.calls) == 1 and main.calls == []
    # 12-06 他选了本机模型、回答却是云端的，不知道为什么：换了要在这一句下面说一声
    notes = [s.data["text"] for s in steps if s.kind == "model"]
    assert len(notes) == 1 and "deepseek-v4-pro" in notes[0] and "要紧" in notes[0]
    esc = next(e for e in agent.tasks.events(r.task_id) if e["type"] == "model.escalated")["data"]
    assert esc["grade"] == "important" and esc["model"] == "deepseek-v4-pro"
    # 简单的话：照旧日常模型
    assert agent.chat("你好呀").ok and len(main.calls) == 1 and len(strong.calls) == 1


def test_he_can_turn_off_switching_to_a_stronger_model(tmp_path, health):
    """12-06 他：“要不要换我觉得应该可以自己选择才对”。关了：复杂、要紧的事也一直用他选的模型，不换也不提。"""
    from yuandai import config as cfg
    main = named(MockLLM([{"role": "assistant", "content": "草稿写好了", "tool_calls": []}]), "yuandai-brain")
    strong = named(MockLLM([]), "deepseek-v4-pro", DS)
    agent = _agent(tmp_path, main, strong)
    agent.settings.auto_stronger = False
    steps = []
    r = agent.chat("给张总发封邮件说一下进度", on_step=steps.append)
    assert r.ok and strong.calls == [] and len(main.calls) == 1
    assert not [s for s in steps if s.kind == "model"]
    assert not [e for e in agent.tasks.events(r.task_id) if e["type"] == "model.escalated"]
    assert agent._grade == rg.IMPORTANT                                  # 难度照样记下来
    # 存在网页保存的设置里（会同步到他的账号），默认开着
    assert Settings().auto_stronger is True
    local = tmp_path / "settings.local.yaml"
    cfg.write_local_settings({"auto_stronger": False}, local)
    assert cfg.load_settings(local_path=local, env_path=tmp_path / ".env", environ={}).auto_stronger is False


def test_no_switch_when_the_strong_model_is_not_actually_stronger(tmp_path, health):
    # 回答别写“改好了”：一个工具都没用就这么说，会被“话要有凭证”（honesty.unbacked）多问一次
    main = named(MockLLM([{"role": "assistant", "content": "先说说 bug 是怎么出现的？", "tool_calls": []}]), "deepseek-v4-pro", DS)
    other = named(MockLLM([]), "glm-5.3-flash", ZP)
    agent = _agent(tmp_path, main, other)
    assert agent.chat("帮我把这个 bug 修一下").ok and other.calls == [] and len(main.calls) == 1


def test_without_a_strong_model_she_picks_a_proven_free_one_he_used(tmp_path, health):
    """他没设复杂任务的模型（12-05 他的设置就是这样：只有 magpie 一组）：从“最近用过”里挑免费、在她这里稳、比日常强的。"""
    used(health, MAGPIE, "group/smart-coding-split", 10, served="groq/qwen3-4b")
    used(health, MAGPIE, "group/smart-split", 10, served="deepseek/deepseek-v4-pro")
    used(health, DS, "deepseek-v4-pro", 10)                                 # 更强，但收费：不自动用
    daily = named(MockLLM([]), "group/smart-coding-split")
    better = named(MockLLM([{"role": "assistant", "content": "查到原因了", "tool_calls": []}]), "group/smart-split")
    paid = named(MockLLM([]), "deepseek-v4-pro", DS)
    main = RoutedLLM([("group/smart-coding-split", daily)])
    main.candidates = lambda: [("deepseek-v4-pro", paid), ("group/smart-split", better)]
    agent = _agent(tmp_path, main)
    r = agent.chat("帮我把这个 bug 修一下")
    assert r.ok and r.answer == "查到原因了" and len(better.calls) == 1 and daily.calls == [] and paid.calls == []
    # 挑中的那个出错：回到日常模型，不会答不上
    better.chat = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("模型接口返回 500: busy"))
    daily.script.append({"role": "assistant", "content": "日常模型接上了", "tool_calls": []})
    assert agent.chat("帮我把这个 bug 再查一下").answer == "日常模型接上了"


def test_unproven_or_weak_candidates_are_never_picked(health):
    main = named(MockLLM([]), "glm-5.3-flash", ZP)
    used(health, ZP, "glm-5.3-flash", 10)
    fresh = named(MockLLM([]), "group/new", MAGPIE)                          # 没用过：不知道稳不稳
    assert pick.stronger(main, [("group/new", fresh)], health) is None
    used(health, MAGPIE, "group/weak", 10, served="groq/qwen3-4b")
    assert pick.stronger(main, [("group/weak", named(MockLLM([]), "group/weak"))], health) is None


def test_settings_recent_models_become_candidates():
    local = {"model": {"base_url": MAGPIE, "model": "group/smart-coding-split"},
             "recent": [{"provider": "magpie", "base_url": MAGPIE, "model": "group/smart-coding-split"},
                        {"provider": "magpie", "base_url": MAGPIE, "model": "group/smart-split"},
                        {"provider": "deepseek", "base_url": DS, "model": "deepseek-v4-pro"}]}
    out = routing.resolve(local, {})["candidates"]
    assert [c["model"] for c in out] == ["group/smart-split"]                # 同日常的不要；没 Key 的不要
    out = routing.resolve(local, {"DEEPSEEK_API_KEY": "sk-1"})["candidates"]
    assert [c["model"] for c in out] == ["group/smart-split", "deepseek-v4-pro"]


def test_resume_note_is_not_graded_as_his_words(tmp_path, health):
    """点“继续”时最后一句是程序写的进度说明（常有“git 项目”）：按任务开头他说的那句判（12-06 “你做吧”被换成了云端）。"""
    from yuandai.agent import RESUME_MARK
    main = named(MockLLM([]), "glm-5.3-flash", ZP)
    strong = named(MockLLM([]), "deepseek-v4-pro", DS)
    agent = _agent(tmp_path, main, strong)
    events = []
    run = SimpleNamespace(meta={"goal": "你做吧"}, event=lambda t, **d: events.append(t), update=lambda **k: None)
    agent._escalated = False
    agent._route_by_grade(run, [{"role": "user", "content": RESUME_MARK + "用户让你接着做。进度：用 workbench_finish 合并回他的 git 项目"}])
    assert not agent._escalated and events == []
    agent._route_by_grade(run, [{"role": "user", "content": "帮我做个项目"}])
    assert agent._escalated and events == ["model.escalated"]

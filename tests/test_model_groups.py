"""模型组与悄悄换（12-07 路由第 2–4 次，router/）：路由方式、粘住、首字守护、写到一半接着写、自动成组、路由记录、
组的接口和界面。不联网。"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import api_health, routing
from yuandai.models import MockLLM
from yuandai.router import groups as G
from yuandai.router import guard, order, resume
from yuandai.router.log import RouteLog, get_log, set_log
from yuandai.routing import RoutedLLM
from yuandai.server import AppState, create_app

CLOUD = "https://api.example.com/v1"
OTHER = "https://other.example.com/v1"


class Fake:
    """假的云端模型：settings 里有地址和模型名（api_health 认它）。"""

    def __init__(self, model, base=CLOUD, text=None, fail=None, wait=0.0, local=None):
        self.settings = SimpleNamespace(model=model, base_url=base, api_key="k")
        self.text = text if text is not None else f"{model} 答的"
        self.fail, self.wait, self.calls = fail, wait, 0
        if local is not None:
            self.local = local

    def chat(self, messages, tools=None, on_text=None):
        self.calls += 1
        if self.wait:
            time.sleep(self.wait)
        if self.fail:
            raise RuntimeError(self.fail)
        if on_text:
            on_text(self.text)
        return {"role": "assistant", "content": self.text, "tool_calls": []}


class Cut(Exception):
    def __init__(self, text):
        super().__init__("Connection reset by peer (WinError 10054)")
        self.partial = {"text": text, "calls": False}


class Breaks(Fake):
    """写到一半断了：先写出 head，再抛带 partial 的错误。"""

    def __init__(self, model, head, **kw):
        super().__init__(model, **kw)
        self.head = head

    def chat(self, messages, tools=None, on_text=None):
        self.calls += 1
        if on_text:
            on_text(self.head)
        raise Cut(self.head)


@pytest.fixture
def health(tmp_path):
    h = api_health.Health(tmp_path / "api_health.json")
    api_health.set_health(h)
    yield h
    api_health.set_health(None)


@pytest.fixture
def log(tmp_path):
    lg = RouteLog(tmp_path / "routing_log.json")
    set_log(lg)
    yield lg
    set_log(None)


def fast(h, model, ttft_ms, tps=40.0, base=CLOUD, n=4):
    for _ in range(n):
        h.record(base, model, True, ms=ttft_ms + 2000, chars=1000, ttft=ttft_ms, tps=tps)


# ---------------------------------------------------------------- 路由方式
def test_round_robin_takes_turns():
    a = order.Arranger(order.ROUND)
    ms = [("a", Fake("a")), ("b", Fake("b")), ("c", Fake("c"))]
    firsts = [a.arrange(ms)[0][0][0] for _ in range(4)]
    assert firsts == ["a", "b", "c", "a"]


def test_weighted_follows_the_ratio():
    a = order.Arranger(order.WEIGHT, {"a": 3, "b": 1})
    ms = [("a", Fake("a")), ("b", Fake("b"))]
    firsts = [a.arrange(ms)[0][0][0] for _ in range(8)]
    assert firsts.count("a") == 6 and firsts.count("b") == 2


def test_fastest_uses_measured_first_token_and_tries_unknown_sometimes(health):
    fast(health, "slow", 9000)
    fast(health, "quick", 1200)
    ms = [("slow", Fake("slow")), ("quick", Fake("quick")), ("new", Fake("new"))]
    a = order.Arranger(order.FAST)
    got = [a.arrange(ms, health)[0][0][0] for _ in range(order.EXPLORE_EVERY)]
    assert got[0] == "quick" and got[-1] == "new"            # 每 5 次拿 1 次试没测过的
    assert got.count("quick") == order.EXPLORE_EVERY - 1


def test_cheapest_puts_free_first():
    a = order.Arranger(order.CHEAP)
    paid = Fake("deepseek-v4-pro", base="https://api.deepseek.com/v1")
    free = Fake("glm-4.7-flash", base="https://open.bigmodel.cn/api/paas/v4")
    out, why = a.arrange([("paid", paid), ("free", free)])
    assert out[0][0] == "free" and why == "免费"


# ---------------------------------------------------------------- 粘住同一个
def test_a_conversation_sticks_to_the_model_that_answered(health):
    a, b = Fake("a"), Fake("b")
    llm = RoutedLLM([("a", a), ("b", b)], group={"name": "轮流", "mode": order.ROUND, "size": 2})
    order.with_scope("chat-1", lambda: llm.chat([]))
    order.with_scope("chat-1", lambda: llm.chat([]))
    assert (a.calls, b.calls) == (2, 0)                      # 轮流也不在一段对话中途换（缓存还热）
    order.with_scope("chat-2", lambda: llm.chat([]))
    assert b.calls == 1                                      # 另一段对话轮到下一个


def test_warm_expires():
    w = order.Warm(ttl=300)
    w.note("s", ("x", "m"), now=1000)
    assert w.get("s", now=1200) == ("x", "m") and w.get("s", now=1400) is None


# ---------------------------------------------------------------- 首字守护
def test_first_token_guard_switches_quietly(health, log, monkeypatch):
    monkeypatch.setattr(guard, "UNKNOWN_WAIT", 0.3)
    slow, ok = Fake("slow", wait=2.0), Fake("ok")
    llm = RoutedLLM([("slow", slow), ("ok", ok)])
    seen = []
    resp = llm.chat([], on_text=seen.append)
    assert resp["content"] == "ok 答的" and seen == ["ok 答的"]
    assert resp["_route"]["late"] == 1 and resp["_route"]["tries"] == 2
    assert llm.take_notice() == "" and "首字等了" in llm.take_switched()
    assert health.skip_reason(CLOUD, "slow")                 # 慢的歇一会儿
    time.sleep(2.0)
    assert seen == ["ok 答的"]                               # 被放弃的那个后来写的字不会出现
    row = log.recent()[0]
    assert row["used"] == "ok" and len(row["tried"]) == 2


def test_local_models_are_not_guarded(health, monkeypatch):
    monkeypatch.setattr(guard, "UNKNOWN_WAIT", 0.2)
    local = Fake("yuandai-brain", base="http://127.0.0.1:8080/v1", wait=0.6)
    llm = RoutedLLM([("brain", local), ("ok", Fake("ok"))])
    assert llm.chat([], on_text=lambda t: None)["content"] == "yuandai-brain 答的"


def test_guard_waits_once_text_has_started(monkeypatch):
    monkeypatch.setattr(guard, "UNKNOWN_WAIT", 0.2)

    class Talks(Fake):
        def chat(self, messages, tools=None, on_text=None):
            on_text("先说一句，")
            time.sleep(0.6)
            on_text("再说一句。")
            return {"role": "assistant", "content": "先说一句，再说一句。", "tool_calls": []}
    llm = RoutedLLM([("talks", Talks("talks")), ("ok", Fake("ok"))])
    seen = []
    assert llm.chat([], on_text=seen.append)["content"] == "先说一句，再说一句。"
    assert seen == ["先说一句，", "再说一句。"]


def test_limit_follows_measured_speed(health):
    fast(health, "m", 2000)
    lim = guard.limit_for(Fake("m"), health)
    assert lim == (guard.MIN_WAIT, 2.0)
    fast(health, "slowpoke", 20000)
    assert guard.limit_for(Fake("slowpoke"), health)[0] == 60.0
    assert guard.limit_for(Fake("new"), health)[0] == guard.UNKNOWN_WAIT


# ---------------------------------------------------------------- 写到一半接着写
def test_broken_reply_is_continued_by_the_next_model(health, log):
    head = "第一段已经写出来了，内容挺长的，"
    broken = Breaks("a", head)
    nxt = Fake("b", text=head + "后面接着写完。")             # 模型常从头重来：重复的部分去掉
    llm = RoutedLLM([("a", broken), ("b", nxt)])
    seen = []
    resp = llm.chat([{"role": "user", "content": "写点东西"}], on_text=seen.append)
    assert resp["content"] == head + "后面接着写完。"
    assert "".join(seen) == head + "后面接着写完。"          # 屏幕上没有重复
    assert broken.calls == 2                                  # 云端的先让它自己接着写一次
    assert resp["_route"]["continued"] is True
    assert log.recent()[0].get("continued") is True


def test_short_or_tool_partials_are_not_continued():
    assert not resume.can_resume({"text": "好的", "calls": False})
    assert not resume.can_resume({"text": "我来查一下这个文件里面写了什么内容", "calls": True})
    assert resume.join("前面写到这里了，", "这里了，后面") == "前面写到这里了，后面"


def test_joiner_drops_a_restart():
    out = []
    j = resume.Joiner("原来的开头。", out.append)
    for piece in ("原来", "的开头。", "接着写"):
        j.feed(piece)
    j.end()
    assert "".join(out) == "接着写"


# ---------------------------------------------------------------- 自动成组、模板
def test_twins_find_the_same_model_elsewhere(tmp_path):
    cat = G.Catalog(tmp_path / "cat.json")
    cat.put(OTHER, [{"id": "deepseek/deepseek-v4.1-flash:free"}, {"id": "group/smart"}])
    made = []
    tw = G.Twins(lambda: [("other", "别家", OTHER, "k2")], cat,
                 lambda b, m, k: made.append((b, m)) or Fake(m, base=b))
    got = tw.of(Fake("deepseek-v4.1-flash"))
    assert [lb for lb, _ in got] == ["deepseek/deepseek-v4.1-flash:free · 别家"]
    assert G.Catalog(tmp_path / "cat.json").ids(OTHER)       # 存下来了
    assert tw.find(OTHER, "group/smart") == []               # 网关的“组模型”不算


def test_clean_drops_bad_entries():
    out = G.clean([{"name": "x", "mode": "nope", "members": [{"provider": "p", "model": "m", "weight": 5},
                                                             {"provider": "p", "model": "m"}, {"model": "y"}]}, 3])
    assert out[0]["mode"] == order.ORDER and out[0]["members"] == [{"provider": "p", "model": "m", "weight": 5}]


def test_route_log_keeps_fifty(tmp_path):
    lg = RouteLog(tmp_path / "l.json")
    for i in range(60):
        lg.add({"t": i, "kind": "main", "tried": [{"m": "a", "r": "答了"}]})
    lg.add({"t": 99, "kind": "background", "tried": [{"m": "a", "r": "答了"}]})   # 后台的没出事不记
    assert len(RouteLog(tmp_path / "l.json").recent()) == 50


# ---------------------------------------------------------------- 接口、设置
@pytest.fixture
def app(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=sk-deep-123456\nZHIPU_API_KEY=zp-123456\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})

    def factory(s):
        m = MockLLM([])
        m.settings = s
        return m
    state.client_factory = factory
    state.reload()
    yield TestClient(create_app(state), base_url="http://127.0.0.1:8765"), state
    set_log(None)


def test_groups_api_saves_uses_and_the_chain_follows(app):
    c, st = app
    from yuandai.config import read_local_settings
    r = c.post("/api/model_groups", json={"groups": [{"name": "我的", "mode": "round", "members": [
        {"provider": "deepseek", "model": "deepseek-v4-flash"}, {"provider": "zhipu", "model": "glm-4.7-flash"}]}]})
    assert r.status_code == 200
    g = r.json()["groups"][0]
    assert g["mode"] == "round" and all(m["enabled"] for m in g["members"])
    saved = read_local_settings(st.local_path)
    assert saved["model_groups"][0]["name"] == "我的" and "routing" not in saved   # 不被当成没界面的设置删掉
    r = c.post("/api/model_groups/use", json={"id": g["id"]})
    assert r.status_code == 200 and r.json()["current"]["name"] == "我的"
    assert st.settings.model == "deepseek-v4-flash"           # 日常设置换成组里第一个（别处照旧认得）
    llm = st.agent.llm
    assert llm.group["mode"] == "round" and [lb for lb, _ in llm.chain[:2]] == ["deepseek-v4-flash", "glm-4.7-flash"]
    assert c.get("/api/state").json()["group"]["name"] == "我的"
    # 换回单个模型：组还在，不再用
    c.post("/api/switch", json={"model": "glm-4.7-flash", "provider": "zhipu", "base_url": ""})
    assert c.get("/api/state").json()["group"] is None
    assert read_local_settings(st.local_path)["model_groups"]


def test_template_group_and_log_endpoints(app):
    c, st = app
    r = c.post("/api/model_groups/template", json={"template": "steady"})
    assert r.status_code == 200, r.text
    g = r.json()["groups"][0]
    assert g["name"] == "稳" and g["template"] == "steady" and g["members"]
    assert c.post("/api/model_groups/template", json={"template": "nope"}).status_code == 400
    assert c.post("/api/model_groups/use", json={"id": "g-missing"}).status_code == 404
    assert get_log() is not None and c.get("/api/model_groups/log").json() == {"rows": []}
    assert c.post("/api/routing", json={}).status_code in (404, 405)   # 老的写入口还是没有


def test_deleting_the_group_in_use_goes_back_to_one_model(app):
    c, st = app
    g = c.post("/api/model_groups", json={"groups": [{"name": "x", "members": [
        {"provider": "deepseek", "model": "deepseek-v4-flash"}]}]}).json()["groups"][0]
    c.post("/api/model_groups/use", json={"id": g["id"]})
    r = c.post("/api/model_groups", json={"groups": []})
    assert r.json()["current"] is None and not st.agent.llm.group


def test_fallback_records_why_without_telling_him(health, log):
    """他自己选的模型被限流：悄悄换，记进路由记录；Key 不对才说。"""
    llm = RoutedLLM([("a", Fake("a", fail="RateLimitError: 429 Too Many Requests")), ("b", Fake("b"))])
    llm.chat([])
    assert llm.take_notice() == "" and llm.take_switched()
    llm2 = RoutedLLM([("a", Fake("a2", fail="AuthenticationError: 401 invalid api key")), ("b", Fake("b"))])
    llm2.chat([])
    assert "Key" in llm2.take_notice()
    assert [r["used"] for r in log.recent()] == ["b", "b"]


def test_concurrent_round_robin_is_safe():
    a = order.Arranger(order.ROUND)
    ms = [("a", 1), ("b", 2)]
    got = []
    ts = [threading.Thread(target=lambda: got.append(a.arrange(ms)[0][0][0])) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert got.count("a") == got.count("b") == 10


def test_routing_build_puts_group_members_first(tmp_path):
    from yuandai.config import Settings
    s = Settings(model="m1", base_url=CLOUD, provider="x", data_dir=tmp_path, working_dir=tmp_path)
    s.routes = {"main_group": "g1", "groups": [{"id": "g1", "name": "G", "mode": "fast", "members": [
        {"provider": "x", "model": "m1", "base_url": CLOUD, "api_key": "k", "enabled": True, "weight": 1},
        {"provider": "y", "model": "m2", "base_url": OTHER, "api_key": "k", "enabled": True, "weight": 1},
        {"provider": "z", "model": "m3", "base_url": OTHER, "api_key": "k", "enabled": False, "problem": "没填 Key"}]}]}
    main = Fake("m1")
    llms = routing.build(s, main, lambda st: Fake(st.model, base=st.base_url))
    chain = llms["main"].chain
    assert [lb for lb, _ in chain] == ["m1", "m2"] and chain[0][1] is main
    assert llms["main"].group["size"] == 2


@pytest.mark.parametrize("second_path,second_body", [
    ("/api/model_groups/template", {"template": "steady"}),
    ("/api/model_groups/use", {"id": ""}),
    ("/api/free_pool", {"enabled": False}),
    ("/api/model_groups", {"groups": []}),
])
def test_model_group_writes_share_model_config_lock(app, monkeypatch, second_path, second_body):
    from concurrent.futures import ThreadPoolExecutor
    from yuandai import config as cfg

    client, st = app
    writing, release, started, second_read = (threading.Event() for _ in range(4))
    original_write, original_read = cfg.write_local_settings, cfg.read_local_settings
    guard = threading.Lock()
    write_count = 0

    def watched_read(*args, **kwargs):
        if writing.is_set() and not release.is_set():
            second_read.set()
        return original_read(*args, **kwargs)

    def delayed_write(local, path):
        nonlocal write_count
        with guard:
            write_count += 1
            first = write_count == 1
        if first:
            writing.set()
            assert release.wait(5)
        return original_write(local, path)

    monkeypatch.setattr(cfg, "write_local_settings", delayed_write)
    monkeypatch.setattr(cfg, "read_local_settings", watched_read)

    def submit_second():
        started.set()
        return client.post(second_path, json=second_body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/api/model_groups/template", json={"template": "steady"})
        try:
            assert writing.wait(5)
            second = pool.submit(submit_second)
            assert started.wait(5)
            assert not second_read.wait(0.3), "second save read the file while first save was pending"
        finally:
            release.set()
        assert first.result(timeout=10).status_code == 200
        assert second.result(timeout=10).status_code == 200
    local = original_read(st.local_path)
    if second_path.endswith("/template"):
        assert len(local["model_groups"]) == 2
        assert len({g["id"] for g in local["model_groups"]}) == 2
    elif second_path == "/api/free_pool":
        assert local["free_pool"]["enabled"] is False
        assert len(local["model_groups"]) == 1
    elif second_path.endswith("/use"):
        assert len(local["model_groups"]) == 1
    else:
        assert not local.get("model_groups")


@pytest.mark.parametrize("operation", ["favorite", "switch", "delete", "settings", "network"])
def test_switcher_writes_do_not_overwrite_model_group_save(app, monkeypatch, operation):
    from concurrent.futures import ThreadPoolExecutor
    from yuandai import config as cfg

    client, st = app
    if operation == "network":
        from yuandai.server import NET
        monkeypatch.setattr(NET, "detect", lambda **kwargs: SimpleNamespace(url="", source=""))
        monkeypatch.setattr(NET, "configure", lambda *args: None)
    local = cfg.read_local_settings(st.local_path)
    local["custom_providers"] = [{"id": "c-test", "name": "test", "base_url": "https://example.com/v1", "key_env": "YUANDAI_KEY_TEST"}]
    cfg.write_local_settings(local, st.local_path)
    writing, release, started, second_read = (threading.Event() for _ in range(4))
    original_write, original_read = cfg.write_local_settings, cfg.read_local_settings
    guard = threading.Lock()
    writes = 0

    def watched_read(*args, **kwargs):
        if writing.is_set() and not release.is_set():
            second_read.set()
        return original_read(*args, **kwargs)

    def delayed_write(local, path):
        nonlocal writes
        with guard:
            writes += 1
            first = writes == 1
        if first:
            writing.set()
            assert release.wait(5)
        return original_write(local, path)

    monkeypatch.setattr(cfg, "read_local_settings", watched_read)
    monkeypatch.setattr(cfg, "write_local_settings", delayed_write)

    def second_request():
        started.set()
        if operation == "favorite":
            return client.post("/api/models/favorite", json={"provider": "deepseek", "model": "test-model", "on": True})
        if operation == "switch":
            return client.post("/api/switch", json={"provider": "deepseek", "model": "test-model"})
        if operation == "delete":
            return client.delete("/api/providers/c-test")
        if operation == "settings":
            return client.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": "test-model", "use": False})
        return client.post("/api/network", json={"mode": "off", "proxy": ""})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/api/model_groups/template", json={"template": "steady"})
        try:
            assert writing.wait(5)
            second = pool.submit(second_request)
            assert started.wait(5)
            assert not second_read.wait(0.3)
        finally:
            release.set()
        assert first.result(timeout=10).status_code == 200
        assert second.result(timeout=10).status_code == 200
    local = original_read(st.local_path)
    assert len(local["model_groups"]) == 1
    if operation == "favorite":
        assert {"provider": "deepseek", "model": "test-model"} in local["model_favorites"]
    elif operation == "switch":
        assert local["model"]["model"] == "test-model"
    elif operation == "delete":
        assert not local["custom_providers"]
    elif operation == "settings":
        assert any(r.get("model") == "test-model" for r in local["recent"])
    else:
        assert local["network"]["mode"] == "off"

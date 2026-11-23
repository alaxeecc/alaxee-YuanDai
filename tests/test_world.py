"""屏幕小世界：生活线、离线推演、转头、走近凑近、回去、和对话/语音的衔接、实时连接。不联网。"""
from __future__ import annotations

import copy
import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import world as wd
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app

T0 = time.mktime((2026, 11, 23, 9, 0, 0, 0, 0, -1))   # 本地时间早上 9 点


class Clock:
    def __init__(self, t: float = T0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def make(tmp_path, seed=7, clock=None, defn=None):
    clock = clock or Clock()
    return wd.World(tmp_path, defn, clock=clock, seed=seed), clock


def run_interaction(w, clk, text="你好呀"):
    """一次完整的打字交流：来 → 到 → 说 → 回去。返回经过的秒数。"""
    start = clk.t
    w.call("chat")
    w.set_thinking(True)
    for _ in range(200):
        clk.t += 0.5
        w.tick()
        if w.live.phase in ("at_screen", "turned"):
            break
    w.say(text)
    w.release()
    for _ in range(400):
        clk.t += 0.5
        w.tick()
        if w.live.phase == "living":
            break
    return clk.t - start


# ---------------------------------------------------------------- 世界定义

def test_default_definition_is_valid():
    d = wd.load_definition()
    assert wd.lint_definition(d) == []
    assert wd.SCREEN_SPOT in d["spots"]


def test_bad_definition_is_reported(tmp_path):
    d = copy.deepcopy(wd.load_definition())
    del d["spots"]["screen_front"]
    d["activities"][0]["spot"] = "nowhere"
    d["activities"] = [a for a in d["activities"] if a["id"] != "sleep"]
    problems = wd.lint_definition(d)
    assert any("screen_front" in p for p in problems)
    assert any("nowhere" in p for p in problems)
    assert any("没有可做的活动" in p for p in problems)
    p = tmp_path / "bad.yaml"
    import yaml
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    with pytest.raises(wd.DefinitionError):
        wd.load_definition(p)


# ---------------------------------------------------------------- 生活线

def test_life_advances_by_rules_and_persists(tmp_path):
    w, clk = make(tmp_path)
    first = w.state["activity"]["id"]
    assert w.events[-1]["kind"] == "activity" and w.events[-1]["mode"] == "live"
    for _ in range(12 * 60):              # 在线 12 小时：每分钟推进一次
        clk.t += 60
        w.advance()
    acts = [e for e in w.events if e["kind"] == "activity"]
    assert len(acts) > 8
    assert all(e["mode"] == "live" for e in w.events)
    assert all(e["world"] for e in acts)
    assert len({e["activity"] for e in acts}) >= 4 and first
    # 存盘：重新打开是同一个世界
    w2, _ = make(tmp_path, clock=clk)
    assert w2.state["activity"] == w.state["activity"]
    assert w2.state["seed"] == w.state["seed"]
    assert len(w2.events) == len(w.events)


def test_sleep_at_night(tmp_path):
    w, clk = make(tmp_path)
    clk.t = T0 + 15 * 3600          # 到 0 点
    w.advance()
    clk.t += 2 * 3600
    w.advance()
    assert w.state["activity"]["id"] == "sleep"


def test_needs_drive_watering(tmp_path):
    w, clk = make(tmp_path)
    w.state["needs"]["plant_water"] = 20.0
    watered = False
    for _ in range(8 * 60):
        clk.t += 60
        w.advance()
        if any(e.get("activity") == "water_plant" for e in w.events):
            watered = True
            break
    assert watered
    while w.state["activity"]["id"] == "water_plant":
        clk.t += 60
        w.advance()
    assert w.state["needs"]["plant_water"] > 90


def test_reading_progress_and_finishing_a_book(tmp_path):
    w, clk = make(tmp_path)
    w.state["book"]["page"] = w.state["book"]["pages"] - 1
    title = w.state["book"]["title"]
    w.state["activity"] = {"id": "read", "spot": "sofa", "started": clk.t, "ends": clk.t + 600, "credited": clk.t}
    clk.t += 120
    w.advance()
    assert title in w.state["books_done"]
    assert w.state["book"]["title"] != title and w.state["book"]["page"] < 5
    assert any(e["kind"] == "goal" and title in e["text"] for e in w.events)


# ---------------------------------------------------------------- 离线推演

def test_offline_gap_is_labelled_and_deterministic(tmp_path):
    a, ca = make(tmp_path / "a", seed=11)
    b, cb = make(tmp_path / "b", seed=11)
    for w, c in ((a, ca), (b, cb)):
        c.t += 6 * 3600              # 关了 6 个小时
        w.advance()
    ea = [(e["t"], e["text"]) for e in a.events]
    eb = [(e["t"], e["text"]) for e in b.events]
    assert ea == eb                  # 同样的种子 → 同样的补算
    new = list(a.events)[1:]
    assert new[0]["kind"] == "offline" and "离线推演" in new[0]["text"]
    assert all(e["mode"] == "offline_inferred" for e in new)
    assert all(e["recorded"] == ca.t for e in new)       # 记录时间是重新打开的时刻，事件时间是补算出来的时刻
    assert all(e["t"] <= ca.t for e in new)
    assert "（离线推演）" in a.prompt_block()


def test_existing_events_never_rewritten(tmp_path):
    w, clk = make(tmp_path, seed=3)
    for _ in range(90):
        clk.t += 60
        w.advance()
    log = (tmp_path / "world" / "events.jsonl").read_text(encoding="utf-8")
    clk.t += 5 * 3600
    w.advance()
    w2, _ = make(tmp_path, clock=clk)
    clk.t += 3 * 3600
    w2.advance()
    after = (tmp_path / "world" / "events.jsonl").read_text(encoding="utf-8")
    assert after.startswith(log)     # 只往后追加
    times = [json.loads(x)["t"] for x in after.splitlines()]
    assert times == sorted(times)


def test_long_absence_only_last_three_days(tmp_path):
    w, clk = make(tmp_path)
    clk.t += 10 * 86400
    w.advance()
    off = [e for e in w.events if e["kind"] == "offline"]
    assert off and "10 天" in off[0]["text"] and "3 天" in off[0]["text"]
    acts = [e for e in w.events if e["kind"] == "activity" and e["mode"] == "offline_inferred"]
    assert acts and min(e["t"] for e in acts) >= clk.t - wd.MAX_CATCHUP - 1


def test_corrupt_state_recovers(tmp_path):
    w, clk = make(tmp_path)
    (tmp_path / "world" / "state.json").write_text("{坏了", encoding="utf-8")
    with open(tmp_path / "world" / "events.jsonl", "a", encoding="utf-8") as f:
        f.write("不是 JSON\n")
    w2, _ = make(tmp_path, clock=clk)
    assert w2.state["activity"]["id"] in w2.acts
    assert len(w2.events) >= 1


# ---------------------------------------------------------------- 交流：转头、走近凑近、回去

def test_interaction_walks_to_screen_leans_and_returns(tmp_path):
    w, clk = make(tmp_path)
    act_before = dict(w.state["activity"])
    w.call("window")
    w.say("嘿！", gesture="lean_in")
    s = w.snapshot()
    assert s["phase"] == "approaching" and s["pose"] == "walk"
    assert s["move"]["to"] == "screen_front" and s["move"]["from"] == act_before["spot"]
    assert s["move"]["end"] > s["move"]["start"]
    assert s["activity"]["paused"] is True
    clk.t = s["move"]["end"] + 0.1
    w.tick()
    s = w.snapshot()
    assert s["phase"] == "at_screen" and s["pose"] == "lean_in" and s["spot"] == "screen_front"
    assert s["look"] == "viewer"
    w.say("你好呀，我刚刚在看书。", gesture="lean_in")
    s = w.snapshot()
    assert s["speaking"] and s["utterance"]["duration"] >= 1.5 and s["utterance"]["voice"] is False
    w.release()
    clk.t += s["utterance"]["duration"] + 1
    w.tick()
    assert w.snapshot()["speaking"] is False and w.live.phase == "at_screen"   # 说完还会停留一会儿
    clk.t += w.opts.return_delay
    w.tick()
    s = w.snapshot()
    assert s["phase"] == "returning" and s["move"]["to"] == act_before["spot"] and s["utterance"] is None
    clk.t = s["move"]["end"] + 0.1
    w.tick()
    s = w.snapshot()
    assert s["phase"] == "living" and s["activity"]["paused"] is False
    texts = [e["text"] for e in w.events if e["kind"] == "interaction"]
    assert "转过头来" in texts[0] and "走到屏幕前" in texts[1] and "回去继续" in texts[-1]
    assert all(not e["world"] for e in w.events if e["kind"] == "interaction")


def test_interruption_keeps_progress(tmp_path):
    w, clk = make(tmp_path)
    w.state["activity"] = {"id": "read", "spot": "sofa", "started": clk.t, "ends": clk.t + 1800, "credited": clk.t}
    page0 = w.state["book"]["page"]
    clk.t += 600
    w.advance()
    took = run_interaction(w, clk, "嗯。")
    assert w.state["activity"]["id"] == "read"
    assert w.state["activity"]["ends"] == pytest.approx(T0 + 1800 + took, abs=1)   # 被打断的时间顺延
    page_mid = w.state["book"]["page"]
    assert page_mid == pytest.approx(page0 + 10 * 0.8, abs=0.5)      # 交流时没在读
    clk.t += 60
    w.advance()
    assert w.state["book"]["page"] > page_mid


def test_repeated_calls_extend_stay(tmp_path):
    w, clk = make(tmp_path)
    w.call("window")
    w.release(delay=5)
    clk.t += 3
    w.call("chat")        # 又发来一条
    clk.t += 4
    w.tick()
    assert w.live.phase == "turned"
    assert sum(1 for e in w.events if e["kind"] == "interaction") == 1


def test_chat_and_click_only_turn_head(tmp_path):
    w, clk = make(tmp_path)
    spot = w.state["activity"]["spot"]
    for src in ("chat", "chat", "chat", "chat", "window"):      # 聊多少条都不会自己走过来
        w.call(src)
        s = w.snapshot()
        assert s["phase"] == "turned" and s["pose"] == "turn_talk" and s["move"] is None and s["spot"] == spot
        w.say("嗯嗯。")
        w.release()
        clk.t += 1
        w.tick()
    assert s["look"] == "viewer" and s["base_pose"] == w.acts[w.state["activity"]["id"]]["pose"]
    assert sum("转过头来" in e["text"] for e in w.events) == 1


def test_she_comes_over_only_when_she_chooses_lean_in(tmp_path):
    w, clk = make(tmp_path)
    spot = w.state["activity"]["spot"]
    w.call("chat")
    w.say("嘿嘿，你猜我刚才在干嘛？", gesture="lean_in")
    s = w.snapshot()
    assert s["phase"] == "approaching" and s["move"]["from"] == spot and s["move"]["to"] == "screen_front"
    assert s["gesture"] == "lean_in" and s["speaking"] is False            # 走到了再开口
    assert s["utterance"]["started"] == pytest.approx(s["move"]["end"])
    assert "她想凑近了说" in w.events[-1]["text"]
    w.release()
    clk.t = s["move"]["end"] + 0.2
    w.tick()
    s = w.snapshot()
    assert s["phase"] == "at_screen" and s["pose"] == "lean_in" and s["speaking"] is True
    # 下一句没有选凑近：站在屏幕前说，不再前倾
    w.call("chat")
    w.say("好啦，不逗你了。")
    assert w.snapshot()["pose"] == "stand_talk" and w.snapshot()["gesture"] == ""
    w.release()
    clk.t += 40
    w.tick()
    assert w.live.phase == "returning"
    clk.t += 10
    w.tick()
    assert w.live.phase == "living"


def test_in_place_gestures_and_expire(tmp_path):
    w, clk = make(tmp_path)
    w.call("chat")
    w.say("哈哈哈，你好有趣。", gesture="laugh")
    s = w.snapshot()
    assert s["phase"] == "turned" and s["gesture"] == "laugh" and s["move"] is None
    clk.t += s["utterance"]["duration"] + wd.GESTURE_HOLD + 0.1
    w.tick()
    assert w.snapshot()["gesture"] == ""


def test_lean_in_off_keeps_her_in_place(tmp_path):
    w, clk = make(tmp_path)
    w.configure(closeup=False)
    assert "凑近" not in w.prompt_block()
    w.call("chat")
    w.say("嘿嘿。", gesture="lean_in")
    s = w.snapshot()
    assert s["phase"] == "turned" and s["move"] is None and s["gesture"] == ""


def test_called_while_walking_back_turns_on_arrival(tmp_path):
    w, clk = make(tmp_path)
    w.call("chat")
    w.say("嘿嘿。", gesture="lean_in")
    w.release(delay=0)
    for _ in range(40):
        clk.t += 0.5
        w.tick()
        if w.live.phase == "returning":
            break
    assert w.live.phase == "returning"
    w.call("chat")
    clk.t = w.live.move_end + 0.1
    w.tick()
    assert w.live.phase == "turned"
    w.say("又来啦？")
    w.release(delay=1)
    clk.t += 5
    w.tick()
    assert w.live.phase == "living" and w.live.paused_at is None


def test_sleeping_sits_up_to_talk(tmp_path):
    w, clk = make(tmp_path)
    clk.t = T0 + 16 * 3600                 # 凌晨 1 点
    w.advance()
    assert w.state["activity"]["id"] == "sleep"
    w.call("chat")
    s = w.snapshot()
    assert s["phase"] == "turned" and s["base_pose"] == "sit_rest"
    assert "醒过来" in w.events[-1]["text"]


def test_life_pause_resume(tmp_path):
    w, clk = make(tmp_path)
    w.configure(life_running=False)
    before = dict(w.state["activity"])
    n_events = len(w.events)
    clk.t += 4 * 3600
    w.advance()
    assert w.state["activity"]["id"] == before["id"] and len(w.events) == n_events
    # 暂停状态在重新打开后保持
    w2, _ = make(tmp_path, clock=clk)
    assert w2.opts.life_running is False
    w2.configure(life_running=True)
    assert w2.state["activity"]["ends"] == pytest.approx(before["ends"] + 4 * 3600)
    clk.t += 60
    w2.advance()
    assert not any(e["mode"] == "offline_inferred" for e in w2.events)


def test_snapshot_shapes_are_json(tmp_path):
    w, clk = make(tmp_path)
    hub = wd.WorldHub(w)
    hello = hub.hello()
    assert hello["type"] == "hello" and hello["protocol"] == wd.PROTOCOL_VERSION
    assert "screen_front" in hello["spots"] and hello["activities"]
    s = w.snapshot()
    json.dumps(s, ensure_ascii=False)
    for k in ("type", "seq", "now", "phase", "spot", "pose", "move", "activity", "closeup", "thinking",
              "speaking", "utterance", "needs", "book"):
        assert k in s


# ---------------------------------------------------------------- 和对话、语音的衔接

def test_hub_chat_and_voice_hooks(tmp_path):
    w, clk = make(tmp_path)
    hub = wd.WorldHub(w)
    hub.on_chat_start()
    assert w.live.phase == "turned" and w.live.thinking     # 打字聊天：先原地转头
    hub.on_chat_done("今天读了一会儿书。", "laugh")
    assert w.live.utterance["text"] == "今天读了一会儿书。" and not w.live.thinking
    assert w.snapshot()["gesture"] == "laugh" and w.live.phase == "turned"
    # 语音：通话期间一直在屏幕前，挂断后才回去
    w2, clk2 = make(tmp_path / "v")
    hub2 = wd.WorldHub(w2)
    hub2.on_voice_event({"type": "voice_state", "state": "listening"})
    assert w2.live.phase == "turned" and w2.live.hold
    hub2.on_voice_event({"type": "voice_state", "state": "thinking"})
    assert w2.live.thinking
    hub2.on_voice_event({"type": "done", "answer": "在呢。", "gesture": "lean_in"})   # 她想凑近说：边说边走过来
    assert w2.live.phase == "approaching"
    clk2.t = w2.live.move_end + 0.1
    w2.tick()
    hub2.on_voice_event({"type": "voice_state", "state": "speaking"})
    assert w2.live.speaking and w2.live.utterance["voice"] is True
    hub2.on_voice_event({"type": "voice_state", "state": "listening"})
    clk2.t += 120
    w2.tick()
    assert w2.live.phase == "at_screen"          # 通话没挂断：不走
    hub2.on_voice_event({"type": "call_ended"})
    clk2.t += w2.opts.return_delay + 0.1
    w2.tick()
    assert w2.live.phase == "returning"


def test_prompt_block_is_marked_fictional(tmp_path):
    w, _ = make(tmp_path)
    block = w.prompt_block()
    assert "虚构" in block and "不要说成现实中发生的" in block and "看不见用户" in block


# ---------------------------------------------------------------- 服务端

def fake_model(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": []})


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    return {"app": app, "state": state, "tmp": tmp_path}


def test_world_api_settings_and_page(env):
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        assert "远黛的房间" in c.get("/world").text
        r = c.get("/api/world").json()
        assert r["error"] == "" and r["settings"] == {"enabled": True, "closeup": True, "life_running": True}
        assert r["state"]["type"] == "state" and r["hello"]["type"] == "hello"
        r = c.post("/api/world/settings", json={"closeup": False, "life_running": False}).json()
        assert r["settings"]["closeup"] is False and r["state"]["closeup"] is False
        assert r["state"]["life_running"] is False
        # 设置存下来了，重启后还在
        st2 = AppState(config_path=env["state"].config_path, env_path=env["state"].env_path,
                       local_path=env["state"].local_path, environ={})
        assert st2.world_hub.world.opts.closeup is False and st2.world_hub.world.opts.life_running is False
        st2.world_hub.stop()
        assert c.post("/api/world/call").json()["state"]["phase"] == "turned"
        c.post("/api/world/settings", json={"enabled": False})
        assert c.post("/api/world/call").status_code == 409
        assert env["state"].world_prompt() == ""


def test_world_websocket_hello_state_and_call(env):
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        # 测试客户端的 WebSocket 不按 base_url 填 Host，手动给
        with c.websocket_connect("/api/world/ws", headers={"host": "127.0.0.1:8765"}) as ws:
            assert ws.receive_json()["type"] == "hello"
            assert ws.receive_json()["type"] == "state"
            ws.send_json({"type": "call"})
            for _ in range(10):
                m = ws.receive_json()
                if m.get("phase") == "turned":
                    break
            assert m["phase"] == "turned" and m["look"] == "viewer"


def test_world_websocket_rejects_other_sites(env):
    from starlette.websockets import WebSocketDisconnect
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/world/ws", headers={"host": "127.0.0.1:8765",
                                                               "origin": "http://evil.example"}) as ws:
                ws.receive_json()
    with TestClient(env["app"], base_url="http://evil.example") as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/world/ws", headers={"host": "evil.example"}) as ws:
                ws.receive_json()


def test_chat_brings_her_to_screen_and_prompt_has_world(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                      "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                      "working_dir": str(env["tmp"] / "work"), "temperature": 0.3,
                                      "permissions": {"allow_shell": False}})
        seen = {}

        class Spy(MockLLM):
            def chat(self, messages, tools=None, **kw):
                seen["system"] = messages[0]["content"]
                seen["phase"] = st.world_hub.world.live.phase
                return super().chat(messages, tools, **kw)

        st.agent.llm = Spy([{"role": "assistant", "content": "我刚才在看书，现在来陪你。", "tool_calls": []}])
        with c.stream("POST", "/api/chat", json={"message": "你在干嘛"}) as r:
            events = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
        assert events[-1]["ok"] is True
        assert "你的屏幕小世界（虚构）" in seen["system"]
        assert seen["phase"] == "turned"
        w = st.world_hub.world
        assert w.live.utterance["text"] == "我刚才在看书，现在来陪你。"
        assert w.live.release_at is not None
        # 世界里的事不进记忆
        assert not any("小世界" in json.dumps(m, ensure_ascii=False) for m in c.get("/api/memories").json().get("memories", []))


# ---------------------------------------------------------------- 她自己配的动作

def test_split_gesture():
    from yuandai.gestures import split_gesture
    assert split_gesture("【动作：凑近】\n嘿嘿，你猜？") == ("嘿嘿，你猜？", "lean_in")
    assert split_gesture("[动作: 笑] 哈哈") == ("哈哈", "laugh")
    assert split_gesture("【动作：跳舞】好呀") == ("好呀", "")            # 不认识的动作：删掉，不配
    assert split_gesture("好的\n【动作：挥手】") == ("好的", "wave")
    assert split_gesture("没有动作的话") == ("没有动作的话", "")
    assert split_gesture("这个动作很标准") == ("这个动作很标准", "")
    assert split_gesture("") == ("", "")


def test_chat_gesture_is_hidden_from_user_and_drives_body(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                      "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                      "working_dir": str(env["tmp"] / "work"), "temperature": 0.3,
                                      "permissions": {"allow_shell": False}})
        seen = {}

        class Spy(MockLLM):
            def chat(self, messages, tools=None, **kw):
                seen["system"] = messages[0]["content"]
                return super().chat(messages, tools, **kw)

        st.agent.llm = Spy([{"role": "assistant", "content": "【动作：凑近】\n嘿嘿，想我了没？", "tool_calls": []}])
        with c.stream("POST", "/api/chat", json={"message": "撒个娇"}) as r:
            events = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
        answer = next(e for e in events if e["type"] == "answer")
        assert answer["content"] == "嘿嘿，想我了没？"
        assert events[-1]["answer"] == "嘿嘿，想我了没？" and events[-1]["gesture"] == "lean_in"
        assert "【动作：X】" in seen["system"] and "凑近" in seen["system"]
        assert "动作" not in json.dumps(c.get("/api/history").json(), ensure_ascii=False)
        w = st.world_hub.world
        assert w.live.phase in ("approaching", "at_screen") and w.live.lean
        assert w.live.utterance["text"] == "嘿嘿，想我了没？"

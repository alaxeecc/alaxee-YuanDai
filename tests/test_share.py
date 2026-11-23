"""她主动找你说话：值得一提的小事、什么时候能说（用户的界线和不打扰的底线）、让模型想一句、接口。不联网。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import share as sh
from yuandai import world as wd
from yuandai.agent import plain_context
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app

T0 = time.mktime((2026, 11, 23, 10, 0, 0, 0, 0, -1))   # 本地时间上午 10 点


class Clock:
    def __init__(self, t: float = T0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def make(tmp_path, seed=7):
    clk = Clock()
    w = wd.World(tmp_path, clock=clk, seed=seed)
    w.state["activity"] = {"id": "read", "spot": "sofa", "started": clk.t, "ends": clk.t + 1800, "credited": clk.t}
    s = sh.Sharer(w)
    s.last_user_at = clk.t - 3600
    return w, s, clk


def ctx(clk, **kw):
    base = {"world_enabled": True, "busy": False, "in_call": False, "present_since": clk.t - 600}
    base.update(kw)
    return base


# ---------------------------------------------------------------- 值得一提的小事（世界里按规则发生）

def test_book_half_and_finish_are_notable(tmp_path):
    w, _, clk = make(tmp_path)
    b = w.state["book"]
    b["page"] = b["pages"] / 2 - 1
    clk.t += 120
    w.advance()
    half = [e for e in w.events if e.get("notable") and "一半" in e["text"]]
    assert half and half[0]["mode"] == "live" and half[0]["kind"] == "moment"
    b["page"] = b["pages"] - 0.5
    title = b["title"]
    clk.t += 120
    w.advance()
    assert any(e.get("notable") and e["kind"] == "goal" and title in e["text"] for e in w.events)


def test_plant_milestones_from_definition(tmp_path):
    w, _, clk = make(tmp_path)
    assert wd.lint_definition(w.defn) == []
    w.state["needs"]["plant_growth"] = 29.9
    w.state["needs"]["plant_water"] = 90.0
    for _ in range(60):                 # 一直开着，每分钟推进一次
        clk.t += 60
        w.advance()
    ev = [e for e in w.events if e.get("notable") and "新叶子" in e["text"]]
    assert len(ev) == 1 and ev[0]["mode"] == "live"
    assert "新叶子" in w.prompt_block()            # 问她今天做了什么时也说得出来


def test_bad_milestone_is_reported():
    import copy
    d = copy.deepcopy(wd.load_definition())
    d["milestones"]["plant_growth"].append({"at": 150, "text": ""})
    assert any("小事" in p for p in wd.lint_definition(d))


# ---------------------------------------------------------------- 想说什么

def test_candidate_prefers_live_notable_and_never_repeats(tmp_path):
    w, s, clk = make(tmp_path)
    c = s.candidate(clk.t)
    assert c["kind"] == "routine" and "读《" in c["events"][0]["text"]
    w._log(clk.t - 60, "moment", "花架上的花开了", "offline_inferred", notable=True)    # 补算出来的：不当新鲜事说
    w._log(clk.t - 7 * 3600, "goal", "读完了《旧书》", "live", notable=True)          # 太久以前
    assert s.candidate(clk.t)["kind"] == "routine"
    w._log(clk.t - 30, "goal", "读完了《小王子》", "live", notable=True)
    c = s.candidate(clk.t)
    assert c["kind"] == "notable" and [e["text"] for e in c["events"]] == ["读完了《小王子》"]
    s.record("said", c, text="我读完《小王子》啦。")
    assert s.candidate(clk.t)["kind"] == "routine"            # 说过的不再说
    s.record("skipped", s.candidate(clk.t))
    assert s.candidate(clk.t) is None                          # 正在做的这件事想过不说了：等下一件
    assert s.candidate(clk.t, routine=False) is None


def test_no_routine_while_sleeping_or_life_paused(tmp_path):
    w, s, clk = make(tmp_path)
    w.configure(life_running=False)
    assert s.candidate(clk.t) is None
    w.configure(life_running=True)
    w.state["activity"]["id"] = "sleep"
    assert s.candidate(clk.t) is None


# ---------------------------------------------------------------- 什么时候能说

def test_blocked_reasons(tmp_path):
    w, s, clk = make(tmp_path)
    st = sh.ShareSettings()
    reason, cand = s.blocked(st, ctx(clk))
    assert reason == "" and cand["kind"] == "routine"
    assert "关掉" in s.blocked(sh.ShareSettings(enabled=False), ctx(clk))[0]
    assert "暂停中" in s.blocked(sh.ShareSettings(paused_until=clk.t + 60), ctx(clk))[0]
    assert "小世界关着" in s.blocked(st, ctx(clk, world_enabled=False))[0]
    assert "安静时段" in s.blocked(sh.ShareSettings(quiet_start=9, quiet_end=12), ctx(clk))[0]
    assert s.blocked(sh.ShareSettings(quiet_start=0, quiet_end=0), ctx(clk))[0] == ""      # 没有安静时段
    assert "忙" in s.blocked(st, ctx(clk, busy=True))[0]
    assert "语音通话" in s.blocked(st, ctx(clk, in_call=True))[0]
    assert "没开着" in s.blocked(st, ctx(clk, present_since=None))[0]
    assert "刚打开" in s.blocked(st, ctx(clk, present_since=clk.t - 5))[0]
    s.last_user_at = clk.t - 60
    assert "刚聊过" in s.blocked(st, ctx(clk))[0]
    w._log(clk.t - 10, "goal", "读完了《小王子》", "live", notable=True)
    s.last_user_at = clk.t - sh.NOTABLE_IDLE - 1
    assert s.blocked(st, ctx(clk))[0] == ""                    # 值得一提的事：你歇 3 分钟就可以说
    w.call("chat")
    assert "跟你说话" in s.blocked(st, ctx(clk))[0]


def test_gap_daily_cap_and_unanswered(tmp_path):
    w, s, clk = make(tmp_path)
    st = sh.ShareSettings(level="high")
    s.record("said", s.candidate(clk.t), text="第一句")
    assert "刚说过" in s.blocked(st, ctx(clk))[0]
    clk.t += sh.LEVELS["high"]["gap"] + 1
    w.state["activity"]["started"] = clk.t                    # 换了一件事在做
    assert s.unanswered() == 1 and s.blocked(st, ctx(clk))[0] == ""
    s.record("said", s.candidate(clk.t), text="第二句")
    clk.t += sh.LEVELS["high"]["gap"] + 1
    w.state["activity"]["started"] = clk.t
    assert "都没回" in s.blocked(st, ctx(clk))[0]             # 说了两次你都没回：等你先开口
    s.note_user(clk.t - 1000)
    assert s.unanswered() == 0 and s.blocked(st, ctx(clk))[0] == ""
    # 测试按钮说的不算次数、不算“没回”
    s.record("said", s.candidate(clk.t), text="试试", forced=True)
    assert s.unanswered() == 0 and s.today_count(clk.t) == 2
    # 一天的上限
    low = sh.ShareSettings(level="low")
    w.state["activity"]["started"] = clk.t + 1
    clk.t += sh.LEVELS["low"]["gap"] + 1
    assert "最多 2 次" in s.blocked(low, ctx(clk))[0]


def test_records_and_user_time_survive_restart(tmp_path):
    w, s, clk = make(tmp_path)
    s.record("said", s.candidate(clk.t), text="你好呀")
    s.note_user(clk.t + 5)
    s2 = sh.Sharer(w)
    assert s2.last_id == 1 and s2.said()[0]["text"] == "你好呀" and s2.last_user_at == clk.t + 5


def test_pause_today_and_settings_parsing():
    for hour in (10, 3, 23, 7):
        now = time.mktime((2026, 11, 23, hour, 30, 0, 0, 0, -1))
        until = sh.pause_today_until(now, 8)
        lt = time.localtime(until)
        assert lt.tm_hour == 8 and until - now >= sh.PAUSE_TODAY_MIN and until - now <= 30 * 3600
    s = sh.ShareSettings.from_local({"share": {"enabled": False, "level": "weird", "quiet_start": 99, "quiet_end": "6"}})
    assert s.enabled is False and s.level == "normal" and s.quiet_start == 23 and s.quiet_end == 6


# ---------------------------------------------------------------- 让模型想一句

class FakeAgent:
    def __init__(self, history):
        self.history = history

    def system_prompt(self, query=""):
        return "SYSTEM " + query


def test_messages_and_parse(tmp_path):
    w, s, clk = make(tmp_path)
    w._log(clk.t - 30, "goal", "读完了《小王子》", "live", notable=True)
    cand = s.candidate(clk.t)
    agent = FakeAgent([{"role": "assistant", "content": "早"}, {"role": "user", "content": "在吗"},
                       {"role": "assistant", "content": "在"},
                       {"role": "assistant", "content": "我刚读完一本书", "proactive": {"id": 1}}])
    msgs = s.messages(agent, cand)
    assert msgs[0]["role"] == "system" and "读完了《小王子》" in msgs[0]["content"]
    assert msgs[1]["role"] == "user" and msgs[1]["content"] == "在吗"          # 从用户的话开始
    assert msgs[2] == {"role": "assistant", "content": "在\n\n我刚读完一本书"}  # 挨着的合成一条，附加信息不发
    last = msgs[-1]
    assert last["role"] == "user" and "不是用户发的" in last["content"] and "读完了《小王子》" in last["content"]
    assert sh.SKIP_MARK in last["content"] and "不要要求用户回复" in last["content"]
    forced = s.messages(agent, cand, forced=True)[-1]["content"]
    assert sh.SKIP_MARK not in forced and "这次请说一句" in forced
    assert sh.Sharer.parse("【动作：挥手】\n“我读完《小王子》啦。”") == ("我读完《小王子》啦。", "wave", False)
    assert sh.Sharer.parse("【不说】")[2] is True
    assert sh.Sharer.parse("  ")[2] is True


def test_plain_context():
    h = [{"role": "user", "content": "a", "x": 1}, {"role": "assistant", "content": "b"},
         {"role": "assistant", "content": "c", "proactive": {"id": 2}}, {"role": "user", "content": "d"}]
    assert plain_context(h) == [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b\n\nc"},
                                {"role": "user", "content": "d"}]


# ---------------------------------------------------------------- 接口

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
    state.share_every = None                   # 不自动看，测试里手动调
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    return {"app": app, "state": state, "tmp": tmp_path}


def setup_model(c, env):
    c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                  "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                  "working_dir": str(env["tmp"] / "work"), "temperature": 0.3,
                                  "permissions": {"allow_shell": False}})


def ready(st):
    """让她在读书、页面开着一会儿了、你一小时没说话、没有安静时段（测试在什么时间跑都一样）。"""
    w = st.world_hub.world
    now = time.time()
    w.state["activity"] = {"id": "read", "spot": "sofa", "started": now, "ends": now + 1800, "credited": now}
    st.touch_presence("chat:t", True)
    st.presence["chat:t"]["since"] -= 120
    st.sharer.last_user_at = now - 3600
    st.sharer.next_try = 0


def test_share_now_says_it_everywhere(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        seen = {}

        class Spy(MockLLM):
            def chat(self, messages, tools=None, **kw):
                seen.setdefault("msgs", messages)
                return super().chat(messages, tools, **kw)

        st.agent.llm = Spy([{"role": "assistant", "content": "【动作：挥手】\n我在沙发上看书呢，挺好看的。", "tool_calls": []},
                            {"role": "assistant", "content": "哈哈，是吧。", "tool_calls": []}])
        r = c.post("/api/world/share/now").json()
        assert r["outcome"] == "said" and r["text"] == "我在沙发上看书呢，挺好看的。" and r["gesture"] == "wave"
        assert "你的屏幕小世界（虚构）" in seen["msgs"][0]["content"] and "不是用户发的" in seen["msgs"][-1]["content"]
        h = c.get("/api/history").json()
        assert h["messages"][-1]["content"] == "我在沙发上看书呢，挺好看的。" and h["messages"][-1]["proactive"]["id"] == 1
        assert h["share_last"] == 1
        assert "动作" not in json.dumps(h, ensure_ascii=False)
        w = st.world_hub.world
        assert w.live.phase == "turned" and w.live.utterance["text"].startswith("我在沙发上") and w.live.gesture == "wave"
        assert any("她想跟你说件事" in e["text"] for e in w.events)
        assert c.get("/api/feed?after=0").json()["items"][0]["text"] == "我在沙发上看书呢，挺好看的。"
        assert c.get("/api/feed?after=1").json()["items"] == []
        rec = c.get("/api/world/shares").json()["records"][-1]
        assert rec["outcome"] == "said" and rec["forced"] and rec["about"][0]["kind"] == "now"
        # 虚构世界里的事不进长期记忆的整理（对话日志里没有）
        log = st.settings.chat_log
        assert not log.exists() or "沙发上看书" not in log.read_text(encoding="utf-8")
        # 接着聊：发给模型的上下文里没有附加信息
        with c.stream("POST", "/api/chat", json={"message": "真的吗"}) as resp:
            [x for x in resp.iter_lines()]
        ctx_msgs = st.agent.llm.calls[-1]
        assert all(set(m) <= {"role", "content", "tool_calls", "tool_call_id", "name"} for m in ctx_msgs)
        assert any("沙发上看书" in m["content"] for m in ctx_msgs if m["role"] == "assistant")
        assert st.sharer.unanswered() == 0


def test_automatic_share_respects_limits(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        c.post("/api/world/share/settings", json={"quiet_start": 0, "quiet_end": 0})
        ready(st)
        st.agent.llm = MockLLM([{"role": "assistant", "content": "我在读书，读到挺有意思的地方了。", "tool_calls": []}])
        r = st.share_once()
        assert r["outcome"] == "said"
        r = st.share_once()
        assert r["outcome"] == "waiting" and "跟你说话" in r["reason"]   # 还在说这句
        st.world_hub.world.live.phase = "living"                         # （说完转回去了）
        r = st.share_once()
        assert r["outcome"] == "waiting" and "刚说过" in r["reason"]
        info = c.get("/api/world").json()["share"]
        assert info["status"]["today"] == 1 and "刚说过" in info["status"]["reason"]


def test_she_can_decide_not_to_say(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        c.post("/api/world/share/settings", json={"quiet_start": 0, "quiet_end": 0})
        ready(st)
        n = len(st.agent.history)
        st.agent.llm = MockLLM([{"role": "assistant", "content": "【不说】", "tool_calls": []}])
        assert st.share_once()["outcome"] == "skipped"
        assert len(st.agent.history) == n and st.world_hub.world.live.phase == "living"
        assert "没有想跟你说的事" in st.share_once()["reason"]      # 同一件事不再反复问模型


def test_user_speaks_first_drops_share_and_model_errors_retry_later(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        c.post("/api/world/share/settings", json={"quiet_start": 0, "quiet_end": 0})
        ready(st)
        n = len(st.agent.history)

        class UserTalks(MockLLM):
            def chat(self, messages, tools=None, **kw):
                st.note_user()                 # 她还在想的时候你先开口了
                return super().chat(messages, tools, **kw)

        st.agent.llm = UserTalks([{"role": "assistant", "content": "我在读书。", "tool_calls": []}])
        assert st.share_once()["outcome"] == "dropped" and len(st.agent.history) == n

        class Broken(MockLLM):
            def chat(self, messages, tools=None, **kw):
                raise RuntimeError("429 Too Many Requests")

        ready(st)
        st.agent.llm = Broken([])
        r = st.share_once()
        assert r["outcome"] == "failed" and "模型没回答成功" in r["reason"]
        assert st.sharer.next_try > time.time() + 600
        assert "以后再看" in st.share_once()["reason"]


def test_share_settings_api(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        info = c.get("/api/world").json()["share"]
        assert info["settings"]["enabled"] is True and info["settings"]["level"] == "normal"
        assert set(info["levels"]) == {"low", "normal", "high"}
        r = c.post("/api/world/share/settings", json={"level": "high", "quiet_start": 22, "quiet_end": 7}).json()
        assert r["settings"]["level"] == "high" and r["settings"]["quiet_start"] == 22
        assert c.post("/api/world/share/settings", json={"level": "always"}).status_code == 422
        assert c.post("/api/world/share/settings", json={"quiet_end": 24}).status_code == 422
        r = c.post("/api/world/share/pause", json={"how": "today"}).json()
        assert r["settings"]["paused_until"] > time.time() + sh.PAUSE_TODAY_MIN - 5 and "暂停中" in r["status"]["reason"]
        r = c.post("/api/world/share/pause", json={"how": "resume"}).json()
        assert r["settings"]["paused_until"] == 0
        assert c.post("/api/world/share/pause", json={"how": "forever"}).status_code == 422
        c.post("/api/world/share/settings", json={"enabled": False})
        assert sh.ShareSettings.from_local(__import__("yaml").safe_load(st.local_path.read_text(encoding="utf-8"))).enabled is False
        assert "关掉" in st.share_once()["reason"]
        c.post("/api/world/settings", json={"enabled": False})
        assert c.post("/api/world/share/now").status_code == 409


def test_presence_from_pages(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        assert st.present_since() is None
        c.get("/api/feed?tab=abc&visible=0")
        assert st.present_since() is None
        c.get("/api/feed?tab=abc&visible=1")
        assert st.present_since() is not None
        st.presence["chat:abc"]["seen"] -= sh.PRESENCE_TTL + 1        # 页面关了、不再报到
        assert st.present_since() is None
        with c.websocket_connect("/api/world/ws", headers={"host": "127.0.0.1:8765"}) as ws:
            ws.receive_json()
            ws.receive_json()
            assert st.present_since() is not None                     # 房间页（或以后的 UE5）连着就算在
            ws.send_json({"type": "visible", "on": False})
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] in ("pong", "state")
            assert st.present_since() is None
        assert not any(k.startswith("ws:") for k in st.presence)

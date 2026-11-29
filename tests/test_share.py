"""她主动找你说话：念头从她自己的日子里来（不按时间间隔）、你不在时先记着并慢慢变淡、
不打扰的底线、让模型想一句、mind 线程把“想下一件事”和“要不要说”串起来、接口。不联网。"""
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


def make(tmp_path):
    clk = Clock()
    w = wd.World(tmp_path, clock=clk)
    w.advance()
    w.take_request()
    w.apply_decision({"next": {"doing": "窝在沙发上看书", "pose": "sit_read", "minutes": 30}})
    s = sh.Sharer(w)
    s.last_user_at = clk.t - 3600
    return w, s, clk


def ctx(clk, **kw):
    base = {"world_enabled": True, "busy": False, "in_call": False, "present_since": clk.t - 600}
    base.update(kw)
    return base


# ---------------------------------------------------------------- 房间里按规律发生的小事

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
    clk.t += 60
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
    assert w.urges() == []                         # 只是她看到了；想不想跟你说由她自己想


def test_bad_milestone_is_reported():
    import copy
    d = copy.deepcopy(wd.load_definition())
    d["milestones"]["plant_growth"].append({"at": 150, "text": ""})
    assert any("小事" in p for p in wd.lint_definition(d))


# ---------------------------------------------------------------- 念头：你不在时先记着，慢慢变淡

def test_urges_fade_and_are_forgotten(tmp_path):
    w, s, clk = make(tmp_path)
    w.add_urge("书里那只狐狸好可爱", "读到狐狸", clk.t)
    assert sh.strength(w.urges()[0], clk.t) == 1
    assert sh.strength(w.urges()[0], clk.t + sh.HALF_LIFE) == pytest.approx(0.5)
    clk.t += 2 * sh.HALF_LIFE
    assert len(s.pending()) == 1                  # 还记着（淡了）
    clk.t += sh.HALF_LIFE
    assert s.pending() == [] and w.urges() == []  # 太久了，忘了


def test_blocked_reasons(tmp_path):
    w, s, clk = make(tmp_path)
    assert "没有特别想跟你说" in s.blocked(ctx(clk))
    w.add_urge("想说说书", t=clk.t)
    assert s.blocked(ctx(clk)) == ""
    assert "关着" in s.blocked(ctx(clk, world_enabled=False))
    assert "忙" in s.blocked(ctx(clk, busy=True))
    assert "通话" in s.blocked(ctx(clk, in_call=True))
    assert "你不在" in s.blocked(ctx(clk, present_since=None))
    assert "你不在" in s.blocked(ctx(clk, present_since=clk.t - 1))   # 刚切过来
    w.live.phase = "turned"
    assert "跟你说话" in s.blocked(ctx(clk))
    w.live.phase = "living"
    w.state["activity"]["pose"] = "lie_sleep"
    assert "睡觉" in s.blocked(ctx(clk))
    w.state["activity"]["pose"] = "sit_read"
    s.next_try = clk.t + 60
    assert "以后再想" in s.blocked(ctx(clk))
    s.next_try = 0
    # 没有时间间隔和次数限制：刚说完一句，有新的念头就可以再说
    s.record("said", w.urges(), text="我在看书。")
    s.last_user_at = clk.t + 1
    clk.t += 2
    assert s.blocked(ctx(clk)) == ""
    # 说了两次你都没回：等你先开口
    s.record("said", w.urges(), text="书里有只狐狸。")
    clk.t += 1
    s.record("said", w.urges(), text="狐狸说了句好话。")
    assert "没回" in s.blocked(ctx(clk))
    s.note_user()
    assert s.blocked(ctx(clk)) == ""


def test_no_settings_left():
    assert not hasattr(sh, "LEVELS") and not hasattr(sh, "ShareSettings") and not hasattr(sh, "in_quiet")


def test_messages_and_parse(tmp_path):
    w, s, clk = make(tmp_path)
    w.add_urge("书里那只狐狸好可爱", "读到狐狸驯养的那段", clk.t - 3 * 3600)
    w.add_urge("花好像渴了", "", clk.t - 10 * 3600)

    class Agent:
        history = [{"role": "assistant", "content": "早"}, {"role": "user", "content": "在吗"},
                   {"role": "assistant", "content": "在呢"}]

        def system_prompt(self, voice=False, query=""):
            return "系统：" + query

    msgs = s.messages(Agent(), s.pending(), present_since=clk.t - 30)
    assert msgs[0]["content"].startswith("系统：书里那只狐狸好可爱")
    assert [m["role"] for m in msgs[1:]] == ["user", "assistant", "user"]      # 从用户的话开始
    last = msgs[-1]["content"]
    assert "不是他发的" in last and "他刚回到" in last
    assert "书里那只狐狸好可爱" in last and "读到狐狸驯养的那段" in last and "3 小时前" in last
    assert "念头已经淡了不少" in last                                          # 10 小时前那个
    assert sh.SKIP_MARK in last and "不要要求他回复" in last and "用户" not in last
    assert sh.Sharer.parse("【动作：挥手】\n“书里那只狐狸好可爱。”") == ("书里那只狐狸好可爱。", "wave", False)
    assert sh.Sharer.parse("【不说】")[2] is True
    assert sh.Sharer.parse("  ")[2] is True


def test_plain_context():
    h = [{"role": "user", "content": "a", "x": 1}, {"role": "assistant", "content": "b"},
         {"role": "assistant", "content": "c", "proactive": {"id": 2}}, {"role": "user", "content": "d"}]
    assert plain_context(h) == [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b\n\nc"},
                                {"role": "user", "content": "d"}]


# ---------------------------------------------------------------- 接口和 mind 线程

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
    state.mind_every = None                    # 不自动看，测试里手动调
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    return {"app": app, "state": state, "tmp": tmp_path}


def setup_model(c, env):
    c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                  "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                  "working_dir": str(env["tmp"] / "work"), "temperature": 0.3,
                                  "permissions": {"allow_shell": False}})


def present(st):
    """页面开着一会儿了、你一小时没说话。"""
    st.touch_presence("chat:t", True)
    st.presence["chat:t"]["since"] -= 120
    st.sharer.last_user_at = time.time() - 3600
    st.sharer.next_try = 0


def life_answer(tell="", happened="", doing="窝在沙发上看书", pose="sit_read", minutes=30):
    return {"role": "assistant", "tool_calls": [], "content": json.dumps(
        {"happened": happened, "tell": tell, "next": {"doing": doing, "pose": pose, "minutes": minutes}},
        ensure_ascii=False)}


def test_her_own_day_leads_to_sharing_when_you_are_here(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        w = st.world_hub.world
        st.agent.llm = MockLLM([
            life_answer(tell="窗台上落了只小鸟，想跟你说", happened="窗台上落了一只小鸟",
                        doing="站在窗边看那只鸟", pose="stand_window", minutes=15),
            {"role": "assistant", "content": "【动作：挥手】\n跟你说，刚才窗台上落了只小鸟！", "tool_calls": []},
            {"role": "assistant", "content": "是啊。", "tool_calls": []}])
        # 一打开她就自己想接下来做什么（新世界的第一件事只是占位）
        w.advance()
        r = st.mind_once()
        assert r["life"]["outcome"] == "decided" and r["life"]["kind"] == "next"
        first = st.agent.llm.calls[0]
        assert "你的屏幕小世界（虚构）" in first[0]["content"] and "只回答一个 JSON" in first[-1]["content"]
        assert w.state["activity"]["doing"] == "站在窗边看那只鸟" and w.state["activity"]["spot"] == "window"
        assert w.urges()[0]["tell"] == "窗台上落了只小鸟，想跟你说"
        # 你不在：她先记着
        assert "你不在" in r["share"]["reason"] and len(st.agent.llm.calls) == 1
        assert "窗台上落了只小鸟" in c.get("/api/world").json()["share"]["status"]["urges"][0]["text"]
        # 你回来了：她自己决定说
        present(st)
        r = st.mind_once()
        assert r["life"]["outcome"] == "idle"
        assert r["share"]["outcome"] == "said" and r["share"]["text"] == "跟你说，刚才窗台上落了只小鸟！"
        assert r["share"]["gesture"] == "wave" and w.urges() == []
        h = c.get("/api/history").json()
        assert h["messages"][-1]["proactive"]["about"] == ["窗台上落了只小鸟，想跟你说"]
        assert "动作" not in json.dumps(h, ensure_ascii=False)
        assert w.live.phase == "turned" and w.live.gesture == "wave"
        assert any("她想跟你说件事" in e["text"] for e in w.events)
        assert c.get("/api/feed?after=0").json()["items"][0]["text"] == "跟你说，刚才窗台上落了只小鸟！"
        rec = c.get("/api/world/shares").json()["records"][-1]
        assert rec["outcome"] == "said" and rec["about"][0]["happened"] == "窗台上落了一只小鸟"
        # 虚构世界里的事不进长期记忆的整理（对话日志里没有）
        log = st.settings.chat_log
        assert not log.exists() or "小鸟" not in log.read_text(encoding="utf-8")
        # 接着聊：发给模型的上下文里没有附加信息
        with c.stream("POST", "/api/chat", json={"message": "真的吗"}) as resp:
            [x for x in resp.iter_lines()]
        ctx_msgs = st.agent.llm.calls[-1]
        assert all(set(m) <= {"role", "content", "tool_calls", "tool_call_id", "name"} for m in ctx_msgs)
        assert st.sharer.unanswered() == 0


def test_nothing_to_tell_means_no_message(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        present(st)
        w = st.world_hub.world
        st.agent.llm = MockLLM([life_answer(minutes=45)])
        w.advance()
        r = st.mind_once()
        assert r["life"]["outcome"] == "decided" and "没有特别想" in r["share"]["reason"]
        assert len(st.agent.llm.calls) == 1                    # 没有念头就不去问“要不要说”
        assert st.mind_once()["life"]["outcome"] == "idle"     # 她定了 45 分钟：这期间不再问她


def test_she_can_decide_not_to_say(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        present(st)
        w = st.world_hub.world
        w.add_urge("花好像渴了")
        n = len(st.agent.history)
        st.agent.llm = MockLLM([{"role": "assistant", "content": "【不说】", "tool_calls": []}])
        assert st.share_once()["outcome"] == "skipped"
        assert len(st.agent.history) == n and w.live.phase == "living"
        assert w.urges() == []                                    # 想过不说了：不再反复问
        assert "没有特别想" in st.share_once()["reason"]


def test_user_speaks_first_drops_share_and_model_errors_retry_later(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        present(st)
        w = st.world_hub.world
        w.add_urge("读到一段好玩的")
        n = len(st.agent.history)

        class UserTalks(MockLLM):
            def chat(self, messages, tools=None, **kw):
                st.note_user()                 # 她还在想的时候你先开口了
                return super().chat(messages, tools, **kw)

        st.agent.llm = UserTalks([{"role": "assistant", "content": "我在读书。", "tool_calls": []}])
        assert st.share_once()["outcome"] == "dropped" and len(st.agent.history) == n
        assert len(w.urges()) == 1                                # 念头还记着

        class Broken(MockLLM):
            def chat(self, messages, tools=None, **kw):
                raise RuntimeError("429 Too Many Requests")

        present(st)
        st.agent.llm = Broken([])
        r = st.share_once()
        assert r["outcome"] == "failed" and "模型没回答成功" in r["reason"]
        assert st.sharer.next_try > time.time() + 60
        assert "以后再想" in st.share_once()["reason"]
        # 想下一件事时接不上模型：接着做手上的事，不编事
        w.advance()
        w.state["activity"]["ends"] = time.time() - 1
        w.advance()
        events = len(w.events)
        r = st.think_once()
        assert r["outcome"] == "failed" and len(w.events) == events
        assert "429" in c.get("/api/world").json()["state"]["mind"]["error"]


def test_unreadable_life_answer_is_not_guessed(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        w = st.world_hub.world
        doing = w.state["activity"]["doing"]
        st.agent.llm = MockLLM([{"role": "assistant", "content": "我想去看看花。", "tool_calls": []}])
        w.advance()
        r = st.think_once()
        assert r["outcome"] == "failed" and "JSON" in r["error"]
        assert w.state["activity"]["doing"] == doing


def test_no_thinking_while_eval_runs(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        setup_model(c, env)
        st.agent.llm = MockLLM([])
        st.world_hub.world.advance()
        st.eval_status = {"running": True}
        assert st.think_once()["outcome"] == "idle" and st.agent.llm.calls == []
        st.eval_status = {"running": False}


def test_old_share_endpoints_are_gone(env):
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        info = c.get("/api/world").json()["share"]
        assert set(info) == {"status"} and "settings" not in info
        for url in ("/api/world/share/settings", "/api/world/share/pause", "/api/world/share/now"):
            assert c.post(url, json={}).status_code in (404, 405)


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

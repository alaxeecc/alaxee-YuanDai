"""屏幕小世界：她自己决定的日子、离线回想、转头、走近凑近、回去、和对话/语音的衔接、实时连接。不联网。"""
from __future__ import annotations

import copy
import json
import math
import sys
import time
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import life
from yuandai import world as wd
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app

T0 = time.mktime((2026, 11, 23, 9, 0, 0, 0, 0, -1))   # 本地时间早上 9 点


class Clock:
    def __init__(self, t: float = T0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def make(tmp_path, clock=None, defn=None, settle=True):
    """新世界。settle：先替她决定第一件事（沙发上看书 30 分钟），免得每个测试都要处理“一打开就想”。"""
    clock = clock or Clock()
    w = wd.World(tmp_path, defn, clock=clock)
    if settle and len(w.events) == 1:              # 只在刚创建的世界上
        w.advance()
        decide(w, {"next": {"doing": "窝在沙发上看书", "spot": "sofa", "pose": "sit_read", "minutes": 30}})
    return w, clock


def step(w, clk, seconds):
    """在线推进（每分钟一次；一下子跳太久会被当成远黛没在运行）。"""
    end = clk.t + seconds
    while clk.t < end:
        clk.t = min(end, clk.t + 60)
        w.advance()


def decide(w, res):
    req = w.take_request()
    assert req is not None, "她这时不该想事情"
    w.apply_decision(res)
    return req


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
    assert "activities" not in d                    # 没有写好的日程表


def test_bad_definition_is_reported(tmp_path):
    d = copy.deepcopy(wd.load_definition())
    del d["spots"]["screen_front"]
    d["spots"]["sofa"]["poses"].append("fly")
    d["start"]["pose"] = "stand_water"              # 沙发上摆不了浇花的姿势
    problems = wd.lint_definition(d)
    assert any("screen_front" in p for p in problems)
    assert any("fly" in p for p in problems)
    assert any("开始时" in p for p in problems)
    p = tmp_path / "bad.yaml"
    import yaml
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    with pytest.raises(wd.DefinitionError):
        wd.load_definition(p)


# ---------------------------------------------------------------- 她自己决定的日子

def test_fresh_world_asks_her_what_to_do_first(tmp_path):
    w, clk = make(tmp_path, settle=False)
    assert w.state["activity"]["doing"] == "窝在沙发上歇着"
    assert w.take_request() is None                 # 还没推进：不知道该想
    w.advance()
    req = w.take_request()
    assert req["kind"] == "next" and w.inflight
    assert w.take_request() is None                 # 已经在想了，不会重复问
    assert w.snapshot()["mind"]["thinking"] is True
    w.apply_decision({"happened": "", "tell": "", "next": {"doing": "去窗边看看天", "spot": "window",
                                                          "pose": "stand_window", "minutes": 12}})
    a = w.state["activity"]
    assert a["doing"] == "去窗边看看天" and a["spot"] == "window" and a["ends"] == pytest.approx(clk.t + 12 * 60)
    assert w.live.move_to == "window"               # 走过去
    assert w.events[-1]["kind"] == "activity" and w.events[-1]["text"] == "去窗边看看天"
    assert w.events[-1]["mode"] == "live" and w.events[-1]["world"]
    assert not w.inflight and not w.waiting


def test_she_thinks_only_when_her_own_activity_ends(tmp_path):
    w, clk = make(tmp_path)
    for _ in range(29):                              # 她定了 30 分钟：这期间不会问她
        clk.t += 60
        w.advance()
        assert w.take_request() is None
    clk.t += 61
    w.advance()
    assert w.take_request()["kind"] == "next"


def test_decision_is_fitted_to_the_room(tmp_path):
    w, clk = make(tmp_path)
    n = w.normalize
    assert n({"doing": "浇花", "spot": "sofa", "pose": "stand_water", "minutes": 5})["spot"] == "plant"   # 姿势优先
    assert n({"doing": "去书架", "spot": "bookshelf", "minutes": 5})["pose"] == "stand_browse"
    d = n({"doing": "飞到天花板上", "spot": "ceiling", "pose": "fly", "minutes": "很久"})
    assert d["spot"] in w.spots and d["pose"] in w.poses and d["minutes"] == 5.5     # 没说多久：按这种事一般的时长
    assert n({"doing": "睡觉", "pose": "lie_sleep", "minutes": 99999})["minutes"] == wd.MINUTES[1]
    assert n({"doing": "发呆", "pose": "sit_rest", "minutes": 300})["minutes"] == 25       # 发呆不会一发几个小时
    assert n({"doing": "伸懒腰", "pose": "stand_stretch", "minutes": 30})["minutes"] == 3
    assert n({"doing": "看书", "pose": "sit_read", "minutes": 300})["minutes"] == 300
    assert n({"doing": "看一眼", "pose": "stand_window", "minutes": 0})["minutes"] == wd.MINUTES[0]
    assert n({"spot": "screen_front", "pose": "sit_rest"})["spot"] == "sofa"     # 屏幕前不用来过日子
    assert n({"pose": "sit_read", "book": "《夜航西飞》"})["book"] == "夜航西飞"
    assert "book" not in n({"pose": "sit_read", "book": "不存在的书"})
    assert n({"pose": "sit_rest"})["doing"] == w.poses["sit_rest"]["name"]       # 没说做什么：用姿势的名字
    assert n(None)["pose"] == w.defn["start"]["pose"]


def test_idle_poses_exist_and_have_sensible_lengths():
    d = wd.load_definition()
    for pose in ("sit_chin", "sit_phone", "lie_rest", "lie_phone", "sit_hug", "stand_stretch", "squat_look", "stand_read"):
        assert pose in d["poses"], pose
    assert "lie_rest" in d["spots"]["sofa"]["poses"] and "sit_chin" in d["spots"]["desk"]["poses"]
    for pid, p in d["poses"].items():           # 小事有上限；看书、写东西、睡觉没有
        if pid in ("sit_rest", "sit_chin", "stand_stretch", "squat_look", "stand_window"):
            assert p["max"] <= 45, pid
        if pid in ("sit_read", "sit_write", "lie_sleep"):
            assert "max" not in p, pid
    bad = copy.deepcopy(d)
    bad["poses"]["sit_rest"]["usual"] = [30, 5]
    assert any("usual" in x for x in wd.lint_definition(bad))


def test_lying_awake_sits_up_to_talk(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "无聊了躺一会儿", "pose": "lie_rest", "minutes": 20}})
    w.call("chat")
    assert w.snapshot()["base_pose"] == "sit_rest" and "坐起来转过头" in w.events[-1]["text"]
    assert "醒过来" not in w.events[-1]["text"]


def test_awake_since_from_events(tmp_path):
    w, clk = make(tmp_path)
    assert w.life_context()["awake"] is None
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "打个盹", "pose": "lie_sleep", "minutes": 20}})
    assert w.life_context()["awake"] is None                 # 正睡着
    step(w, clk, 21 * 60)
    decide(w, {"next": {"doing": "起来伸个懒腰", "pose": "stand_stretch", "minutes": 2}})
    assert w.life_context()["awake"] == clk.t


def test_happened_and_tell_become_events_and_urges(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    decide(w, {"happened": "书里写到一只狐狸", "tell": "想跟你说说书里那只狐狸",
               "next": {"doing": "发会儿呆", "spot": "sofa", "pose": "sit_rest", "minutes": 10}})
    m = [e for e in w.events if e["kind"] == "moment"][-1]
    assert m["text"] == "书里写到一只狐狸" and m["tell"] is True and m["mode"] == "live" and m["world"]
    u = w.urges()
    assert len(u) == 1 and u[0]["tell"] == "想跟你说说书里那只狐狸" and u[0]["t"] == clk.t
    assert "想跟你说说书里那只狐狸" in w.prompt_block()        # 聊天时她也记得
    assert "想跟你说说书里那只狐狸" in w.life_context()["urges"]
    w.clear_urges([u[0]["id"]])
    assert w.urges() == []
    for i in range(wd.MAX_URGES + 3):                           # 记太多会忘掉最早的
        w.add_urge(f"念头{i}")
    assert len(w.urges()) == wd.MAX_URGES and w.urges()[-1]["tell"] == f"念头{wd.MAX_URGES + 2}"


def test_reading_progress_book_choice_and_finishing(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "换本书读", "pose": "sit_read", "book": "小王子", "minutes": 60}})
    b = w.state["book"]
    assert b["title"] == "小王子"
    b["page"] = b["pages"] - 1
    clk.t += 120
    w.advance()
    assert "小王子" in w.state["books_done"] and w.state["book"]["page"] < 5
    goal = [e for e in w.events if e["kind"] == "goal"][-1]
    assert "小王子" in goal["text"] and goal["notable"]
    # 读完了是“做着做着遇到的事”：她可以停下来想想
    req = w.take_request()
    assert req["kind"] == "notice" and any("小王子" in x for x in req["notice"])
    w.apply_decision({"happened": "结尾有点难过", "tell": "", "next": None})   # 想了想，接着读
    assert w.state["activity"]["doing"] == "换本书读"
    assert w.state["activity"]["ends"] == pytest.approx(clk.t - 120 + 60 * 60)


def test_switching_books_remembers_the_page(tmp_path):
    w, clk = make(tmp_path)
    first = w.state["book"]["title"]
    step(w, clk, 31 * 60)
    page = w.state["book"]["page"]
    assert page > 20
    decide(w, {"next": {"doing": "读另一本", "pose": "sit_read", "book": "夜航西飞", "minutes": 10}})
    assert w.state["shelf"][first] == pytest.approx(page)
    step(w, clk, 11 * 60)
    decide(w, {"next": {"doing": "接着读原来那本", "pose": "sit_read", "book": first, "minutes": 10}})
    assert w.state["book"]["page"] == pytest.approx(page)


def test_watering_and_tidying_finish_by_rules(tmp_path):
    w, clk = make(tmp_path)
    w.state["needs"]["plant_water"] = 20.0
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "给花浇水", "spot": "plant", "pose": "stand_water", "minutes": 5}})
    assert w.state["needs"]["plant_water"] < 30          # 浇完才算
    step(w, clk, 6 * 60)
    decide(w, {"next": {"doing": "收拾书桌", "pose": "stand_tidy", "minutes": 5}})
    assert w.state["needs"]["plant_water"] == 100.0
    step(w, clk, 6 * 60)
    decide(w, {"next": {"doing": "歇会儿", "pose": "sit_rest", "minutes": 5}})
    assert w.state["needs"]["desk_tidy"] == 100.0


def test_plant_milestones_are_noticed(tmp_path):
    w, clk = make(tmp_path)
    w.state["needs"]["plant_growth"] = 29.999
    clk.t += 60
    w.advance()
    ev = [e for e in w.events if e["kind"] == "moment"][-1]
    assert "新叶子" in ev["text"] and ev["notable"] and ev["mode"] == "live"
    req = w.take_request()
    assert req["kind"] == "notice" and "新叶子" in req["notice"][0]


def test_sleeping_she_does_not_notice(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "睡一觉", "pose": "lie_sleep", "minutes": 480}})
    assert w.sleeping()
    w.state["needs"]["plant_growth"] = 29.999
    clk.t += 60
    w.advance()
    assert any("新叶子" in e["text"] for e in w.events)
    assert w.take_request() is None                      # 睡着了不会被花吵醒；醒来想事情时最近的事里看得到
    assert "新叶子" in w.life_context()["recent"]


def test_model_failure_keeps_current_activity(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    n = len(w.events)
    w.take_request()
    w.decision_failed("RateLimitError: 429")
    assert len(w.events) == n                            # 不编任何事
    assert w.state["activity"]["doing"] == "窝在沙发上看书"
    assert w.state["activity"]["ends"] == pytest.approx(clk.t + wd.RETRY_MIND)
    assert "429" in w.snapshot()["mind"]["error"]
    w.retry_soon()                                       # 设置改了：马上再想
    clk.t += 5
    w.advance()
    decide(w, {"next": {"doing": "看窗外", "pose": "stand_window", "minutes": 5}})
    assert w.snapshot()["mind"]["error"] == ""


def test_decision_during_conversation_waits_until_she_is_done(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    w.take_request()                                     # 她开始想……
    w.call("chat")                                       # ……你来找她了
    w.apply_decision({"next": {"doing": "去浇花", "pose": "stand_water", "minutes": 5}})
    assert w.state["activity"]["doing"] == "窝在沙发上看书" and w.stashed["doing"] == "去浇花"
    w.say("嗯嗯。")
    w.release(delay=0)
    for _ in range(20):
        clk.t += 0.5
        w.tick()
    assert w.live.phase == "living" and w.state["activity"]["doing"] == "去浇花"
    assert any("说完话，她去去浇花" in e["text"] or "说完话，她去" in e["text"] for e in w.events)


def test_no_thinking_while_talking_or_paused(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    w.call("chat")
    assert w.take_request() is None
    w.say("在呢。")
    w.release(delay=0)
    for _ in range(20):
        clk.t += 0.5
        w.tick()
    w.advance()
    assert w.take_request() is not None
    w.decision_failed("x")
    w.configure(life_running=False)
    step(w, clk, wd.RETRY_MIND + 60)
    assert w.take_request() is None


def test_state_persists(tmp_path):
    w, clk = make(tmp_path)
    w.add_urge("想说的事")
    w._save(force=True)
    w2, _ = make(tmp_path, clock=clk)
    assert w2.state["activity"] == w.state["activity"]
    assert w2.urges()[0]["tell"] == "想说的事"
    assert len(w2.events) == len(w.events)


def test_old_state_is_replaced(tmp_path):
    (tmp_path / "world").mkdir(parents=True)
    (tmp_path / "world" / "state.json").write_text(json.dumps({"version": 1, "activity": {"id": "read"}}),
                                                   encoding="utf-8")
    w, _ = make(tmp_path, settle=False)
    assert w.state["version"] == 2 and w.state["activity"]["pose"] in w.poses


def test_v1_room_is_carried_over(tmp_path):
    """上一版（按活动表过日子）的房间：花、书、读到哪接着用，中间没运行的那段重开后回想。"""
    clk = Clock()
    (tmp_path / "world").mkdir(parents=True)
    old = {"version": 1, "seed": 5, "created": T0 - 86400, "last_tick": T0 - 3600, "needs_at": T0 - 3600,
           "needs": {"plant_water": 33.0, "plant_growth": 61.0, "desk_tidy": 40.0},
           "book": {"title": "夜航西飞", "pages": 288, "page": 120.0}, "shelf": {"小王子": 50.0},
           "books_done": ["小王子"], "activity": {"id": "read", "spot": "sofa", "started": 0, "ends": 0, "credited": 0}}
    (tmp_path / "world" / "state.json").write_text(json.dumps(old), encoding="utf-8")
    w = wd.World(tmp_path, clock=clk)
    assert w.state["version"] == 2 and w.state["book"]["page"] == 120 and w.state["needs"]["plant_growth"] == 61
    assert w.state["shelf"] == {"小王子": 50.0} and w.state["books_done"] == ["小王子"]
    w.advance()
    assert w.take_request()["kind"] == "recall"


# ---------------------------------------------------------------- 离线回想

def test_offline_gap_asks_her_to_recall_and_labels_it(tmp_path):
    w, clk = make(tmp_path)
    closed = clk.t
    clk.t += 6 * 3600                 # 关了 6 个小时
    w.advance()
    assert w.recall == [closed, clk.t]
    clk.t += 5
    w.advance()                       # 想好之前房间先不动、不重复问
    req = w.take_request()
    assert req["kind"] == "recall" and req["span"] == [closed, closed + 6 * 3600]
    ctx = w.life_context()
    msgs = life.messages(_Agent(), ctx, req)
    assert "没在运行" in msgs[-1]["content"] and '"away"' in msgs[-1]["content"]
    n = len(w.events)
    w.apply_decision({"away": [{"doing": "读了好久的书", "pose": "sit_read", "minutes": 40, "happened": "读到一片海"},
                               {"doing": "午睡", "pose": "lie_sleep", "minutes": 90}],
                      "next": {"doing": "起来伸个懒腰", "pose": "stand_window", "minutes": 5}})
    new = list(w.events)[n:]
    off = [e for e in new if e["mode"] == "offline_inferred"]
    assert off[0]["kind"] == "offline" and "回想" in off[0]["text"]
    assert [e["text"] for e in off if e["kind"] == "activity"] == ["读了好久的书", "午睡"]
    assert any(e["text"] == "读到一片海" for e in off)
    assert all(closed <= e["t"] <= closed + 6 * 3600 for e in off)
    assert all(e["recorded"] == clk.t for e in off)     # 记录时间是重新打开时，事件时间在没运行那段里
    assert new[-1]["mode"] == "live" and new[-1]["text"] == "起来伸个懒腰"
    assert w.urges() == []                              # 回想的事不会变成“想跟你说”的念头
    assert w.state["book"]["page"] > 20                 # 房间跟着算：读书翻页
    assert "（离线推演）" in w.prompt_block()


def test_offline_recall_failure_is_honest(tmp_path):
    w, clk = make(tmp_path)
    clk.t += 3 * 3600
    w.advance()
    w.take_request()
    w.decision_failed("没设置模型")
    off = [e for e in w.events if e["mode"] == "offline_inferred"]
    assert len(off) == 1 and "没有补算她做了什么" in off[0]["text"]
    assert w.recall is None and w.state["activity"]["doing"] == "窝在沙发上看书"


def test_existing_events_never_rewritten(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    decide(w, {"happened": "有点困", "next": {"doing": "打个盹", "pose": "lie_sleep", "minutes": 20}})
    log = (tmp_path / "world" / "events.jsonl").read_text(encoding="utf-8")
    clk.t += 5 * 3600
    w.advance()
    decide(w, {"away": [{"doing": "睡了很久", "pose": "lie_sleep", "minutes": 200}],
               "next": {"doing": "起床", "pose": "stand_window", "minutes": 5}})
    w2, _ = make(tmp_path, clock=clk)
    clk.t += 3 * 3600
    w2.advance()
    decide(w2, {"away": [], "next": {"doing": "看书", "pose": "sit_read", "minutes": 5}})
    after = (tmp_path / "world" / "events.jsonl").read_text(encoding="utf-8")
    assert after.startswith(log)     # 只往后追加
    times = [json.loads(x)["t"] for x in after.splitlines()]
    assert times == sorted(times)


def test_long_absence_only_last_three_days(tmp_path):
    w, clk = make(tmp_path)
    clk.t += 10 * 86400
    w.advance()
    decide(w, {"away": [{"doing": "看书", "pose": "sit_read", "minutes": 60}],
               "next": {"doing": "看窗外", "pose": "stand_window", "minutes": 5}})
    off = [e for e in w.events if e["kind"] == "offline"]
    assert off and "10 天" in off[0]["text"] and "3 天" in off[0]["text"]


def test_corrupt_state_recovers(tmp_path):
    w, clk = make(tmp_path)
    (tmp_path / "world" / "state.json").write_text("{坏了", encoding="utf-8")
    with open(tmp_path / "world" / "events.jsonl", "a", encoding="utf-8") as f:
        f.write("不是 JSON\n")
    w2, _ = make(tmp_path, clock=clk, settle=False)
    assert w2.state["activity"]["pose"] in w2.poses
    assert len(w2.events) >= 1


# ---------------------------------------------------------------- 问模型的提示词和回答

class _Agent:
    def system_prompt(self, voice=False, query=""):
        return "你是远黛。"


def test_life_prompt_has_room_time_and_rules(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    w.add_urge("想说花的事")
    req = w.take_request()
    msgs = life.messages(_Agent(), w.life_context(), req, {"last_user_at": clk.t - 3600})
    text = msgs[-1]["content"]
    assert msgs[0]["content"] == "你是远黛。" and text.startswith(life.NOTE)
    for s in ("sofa", "sit_read", "lie_sleep", "《小王子》", "窝在沙发上看书", "花的水分", "想说花的事",
              "1 小时前", "只回答一个 JSON", "不要写现实里的事", "大多数时候没什么特别想说的",
              "sit_chin（托着腮", "一般 1–8 分钟，最多 20", "注意力会飘", "别一直重复同一件事", "手机里看到的也是虚构的",
              "姿势只是身体的样子"):
        assert s in text, s
    assert time.strftime("%H:%M", time.localtime(clk.t)) in text


def test_life_parse():
    assert life.parse('{"next": {"doing": "看书"}}') == {"next": {"doing": "看书"}}
    assert life.parse('```json\n{"tell": "", "next": null}\n```') == {"tell": "", "next": None}
    assert life.parse('好的：{"happened": "x", "next": {}} 就这样')["happened"] == "x"
    assert life.parse("我想去看书") is None
    assert life.parse('{"foo": 1}') is None
    assert life.parse("{坏的 json}") is None
    assert life.parse("") is None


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
    w, clk = make(tmp_path)          # 她定了在沙发上看书 30 分钟
    page0 = w.state["book"]["page"]
    step(w, clk, 600)
    took = run_interaction(w, clk, "嗯。")
    assert w.state["activity"]["doing"] == "窝在沙发上看书"
    assert "回去继续窝在沙发上看书" in w.events[-1]["text"] or "转回去继续窝在沙发上看书" in w.events[-1]["text"]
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
    assert s["look"] == "viewer" and s["base_pose"] == w.state["activity"]["pose"]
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
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "睡午觉", "pose": "lie_sleep", "minutes": 60}})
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
    assert w.state["activity"]["doing"] == before["doing"] and len(w.events) == n_events
    assert w.take_request() is None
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
    assert "screen_front" in hello["spots"] and hello["poses"]
    s = w.snapshot()
    json.dumps(s, ensure_ascii=False)
    for k in ("type", "seq", "now", "phase", "spot", "pose", "move", "activity", "closeup", "thinking",
              "speaking", "utterance", "needs", "book", "mind"):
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
    state.mind_every = None                    # 不自动问模型，测试里手动调
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    return {"app": app, "state": state, "tmp": tmp_path}


def test_world_api_settings_and_page(env):
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        assert "远黛的房间" in c.get("/world").text
        r = c.get("/api/world").json()
        assert r["error"] == "" and r["settings"] == {"enabled": True, "closeup": True, "life_running": True, "outing": True}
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


# ---------------------------------------------------------------- 之前记下的小问题

def _talk_until_living(w, clk):
    for _ in range(40):
        clk.t += 0.5
        w.tick()
        if w.live.phase == "living":
            return


def test_pause_overlapping_conversation_counts_once(tmp_path):
    """先跟她说话、说话中途暂停日常、再恢复、再说完：重叠那段只往后推一次。"""
    w, clk = make(tmp_path)
    ends0 = w.state["activity"]["ends"]
    t1 = clk.t
    w.call("chat")                                   # 交流开始（她手上的事暂停）
    clk.t += 100
    w.configure(life_running=False)                  # 交流中暂停日常
    clk.t += 1000
    w.configure(life_running=True)
    clk.t += 50
    w.say("嗯。")
    w.release(delay=0)
    _talk_until_living(w, clk)
    # 应该推后的总时长 = 交流开始到恢复正常的整段（两段暂停的并集），不是两段相加
    assert w.state["activity"]["ends"] == pytest.approx(ends0 + (clk.t - t1), abs=1)


def test_conversation_inside_life_pause_counts_once(tmp_path):
    """日常暂停期间来回说了几句话：恢复日常时只按暂停的时长推后。"""
    w, clk = make(tmp_path)
    ends0 = w.state["activity"]["ends"]
    w.configure(life_running=False)
    t2 = clk.t
    clk.t += 300
    w.call("chat")
    clk.t += 60
    w.say("在呢。")
    w.release(delay=0)
    _talk_until_living(w, clk)
    clk.t += 600
    w.configure(life_running=True)
    assert w.state["activity"]["ends"] == pytest.approx(ends0 + (clk.t - t2), abs=1)


def test_mind_error_not_stale(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 31 * 60)
    w.take_request()
    w.decision_failed("ConnectError")
    snap = w.snapshot()["mind"]
    assert snap["error"] and snap["error_at"] == pytest.approx(clk.t)
    # 你跟她说话、她用模型回答了：模型又接得上了，说完就想，不等满 10 分钟
    w.call("chat")
    clk.t += 3
    w.say("我在呢。")
    w.release(delay=0)
    _talk_until_living(w, clk)
    w.advance()
    assert w.take_request() is not None
    w.decision_failed("ConnectError")
    # 暂停日常：不会再想了，旧的错误不再挂着
    w.configure(life_running=False)
    assert w.snapshot()["mind"]["error"] == ""


def test_prop_follows_protocol_when_turned(tmp_path):
    w, clk = make(tmp_path)                          # 沙发上看书
    assert w.snapshot()["prop"] == "book"
    w.call("window")                                 # 原地转头：书还拿着
    snap = w.snapshot()
    assert snap["phase"] == "turned" and snap["prop"] == "book"
    w.release(delay=0)
    _talk_until_living(w, clk)
    step(w, clk, 31 * 60)
    decide(w, {"next": {"doing": "躺着刷手机", "spot": "sofa", "pose": "lie_phone", "minutes": 30}})
    assert w.snapshot()["prop"] == "phone"
    w.call("window")                                 # 躺着的先坐起来：手机放下
    snap = w.snapshot()
    assert snap["base_pose"] == "sit_rest" and snap["prop"] == ""


# ---------------------------------------------------------------- 整套房子（版本 5）

def test_home_definition_has_rooms_and_metric_spots():
    d = wd.load_definition()
    assert set(d["rooms"]) == {"bedroom", "living", "kitchen", "hall", "closet", "bath"}
    for sid, s in d["spots"].items():
        if sid != wd.SCREEN_SPOT:
            x0, y0, x1, y1 = d["rooms"][s["room"]]["rect"]
            assert x0 <= s["pos"][0] <= x1 and y0 <= s["pos"][1] <= y1, sid
    # 只说姿势时去的地点：睡觉去床上，发呆还是客厅沙发（老的日子接着过）
    assert next(s for s, v in d["spots"].items() if "lie_sleep" in v["poses"]) == "bed"
    assert next(s for s, v in d["spots"].items() if "sit_rest" in v["poses"]) == "sofa"


def test_home_lint_catches_bad_rooms():
    d = copy.deepcopy(wd.load_definition())
    d["spots"]["desk"]["room"] = "garage"
    d["spots"]["bed"]["pos"] = [0.5, 0.5]            # 不在卧室里
    d["rooms"]["bath"]["screen"] = [0.0, 10.0]        # 镜头前的位置不在浴室里
    problems = "；".join(wd.lint_definition(d))
    assert "desk" in problems and "bed" in problems and "bath" in problems


def test_home_rooms_in_hello_and_state(tmp_path):
    w, clk = make(tmp_path)
    hello = wd.WorldHub(w).hello()
    assert hello["protocol"] == 5 and hello["rooms"]["bedroom"]["camera"] == "bedroom_main"
    assert w.snapshot()["room"] == "living"           # 在客厅沙发上看书
    step(w, clk, 30 * 60)
    decide(w, {"next": {"doing": "去梳妆台前擦个面霜", "spot": "vanity", "pose": "sit_vanity", "minutes": 10}})
    s = w.snapshot()
    assert s["room"] == "bedroom" and s["pose"] == "walk"
    # 客厅沙发 → 卧室梳妆台：卧室和客厅之间是墙，要经过厨房、玄关，从卧室门进去（不穿墙、不穿家具）
    path = [tuple(p) for p in s["move"]["path"]]
    assert path[0] == (5.6, 10.45) and path[-1] == (6.1, 3.45)
    assert_walkable(path)
    length = sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1))
    assert s["move"]["end"] - s["move"]["start"] == pytest.approx(0.8 + length / wd.WALK_SPEED, abs=0.01)
    assert s["at"] == {"pos": [6.1, 3.45], "face": 180.0}          # 走到哪、面朝哪（梳妆台的镜子在南边）
    assert w.layout()["kitchen"] == {"rect": [0.0, 6.0, 3.2, 11.0], "camera": "kitchen_main"}
    assert hello["passages"][0]["between"] == ["hall", "bedroom"]


PLAN = yaml.safe_load((wd.PROJECT_ROOT / "design" / "home" / "floorplan.yaml").read_text(encoding="utf-8"))


def _crosses(a, b, c, d) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def assert_walkable(path):
    """路线不穿墙（门的地方可以过）、不穿落地窗、不穿家具（地毯可以踩）。按户型图独立检查，不用 home_nav 自己的判断。"""
    from yuandai.home_nav import _subtract_doors
    doors = [d["at"] for d in PLAN["doors"]]
    walls = [s for w_ in PLAN["walls"] for s in _subtract_doors(w_, doors)]
    walls += [((g["line"][0], g["line"][1]), (g["line"][2], g["line"][3])) for g in PLAN["windows"]]
    segs = list(zip(path, path[1:]))
    for a, b in segs:
        for c, d in walls:
            assert not _crosses(a, b, c, d), f"{a}→{b} 穿过了墙 {c}→{d}"
    furn = [f for items in PLAN["furniture"].values() for f in items if "rug" not in f["id"]]

    def inside(f, x, y):
        if f.get("rect"):
            x0, y0, x1, y1 = f["rect"]
            return x0 < x < x1 and y0 < y < y1
        cx, cy, r = f["circle"]
        return math.hypot(x - cx, y - cy) < r
    for k, (a, b) in enumerate(segs):
        for f in furn:
            # 起点 / 终点本身在家具里（坐在沙发上、躺在床上）：第一段 / 最后一段可以进出这件家具
            if (k == 0 and inside(f, *path[0])) or (k == len(segs) - 1 and inside(f, *path[-1])):
                continue
            n = 40
            for t in range(n + 1):
                x, y = a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n
                assert not inside(f, x, y), f"{a}→{b} 穿过了 {f['id']}"


def test_home_nav_walks_around_walls_glass_and_furniture():
    """家里任意两个地点之间都走得到，路线不穿墙、不穿家具；窗边的地点离玻璃至少半米。"""
    import itertools
    from yuandai import home_nav
    nav = home_nav.load(wd.PROJECT_ROOT / "design" / "home" / "floorplan.yaml")
    d = wd.load_definition()
    pts = {k: tuple(v["pos"]) for k, v in d["spots"].items() if v.get("pos")}
    pts.update({"screen_" + k: tuple(v["screen"]) for k, v in d["rooms"].items()})
    for a, b in itertools.permutations(pts, 2):
        path = nav.route(pts[a], pts[b])
        assert path and path[0] == pts[a] and path[-1] == pts[b], (a, b)
        assert_walkable(path)
    for sid in ("window", "living_window"):
        assert 7.6 - pts[sid][0] >= 0.5
    # 书架 → 窗边：以前直线擦过书桌角；现在绕开
    p = nav.route(pts["bookshelf"], pts["window"])
    assert len(p) >= 3
    assert d["floorplan"] and nav is not None


def test_home_route_goes_through_doors():
    P = [{"between": ["a", "b"], "pos": [1, 0]}, {"between": ["b", "c"], "pos": [2, 1]}, {"between": ["a", "c"], "pos": [0, 5]}]
    assert wd.route((0.5, 0.5), "a", (0.7, 0.2), "a", P) == [(0.5, 0.5), (0.7, 0.2)]          # 同一个房间：直线
    assert wd.route((0.5, 0.5), "a", (2.5, 1.5), "c", P) == [(0.5, 0.5), (1.0, 0.0), (2.0, 1.0), (2.5, 1.5)]  # 近的那条
    assert wd.route((0.5, 4.0), "a", (2.5, 1.5), "c", P)[1] == (0.0, 5.0)                      # 离另一扇门近
    assert wd.route((0, 0), "a", (1, 1), "b", []) == [(0, 0), (1, 1)]                           # 没写门：直线


def test_home_lint_catches_bad_passages():
    d = copy.deepcopy(wd.load_definition())
    d["passages"] = [{"between": ["hall", "bedroom"], "pos": [2.0, 4.0]}]            # 不在分界上
    assert any("passages" in e for e in wd.lint_definition(d))
    d["passages"] = [{"between": ["hall", "bedroom"], "pos": [3.2, 4.15]}]           # 别的房间走不到
    assert any("走不到" in e for e in wd.lint_definition(d))


def test_home_screen_front_is_in_the_room_she_is_in(tmp_path):
    w, clk = make(tmp_path)
    step(w, clk, 30 * 60)
    decide(w, {"next": {"doing": "在厨房泡杯茶", "spot": "kitchen", "pose": "stand_cook", "minutes": 20}})
    clk.t += 60
    w.tick()
    w.call("chat")
    w.say("我跟你说个秘密", gesture="lean_in")
    s = w.snapshot()
    assert s["phase"] == "approaching" and s["spot"] == wd.SCREEN_SPOT and s["room"] == "kitchen"
    # 走到厨房镜头前（不是别的房间）：灶台前 (1.0, 8.6) → (2.9, 7.5)；直线会穿过吧台，要从吧台南头绕过去
    path = [tuple(p) for p in s["move"]["path"]]
    assert path[0] == (1.0, 8.6) and path[-1] == (2.9, 7.5) and len(path) >= 3
    assert all(p[1] < 7.6 - 0.1 or p[0] < 1.8 - 0.1 for p in path[1:-1])          # 拐点在吧台外面
    length = sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1))
    assert 2.195 < length < 3.2
    assert s["move"]["end"] - s["move"]["start"] == pytest.approx(0.8 + length / wd.WALK_SPEED, abs=0.01)


def test_empty_code_fences_are_dropped_from_answers():
    """模型把动作包在代码框里、或者自己吐出空框：聊天里不该留一个空黑框；真的代码框不动。"""
    from yuandai.gestures import split_gesture
    assert split_gesture("图我记着了。\n\n```\n\n```\n") == ("图我记着了。", "")
    assert split_gesture("好呀\n```\n【动作：笑】\n```") == ("好呀", "laugh")
    code = "代码：\n```python\nprint(1)\n```\n结束"
    assert split_gesture(code) == (code, "")
    assert split_gesture("【动作：挥手】\n嗨") == ("嗨", "wave")

"""UE5 里的脸（yuandai/face.py）：Live Link Face 协议、表情和口型、发送线程、和对话/语音/屏幕小世界的衔接。"""
from __future__ import annotations

import json
import math
import socket
import struct
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import face as fc
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app

I = fc.IDX


# ---------------------------------------------------------------- 协议


def _parse_like_iphone_receivers(buf: bytes):
    """照开源的 Live Link Face 解析器（aelzeiny/Live-Link-Face-iPhone-App-Deserialization，按 UE 源码写的）
    独立再写一遍，确认我们发的包和 iPhone 应用发的是同一种格式。"""
    off = 0

    def take(fmt):
        nonlocal off
        v = struct.unpack_from(">" + fmt, buf, off)
        off += struct.calcsize(">" + fmt)
        return v

    def take_str():
        nonlocal off
        (n,) = take("i")
        s = buf[off:off + n].decode("utf8")
        off += n
        return s

    (ver,) = take("B")
    dev, subj = take_str(), take_str()
    frametime = take("ifii")
    (count,) = take("B")
    vals = take(f"{count}f")
    assert off == len(buf)
    return ver, dev, subj, frametime, count, vals


def test_packet_matches_live_link_face_format():
    vals = [0.0] * 61
    vals[I["JawOpen"]] = 0.25
    vals[I["EyeBlinkLeft"]] = 1.0
    vals[I["HeadYaw"]] = -0.1
    pkt = fc.encode_packet(vals, subject="YuanDai", device_id="dev-1", frame=1234)
    ver, dev, subj, ft, count, got = _parse_like_iphone_receivers(pkt)
    assert (ver, dev, subj, count) == (6, "dev-1", "YuanDai", 61)
    assert ft == (1234, 0.0, 60, 1)
    assert got[I["JawOpen"]] == pytest.approx(0.25) and got[I["EyeBlinkLeft"]] == 1.0
    assert got[I["HeadYaw"]] == pytest.approx(-0.1)
    assert len(pkt) == 1 + 4 + 5 + 4 + 7 + 16 + 1 + 61 * 4
    assert pkt[:1] == b"\x06" and pkt[1:5] == b"\x00\x00\x00\x05"     # 网络字节序
    d = fc.decode_packet(pkt)
    assert d["subject"] == "YuanDai" and d["values"]["JawOpen"] == pytest.approx(0.25)
    assert fc.decode_packet(pkt[:-4]) is None and fc.decode_packet(b"\x05" + pkt[1:]) is None
    with pytest.raises(ValueError):
        fc.encode_packet([0.0] * 52)
    assert len(fc.CURVES) == 61 and fc.CURVES[17] == "JawOpen" and fc.CURVES[52] == "HeadYaw"


# ---------------------------------------------------------------- 表情和口型


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(seed=1, **kw):
    clk = Clock()
    return fc.FaceDriver(clock=clk, seed=seed, **kw), clk


def run(d, clk, seconds, each=None):
    rows = []
    for _ in range(int(seconds * 60)):
        clk.t += 1 / 60
        if each:
            each(clk.t)
        rows.append(d.tick())
    return rows


def col(rows, name):
    return [r[I[name]] for r in rows]


def test_idle_she_blinks_and_moves_a_little_but_mouth_stays_closed():
    d, clk = make()
    rows = run(d, clk, 30)
    blink = col(rows, "EyeBlinkLeft")
    blinks = sum(1 for a, b in zip(blink, blink[1:]) if a < 0.9 <= b)
    assert 5 <= blinks <= 16                                      # 大约每 2–6 秒眨一次
    assert sum(b > 0.5 for b in blink) / len(blink) < 0.08        # 大部分时间睁着眼
    assert max(col(rows, "JawOpen")) < 0.01
    yaw = col(rows, "HeadYaw")
    assert 0.005 < max(yaw) - min(yaw) < 0.2                      # 头有微动，但很小
    gaze = [r[I["EyeLookOutLeft"]] + r[I["EyeLookInLeft"]] for r in rows]
    assert max(gaze) > 0.01                                       # 视线会小幅移动


def test_typed_answer_moves_mouth_by_syllables_and_stops():
    d, clk = make()
    d.chat_started()
    run(d, clk, 1)
    text = "你好呀，今天怎么样？"
    d.chat_done(text)
    dur = max(1.5, len(text) / fc.CHARS_PER_SEC)
    rows = run(d, clk, dur + 1.0)
    talking = col(rows, "JawOpen")[: int(dur * 60)]
    assert max(talking) > 0.15
    # 一张一合（不是一直张着）：音节之间会合上一些
    opens = sum(1 for a, b in zip(talking, talking[1:]) if a < 0.08 <= b)
    assert opens >= 5
    assert max(col(rows, "JawOpen")[-20:]) < 0.02                 # 说完了嘴合上
    assert d.status()["state"] == "idle"


def test_syllables_follow_characters_and_punctuation():
    import random
    s = fc.syllables("你好，世界。", 0.0, 3.0, random.Random(0))
    assert len(s) == 4                                            # 四个字
    assert s[0][0] == 0.0 and s[-1][1] == pytest.approx(3.0)
    gap = s[2][0] - s[1][1]                                       # 逗号处停顿
    assert gap > (s[0][1] - s[0][0])
    assert len(fc.syllables("hello world", 0, 1, random.Random(0))) == 3      # 英文按元音
    assert fc.syllables("**", 0, 1, random.Random(0)) == []


def _speech(rate=24000, syll_hz=4.0, amp=12000):
    """像说话的声音：200 Hz 的音，每秒 4 个音节（音量一起一落）。"""
    pos = [0.0]

    def chunk(sec=0.04):
        n = int(rate * sec)
        out = []
        for i in range(n):
            t = pos[0] + i / rate
            env = max(0.0, math.sin(2 * math.pi * syll_hz * t))
            out.append(int(amp * env * math.sin(2 * math.pi * 200 * t)))
        pos[0] += sec
        return struct.pack(f"<{n}h", *out)
    return chunk


def _feed(d, chunk, until):
    sent = [None]

    def each(now):
        if sent[0] is None:
            sent[0] = now
        while sent[0] < now and now < until:
            d.audio(chunk(), 24000)
            sent[0] += 0.04
    return each


def test_voice_mouth_follows_real_audio_and_closes_when_it_stops():
    d, clk = make(lip_delay=0.0)
    d.voice_event({"type": "voice_state", "state": "speaking"})
    stop_at = clk.t + 2.0
    rows = run(d, clk, 2.5, _feed(d, _speech(), stop_at))
    jaw = col(rows, "JawOpen")
    talking = jaw[30:120]
    assert max(talking) > 0.2
    assert sum(1 for a, b in zip(talking, talking[1:]) if a < 0.08 <= b) >= 4      # 跟着音节一张一合
    assert max(jaw[-12:]) < 0.03                    # 声音停了（说完/被打断）0.1 秒多就合上
    assert d.status()["state"] == "speaking"        # 状态还是“说话”，但没声音就不张嘴


def test_lip_delay_moves_the_mouth_later():
    def first_open(delay):
        d, clk = make(lip_delay=delay)
        d.voice_event({"type": "voice_state", "state": "speaking"})
        start = clk.t
        rows = run(d, clk, 1.0, _feed(d, _speech(), start + 1.0))
        return next(i for i, v in enumerate(col(rows, "JawOpen")) if v > 0.05)
    assert first_open(0.3) - first_open(0.0) >= 15      # 0.3 秒 ≈ 18 帧


def test_hissing_sounds_make_a_flatter_mouth():
    import random
    rng = random.Random(3)

    def noise(_sec=0.04):
        n = 960
        return struct.pack(f"<{n}h", *[int(rng.uniform(-9000, 9000)) for _ in range(n)])
    d, clk = make(lip_delay=0.0)
    d.voice_event({"type": "voice_state", "state": "speaking"})
    rows = run(d, clk, 1.0, _feed(d, noise, clk.t + 1.0))
    r = rows[40]
    assert r[I["MouthStretchLeft"]] > 0.15 and r[I["JawOpen"]] < 0.2


def test_states_show_on_her_face():
    d, clk = make()
    idle = run(d, clk, 3)[-1]
    d.chat_started()                                         # 在想
    think = run(d, clk, 3)
    assert max(col(think, "EyeLookUpLeft")) > 0.3            # 视线往上飘
    assert think[-1][I["MouthPressLeft"]] > 0.15             # 抿嘴
    d.voice_event({"type": "voice_state", "state": "hearing"})   # 你在说话：专心听
    hear = run(d, clk, 2)[-1]
    assert hear[I["BrowInnerUp"]] > idle[I["BrowInnerUp"]] + 0.1
    assert hear[I["MouthPressLeft"]] < 0.05
    assert d.status() == {"state": "hearing", "gesture": "", "in_call": True, "sees_you": False, "greeting": False}
    d.voice_event({"type": "call_ended"})
    run(d, clk, 1)
    assert d.status()["state"] == "idle" and not d.status()["in_call"]


def test_long_thinking_sometimes_looks_down_as_if_working():
    d, clk = make(seed=5)
    d.chat_started()
    rows = run(d, clk, 25)
    assert max(col(rows, "EyeLookUpLeft")) > 0.3 and max(col(rows, "EyeLookDownLeft")) > 0.3


@pytest.mark.parametrize("gesture,check", [
    ("laugh", lambda r: r[I["MouthSmileLeft"]] > 0.5 and r[I["CheekSquintLeft"]] > 0.3),
    ("shy", lambda r: r[I["EyeLookDownLeft"]] > 0.3 and r[I["MouthSmileLeft"]] > 0.25),
    ("pout", lambda r: r[I["MouthPucker"]] > 0.4),
    ("wave", lambda r: r[I["MouthSmileLeft"]] > 0.3),
    ("lean_in", lambda r: r[I["MouthSmileLeft"]] > 0.3),
])
def test_her_gestures_become_expressions(gesture, check):
    d, clk = make()
    d.chat_done("嗯", gesture)
    rows = run(d, clk, 1.5)
    assert check(rows[-1])
    assert d.status()["gesture"] == gesture
    run(d, clk, fc.GESTURE_HOLD + 1.5)
    assert d.status()["gesture"] == ""
    assert d.tick()[I["MouthSmileLeft"]] < 0.15                   # 过一会儿表情退回去


def test_voice_gesture_is_held_about_as_long_as_she_speaks():
    d, clk = make()
    d.voice_event({"type": "done", "ok": True, "answer": "哈哈哈，你太逗了吧。", "gesture": "laugh"})
    run(d, clk, 2)
    assert d.status()["gesture"] == "laugh"
    run(d, clk, 10)
    assert d.status()["gesture"] == ""


def test_world_life_looks_away_and_sleeping_closes_eyes():
    d, clk = make()
    d.world_state({"phase": "living", "pose": "sit_read"})
    rows = run(d, clk, 3)
    assert d.status()["state"] == "away" and rows[-1][I["EyeLookDownLeft"]] > 0.2
    d.world_state({"phase": "living", "pose": "lie_sleep"})
    rows = run(d, clk, 3)
    assert min(col(rows, "EyeBlinkLeft")[90:]) > 0.9               # 睡着了一直闭着眼
    d.world_state({"phase": "turned", "pose": "turn_talk"})        # 你叫她：转过来看着你
    rows = run(d, clk, 2)
    assert d.status()["state"] == "idle" and rows[-1][I["EyeBlinkLeft"]] < 0.5
    d.world_state(None)                                            # 小世界关了
    assert d.status()["state"] == "idle"


def test_head_motion_setting_scales_and_can_turn_off_head():
    d, clk = make(head_motion=0.0)
    d.chat_started()
    rows = run(d, clk, 5)
    assert all(abs(r[I[k]]) < 1e-9 for r in rows for k in ("HeadYaw", "HeadPitch", "HeadRoll"))


def test_values_stay_in_range():
    d, clk = make()
    d.voice_event({"type": "voice_state", "state": "speaking"})
    d.chat_done("哈哈哈哈哈哈", "laugh")
    for r in run(d, clk, 3, _feed(d, _speech(amp=32000), clk.t + 3)):
        assert all(0.0 <= v <= 1.0 for v in r[:52]) and all(-0.6 <= v <= 0.6 for v in r[52:])


# ---------------------------------------------------------------- 发送


def _listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(3)
    return s


def test_sender_streams_about_60_packets_a_second():
    rx = _listener()
    port = rx.getsockname()[1]
    d = fc.FaceDriver()
    s = fc.FaceSender(d, "127.0.0.1", port, "Test")
    s.start()
    try:
        got = [fc.decode_packet(rx.recvfrom(4096)[0])]
        t0 = time.monotonic()
        while time.monotonic() - t0 < 0.5:
            got.append(fc.decode_packet(rx.recvfrom(4096)[0]))
    finally:
        s.stop()
        rx.close()
    assert all(p is not None and p["subject"] == "Test" for p in got)
    assert 15 <= len(got) <= 45
    assert not s.running and s.status()["sent"] >= len(got)


def test_sender_reports_bad_address(monkeypatch):
    import socket

    def unresolved(*args):
        raise socket.gaierror("no such host")

    monkeypatch.setattr(socket, "getaddrinfo", unresolved)
    s = fc.FaceSender(fc.FaceDriver(), "no-such-host.invalid", 11111)
    s.start()
    for _ in range(100):
        if not s.running:
            break
        time.sleep(0.05)
    assert not s.running and "地址不对" in s.status()["error"]


# ---------------------------------------------------------------- 接进远黛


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
    state.mind_every = None
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    yield {"app": app, "state": state, "tmp": tmp_path}
    if state.face_sender is not None:
        state.face_sender.stop()


def _setup_model(c, tmp):
    c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                  "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                  "working_dir": str(tmp / "work"), "temperature": 0.3,
                                  "permissions": {"allow_shell": False}})


def test_avatar_settings_start_stop_and_test(env):
    st = env["state"]
    rx = _listener()
    port = rx.getsockname()[1]
    try:
        with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
            r = c.get("/api/avatar").json()
            assert r["settings"] == {"enabled": False, "host": "127.0.0.1", "port": 11111, "body_port": 11112,
                                     "subject": "YuanDai",
                                     "lip_delay_ms": 80, "head_motion": 1.0}
            assert r["sender"]["running"] is False and st.face_sender is None
            assert c.post("/api/avatar/test").status_code == 409          # 没打开时不能试
            r = c.post("/api/avatar/settings", json={"enabled": True, "port": port, "subject": "Yuan Dai!",
                                                     "lip_delay_ms": 5000, "head_motion": 0.5}).json()
            assert r["settings"]["subject"] == "YuanDai"                  # 名字里的空格和怪字符去掉
            assert r["settings"]["lip_delay_ms"] == 1000                  # 超出范围的截到范围内
            assert st.face.lip_delay == 1.0 and st.face.head_motion == 0.5
            p = fc.decode_packet(rx.recvfrom(4096)[0])
            assert p["subject"] == "YuanDai"
            r = c.post("/api/avatar/test").json()                         # 让她笑着说一句
            assert r["face"]["state"] == "speaking" and r["face"]["gesture"] == "laugh"
            assert r["sender"]["running"] and r["sender"]["target"] == f"127.0.0.1:{port}"
            # 存下来了，重启后接着发
            st2 = AppState(config_path=st.config_path, env_path=st.env_path, local_path=st.local_path, environ={})
            assert st2.face_sender is not None and st2.face_sender.port == port
            st2.face_sender.stop()
            st2.world_hub.stop()
            r = c.post("/api/avatar/settings", json={"enabled": False}).json()
            assert r["sender"]["running"] is False and st.face_sender is None
    finally:
        rx.close()


def test_chat_drives_her_face_and_gesture_prompt_without_world(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        _setup_model(c, env["tmp"])
        c.post("/api/world/settings", json={"enabled": False})            # 只开 UE5 形象，不开屏幕小世界
        c.post("/api/avatar/settings", json={"enabled": True, "port": 9})
        seen = {}

        class Spy(MockLLM):
            def chat(self, messages, tools=None, **kw):
                seen["system"] = messages[0]["content"]
                seen["state"] = st.face.status()["state"]
                return super().chat(messages, tools, **kw)

        st.agent.llm = Spy([{"role": "assistant", "content": "【动作：害羞】\n哪有，你别夸我啦。", "tool_calls": []}])
        with c.stream("POST", "/api/chat", json={"message": "你真可爱"}) as r:
            events = [json.loads(x[6:]) for x in r.iter_lines() if x.startswith("data: ")]
        assert events[-1]["answer"] == "哪有，你别夸我啦。" and events[-1]["gesture"] == "shy"
        assert seen["state"] == "thinking"                                # 回答前：在想
        assert "【动作：X】" in seen["system"] and "凑近" not in seen["system"]
        assert "屏幕小世界" not in seen["system"]
        f = st.face.status()
        assert f["state"] == "speaking" and f["gesture"] == "shy"         # 回答出来：说着话、害羞
        c.post("/api/avatar/settings", json={"enabled": False})
        st.agent.llm = Spy([{"role": "assistant", "content": "好的。", "tool_calls": []}])
        with c.stream("POST", "/api/chat", json={"message": "嗯"}) as r:
            list(r.iter_lines())
        assert "【动作：X】" not in seen["system"]                         # 都关着：不提动作


def test_world_state_reaches_her_face(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765"):
        hub = st.world_hub
        hub.world.call("window")
        hub.push_if_changed()
        assert st.face.world["phase"] == "turned"
        st._reload_world({"world": {"enabled": False}}, st.settings)       # 关掉小世界
        assert st.face.world == {"phase": "", "pose": ""}
        hub.world.seq += 1
        hub.push_if_changed()
        assert st.face.world == {"phase": "", "pose": ""}                  # 关着时不跟


def test_settings_page_has_avatar_card(env):
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        html = c.get("/").text
        assert 'id="avatar-card"' in html and "docs/UE5.md" in html
        js = c.get("/static/app.js").text
        assert "/api/avatar/settings" in js and "/api/avatar/test" in js

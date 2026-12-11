"""摄像头（camera.py）、Windows Hello（hello.py），以及它们和远黛的衔接：你在不在、UE5 里的她看着你、重要操作要确认。"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import camera as cam
from yuandai import face as fc
from yuandai import hello as hl
from yuandai.server import AppState, create_app

FIXTURE = Path(__file__).parent / "fixtures" / "face.jpg"
I = fc.IDX


# ---------------------------------------------------------------- 找脸（真的 YuNet 模型）


def test_model_file_is_the_reviewed_one():
    import hashlib
    assert hashlib.sha256(cam.MODEL_PATH.read_bytes()).hexdigest() == \
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
    assert "BSD 3-Clause" in (cam.MODEL_PATH.parent / "YUNET_LICENSE.txt").read_text(encoding="utf-8")


def test_detector_finds_a_real_face_in_color_and_infrared_like_gray():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    d = cam.Detector()
    img = cv2.imread(str(FIXTURE))
    faces = d.detect(img)
    assert len(faces) == 1
    f = faces[0]
    assert 0.05 < f.x < 0.5 and -0.6 < f.y < 0.2       # 测试图里人坐在画面中间偏右、偏上
    assert 0.15 < f.size < 0.5 and f.looking and f.score > 0.8
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)        # 红外摄像头给的是灰度图
    g = d.detect(gray)
    assert len(g) == 1 and abs(g[0].x - f.x) < 0.05
    assert d.detect(cv2.flip(img, 1))[0].x < -0.05      # 左右翻过来，位置也反过来
    assert d.detect(np.zeros((480, 640, 3), np.uint8)) == []
    assert d.detect(np.full((480, 640), 128, np.uint8)) == []


# ---------------------------------------------------------------- 你在不在


def F(x=0.0, y=0.0, size=0.3, looking=True):
    return cam.Face(x=x, y=y, size=size, score=0.9, looking=looking)


def test_presence_needs_a_few_frames_and_tolerates_short_gaps():
    t = PresenceClock()
    p = cam.PresenceTracker(t)
    assert p.feed([F()], t.tick(0.125)) == []                # 一帧不算（一闪而过）
    assert p.feed([], t.tick(0.125)) == []
    assert p.feed([F()], t.tick(0.125)) == []
    assert p.feed([F(0.5, 0.1)], t.tick(0.125)) == [("arrived", 0.0)]
    s = p.state
    assert s.present and s.since == t.now and s.looking
    for _ in range(int((cam.AWAY_AFTER - 1) / 0.5)):          # 低头看手机：脸暂时找不到，还算在
        assert p.feed([], t.tick(0.5)) == []
    assert p.state.present
    p.feed([F(0.5, 0.1)], t.tick(0.5))
    ev = []
    for _ in range(int(cam.AWAY_AFTER / 0.5) + 2):
        ev += p.feed([], t.tick(0.5))
    assert len(ev) == 1 and ev[0][0] == "left" and ev[0][1] > 15
    assert not p.state.present and p.state.viewer is None
    left_at = p.left_at
    t.tick(600)
    p.feed([F()], t.tick(0.125))
    assert p.feed([F()], t.tick(0.125)) == [("arrived", pytest.approx(t.now - left_at))]
    assert p.state.away_for > 600


def test_viewer_position_is_smoothed():
    t = PresenceClock()
    p = cam.PresenceTracker(t)
    p.feed([F(0.0)], t.tick(0.1))
    p.feed([F(0.0)], t.tick(0.1))
    p.feed([F(1.0)], t.tick(0.1))                          # 突然跳一下（误检）只挪一部分
    assert 0.2 < p.state.viewer[0] < 0.5
    for _ in range(10):
        p.feed([F(1.0)], t.tick(0.1))
    assert p.state.viewer[0] > 0.95
    p.feed([F(-0.5, size=0.1), F(0.6, size=0.4)], t.tick(0.1))   # 好几张脸：跟离屏幕最近（最大）的那张
    p.feed([F(-0.5, size=0.1), F(0.6, size=0.4)], t.tick(0.1))
    assert p.state.viewer[0] > 0.6


def test_lost_camera_means_not_present():
    t = PresenceClock()
    p = cam.PresenceTracker(t)
    p.feed([F()], t.tick(0.1))
    p.feed([F()], t.tick(0.1))
    p.lost()
    assert not p.state.present and p.left_at == t.now


class PresenceClock:
    def __init__(self):
        self.now = 10_000.0

    def __call__(self):
        return self.now

    def tick(self, dt):
        self.now += dt
        return self.now


# ---------------------------------------------------------------- 看着的线程（假摄像头、假时钟）


class FakeSource:
    def __init__(self, kind, script, log):
        self.kind, self.script, self.log = kind, script, log
        log.append(("open", kind))

    def read(self):
        return self.script(self.kind)

    def close(self):
        self.log.append(("close", self.kind))


class Frame:
    """假画面：只有亮度，和“有没有脸”。"""
    ndim = 3

    def __init__(self, bright, face):
        self.bright, self.face = bright, face

    def mean(self):
        return self.bright


class FakeDetector:
    def detect(self, frame):
        return [F(0.4, -0.1)] if frame.face else []


def make_watcher(source="auto", script=None, ir_ok=True, steps=200, rgb_ok=True, **kw):
    clk = PresenceClock()
    log, events, viewers = [], [], []
    w = None

    def open_rgb():
        if not rgb_ok:
            raise OSError("打不开摄像头 0")
        return FakeSource("rgb", script, log)

    def open_ir():
        if not ir_ok:
            raise OSError("这台电脑上没找到红外摄像头")
        return FakeSource("ir", script, log)

    n = [0]

    def sleep(sec):
        clk.now += max(sec, 0.01)
        n[0] += 1
        if n[0] >= steps:
            w._stop.set()
        return w._stop.is_set()

    w = cam.CameraWatcher(source, on_event=lambda k, s: events.append((k, round(s))), on_viewer=viewers.append,
                          open_rgb=open_rgb, open_ir=open_ir, detector=kw.pop("detector", FakeDetector()),
                          clock=clk, sleep=sleep, **kw)
    w.thread = threading.current_thread()     # 让 running / presence() 当它在跑（直接在这个线程里调 _run）
    return w, clk, log, events, viewers


def test_watcher_reports_arrival_position_and_status():
    w, clk, log, events, viewers = make_watcher(script=lambda k: Frame(120, True), steps=20)
    w._run()
    assert events == [("arrived", 0)]
    assert viewers[0] is None and viewers[-1] == pytest.approx((0.4, -0.1))
    st = w.status()
    assert st["source"] == "rgb" and st["present"] and st["face"] and st["brightness"] == 120 and st["fps"] > 5
    assert w.presence().present
    assert log == [("open", "rgb")]


def test_watcher_mirror_flips_left_and_right():
    w, *_, viewers = make_watcher(script=lambda k: Frame(120, True), steps=10, mirror=True)
    w._run()
    assert viewers[-1][0] == pytest.approx(-0.4)


def test_auto_switches_to_infrared_in_the_dark_and_back_when_light_returns():
    light = {"on": True}
    w, clk, log, events, viewers = make_watcher(
        script=lambda k: Frame(150 if (k == "ir" or light["on"]) else 10, k == "ir" or light["on"]), steps=4000)
    real_switch = w._maybe_switch
    calls = {"n": 0}

    def switch(now):
        calls["n"] += 1
        if calls["n"] == 30:
            light["on"] = False          # 关灯
        if calls["n"] == 2000:           # 约 4 分钟后开灯（中间两分钟时看过一眼普通摄像头，还暗着）
            light["on"] = True
        if calls["n"] == 3500:
            w._stop.set()
        real_switch(now)
    w._maybe_switch = switch
    w._run()
    opened = [k for a, k in log if a == "open"]
    assert opened[:2] == ["rgb", "ir"]                 # 暗了 → 红外
    assert opened[-1] == "rgb" and w.cur.kind == "rgb"  # 开灯后（两分钟看一眼）换回普通摄像头
    assert opened[2] == "rgb" and len(opened) >= 4 and opened.count("ir") == 1   # 中间每两分钟看一眼：还暗着就关掉、继续用红外
    assert log[log.index(("open", "rgb"), 2) + 1] == ("close", "rgb")


def test_auto_without_infrared_stays_on_rgb_and_says_why():
    w, clk, log, *_ = make_watcher(script=lambda k: Frame(10, False), ir_ok=False, steps=200)
    w._run()
    assert w.cur.kind == "rgb" and "没找到红外" in w.status()["ir_error"]
    assert [k for a, k in log if a == "open"].count("rgb") == 2


def test_auto_uses_infrared_when_there_is_no_rgb_camera():
    w, *_ = make_watcher(script=lambda k: Frame(150, True), rgb_ok=False, steps=10)
    w._run()
    assert w.cur.kind == "ir" and not w.error


def test_camera_errors_are_reported_and_presence_falls_back():
    w, *_ = make_watcher(source="rgb", rgb_ok=False)
    w._run()
    assert "打不开摄像头" in w.status()["error"] and w.presence() is None

    def broken(k):
        raise OSError("摄像头没有画面了")
    w, clk, log, events, viewers = make_watcher(script=broken)
    w._run()
    assert "没有画面" in w.error and viewers[-1] is None and w.presence() is None and ("close", "rgb") in log

    class NoCV:
        def detect(self, frame):
            raise ImportError("No module named cv2")
    w, *_ = make_watcher(script=lambda k: Frame(100, True), detector=None)
    w.detector = None
    orig = cam.Detector
    cam.Detector = lambda: NoCV.detect(None, None)
    try:
        w._run()
    finally:
        cam.Detector = orig
    assert "安装摄像头组件" in w.error


def test_watcher_thread_starts_and_stops_and_snapshot_is_a_jpeg():
    cv2 = pytest.importorskip("cv2")
    img = cv2.imread(str(FIXTURE))

    class Src:
        kind = "rgb"

        def read(self):
            time.sleep(0.01)
            return img

        def close(self):
            pass
    w = cam.CameraWatcher("rgb", open_rgb=Src)
    w.start()
    try:
        for _ in range(200):
            if w.presence() is not None and w.presence().present:
                break
            time.sleep(0.02)
        assert w.presence().present and w.running
        jpg = w.snapshot_jpeg()
        assert jpg[:2] == b"\xff\xd8" and len(jpg) > 2000
    finally:
        w.stop()
    assert not w.running and w.presence() is None


# ---------------------------------------------------------------- UE5 里的她看着你


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def run_face(d, clk, secs):
    rows = []
    for _ in range(int(secs * 60)):
        clk.t += 1 / 60
        rows.append(d.tick())
    return rows


def test_her_eyes_follow_where_you_sit():
    clk = Clock()
    d = fc.FaceDriver(clock=clk, seed=2)
    d.viewer((0.8, 0.0))                                      # 你在画面右边 = 她的右手边
    r = run_face(d, clk, 2)[-1]
    assert r[I["EyeLookOutRight"]] > 0.3 and r[I["EyeLookInLeft"]] > 0.3 and r[I["EyeLookOutLeft"]] < 0.05
    assert r[I["HeadYaw"]] < -0.05
    d.viewer((-0.8, 0.6))                                     # 左边、偏下
    r = run_face(d, clk, 2)[-1]
    assert r[I["EyeLookOutLeft"]] > 0.3 and r[I["EyeLookDownLeft"]] > 0.1
    assert d.status()["sees_you"]
    d.chat_started()                                          # 在想的时候视线照样往上飘，不盯着你
    rows = run_face(d, clk, 3)
    assert max(r[I["EyeLookUpLeft"]] for r in rows) > 0.3
    d.chat_done("嗯", "shy")                                  # 害羞时低头，不看你
    r = run_face(d, clk, 1)[-1]
    assert r[I["EyeLookDownLeft"]] > 0.3
    d.viewer(None)
    assert not d.status()["sees_you"]


def test_when_you_come_back_she_looks_up_and_smiles():
    clk = Clock()
    d = fc.FaceDriver(clock=clk, seed=3)
    d.world_state({"phase": "living", "pose": "sit_read"})   # 在房间里看书，低着头
    run_face(d, clk, 3)
    d.viewer((0.0, 0.0))
    away = run_face(d, clk, 1)[-1]
    assert away[I["EyeLookDownLeft"]] > 0.2                  # 只是坐着时她照样做自己的事
    d.greet()
    r = run_face(d, clk, 1.0)[-1]
    assert d.status()["greeting"]
    assert r[I["MouthSmileLeft"]] > 0.25 and r[I["EyeLookDownLeft"]] < 0.1
    after = run_face(d, clk, 3)[-1]
    assert not d.status()["greeting"] and after[I["EyeLookDownLeft"]] > 0.2 and after[I["MouthSmileLeft"]] < 0.15


def test_seeing_you_already_there_is_a_softer_smile_than_you_coming_back():
    clk = Clock()
    d = fc.FaceDriver(clock=clk, seed=3)
    d.viewer((0.0, 0.0))
    run_face(d, clk, 1)
    d.greet("first")                       # 摄像头刚打开时你本来就在：看向你、轻轻笑一下
    soft = run_face(d, clk, 1.0)[-1]
    assert d.status()["greeting"] and 0.1 < soft[I["MouthSmileLeft"]] < 0.25
    run_face(d, clk, 1.5)
    assert not d.status()["greeting"]      # 比“回来了”短
    d.greet("back")
    big = run_face(d, clk, 1.0)[-1]
    assert big[I["MouthSmileLeft"]] > soft[I["MouthSmileLeft"]] + 0.08


# ---------------------------------------------------------------- Windows Hello


def test_hello_async_operation_iid_matches_windows_sdk():
    assert hl.IID_ASYNC_RESULT == "fd596ffd-2318-558f-9dbe-d21df43764a5"
    # 文档里的另一个已知值：IAsyncOperation<Boolean>
    assert hl.pinterface_iid("pinterface({9fc2b0bb-e446-44e2-aa61-9cab8f636af2};b1)") == \
        "cdb5efb3-5788-509d-9be1-71ccb8a3362a"


def test_hello_results_and_fallback(monkeypatch):
    h = hl.WindowsHello()
    if sys.platform != "win32":
        assert h.verify("x") == (False, "只有 Windows 上能用 Windows Hello")
        assert h.availability()[0] is False
    monkeypatch.setattr(hl.sys, "platform", "win32")
    monkeypatch.setattr(hl, "_verify_for_window", lambda m: 0)
    assert h.verify("远黛：试一下") == (True, "确认是你")
    monkeypatch.setattr(hl, "_verify_for_window", lambda m: 6)
    assert h.verify("x") == (False, "你取消了")

    def no_interop(m):
        raise hl._NoInterop("0x80004002")
    monkeypatch.setattr(hl, "_verify_for_window", no_interop)
    monkeypatch.setattr(hl, "_verify_plain", lambda m: 2)        # 老版本 Windows：退回普通的接口
    ok, why = h.verify("x")
    assert not ok and "还没设置 Windows Hello" in why

    def boom(m):
        raise OSError("RequestVerificationForWindowAsync 失败（0x80070005）")
    monkeypatch.setattr(hl, "_verify_for_window", boom)
    ok, why = h.verify("x")
    assert not ok and "0x80070005" in why


# ---------------------------------------------------------------- 接进远黛


def fake_model(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": []})


class FakeWatcher:
    def __init__(self, c):
        self.source, self.index, self.mirror = c["source"], c["index"], c["mirror"]
        self.started = self.stopped = False
        self.p = cam.Presence()
        self.error = ""

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def presence(self):
        return self.p

    def status(self):
        return {"running": True, "source": "rgb", "error": "", "frames": 5, "fps": 8.0, "brightness": 100,
                "face": self.p.present, "present": self.p.present, "present_since": self.p.since, "looking": True,
                "viewer": None, "ir_error": ""}

    def snapshot_jpeg(self):
        return b"\xff\xd8fake"


class FakeHello:
    def __init__(self):
        self.answers: list[tuple[bool, str]] = []
        self.asked: list[str] = []

    def availability(self, refresh=False):
        return True, "可以用"

    def verify(self, message):
        self.asked.append(message)
        return self.answers.pop(0) if self.answers else (False, "你取消了")


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfgp = tmp_path / "config.yaml"
    cfgp.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfgp, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    state.camera_factory = FakeWatcher
    state.hello = FakeHello()
    app = create_app(state, transport=httpx.MockTransport(fake_model))
    yield {"app": app, "state": state, "tmp": tmp_path}


def _settings_body(tmp, shell=False):
    return {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/", "model": "deepseek-chat",
            "api_key": "sk-good-key-1234", "working_dir": str(tmp / "work"), "temperature": 0.3,
            "permissions": {"allow_shell": shell}}


def test_camera_settings_and_presence(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        r = c.get("/api/camera").json()
        assert r["settings"] == {"enabled": False, "source": "auto", "index": 0, "mirror": False}
        assert st.camera is None and c.get("/api/camera/snapshot").status_code == 404
        st.touch_presence("chat:a", True)
        page_since = st.present_since()
        assert page_since is not None                          # 没开摄像头：按网页判断

        r = c.post("/api/camera/settings", json={"enabled": True, "source": "ir", "index": 42}).json()
        assert r["settings"] == {"enabled": True, "source": "ir", "index": 9, "mirror": False}
        w = st.camera
        assert isinstance(w, FakeWatcher) and w.started and w.source == "ir"
        assert st.present_since() is None                      # 网页开着，但摄像头没看到人
        assert st.share_ctx()["camera_absent"] is True
        st.sharer.pending = lambda now=None: [{"id": "u1", "t": time.time(), "tell": "窗外下雨了"}]
        assert "摄像头没看到你" in st.sharer.blocked(st.share_ctx())
        w.p = cam.Presence(present=True, since=time.time() + 5)
        assert st.present_since() == w.p.since                 # 两样都在：取晚的那个
        st.drop_presence("chat:a")
        assert st.present_since() is None                      # 人在，但远黛的页面没开着
        assert c.get("/api/camera/snapshot").content == b"\xff\xd8fake"

        c.post("/api/camera/settings", json={"mirror": True})  # 改设置：重开
        assert w.stopped and st.camera is not w and st.camera.mirror
        st.face.viewer((0.3, 0.0))
        c.post("/api/camera/settings", json={"enabled": False})
        assert st.camera is None and not st.face.status()["sees_you"]


def test_every_return_counts_and_she_knows_how_long(env):
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765"):
        st.face.viewer((0.0, 0.0))
        st._camera_event("arrived", 25)                # 离开一会儿也算（没有最短时间）
        assert st.back_note() == "他刚回到电脑前（离开了不到一分钟）" and st.back_pending()
        assert st.face.status()["greeting"]            # UE5 里抬头笑一下
        st._camera_event("arrived", 40 * 60)
        assert st.back_note() == "他刚回到电脑前（离开了大约 40 分钟）"
        assert st.back_note(time.time() + 300) == ""   # 两分钟以后就不算“刚回来”了
        st._camera_event("arrived", 5 * 3600)
        assert "大约 5 小时" in st.back_note()
        st._camera_event("arrived", 3 * 86400)
        assert "大约 3 天" in st.back_note()
        msgs = st.sharer.messages(st.agent, [{"id": "u1", "t": time.time() - 600, "tell": "窗外下雨了"}],
                                  time.time(), st.back_note())
        assert "他刚回到电脑前（离开了大约 3 天），现在没有在跟你说话" in msgs[-1]["content"]
        assert "可以自然地先打个招呼" in msgs[-1]["content"] and "窗外下雨了" in msgs[-1]["content"]
        msgs = st.sharer.messages(st.agent, [{"id": "u1", "t": time.time() - 600, "tell": "窗外下雨了"}], time.time())
        assert "他刚回到远黛的页面" in msgs[-1]["content"] and "打个招呼" not in msgs[-1]["content"]


def _here(st, away):
    """远黛的页面开着、摄像头看到你刚回来（离开了 away 秒）、她在房间里做自己的事。"""
    st.touch_presence("chat:t", True)
    st.presence["chat:t"]["since"] -= 120
    st.camera.p = cam.Presence(present=True, since=time.time() - 10)
    st.sharer.last_user_at = time.time() - 3600
    st.sharer.next_try = 0
    st._camera_event("arrived", away)


def test_she_reacts_once_to_each_return_even_with_nothing_to_tell(env):
    from yuandai.models import MockLLM
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", json=_settings_body(env["tmp"]))
        c.post("/api/camera/settings", json={"enabled": True})
        assert st.world_hub.world.urges() == [] and st.world_hub.world.live.phase == "living"
        st.touch_presence("chat:t", True)
        st.presence["chat:t"]["since"] -= 120
        st.camera.p = cam.Presence(present=True, since=time.time() - 10)
        assert "没有特别想" in st.share_once()["reason"]          # 一直坐着、没有想说的事：不说

        _here(st, 2 * 3600)
        st.agent.llm = MockLLM([{"role": "assistant", "content": "【动作：挥手】\n回来啦，去了挺久呀。", "tool_calls": []}])
        r = st.share_once()
        assert r["outcome"] == "said" and r["text"] == "回来啦，去了挺久呀。" and r["gesture"] == "wave"
        prompt = st.agent.llm.calls[0][-1]["content"]
        assert "他刚回到电脑前（离开了大约 2 小时）" in prompt and "要不要跟他打个招呼" in prompt
        assert "摄像头" in prompt and "不要提“程序”“提示”“摄像头”" in prompt
        assert st.agent.history[-1]["content"] == "回来啦，去了挺久呀。"
        rec = c.get("/api/world/shares").json()["records"][-1]
        assert rec["back"] == "他刚回到电脑前（离开了大约 2 小时）" and rec["about"] == []
        assert "没有特别想" in st.share_once()["reason"]          # 一次回来只反应一次

        w = st.world_hub.world
        w.release(0)
        w.tick(time.time() + 600)                                  # 说完了，她回去做自己的事
        assert w.live.phase == "living"
        st.note_user()                                             # 你回了她（不然算她说了没人回）
        _here(st, 30)                                              # 离开半分钟：也问她，她可以不说
        st.agent.llm = MockLLM([{"role": "assistant", "content": "【不说】", "tool_calls": []}])
        r = st.share_once()
        assert r["outcome"] == "skipped", r
        assert "不到一分钟" in st.agent.llm.calls[0][-1]["content"]
        assert c.get("/api/world/shares").json()["records"][-1]["back"].endswith("（离开了不到一分钟）")
        assert "没有特别想" in st.share_once()["reason"]


def test_hello_guards_separate_permissions_save(env):
    st, h = env["state"], env["state"].hello
    body = {"permissions": {"allow_shell": True, "allow_skill_scripts": False,
                            "allow_read_outside_root": False, "allow_write_outside_root": False},
            "verify": True, "stall_minutes": 10, "evolve_rate": "fast"}
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        h.answers = [(True, "确认是你")]
        assert c.post("/api/hello/settings", json={"enabled": True}).status_code == 200
        before = st.local_path.read_bytes()
        denied = c.post("/api/permissions/settings", json=body)
        assert denied.status_code == 403 and st.local_path.read_bytes() == before
        assert st.settings.allow_shell is False
        h.answers = [(True, "确认是你")]
        allowed = c.post("/api/permissions/settings", json=body)
        assert allowed.status_code == 200 and st.settings.allow_shell is True
        assert h.asked[-1] == "远黛：放宽权限：允许运行命令"


def test_hello_guards_important_actions(env):
    st, h = env["state"], env["state"].hello
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/settings", json=_settings_body(env["tmp"], shell=True)).status_code == 200
        assert h.asked == []                                       # 没打开：不弹
        c.post("/api/settings", json=_settings_body(env["tmp"], shell=False))

        r = c.post("/api/hello/settings", json={"enabled": True})   # 打开要先确认一次（确认它能用）
        assert r.status_code == 403 and "你取消了" in r.json()["detail"]
        assert c.get("/api/hello").json()["settings"]["enabled"] is False
        h.answers = [(True, "确认是你")]
        assert c.post("/api/hello/settings", json={"enabled": True}).json()["settings"]["enabled"] is True
        assert h.asked[-1] == "远黛：打开重要操作的 Windows Hello 确认"

        n = len(h.asked)
        r = c.post("/api/settings", json=_settings_body(env["tmp"], shell=True))      # 放宽权限：没通过就不改
        assert r.status_code == 403 and "没有放宽权限：允许运行命令" in r.json()["detail"]
        assert st.settings.allow_shell is False and h.asked[-1] == "远黛：放宽权限：允许运行命令"
        h.answers = [(True, "确认是你")]
        assert c.post("/api/settings", json=_settings_body(env["tmp"], shell=True)).status_code == 200
        assert st.settings.allow_shell is True
        asked = len(h.asked)
        c.post("/api/settings", json=_settings_body(env["tmp"], shell=True))      # 没放宽（只是再保存）：不弹
        c.post("/api/settings", json=_settings_body(env["tmp"], shell=False))     # 收紧：不弹
        assert len(h.asked) == asked and asked == n + 2

        r = c.post("/api/skills-install", json={"url": "https://github.com/anthropics/skills"})
        assert r.status_code == 403 and h.asked[-1] == "远黛：从网上安装技能"
        r = c.post("/api/improve/proposals/nope/approve")
        assert r.status_code == 403 and "工作心得" in h.asked[-1]
        h.answers = [(True, "确认是你")]
        assert c.post("/api/improve/proposals/nope/approve").status_code == 404   # 通过了才往下走
        r = c.post("/api/mcp/config", json={"text": '{"mcpServers": {}}'})
        assert r.status_code == 403 and "外部服务" in h.asked[-1]
        asked = len(h.asked)
        assert c.post("/api/mcp/config", json={"text": ""}).status_code == 200   # 没改：不弹
        assert len(h.asked) == asked

        r = c.post("/api/hello/settings", json={"enabled": False})   # 关掉也要确认（不然一关就绕过了）
        assert r.status_code == 403 and c.get("/api/hello").json()["settings"]["enabled"] is True
        h.answers = [(True, "确认是你")]
        assert c.post("/api/hello/settings", json={"enabled": False}).json()["settings"]["enabled"] is False
        h.answers = [(False, "试了太多次没通过")]
        r = c.post("/api/hello/test").json()
        assert r["ok"] is False and r["message"] == "试了太多次没通过" and r["available"] is True


def test_camera_install_uses_the_shared_installer(env, monkeypatch):
    from yuandai import voice_install as vi
    seen = {}

    def fake_install(log, **kw):
        seen.update(kw)
        log("Collecting opencv-python-headless")
        return True, kw["done"]
    monkeypatch.setattr(vi, "install", fake_install)
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        with c.stream("POST", "/api/camera/install") as r:
            lines = [x for x in r.iter_lines() if x.startswith("data: ")]
    assert "opencv" in lines[0] and '"ok": true' in lines[-1]
    assert seen["requirements"].name == "requirements-camera.txt" and seen["label"] == "摄像头组件"
    assert seen["check"] is cam.installed and seen["target"] is None      # git 版 / 测试：装进当前的 Python


def test_camera_requirements_file_lists_what_the_code_imports():
    text = (Path(__file__).resolve().parents[1] / "requirements-camera.txt").read_text(encoding="utf-8")
    for pkg in ("opencv-python-headless", "numpy", "winrt-Windows.Media.Capture.Frames",
                "winrt-Windows.Graphics.Imaging", "winrt-Windows.Security.Credentials.UI"):
        assert pkg in text
    assert all('sys_platform == "win32"' in line for line in text.splitlines() if line.startswith("winrt"))
    dev = (Path(__file__).resolve().parents[1] / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "-r requirements-camera.txt" in dev


def test_settings_page_has_the_card(env):
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        html = c.get("/").text
        assert 'id="eyes-card"' in html and "docs/CAMERA.md" in html and 'id="hello-enabled"' in html
        js = c.get("/static/app.js").text
        assert "/api/camera/settings" in js and "/api/hello/settings" in js and "/api/camera/snapshot" in js


def test_she_reacts_when_she_first_sees_you_already_there(env):
    from yuandai.models import MockLLM
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", json=_settings_body(env["tmp"]))
        c.post("/api/camera/settings", json={"enabled": True})
        st.face.viewer((0.0, 0.0))
        st.sharer.state_path.unlink(missing_ok=True)
        st._camera_event("arrived", 0)                 # 摄像头刚打开时你本来就在：也算“看到你了”
        assert st.face.status()["greeting"] and st.back_pending()
        assert st.back_note() == "你刚看到他在电脑前（他不是离开后回来，是本来就在；你们还没说过话）"
        st.sharer.note_user(time.time() - 3 * 3600)
        assert "上次跟你说话是大约 3 小时以前" in st.back_note()

        _here(st, 0)
        st.agent.llm = MockLLM([{"role": "assistant", "content": "【动作：微笑】\n嗯？你在呀。", "tool_calls": []}])
        r = st.share_once()
        assert r["outcome"] == "said" and r["text"] == "嗯？你在呀。"
        prompt = st.agent.llm.calls[0][-1]["content"]
        assert "你刚看到他在电脑前（他不是离开后回来" in prompt and "别弄得像久别重逢" in prompt
        assert "离开一小会儿" not in prompt
        assert "没有特别想" in st.share_once()["reason"]          # 一次只反应一次


def test_components_check_on_windows_without_winrt_does_not_crash(env, monkeypatch):
    """用户报告：Windows 上摄像头设置一直“请求失败（500）”。原因：没装 winrt 时，
    find_spec("winrt.windows.media.capture.frames") 不是返回 None，而是直接报 ModuleNotFoundError。"""
    import importlib.util
    real = importlib.util.find_spec

    def fake_find_spec(name, *a, **k):
        if name.startswith("winrt"):
            raise ModuleNotFoundError("No module named 'winrt'")
        return real(name, *a, **k)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)
    info = cam.installed()
    assert any(m.startswith("winrt") for m in info["missing"])
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        r = c.get("/api/camera")
        assert r.status_code == 200 and any(m.startswith("winrt") for m in r.json()["components"]["missing"])


def test_unexpected_errors_tell_the_page_why(env, monkeypatch):
    """没想到的出错不再只是“请求失败（500）”：网页能看到原因。"""
    def boom():
        raise RuntimeError("摄像头驱动不见了")
    monkeypatch.setattr(cam, "installed", boom)
    with TestClient(env["app"], base_url="http://127.0.0.1:8765", raise_server_exceptions=False) as c:
        r = c.get("/api/camera")
        assert r.status_code == 500
        assert "RuntimeError" in r.json()["detail"] and "摄像头驱动不见了" in r.json()["detail"]


def test_ir_frames_16bit_and_dim_are_stretched_and_black_is_flagged():
    """用户报告：Windows Hello 红外摄像头画面全黑。16 位画面（有效数据只在低 10 位）、很暗的 8 位画面都要拉亮；
    真的全黑时标出来（状态里能看到），而不是把噪点拉成“画面”。"""
    np = pytest.importorskip("numpy")
    ten_bit = (np.tile(np.linspace(0, 1023, 320), (240, 1))).astype(np.uint16)
    img, info = cam.ir_to_gray8(ten_bit, np)
    assert img.dtype == np.uint8 and img.max() >= 250 and not info["black"] and info["full"] == 65535.0
    assert (ten_bit >> 8).max() <= 3                       # 以前的做法（取高 8 位）几乎全黑

    dim = (np.tile(np.linspace(0, 40, 320), (240, 1))).astype(np.uint8)
    img, info = cam.ir_to_gray8(dim, np)
    assert img.max() >= 200 and not info["black"]

    rng = np.random.default_rng(0)
    for black in (rng.integers(0, 3, (240, 320)).astype(np.uint8), rng.integers(0, 10, (240, 320)).astype(np.uint16)):
        img, info = cam.ir_to_gray8(black, np)
        assert info["black"] and img.max() <= 48                     # 最多放大 16 倍：噪点不会变成亮画面


def test_hello_verify_releases_ir_camera_held_exclusively(env):
    """为了开补光灯独占着红外摄像头时，弹 Windows Hello 前先放开（不然 Hello 用不了摄像头），确认完再接着看。"""
    from types import SimpleNamespace
    st = env["state"]
    with TestClient(env["app"], base_url="http://127.0.0.1:8765") as c:
        c.post("/api/camera/settings", json={"enabled": True, "source": "ir"})
        first = st.camera
        first.cur = SimpleNamespace(mode="独占")
        st.hello.answers = [(True, "是你")]
        assert c.post("/api/hello/test").json()["ok"] is True
        assert first.stopped and st.camera is not first and st.camera.started

        second = st.camera
        second.cur = SimpleNamespace(mode="共享")             # 只读共享：不用放开
        st.hello.answers = [(True, "是你")]
        c.post("/api/hello/test")
        assert st.camera is second and not second.stopped


def _fake_winrt(monkeypatch, np, torch_supported=True):
    """假的 winrt：只读共享时补光灯不亮（16 位全黑），独占并打开补光灯后有画面（10 位数据）。"""
    import enum
    import types

    class Fmt(enum.Enum):
        GRAY8 = 62
        GRAY16 = 57

    class Share(enum.Enum):
        SHARED_READ_ONLY = 0
        EXCLUSIVE_CONTROL = 1

    class Torch(enum.Enum):
        OFF = 0
        ON = 1
        ALTERNATING_FRAME_ILLUMINATION = 2

    log = {"opened": [], "torch": None}

    async def done(v=None):
        return v

    class Bmp:
        def __init__(self, arr):
            self.arr, self.bitmap_pixel_format = arr, Fmt.GRAY16
            self.pixel_height, self.pixel_width = arr.shape

        def copy_to_buffer(self, buf):
            buf[:] = self.arr.tobytes()

    class TorchCtl:
        is_supported = torch_supported
        supported_modes = [Torch.OFF, Torch.ON, Torch.ALTERNATING_FRAME_ILLUMINATION]
        max_power = 100
        power = 0

        @property
        def current_mode(self):
            return log["torch"]

        @current_mode.setter
        def current_mode(self, m):
            log["torch"] = m

    class Reader:
        def __init__(self, lit):
            self.lit = lit

        def start_async(self):
            return done()

        def stop_async(self):
            return done()

        def try_acquire_latest_frame(self):
            arr = (np.tile(np.linspace(0, 1023, 64), (48, 1)).astype(np.uint16) if self.lit
                   else np.zeros((48, 64), np.uint16))
            vmf = types.SimpleNamespace(software_bitmap=Bmp(arr))
            return types.SimpleNamespace(video_media_frame=vmf)

    class MC:
        def initialize_async(self, st):
            self.mode = st.sharing_mode
            log["opened"].append(st.sharing_mode)
            ctl = types.SimpleNamespace(video_device_controller=types.SimpleNamespace(infrared_torch_control=TorchCtl()))
            self.frame_sources = {"ir1": types.SimpleNamespace(controller=ctl)}
            return done()

        def create_frame_reader_async(self, src):
            lit = self.mode == Share.EXCLUSIVE_CONTROL and log["torch"] not in (None, Torch.OFF)
            return done(Reader(lit))

        def close(self):
            pass

    info = types.SimpleNamespace(source_kind="IR", id="ir1")
    group = types.SimpleNamespace(source_infos=[info], display_name="Yeelight 挂灯 IR")
    mods = {
        "winrt": types.ModuleType("winrt"),
        "winrt.windows.graphics.imaging": types.SimpleNamespace(BitmapPixelFormat=Fmt, SoftwareBitmap=None),
        "winrt.windows.media.capture": types.SimpleNamespace(
            MediaCapture=MC, MediaCaptureInitializationSettings=types.SimpleNamespace,
            MediaCaptureMemoryPreference=types.SimpleNamespace(CPU=1), MediaCaptureSharingMode=Share,
            StreamingCaptureMode=types.SimpleNamespace(VIDEO=1)),
        "winrt.windows.media.capture.frames": types.SimpleNamespace(
            MediaFrameSourceGroup=types.SimpleNamespace(find_all_async=lambda: done([group])),
            MediaFrameSourceKind=types.SimpleNamespace(INFRARED="IR")),
        "winrt.windows.media.devices": types.SimpleNamespace(InfraredTorchMode=Torch),
    }
    for k, v in mods.items():
        monkeypatch.setitem(sys.modules, k, v)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(cam.time, "sleep", lambda s: None)
    return log, Share, Torch


def test_ir_source_all_black_turns_on_illuminator(monkeypatch):
    np = pytest.importorskip("numpy")
    log, Share, Torch = _fake_winrt(monkeypatch, np)
    src = cam.WinIRSource()
    assert src.mode == "共享" and log["opened"] == [Share.SHARED_READ_ONLY]
    imgs = [src.read() for _ in range(cam.WinIRSource.DIM_FRAMES + 1)]
    assert src.mode == "独占" and log["opened"] == [Share.SHARED_READ_ONLY, Share.EXCLUSIVE_CONTROL]
    assert log["torch"] == Torch.ALTERNATING_FRAME_ILLUMINATION and imgs[-1].max() >= 250
    assert "16 位" in src.detail and "Yeelight" in src.detail and "已打开" in src.detail
    src.close()


def test_ir_source_without_illuminator_control_says_so(monkeypatch):
    np = pytest.importorskip("numpy")
    log, Share, Torch = _fake_winrt(monkeypatch, np, torch_supported=False)
    src = cam.WinIRSource()
    for _ in range(cam.WinIRSource.DIM_FRAMES + 3):
        img = src.read()
    assert img.max() < 50 and src.mode == "共享"                 # 补光灯开不了：别一直独占着
    assert log["opened"] == [Share.SHARED_READ_ONLY, Share.EXCLUSIVE_CONTROL, Share.SHARED_READ_ONLY]
    assert "基本全黑" in src.detail and "不让程序控制补光灯" in src.detail
    src.close()


def test_ir_dim_like_the_users_camera_counts_as_dim():
    """用户实测（补光灯没亮）：8 位，平均 0.2–0.3%，最亮 4–5%。以前只认“基本全黑”，这种情况不会去开补光灯。"""
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(1)
    frame = rng.integers(0, 2, (360, 640)).astype(np.uint8)
    frame[:150, 380:460] = rng.integers(8, 14, (150, 80))          # 窗帘那一小块有点日光
    img, info = cam.ir_to_gray8(frame, np)
    assert info["dim"] and not info["black"]
    assert 0.1 < 100 * info["mean"] / 255 < 1.0 and 3 < 100 * info["top"] / 255 < 6


def test_ir_held_exclusively_is_released_while_screen_locked():
    """独占着红外摄像头时锁屏：先放开（让 Windows Hello 刷脸解锁），解锁后重新打开。"""
    import types
    opened, closed = [], []

    class Src:
        kind = "ir"
        mode = "独占"

        def __init__(self):
            opened.append(self)

        def read(self):
            import numpy as np
            return np.zeros((48, 64), np.uint8)

        def close(self):
            closed.append(self)

    lock_state = {"n": 0}

    def locked():                     # 第 2、3 次查询时锁着
        lock_state["n"] += 1
        return lock_state["n"] in (2, 3)

    w = cam.CameraWatcher("ir", open_ir=Src, detector=types.SimpleNamespace(detect=lambda f: []),
                          sleep=lambda s: None, locked=locked)
    w._first()
    assert w._yield_while_locked() is True and len(opened) == 1          # 没锁：不动
    assert w._yield_while_locked() is True                                # 锁了：放开，等解锁，再打开
    assert len(closed) == 1 and len(opened) == 2 and w.cur is opened[1] and w.note == ""


def test_too_dark_to_see_means_unknown_not_away():
    """红外摄像头的补光灯不让程序开（用户的易来挂灯）：屋里一黑就什么都看不见。
    这时不能当“你走了”——先不靠摄像头判断（按网页），亮了重新看，再看到你算“刚看到”。"""
    reads = {"n": 0}
    holder = {}

    def script(kind):
        reads["n"] += 1
        dark = 40 <= reads["n"] < 400
        holder["w"].cur.last = {"dim": dark}
        return Frame(3, False) if dark else Frame(120, True)

    w, clk, log, events, viewers = make_watcher("ir", script=script, steps=460)
    holder["w"] = w
    seen = []
    real_switch = w._maybe_switch

    def switch(now):
        seen.append((reads["n"], w.blind, w.presence()))
        real_switch(now)
    w._maybe_switch = switch
    w._run()
    assert events == [("arrived", 0), ("arrived", 0)]          # 黑的时候没有“你走了”；亮了再看到算刚看到
    assert any(b for _, b, _ in seen) and all(p is None for n, b, p in seen if b)
    assert any(40 < n < 400 and not b and p is not None and p.present for n, b, p in seen)   # 刚黑那几秒：还当你在
    assert w.presence().present and not w.status()["blind"]


def test_installed_app_puts_camera_parts_outside_the_app_folder(monkeypatch, tmp_path):
    """12-06 他：摄像头与刷脸每次都显示“安装摄像头组件”，已经装过了。装好的程序每次更新都把 app\\python 整个换新，
    装进去的组件跟着没了：装好的程序装到 %LOCALAPPDATA%\\YuanDai\\components（更新不碰），启动时加到 sys.path 最后。"""
    from yuandai import paths
    from yuandai import voice_install as vi
    monkeypatch.setattr(paths, "installed", lambda: {})
    assert paths.extras_dir({"YUANDAI_HOME": str(tmp_path)}) is None              # git 版：照旧装进自己的 .venv
    monkeypatch.setattr(paths, "installed", lambda: {"version": "0.13.0"})
    target = paths.extras_dir({"YUANDAI_HOME": str(tmp_path)})
    assert target == tmp_path / "components"
    assert paths.use_extras({"YUANDAI_HOME": str(tmp_path)}) is None              # 还没装过：不加
    target.mkdir()
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert paths.use_extras({"YUANDAI_HOME": str(tmp_path)}) == target and sys.path[-1] == str(target)
    # 装的时候：--target 那个文件夹；不查“会不会升级远黛正在用的包”（不碰自带的那些）
    req = tmp_path / "r.txt"
    req.write_text("opencv-python-headless\n", encoding="utf-8")
    cmds = []

    def runner(cmd, **kw):
        cmds.append(cmd)
        rep = Path(cmd[cmd.index("--report") + 1])
        rep.write_text(json.dumps({"install": [{"metadata": {"name": "numpy", "version": "2.5.5"}},
                                               {"metadata": {"name": "opencv-python-headless", "version": "4.12"}}]}),
                       encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    class P:
        def __init__(self, cmd, **kw):
            cmds.append(cmd)
            self.stdout = iter(["Successfully installed opencv-python-headless\n"])

        def wait(self):
            return 0
    states = iter([{"installed": False, "missing": ["opencv-python-headless"]}, {"installed": True, "missing": []}])
    ok, msg = vi.install(lambda _l: None, req, runner=runner, popen=P, label="摄像头组件", check=lambda: next(states),
                         done="摄像头组件装好了。", marker=".m", target=target)
    assert ok and msg == "摄像头组件装好了。"
    assert all("--target" in c and str(target) in c for c in cmds) and len(cmds) == 2

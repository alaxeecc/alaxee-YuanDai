"""身体动作：远黛 → UE 里的 yuandai_body.py → 给角色播动画（UE 用假的 unreal 模块代替）。"""
from __future__ import annotations

import importlib.util
import json
import random
import socket
import sys
import time
import types

import pytest

from yuandai import face as fc
from yuandai import ue_body


def _load_ue_script(fake_unreal=None):
    """按 UE 里那样加载 assets/ue/yuandai_body.py（fake_unreal = 假的 unreal 模块）。"""
    if fake_unreal is not None:
        sys.modules["unreal"] = fake_unreal
    try:
        spec = importlib.util.spec_from_file_location("yuandai_body_test", ue_body.SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.modules.pop("unreal", None)


ub = _load_ue_script()


def test_motion_names_are_sorted_into_categories():
    assert ub.category("wave_01") == "wave"
    assert ub.category("AM_Laugh_Big") == "laugh"
    assert ub.category("A_lean_in") == "lean_in" and ub.category("LeanForward") == "lean_in"
    assert ub.category("idle_look_around") == "idle" and ub.category("Talk2") == "talk"
    assert ub.category("ThirdPersonIdle") == "" and ub.category("Run_Fwd") == ""
    assert ub.category("Bashful_01") == "shy" and ub.category("Waving") == "wave"
    assert ub.category("Laughing") == "laugh" and ub.category("Talking") == "talk"


def _msg(state="idle", g="", gs=0, greet_seq=0, src="a"):
    return {"v": 1, "src": src, "state": state, "gesture": g, "gesture_seq": gs, "greet_seq": greet_seq}


def test_brain_plays_gestures_once_and_never_replays_old_ones():
    b = ub.Brain(random.Random(1))
    have = {"wave", "laugh", "greet", "idle", "talk", "think"}
    assert b.decide(_msg(g="wave", gs=5), 0.0, False, have) == ""          # 刚连上：不补播以前的动作
    assert b.decide(_msg(g="wave", gs=5), 0.1, False, have) == ""          # 序号没变：不重复
    assert b.decide(_msg(g="laugh", gs=6), 0.2, True, have) == "laugh"     # 新动作：正在播也打断
    assert b.decide(_msg(g="shy", gs=7), 0.3, False, have) == ""           # 没有害羞的动画：什么都不做
    assert b.decide(_msg(gs=7, greet_seq=1), 0.4, True, have) == ""        # 打招呼不打断正在播的
    assert b.decide(_msg(gs=7, greet_seq=2), 0.5, False, have) == "greet"
    assert b.decide(_msg(g="wave", gs=1, src="b"), 0.6, False, have) == ""  # 另一个发送端（测试工具）单独记序号
    assert b.decide(_msg(g="wave", gs=2, src="b"), 0.7, False, have) == "wave"


def test_brain_think_talk_and_idle_rhythm():
    b = ub.Brain(random.Random(2))
    have = {"idle", "talk", "think"}
    b.decide(_msg(), 0.0, False, have)
    assert b.decide(_msg("thinking"), 1.0, False, have) == "think"
    b.decide(_msg("speaking"), 2.0, False, have)
    talks = [t for t in range(3, 40) if b.decide(_msg("speaking"), float(t), False, have) == "talk"]
    assert 4 <= len(talks) <= 10                                           # 说话时每 4–8 秒一个手势
    assert b.decide(_msg("speaking"), 41.0, True, have) == ""              # 正在播：不插
    idles = [t for t in range(42, 142) if b.decide(_msg("idle"), float(t), False, have) == "idle"]
    assert 3 <= len(idles) <= 9                                            # 平时每 12–25 秒一个小动作
    b.decide(_msg("speaking"), 150.0, False, have)
    assert b.decide(None, 151.0, False, have) == "" and b.state == "speaking"
    b.decide(None, 160.0, False, have)                                     # 远黛关了（没消息）：回到平时
    assert b.state == "idle"
    assert ub.Brain().decide(_msg("sleep"), 0.0, False, have) == ""


# ---------------------------------------------------------------- 假的 UE


class _Obj:
    def __init__(self, name):
        self.name = name

    def get_name(self):
        return self.name

    def get_path_name(self):
        return "/Game/" + self.name


SKEL, MIXAMO = _Obj("UE4_Mannequin_Skeleton"), _Obj("mixamorig_Skeleton")


def _fake_unreal(actor_label="YuanDai", assets=("wave_01", "Laugh", "idle_a", "Run_Fwd"), slot=True, game=True):
    u = types.ModuleType("unreal")
    u.logs, u.callbacks = [], []

    class AnimSequenceBase(_Obj):
        def get_skeleton(self):
            return MIXAMO if "mixamo" in self.name.lower() else SKEL

    class AnimSequence(AnimSequenceBase):
        pass

    class AnimMontage(AnimSequenceBase):
        pass

    class Anim:
        def __init__(self):
            self.plays, self.until = [], 0.0

        def is_any_montage_playing(self):
            return time.monotonic() < self.until

        def play_slot_animation_as_dynamic_montage(self, asset, slot, *args):
            self.plays.append((asset.name, slot))
            self.until = time.monotonic() + 1.0

        def montage_play(self, asset, rate):
            self.play_slot_animation_as_dynamic_montage(asset, "montage")

        def is_slot_active(self, slot):
            return slot

    class SkeletalMeshComponent:
        def __init__(self):
            self.anim, self.in_editor = Anim(), False

        def get_anim_instance(self):
            return self.anim

        def get_skeletal_mesh_asset(self):
            return types.SimpleNamespace(get_editor_property=lambda k: SKEL)

        def set_update_animation_in_editor(self, v):
            self.in_editor = v

    class Actor:
        def __init__(self, label):
            self.label, self.comp = label, SkeletalMeshComponent()

        def get_actor_label(self):
            return self.label

        def get_name(self):
            return self.label + "_C_1"

        def get_component_by_class(self, cls):
            return self.comp

    actor = Actor(actor_label)
    world = object()

    class Data:
        def __init__(self, n):
            self.asset_name = n

        def get_asset(self):
            return AnimMontage(self.asset_name) if self.asset_name.startswith("AM") else AnimSequence(self.asset_name)

    class Registry:
        def get_assets_by_path(self, path, recursive=False):
            assert path == "/Game/YuanDai/Motions" and recursive
            return [Data(n) for n in assets]

    class EditorSub:
        def get_game_world(self):
            return world if game else None

        def get_editor_world(self):
            return world

    u.AnimSequenceBase, u.AnimMontage, u.Actor, u.SkeletalMeshComponent = (AnimSequenceBase, AnimMontage, Actor,
                                                                           SkeletalMeshComponent)
    u.UnrealEditorSubsystem = EditorSub
    u.get_editor_subsystem = lambda cls: cls()
    u.AssetRegistryHelpers = types.SimpleNamespace(get_asset_registry=lambda: Registry())
    u.GameplayStatics = types.SimpleNamespace(get_all_actors_of_class=lambda w, c: [Actor("Floor"), actor])
    u.SystemLibrary = types.SimpleNamespace(is_valid=lambda o: o is not None)
    u.register_slate_post_tick_callback = lambda f: (u.callbacks.append(f), len(u.callbacks))[1]
    u.unregister_slate_post_tick_callback = lambda h: None
    u.log = u.log_warning = u.logs.append
    u.actor = actor
    return u


@pytest.fixture
def ue(monkeypatch):
    fake = _fake_unreal()
    mod = _load_ue_script(fake)
    monkeypatch.setattr(mod, "PORT", 0)
    body = mod.start(0)
    yield mod, fake, body
    mod.stop()


def _tick_until(fake, cond, seconds=3.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        fake.callbacks[-1](0.016)
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_her_gesture_plays_an_animation_in_ue_and_ue_reports_back(ue):
    mod, fake, body = ue
    port = body.sock.getsockname()[1]
    d = fc.FaceDriver()
    s = fc.FaceSender(d, "127.0.0.1", 9, "Test", body_port=port)           # 脸发到没人收的端口，身体发给 UE
    s.start()
    try:
        assert _tick_until(fake, lambda: s.status()["body"]["connected"])
        st = s.status()["body"]
        assert st["actor"] and st["world"] == "运行/模拟" and st["motions"] == {"idle": 1, "laugh": 1, "wave": 1}
        assert fake.actor.comp.anim.plays == []                            # 刚连上：什么都不播
        d.chat_done("哈哈，你太逗了", "laugh")
        anim = fake.actor.comp.anim
        assert _tick_until(fake, lambda: anim.plays == [("Laugh", "DefaultSlot")])
        assert _tick_until(fake, lambda: "Laugh" in (s.status()["body"].get("played") or ""))
        assert s.status()["body"]["slot"] is True
        st = mod.status()
        assert st["running"] and st["actor"] and st["last_message_seconds_ago"] < 2
    finally:
        s.stop()


def test_ue_body_reports_missing_actor_and_survives_errors(monkeypatch):
    fake = _fake_unreal(actor_label="SK_RYU")
    mod = _load_ue_script(fake)
    body = mod.start(0)
    try:
        port = body.sock.getsockname()[1]
        reply = ue_body.send("wave", port, seconds=0.0)                    # 只为让 UE 记下发送端
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tx.settimeout(0.2)
        tx.sendto(json.dumps(_msg(g="wave", gs=1, src="x")).encode(), ("127.0.0.1", port))
        assert _tick_until(fake, lambda: body.peer is not None)
        got = {}
        for _ in range(30):
            fake.callbacks[-1](0.016)
            try:
                got = json.loads(tx.recvfrom(8192)[0])
                break
            except OSError:
                pass
        assert got["type"] == "ue_body" and got["actor"] is False
        tx.close()
        # UE 里出错（比如 API 变了）：记下来、回给远黛，不抛到编辑器
        monkeypatch.setattr(body, "_scan", lambda: (_ for _ in ()).throw(AttributeError("没有这个函数")))
        body.scanned = -1e9
        fake.callbacks[-1](0.016)
        assert "没有这个函数" in body.error and any("身体动作出错" in str(x) for x in fake.logs)
        assert reply == {}
    finally:
        mod.stop()


def test_send_tool_talks_to_ue_like_yuandai_does(ue):
    mod, fake, body = ue
    import threading
    port = body.sock.getsockname()[1]
    stop = threading.Event()

    def pump():
        while not stop.is_set():
            fake.callbacks[-1](0.016)
            time.sleep(0.01)
    t = threading.Thread(target=pump, daemon=True)
    t.start()
    try:
        reply = ue_body.send("wave", port, seconds=1.5)
    finally:
        stop.set()
        t.join()
    assert fake.actor.comp.anim.plays == [("wave_01", "DefaultSlot")]
    text = ue_body.describe(reply)
    assert "找到了" in text and "wave 1 个" in text and "刚播：wave：wave_01" in text
    assert "没有回话" in ue_body.describe({})


def test_install_copies_script_and_adds_startup_once(tmp_path):
    proj = tmp_path / "KpopGirlRyu"
    proj.mkdir()
    with pytest.raises(FileNotFoundError):
        ue_body.install(proj)
    (proj / "KpopGirlRyu.uproject").write_text("{}", encoding="utf-8")
    init = proj / "Content" / "Python" / "init_unreal.py"
    init.parent.mkdir(parents=True)
    init.write_text("print('mine')\n", encoding="utf-8")
    ue_body.install(proj / "KpopGirlRyu.uproject", tmp_path / "data")
    out = ue_body.install(proj, tmp_path / "data")
    assert "没改" in out[2]
    tok = (proj / "Content" / "Python" / "yuandai_token.txt").read_text(encoding="utf-8")
    assert len(tok) >= 20 and tok == ue_body.read_token(tmp_path / "data")     # 两边一样；再装一次不换口令
    text = init.read_text(encoding="utf-8")
    assert text.startswith("print('mine')") and text.count(ue_body.MARK) == 1 and "yuandai_body.start()" in text
    assert (proj / "Content" / "Python" / "yuandai_body.py").read_text(encoding="utf-8") == \
        ue_body.SCRIPT.read_text(encoding="utf-8")
    compile(text, "init_unreal.py", "exec")


def test_body_message_counts_gestures_and_greetings():
    d = fc.FaceDriver()
    m = d.body_message("me")
    assert m["v"] == 1 and m["src"] == "me" and m["gesture_seq"] == 0 and m["state"] == "idle"
    d.chat_done("嗨", "wave")
    d.chat_done("嗨嗨", "wave")
    d.greet("first")
    d.voice_event({"type": "done", "gesture": "shy", "answer": "嗯"})
    m = d.body_message()
    assert m["gesture_seq"] == 3 and m["gesture"] == "shy" and m["greet_seq"] == 1 and m["greet"] == "first"
    assert m["state"] == "speaking"



def _pump(fake):
    import threading
    stop = threading.Event()

    def run():
        while not stop.is_set():
            fake.callbacks[-1](0.016)
            time.sleep(0.005)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return stop, t


def test_yuandai_can_run_python_in_ue_through_the_channel():
    fake = _fake_unreal()
    mod = _load_ue_script(fake)
    body = mod.start(0, py_port=0, token="secret-123")
    stop, t = _pump(fake)
    try:
        port = body.py.getsockname()[1]
        r = ue_body.run_python("print(unreal.__name__)\nx = 41", "secret-123", port=port, timeout=5)
        assert r == {"ok": True, "output": "unreal\n"}
        assert ue_body.run_python("print(x + 1)", "secret-123", port=port, timeout=5)["output"] == "42\n"   # 变量保留
        r = ue_body.run_python("1/0", "secret-123", port=port, timeout=5)
        assert not r["ok"] and "ZeroDivisionError" in r["output"]
        r = ue_body.run_python("raise SystemExit", "secret-123", port=port, timeout=5)
        assert not r["ok"]                                                  # 不能让一段代码关掉编辑器
        r = ue_body.run_python("print('hi')", "wrong", port=port, timeout=5)
        assert not r["ok"] and "口令不对" in r["output"]
        assert mod.status()["python"] is True
    finally:
        stop.set()
        t.join()
        mod.stop()
    assert "连不上 UE" in ue_body.run_python("print(1)", "secret-123", port=port, timeout=2)["output"]
    assert "还没有口令" in ue_body.run_python("print(1)", "", port=port)["output"]


def test_no_token_file_means_no_python_channel():
    fake = _fake_unreal()
    mod = _load_ue_script(fake)
    body = mod.start(0, token="")
    try:
        assert body.py is None and mod.status()["python"] is False
    finally:
        mod.stop()


def test_ue_python_tool_needs_shell_permission_and_avatar(tmp_path):
    import httpx
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg_path, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    fake = _fake_unreal()
    mod = _load_ue_script(fake)
    body = mod.start(0, py_port=0, token=ue_body.ensure_token(tmp_path / "data"))
    stop, t = _pump(fake)
    try:
        with TestClient(app, base_url="http://127.0.0.1:8765") as c:
            assert "ue_python" not in st.agent.tools.all_tools()                 # 没开 UE5 形象：没有这个工具
            c.post("/api/avatar/settings", json={"enabled": True, "port": 9,
                                                 "body_port": body.py.getsockname()[1] - 1})
            tool = st.agent.tools.all_tools()["ue_python"]
            assert "allow_shell" in st.agent.tools.call("ue_python", {"code": "print(1)"})   # 默认不让运行代码
            st.settings.allow_shell = True
            assert st.agent.tools.call("ue_python", {"code": "print(6*7)"}) == "42"
            assert st.agent.tools.call("ue_python", {"code": "x = 1"}).startswith("（没有输出")
            assert st.agent.tools.call("ue_python", {"code": "1/0"}).startswith("错误：")
            assert tool.timeout == ue_body.PY_TIMEOUT_MAX and not tool.read_only
            c.post("/api/avatar/settings", json={"enabled": False})
            assert "ue_python" not in st.agent.tools.all_tools()
    finally:
        stop.set()
        t.join()
        mod.stop()
        if st.face_sender is not None:
            st.face_sender.stop()
        if st.world_hub is not None:
            st.world_hub.stop()



def test_only_plays_in_simulate_and_never_plays_a_wrong_skeleton():
    """用户反馈 UE 跑着跑着闪退：只在“模拟 / 运行”时播；骨架和她不一样的动画不播（说清楚原因）；回调不重入。"""
    fake = _fake_unreal(game=False, assets=("idle_a",))
    mod = _load_ue_script(fake)
    body = mod.start(0)
    try:
        body.brain.decide = lambda *a: "idle"                       # 每帧都想播
        fake.callbacks[-1](0.016)
        assert fake.actor.comp.anim.plays == [] and "模拟" in body.world_kind and body.actor is not None
        assert not fake.actor.comp.in_editor
    finally:
        mod.stop()
    fake = _fake_unreal(assets=("idle_mixamo", "Wave_mixamo"))
    mod = _load_ue_script(fake)
    body = mod.start(0)
    try:
        body.brain.decide = lambda *a: "idle"
        fake.callbacks[-1](0.016)
        fake.callbacks[-1](0.016)
        assert fake.actor.comp.anim.plays == []
        st = body.status()
        assert "mixamorig_Skeleton" in st["skipped"]["idle_mixamo"] and "重定向" in st["skipped"]["idle_mixamo"]
        assert "没播 idle_mixamo" in ue_body.describe({**st, "actor": True})
        # 回调里再进回调（比如导入资产时 UE 弹进度条）：直接返回
        calls = []
        body._serve_python = lambda now: (calls.append(now), fake.callbacks[-1](0.016))
        fake.callbacks[-1](0.016)
        assert len(calls) == 1
    finally:
        mod.stop()


def test_off_file_keeps_it_from_starting(tmp_path, monkeypatch):
    fake = _fake_unreal()
    mod = _load_ue_script(fake)
    monkeypatch.setattr(mod, "__file__", str(tmp_path / "yuandai_body.py"))
    (tmp_path / "yuandai_body_off.txt").write_text("", encoding="utf-8")
    assert mod.start(0) is None and mod.status() == {"running": False}
    assert any("没开" in str(x) for x in fake.logs)

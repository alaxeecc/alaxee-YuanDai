"""身体动作：远黛 → UE 里的 yuandai_body.py → 给角色播动画（UE 用假的 unreal 模块代替）。"""
from __future__ import annotations

import importlib.util
import json
import math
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
    # 旧版留下的 yuandai_body_cfg.json（UE 会弹窗要导入成数据表）：装的时候改成 .txt
    py = proj / "Content" / "Python"
    (py / "yuandai_body_cfg.json").write_text('{"walk_rate": 0.7}', encoding="utf-8")
    out = ue_body.install(proj, tmp_path / "data")
    assert not (py / "yuandai_body_cfg.json").exists()
    assert (py / "yuandai_body_cfg.txt").read_text(encoding="utf-8") == '{"walk_rate": 0.7}'
    assert any(".txt" in line for line in out)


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


# ---------------------------------------------------------------- 在家里走动、按房间切镜头（v5 整套房子）

ROOMS = {"bedroom": {"rect": [3.2, 2.6, 7.6, 7.0], "camera": "bedroom_main"},
         "hall": {"rect": [0.0, 2.8, 3.2, 6.0], "camera": "hall_entry"}}


def test_point_on_path_and_bearing():
    path = [[0, 0], [0, 2], [3, 2]]                  # 先往北 2 米，再往东 3 米
    assert ub.point_on_path(path, 0.0) == ((0.0, 0.0), 0.0)
    assert ub.point_on_path(path, 0.2) == ((0.0, 1.0), 0.0)
    (x, y), b = ub.point_on_path(path, 0.7)
    assert (round(x, 6), y, b) == (1.5, 2.0, 90.0)
    assert ub.point_on_path(path, 1.5)[0] == (3.0, 2.0)
    assert ub.bearing((0, 0), (-1, 0)) == 270.0 and ub.bearing((0, 0), (0, -1)) == 180.0


def test_turn_toward_takes_the_short_way():
    assert ub.turn_toward(350, 10, 5) == 355                      # 不绕一大圈
    assert ub.turn_toward(10, 350, 5) == 5
    assert ub.turn_toward(0, 3, 5) == 3


def test_walker_follows_the_route_and_switches_room_where_she_actually_is():
    w = ub.Walker()
    assert w.where(0.0) is None                                   # 还没收到家：不动
    path = [[4.0, 4.0], [3.2, 4.15], [1.0, 4.0]]                  # 卧室 → 卧室门 → 玄关
    msg = {"world": {"spot": "hall_spot", "room": "hall", "pose": "walk", "at": {"pos": [1.0, 4.0], "face": 270.0},
                     "move": {"path": path, "dur": 4.0, "left": 4.0}}, "rooms": ROOMS}
    w.feed(msg, 100.0)
    a = w.where(100.1)                                            # 起步前：在原地转向要走的方向
    assert a["pos"] == (4.0, 4.0) and not a["walking"] and a["room"] == "bedroom" and a["camera"] == "bedroom_main"
    assert a["face"] == pytest.approx(ub.bearing((4.0, 4.0), (3.2, 4.15)))
    b = w.where(101.0)                                            # 走在卧室里：镜头还是卧室的（远黛说的 room 是目的地）
    assert b["walking"] and b["room"] == "bedroom" and 3.2 < b["pos"][0] < 4.0
    c = w.where(103.0)                                            # 过了门：切到玄关的镜头
    assert c["walking"] and c["room"] == "hall" and c["camera"] == "hall_entry"
    d = w.where(105.0)                                            # 走到了：停在地点上，转向地点的朝向
    assert d == {"pos": (1.0, 4.0), "face": 270.0, "walking": False, "room": "hall", "camera": "hall_entry",
                 "spot": "hall_spot", "pose": "", "dest_camera": ""}                 # 走到了、远黛的新状态还没到：先站着（不接着播走路）
    assert c["pose"] == "walk"
    w.feed({"v": 1, "state": "idle"}, 106.0)                      # 旧版远黛 / 小世界关着：不带 world，原地不动
    assert w.where(106.0)["pos"] == (1.0, 4.0)


def test_walker_screen_front_has_no_face_so_she_faces_the_camera():
    w = ub.Walker()
    w.feed({"world": {"spot": "screen_front", "at": {"pos": [4.85, 4.35], "face": None}, "move": None},
            "rooms": ROOMS}, 0.0)
    assert w.where(1.0)["face"] is None and w.where(1.0)["room"] == "bedroom"


def test_config_is_remembered(tmp_path, monkeypatch):
    assert ub.load_config(str(tmp_path))["scale"] == 100.0
    # 旧版的 .json（UE 会弹窗要导入成数据表）：读出来、搬到 .txt、删掉 .json
    (tmp_path / ub.OLD_CONFIG_FILE).write_text('{"walk_rate": 0.7}', encoding="utf-8")
    assert ub.load_config(str(tmp_path))["walk_rate"] == 0.7
    assert not (tmp_path / ub.OLD_CONFIG_FILE).exists() and (tmp_path / ub.CONFIG_FILE).is_file()
    assert not ub.CONFIG_FILE.endswith(".json")
    (tmp_path / ub.CONFIG_FILE).unlink()
    (tmp_path / ub.CONFIG_FILE).write_text('{"yaw_offset": 0, "nonsense": 1}', encoding="utf-8")
    cfg = ub.load_config(str(tmp_path))
    assert cfg["yaw_offset"] == 0 and "nonsense" not in cfg and cfg["walk"] is True


def test_body_message_carries_where_she_is_in_the_home():
    t = [1000.0]
    d = fc.FaceDriver(clock=lambda: t[0])
    assert "world" not in d.body_message()                        # 没有家（小世界关着）：和以前一样
    snap = {"phase": "living", "pose": "walk", "spot": "vanity", "room": "bedroom", "look": "", "now": 50.0,
            "at": {"pos": [6.1, 3.45], "face": 180.0},
            "move": {"from": "sofa", "to": "vanity", "start": 48.0, "end": 58.0, "path": [[5.6, 10.45], [6.1, 3.45]],
                     "then": "sit_vanity"}}
    d.world_state(snap, {"bedroom": {"rect": [3.2, 2.6, 7.6, 7.0], "camera": "bedroom_main"}})
    m = d.body_message()
    assert m["world"]["at"] == {"pos": [6.1, 3.45], "face": 180.0} and m["rooms"]["bedroom"]["camera"] == "bedroom_main"
    assert m["world"]["move"] == {"path": [[5.6, 10.45], [6.1, 3.45]], "dur": 10.0, "left": 8.0,  # 世界时钟换成这边的
                                  "then": "sit_vanity"}
    t[0] += 3
    assert d.body_message()["world"]["move"]["left"] == 5.0
    t[0] += 10
    assert d.body_message()["world"]["move"] is None                 # 走到了
    assert d.body_message()["world"]["pose"] == "sit_vanity"          # 世界的新状态还没来：先按到了以后的姿势
    assert len(json.dumps(d.body_message(), ensure_ascii=False).encode()) < ub.RECV_MAX
    d.world_state(None)
    assert "world" not in d.body_message()


def test_body_walks_her_and_cuts_to_the_room_camera(monkeypatch):
    """用假的 unreal 跑一遍 Body._walk：坐标换算（户型图 y 朝北 = UE -Y）、朝向、切镜头、感光片。"""
    V = types.SimpleNamespace

    class Vector:
        def __init__(self, x, y, z):
            self.x, self.y, self.z = x, y, z

    class Rot:
        def __init__(self, roll=0.0, pitch=0.0, yaw=0.0):
            self.roll, self.pitch, self.yaw = roll, pitch, yaw

    class Struct:
        def __init__(self, **kw):
            self.__dict__.update(kw)

        def get_editor_property(self, k):
            return getattr(self, k)

        def set_editor_property(self, k, v):
            setattr(self, k, v)

    class Actor:
        def __init__(self, label, loc, rot=0.0):
            self.label, self.loc, self.rot = label, Vector(*loc), Rot(yaw=rot)

        def get_actor_label(self):
            return self.label

        def get_actor_location(self):
            return self.loc

        def get_actor_rotation(self):
            return self.rot

        def set_actor_location_and_rotation(self, loc, rot, sweep, teleport):
            self.loc, self.rot = loc, rot
            self.last_move_flags = (sweep, teleport)

    class CameraActor(Actor):
        def __init__(self, *a):
            super().__init__(*a)
            self.comp = Struct(filmback=Struct(sensor_width=23.76, sensor_height=13.365), current_focal_length=22.0)

        def get_cine_camera_component(self):
            return self.comp

        def get_actor_forward_vector(self):
            r = math.radians(self.rot.yaw)
            return Vector(math.cos(r), math.sin(r), 0.0)

        def get_actor_right_vector(self):
            r = math.radians(self.rot.yaw)
            return Vector(-math.sin(r), math.cos(r), 0.0)

        def get_actor_up_vector(self):
            return Vector(0.0, 0.0, 1.0)

    def trace(world, a, b, *rest):
        """卧室和玄关之间的墙在 x = 320，门在 y -460 … -370（UE 坐标）。"""
        if (a.x - 320) * (b.x - 320) >= 0:
            return None
        k = (320 - a.x) / (b.x - a.x)
        y = a.y + (b.y - a.y) * k
        if -460 <= y <= -370:
            return None
        return ("hit", math.dist((a.x, a.y), (320, y)))

    class Character(Actor):
        pass

    cams = [CameraActor("CAM_bedroom_main", (345, -415, 150), -8.23),     # 卧室：在卧室门边朝东看
            CameraActor("CAM_hall_entry", (35, -400, 160), -63.9)]         # 玄关：朝东北（厨房）看
    views = []
    pc = V(set_view_target_with_blend=lambda cam, t: views.append(cam.label))
    fake = V(Vector=Vector, Rotator=Rot, CameraActor=CameraActor, Character=Character,
             SystemLibrary=V(is_valid=lambda o: o is not None, line_trace_single=trace),
             TraceTypeQuery=V(TRACE_TYPE_QUERY1=1), DrawDebugTrace=V(NONE=0),
             GameplayStatics=V(get_all_actors_of_class=lambda world, cls: [c for c in cams if isinstance(c, cls)],
                               get_player_controller=lambda world, i: pc,
                               break_hit_result=lambda h: (True, False, 0.0, h[1])))
    monkeypatch.setattr(ub, "unreal", fake)
    b = ub.Body.__new__(ub.Body)
    b.cfg, b.walker, b.walk_info, b.world, b.assets, b.played, b.played_at = dict(ub.DEFAULT_CONFIG), ub.Walker(), {}, "w", {}, "", 0
    b._reset_walk()
    b.actor = Actor("YuanDai", (0, 0, 0), 0)        # 直接摆的骨骼网格体：模型本身朝 +Y，yaw 要减 90
    b.walker.feed({"world": {"spot": "desk", "at": {"pos": [6.55, 3.85], "face": 90.0}, "move": None},
                   "rooms": ROOMS}, 0.0)
    b._walk(None, 0.0)
    assert (b.actor.loc.x, b.actor.loc.y) == pytest.approx((655, -385)) and b.y_sign == -1
    assert b.actor.rot.yaw == pytest.approx(0.0 - 90.0)          # 面朝东（户型图 90° = UE +X）
    assert views == ["CAM_bedroom_main"] and b.walk_info["room"] == "bedroom" and not b.walk_info["problem"]
    assert b.actor.last_move_flags == (False, True)
    assert b.walk_info['collision_sweep'] is False
    assert '未启用 sweep 碰撞检测' in ue_body.describe({'actor': True, 'walk': b.walk_info})
    assert '未启用 sweep 碰撞检测' not in ue_body.describe({'actor': True, 'walk': {'home': True}})
    assert cams[0].comp.filmback.sensor_width == 36.0 and cams[0].comp.filmback.sensor_height == 20.25
    b._walk(None, 0.1)
    assert views == ["CAM_bedroom_main"]                          # 同一个房间不重复切
    # 去玄关：镜头看得到她才切过去（走到卧室镜头背后、玄关镜头又还看不到时，先不乱切）；
    # 朝北的方位角（0°）在 UE 里是 -Y（yaw -90）
    b.walker.feed({"world": {"spot": "x", "room": "hall", "at": {"pos": [2.0, 5.5], "face": 0.0},
                             "move": {"path": [[6.55, 3.85], [3.2, 4.15], [2.0, 5.5]], "dur": 6.0, "left": 6.0}},
                   "rooms": ROOMS}, 1.0)
    seen = []
    for k in range(80):
        b._walk(None, 1.0 + k * 0.1)
        seen.append((round(b.actor.loc.x), b.view_name))
    assert views == ["CAM_bedroom_main", "CAM_hall_entry"]
    assert all(v == "bedroom_main" for x, v in seen if x > 400)    # 在卧室里走：卧室镜头一直看得到
    assert (b.actor.loc.x, b.actor.loc.y) == pytest.approx((200, -550))
    assert b.actor.rot.yaw == pytest.approx(-90.0 - 90.0)
    assert b.walk_info["camera"] == "CAM_hall_entry"
    # 屏幕前没有朝向：面对这个房间的镜头
    b.walker.feed({"world": {"spot": "screen_front", "at": {"pos": [0.9, 5.15], "face": None}, "move": None},
                   "rooms": ROOMS}, 20.0)
    for k in range(20):
        b._walk(None, 20.0 + k * 0.1)
    want = math.degrees(math.atan2(-400 - (-515), 35 - 90))
    assert (b.actor.rot.yaw + 90.0 - want + 180) % 360 - 180 == pytest.approx(0.0, abs=0.01)
    # 镜头摆错了位置：报出来
    cams[0].loc = Vector(0, 0, 0)
    b._reset_walk()
    b._walk(None, 30.0)
    assert "对不上" in b.walk_info["problem"]


def test_pose_animations_are_picked_by_pose_then_by_kind():
    assert ub.pose_key("pose_sit_write") == "sit_write" and ub.pose_key("AM_pose_lie_02") == "lie_02"
    assert ub.pose_key("wave_01") == "" and ub.category("pose_sit") == "pose" and ub.category("A_Pose_Lie_Sleep") == "pose"
    keyed = {"sit": ["坐着"], "sit_2": ["坐着2"], "sit_write": ["写字"], "lie": ["躺着"], "sit_writer": ["别的"]}
    assert ub.pose_choices("sit_write", keyed) == ["写字"]                     # 有专门的用专门的
    assert sorted(ub.pose_choices("sit_pc", keyed)) == ["坐着", "坐着2"]        # 没有就用同一类的
    assert ub.pose_choices("lie_sleep", keyed) == ["躺着"]
    assert ub.pose_choices("stand_cook", keyed) == [] and ub.pose_choices("", keyed) == []   # 站着：用待机


class _Anim:
    def __init__(self):
        self.playing, self.log = None, []

    def is_any_montage_playing(self):
        return self.playing is not None

    def play_slot_animation_as_dynamic_montage(self, asset, slot, bi, bo, rate, loops):
        self.playing = asset.get_name()
        self.log.append((asset.get_name(), loops))

    def montage_stop(self, t):
        self.playing = None
        self.log.append(("stop", 0))


class _Asset:
    def __init__(self, name):
        self.name = name

    def get_name(self):
        return self.name


def _loop_body(assets):
    b = ub.Body.__new__(ub.Body)
    b.cfg, b.rng, b.assets, b.played, b.played_at = dict(ub.DEFAULT_CONFIG), random.Random(1), assets, "", 0
    b._skeleton_ok = lambda a: True
    b._reset_walk()
    return b


def test_body_loops_walk_and_the_pose_she_is_in():
    walk, sit, write = _Asset("Walking"), _Asset("pose_sit"), _Asset("pose_sit_write")
    b, anim = _loop_body({"walk": [walk], "pose": [sit, write]}), _Anim()
    b._loop(anim, "walk", 0)
    assert anim.log == [("Walking", 100000)] and b.loop_name == "Walking"
    b._loop(anim, "walk", 1)
    assert len(anim.log) == 1                                     # 已经在播：不重播
    b._loop(anim, "sit_write", 2)                                 # 到了书桌：坐下写字
    assert anim.log[-1] == ("pose_sit_write", 100000)
    anim.playing = "wave"                                         # 她挥了一下手（打断循环）
    b._loop(anim, "sit_write", 3)
    assert anim.log[-1][0] == "pose_sit_write" and len(anim.log) == 2
    anim.playing = None                                           # 挥完了：接着坐着写
    b._loop(anim, "sit_write", 4)
    assert anim.log[-1] == ("pose_sit_write", 100000) and len(anim.log) == 3
    b._loop(anim, "sit_phone", 5)                                 # 没有专门的：用通用的坐着
    assert anim.log[-1][0] == "pose_sit"
    b._loop(anim, "", 6)                                          # 走到屏幕前站着说话：停掉，回到待机
    assert anim.log[-1] == ("stop", 0) and b.loop_name == ""
    b._loop(anim, "stand_cook", 7)                                # 站着的事没有动画：待机，不乱播
    assert anim.log[-1] == ("stop", 0)


def test_body_without_walk_animation_just_slides_and_says_what_is_missing():
    b, anim = _loop_body({}), _Anim()
    b._loop(anim, "walk", 0)
    assert anim.log == [] and b.loop_name == ""


def test_body_makes_her_movable_and_says_when_she_does_not_move(monkeypatch):
    V = types.SimpleNamespace

    class Vec:
        def __init__(self, x, y, z):
            self.x, self.y, self.z = x, y, z

    class Root:
        def __init__(self):
            self.mobility = "STATIC"

        def get_editor_property(self, k):
            return getattr(self, k)

        def set_mobility(self, m):
            self.mobility = m

    class Stuck:                          # 不管怎么挪都在原地（像静态的）
        def __init__(self, movable_after_fix=True):
            self.root, self.loc, self.fix = Root(), Vec(10, 20, 0), movable_after_fix

        def get_editor_property(self, k):
            return self.root

        def get_actor_location(self):
            return self.loc

        def get_actor_rotation(self):
            return V(yaw=0.0)

        def set_actor_location_and_rotation(self, loc, rot, sweep, tp):
            if self.root.mobility == "MOVABLE" and self.fix:
                self.loc = loc

    fake = V(Vector=Vec, Rotator=lambda **k: V(**k), CameraActor=type("C", (), {}), Character=type("Ch", (), {}),
             ComponentMobility=V(MOVABLE="MOVABLE"), SystemLibrary=V(is_valid=lambda o: o is not None),
             GameplayStatics=V(get_all_actors_of_class=lambda w, c: [], get_player_controller=lambda w, i: None))
    monkeypatch.setattr(ub, "unreal", fake)
    msg = {"world": {"spot": "desk", "pose": "sit_write", "at": {"pos": [6.55, 3.85], "face": 90.0}, "move": None},
           "rooms": ROOMS}
    for fixable in (True, False):
        b = _loop_body({})
        b.walker, b.walk_info, b.world, b.mobility_note = ub.Walker(), {}, "w", ""
        b.cfg["cameras"] = False
        b.actor = Stuck(fixable)
        b.walker.feed(msg, 0.0)
        b._walk(None, 0.0)
        assert b.actor.root.mobility == "MOVABLE" and "STATIC" in b.mobility_note    # 运行时改成可移动，并说出来
        if fixable:
            assert b.walk_info["at"] == [655, -385] and b.walk_info["problem"] == ""
            assert "pose_sit_write" in b.walk_info["missing"]                       # 还没放坐着的动画：说清楚放什么
        else:
            assert "挪不动她" in b.walk_info["problem"] and b.walk_info["at"] == [10, 20]


def test_describe_tells_where_she_is_and_what_is_missing():
    text = ue_body.describe({"world": "运行/模拟", "actor": True, "actor_name": "YuanDai", "motions": {"pose": 1},
                             "walk": {"home": True, "room": "bedroom", "spot": "desk", "camera": "CAM_bedroom_main",
                                      "at": [655, -385], "walking": False, "pose": "sit_pc", "playing": "",
                                      "missing": "没有 sit_pc 的动画（放 pose_sit_pc 或 pose_sit）",
                                      "problem": "挪不动她：要到 (1, 2)，她还在 (3, 4)"}})
    assert "bedroom" in text and "缺动画" in text and "挪不动她" in text
    assert "点“运行”" in ue_body.describe({"world": "编辑器（点“模拟”后才播动作）", "actor": True})


def test_in_view_and_choose_camera():
    loc, f, r, u = (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)
    assert ub.in_view(loc, f, r, u, 90, 60, (300, 100, 0))
    assert not ub.in_view(loc, f, r, u, 90, 60, (300, 400, 0))          # 太偏
    assert not ub.in_view(loc, f, r, u, 90, 60, (-300, 0, 0))           # 在背后
    sees = {"a": True, "b": True, "c": False}
    assert ub.choose_camera("a", sees, "c", "b", walking=True) == "a"   # 走路时现在这个还看得到：不切
    assert ub.choose_camera("c", sees, "c", "b", walking=True) == "b"   # 看不到了：目的地的
    assert ub.choose_camera("a", sees, "b", "", walking=False) == "b"   # 停下来：她所在房间的
    assert ub.choose_camera("a", {"a": False, "b": False}, "b", "", walking=True) == "b"   # 都看不到：所在房间的


GLTF_TURNED = lambda p: (-p[1] * 100 + 250.0, p[0] * 100 - 80.0)     # noqa: E731  房子导进 UE 时转了 90° 还挪了位置
OLD_WAY = lambda p: (p[0] * 100, -p[1] * 100)                         # noqa: E731  以前假设的：1 米 = 100 厘米，y → -Y


@pytest.mark.parametrize("to_ue", [GLTF_TURNED, OLD_WAY])
def test_fit_plan_to_ue_from_room_cameras(to_ue):
    """用 6 个房间镜头对位：不管房子导进来被怎么转、挪，算出来的换算都对（以前只认 y 反不反，转了 90° 她就走进窗户里）。"""
    pairs = [(n, p, to_ue(p)) for n, p in ub.CALIBRATION.items()]
    fit = ub.fit_plan_to_ue(pairs)
    assert fit["rms"] < 0.01 and fit["scale"] == pytest.approx(100.0) and not fit["dropped"]
    for p in [(3.2, 4.15), (2.0, 6.0), (7.25, 9.6)]:                  # 卧室门、玄关→厨房、客厅窗边
        assert ub.plan_to_ue(fit, p) == pytest.approx(to_ue(p))
    for b, (dx, dy) in [(0.0, (0, 1)), (90.0, (1, 0))]:                # 朝北、朝东（江）在 UE 里的方向
        u0, u1 = to_ue((0, 0)), to_ue((dx, dy))
        want = math.degrees(math.atan2(u1[1] - u0[1], u1[0] - u0[0]))
        assert (ub.plan_yaw(fit, b) - want + 180) % 360 - 180 == pytest.approx(0.0, abs=1e-6)
    # 有一个镜头被手动挪过（调过构图）：去掉它，其余的照样对得上
    moved = [(n, p, (u[0] + 120, u[1] - 90) if n == "CAM_kitchen_main" else u) for n, p, u in pairs]
    fit2 = ub.fit_plan_to_ue(moved)
    assert fit2["dropped"] == ["CAM_kitchen_main"] and fit2["rms"] < 0.01
    assert ub.plan_to_ue(fit2, (3.2, 4.15)) == pytest.approx(to_ue((3.2, 4.15)))


def test_body_walks_through_the_door_when_the_house_was_turned_on_import(monkeypatch):
    """房子在 UE 里转了 90°：她从卧室去客厅时经过的每个门口，在 UE 里都正好在门口（不往窗户那边走）。"""
    V = types.SimpleNamespace

    class Vector:
        def __init__(self, x, y, z):
            self.x, self.y, self.z = x, y, z

    class Rot:
        def __init__(self, roll=0.0, pitch=0.0, yaw=0.0):
            self.yaw = yaw

    class Actor:
        def __init__(self, label, loc):
            self.label, self.loc, self.rot = label, Vector(*loc), Rot()

        def get_actor_label(self):
            return self.label

        def get_actor_location(self):
            return self.loc

        def get_actor_rotation(self):
            return self.rot

        def set_actor_location_and_rotation(self, loc, rot, sweep, teleport):
            self.loc, self.rot = loc, rot

    class CameraActor(Actor):
        pass

    class Character(Actor):
        pass

    cams = [CameraActor(n, (*GLTF_TURNED(p), 150.0)) for n, p in ub.CALIBRATION.items()]
    fake = V(Vector=Vector, Rotator=Rot, CameraActor=CameraActor, Character=Character,
             GameplayStatics=V(get_all_actors_of_class=lambda world, cls: [c for c in cams if isinstance(c, cls)]))
    monkeypatch.setattr(ub, "unreal", fake)
    b = ub.Body.__new__(ub.Body)
    b.cfg = dict(ub.DEFAULT_CONFIG, cameras=False)
    b.walker, b.walk_info, b.world, b.assets, b.played, b.played_at = ub.Walker(), {}, "w", {}, "", 0
    b._reset_walk()
    b.mobility_checked = True
    b.actor = Character("YuanDai", (0, 0, 0))
    path = [[6.0, 4.0], [3.2, 4.15], [2.0, 6.0], [3.2, 7.6], [5.0, 9.0]]     # 卧室 → 卧室门 → 玄关/厨房 → 客厅
    b.walker.feed({"world": {"spot": "sofa", "room": "living", "at": {"pos": [5.0, 9.0], "face": 0.0},
                             "move": {"path": path, "dur": 12.0, "left": 12.0}}, "rooms": ROOMS}, 0.0)
    trail = []
    for k in range(130):
        b._walk(None, k * 0.1)
        trail.append((b.actor.loc.x, b.actor.loc.y))
    for door in path[1:4]:                                             # 每个门口她都经过了（UE 坐标）
        want = GLTF_TURNED(door)
        assert min(math.dist(t, want) for t in trail) < 15.0, door
    assert trail[-1] == pytest.approx(GLTF_TURNED((5.0, 9.0)))
    assert not b.walk_info["problem"] and "6 个镜头" in b.walk_info["fit"]

"""技能里给远黛在 UE 里跑的“量一量”脚本：在 UE 外只测纯函数（真 UE 里的部分没法在这里跑）。"""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(rel: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cm = _load("skills/ue-body-motions/scripts/ue_check_motion.py", "ue_check_motion")
rc = _load("skills/ue-room-lighting/scripts/ue_room_check.py", "ue_room_check")
ow = _load("skills/ue-room-lighting/scripts/ue_open_window.py", "ue_open_window")

I = (0.0, 0.0, 0.0, 1.0)


def _pose(arm_down_deg: float = 0.0, fore_twist: float = 0.0, yaw: float = 0.0):
    """一个简单的人：T 字（arm_down_deg=0）或者胳膊往下放（A 字），可以整体转 yaw、给左前臂加扭转。"""
    def rot(p):
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        return (p[0] * c - p[1] * s, p[0] * s + p[1] * c, p[2])

    f = {"pelvis": (0, 0, 100), "neck": (0, 0, 160)}
    for s, sign in (("l", 1), ("r", -1)):
        a = math.radians(arm_down_deg)
        d = (sign * math.cos(a), 0.0, -math.sin(a))
        sh = (sign * 20.0, 0.0, 150.0)
        el = tuple(sh[i] + d[i] * 30 for i in range(3))
        wr = tuple(el[i] + d[i] * 25 for i in range(3))
        mid = tuple(wr[i] + d[i] * 8 for i in range(3))
        f.update({f"clavicle_{s}": (sign * 5.0, 0.0, 150.0), f"upperarm_{s}": sh, f"lowerarm_{s}": el,
                  f"hand_{s}": wr, f"middle_{s}": mid,
                  f"index_{s}": (mid[0], mid[1] + 3, mid[2]), f"pinky_{s}": (mid[0], mid[1] - 3, mid[2])})
    out = {k: {"p": rot(v), "q": I} for k, v in f.items()}
    if fore_twist:
        axis = cm._sub(out["hand_l"]["p"], out["lowerarm_l"]["p"])
        out["lowerarm_l"]["q"] = cm.q_axis(axis, fore_twist)
    return out


def test_bone_names_from_both_skeletons_are_matched():
    ue4 = ["root", "pelvis", "neck_01", "upperarm_l", "lowerarm_l", "hand_l", "index_01_l", "upperarm_twist_01_l"]
    mix = ["mixamorig:Hips", "mixamorig:Neck", "mixamorig:LeftArm", "mixamorig:LeftForeArm", "mixamorig_LeftHand",
           "mixamorig:LeftHandIndex1"]
    a, b = cm.match_bones(ue4), cm.match_bones(mix)
    assert a["upperarm_l"] == "upperarm_l" and a["lowerarm_l"] == "lowerarm_l" and "upperarm_twist_01_l" not in a.values()
    assert b["upperarm_l"] == "mixamorig:LeftArm" and b["lowerarm_l"] == "mixamorig:LeftForeArm"
    assert b["hand_l"] == "mixamorig_LeftHand" and b["pelvis"] == "mixamorig:Hips"
    assert cm.category("Waving_Anim") == "wave" == cm.category("wave_01")
    assert cm.category("Bashful") == "shy" == cm.category("Bashful_01") and cm.category("Talking") == "talk"


def test_twist_math():
    assert abs(cm.twist_deg(cm.q_axis((1, 0, 0), 150), (1, 0, 0)) - 150) < 1e-6
    assert cm.twist_deg(cm.q_axis((0, 0, 1), 90), (1, 0, 0)) < 1e-6        # 绕别的轴转不算拧
    assert abs(cm.angle((1, 0, 0), (0, 1, 0)) - 90) < 1e-6
    v = cm.q_rotate(cm.q_axis((0, 0, 1), 90), (1, 0, 0))
    assert abs(v[1] - 1) < 1e-9


def test_same_motion_on_a_turned_skeleton_is_fine():
    """骨架整体朝向不同（Mixamo 朝 +Y、她朝别处）不算错。"""
    src = [_pose(a) for a in (0, 10, 20)]
    dst = [_pose(a, yaw=90) for a in (0, 10, 20)]
    res = cm.analyze(dst, _pose(yaw=90), src, _pose())
    assert res["arms"]["upper_l"]["max"] < 1 and "一致" in res["verdict"][0]


def test_t_pose_vs_a_pose_mismatch_is_reported():
    src = [_pose(0) for _ in range(5)]
    dst = [_pose(45) for _ in range(5)]
    res = cm.analyze(dst, _pose(45), src, _pose())
    assert 44 < res["arms"]["upper_l"]["mean"] < 46
    assert any("重定向姿势没对齐" in v for v in res["verdict"])


def test_candy_wrapper_forearm_is_reported_and_compared_with_the_source():
    ref = _pose()
    dst = [_pose(), _pose(fore_twist=160), _pose()]
    src = [_pose(), _pose(fore_twist=30), _pose()]
    res = cm.analyze(dst, ref, src, ref, times=[0.0, 1.5, 3.0])
    tw = res["twist"]["lowerarm_l"]
    assert abs(tw["her_max"] - 160) < 1e-6 and tw["at_s"] == 1.5 and abs(tw["source_max"] - 30) < 1e-6
    assert any("扭成麻花" in v and "左前臂" in v for v in res["verdict"])
    # 源动画本来就拧这么多：不算重定向的错
    res2 = cm.analyze(dst, ref, [_pose(), _pose(fore_twist=150), _pose()], ref)
    assert not any("扭成麻花" in v for v in res2["verdict"])


def test_motion_without_source_only_checks_twist():
    res = cm.analyze([_pose(), _pose()], _pose())
    assert res["arms"] == {} and "没有源动画" in res["verdict"][0]


def test_room_check_light_problems():
    box = rc.room_box((0, 0, 120), {"+X": 200, "-X": 200, "+Y": 300, "-Y": 300, "up": 150, "down": 120})
    assert box == ((-200, -300, 0), (200, 300, 270))
    assert rc.room_box((0, 0, 0), {"+X": 1}) is None
    assert rc.inside((0, 0, 100), box) and not rc.inside((0, 500, 100), box)
    ok = {"label": "A", "kind": "RectLightComponent", "loc": (0, 0, 250), "fwd": (0, 0, -1), "intensity": 10,
          "front_hit_cm": 250, "mobility": "ComponentMobility.MOVABLE"}
    assert rc.light_problems(ok, box, 10) == []
    wall = dict(ok, loc=(0, 450, 150), fwd=(0, 1, 0), front_hit_cm=8, front_hit="Wall", intensity=200,
                mobility="ComponentMobility.STATIONARY", use_temperature=True, temperature=9000)
    p = " ".join(rc.light_problems(wall, box, 10))
    for word in ("房间外面", "贴着墙", "亮很多", "偏冷", "可移动"):
        assert word in p
    up = dict(ok, fwd=(0, 0, 1))
    assert "朝上照" in " ".join(rc.light_problems(up, box, 10))
    assert rc.light_problems({"kind": "DirectionalLightComponent", "loc": (0, 0, 9999)}, box, 1) == []
    assert rc.twins([{"label": "A", "kind": "PointLightComponent", "loc": (0, 0, 0)},
                     {"label": "B", "kind": "PointLightComponent", "loc": (5, 0, 0)},
                     {"label": "C", "kind": "PointLightComponent", "loc": (500, 0, 0)}]) == [["A", "B"]]


def test_room_check_sun_and_window_notes():
    assert "地平线下" in rc.sun_problems(20, True, True, None)[0]
    assert rc.sun_problems(-35, True, True, None) == []
    assert "大气太阳光" in rc.sun_problems(-35, False, True, None)[0]
    assert "没有天空大气" in rc.sun_problems(-35, True, False, None)[0]
    assert "Wall_Out" in rc.sun_problems(-35, True, True, "Wall_Out")[0]
    assert "没有太阳光" in rc.sun_problems(None, None, True, None, has_sun=False)[0]
    assert "天空" in rc.window_notes([])[0]
    n = rc.window_notes([{"actor": "Cube_014", "dist_cm": 300, "visible": False, "editor_hidden_only": True,
                          "beyond_window": True},
                         {"actor": "Outer_Shell", "dist_cm": 340, "visible": True, "beyond_window": True}])
    assert "模拟" in n[0] and "Cube_014" in n[0] and "Outer_Shell" in n[1]
    n = rc.window_notes([{"actor": "curtain_2", "dist_cm": 250, "visible": True, "beyond_window": False}])
    assert "屋里挡在窗前" in n[0]


def test_room_check_compares_lights_with_the_blender_scene():
    assert rc.blend_key("Area.001") == rc.blend_key("BL_Area_001") == "area_001"
    assert rc.blend_key("Area") == rc.blend_key("BL_Area_000") == "area"
    assert rc.blend_key("curtain_2.003") == rc.blend_key("curtain_2_003")
    blend = {"reference": [{"name": "Cube.014", "location": [3.4429, 1.4367, 1.2091]},
                           {"name": "curtain_2.003", "location": [3.4174, -1.9256, 0.0]},
                           {"name": "Plane", "location": [-0.3849, 3.37, 1.2691]}],
             "lights": [{"name": "Sun", "type": "SUN", "direction": [-0.712, 0.5777, -0.3991]},
                        {"name": "Area", "type": "AREA", "location": [3.3404, 1.7431, 2.5049], "direction": [0, 0, -1],
                         "size_m": [0.0616, 3.254]},
                        {"name": "Area.002", "type": "AREA", "location": [0.4246, 3.36, 2.4434], "direction": [0, 1, 0],
                         "size_m": [0.0616, 5.7695]},
                        {"name": "Area.003", "type": "AREA", "location": [-0.7254, 3.36, 1.8734], "direction": [0, 1, 0]},
                        {"name": "Area.009", "type": "AREA", "location": [0, 0, 0], "hidden_in_render": True}]}
    off = (12.0, -40.0, 5.0)                       # glTF 导进来整体挪了一点
    refs = {r["name"].replace(".", "_"): rc.to_ue(r["location"], True, off) for r in blend["reference"]}
    lights = [{"label": "BL_Area_000", "loc": rc.to_ue([3.3404, 1.7431, 2.5049], True, off), "fwd": (0, 0, -1),
               "size": [6.2, 325.0]},
              {"label": "BL_Area_002", "loc": rc.to_ue([0.4246, -3.36, 2.4434], True, off), "fwd": (0, 1, 0),   # Y 没翻
               "size": [50.0, 50.0]}]
    res = rc.compare_blend(blend, lights, refs)
    assert res["matched_refs"] == 3 and res["fit"]["flip_y"] is True and res["fit"]["error_cm"] < 0.1
    assert res["fit"]["offset"] == [12.0, -40.0, 5.0]
    rows = {r["ue"]: r for r in res["lights"]}
    assert rows["BL_Area_000"]["problems"] == []
    p = " ".join(rows["BL_Area_002"]["problems"])
    assert "位置差 672" in p and "正好反了" in p and "大小应该是" in p
    assert res["missing_in_ue"] == ["Area.003"]                       # 藏起来的 Area.009 不算
    assert res["sun"]["pitch"] < -20 and abs(res["sun"]["yaw"] - (-140.9)) < 0.5
    assert rc.compare_blend(blend, lights, {})["fit"] is None


def test_open_window_accepts_window_actor_and_hide():
    assert ow.parse_args(["--apply", "--window=Cube_014", "--hide=Cube_014", "--hide=Box"]) == {
        "YD_APPLY": True, "YD_WINDOW_ACTOR": "Cube_014", "YD_HIDE": ["Cube_014", "Box"]}


# ---------------------------------------------------------------- 用假的 unreal 模块把整段跑一遍


class _V:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)


def _fake_unreal():
    import types
    u = types.ModuleType("unreal")
    u.Vector = _V

    class Actor:
        def __init__(self, label, loc=(0, 0, 0), fwd=(1, 0, 0), comps=(), temp_hidden=False, rot=(0, 0)):
            self.label, self.loc, self.fwd, self.comps, self.temp_hidden, self.rot = label, loc, fwd, list(comps), \
                temp_hidden, rot

        def get_actor_label(self):
            return self.label

        def get_actor_location(self):
            return _V(*self.loc)

        def get_actor_forward_vector(self):
            return _V(*self.fwd)

        def get_actor_rotation(self):
            return types.SimpleNamespace(pitch=self.rot[0], yaw=self.rot[1])

        def get_actor_bounds(self, only):
            return _V(*self.loc), _V(10, 10, 10)

        def get_components_by_class(self, cls):
            return [c for c in self.comps if isinstance(c, cls)]

        def get_component_by_class(self, cls):
            return next(iter(self.get_components_by_class(cls)), None)

        def is_temporarily_hidden_in_editor(self):
            return self.temp_hidden

        def get_editor_property(self, k):
            if k == "hidden":
                return False
            raise KeyError(k)

    class Comp:
        def __init__(self, **props):
            self.props = props

        def get_editor_property(self, k):
            return self.props[k]

        def is_visible(self):
            return True

    class LightComponentBase(Comp):
        pass

    class RectLightComponent(LightComponentBase):
        pass

    class DirectionalLightComponent(LightComponentBase):
        pass

    class SkyLightComponent(LightComponentBase):
        pass

    class PrimitiveComponent(Comp):
        pass

    class ExponentialHeightFogComponent(Comp):
        pass

    for c in (Actor, LightComponentBase, RectLightComponent, DirectionalLightComponent, SkyLightComponent,
              PrimitiveComponent, ExponentialHeightFogComponent):
        setattr(u, c.__name__, c)
    for name in ("SkyAtmosphere", "PostProcessVolume", "ExponentialHeightFog"):
        setattr(u, name, type(name, (Actor,), {}))
    u.TraceTypeQuery = types.SimpleNamespace(TRACE_TYPE_QUERY1=1)
    u.DrawDebugTrace = types.SimpleNamespace(NONE=0)
    return u, Actor, Comp


def test_room_check_runs_against_a_fake_ue(monkeypatch, capsys):
    import sys
    import types
    u, Actor, Comp = _fake_unreal()
    cube = Actor("Cube_014", (0, 300, 150), comps=[u.PrimitiveComponent()], temp_hidden=True)
    shell = Actor("Outer_Shell", (0, 400, 150), comps=[u.PrimitiveComponent()])
    walls = Actor("Room", (0, 0, 0), comps=[u.PrimitiveComponent()])
    lights = [Actor("BL_Area_000", (0, 0, 260), (0, 0, -1),
                    [u.RectLightComponent(intensity=10.0, intensity_units="CANDELAS", mobility="MOVABLE",
                                          cast_shadows=True, use_temperature=False, temperature=6500,
                                          light_color=types.SimpleNamespace(r=1, g=0.8, b=0.6))]),
              Actor("BL_Area_001", (0, 290, 150), (0, 1, 0),
                    [u.RectLightComponent(intensity=200.0, intensity_units="LUMENS", mobility="STATIONARY",
                                          cast_shadows=True, use_temperature=False, temperature=6500,
                                          light_color=types.SimpleNamespace(r=1, g=1, b=1))]),
              Actor("Sun", (0, 0, 500), (0, 0, 1), [u.DirectionalLightComponent(
                  intensity=10.0, atmosphere_sun_light=False, mobility="MOVABLE")], rot=(30, 0))]
    actors = [Actor("YuanDai", (0, 0, 0)), cube, shell, walls, u.SkyAtmosphere("Sky")] + lights

    def trace(world, s, e, ch, cplx, ignore, dbg, me):
        """房间是 x ±200、y ±300、z 0–270 的盒子；+Y 墙上开了窗（z 100–200, |x|<100），窗口有 Cube_014，外面 y=400 有外壳。"""
        d = (e.x - s.x, e.y - s.y, e.z - s.z)
        best = None
        for axis, val, who in ((0, 200, walls), (0, -200, walls), (1, -300, walls), (2, 0, walls), (2, 270, walls),
                               (1, 300, "wall_or_window"), (1, 400, shell)):
            p0 = (s.x, s.y, s.z)[axis]
            if d[axis] == 0 or (val - p0) / d[axis] <= 1e-6 or (val - p0) / d[axis] > 1:
                continue
            t = (val - p0) / d[axis]
            hit = (s.x + d[0] * t, s.y + d[1] * t, s.z + d[2] * t)
            if who == "wall_or_window":
                who = cube if abs(hit[0]) < 100 and 100 < hit[2] < 200 else walls
            if who in ignore or (best and best[0] <= t):
                continue
            best = (t, who, hit)
        if best is None:
            return None
        return types.SimpleNamespace(to_tuple=lambda: (True, False, best[0], 0.0, _V(*best[2]), _V(*best[2]),
                                                       None, None, None, best[1]))

    u.SystemLibrary = types.SimpleNamespace(line_trace_single=trace)
    u.get_editor_subsystem = lambda cls: types.SimpleNamespace(get_all_level_actors=lambda: actors,
                                                               get_editor_world=lambda: "world")
    u.EditorActorSubsystem = u.UnrealEditorSubsystem = object
    monkeypatch.setitem(sys.modules, "unreal", u)
    g = {"YD_WINDOW_ACTOR": "Cube_014", "YD_BLEND_JSON": str(ROOT / "bedroom_scene_info.json")}
    exec(compile((ROOT / "skills/ue-room-lighting/scripts/ue_room_check.py").read_text(encoding="utf-8"),
                 "ue_room_check.py", "exec"), g)
    import json
    out = json.loads(capsys.readouterr().out)
    assert out["room"]["trace_ok"] and out["room"]["dist_cm"]["+Y"] == 300
    notes = " ".join(out["notes"])
    for word in ("地平线下", "大气太阳光", "Cube_014", "模拟", "单位不统一", "可移动"):
        assert word in notes, word
    hits = out["window"]["hits"]
    assert hits[0]["actor"] == "Cube_014" and hits[0]["editor_hidden_only"] and hits[1]["actor"] == "Outer_Shell"
    assert out["sun"]["pitch"] == 30 and out["editor_only_hidden"] == ["Cube_014"]
    assert out["blender"]["matched_refs"] == 1 and out["blender"]["sun"]["pitch"] < -20   # 只有 Cube_014 对得上
    a0 = next(x for x in out["lights"] if x["label"] == "BL_Area_000")
    assert a0["problems"] == [] and a0["front_hit_cm"] == 260


def test_motion_check_runs_against_a_fake_ue(monkeypatch, capsys):
    import sys
    import types
    u, Actor, Comp = _fake_unreal()

    class Asset:
        def __init__(self, name, frames, skeleton):
            self.name, self.frames, self.skeleton = name, frames, skeleton

        def get_name(self):
            return self.name

        def get_play_length(self):
            return 3.0

        def get_editor_property(self, k):
            return self.skeleton

    class AnimSequence(Asset):
        pass

    class SkeletalMesh(Asset):
        pass

    ue4 = {"pelvis": "pelvis", "neck": "neck_01", "upperarm_l": "upperarm_l", "upperarm_r": "upperarm_r",
           "lowerarm_l": "lowerarm_l", "lowerarm_r": "lowerarm_r", "hand_l": "hand_l", "hand_r": "hand_r",
           "clavicle_l": "clavicle_l", "clavicle_r": "clavicle_r", "middle_l": "middle_01_l"}
    mix = {k: "mixamorig:" + v for k, v in {"pelvis": "Hips", "neck": "Neck", "upperarm_l": "LeftArm",
                                            "upperarm_r": "RightArm", "lowerarm_l": "LeftForeArm",
                                            "lowerarm_r": "RightForeArm", "hand_l": "LeftHand", "hand_r": "RightHand",
                                            "clavicle_l": "LeftShoulder", "clavicle_r": "RightShoulder",
                                            "middle_l": "LeftHandMiddle1"}.items()}

    def as_bones(pose, names):
        return {names[k]: v for k, v in pose.items() if k in names}

    assets = {
        "/Game/YuanDai/Motions/wave_01": AnimSequence("wave_01", [as_bones(_pose(45), ue4)] * 3, "ue4"),
        "/Game/YuanDai/Motions/idle_01": AnimSequence("idle_01", [as_bones(_pose(), ue4)] * 3, "ue4"),
        "/Game/YuanDai/MotionsSource/Waving_Anim": AnimSequence("Waving_Anim", [as_bones(_pose(), mix)] * 3, "mix"),
        "/Game/YuanDai/MotionsSource/Waving": SkeletalMesh("Waving", [], "mix"),
    }
    refs = {"ue4": as_bones(_pose(), ue4), "mix": as_bones(_pose(), mix)}

    class Pose:
        def __init__(self, bones, ref):
            self.bones, self.ref = bones, ref

    def tf(v):
        return types.SimpleNamespace(translation=_V(*v["p"]), rotation=types.SimpleNamespace(
            x=v["q"][0], y=v["q"][1], z=v["q"][2], w=v["q"][3]))

    u.AnimPoseExtensions = types.SimpleNamespace(
        get_anim_pose_at_time=lambda a, t, o: Pose(a.frames[min(2, int(t))], refs[a.skeleton]),
        get_bone_names=lambda p: list(p.bones),
        get_bone_pose=lambda p, b, s: tf(p.bones[b]),
        get_ref_bone_pose=lambda p, b, s: tf(p.ref[b]))
    u.AnimPoseSpaces = types.SimpleNamespace(WORLD="world")
    u.AnimPoseEvaluationOptions = lambda: types.SimpleNamespace(set_editor_property=lambda k, v: None)
    u.AnimSequence, u.SkeletalMesh = AnimSequence, SkeletalMesh
    u.EditorAssetLibrary = types.SimpleNamespace(
        list_assets=lambda path, rec, folders: [k + "." + k.rsplit("/", 1)[1] for k in assets if k.startswith(path)],
        load_asset=lambda p: assets[p])
    u.SkeletalMeshComponent = Comp
    u.get_editor_subsystem = lambda cls: types.SimpleNamespace(get_all_level_actors=lambda: [])
    u.EditorActorSubsystem = object
    monkeypatch.setitem(sys.modules, "unreal", u)
    exec(compile((ROOT / "skills/ue-body-motions/scripts/ue_check_motion.py").read_text(encoding="utf-8"),
                 "ue_check_motion.py", "exec"), {"YD_SAMPLES": 3})
    import json
    out = json.loads(capsys.readouterr().out)
    by = {m["motion"]: m for m in out["motions"]}
    assert by["wave_01"]["source"] == "Waving_Anim" and "error" not in by["wave_01"]
    assert any("重定向姿势没对齐" in v for v in by["wave_01"]["verdict"])
    assert by["idle_01"]["source"] is None and "没有源动画" in by["idle_01"]["verdict"][0]

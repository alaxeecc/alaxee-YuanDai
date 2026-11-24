"""量一量 Motions 里的动作：胳膊和原动画（Mixamo 源）是不是一个方向、有没有扭成麻花。

你（远黛）看不到画面，别凭感觉说“胳膊没问题”，先跑这个，拿数字说话。在 UE 里用 ue_python 运行：

    exec(open(r"<技能目录>/scripts/ue_check_motion.py", encoding="utf-8").read(), {})

可选参数（放在后面那个字典里）：
- "YD_ONLY": ["wave_01"]                      只量这几个
- "YD_PAIRS": {"wave_01": "/Game/YuanDai/MotionsSource/Waving_Anim"}   手动指定源动画（自动配不上时）
- "YD_SAMPLES": 24                            每个动画取多少帧
- "YD_MOTIONS" / "YD_SOURCES"                 两个文件夹（默认 /Game/YuanDai/Motions、/Game/YuanDai/MotionsSource）

怎么量的：每一帧在“身体坐标系”（左右肩连线 + 骨盆到脖子）里比较上臂、前臂、手、手心的朝向，
所以两套骨架的骨头轴向不一样、整体朝向不一样都不影响。另外单独看她的前臂、手腕相对参考姿势转了多少度
（人的前臂最多转九十度左右，一百多度就是扭成麻花了），也和源动画同一处比较。

输出一段 JSON，每个动画一条：arms（各部位和源动画差多少度，平均 / 最大 / 最大在第几秒）、twist（她和源各转了多少度）、
verdict（结论，平常话）。没有源动画的（比如 idle_01）只看扭转。
只用 UE 自带的 Python 接口（AnimPoseExtensions）；某个函数这个版本没有会写进 errors，不会半途崩掉。
"""
from __future__ import annotations

import json
import math
import re

try:
    import unreal
except ImportError:  # 不在 UE 里（测试）：只用下面的纯函数
    unreal = None

MOTIONS = "/Game/YuanDai/Motions"
SOURCES = "/Game/YuanDai/MotionsSource"

# 部位 → 这个部位在 UE4 小白人骨架 / Mixamo 骨架里的名字（小写、去掉 mixamorig 前缀后比较）
PARTS = {
    "pelvis": ("pelvis", "hips"),
    "neck": ("neck_01", "neck"),
}
for _s, _side in (("l", "left"), ("r", "right")):
    PARTS.update({
        f"clavicle_{_s}": (f"clavicle_{_s}", f"{_side}shoulder"),
        f"upperarm_{_s}": (f"upperarm_{_s}", f"{_side}arm"),
        f"lowerarm_{_s}": (f"lowerarm_{_s}", f"{_side}forearm"),
        f"hand_{_s}": (f"hand_{_s}", f"{_side}hand"),
        f"index_{_s}": (f"index_01_{_s}", f"{_side}handindex1"),
        f"middle_{_s}": (f"middle_01_{_s}", f"{_side}handmiddle1"),
        f"pinky_{_s}": (f"pinky_01_{_s}", f"{_side}handpinky1"),
    })

# 动画名字 → 哪一类（和 UE 里的接收脚本一样；Mixamo 原名也认）
_CATS = ("lean_in", "greet", "laugh", "think", "wave", "talk", "idle", "shy", "pout")
_ALIASES = {"lean": "lean_in", "waving": "wave", "bashful": "shy", "embarrass": "shy"}

DIR_MEAN_BAD = 25.0     # 平均差这么多度：整体方向偏了
DIR_MAX_BAD = 50.0      # 某些帧差这么多度
TWIST_BAD = 110.0       # 前臂 / 手腕相对参考姿势转这么多度：扭成麻花
TWIST_MORE = 45.0       # 而且比源动画同一处多转这么多


def norm_bone(name: str) -> str:
    n = str(name).lower()
    return re.sub(r"^mixamorig\d*[:_]?", "", n)


def match_bones(names) -> dict:
    """骨架里的骨头名字 → {部位: 实际名字}（找不到的部位不放）。"""
    by = {norm_bone(n): str(n) for n in names}
    out = {}
    for part, cands in PARTS.items():
        for c in cands:
            if c in by:
                out[part] = by[c]
                break
    return out


def category(name: str) -> str:
    n = re.sub(r"^(a_|am_|anim_)", "", str(name).lower())
    for c in sorted(_CATS, key=len, reverse=True):
        if n.startswith(c):
            return c
    for a, c in _ALIASES.items():
        if n.startswith(a):
            return c
    return ""


# ---------------------------------------------------------------- 向量 / 四元数（x, y, z, w）


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-9 else None


def angle(a, b) -> float:
    ua, ub = _unit(a), _unit(b)
    if ua is None or ub is None:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(ua, ub)))))


def q_conj(q):
    return (-q[0], -q[1], -q[2], q[3])


def q_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def q_rotate(q, v):
    p = q_mul(q_mul(q, (v[0], v[1], v[2], 0.0)), q_conj(q))
    return (p[0], p[1], p[2])


def q_axis(axis, deg):
    u = _unit(axis)
    s = math.sin(math.radians(deg) / 2)
    return (u[0] * s, u[1] * s, u[2] * s, math.cos(math.radians(deg) / 2))


def twist_deg(q, axis) -> float:
    """q 绕 axis（单位向量）转了多少度（0–180，只看绕自身轴拧的那一部分）。"""
    u = _unit(axis)
    if u is None:
        return 0.0
    proj = q[0] * u[0] + q[1] * u[1] + q[2] * u[2]
    return math.degrees(2 * math.atan2(abs(proj), abs(q[3])))


# ---------------------------------------------------------------- 一帧：{部位: {"p": (x,y,z), "q": (x,y,z,w)}}


def body_frame(f):
    try:
        lat = _unit(_sub(f["upperarm_l"]["p"], f["upperarm_r"]["p"]))
        up0 = _sub(f["neck"]["p"], f["pelvis"]["p"])
    except KeyError:
        return None
    if lat is None:
        return None
    up = _unit(_sub(up0, tuple(lat[i] * _dot(up0, lat) for i in range(3))))
    if up is None:
        return None
    return lat, up, _cross(up, lat)


def _local(v, fr):
    return (_dot(v, fr[0]), _dot(v, fr[1]), _dot(v, fr[2]))


def arm_dirs(f) -> dict:
    """上臂、前臂、手、手心在身体坐标系里的朝向。"""
    fr = body_frame(f)
    if fr is None:
        return {}
    out = {}
    for s in ("l", "r"):
        P = {k: v["p"] for k, v in f.items()}
        try:
            out[f"upper_{s}"] = _local(_sub(P[f"lowerarm_{s}"], P[f"upperarm_{s}"]), fr)
            out[f"fore_{s}"] = _local(_sub(P[f"hand_{s}"], P[f"lowerarm_{s}"]), fr)
        except KeyError:
            continue
        if f"middle_{s}" in P:
            out[f"hand_{s}"] = _local(_sub(P[f"middle_{s}"], P[f"hand_{s}"]), fr)
        if f"index_{s}" in P and f"pinky_{s}" in P:
            out[f"palm_{s}"] = _local(_cross(_sub(P[f"index_{s}"], P[f"hand_{s}"]),
                                             _sub(P[f"pinky_{s}"], P[f"hand_{s}"])), fr)
    return out


# (被量的骨头, 它的父骨头, 它指向的下一个部位) —— 量“被量的骨头相对父骨头、绕自身轴”比参考姿势多拧了多少
_TWISTS = [(f"{c}_{s}", f"{p}_{s}", f"{n}_{s}") for s in ("l", "r")
           for c, p, n in (("upperarm", "clavicle", "lowerarm"), ("lowerarm", "upperarm", "hand"),
                           ("hand", "lowerarm", "middle"))]


def twists(f, ref) -> dict:
    out = {}
    for c, p, n in _TWISTS:
        if not all(k in f and k in ref for k in (c, p, n)):
            continue
        rel = q_mul(q_conj(f[p]["q"]), f[c]["q"])
        rel_ref = q_mul(q_conj(ref[p]["q"]), ref[c]["q"])
        delta = q_mul(q_conj(rel_ref), rel)
        axis = q_rotate(q_conj(ref[c]["q"]), _sub(ref[n]["p"], ref[c]["p"]))
        out[c] = twist_deg(delta, axis)
    return out


_PART_ZH = {"upper": "上臂", "fore": "前臂", "hand": "手", "palm": "手心", "upperarm": "上臂",
            "lowerarm": "前臂"}


def _zh(key: str) -> str:
    base, _, s = key.rpartition("_")
    return ("左" if s == "l" else "右") + _PART_ZH.get(base, base)


def analyze(dst_frames, dst_ref, src_frames=None, src_ref=None, times=None) -> dict:
    """她的动画（dst）和源动画（src）逐帧比较，给出结论。帧数不同就按比例对齐。"""
    times = times or [float(i) for i in range(len(dst_frames))]
    res: dict = {"frames": len(dst_frames), "arms": {}, "twist": {}, "verdict": []}
    tw_dst: dict = {}
    for i, f in enumerate(dst_frames):
        for k, v in twists(f, dst_ref).items():
            if v > tw_dst.get(k, (-1, 0))[0]:
                tw_dst[k] = (v, times[i])
    tw_src: dict = {}
    if src_frames and src_ref:
        for f in src_frames:
            for k, v in twists(f, src_ref).items():
                tw_src[k] = max(tw_src.get(k, 0.0), v)
        diffs: dict = {}
        for i, f in enumerate(dst_frames):
            j = round(i * (len(src_frames) - 1) / max(1, len(dst_frames) - 1))
            a, b = arm_dirs(f), arm_dirs(src_frames[j])
            for k in a.keys() & b.keys():
                diffs.setdefault(k, []).append((angle(a[k], b[k]), times[i]))
        for k in sorted(diffs):
            vals = diffs[k]
            worst = max(vals)
            res["arms"][k] = {"mean": round(sum(v for v, _ in vals) / len(vals), 1), "max": round(worst[0], 1),
                              "at_s": round(worst[1], 2)}
    for k in sorted(tw_dst):
        v, t = tw_dst[k]
        res["twist"][k] = {"her_max": round(v, 1), "at_s": round(t, 2)}
        if k in tw_src:
            res["twist"][k]["source_max"] = round(tw_src[k], 1)
    v = res["verdict"]
    off = [k for k, d in res["arms"].items() if k.split("_")[0] in ("upper", "fore") and d["mean"] > DIR_MEAN_BAD]
    if off:
        v.append("整条胳膊的方向一直和原动画不一样（" + "、".join(_zh(k) for k in off) +
                 "）：多半是重定向姿势没对齐（Mixamo 是 T 字、她是 A 字），对齐后重新重定向")
    spiky = [k for k, d in res["arms"].items() if d["max"] > DIR_MAX_BAD and k not in off]
    if spiky:
        v.append("某些帧差得很多（" + "、".join(f"{_zh(k)} {res['arms'][k]['max']}° 在 {res['arms'][k]['at_s']} 秒"
                                         for k in spiky) + "）：手臂 IK / 极向量把肘或手腕拧反了，试试关掉手臂链的 IK")
    twisted = [k for k, d in res["twist"].items()
               if d["her_max"] > TWIST_BAD and d["her_max"] - d.get("source_max", 0.0) > TWIST_MORE]
    if twisted:
        v.append("扭成麻花：" + "、".join(f"{_zh(k)}比参考姿势多拧了 {res['twist'][k]['her_max']}°"
                                       f"（源动画最多 {res['twist'][k].get('source_max', '?')}°）" for k in twisted) +
                 "：重定向时这节骨头的朝向 / 滚转没对上")
    if not v:
        if res["arms"]:
            worst = max((d["max"] for d in res["arms"].values()), default=0.0)
            v.append(f"胳膊和原动画一致（最多差 {round(worst, 1)}°），扭转也正常")
        elif res["twist"]:
            v.append("没有源动画可比；前臂 / 手腕的扭转在正常范围")
        else:
            v.append("没量出来：骨架里没找到胳膊的骨头")
    return res


# ---------------------------------------------------------------- 在 UE 里


def _tf(t):
    p, q = t.translation, t.rotation
    return {"p": (p.x, p.y, p.z), "q": (q.x, q.y, q.z, q.w)}


def _pose(result):
    if isinstance(result, tuple):
        for x in result:
            if type(x).__name__ == "AnimPose":
                return x
        return result[-1]
    return result


def _length(anim) -> float:
    for f in (lambda: anim.get_play_length(), lambda: unreal.AnimationLibrary.get_sequence_length(anim)):
        try:
            return float(f())
        except Exception:  # noqa: BLE001
            continue
    return 0.0


def _pose_at(anim, t, opts):
    ape = unreal.AnimPoseExtensions
    try:
        return _pose(ape.get_anim_pose_at_time(anim, t, opts))
    except AttributeError:
        fps = 30.0
        try:
            rate = anim.get_editor_property("target_frame_rate")
            fps = rate.numerator / max(1, rate.denominator)
        except Exception:  # noqa: BLE001
            pass
        return _pose(ape.get_anim_pose_at_frame(anim, int(round(t * fps)), opts))


def sample(anim, mesh=None, n: int = 24):
    """取 n 帧：返回 (帧列表, 参考姿势, 时间列表)。"""
    ape = unreal.AnimPoseExtensions
    world = unreal.AnimPoseSpaces.WORLD
    opts = unreal.AnimPoseEvaluationOptions()
    if mesh is not None:
        try:
            opts.set_editor_property("optional_skeletal_mesh", mesh)
        except Exception:  # noqa: BLE001
            pass
    length = _length(anim)
    first = _pose_at(anim, 0.0, opts)
    bones = match_bones(str(b) for b in ape.get_bone_names(first))
    ref = {k: _tf(ape.get_ref_bone_pose(first, b, world)) for k, b in bones.items()}
    frames, times = [], []
    for i in range(n):
        t = length * i / (n - 1) if n > 1 else 0.0
        pose = first if i == 0 else _pose_at(anim, t, opts)
        frames.append({k: _tf(ape.get_bone_pose(pose, b, world)) for k, b in bones.items()})
        times.append(t)
    return frames, ref, times


def _anims(path):
    eal = unreal.EditorAssetLibrary
    out = []
    for p in eal.list_assets(path, True, False):
        a = eal.load_asset(p.split(".")[0])
        if isinstance(a, unreal.AnimSequence):
            out.append(a)
    return out


def _skel(a):
    try:
        return a.get_editor_property("skeleton")
    except Exception:  # noqa: BLE001
        return None


def _her_mesh():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in eas.get_all_level_actors():
        if a.get_actor_label() == "YuanDai":
            c = a.get_component_by_class(unreal.SkeletalMeshComponent)
            for f in (lambda: c.get_skeletal_mesh_asset(), lambda: c.get_editor_property("skeletal_mesh")):
                try:
                    m = f()
                    if m is not None:
                        return m
                except Exception:  # noqa: BLE001
                    continue
    return None


def main(g: dict) -> dict:
    errors: list[str] = []
    n = int(g.get("YD_SAMPLES", 24))
    only = set(g.get("YD_ONLY") or [])
    pairs = dict(g.get("YD_PAIRS") or {})
    eal = unreal.EditorAssetLibrary
    mine = [a for a in _anims(g.get("YD_MOTIONS", MOTIONS)) if not only or a.get_name() in only]
    sources = []
    try:
        sources = _anims(g.get("YD_SOURCES", SOURCES))
    except Exception as e:  # noqa: BLE001
        errors.append(f"源动画文件夹读不了：{e}")
    src_meshes = []
    try:
        for p in eal.list_assets(g.get("YD_SOURCES", SOURCES), True, False):
            a = eal.load_asset(p.split(".")[0])
            if isinstance(a, unreal.SkeletalMesh):
                src_meshes.append(a)
    except Exception:  # noqa: BLE001
        pass
    her = _her_mesh()
    out = {"her_mesh": her.get_name() if her else None, "motions": [], "errors": errors}
    for anim in mine:
        name = anim.get_name()
        item: dict = {"motion": name, "source": None}
        try:
            src = None
            if name in pairs:
                src = eal.load_asset(str(pairs[name]).split(".")[0])
            else:
                cat = category(name)
                for s in sources:
                    if cat and category(s.get_name()) == cat:
                        src = s
                        break
            dst_frames, dst_ref, times = sample(anim, her, n)
            src_frames = src_ref = None
            if src is not None:
                item["source"] = src.get_name()
                sk = _skel(src)
                mesh = next((m for m in src_meshes if _skel(m) == sk), None)
                src_frames, src_ref, _ = sample(src, mesh, n)
            item.update(analyze(dst_frames, dst_ref, src_frames, src_ref, times))
        except Exception as e:  # noqa: BLE001
            item["error"] = f"{type(e).__name__}: {e}"
        out["motions"].append(item)
    if not mine:
        errors.append("Motions 里没有动画序列")
    return out


if unreal is not None:
    print(json.dumps(main(dict(globals())), ensure_ascii=False, indent=1))

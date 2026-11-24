"""量一量房间：每盏灯在不在屋里、朝哪照、有没有对着墙；窗外是什么、为什么是黑的；太阳照不照得进来。

你（远黛）看不到画面，别凭名字猜灯的位置对不对，先跑这个。在 UE 里用 ue_python 运行：

    exec(open(r"<技能目录>/scripts/ue_room_check.py", encoding="utf-8").read(), {"YD_WINDOW_ACTOR": "Cube_014"})

- YD_WINDOW_ACTOR：窗户位置上的一个物体（原来挡窗的板、窗框、玻璃都行）；或者 "YD_WINDOW": [x, y, z]（厘米）。
  不给就不量窗外。
- 只看不改。用射线（line trace）在关卡里量距离，所以模型要有碰撞；量不到地板时 room.trace_ok 是 False，
  这时“窗外有什么、灯对着墙”这几项不可信（会写在 notes 里）。

输出 JSON：
- room：从她身边（胸口高度）往四周、上下量到墙 / 天花板 / 地板的距离，和碰到的是哪个物体。
- lights：每盏灯的类型、位置、朝向、强度和单位、颜色 / 色温、可移动性、是不是藏起来了，以及 problems（平常话）。
- window：从屋里朝窗户方向一路量出去碰到的东西（visible 是 False 的不会显示，但“只在编辑器里藏起来”的模拟时会出现）。
- sun / sky / exposure：太阳朝向（pitch 大于 0 是朝上照 = 太阳在地平线下 = 天黑）、阳光从窗口进来会被什么挡住、
  有没有大气、天光、曝光锁在多少。
- editor_only_hidden：只在编辑器里点了眼睛藏起来的物体 —— 点“模拟”或运行时它们会重新出现、继续挡光。
- blender：给了 "YD_BLEND_JSON"（Blender 导出的 bedroom_scene_info.json 的完整路径）就逐盏对照原作：
  先用同名参照物（Cube.014 ↔ Cube_014、curtain_2.003 ↔ curtain_2_003）算出 Blender → UE 的换算，
  再看每盏 BL_ 灯的位置差多少厘米、方向差多少度、大小对不对，还有太阳应该是什么朝向。
- sky_spheres：包住整个场景的大球（天空球）。材质是黑的 / 没设好时会盖住大气天空，窗外一片黑。
- notes：总结出来的问题，按要紧程度排。
"""
from __future__ import annotations

import json
import math

try:
    import unreal
except ImportError:  # 不在 UE 里（测试）：只用下面的纯函数
    unreal = None

PROBE = {"+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0), "up": (0, 0, 1), "down": (0, 0, -1)}
FAR = 3000.0


def room_box(center, dists: dict):
    """她身边往 ±X ±Y 上下量到的距离 → 房间的盒子 ((xmin, ymin, zmin), (xmax, ymax, zmax))；量不全就是 None。"""
    if any(dists.get(k) is None for k in PROBE):
        return None
    return ((center[0] - dists["-X"], center[1] - dists["-Y"], center[2] - dists["down"]),
            (center[0] + dists["+X"], center[1] + dists["+Y"], center[2] + dists["up"]))


def inside(p, box, margin: float = 30.0) -> bool:
    return all(box[0][i] - margin <= p[i] <= box[1][i] + margin for i in range(3))


def light_problems(light: dict, box, median: float | None) -> list[str]:
    """一盏灯的毛病（平常话）。light: kind, loc, fwd, intensity, units, front_hit_cm, visible, mobility, temperature…"""
    out = []
    kind = light.get("kind", "")
    if kind in ("DirectionalLightComponent", "SkyLightComponent"):
        return out
    if not light.get("visible", True):
        out.append("藏起来了 / 不可见，不发光")
    if box is not None and not inside(light["loc"], box):
        out.append("在房间外面（或者墙里），照不到屋里")
    front = light.get("front_hit_cm")
    if kind in ("RectLightComponent", "SpotLightComponent") and front is not None and front < 25:
        out.append(f"正前方 {round(front)} 厘米就碰到 {light.get('front_hit') or '东西'}：贴着墙照"
                   "（LED 墙那种洗墙灯带是故意的，原作就这样；别的灯就是方向反了）")
    fwd = light.get("fwd")
    if kind in ("RectLightComponent", "SpotLightComponent") and fwd and fwd[2] > 0.5:
        out.append("朝上照（天花板灯槽是故意的；别的灯想照屋里要朝下或朝人）")
    inten = light.get("intensity")
    if median and inten and inten > median * 8:
        out.append(f"比别的灯亮很多（{round(inten, 1)}，大家中间值 {round(median, 1)}），可能是这盏灯把画面弄怪")
    if light.get("use_temperature") and light.get("temperature") and light["temperature"] > 6500:
        out.append(f"色温 {round(light['temperature'])}K 偏冷偏蓝")
    if "STATIONARY" in str(light.get("mobility", "")).upper() or "STATIC" in str(light.get("mobility", "")).upper():
        out.append("不是可移动（Movable）：Lumen 下要改成可移动，不然会有红叉 / 不投影")
    return out


def twins(lights: list[dict], dist: float = 15.0) -> list[list[str]]:
    """几乎在同一个位置的灯（重复放了）。"""
    out = []
    for i, a in enumerate(lights):
        for b in lights[i + 1:]:
            if a.get("kind") == b.get("kind") and math.dist(a["loc"], b["loc"]) < dist:
                out.append([a["label"], b["label"]])
    return out


def sun_problems(pitch: float | None, atmosphere_sun: bool | None, has_atmosphere: bool, blocked_by: str | None,
                 has_sun: bool = True) -> list[str]:
    out = []
    if not has_sun:
        return ["关卡里没有太阳光（DirectionalLight）：窗外是黑的、也没有阳光"]
    if pitch is not None and pitch > -2:
        out.append(f"太阳光 pitch 是 {round(pitch, 1)}°（朝上或平着照）= 太阳在地平线下：天是黑的、没有阳光。"
                   "改成负数，比如 -35")
    if has_atmosphere and atmosphere_sun is False:
        out.append("太阳光没勾“大气太阳光”（Atmosphere Sun Light）：天空大气没有太阳，天是黑的")
    if not has_atmosphere:
        out.append("没有天空大气（SkyAtmosphere）：窗外没有天空")
    if blocked_by:
        out.append(f"阳光从窗口方向进不来：被 {blocked_by} 挡住")
    return out


def window_notes(hits: list[dict]) -> list[str]:
    """从屋里往窗外一路碰到的东西 → 平常话。hits 依次是 {actor, dist_cm, visible, editor_hidden_only}。"""
    if not hits:
        return ["窗外什么也没有（射线一直飞出去了）：那里应该能看到天空；如果还是黑的，看 sun / sky 那几项"]
    out = []
    for h in hits:
        if h.get("visible", True) and h.get("beyond_window") is False:
            out.append(f"屋里挡在窗前的：{h['actor']}（{round(h['dist_cm'])} 厘米）")
            continue
        if h.get("editor_hidden_only"):
            out.append(f"{h['actor']}（{round(h['dist_cm'])} 厘米）只在编辑器里藏起来了：点“模拟”/ 运行时会重新出现，"
                       "把窗挡成一块黑。要真藏：把它的“可见”（Visible）关掉并勾“游戏中隐藏”，或者删掉")
        elif h.get("visible", True):
            out.append(f"窗外 {round(h['dist_cm'])} 厘米处是 {h['actor']}，挡住了天空")
            break
    return out


def blend_key(name: str) -> str:
    """Blender 名字 / UE 标签 → 用来配对的名字：Area.001 ↔ BL_Area_001，Area ↔ BL_Area_000，Cube.014 ↔ Cube_014。"""
    n = str(name).lower().replace(".", "_")
    if n.startswith("bl_"):
        n = n[3:]
    return n[:-4] if n.endswith("_000") else n


def to_ue(p, flip_y: bool = True, offset=(0.0, 0.0, 0.0)):
    return (p[0] * 100 + offset[0], (-p[1] if flip_y else p[1]) * 100 + offset[1], p[2] * 100 + offset[2])


def to_ue_dir(d, flip_y: bool = True):
    return (d[0], -d[1] if flip_y else d[1], d[2])


def fit_blend(pairs: list) -> dict | None:
    """同名参照物 [(Blender 米, UE 厘米), ...] → 换算（翻不翻 Y、平移多少）和误差（厘米）。"""
    best = None
    for flip in (True, False):
        raw = [(to_ue(b, flip), u) for b, u in pairs]
        if not raw:
            return None
        off = tuple(sum(u[i] - r[i] for r, u in raw) / len(raw) for i in range(3))
        err = max(math.dist(to_ue(b, flip, off), u) for b, u in pairs)
        if best is None or err < best["error_cm"]:
            best = {"flip_y": flip, "offset": [round(x, 1) for x in off], "error_cm": round(err, 1)}
    return best


def _dir_angle(a, b) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    c = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def sun_rotation(d) -> dict:
    """光走的方向（UE 坐标）→ 太阳光要设的 pitch / yaw。"""
    return {"pitch": round(math.degrees(math.asin(max(-1.0, min(1.0, d[2])))), 1),
            "yaw": round(math.degrees(math.atan2(d[1], d[0])), 1)}


def compare_blend(blend: dict, ue_lights: list[dict], ue_refs: dict) -> dict:
    """逐盏对照原作的灯。ue_lights: label, loc, fwd, size(可选)；ue_refs: {UE 标签: UE 位置}。"""
    keyed = {blend_key(k): v for k, v in ue_refs.items()}
    pairs = [(r["location"], keyed[blend_key(r["name"])]) for r in blend.get("reference", [])
             if blend_key(r["name"]) in keyed]
    fit = fit_blend(pairs)
    out: dict = {"matched_refs": len(pairs), "fit": fit, "lights": [], "missing_in_ue": [], "notes": []}
    if fit is None:
        out["notes"].append("关卡里一个同名参照物都没找到（Cube_014、curtain_2_003 这些），没法对照位置")
        return out
    if fit["error_cm"] > 30:
        out["notes"].append(f"参照物对不齐（最大差 {fit['error_cm']} 厘米）：房间可能整体缩放 / 旋转过，下面的位置差只当参考")
    flip, off = fit["flip_y"], fit["offset"]
    by = {blend_key(x["label"]): x for x in ue_lights}
    for bl in blend.get("lights", []):
        if bl.get("hidden_in_render"):
            continue
        exp_dir = to_ue_dir(bl.get("direction", (0, 0, -1)), flip)
        if bl.get("type") == "SUN":
            out["sun"] = {"blender": bl["name"], **sun_rotation(exp_dir)}
            continue
        ue = by.get(blend_key(bl["name"]))
        if ue is None:
            out["missing_in_ue"].append(bl["name"])
            continue
        exp = to_ue(bl["location"], flip, off)
        row = {"blender": bl["name"], "ue": ue["label"], "pos_err_cm": round(math.dist(exp, ue["loc"]), 1),
               "dir_err_deg": round(_dir_angle(exp_dir, ue["fwd"]), 1), "should_be_at": [round(x, 1) for x in exp],
               "should_face": [round(x, 2) for x in exp_dir]}
        if bl.get("size_m") and ue.get("size"):
            want = sorted(round(x * 100, 1) for x in bl["size_m"])
            row["size_should_be_cm"], row["size_cm"] = want, sorted(round(x, 1) for x in ue["size"])
        problems = []
        if row["pos_err_cm"] > 30:
            problems.append(f"位置差 {row['pos_err_cm']} 厘米")
        if row["dir_err_deg"] > 20:
            problems.append(f"方向差 {row['dir_err_deg']}°" + ("（正好反了）" if row["dir_err_deg"] > 160 else ""))
        if "size_cm" in row and any(abs(a - b) > max(10.0, 0.3 * a) for a, b in zip(row["size_should_be_cm"],
                                                                                   row["size_cm"])):
            problems.append(f"大小应该是 {row['size_should_be_cm']} 厘米，现在是 {row['size_cm']}")
        row["problems"] = problems
        out["lights"].append(row)
    bad = [r for r in out["lights"] if r["problems"]]
    if bad:
        out["notes"].append("和原作不一样的灯：" + "；".join(f"{r['ue']} {'、'.join(r['problems'])}" for r in bad[:15]))
    if out["missing_in_ue"]:
        out["notes"].append("原作有、UE 里没有的灯：" + "、".join(out["missing_in_ue"]))
    return out


# ---------------------------------------------------------------- 在 UE 里


def _v(t):
    return (float(t[0]), float(t[1]), float(t[2]))


def _uv(v):
    return (v.x, v.y, v.z)


def _r(t, n=1):
    return [round(x, n) for x in t]


def _get(obj, key, default=None):
    try:
        return obj.get_editor_property(key)
    except Exception:  # noqa: BLE001
        return default


def _hit(world, start, end, ignore=()):
    """一条射线：返回 (actor, 命中点) 或 None。"""
    try:
        hit = unreal.SystemLibrary.line_trace_single(
            world, unreal.Vector(*start), unreal.Vector(*end), unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True,
            list(ignore), unreal.DrawDebugTrace.NONE, True)
    except Exception:  # noqa: BLE001
        return None
    if hit is None:
        return None
    if isinstance(hit, tuple) and hit and isinstance(hit[0], bool) and len(hit) == 2:   # (bool, HitResult)
        if not hit[0]:
            return None
        hit = hit[1]
    try:
        fields = hit.to_tuple()
    except Exception:  # noqa: BLE001
        fields = ()
    if fields and fields[0] is False:
        return None
    actor = next((x for x in fields if isinstance(x, unreal.Actor)), None)
    vec = next((x for x in fields if isinstance(x, unreal.Vector)), None)
    if actor is None or vec is None:
        return None
    return actor, _uv(vec)


def _hidden_state(a) -> dict:
    try:
        temp = bool(a.is_temporarily_hidden_in_editor())
    except Exception:  # noqa: BLE001
        temp = False
    game = bool(_get(a, "hidden", False))
    vis = True
    try:
        comp = a.get_component_by_class(unreal.PrimitiveComponent)
        if comp is not None:
            vis = bool(comp.is_visible())
    except Exception:  # noqa: BLE001
        pass
    return {"editor_temp_hidden": temp, "hidden_in_game": game, "component_visible": vis}


def main(g: dict) -> dict:
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    actors = eas.get_all_level_actors()
    by_label = {a.get_actor_label(): a for a in actors}
    her = by_label.get("YuanDai")
    notes: list[str] = []
    if her is not None:
        c = _uv(her.get_actor_location())
        center = (c[0], c[1], c[2] + 120.0)
    else:
        center = (0.0, 0.0, 120.0)
        notes.append("关卡里没找到 YuanDai，房间中心按 (0,0,120) 算")
    ignore = [her] if her is not None else []
    dists, hit_by = {}, {}
    for k, d in PROBE.items():
        h = _hit(world, center, tuple(center[i] + d[i] * FAR for i in range(3)), ignore)
        dists[k] = math.dist(center, h[1]) if h else None
        hit_by[k] = h[0].get_actor_label() if h else None
    box = room_box(center, dists)
    room = {"center": _r(center), "dist_cm": {k: (round(v) if v is not None else None) for k, v in dists.items()},
            "hit": hit_by, "trace_ok": dists["down"] is not None}
    if not room["trace_ok"]:
        notes.append("射线量不到地板：场景模型可能没有碰撞，下面“灯对着墙”“窗外有什么”不可信")

    lights, sun, sky, atmosphere, ppv, fog = [], None, None, None, [], None
    for a in actors:
        if isinstance(a, unreal.SkyAtmosphere):
            atmosphere = a
        if isinstance(a, unreal.PostProcessVolume):
            ppv.append(a)
        if isinstance(a, unreal.ExponentialHeightFog):
            fog = a
        try:
            comps = a.get_components_by_class(unreal.LightComponentBase)
        except Exception:  # noqa: BLE001
            comps = []
        for comp in comps:
            kind = type(comp).__name__
            loc = _uv(a.get_actor_location())
            fwd = _uv(a.get_actor_forward_vector())
            info = {"label": a.get_actor_label(), "kind": kind, "loc": _r(loc), "fwd": _r(fwd, 2),
                    "intensity": _get(comp, "intensity"), "units": str(_get(comp, "intensity_units", "")),
                    "mobility": str(_get(comp, "mobility", "")), "cast_shadows": _get(comp, "cast_shadows"),
                    "use_temperature": _get(comp, "use_temperature"), "temperature": _get(comp, "temperature")}
            col = _get(comp, "light_color")
            if col is not None:
                info["color"] = [col.r, col.g, col.b]
            try:
                info["visible"] = bool(comp.is_visible()) and not _hidden_state(a)["hidden_in_game"]
            except Exception:  # noqa: BLE001
                info["visible"] = True
            if kind == "RectLightComponent":
                w, hh = _get(comp, "source_width"), _get(comp, "source_height")
                if isinstance(w, (int, float)) and isinstance(hh, (int, float)):
                    info["size"] = [w, hh]
            if kind in ("RectLightComponent", "SpotLightComponent"):
                h = _hit(world, loc, tuple(loc[i] + fwd[i] * FAR for i in range(3)), [a])
                info["front_hit_cm"] = round(math.dist(loc, h[1]), 1) if h else None
                info["front_hit"] = h[0].get_actor_label() if h else None
            if kind == "DirectionalLightComponent" and sun is None:
                sun = (a, comp)
            if kind == "SkyLightComponent" and sky is None:
                sky = (a, comp)
            lights.append(info)
    local = [x for x in lights if x["kind"] not in ("DirectionalLightComponent", "SkyLightComponent")]
    vals = sorted(x["intensity"] for x in local if isinstance(x.get("intensity"), (int, float)) and x["intensity"] > 0)
    median = vals[len(vals) // 2] if vals else None
    for x in lights:
        x["problems"] = light_problems(x, box, median)
    units = sorted({x["units"] for x in local if x.get("units")})
    if len(units) > 1:
        notes.append(f"灯的亮度单位不统一（{', '.join(units)}）：同一个数字亮度差很多，比较强弱前先统一成 Candelas")
    for a, b in twins(local):
        notes.append(f"{a} 和 {b} 几乎在同一个位置：重复放了")

    window = None
    wa = g.get("YD_WINDOW_ACTOR")
    if wa and wa in by_label:
        o, _ = by_label[wa].get_actor_bounds(False)
        window = _uv(o)
    elif g.get("YD_WINDOW"):
        window = _v(g["YD_WINDOW"])
    elif wa:
        notes.append(f"没找到叫 {wa} 的物体，窗外没量")
    win: dict | None = None
    if window is not None:
        d = (window[0] - center[0], window[1] - center[1], 0.0)
        n = math.hypot(d[0], d[1]) or 1.0
        d = (d[0] / n, d[1] / n, 0.0)
        start = (center[0], center[1], window[2])
        hits, skip = [], list(ignore)
        for _ in range(6):
            h = _hit(world, start, tuple(start[i] + d[i] * 20000 for i in range(3)), skip)
            if h is None:
                break
            st = _hidden_state(h[0])
            visible = st["component_visible"] and not st["editor_temp_hidden"]
            far = math.dist((center[0], center[1]), (h[1][0], h[1][1]))
            hits.append({"actor": h[0].get_actor_label(), "dist_cm": round(far, 1), "beyond_window": far > n - 30,
                         "visible": visible, "editor_hidden_only": st["editor_temp_hidden"] and st["component_visible"]
                         and not st["hidden_in_game"], **st})
            skip.append(h[0])
            if visible and far > n - 30:
                break
        win = {"window_center": _r(window), "hits": hits}
        notes.extend(window_notes(hits))

    sun_info: dict = {"exists": sun is not None}
    blocked = None
    if sun is not None:
        a, comp = sun
        rot = a.get_actor_rotation()
        fwd = _uv(a.get_actor_forward_vector())
        sun_info.update({"label": a.get_actor_label(), "pitch": round(rot.pitch, 1), "yaw": round(rot.yaw, 1),
                         "intensity": _get(comp, "intensity"), "atmosphere_sun_light": _get(comp, "atmosphere_sun_light"),
                         "mobility": str(_get(comp, "mobility", ""))})
        if window is not None:
            p = (window[0] - (window[0] - center[0]) * 0.1, window[1] - (window[1] - center[1]) * 0.1, window[2])
            h = _hit(world, p, tuple(p[i] - fwd[i] * 50000 for i in range(3)), ignore)
            if h is not None:
                st = _hidden_state(h[0])
                blocked = h[0].get_actor_label() + ("（只在编辑器里藏了，模拟时会挡）" if st["editor_temp_hidden"] else "")
            sun_info["blocked_from_window_by"] = blocked
            dx, dy = center[0] - window[0], center[1] - window[1]
            sun_info["shines_into_room"] = (fwd[0] * dx + fwd[1] * dy) > 0
            if not sun_info["shines_into_room"]:
                notes.append("太阳是从屋里往窗外照的（方向反了），阳光进不了屋：yaw 转 180°")
    notes[:0] = sun_problems(sun_info.get("pitch"), sun_info.get("atmosphere_sun_light"), atmosphere is not None,
                             blocked, sun is not None)
    sky_info = {"atmosphere": atmosphere.get_actor_label() if atmosphere else None}
    if sky is not None:
        a, comp = sky
        sky_info.update({"sky_light": a.get_actor_label(), "intensity": _get(comp, "intensity"),
                         "real_time_capture": _get(comp, "real_time_capture"), "mobility": str(_get(comp, "mobility", ""))})
    if fog is not None:
        fc = fog.get_component_by_class(unreal.ExponentialHeightFogComponent)
        sky_info["fog_density"] = _get(fc, "fog_density")
    exposure = []
    for v in ppv:
        s = _get(v, "settings")
        exposure.append({"label": v.get_actor_label(), "unbound": _get(v, "unbound"),
                         "min": _get(s, "auto_exposure_min_brightness"), "max": _get(s, "auto_exposure_max_brightness"),
                         "bias": _get(s, "auto_exposure_bias"), "method": str(_get(s, "auto_exposure_method", ""))})
    spheres = []
    for a in actors:
        try:
            o, ext = a.get_actor_bounds(False)
        except Exception:  # noqa: BLE001
            continue
        if min(ext.x, ext.y, ext.z) < 5000:
            continue
        mats = []
        try:
            for comp in a.get_components_by_class(unreal.StaticMeshComponent):
                mats += [m.get_name() for m in (comp.get_material(i) for i in range(comp.get_num_materials())) if m]
        except Exception:  # noqa: BLE001
            pass
        st = _hidden_state(a)
        spheres.append({"actor": a.get_actor_label(), "half_size_cm": round(min(ext.x, ext.y, ext.z)),
                        "materials": mats[:4], "visible": st["component_visible"] and not st["hidden_in_game"]})
    if any(x["visible"] for x in spheres) and atmosphere is not None:
        notes.append("有天空大气，又有可见的天空球（" + "、".join(x["actor"] for x in spheres if x["visible"]) +
                     "）：天空球会把大气天空盖住，它的材质没设好就是一片黑。窗外黑的话先把天空球真藏起来试试")
    blend = None
    if g.get("YD_BLEND_JSON"):
        try:
            with open(str(g["YD_BLEND_JSON"]), encoding="utf-8") as fh:
                data = json.load(fh)
            refs = {a.get_actor_label(): _uv(a.get_actor_location()) for a in actors}
            blend = compare_blend(data, lights, refs)
            notes.extend(blend["notes"])
            if "sun" in blend:
                blend["sun"]["note"] = "原作太阳的朝向（换算到 UE）"
        except Exception as e:  # noqa: BLE001
            notes.append(f"Blender 的 JSON 没读成：{type(e).__name__}: {e}")
    hidden = [a.get_actor_label() for a in actors
              if _hidden_state(a)["editor_temp_hidden"] and not _hidden_state(a)["hidden_in_game"]][:20]
    if hidden:
        notes.append("只在编辑器里藏起来的（模拟 / 运行时会出现）：" + "、".join(hidden))
    bad = [f"{x['label']}：{'；'.join(x['problems'])}" for x in lights if x["problems"]]
    notes.extend(bad[:15])
    return {"room": room, "lights": lights, "window": win, "sun": sun_info, "sky": sky_info, "exposure": exposure,
            "editor_only_hidden": hidden, "sky_spheres": spheres, "blender": blend, "notes": notes}


if unreal is not None:
    print(json.dumps(main(dict(globals())), ensure_ascii=False, indent=1, default=str))

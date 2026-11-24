"""在 UE 编辑器里把窗户“打开”：找出窗玻璃、窗帘、窗外挡着的东西，再（可选）让阳光和天空透进来。

用法（远黛的 ue_python 工具在 UE 里运行；路径换成这个文件的实际位置）：

    exec(open(r"<技能目录>/scripts/ue_open_window.py", encoding="utf-8").read(), {"YD_APPLY": False})

- YD_APPLY False（默认）：只看不改，打印一段 JSON：窗玻璃（哪个物体、第几个材质槽、材质名、是不是不透明）、
  窗帘、窗外挡着的物体、太阳光 / 天光 / 大气。先看这一步，确认找对了再改。
- YD_APPLY True：
  1. 给找到的窗玻璃换成几乎透明的玻璃材质（/Game/YuanDai/M_YD_WindowGlass，第一次会自动建）；
  2. 没有大气（SkyAtmosphere）就加一个，天光（SkyLight）设成可移动 + 实时捕获，窗外就是天空，不再是一片灰；
  3. 太阳光（DirectionalLight）设成可移动、当作大气的太阳，从窗外斜着照进屋里（俯角 YD_SUN_PITCH，默认 35 度）；
  4. 保存关卡。窗帘不动（它挡着的话用 MCP 把窗帘往两边挪，只改位置别缩放）。
- 没找到玻璃：看 maybe_window（名字带“窗”的材质槽），截图 / 问用户确认后用 YD_GLASS_SLOTS 指定。
- 其他可选参数：YD_GLASS_SLOTS=[["物体名", 槽号], ...]：自动没找到 / 找错时直接指定哪些槽是玻璃；
  YD_SUN_PITCH=35；YD_OPACITY=0.06；
  YD_WINDOW_ACTOR="Cube_014"：没有玻璃时用这个物体的位置当窗户（太阳朝它照进来、量窗外挡着的东西）；
  YD_HIDE=["Cube_014"]：改的时候把这些物体真正藏起来（关掉“可见”+ 游戏中隐藏，存进关卡；
  只在大纲里点眼睛是临时的，点“模拟”/ 运行时又会出现）。

没有 ue_python（UE5 形象没开、接收脚本没装）：请用户在 UE 底部的控制台
（Cmd）里输入一行，参数写在后面：
    py "<技能目录>/scripts/ue_open_window.py"                      只看
    py "<技能目录>/scripts/ue_open_window.py" --apply --glass=Cube_014:0 --pitch=35
    py "<技能目录>/scripts/ue_open_window.py" --apply --window=Cube_014 --hide=Cube_014
结果在输出日志里（搜 "glass"），请他把那段 JSON 复制或截图给你。

只用 UE 自带的 Python 接口；某个函数在这个版本里不存在时会写在 errors 里，不会半途崩掉。
"""
from __future__ import annotations

import json
import math
import re

try:
    import unreal
except ImportError:  # 不在 UE 里（测试）：只用下面的纯函数
    unreal = None

GLASS = re.compile(r"glass|pane\b|panes|玻璃|transparent|透明", re.I)
WINDOWISH = re.compile(r"window|窗", re.I)
NOT_GLASS = re.compile(r"frame|sill|handle|框|台", re.I)
CURTAIN = re.compile(r"curtain|drape|blind|窗帘|帘", re.I)
MATERIAL_PATH = "/Game/YuanDai/M_YD_WindowGlass"


def is_glass(material: str, mesh: str = "", actor: str = "") -> bool:
    """像窗玻璃的材质槽：先看材质名；材质名看不出来再看网格体名 / 物体名。窗框、窗台、窗帘不算。"""
    if CURTAIN.search(material):
        return False
    if GLASS.search(material):
        return True
    if NOT_GLASS.search(material):
        return False
    other = f"{mesh} {actor}"
    return bool(GLASS.search(other)) and not NOT_GLASS.search(other) and not CURTAIN.search(other)


def is_windowish(material: str, mesh: str = "", actor: str = "") -> bool:
    """名字里有“窗 / window”但不确定是不是玻璃（可能是整扇窗、窗框）：列出来让人 / 远黛判断。"""
    text = f"{material} {mesh} {actor}"
    return bool(WINDOWISH.search(text)) and not CURTAIN.search(text) and not is_glass(material, mesh, actor)


def is_curtain(*names: str) -> bool:
    return bool(CURTAIN.search(" ".join(n for n in names if n)))


def sun_yaw(window_xy: tuple[float, float], room_xy: tuple[float, float]) -> float:
    """太阳光朝向（度）：从窗户指向屋里（DirectionalLight 的正前方就是光走的方向）。"""
    return math.degrees(math.atan2(room_xy[1] - window_xy[1], room_xy[0] - window_xy[0]))


def parse_args(argv: list[str]) -> dict:
    """控制台 py 命令的参数 → 和 exec 时一样的设置。"""
    g: dict = {}
    for a in argv:
        if a == "--apply":
            g["YD_APPLY"] = True
        elif a.startswith("--pitch="):
            g["YD_SUN_PITCH"] = float(a.split("=", 1)[1])
        elif a.startswith("--opacity="):
            g["YD_OPACITY"] = float(a.split("=", 1)[1])
        elif a.startswith("--window="):
            g["YD_WINDOW_ACTOR"] = a.split("=", 1)[1]
        elif a.startswith("--hide="):
            g.setdefault("YD_HIDE", []).append(a.split("=", 1)[1])
        elif a.startswith("--glass="):
            name, _, slot = a.split("=", 1)[1].rpartition(":")
            g.setdefault("YD_GLASS_SLOTS", []).append([name, int(slot or 0)])
    return g


def beyond_window(center, window, room, lateral_max: float = 400.0, min_out: float = 20.0) -> bool:
    """这个物体在窗外（从屋里看过去，在窗户后面、大致正对着窗）：可能挡住了天空。"""
    ox, oy = window[0] - room[0], window[1] - room[1]
    n = math.hypot(ox, oy) or 1.0
    ox, oy = ox / n, oy / n
    dx, dy = center[0] - window[0], center[1] - window[1]
    out = dx * ox + dy * oy
    lateral = abs(-dx * oy + dy * ox)
    return out > min_out and lateral < lateral_max


# ---------------------------------------------------------------- 在 UE 里


def _xyz(v):
    return [round(v.x, 1), round(v.y, 1), round(v.z, 1)]


def _glass_material(opacity: float, errors: list):
    eal = unreal.EditorAssetLibrary
    if eal.does_asset_exist(MATERIAL_PATH):
        return eal.load_asset(MATERIAL_PATH)
    pkg, name = MATERIAL_PATH.rsplit("/", 1)
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, pkg, unreal.Material,
                                                                  unreal.MaterialFactoryNew())
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("two_sided", True)
    mel = unreal.MaterialEditingLibrary
    try:
        col = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -400, -200)
        col.set_editor_property("constant", unreal.LinearColor(0.92, 0.96, 1.0, 1.0))
        mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
        for prop, val, y in ((unreal.MaterialProperty.MP_OPACITY, opacity, 0),
                             (unreal.MaterialProperty.MP_ROUGHNESS, 0.05, 150),
                             (unreal.MaterialProperty.MP_SPECULAR, 0.5, 300)):
            c = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, y)
            c.set_editor_property("r", val)
            mel.connect_material_property(c, "", prop)
        mel.recompile_material(mat)
    except Exception as e:  # noqa: BLE001
        errors.append(f"玻璃材质的节点没连上：{type(e).__name__}: {e}")
    eal.save_asset(MATERIAL_PATH)
    return mat


def main(g: dict) -> dict:
    apply = bool(g.get("YD_APPLY", False))
    pitch = float(g.get("YD_SUN_PITCH", 35))
    opacity = float(g.get("YD_OPACITY", 0.06))
    forced = {(str(a), int(i)) for a, i in (g.get("YD_GLASS_SLOTS") or [])}
    errors: list[str] = []
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actors = eas.get_all_level_actors()
    glass, curtains, centers, maybe = [], [], [], []
    sun = sky = atmosphere = yuandai = None
    for a in actors:
        label = a.get_actor_label()
        if isinstance(a, unreal.DirectionalLight) and sun is None:
            sun = a
        elif isinstance(a, unreal.SkyLight) and sky is None:
            sky = a
        elif isinstance(a, unreal.SkyAtmosphere) and atmosphere is None:
            atmosphere = a
        if label == "YuanDai":
            yuandai = a
        for comp in a.get_components_by_class(unreal.StaticMeshComponent):
            mesh = comp.get_editor_property("static_mesh")
            mesh_name = mesh.get_name() if mesh else ""
            origin, extent = a.get_actor_bounds(False)
            centers.append((origin.x, origin.y, origin.z, label))
            if is_curtain(label, mesh_name):
                curtains.append({"actor": label, "center": _xyz(origin), "half_size": _xyz(extent)})
            for i in range(comp.get_num_materials()):
                m = comp.get_material(i)
                mname = m.get_name() if m else ""
                if (label, i) not in forced and not (m and is_glass(mname, mesh_name, label)):
                    if m and is_windowish(mname, mesh_name, label) and len(maybe) < 20:
                        maybe.append({"actor": label, "slot": i, "material": mname, "mesh": mesh_name})
                    continue
                try:
                    blend = str(m.get_base_material().get_editor_property("blend_mode")) if m else ""
                except Exception:  # noqa: BLE001
                    blend = "?"
                glass.append({"actor": label, "slot": i, "material": mname, "mesh": mesh_name, "blend": blend,
                              "center": _xyz(origin), "_comp": comp})
    if yuandai is not None:
        loc = yuandai.get_actor_location()
        room = (loc.x, loc.y)
    elif centers:
        room = (sum(c[0] for c in centers) / len(centers), sum(c[1] for c in centers) / len(centers))
    else:
        room = (0.0, 0.0)
    window = None
    by_label = {a.get_actor_label(): a for a in actors}
    wa = g.get("YD_WINDOW_ACTOR")
    if glass:
        window = (sum(x["center"][0] for x in glass) / len(glass), sum(x["center"][1] for x in glass) / len(glass))
    elif wa in by_label:
        o, _ = by_label[wa].get_actor_bounds(False)
        window = (o.x, o.y)
    elif wa:
        errors.append(f"没找到叫 {wa} 的物体")
    outside = []
    if window is not None:
        names = {x["actor"] for x in glass} | ({wa} if wa else set())
        for x, y, z, label in centers:
            if label not in names and beyond_window((x, y), window, room):
                outside.append(label)
    report = {
        "applied": False,
        "glass": [{k: v for k, v in x.items() if k != "_comp"} for x in glass],
        "maybe_window": maybe,           # 名字带“窗”但看不出是不是玻璃：确认后用 YD_GLASS_SLOTS 指定
        "curtains": curtains,
        "beyond_window": sorted(set(outside))[:15],
        "room_center": [round(room[0], 1), round(room[1], 1)],
        "window_center": [round(window[0], 1), round(window[1], 1)] if window else None,
        "sun": sun.get_actor_label() if sun else None,
        "sky_light": sky.get_actor_label() if sky else None,
        "sky_atmosphere": atmosphere.get_actor_label() if atmosphere else None,
        "errors": errors,
    }
    if not apply:
        return report
    report["hidden"] = []
    for label in g.get("YD_HIDE") or []:
        a = by_label.get(label)
        if a is None:
            errors.append(f"要藏的 {label} 没找到")
            continue
        try:
            for comp in a.get_components_by_class(unreal.PrimitiveComponent):
                comp.set_visibility(False, True)
            a.set_actor_hidden_in_game(True)
            try:
                a.set_is_temporarily_hidden_in_editor(False)   # 不再靠临时隐藏，免得以后点眼睛也找不回来
            except Exception:  # noqa: BLE001
                pass
            report["hidden"].append(label)
        except Exception as e:  # noqa: BLE001
            errors.append(f"藏 {label} 失败：{type(e).__name__}: {e}")
    if glass:
        try:
            mat = _glass_material(opacity, errors)
            for x in glass:
                x["_comp"].set_material(x["slot"], mat)
        except Exception as e:  # noqa: BLE001
            errors.append(f"换玻璃材质失败：{type(e).__name__}: {e}")
    try:
        if atmosphere is None:
            atmosphere = eas.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0, 0, 0))
            atmosphere.set_actor_label("YD_SkyAtmosphere")
        if sky is None:
            sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300))
            sky.set_actor_label("YD_SkyLight")
        sc = sky.get_component_by_class(unreal.SkyLightComponent)
        sc.set_mobility(unreal.ComponentMobility.MOVABLE)
        sc.set_editor_property("real_time_capture", True)
    except Exception as e:  # noqa: BLE001
        errors.append(f"天空 / 天光没设好：{type(e).__name__}: {e}")
    try:
        if sun is None:
            sun = eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500))
            sun.set_actor_label("YD_Sun")
        dc = sun.get_component_by_class(unreal.DirectionalLightComponent)
        dc.set_mobility(unreal.ComponentMobility.MOVABLE)
        dc.set_editor_property("atmosphere_sun_light", True)
        if window is not None:
            yaw = sun_yaw(window, room)
            sun.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=-abs(pitch), yaw=yaw), False)
            report["sun_rotation"] = {"pitch": -abs(pitch), "yaw": round(yaw, 1)}
    except Exception as e:  # noqa: BLE001
        errors.append(f"太阳光没设好：{type(e).__name__}: {e}")
    try:
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    except Exception as e:  # noqa: BLE001
        errors.append(f"关卡没保存：{type(e).__name__}: {e}")
    report["applied"] = True
    report["sky_atmosphere"] = atmosphere.get_actor_label() if atmosphere else None
    report["sky_light"] = sky.get_actor_label() if sky else None
    report["sun"] = sun.get_actor_label() if sun else None
    return report


if unreal is not None:
    import sys as _sys
    _g = dict(globals())
    _argv = list(getattr(_sys, "argv", []) or [])
    if "YD_APPLY" not in _g and _argv and str(_argv[0]).replace("\\", "/").endswith("ue_open_window.py"):
        _g.update(parse_args(_argv[1:]))       # 从控制台 py "…/ue_open_window.py" --apply 运行
    print(json.dumps(main(_g), ensure_ascii=False, indent=1))

"""把 Blender 场景里跟“照明”有关的东西读出来，存成 JSON，方便在 UE 里照着重建。

用法（Blender 后台运行，不开界面）：
    blender -b 场景.blend --python blender_scene_info.py -- 输出.json

读出：
- lights：每盏灯（类型、位置、朝向、颜色、功率、面光大小、聚光角度、是否参与渲染）
- emissive：会发光的材质（LED 灯带、灯罩等）和用到它们的物体
- world：环境光（背景颜色/强度，用了 HDRI 的话给出图片路径）
- camera：场景摄像机（展示图就是从这里拍的）：位置、朝向、焦距
- reference：几个普通物体的名字和位置，用来和 UE 里同名的 Actor 对照、算出坐标怎么换
- render：渲染器、色彩管理（Filmic / AgX 等）、曝光

坐标全是 Blender 的：单位米，Z 朝上，右手坐标系。direction 是灯/摄像机朝向的单位向量。
"""
from __future__ import annotations

import json
import math
import sys

import bpy  # noqa: I001 — 只能在 Blender 里运行
from mathutils import Vector


def r(v, n=4):
    return round(float(v), n)


def vec(v):
    return [r(x) for x in v]


def facing(obj):
    """灯、摄像机默认朝自己的 -Z 方向。"""
    return vec((obj.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized())


def transform(obj):
    loc, rot, scale = obj.matrix_world.decompose()
    e = rot.to_euler("XYZ")
    return {"location": vec(loc), "rotation_deg": [r(math.degrees(a), 2) for a in e], "scale": vec(scale)}


def light_info(obj):
    d = obj.data
    out = {"name": obj.name, "type": d.type, **transform(obj), "direction": facing(obj),
           "color": vec(d.color), "energy": r(d.energy), "energy_unit": "W" if d.type != "SUN" else "W/m²",
           "hidden_in_render": bool(obj.hide_render), "cast_shadow": bool(getattr(d, "use_shadow", True))}
    if d.type == "AREA":
        out["shape"] = d.shape
        out["size_m"] = [r(d.size * obj.matrix_world.to_scale()[0]),
                         r((d.size_y if d.shape in ("RECTANGLE", "ELLIPSE") else d.size) * obj.matrix_world.to_scale()[1])]
        if hasattr(d, "spread"):
            out["spread_deg"] = r(math.degrees(d.spread), 1)
    elif d.type == "SPOT":
        out["cone_deg"] = r(math.degrees(d.spot_size), 1)
        out["blend"] = r(d.spot_blend)
        out["radius_m"] = r(d.shadow_soft_size)
    elif d.type == "POINT":
        out["radius_m"] = r(d.shadow_soft_size)
    elif d.type == "SUN":
        out["angle_deg"] = r(math.degrees(getattr(d, "angle", 0.0)), 2)
    if d.use_nodes and d.node_tree:
        for n in d.node_tree.nodes:
            if n.type == "EMISSION":
                s = n.inputs.get("Strength")
                if s is not None and not s.is_linked:
                    out["node_strength"] = r(s.default_value)
    return out


def input_value(node, *names):
    for name in names:
        s = node.inputs.get(name)
        if s is not None:
            return s
    return None


def emissive_materials():
    found = {}
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        for n in mat.node_tree.nodes:
            color = strength = None
            if n.type == "EMISSION":
                color, strength = input_value(n, "Color"), input_value(n, "Strength")
            elif n.type == "BSDF_PRINCIPLED":
                color = input_value(n, "Emission Color", "Emission")
                strength = input_value(n, "Emission Strength")
            if color is None or strength is None:
                continue
            s = strength.default_value if not strength.is_linked else None
            c = list(color.default_value)[:3] if not color.is_linked else None
            if (s is not None and s <= 0) or (c is not None and max(c) <= 0 and not color.is_linked):
                continue
            found[mat.name] = {"material": mat.name, "strength": r(s) if s is not None else "linked",
                               "color": vec(c) if c is not None else "texture", "objects": []}
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            if slot.material and slot.material.name in found:
                objs = found[slot.material.name]["objects"]
                if obj.name not in objs and len(objs) < 30:
                    objs.append(obj.name)
    return list(found.values())


def world_info(scene):
    w = scene.world
    if w is None:
        return None
    out = {"name": w.name, "color": vec(w.color)}
    if w.use_nodes and w.node_tree:
        for n in w.node_tree.nodes:
            if n.type == "BACKGROUND":
                c, s = n.inputs.get("Color"), n.inputs.get("Strength")
                out["background_strength"] = r(s.default_value) if s is not None and not s.is_linked else "linked"
                if c is not None and not c.is_linked:
                    out["background_color"] = vec(list(c.default_value)[:3])
            elif n.type == "TEX_ENVIRONMENT" and n.image:
                img = n.image
                out["hdri"] = {"image": img.name, "filepath": bpy.path.abspath(img.filepath) if img.filepath else "",
                               "packed": bool(img.packed_file)}
    return out


def camera_info(scene):
    cam = scene.camera
    if cam is None:
        return None
    d = cam.data
    out = {"name": cam.name, **transform(cam), "direction": facing(cam), "type": d.type}
    if d.type == "PERSP":
        out["focal_length_mm"] = r(d.lens, 2)
        out["sensor_width_mm"] = r(d.sensor_width, 2)
        out["horizontal_fov_deg"] = r(math.degrees(2 * math.atan(d.sensor_width / (2 * d.lens))), 2)
    out["resolution"] = [scene.render.resolution_x, scene.render.resolution_y]
    return out


def reference_objects(scene, limit=12):
    meshes = [o for o in scene.objects if o.type == "MESH" and not o.hide_render]
    meshes.sort(key=lambda o: -max(o.dimensions))       # 大件（床、地板、墙）在前，好对照
    return [{"name": o.name, **transform(o), "dimensions_m": vec(o.dimensions)} for o in meshes[:limit]]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out_path = argv[0] if argv else bpy.path.abspath("//scene_info.json")
    scene = bpy.context.scene
    vs = scene.view_settings
    info = {
        "blend_file": bpy.data.filepath,
        "blender_version": bpy.app.version_string,
        "units": {"system": scene.unit_settings.system, "scale_length": r(scene.unit_settings.scale_length)},
        "axes": "Blender：米，Z 朝上，右手坐标系；用 reference 里的物体和 UE 里同名 Actor 对照换算",
        "render": {"engine": scene.render.engine, "view_transform": vs.view_transform, "look": vs.look,
                   "exposure": r(vs.exposure), "gamma": r(vs.gamma)},
        "lights": [light_info(o) for o in scene.objects if o.type == "LIGHT"],
        "emissive": emissive_materials(),
        "world": world_info(scene),
        "camera": camera_info(scene),
        "reference": reference_objects(scene),
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    print(f"[scene-info] {len(info['lights'])} 盏灯，{len(info['emissive'])} 个发光材质 → {out_path}", flush=True)


main()

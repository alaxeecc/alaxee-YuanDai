"""按 floorplan.yaml 在 Blender 里搭“远黛的家”（整套：卧室、客厅、开放式厨房、景观浴室、玄关、衣帽间）。

两种跑法（都不用开 Blender 界面）：

    # 1) 用 Blender 自带的 Python（推荐，Windows 上就这样）
    blender -b -P design/home/blender/build_home.py -- --render out.png --save bedroom.blend

    # 2) 用 PyPI 的 bpy 模块（开发沙箱里这样）
    python design/home/blender/build_home.py --render out.png

参数：
    --render PNG      渲染一张预览图
    --save BLEND      存成 .blend（之后可以在 Blender 里打开改）
    --samples N       采样数（默认 96；越大越干净越慢）
    --size WxH        分辨率（默认 1280x720）
    --camera NAME     用哪个机位（见 CAMERAS）
    --time dusk       窗外时间：day = 白天（上午）、dusk = 傍晚、night = 夜里；光照跟着变
    --rooms a,b       只摆这几个房间的家具（默认 all；墙、地板、灯总是整套都搭）
    --no-furniture    只搭空房间（墙、地板、落地窗、窗外江景、灯）
    --no-soft         不做布料模拟和毛发（快，用来看摆放）

单位：米。坐标和 floorplan.yaml 一致：x 朝东（朝江），y 朝北，z 朝上，地面 z = 0。
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector
import yaml

HERE = Path(__file__).resolve().parent
HOME = HERE.parent
PLAN = yaml.safe_load((HOME / "floorplan.yaml").read_text(encoding="utf-8"))
CEIL = float(PLAN["ceiling_m"])
DOOR_H = 2.1
WALL_T = 0.12          # 内墙厚
OUTER_T = 0.24         # 外墙厚

# horizon：地平线在图里从上往下的比例；fov_deg：这张图的水平视角；center_bearing：图中心朝哪（从北顺时针）
# 三张图是同一个构图：夜景是 AI 生成的高处俯视（约 100 米高，在外滩南京东路口往东看，楼的左右顺序照着用户在外滩拍的照片
# view/ref/bund_photo_*.jpg），再往左右扩宽（江保持笔直），中间贴回原图保持清晰；白天、傍晚从夜景改光线出来。
# 量的：东方明珠在图里 39.4%、上海中心 60.8%，对岸江边线在 66.8% 高，远处城市的地平线在 44%。
# fov 120：东方明珠和上海中心差约 26°（实际约 22°）。AI 图里楼画得比实际矮，按水平间距贴楼会显得太矮太远，
#   按高度贴间距又太宽，取个中间值：东方明珠顶在视平线上约 13°（实际约 20°）。
# 原图里远处地平线（= 视平线）在 44% 高；对岸江边线在视平线下约 7.6°，是“高层往下看”的感觉。
# center_bearing 80：用户看了 101、91 两版都说视觉重心偏右、左边太空，要“图往左移、视角往右（往南）移”，
#   一共往左挪了 21°。东方明珠在方位约 67°，环球 / 上海中心在约 84°~90°，楼最密的那块落在东偏北一点，
#   从卧室、客厅看都大致在窗的正中，左边也有楼。（圆柱贴图只能转、不能真的平移视点；1 公里外的楼，
#   视点往南挪几百米看起来基本就是整体往左移。）
# 俯视的图天空占得少：图的上面补了一截和原图一样高的天空渐变（原图在 view/work/view_*_raw.jpg），所以视平线 0.44 → 0.72。
_VIEW = {"horizon": 0.72, "fov_deg": 120, "center_bearing": 80}
VIEWS = {
    # 白天（上午十点多）：太阳在东南偏东、斜着照进来；屋里不开灯，主要靠窗外的天光
    "day": {**_VIEW, "image": HOME / "view" / "view_day.jpg", "strength": 2.6, "world": (0.62, 0.74, 0.92),
            "world_strength": 1.0, "lamps": 0.0, "sky": 350.0, "sun": (118, 38, 25.0), "exposure": -0.9},
    # 傍晚：第一版一直用的这个
    "dusk": {**_VIEW, "image": HOME / "view" / "view_dusk.jpg", "strength": 1.6, "world": (0.32, 0.30, 0.45),
             "world_strength": 0.3, "lamps": 1.0, "sky": 0.0, "sun": None, "exposure": 0.0},
    # 夜里（九点）：窗外暗，屋里暖灯稍微亮一点
    "night": {**_VIEW, "image": HOME / "view" / "view_night.jpg", "strength": 1.1, "world": (0.05, 0.06, 0.12),
              "world_strength": 0.15, "lamps": 1.3, "sky": 0.0, "sun": None, "exposure": 0.1,
              # 玻璃反光调弱：夜里窗外暗，玻璃上反出的屋里（采样少）是一片麻点，降噪去不掉
              "glass_ior": 1.06},
}

# 机位：位置、看向哪里、焦距（mm）
CAMERAS = {
    # 站在卧室门口，看向落地窗：左边是床，正前方是窗和江景，右边是书桌和梳妆台
    # 焦距 24mm ≈ 手机主摄（1x），人眼看着比较自然；更广的镜头会把房间和家具拉得变形、显得更大
    "bedroom_main": {"loc": (3.45, 4.15, 1.5), "look": (7.6, 4.75, 1.15), "lens": 24},
    # 西南角（书架前）斜着看
    "bedroom_corner": {"loc": (3.85, 3.0, 1.5), "look": (7.6, 6.0, 1.1), "lens": 24},
    "bedroom_main_wide": {"loc": (3.5, 3.12, 1.45), "look": (7.6, 5.6, 1.2), "lens": 18},
    # 从床尾往窗外看
    "bedroom_window": {"loc": (4.4, 3.9, 1.35), "look": (7.6, 4.6, 1.35), "lens": 22},
    # 近看床（检查被子、枕头、玩偶）
    "bedroom_bed_close": {"loc": (4.55, 4.2, 1.3), "look": (6.0, 6.0, 0.65), "lens": 32},
    # 近看地毯和书架那一侧
    "bedroom_rug_close": {"loc": (3.9, 3.05, 1.1), "look": (5.3, 4.3, 0.15), "lens": 30},
    # 正上方往下看的俯视图（正交，没有透视）：用来和户型图对比尺寸、方向。画面正上方 = 北，右边 = 东（江）
    "bedroom_top": {"loc": (5.4, 4.8, 2.4), "ortho": 4.8, "room": "bedroom"},
    # ── 客厅、厨房 ──
    # 站在客厅西南角（厨房和卧室墙的拐角），看向落地窗：沙发侧背影、茶几、地毯、窗外江景
    "living_main": {"loc": (3.05, 7.3, 1.5), "look": (7.6, 9.9, 1.0), "lens": 24},
    # 站在电视柜旁边往北看：沙发正面（靠北墙）、茶几、右手边落地窗，左边是开放式厨房
    "living_sofa": {"loc": (6.85, 7.45, 1.5), "look": (4.6, 10.6, 0.8), "lens": 24},
    # 从客厅看厨房：吧台、高脚凳、两排橱柜、烟机、冰箱
    "kitchen_main": {"loc": (3.55, 7.3, 1.55), "look": (0.3, 9.7, 1.15), "lens": 24},
    # ── 浴室 ──
    # 站在浴室门口，看向浴缸和落地窗
    "bath_main": {"loc": (4.75, 2.35, 1.55), "look": (7.6, 0.95, 0.8), "lens": 22},
    # 从浴缸那头往回看：洗手台、圆镜、淋浴间、马桶
    # 站在洗手台和马桶之间往东看：嵌入式大浴缸横在整面落地窗前
    "bath_tub": {"loc": (4.55, 1.35, 1.55), "look": (7.6, 1.25, 0.65), "lens": 22},
    "bath_vanity": {"loc": (6.55, 2.2, 1.5), "look": (3.4, 0.6, 1.0), "lens": 22},
    # ── 玄关、衣帽间 ──
    # 一进门：玄关往客厅和厨房看
    "hall_entry": {"loc": (0.35, 4.0, 1.6), "look": (2.6, 8.6, 1.1), "lens": 22},
    "closet_main": {"loc": (2.75, 2.55, 1.55), "look": (0.3, 0.6, 1.05), "lens": 22},
    # 整套房子的俯视图（核对用）
    "house_top": {"loc": (3.8, 5.5, 2.6), "ortho": 11.6},
}


# ───────────────────────── 小工具 ─────────────────────────

def hexcol(h: str, a: float = 1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, a)


def collection(name: str):
    col = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    return col


def box(name, x0, y0, z0, x1, y1, z1, mat, col, bevel=0.0):
    """轴对齐的长方体。"""
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    z0, z1 = sorted((z0, z1))
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.update()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    if mat:
        me.materials.append(mat)
    if bevel:
        m = ob.modifiers.new("bevel", "BEVEL")
        m.width = bevel
        m.segments = 2
        m.limit_method = "ANGLE"
    return ob


def plane(name, corners, mat, col, uv=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(corners, [], [(0, 1, 2, 3)])
    me.update()
    if uv:
        layer = me.uv_layers.new(name="UVMap")
        for i, loop in enumerate(me.loops):
            layer.data[i].uv = uv[loop.vertex_index]
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    if mat:
        me.materials.append(mat)
    return ob


# ───────────────────────── 材质 ─────────────────────────

def mat_basic(name, color, rough=0.6, sheen=0.0, coat=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hexcol(color) if isinstance(color, str) else color
    b.inputs["Roughness"].default_value = rough
    if sheen:
        b.inputs["Sheen Weight"].default_value = sheen
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    return m


def mat_wood_floor():
    """暖色木地板：砖块纹理做出一条条木板，每块颜色略有不同，再叠木纹。"""
    m = bpy.data.materials.get("木地板")
    if m:
        return m
    m = bpy.data.materials.new("木地板")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    bsdf = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 5.5, 1.0)     # 木板沿 x（朝窗）方向，宽约 18 cm
    L.new(tc.outputs["Object"], mp.inputs["Vector"])
    brick = N.new("ShaderNodeTexBrick")
    brick.offset = 0.37
    brick.squash = 1.0
    brick.inputs["Scale"].default_value = 1.0
    brick.inputs["Brick Width"].default_value = 1.25
    brick.inputs["Row Height"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = 0.004
    brick.inputs["Mortar Smooth"].default_value = 0.3
    brick.inputs["Color1"].default_value = hexcol("#c89a72")
    brick.inputs["Color2"].default_value = hexcol("#b9865f")
    brick.inputs["Mortar"].default_value = hexcol("#7a5638")
    L.new(mp.outputs["Vector"], brick.inputs["Vector"])
    # 木纹
    wave = N.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    wave.inputs["Scale"].default_value = 3.0
    wave.inputs["Distortion"].default_value = 6.0
    wave.inputs["Detail"].default_value = 4.0
    mp2 = N.new("ShaderNodeMapping")
    mp2.inputs["Scale"].default_value = (0.6, 9.0, 1.0)
    L.new(tc.outputs["Object"], mp2.inputs["Vector"])
    L.new(mp2.outputs["Vector"], wave.inputs["Vector"])
    mix = N.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 0.22
    L.new(brick.outputs["Color"], mix.inputs["A"])
    L.new(wave.outputs["Color"], mix.inputs["B"])
    L.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.38
    bsdf.inputs["Coat Weight"].default_value = 0.15
    # 木板缝隙一点点凹凸
    bump = N.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    L.new(brick.outputs["Fac"], bump.inputs["Height"])
    L.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def mat_tile(name, color, grout, scale=(5.0, 5.0, 1.0), rough=0.25, offset=0.0, coord="Object"):
    """方砖：砖块纹理（offset = 0 不错缝）+ 砖缝一点点凹。scale = 每米几块。
    coord：地面用 Object（按 x、y）；墙面用 UV（贴的时候 u = 沿墙的米数，v = 高度）。"""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    bsdf = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    L.new(tc.outputs[coord], mp.inputs["Vector"])
    br = N.new("ShaderNodeTexBrick")
    br.offset = offset
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Brick Width"].default_value = 1.0
    br.inputs["Row Height"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.025
    br.inputs["Color1"].default_value = hexcol(color)
    br.inputs["Color2"].default_value = hexcol(color)
    br.inputs["Mortar"].default_value = hexcol(grout)
    L.new(mp.outputs["Vector"], br.inputs["Vector"])
    L.new(br.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    bump = N.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.invert = True
    L.new(br.outputs["Fac"], bump.inputs["Height"])
    L.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def mat_glass():
    """窗玻璃：大部分直接透过去（不产生噪点），叠一点点反光。"""
    m = bpy.data.materials.get("窗玻璃")
    if m:
        return m
    m = bpy.data.materials.new("窗玻璃")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    N.remove(N["Principled BSDF"])
    out = N["Material Output"]
    tr = N.new("ShaderNodeBsdfTransparent")
    gl = N.new("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = 0.02
    fr = N.new("ShaderNodeFresnel")
    fr.inputs["IOR"].default_value = 1.25
    mix = N.new("ShaderNodeMixShader")
    L.new(fr.outputs["Fac"], mix.inputs["Fac"])
    L.new(tr.outputs["BSDF"], mix.inputs[1])
    L.new(gl.outputs["BSDF"], mix.inputs[2])
    L.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m


def mat_view(path: Path, strength: float):
    m = bpy.data.materials.new("窗外江景")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    N.remove(N["Principled BSDF"])
    out = N["Material Output"]
    img = N.new("ShaderNodeTexImage")
    img.image = bpy.data.images.load(str(path))
    img.extension = "MIRROR"
    em = N.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    L.new(img.outputs["Color"], em.inputs["Color"])
    L.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


# ───────────────────────── 房子 ─────────────────────────

def room(rid):
    return next(r for r in PLAN["rooms"] if r["id"] == rid)


def doors_on(x0, y0, x1, y1):
    """这面墙上的门：返回沿墙方向的 [a, b] 区间。"""
    res = []
    for d in PLAN["doors"]:
        a0, b0, a1, b1 = d["at"]
        if x0 == x1 and a0 == a1 == x0 and min(y0, y1) <= min(b0, b1) and max(b0, b1) <= max(y0, y1):
            res.append((min(b0, b1), max(b0, b1), d))
        if y0 == y1 and b0 == b1 == y0 and min(x0, x1) <= min(a0, a1) and max(a0, a1) <= max(x0, x1):
            res.append((min(a0, a1), max(a0, a1), d))
    return sorted(res, key=lambda t: t[0])


def _outer(a0, b0, a1, b1) -> bool:
    W, H = PLAN["outline"]
    return (a0 == a1 == 0) or (b0 == b1 and b0 in (0, H))


def _wall_end(px, py, horiz, t):
    """墙的一头怎么收：返回往外伸多少（负数 = 缩回来）。
    两段墙不能有重叠的共面（Cycles 里重叠的面会渲出一条黑缝），所以：
    横墙在拐角处伸出去盖住拐角、碰到竖墙中间（T 字）就停在竖墙表面；竖墙碰到横墙一律停在横墙表面。"""
    for a0, b0, a1, b1 in PLAN["walls"]:
        other_h = b0 == b1
        if other_h == horiz:
            continue
        to = (OUTER_T if _outer(a0, b0, a1, b1) else WALL_T) / 2
        if other_h:
            on = abs(py - b0) < 1e-6 and min(a0, a1) - 1e-6 <= px <= max(a0, a1) + 1e-6
            end = on and (abs(px - a0) < 1e-6 or abs(px - a1) < 1e-6)
        else:
            on = abs(px - a0) < 1e-6 and min(b0, b1) - 1e-6 <= py <= max(b0, b1) + 1e-6
            end = on and (abs(py - b0) < 1e-6 or abs(py - b1) < 1e-6)
        if on:
            return to if (horiz and end) else -to
    return t                                 # 这头没碰到别的墙（比如东边接落地窗）


def build_walls(col, mats):
    """按 floorplan.yaml 的 walls 搭整套房子的墙（东边整面是落地窗不搭墙）。墙中心线在户型线上，门的位置开洞。"""
    for k, (a0, b0, a1, b1) in enumerate(PLAN["walls"]):
        outer = _outer(a0, b0, a1, b1)
        t = (OUTER_T if outer else WALL_T) / 2
        horiz = b0 == b1
        lo, hi = sorted((a0, a1)) if horiz else sorted((b0, b1))
        if horiz:
            e_lo, e_hi = _wall_end(lo, b0, True, t), _wall_end(hi, b0, True, t)
        else:
            e_lo, e_hi = _wall_end(a0, lo, False, t), _wall_end(a0, hi, False, t)
        # 踢脚线从墙面到墙面：拐角 / T 字处退到对面墙的表面
        sk_lo, sk_hi = lo + abs(e_lo), hi - abs(e_hi)
        lo, hi = lo - e_lo, hi + e_hi
        name = f"墙{k}"
        cuts = doors_on(a0, b0, a1, b1)
        segs, cur = [], lo
        for ca, cb, d in cuts:
            segs.append((cur, ca, 0, CEIL))
            segs.append((ca, cb, DOOR_H, CEIL))      # 门上方的过梁
            build_door(d, horiz, (b0 if horiz else a0), ca, cb, t, col, mats)
            cur = cb
        segs.append((cur, hi, 0, CEIL))
        for i, (s0, s1, z0, z1) in enumerate(segs):
            if s1 - s0 < 1e-4:
                continue
            if horiz:
                box(f"{name}_{i}", s0, b0 - t, z0, s1, b0 + t, z1, mats["wall"], col)
            else:
                box(f"{name}_{i}", a0 - t, s0, z0, a0 + t, s1, z1, mats["wall"], col)
        # 踢脚线：外墙只有里面一面，内墙两面都有；门洞处断开
        W, H = PLAN["outline"]
        faces = []
        if horiz:
            faces = [s_ for s_ in (1, -1) if not (outer and ((b0 == 0 and s_ < 0) or (b0 == H and s_ > 0)))]
        else:
            faces = [s_ for s_ in (1, -1) if not (outer and s_ < 0)]
        sk = 0.012
        for side in faces:
            last = sk_lo
            for ca, cb, _ in cuts + [(sk_hi, sk_hi, None)]:
                if ca - last > 0.02:
                    if horiz:
                        yy = b0 + side * t
                        box(f"{name}_踢脚线", last, yy, 0, ca, yy + side * sk, 0.09, mats["trim"], col)
                    else:
                        xx = a0 + side * t
                        box(f"{name}_踢脚线", xx, last, 0, xx + side * sk, ca, 0.09, mats["trim"], col)
                last = cb


def wall_cover(edge):
    """房间的一条边上哪几段有墙：返回沿边方向的区间列表。"""
    ex0, ey0, ex1, ey1 = edge
    out = []
    for a0, b0, a1, b1 in PLAN["walls"]:
        if ey0 == ey1 and b0 == b1 == ey0:
            lo, hi = max(min(a0, a1), min(ex0, ex1)), min(max(a0, a1), max(ex0, ex1))
        elif ex0 == ex1 and a0 == a1 == ex0:
            lo, hi = max(min(b0, b1), min(ey0, ey1)), min(max(b0, b1), max(ey0, ey1))
        else:
            continue
        if hi - lo > 0.05:
            out.append((lo, hi))
    return out


def build_door(d, horiz, at, a, b, t, col, mats):
    """关着的白色门板 + 门套。"""
    ft = 0.04
    if horiz:
        box(f"{d['name']}_门板", a + ft, at - 0.02, 0, b - ft, at + 0.02, DOOR_H - ft, mats["door"], col, bevel=0.004)
        for s in (a, b - ft):
            box(f"{d['name']}_门套", s, at - t - 0.01, 0, s + ft, at + t + 0.01, DOOR_H, mats["trim"], col)
        box(f"{d['name']}_门套上", a, at - t - 0.01, DOOR_H - ft, b, at + t + 0.01, DOOR_H, mats["trim"], col)
        knob_y = at + 0.05 if d.get("swing") == "south" else at - 0.05
        box(f"{d['name']}_把手", b - 0.12, min(at, knob_y), 0.98, b - 0.08, max(at, knob_y), 1.02, mats["brass"], col)
        box(f"{d['name']}_把手2", b - 0.12, min(at, 2 * at - knob_y), 0.98, b - 0.08, max(at, 2 * at - knob_y), 1.02,
            mats["brass"], col)
    else:
        box(f"{d['name']}_门板", at - 0.02, a + ft, 0, at + 0.02, b - ft, DOOR_H - ft, mats["door"], col, bevel=0.004)
        for s in (a, b - ft):
            box(f"{d['name']}_门套", at - t - 0.01, s, 0, at + t + 0.01, s + ft, DOOR_H, mats["trim"], col)
        box(f"{d['name']}_门套上", at - t - 0.01, a, DOOR_H - ft, at + t + 0.01, b, DOOR_H, mats["trim"], col)
        for dx in (-0.06, 0.02):
            box(f"{d['name']}_把手", at + dx, b - 0.14, 0.98, at + dx + 0.04, b - 0.10, 1.02, mats["brass"], col)


def build_window(col, mats):
    """整面落地窗：玻璃 + 竖框 + 上下框 + 可推开的窗扇。"""
    win = PLAN["windows"][0]
    wx = win["line"][0]
    W0, W1 = win["line"][1], win["line"][3]
    y0, y1 = W0, W1
    n = int((W1 - W0) / win.get("mullion_every_m", 1.5))
    mull = [W0 + (W1 - W0) * i / (n + 1) for i in range(1, n + 1)]
    fw, fd = 0.05, 0.10      # 框宽、框深
    frame = mats["frame"]
    box("窗_下框", wx - fd, y0, 0, wx, y1, 0.06, frame, col)
    box("窗_上框", wx - fd, y0, CEIL - 0.08, wx, y1, CEIL, frame, col)
    for i, m in enumerate(mull):
        if y0 < m < y1:
            box(f"窗_竖框_{i}", wx - fd + 0.004, m - fw / 2, 0.06, wx - 0.004, m + fw / 2, CEIL - 0.08, frame, col)
    # 玻璃
    gx = wx + 0.01           # 玻璃放在框外侧，不和框重叠（重叠会出黑点）
    plane("窗_玻璃", [(gx, y0, 0), (gx, y1, 0), (gx, y1, CEIL), (gx, y0, CEIL)], mats["glass"], col)
    # 可推开的窗扇：落地推窗，占满它所在的那一格（两根竖框之间）
    edges = [W0] + mull + [W1]
    for o in win.get("openable", []):
        a, b = o["y"]
        if not (y0 <= a and b <= y1):
            continue
        mid = (a + b) / 2
        a = max(e for e in edges if e <= mid) + fw / 2
        b = min(e for e in edges if e >= mid) - fw / 2
        z0, z1 = 0.06, CEIL - 0.08
        fx = wx - fd
        sw = 0.035
        box("窗扇_左", fx - 0.03, a, z0, fx, a + sw, z1, frame, col)
        box("窗扇_右", fx - 0.03, b - sw, z0, fx, b, z1, frame, col)
        box("窗扇_下", fx - 0.03, a, z0, fx, b, z0 + sw, frame, col)
        box("窗扇_上", fx - 0.03, a, z1 - sw, fx, b, z1, frame, col)
        box("窗扇_把手", fx - 0.06, b - 0.09, 1.0, fx - 0.03, b - 0.07, 1.16, mats["brass"], col)


def build_view(time: str, col):
    """窗外江景：一张全景图贴在楼外一圈半圆柱面上（半径 60 米），自己发光，也是房间里傍晚环境光的来源。

    用圆柱而不是平面：这样从房间各个角度看过去，楼的大小都对（平面贴图斜着看会被拉大）。
    图的水平视角 = fov_deg；东方明珠放在正东稍偏左（户型里写的“正前方偏左”）。
    图外面的部分镜像延伸（只是江面和天空，不容易看出来）。
    """
    v = VIEWS[time]
    img = bpy.data.images.load(str(v["image"]), check_existing=True)
    iw, ih = img.size
    fov = math.radians(v["fov_deg"])
    radius = 60.0
    cx, cy = 5.4, 5.5                      # 圆柱中心（卧室附近）
    eye = 1.45
    height = radius * fov * ih / iw        # 圆柱展开后保持图片比例 → 水平、竖直的角度一致
    zt = eye + v["horizon"] * height
    zb = zt - height
    # 方位角：从北顺时针。图中心对着 center_bearing
    c = math.radians(v["center_bearing"])
    steps = 96
    verts, uvs = [], []
    for i in range(steps + 1):
        az = math.radians(-5) + math.radians(190) * i / steps          # 从北偏西 5° 到南偏西 5°
        x = cx + radius * math.sin(az)
        y = cy + radius * math.cos(az)
        u = 0.5 + (az - c) / fov
        # 往下多延伸一截（从高处往下看得到），图下面的部分用镜像的江面补；往上也延伸一截，用镜像的天空补
        # （俯视的图天空占得少，不补的话从屋里抬头能看到图的上边缘）
        verts += [(x, y, zb - 0.6 * height), (x, y, zt), (x, y, zt + 0.8 * height)]
        uvs += [(u, -0.6), (u, 1.0), (u, 1.8)]
    faces = [(3 * i + k, 3 * i + 3 + k, 3 * i + 4 + k, 3 * i + 1 + k) for i in range(steps) for k in (0, 1)]
    me = bpy.data.meshes.new("窗外江景")
    me.from_pydata(verts, [], faces)
    me.update()
    layer = me.uv_layers.new(name="UVMap")
    for li, loop in enumerate(me.loops):
        layer.data[li].uv = uvs[loop.vertex_index]
    ob = bpy.data.objects.new("窗外江景", me)
    col.objects.link(ob)
    me.materials.append(mat_view(v["image"], v["strength"]))
    ob.visible_shadow = False
    # 世界背景：傍晚的天色（反光里会看到一点）
    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (*v["world"], 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = v.get("world_strength", 0.3)


def apply_time(time: str, col):
    """按时间调灯：室内灯整体乘一个系数；白天在落地窗内侧放一排朝屋里的面光源（天光）和一个太阳。
    要在家具（带的小灯）都摆好之后调用。"""
    v = VIEWS[time]
    g = bpy.data.materials.get("窗玻璃")
    if g and "glass_ior" in v:
        g.node_tree.nodes["Fresnel"].inputs["IOR"].default_value = v["glass_ior"]
    k = v.get("lamps", 1.0)
    for ld in bpy.data.lights:
        if ld.type != "SUN":
            ld.energy *= k
    win = PLAN["windows"][0]
    wx, W0, W1 = win["line"][0], win["line"][1], win["line"][3]
    if v.get("sky"):
        # 每 1.5 米一块，贴着玻璃内侧、朝西（屋里）照；相机看不到它，也不在玻璃上反出来
        n = max(1, round((W1 - W0) / 1.5))
        for i in range(n):
            ld = bpy.data.lights.new(f"窗口天光_{i}", "AREA")
            ld.shape = "RECTANGLE"
            ld.size = (W1 - W0) / n * 0.95
            ld.size_y = CEIL - 0.3
            ld.energy = v["sky"] / n
            ld.color = (0.86, 0.92, 1.0)
            ob = bpy.data.objects.new(ld.name, ld)
            ob.location = (wx - 0.07, W0 + (i + 0.5) * (W1 - W0) / n, CEIL / 2)
            ob.rotation_euler = (math.pi / 2, 0, math.pi / 2)    # 面光默认朝 -z；转成朝 -x（屋里）
            ob.visible_camera = False
            ob.visible_glossy = False
            col.objects.link(ob)
    if v.get("sun"):
        bearing, elev, strength = v["sun"]
        ld = bpy.data.lights.new("太阳", "SUN")
        ld.energy = strength
        ld.angle = math.radians(1.5)
        ld.color = (1.0, 0.95, 0.86)
        ob = bpy.data.objects.new("太阳", ld)
        # 太阳光朝自己的 -z 照。光从 bearing 方向来 → 灯的 -z 指向 bearing 的反方向
        b, e = math.radians(bearing), math.radians(elev)
        d = Vector((-math.sin(b) * math.cos(e), -math.cos(b) * math.cos(e), -math.sin(e)))
        ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        col.objects.link(ob)


def build_room_shell(rid, col, mats):
    """一个房间的地板、天花板和天花板四周的石膏线（只沿着有墙的地方）。"""
    r = room(rid)
    x0, y0, x1, y1 = r["rect"]
    floor = mats.get(f"floor_{rid}", mats["floor"])
    # 浴室地砖需要按米数映射，供 glTF 导出时使用可重复的图片纹理。
    uv = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)] if rid == 'bath' else None
    plane(f"{r['name']}_地板", [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], floor, col, uv=uv)
    plane(f"{r['name']}_天花板", [(x0, y0, CEIL), (x0, y1, CEIL), (x1, y1, CEIL), (x1, y0, CEIL)], mats["ceiling"], col)
    cm = 0.06
    W, H = PLAN["outline"]
    for name, edge, inward in (("南", (x0, y0, x1, y0), 1), ("北", (x0, y1, x1, y1), -1),
                               ("西", (x0, y0, x0, y1), 1), ("东", (x1, y0, x1, y1), -1)):
        horiz = edge[1] == edge[3]
        at = edge[1] if horiz else edge[0]
        if not horiz and at == W:
            continue                                   # 落地窗
        t = (OUTER_T if (at in ((0, H) if horiz else (0,))) else WALL_T) / 2
        f = at + inward * t
        for lo, hi in wall_cover(edge):
            lo, hi = lo + (0 if horiz else 0), min(hi, W - 0.1) if horiz else hi
            if horiz:
                box(f"石膏线_{name}", lo, f, CEIL - cm, hi, f + inward * cm, CEIL, mats["trim"], col)
            else:
                box(f"石膏线_{name}", f, lo, CEIL - cm, f + inward * cm, hi, CEIL, mats["trim"], col)


# 傍晚各房间吸顶灯的亮度（瓦）：调暗，主要靠台灯、串灯、镜前灯、吊灯这些小灯
CEILING_W = {"bedroom": 35, "living": 30, "kitchen": 28, "bath": 18, "hall": 14, "closet": 16}
CEILING_AT = {"bedroom": (-0.3, 0.0), "kitchen": (-0.3, 0.6), "hall": (0.0, -0.2)}   # 灯的位置相对房间中心挪一点


def add_lamps(lamps, col):
    """家具自带的小灯（落地灯、吊灯、镜前灯…）：(名字, x, y, z, 瓦数)。"""
    for name, x, y, z, energy in lamps:
        lp = bpy.data.lights.new(name, "POINT")
        lp.energy = energy
        lp.shadow_soft_size = 0.1
        lp.color = (1.0, 0.68, 0.45)
        o = bpy.data.objects.new(name, lp)
        o.location = (x, y, z)
        o.visible_glossy = False
        col.objects.link(o)


def build_lights(rid, col):
    """傍晚室内灯：天花板一大片暖光（像吸顶灯透过灯罩）；卧室再按家具放床头灯、台灯、镜前灯、串灯。"""
    r = room(rid)
    x0, y0, x1, y1 = r["rect"]
    ld = bpy.data.lights.new(f"吸顶暖光_{rid}", "AREA")
    ld.shape = "DISK"
    ld.size = 1.2 if (x1 - x0) * (y1 - y0) > 12 else 0.8
    ld.energy = CEILING_W.get(rid, 20)
    ld.color = (1.0, 0.78, 0.6)
    ob = bpy.data.objects.new(f"吸顶暖光_{rid}", ld)
    dx, dy = CEILING_AT.get(rid, (0.0, 0.0))
    ob.location = ((x0 + x1) / 2 + dx, (y0 + y1) / 2 + dy, CEIL - 0.02)
    ob.visible_glossy = False          # 不在玻璃和地板上反出一个白圆盘
    col.objects.link(ob)
    if rid != "bedroom":
        return
    # 台灯的光源跟着家具走（床头柜台灯、书桌台灯）
    furn = {i["id"]: i for i in PLAN.get("furniture", {}).get(rid, [])}
    lamps = {}
    for key, name in (("nightstand_l", "床头灯_左"), ("nightstand_r", "床头灯_右")):
        if key in furn:
            a0, b0, a1, b1 = furn[key]["rect"]
            lamps[name] = ((a0 + a1) / 2 + 0.04, (b0 + b1) / 2 + 0.05, furn[key].get("h", 0.55) + 0.36, 30)
    if "desk" in furn:
        a0, b0, a1, b1 = furn["desk"]["rect"]
        lamps["书桌台灯"] = (a1 - 0.12, b1 - 0.15, furn["desk"].get("h", 0.75) + 0.33, 14)
    if "vanity" in furn:                 # 镜前灯泡的光
        a0, b0, a1, b1 = furn["vanity"]["rect"]
        lamps["镜前灯"] = ((a0 + a1) / 2, b0 + 0.25, furn["vanity"].get("h", 0.75) + 0.6, 22)
    if "bed" in furn:                    # 纱帐串灯一圈的光
        a0, b0, a1, b1 = furn["bed"]["rect"]
        lamps["串灯光"] = ((a0 + a1) / 2, b1 - 0.4, CEIL - 0.45, 12)
    for name, (x, y, z, energy) in lamps.items():
        lp = bpy.data.lights.new(name, "POINT")
        lp.energy = energy
        lp.shadow_soft_size = 0.12
        lp.color = (1.0, 0.66, 0.42)
        o = bpy.data.objects.new(name, lp)
        o.location = (x, y, z)
        o.visible_glossy = False
        col.objects.link(o)


def materials():
    return {
        "floor": mat_wood_floor(),
        "wall": mat_basic("墙（奶油粉）", "#f2d6d3", rough=0.85),
        "ceiling": mat_basic("天花板（暖白）", "#f8efe8", rough=0.9),
        "trim": mat_basic("白色线条", "#fbf6f1", rough=0.45),
        "door": mat_basic("门（奶白）", "#f7efe9", rough=0.4),
        "frame": mat_basic("窗框（香槟色）", "#d9c6b0", rough=0.35),
        "brass": mat_basic("金色把手", "#c9a46a", rough=0.25),
        "glass": mat_glass(),
        "floor_bath": mat_tile("浴室地砖（暖白）", "#efe4dc", "#d9c8bd", scale=(6.0, 6.0, 1.0)),
    }


def setup_render(args):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = args.samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 8
    sc.cycles.transparent_max_bounces = 8
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.cycles.blur_glossy = 1.0
    sc.cycles_curves.shape = "RIBBONS"          # 毛发用扁带渲染，比圆柱快很多，远看一样
    w, h = (int(v) for v in args.size.lower().split("x"))
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast" if "AgX - Medium High Contrast" in \
        [i.identifier for i in sc.view_settings.bl_rna.properties["look"].enum_items] else "None"
    sc.view_settings.exposure = args.exposure


def setup_camera(name):
    c = CAMERAS[name]
    cd = bpy.data.cameras.new(name)
    if "ortho" in c:
        cd.type = "ORTHO"
        cd.ortho_scale = c["ortho"]
        cd.clip_start = 0.01
        cd.clip_end = 10
        ob = bpy.data.objects.new(name, cd)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = c["loc"]
        ob.rotation_euler = (0, 0, 0)          # 朝下看，画面上方 = +y（北）
        bpy.context.scene.camera = ob
        sc = bpy.context.scene
        sc.render.resolution_y = sc.render.resolution_x
        return
    cd.lens = c["lens"]
    cd.sensor_width = 36
    cd.clip_start = 0.05
    cd.clip_end = 500
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = c["loc"]
    dx, dy, dz = (c["look"][i] - c["loc"][i] for i in range(3))
    ob.rotation_euler = (math.atan2(math.hypot(dx, dy), -dz), 0, math.atan2(dy, dx) - math.pi / 2)
    bpy.context.scene.camera = ob


WORLD_DEF = HOME.parent.parent / "world" / "room.yaml"     # 远黛过日子用的家（房间、地点、镜头）


def _upstream_colors(sock, seen=None) -> list:
    """一个颜色输入往上游找：程序化纹理（木纹、混色、渐变）里写死的颜色都收集起来。"""
    seen = seen if seen is not None else set()
    out = []
    for link in sock.links:
        n = link.from_node
        if n.name in seen:
            continue
        seen.add(n.name)
        if n.type == "RGB":
            out.append(tuple(n.outputs[0].default_value))
        elif n.type == "VALTORGB":
            out += [tuple(e.color) for e in n.color_ramp.elements]
        for i in n.inputs:
            if i.type == "RGBA":
                out += _upstream_colors(i, seen) if i.is_linked else [tuple(i.default_value)]
    return out


def _prepare_bath_tile_for_gltf() -> None:
    """仅在导出流程中把浴室程序砖替换成可嵌入 glTF 的重复图片。"""
    sys.path.insert(0, str(HERE))
    import bath_geometry
    variants = (
        ('浴室墙砖（樱花粉）', '浴室墙砖_导出', 512, 256, (3.125, 6.25, 1),
         lambda: bath_geometry.brick_pixels(hexcol('#f5dada'), hexcol('#dbc2c0'))),
        ('浴室地砖（暖白）', '浴室地砖_导出', 256, 256, (3, 3, 1),
         lambda: bath_geometry.floor_pixels(hexcol('#efe4dc'), hexcol('#d9c8bd'))),
    )
    for material_name, image_name, width, height, scale, pixels in variants:
        material = bpy.data.materials.get(material_name)
        if not material or not material.use_nodes:
            continue
        image = bpy.data.images.new(image_name, width=width, height=height, alpha=True)
        image.pixels.foreach_set(pixels())
        image.pack()
        nodes, links = material.node_tree.nodes, material.node_tree.links
        base = nodes['Principled BSDF'].inputs['Base Color']
        for link in list(base.links):
            links.remove(link)
        uv = nodes.new('ShaderNodeUVMap')
        uv.uv_map = 'UVMap'
        mapping = nodes.new('ShaderNodeMapping')
        mapping.inputs['Scale'].default_value = scale
        texture = nodes.new('ShaderNodeTexImage')
        texture.image, texture.extension = image, 'REPEAT'
        links.new(uv.outputs['UV'], mapping.inputs['Vector'])
        links.new(mapping.outputs['Vector'], texture.inputs['Vector'])
        links.new(texture.outputs['Color'], base)


def _flatten_for_gltf() -> None:
    """glTF 只认图片纹理：程序化的底色（木地板、玩偶的混色……）导出去会变成白的。导出前把它们换成平均的纯色；
    玻璃换成简单的半透明（原来的玻璃是自己拼的节点，导出去是不透明的白板，会挡住窗外）。只影响导出，不影响渲染。"""
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        nt = m.node_tree
        # 只有透明隔断需要简化；电磁炉的黑玻璃必须保留不透明材质。
        if m.name in {"窗玻璃", "淋浴玻璃"}:
            nt.nodes.clear()
            bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
            bsdf.inputs["Base Color"].default_value = (0.95, 0.97, 1.0, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.03
            bsdf.inputs["Alpha"].default_value = 0.08
            o = nt.nodes.new("ShaderNodeOutputMaterial")
            nt.links.new(bsdf.outputs[0], o.inputs["Surface"])
            m.surface_render_method = "BLENDED"
            continue
        for n in nt.nodes:
            if n.type != "BSDF_PRINCIPLED":
                continue
            bc = n.inputs["Base Color"]
            if bc.is_linked and bc.links[0].from_node.type not in {"TEX_IMAGE", "VERTEX_COLOR"}:
                cols = [c for c in _upstream_colors(bc) if len(c) >= 3]
                if cols:
                    avg = [sum(c[i] for c in cols) / len(cols) for i in range(3)]
                    for link in list(bc.links):
                        nt.links.remove(link)
                    bc.default_value = (*avg, 1.0)
            for name in ("Roughness", "Metallic"):
                sk = n.inputs[name]
                if sk.is_linked and sk.links[0].from_node.type != "TEX_IMAGE":
                    for link in list(sk.links):
                        nt.links.remove(link)


def export_home(path: str) -> None:
    """导出给 UE 用的整套房子（.glb）：墙、窗、家具、玩偶、窗外江景，加上
    - 每个房间跟拍用的镜头（world/room.yaml 里 rooms.*.camera，名字和 CAMERAS 一样）；
    - 每个地点一个空物体 spot_<id>（站 / 坐的位置，+X 轴 = 面朝的方向），每个房间一个 screen_<id>（凑近说话时站的位置）。
      空物体带自定义属性（room、poses），glTF 里在 extras。
    UE 那边以远黛发来的 hello（同一份 room.yaml）为准，这些空物体是方便在编辑器里看、对位置。
    导出时不带：毛发（glTF 不支持，UE 里另做）、程序化材质的纹理（只带底色、粗糙度）、面光源（UE 里重新打光）。
    """
    defn = yaml.safe_load(WORLD_DEF.read_text(encoding="utf-8"))
    col = collection("标记点")
    for rid, r in defn["rooms"].items():
        if r.get("camera") in CAMERAS and r["camera"] not in bpy.data.objects:
            setup_camera(r["camera"])
        e = bpy.data.objects.new(f"screen_{rid}", None)
        e.empty_display_type = "SINGLE_ARROW"
        e.location = (float(r["screen"][0]), float(r["screen"][1]), 0.0)
        e["room"] = rid
        col.objects.link(e)
    for sid, sp in defn["spots"].items():
        if not sp.get("pos"):
            continue
        e = bpy.data.objects.new(f"spot_{sid}", None)
        e.empty_display_type = "ARROWS"
        e.empty_display_size = 0.3
        e.location = (float(sp["pos"][0]), float(sp["pos"][1]), 0.0)
        e.rotation_euler = (0.0, 0.0, math.radians(90.0 - float(sp.get("face", 0))))   # 方位角（0 = 北）→ 从 +X 逆时针
        e["room"] = sp["room"]
        e["poses"] = ",".join(sp.get("poses") or [])
        col.objects.link(e)
    # 程序化色块不是“平均色”：先保留玩偶的内耳、腮红和肉垫，再处理其他材质。
    if 'plush' in sys.modules:
        sys.modules['plush'].prepare_export_colors()
    _prepare_bath_tile_for_gltf()
    _flatten_for_gltf()
    out = Path(path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_apply=True, export_cameras=True,
                              export_lights=True, export_extras=True, export_yup=True)
    print("exported", out, f"{out.stat().st_size / 1e6:.1f} MB")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--render")
    ap.add_argument("--save")
    ap.add_argument("--samples", type=int, default=96)
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--camera", default="bedroom_main",
                    help="机位（见 CAMERAS）；逗号分隔多个 = 搭一次、每个机位各渲染一张：--render 给的是文件名前缀")
    ap.add_argument("--time", default="dusk", choices=sorted(VIEWS))
    ap.add_argument("--exposure", type=float, default=None, help="曝光（不填 = 按 --time 的默认）")
    ap.add_argument("--rooms", default="all", help="摆哪些房间的家具（逗号分隔的 id，all = 全部）")
    ap.add_argument("--no-furniture", action="store_true", help="只搭空房间")
    ap.add_argument("--no-soft", action="store_true", help="不做布料模拟和毛发（快，用来看摆放）")
    ap.add_argument("--export", help="导出给 UE 用的整套房子（.glb，带每个房间的镜头和地点标记），见 export_home")
    args = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = materials()
    shell = collection("墙和窗")
    build_walls(shell, mats)
    build_window(shell, mats)
    for r in PLAN["rooms"]:
        col = collection(r["name"])
        build_room_shell(r["id"], col, mats)
        build_lights(r["id"], col)
    wanted = [r["id"] for r in PLAN["rooms"]] if args.rooms == "all" else args.rooms.split(",")
    if not args.no_furniture:
        sys.path.insert(0, str(HERE))
        import furniture
        import rooms
        import soft
        soft.NO_FUR = bool(args.export)
        kit = {"box": box, "plane": plane, "hexcol": hexcol, "CEIL": CEIL, "soft": not args.no_soft,
               "mat_tile": mat_tile, "glass": mats["glass"], "WALL_T": WALL_T, "OUTER_T": OUTER_T}
        for rid in wanted:
            col = collection(room(rid)["name"] + "家具")
            if rid == "bedroom":
                furniture.build_bedroom(PLAN, col, kit)
            else:
                add_lamps(rooms.build_room(rid, PLAN, col, kit), col)
    build_view(args.time, collection("窗外"))
    apply_time(args.time, collection("时间光照"))
    if args.exposure is None:
        args.exposure = VIEWS[args.time].get("exposure", 0.0)
    if args.export:
        export_home(args.export)
        if not args.render and not args.save:
            return
    cams = args.camera.split(",")
    for c in cams:
        if c not in CAMERAS:
            raise SystemExit(f"没有这个机位：{c}（有：{', '.join(sorted(CAMERAS))}）")
    for i, cam in enumerate(cams):
        setup_render(args)
        setup_camera(cam)
        if args.save and i == 0:
            bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save).resolve()))
            print("saved", args.save)
        if args.render:
            out = args.render if len(cams) == 1 else f"{args.render.removesuffix('.png')}_{cam}.png"
            bpy.context.scene.render.filepath = str(Path(out).resolve())
            bpy.ops.render.render(write_still=True)
            print("rendered", out)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv)

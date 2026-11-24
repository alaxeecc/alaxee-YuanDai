"""按 floorplan.yaml 在 Blender 里搭“远黛的家”（现在先搭卧室）。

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
    --time dusk       窗外时间（现在只有 dusk = 傍晚；以后加 day / night）
    --no-furniture    只搭空房间（墙、地板、落地窗、窗外江景、灯）

单位：米。坐标和 floorplan.yaml 一致：x 朝东（朝江），y 朝北，z 朝上，地面 z = 0。
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy
import yaml

HERE = Path(__file__).resolve().parent
HOME = HERE.parent
PLAN = yaml.safe_load((HOME / "floorplan.yaml").read_text(encoding="utf-8"))
CEIL = float(PLAN["ceiling_m"])
DOOR_H = 2.1
WALL_T = 0.12          # 内墙厚
OUTER_T = 0.24         # 外墙厚

# horizon：地平线在图里从上往下的比例；fov_deg：这张图的水平视角；center_bearing：图中心朝哪（从北顺时针）
VIEWS = {"dusk": {"image": HOME / "view" / "view_dusk.jpg", "horizon": 0.58, "fov_deg": 100, "center_bearing": 86,
                  "strength": 1.6, "world": (0.32, 0.30, 0.45)}}

# 机位：位置、看向哪里、焦距（mm）
CAMERAS = {
    # 站在卧室门口，看向落地窗：左边是床，正前方是窗和江景，右边是书桌和梳妆台
    # 焦距 24mm ≈ 手机主摄（1x），人眼看着比较自然；更广的镜头会把房间和家具拉得变形、显得更大
    "bedroom_main": {"loc": (3.45, 4.15, 1.5), "look": (7.6, 4.75, 1.15), "lens": 24},
    # 西南角（书架前）斜着看
    "bedroom_corner": {"loc": (3.85, 3.0, 1.5), "look": (7.6, 6.0, 1.1), "lens": 24},
    "bedroom_main_wide": {"loc": (3.5, 3.12, 1.45), "look": (7.6, 5.6, 1.2), "lens": 18},
    # 从床尾往窗外看
    "bedroom_window": {"loc": (4.4, 4.2, 1.35), "look": (7.6, 4.9, 1.35), "lens": 22},
    # 近看床（检查被子、枕头、玩偶）
    "bedroom_bed_close": {"loc": (4.55, 4.2, 1.3), "look": (6.0, 6.0, 0.65), "lens": 32},
    # 近看地毯和书架那一侧
    "bedroom_rug_close": {"loc": (3.9, 3.05, 1.1), "look": (5.3, 4.3, 0.15), "lens": 30},
    # 正上方往下看的俯视图（正交，没有透视）：用来和户型图对比尺寸、方向。画面正上方 = 北，右边 = 东（江）
    "bedroom_top": {"loc": (5.4, 4.8, 2.4), "ortho": 4.8, "room": "bedroom"},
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


def build_walls(rect, col, mats):
    """只搭这个房间四周的墙（东边是落地窗不搭墙）。墙中心线在户型线上。"""
    x0, y0, x1, y1 = rect
    W, H = PLAN["outline"]
    sides = [("南墙", (x0, y0, x1, y0)), ("北墙", (x0, y1, x1, y1)), ("西墙", (x0, y0, x0, y1))]
    for name, (a0, b0, a1, b1) in sides:
        outer = (b0 in (0, H)) or (a0 == 0)
        t = (OUTER_T if outer else WALL_T) / 2
        horiz = b0 == b1
        lo, hi = (a0, a1) if horiz else (b0, b1)
        lo, hi = lo - t, hi + t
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
        # 踢脚线（房间里那一面）
        inward = 1 if (horiz and b0 == y0) or (not horiz) else -1
        sk = 0.012
        last = lo
        for ca, cb, _ in cuts + [(hi, hi, None)]:
            if ca - last > 0.02:
                if horiz:
                    yy = b0 + inward * t
                    box(f"{name}_踢脚线", last, yy, 0, ca, yy + inward * sk, 0.09, mats["trim"], col)
                else:
                    xx = a0 + t
                    box(f"{name}_踢脚线", xx, last, 0, xx + sk, ca, 0.09, mats["trim"], col)
            last = cb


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


def build_window(rect, col, mats):
    """这个房间那一段落地窗：玻璃 + 竖框 + 上下框 + 可推开的窗扇。"""
    x0, y0, x1, y1 = rect
    win = PLAN["windows"][0]
    wx = win["line"][0]
    W0, W1 = win["line"][1], win["line"][3]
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
        # 往下多延伸一截（从 120 米高往下看得到），图下面的部分用镜像的江面补
        verts += [(x, y, zb - 0.6 * height), (x, y, zt)]
        uvs += [(u, -0.6), (u, 1.0)]
    faces = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(steps)]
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
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.3


def build_room_shell(rid, col, mats):
    r = room(rid)
    x0, y0, x1, y1 = r["rect"]
    plane(f"{r['name']}_地板", [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], mats["floor"], col)
    plane(f"{r['name']}_天花板", [(x0, y0, CEIL), (x0, y1, CEIL), (x1, y1, CEIL), (x1, y0, CEIL)], mats["ceiling"], col)
    build_walls(r["rect"], col, mats)
    build_window(r["rect"], col, mats)
    # 天花板四周一圈石膏线（少女风的小细节）
    t = WALL_T / 2
    cm = 0.06
    xa, xb, ya, yb = x0 + t, x1 - 0.1, y0 + t, y1 - t
    box("石膏线_南", xa, ya, CEIL - cm, xb, ya + cm, CEIL, mats["trim"], col)
    box("石膏线_北", xa, yb - cm, CEIL - cm, xb, yb, CEIL, mats["trim"], col)
    box("石膏线_西", xa, ya, CEIL - cm, xa + cm, yb, CEIL, mats["trim"], col)


def build_lights(rid, col):
    """傍晚室内灯：天花板一大片暖光（像吸顶灯透过灯罩），床头一盏小暖灯。"""
    r = room(rid)
    x0, y0, x1, y1 = r["rect"]
    ld = bpy.data.lights.new("吸顶暖光", "AREA")
    ld.shape = "DISK"
    ld.size = 1.2
    ld.energy = 35                     # 傍晚：吸顶灯调暗，主要靠台灯、串灯、镜前灯
    ld.color = (1.0, 0.78, 0.6)
    ob = bpy.data.objects.new("吸顶暖光", ld)
    ob.location = ((x0 + x1) / 2 - 0.3, (y0 + y1) / 2, CEIL - 0.02)
    ob.visible_glossy = False          # 不在玻璃和地板上反出一个白圆盘
    col.objects.link(ob)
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


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--render")
    ap.add_argument("--save")
    ap.add_argument("--samples", type=int, default=96)
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--camera", default="bedroom_main", choices=sorted(CAMERAS))
    ap.add_argument("--time", default="dusk", choices=sorted(VIEWS))
    ap.add_argument("--exposure", type=float, default=0.0)
    ap.add_argument("--rooms", default="bedroom")
    ap.add_argument("--no-furniture", action="store_true", help="只搭空房间")
    ap.add_argument("--no-soft", action="store_true", help="不做布料模拟和毛发（快，用来看摆放）")
    args = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = materials()
    for rid in args.rooms.split(","):
        col = collection(room(rid)["name"])
        build_room_shell(rid, col, mats)
        build_lights(rid, col)
        if rid == "bedroom" and not args.no_furniture:
            sys.path.insert(0, str(HERE))
            import furniture
            furniture.build_bedroom(PLAN, collection("卧室家具"),
                                    {"box": box, "hexcol": hexcol, "CEIL": CEIL, "soft": not args.no_soft})
    build_view(args.time, collection("窗外"))
    setup_render(args)
    setup_camera(args.camera)
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save).resolve()))
        print("saved", args.save)
    if args.render:
        bpy.context.scene.render.filepath = str(Path(args.render).resolve())
        bpy.ops.render.render(write_still=True)
        print("rendered", args.render)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv)

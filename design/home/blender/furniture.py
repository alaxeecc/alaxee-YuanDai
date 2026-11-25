"""卧室家具（脚本做的第一版：形状简单，靠材质和灯光出感觉）。

每个函数按 floorplan.yaml 里那件家具的占地（rect / circle）来摆，所以改户型时家具会跟着动。
软东西（玩偶、褶边床品、长毛地毯）这里先用“圆润的形状 + 绒面材质”近似，以后可以换成更好的模型。
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import soft

K: dict = {}            # build_home 传进来：box、hexcol、CEIL、col


# ───────────────────────── 形状 ─────────────────────────

def _obj(name, bm, mat):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    K["col"].objects.link(ob)
    if mat:
        me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    return ob


def soft_box(name, x0, y0, z0, x1, y1, z1, mat, round_=0.04, subd=2):
    """圆润的方块：倒角 + 细分，适合靠垫、床垫、沙发。"""
    ob = K["box"](name, x0, y0, z0, x1, y1, z1, mat, K["col"])
    m = ob.modifiers.new("bevel", "BEVEL")
    m.width = round_
    m.segments = 3
    if subd:
        s = ob.modifiers.new("subd", "SUBSURF")
        s.levels = s.render_levels = subd
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def sphere(name, c, r, mat, scale=(1, 1, 1), seg=24, tilt=(0.0, 0.0)):
    """球 / 椭球。tilt = 绕自身中心先绕 x、再绕 y 转多少（弧度），比如兔子耳朵往外歪。"""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=1.0)
    bmesh.ops.transform(bm, matrix=Matrix.Diagonal((r * scale[0], r * scale[1], r * scale[2], 1)), verts=bm.verts)
    if tilt != (0.0, 0.0):
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(tilt[1], 3, "Y") @ Matrix.Rotation(tilt[0], 3, "X"),
                         verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(c), verts=bm.verts)
    return _obj(name, bm, mat)


def cylinder(name, c, r, h, mat, seg=48, r_top=None, cap=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=cap, segments=seg, radius1=r, radius2=r if r_top is None else r_top, depth=h)
    bmesh.ops.translate(bm, vec=Vector((c[0], c[1], c[2] + h / 2)), verts=bm.verts)
    return _obj(name, bm, mat)


def torus(name, c, R, r, mat, rot=(0, 0, 0)):
    bm = bmesh.new()
    segs, rings = 48, 12
    verts = []
    for i in range(segs):
        a = 2 * math.pi * i / segs
        row = []
        for j in range(rings):
            b = 2 * math.pi * j / rings
            row.append(bm.verts.new(((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a),
                                     r * math.sin(b))))
        verts.append(row)
    for i in range(segs):
        for j in range(rings):
            bm.faces.new((verts[i][j], verts[(i + 1) % segs][j], verts[(i + 1) % segs][(j + 1) % rings],
                          verts[i][(j + 1) % rings]))
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(rot[0], 3, "X") @ Matrix.Rotation(rot[1], 3, "Y")
                     @ Matrix.Rotation(rot[2], 3, "Z"), verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(c), verts=bm.verts)
    return _obj(name, bm, mat)


def drape(name, p0, p1, z_top, z_bot, mat, folds=7, depth=0.05, along="y", flare=1.0):
    """一片垂下来的布（窗帘、纱帐）：横向是波浪褶，越往下越散开一点。"""
    bm = bmesh.new()
    nx, nz = folds * 8, 12
    grid = []
    for k in range(nz + 1):
        t = k / nz                                 # 0 = 顶，1 = 底
        z = z_top + (z_bot - z_top) * t
        row = []
        for i in range(nx + 1):
            u = i / nx
            a = p0 + (p1 - p0) * u
            mid = (p0 + p1) / 2
            a = mid + (a - mid) * (1 + (flare - 1) * t)
            off = depth * (0.6 + 0.4 * t) * math.sin(u * folds * 2 * math.pi)
            row.append(bm.verts.new((off, a, z) if along == "y" else (a, off, z)))
        grid.append(row)
    for k in range(nz):
        for i in range(nx):
            bm.faces.new((grid[k][i], grid[k][i + 1], grid[k + 1][i + 1], grid[k + 1][i]))
    return _obj(name, bm, mat)


def place(ob, loc=(0, 0, 0), rot_z=0.0):
    ob.location = loc
    ob.rotation_euler = (0, 0, rot_z)
    return ob


# ───────────────────────── 材质 ─────────────────────────

def _mat(name, color, rough=0.6, sheen=0.0, sheen_tint=None, coat=0.0, metal=0.0, sss=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = K["hexcol"](color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if sheen:
        b.inputs["Sheen Weight"].default_value = sheen
        b.inputs["Sheen Roughness"].default_value = 0.4
        b.inputs["Sheen Tint"].default_value = K["hexcol"](sheen_tint or "#ffffff")
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if sss:
        b.inputs["Subsurface Weight"].default_value = sss
    return m


def _mat_fluffy(name, color, bump=0.6, scale=180.0):
    """绒毛：绒面光泽 + 很细的噪波凹凸（远看像毛茸茸）。"""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = _mat(name, color, rough=0.95, sheen=1.0, sheen_tint="#ffffff")
    nt = m.node_tree
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = 8
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    nt.links.new(n.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
    return m


def _mat_knit(name, color):
    """针织：一条条的粗棱（波浪纹做凹凸）+ 绒面。"""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = _mat(name, color, rough=0.9, sheen=0.8, sheen_tint="#ffffff")
    nt = m.node_tree
    w = nt.nodes.new("ShaderNodeTexWave")
    w.wave_type = "BANDS"
    w.bands_direction = "X"
    w.wave_profile = "SIN"
    w.inputs["Scale"].default_value = 60.0
    w.inputs["Distortion"].default_value = 1.5
    w.inputs["Detail"].default_value = 3.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Object"], w.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.6
    nt.links.new(w.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
    return m


def _mat_sheer(name, color, alpha=0.35):
    """纱：半透明 + 透光。"""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    N.remove(N["Principled BSDF"])
    tl = N.new("ShaderNodeBsdfTranslucent")
    tl.inputs["Color"].default_value = K["hexcol"](color)
    df = N.new("ShaderNodeBsdfDiffuse")
    df.inputs["Color"].default_value = K["hexcol"](color)
    tr = N.new("ShaderNodeBsdfTransparent")
    a = N.new("ShaderNodeMixShader")
    a.inputs["Fac"].default_value = 0.5
    L.new(tl.outputs[0], a.inputs[1])
    L.new(df.outputs[0], a.inputs[2])
    b = N.new("ShaderNodeMixShader")
    b.inputs["Fac"].default_value = alpha
    L.new(tr.outputs[0], b.inputs[1])
    L.new(a.outputs[0], b.inputs[2])
    L.new(b.outputs[0], N["Material Output"].inputs["Surface"])
    return m


def _mat_glow(name, color, strength):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = K["hexcol"](color)
    b.inputs["Emission Color"].default_value = K["hexcol"](color)
    b.inputs["Emission Strength"].default_value = strength
    return m


def mats():
    return {
        "white": _mat("白色烤漆", "#fbf7f3", rough=0.35, coat=0.3),
        "gold": _mat("金色", "#d8b47a", rough=0.25, metal=1.0),
        "bedding": _mat_fluffy("床品（浅粉）", "#f6cfd8", bump=0.15, scale=60),
        "sheet": _mat("床单（奶白）", "#fbf1ee", rough=0.8, sheen=0.5),
        "ruffle": _mat("床裙（浅粉）", "#f6cdd6", rough=0.8, sheen=0.6),
        "knit": _mat_knit("针织盖毯（奶油白）", "#f3e6d8"),
        "pillow": _mat_fluffy("枕头（奶白）", "#fbf3ef", bump=0.1, scale=80),
        "velvet": _mat("丝绒（樱花粉）", "#e9a3b4", rough=0.75, sheen=1.0, sheen_tint="#ffe4ec"),
        "velvet_deep": _mat("丝绒（玫瑰粉）", "#d9879c", rough=0.75, sheen=1.0, sheen_tint="#ffd9e4"),
        "rug": _mat_fluffy("毛绒地毯（奶白）", "#f6ede4", bump=0.2, scale=90),
        "fur_white": _mat_fluffy("白色绒毛", "#f7f1ec", bump=0.8),
        "fur_brown": _mat_fluffy("小熊绒毛", "#b98a62", bump=0.8),
        "fur_pink": _mat_fluffy("粉色绒毛", "#f4b9c8", bump=0.8),
        "sheer_pink": _mat_sheer("粉色纱帐", "#f7c6d4", alpha=0.45),
        "sheer_white": _mat_sheer("白纱帘", "#fff6f0", alpha=0.6),
        "shade": _mat_sheer("灯罩", "#fff1dc", alpha=0.0),
        "bulb": _mat_glow("暖光灯泡", "#ffd9a8", 18.0),
        "fairy": _mat_glow("串灯", "#ffcf8f", 30.0),
        "black": _mat("黑色", "#222024", rough=0.3),
        "screen": _mat_glow("屏幕", "#f7e4ee", 1.2),
        "mirror": _mat("镜子", "#ffffff", rough=0.02, metal=1.0),
        "book_a": _mat("书（粉）", "#e7a1b0", rough=0.6),
        "book_b": _mat("书（奶黄）", "#f1dcaa", rough=0.6),
        "book_c": _mat("书（薄荷）", "#bcd9c8", rough=0.6),
        "book_d": _mat("书（白）", "#f4efe9", rough=0.6),
        "eye": _mat("玩偶眼睛", "#1c1416", rough=0.15, coat=1.0),
        "leaf": _mat("叶子", "#6f9a63", rough=0.6),
        "pot": _mat("花盆（粉）", "#f0c2c8", rough=0.4),
        "rose": _mat("玫瑰", "#e46a8a", rough=0.5),
    }


# ───────────────────────── 家具 ─────────────────────────

FUR_MATS = {"白色绒毛", "小熊绒毛", "粉色绒毛"}


def _bed_cloth(x0, y0, x1, y1, mattress, M):
    """被子和枕头用布料模拟：被子从床垫上方落下来，自然地搭在床沿垂下去；枕头像充气一样鼓起来。"""
    col = K["col"]
    soft.make_collider(mattress)
    frame = next(o for o in col.objects if o.name.startswith("床架"))
    soft.make_collider(frame)
    duvet = soft.grid("被子", x0 - 0.28, y0 - 0.1, x1 + 0.28, y1 - 0.62, 0.66, 0.04, col, M["bedding"], noise=0.035)
    soft.make_cloth(duvet, mass=0.35, stiff=12.0, bend=0.05, shrink=-0.03)     # 布比床大一点点 → 自然起皱
    pillows = []
    for i, px in enumerate((x0 + 0.47, x1 - 0.47)):
        pb = soft.pillow_blank(f"枕头_{i}", (px, y1 - 0.4, 0.6), (0.68, 0.4, 0.06), col, M["pillow"])
        soft.make_cloth(pb, mass=0.2, stiff=8.0, bend=0.2, pressure=6.0, gravity=0.0, shrink=0.0)
        pillows.append(pb)
    soft.simulate(36)
    duvet = soft.freeze(duvet, solidify=0.035, subd=1)
    for i, pb in enumerate(pillows):
        p = soft.freeze(pb, subd=1)
        # 枕头靠在床头上：往后仰一点
        p.data.transform(Matrix.Translation(-Vector(p.location)))
        bb = [v.co for v in p.data.vertices]
        c = sum(bb, Vector()) / len(bb)
        p.data.transform(Matrix.Translation(-c))
        p.data.transform(Matrix.Rotation(math.radians(-28), 4, "X"))
        p.location = (c.x, c.y + 0.06, 0.66)
    # 床尾再搭一条针织盖毯：被子定住后当“地面”，盖毯从上面落下来
    soft.make_collider(duvet, thick=0.004)
    throw = soft.grid("床尾盖毯", x0 - 0.32, y0 + 0.12, x1 + 0.32, y0 + 0.62, 0.8, 0.035, col, M["knit"], noise=0.02,
                      seed=7)
    soft.make_cloth(throw, mass=0.4, stiff=10.0, bend=0.1, shrink=-0.02)
    soft.simulate(30)
    soft.freeze(throw, solidify=0.012, subd=1)
    soft.strip_collision(duvet)
    soft.strip_collision(mattress)
    soft.strip_collision(frame)


def bed(it, M):
    x0, y0, x1, y1 = it["rect"]                     # 床头在北（y1）
    CEIL = K["CEIL"]
    cx = (x0 + x1) / 2
    # 床架 + 床垫 + 被子
    soft_box("床架", x0 + 0.02, y0, 0.08, x1 - 0.02, y1 - 0.08, 0.32, M["velvet"], round_=0.04, subd=1)
    for dx in (x0 + 0.08, x1 - 0.12):
        for dy in (y0 + 0.06, y1 - 0.16):
            K["box"]("床脚", dx, dy, 0, dx + 0.04, dy + 0.04, 0.08, M["gold"], K["col"])
    mattress = soft_box("床垫", x0 + 0.06, y0 + 0.04, 0.32, x1 - 0.06, y1 - 0.12, 0.52, M["sheet"], round_=0.06)
    # 床裙：床架外面一圈荷叶边（被子底下露出来）
    ruffle = drape("床裙_尾", x0 + 0.02, x1 - 0.02, 0.36, 0.03, M["ruffle"], folds=16, depth=0.022, along="x",
                   flare=1.02)
    ruffle.location.y = y0 - 0.025
    for side, xx in (("左", x0 - 0.005), ("右", x1 + 0.005)):
        r = drape(f"床裙_{side}", y0, y1 - 0.1, 0.36, 0.03, M["ruffle"], folds=14, depth=0.022, along="y")
        r.location.x = xx
    if K.get("soft", True):
        _bed_cloth(x0, y0, x1, y1, mattress, M)
    else:
        soft_box("被子", x0, y0 - 0.02, 0.44, x1, y1 - 0.75, 0.6, M["bedding"], round_=0.09)
        for i, px in enumerate((x0 + 0.48, x1 - 0.48)):
            soft_box(f"枕头_{i}", px - 0.36, y1 - 0.58, 0.5, px + 0.36, y1 - 0.18, 0.66, M["sheet"], round_=0.08)
    # 床头板：高的软包，上沿是拱形
    soft_box("床头软包", x0 - 0.05, y1 - 0.1, 0.3, x1 + 0.05, y1 - 0.0, 1.25, M["velvet_deep"], round_=0.05)
    arch = cylinder("床头拱顶", (0, 0, 0), (x1 - x0) / 2 + 0.05, 0.1, M["velvet_deep"], seg=64)
    arch.rotation_euler = (math.pi / 2, 0, 0)
    arch.location = (cx, y1, 1.0)
    arch.scale = (1, 0.42, 1)
    sub = arch.modifiers.new("bevel", "BEVEL")
    sub.width = 0.03
    sub.segments = 3
    soft_box("小靠枕", cx - 0.22, y1 - 0.7, 0.55, cx + 0.22, y1 - 0.58, 0.85, M["fur_pink"], round_=0.06)
    # 纱帐：天花板上一个金色的圆环，两边垂下粉纱，挽在床头两侧
    ring_y = y1 - 0.35
    torus("纱帐圆环", (cx, ring_y, CEIL - 0.25), 0.45, 0.012, M["gold"])
    for side, (a, b) in (("左", (cx - 0.45, x0 - 0.25)), ("右", (cx + 0.45, x1 + 0.25))):
        d = drape(f"纱帐_{side}", a, b, CEIL - 0.25, 0.05, M["sheer_pink"], folds=6, depth=0.06, along="x", flare=1.0)
        d.location.y = ring_y
        # 往下斜着散开到床头两边
        lat = drape(f"纱帐侧_{side}", ring_y, y1 - 0.02, CEIL - 0.25, 0.05, M["sheer_pink"], folds=3, depth=0.05)
        lat.location.x = b
    # 串灯：沿着纱帐顶的一圈小灯泡，再往两侧垂下
    for i in range(28):
        a = 2 * math.pi * i / 28
        sphere("串灯", (cx + 0.47 * math.cos(a), ring_y + 0.47 * math.sin(a), CEIL - 0.27), 0.012, M["fairy"], seg=8)
    for side, xx in (("左", x0 - 0.2), ("右", x1 + 0.2)):
        for k in range(14):
            t = k / 13
            sphere("串灯", (cx + (xx - cx) * t, ring_y + 0.15 * math.sin(t * math.pi), CEIL - 0.3 - 1.6 * t ** 1.4),
                   0.011, M["fairy"], seg=8)


def nightstand(it, M, lamp=True):
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 0.55)
    soft_box("床头柜", x0, y0, 0.08, x1, y1, h, M["white"], round_=0.015, subd=0)
    K["box"]("床头柜抽屉缝", x0 + 0.02, y0 - 0.002, 0.3, x1 - 0.02, y0, 0.305, M["gold"], K["col"])
    sphere("抽屉把手", ((x0 + x1) / 2, y0 - 0.012, 0.42), 0.014, M["gold"])
    for dx in (x0 + 0.04, x1 - 0.06):
        for dy in (y0 + 0.04, y1 - 0.06):
            K["box"]("柜脚", dx, dy, 0, dx + 0.02, dy + 0.02, 0.08, M["gold"], K["col"])
    if lamp:
        cx, cy = (x0 + x1) / 2 + 0.04, (y0 + y1) / 2 + 0.05
        sphere("台灯底座", (cx, cy, h + 0.11), 0.09, M["pot"], scale=(1, 1, 1.2))
        cylinder("台灯杆", (cx, cy, h + 0.2), 0.008, 0.12, M["gold"], seg=12)
        cylinder("台灯罩", (cx, cy, h + 0.28), 0.15, 0.17, M["shade"], r_top=0.1, cap=False)
        sphere("台灯灯泡", (cx, cy, h + 0.36), 0.03, M["bulb"], seg=12)
    # 一个小相框 + 玫瑰
    K["box"]("相框", x0 + 0.06, y1 - 0.16, h, x0 + 0.2, y1 - 0.14, h + 0.17, M["gold"], K["col"])


def drawers(name, x0, y0, z0, x1, y1, z1, front, n, M):
    """落地的抽屉柜：柜体 + n 个抽屉面板（中间留细缝）+ 金色小把手。front = 抽屉朝哪边（west / north ...）。"""
    soft_box(name, x0, y0, z0, x1, y1, z1, M["white"], round_=0.008, subd=0)
    gap, hgt = 0.006, (z1 - z0 - 0.06) / n
    for k in range(n):
        za, zb = z0 + 0.05 + k * hgt + gap, z0 + 0.05 + (k + 1) * hgt - gap
        zc = (za + zb) / 2
        if front == "west":
            K["box"](f"{name}_抽屉", x0 - 0.012, y0 + 0.02, za, x0, y1 - 0.02, zb, M["white"], K["col"], bevel=0.003)
            K["box"](f"{name}_把手", x0 - 0.03, (y0 + y1) / 2 - 0.05, zc - 0.006, x0 - 0.012, (y0 + y1) / 2 + 0.05,
                     zc + 0.006, M["gold"], K["col"])
        elif front == "north":
            K["box"](f"{name}_抽屉", x0 + 0.02, y1, za, x1 - 0.02, y1 + 0.012, zb, M["white"], K["col"], bevel=0.003)
            K["box"](f"{name}_把手", (x0 + x1) / 2 - 0.05, y1 + 0.012, zc - 0.006, (x0 + x1) / 2 + 0.05, y1 + 0.03,
                     zc + 0.006, M["gold"], K["col"])
        elif front == "east":
            K["box"](f"{name}_抽屉", x1, y0 + 0.02, za, x1 + 0.012, y1 - 0.02, zb, M["white"], K["col"], bevel=0.003)
            K["box"](f"{name}_把手", x1 + 0.012, (y0 + y1) / 2 - 0.05, zc - 0.006, x1 + 0.03, (y0 + y1) / 2 + 0.05,
                     zc + 0.006, M["gold"], K["col"])
    # 底下一圈缩进的踢脚，柜子看着“落地”但不笨重
    K["box"](f"{name}_底座", x0 + 0.02, y0 + 0.02, 0, x1 - 0.02, y1 - 0.02, z0 + 0.05, M["gold"], K["col"])


def desk(it, M):
    """书桌：面朝窗（东）。南头是落地抽屉柜（和梳妆台连成 L 形），北头是一块侧板；桌面 4 厘米厚。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 0.75)
    ped = y0 + 0.5                                   # 抽屉柜占南头 0.5 米（正好在梳妆台的拐角）
    drawers("书桌抽屉柜", x0 + 0.02, y0, 0.0, x1, ped, h - 0.04, "west", 3, M)
    soft_box("书桌侧板", x0 + 0.04, y1 - 0.045, 0, x1, y1, h - 0.04, M["white"], round_=0.008, subd=0)
    soft_box("书桌面", x0 - 0.02, y0, h - 0.04, x1, y1, h, M["white"], round_=0.01, subd=0)
    # 桌面下一个薄抽屉
    K["box"]("书桌薄抽屉", x0 - 0.014, ped + 0.04, h - 0.12, x0 + 0.02, y1 - 0.08, h - 0.045, M["white"], K["col"],
             bevel=0.003)
    # 小笔记本电脑：屏幕朝人（朝西），在空出来的那段中间
    cy = (ped + y1) / 2
    K["box"]("电脑底座", x0 + 0.1, cy - 0.17, h, x0 + 0.34, cy + 0.17, h + 0.015, M["book_d"], K["col"])
    scr = K["box"]("电脑屏幕", 0, -0.17, 0, 0.012, 0.17, 0.23, M["book_d"], K["col"])
    scr.location = (x0 + 0.34, cy, h + 0.012)
    scr.rotation_euler = (0, -math.radians(14), 0)
    glow = K["box"]("电脑画面", -0.002, -0.155, 0.015, 0.0, 0.155, 0.215, M["screen"], K["col"])
    glow.location = scr.location
    glow.rotation_euler = scr.rotation_euler
    # 桌上：台灯、小盆栽、一摞书、笔筒
    cylinder("桌上台灯底", (x1 - 0.12, y1 - 0.15, h), 0.07, 0.02, M["gold"], seg=24)
    cylinder("桌上台灯杆", (x1 - 0.12, y1 - 0.15, h + 0.02), 0.008, 0.3, M["gold"], seg=12)
    sphere("桌上台灯罩", (x1 - 0.12, y1 - 0.15, h + 0.36), 0.08, M["shade"], scale=(1, 1, 0.8))
    sphere("桌上台灯泡", (x1 - 0.12, y1 - 0.15, h + 0.35), 0.025, M["bulb"], seg=12)
    cylinder("小花盆", (x1 - 0.14, ped + 0.12, h), 0.05, 0.08, M["pot"], seg=20)
    sphere("小绿植", (x1 - 0.14, ped + 0.12, h + 0.14), 0.07, M["leaf"], seg=12)
    for i, m in enumerate(("book_a", "book_c", "book_b")):
        K["box"]("书", x0 + 0.06, y0 + 0.08, h + i * 0.03, x0 + 0.3, y0 + 0.3, h + i * 0.03 + 0.028, M[m], K["col"])
    cylinder("笔筒", (x0 + 0.42, y0 + 0.2, h), 0.035, 0.1, M["pot"], seg=20)


def fluffy_chair(it, M):
    x0, y0, x1, y1 = it["rect"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    cylinder("椅子腿", (cx, cy, 0), 0.025, 0.42, M["gold"], seg=16)
    cylinder("椅子底盘", (cx, cy, 0), 0.22, 0.02, M["gold"], seg=32)
    sphere("椅子坐垫", (cx, cy, 0.46), 0.25, M["fur_white"], scale=(1, 1, 0.35))
    sphere("椅子靠背", (x0 + 0.02, cy, 0.72), 0.24, M["fur_white"], scale=(0.35, 1, 0.9))


def vanity(it, M):
    """梳妆台：靠南墙，朝北。两头是落地抽屉柜，中间放腿；墙上灯泡圆镜，两边各一块小搁板。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 0.75)
    w = 0.42
    drawers("梳妆台左柜", x0, y0, 0.0, x0 + w, y1, h - 0.04, "north", 3, M)
    drawers("梳妆台右柜", x1 - w, y0, 0.0, x1, y1, h - 0.04, "north", 3, M)
    soft_box("梳妆台面", x0 - 0.01, y0, h - 0.04, x1, y1 + 0.02, h, M["white"], round_=0.01, subd=0)
    K["box"]("梳妆台中间抽屉", x0 + w + 0.02, y1, h - 0.14, x1 - w - 0.02, y1 + 0.012, h - 0.05, M["white"], K["col"],
             bevel=0.003)
    cx = (x0 + x1) / 2
    zc = h + 0.6
    mirror = cylinder("圆镜", (0, 0, 0), 0.36, 0.01, M["mirror"], seg=64)
    mirror.rotation_euler = (math.pi / 2, 0, 0)
    mirror.location = (cx, y0 + 0.02, zc)
    torus("镜框", (cx, y0 + 0.025, zc), 0.38, 0.025, M["white"], rot=(math.pi / 2, 0, 0))
    for i in range(14):
        a = 2 * math.pi * i / 14
        sphere("镜前灯泡", (cx + 0.38 * math.cos(a), y0 + 0.05, zc + 0.38 * math.sin(a)), 0.022, M["bulb"], seg=12)
    # 镜子两边的小搁板 + 小东西
    for sx, xa in ((-1, x0 + 0.02), (1, x1 - 0.34)):
        K["box"]("小搁板", xa, y0, zc + 0.05, xa + 0.32, y0 + 0.16, zc + 0.075, M["white"], K["col"], bevel=0.003)
        K["box"]("搁板金托", xa + 0.03, y0, zc + 0.0, xa + 0.04, y0 + 0.14, zc + 0.05, M["gold"], K["col"])
        K["box"]("搁板金托", xa + 0.28, y0, zc + 0.0, xa + 0.29, y0 + 0.14, zc + 0.05, M["gold"], K["col"])
    cylinder("小花瓶", (x0 + 0.12, y0 + 0.08, zc + 0.075), 0.035, 0.12, M["pot"], seg=16)
    for k in range(3):
        sphere("小玫瑰", (x0 + 0.12 + 0.025 * math.cos(k * 2.1), y0 + 0.08 + 0.025 * math.sin(k * 2.1), zc + 0.22),
               0.025, M["rose"], seg=12)
    bunny((x1 - 0.18, y0 + 0.08, zc + 0.075), 0.45, M["fur_pink"], M, facing=math.pi)
    # 台面上：香水瓶、首饰盒
    cylinder("香水瓶", (x0 + 0.2, y0 + 0.15, h), 0.03, 0.1, M["book_a"], seg=16)
    cylinder("香水瓶2", (x0 + 0.28, y0 + 0.12, h), 0.025, 0.07, M["book_b"], seg=16)
    soft_box("首饰盒", x1 - 0.38, y0 + 0.08, h, x1 - 0.16, y0 + 0.22, h + 0.08, M["velvet"], round_=0.01, subd=0)
    # 粉色软凳
    sphere("梳妆凳", (cx, y1 + 0.32, 0.24), 0.22, M["velvet"], scale=(1, 1, 0.75))
    cylinder("梳妆凳脚", (cx, y1 + 0.32, 0), 0.12, 0.08, M["gold"], seg=24)


def loveseat(it, M):
    x0, y0, x1, y1 = it["rect"]                      # 靠西墙，面朝东
    soft_box("小沙发座", x0 + 0.08, y0 + 0.12, 0.12, x1, y1 - 0.12, 0.42, M["velvet"], round_=0.06)
    soft_box("小沙发靠背", x0, y0 + 0.05, 0.12, x0 + 0.22, y1 - 0.05, 0.85, M["velvet"], round_=0.08)
    for yy in (y0, y1 - 0.16):
        soft_box("小沙发扶手", x0, yy, 0.12, x1, yy + 0.16, 0.62, M["velvet"], round_=0.07)
    for i in range(2):
        a = y0 + 0.2 + i * (y1 - y0 - 0.4) / 2
        soft_box("坐垫", x0 + 0.2, a + 0.02, 0.4, x1 - 0.02, a + (y1 - y0 - 0.4) / 2 - 0.02, 0.5, M["velvet"],
                 round_=0.06)
    for dy in (y0 + 0.08, y1 - 0.12):
        for dx in (x0 + 0.06, x1 - 0.1):
            cylinder("沙发脚", (dx, dy, 0), 0.018, 0.12, M["gold"], seg=12)
    # 针织毯 + 心形抱枕（用两个球拼一个心）
    soft_box("针织毯", x0 + 0.2, y0 + 0.2, 0.5, x1 + 0.05, y0 + 0.62, 0.53, M["fur_white"], round_=0.02)
    h = soft.heart_cushion("沙发心形抱枕", 0.34, 0.1, K["col"], M["fur_pink"])
    h.rotation_euler = (math.radians(90), math.radians(-12), math.radians(-90 + 8))   # 竖着靠在靠背上，面朝东
    h.location = (x0 + 0.33, (y0 + y1) / 2 + 0.12, 0.66)


def shelf(it, M):
    """书架（高柜）：几层隔板，放书、玩偶、花。front = 开口朝哪边（east / north）。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 1.0)
    front = it.get("front", "north")
    t = 0.02
    col = K["col"]
    if front == "east":                                   # 背板在西（x0），开口朝东
        K["box"]("书架背板", x0, y0, 0, x0 + t, y1, h, M["white"], col)
        for yy in (y0, y1 - t):
            K["box"]("书架侧板", x0, yy, 0, x1, yy + t, h, M["white"], col, bevel=0.003)
        levels = [0.06, h * 0.27, h * 0.52, h * 0.77, h - t]
        for z in levels:
            K["box"]("书架隔板", x0, y0, z - t, x1, y1, z, M["white"], col, bevel=0.003)
        K["box"]("书架底座", x0, y0, 0, x1, y1, 0.06, M["white"], col)
        # 第一层：书；第二层：小熊；第三层：书 + 兔子；顶上：花和一只兔子
        def books(z, y_start, n):
            y = y_start
            for i in range(n):
                m = ("book_a", "book_b", "book_d", "book_c")[i % 4]
                w = 0.03 + 0.01 * (i % 3)
                K["box"]("书", x0 + 0.04, y, z, x1 - 0.05, y + w, z + 0.2 + 0.03 * (i % 2), M[m], col)
                y += w + 0.003
        books(levels[0], y0 + 0.04, 12)
        teddy(((x0 + x1) / 2 + 0.02, (y0 + y1) / 2, levels[1]), 0.85, M["fur_brown"], M, facing=math.pi / 2)
        books(levels[2], y0 + 0.04, 6)
        bunny(((x0 + x1) / 2 + 0.02, y1 - 0.2, levels[2]), 0.7, M["fur_white"], M, facing=math.pi / 2)
        bunny(((x0 + x1) / 2, y0 + 0.25, levels[3]), 0.65, M["fur_pink"], M, facing=math.pi / 2)
        cylinder("花瓶", ((x0 + x1) / 2, y1 - 0.2, levels[3]), 0.045, 0.15, M["pot"], seg=20)
        for k in range(5):
            a = k * 1.3
            sphere("玫瑰", ((x0 + x1) / 2 + 0.04 * math.cos(a), y1 - 0.2 + 0.04 * math.sin(a),
                           levels[3] + 0.2 + 0.02 * (k % 2)), 0.03, M["rose"], seg=12)
        cylinder("顶上小花盆", ((x0 + x1) / 2, (y0 + y1) / 2, h), 0.07, 0.1, M["pot"], seg=20)
        for k in range(7):
            a = k * 0.9
            sphere("垂下的叶子", ((x0 + x1) / 2 + 0.09 * math.cos(a), (y0 + y1) / 2 + 0.09 * math.sin(a),
                              h + 0.08 - 0.06 * (k % 3)), 0.045, M["leaf"], seg=10)
    else:
        soft_box("矮书架", x0, y0, 0, x1, y1, h, M["white"], round_=0.01, subd=0)
        bunny((x1 - 0.18, (y0 + y1) / 2 + 0.02, h), 0.55, M["fur_white"], M, facing=math.pi / 2)


def side_table(it, M):
    """小圆边几：金色细腿，上面蜡烛、玫瑰、两本书。"""
    cx, cy, r = it["circle"]
    h = it.get("h", 0.55)
    cylinder("边几面", (cx, cy, h - 0.025), r, 0.025, M["white"], seg=48)
    cylinder("边几底盘", (cx, cy, 0), r * 0.6, 0.015, M["gold"], seg=32)
    cylinder("边几杆", (cx, cy, 0.015), 0.018, h - 0.04, M["gold"], seg=16)
    for i, (dx, dy, hh) in enumerate(((-0.07, -0.05, 0.1), (-0.02, -0.09, 0.07))):
        cylinder("蜡烛", (cx + dx, cy + dy, h), 0.03, hh, M["sheet"], seg=16)
        sphere("烛光", (cx + dx, cy + dy, h + hh + 0.018), 0.01, M["fairy"], scale=(1, 1, 1.8), seg=10)
    cylinder("花瓶", (cx + 0.07, cy + 0.04, h), 0.035, 0.12, M["pot"], seg=16)
    for k in range(3):
        sphere("玫瑰", (cx + 0.07 + 0.025 * math.cos(k * 2.1), cy + 0.04 + 0.025 * math.sin(k * 2.1), h + 0.16), 0.026,
               M["rose"], seg=12)
    K["box"]("书", cx - 0.1, cy + 0.02, h, cx + 0.04, cy + 0.14, h + 0.025, M["book_a"], K["col"])
    K["box"]("书", cx - 0.09, cy + 0.03, h + 0.025, cx + 0.03, cy + 0.13, h + 0.045, M["book_d"], K["col"])


def rug(it, M):
    cx, cy, r = it["circle"]
    ob = cylinder("毛绒圆地毯", (cx, cy, 0.0), r, 0.025, M["rug"], seg=96)
    m = ob.modifiers.new("bevel", "BEVEL")
    m.width = 0.012
    m.segments = 3
    if K.get("soft", True):
        # 长毛：地毯上面再铺一层看不见的圆面，从它上面长 3 厘米的毛
        bm = bmesh.new()
        bmesh.ops.create_circle(bm, cap_ends=True, segments=96, radius=r - 0.01)
        bmesh.ops.translate(bm, vec=Vector((cx, cy, 0.026)), verts=bm.verts)
        top = _obj("地毯长毛", bm, M["rug"])
        top.visible_camera = True
        soft.fur(top, length=0.035, count=24000, children=8, radius=0.0005, clump=0.35, rough=0.006)
    # 地毯上一个心形抱枕（斜靠着躺在地毯上）
    h = soft.heart_cushion("地毯心形抱枕", 0.42, 0.12, K["col"], M["velvet_deep"])
    h.rotation_euler = (math.radians(18), 0, math.radians(15))
    h.location = (cx - 0.4, cy - 0.3, 0.1)


# ───────────────────────── 玩偶 ─────────────────────────

def teddy(c, s, fur, M, facing=0.0):
    """小熊：几个球拼起来。c = 屁股着地的位置，s = 大小倍数，facing = 朝向（弧度，0 = 朝 -y）。"""
    parts = []
    x, y, z = c
    parts.append(sphere("小熊身体", (0, 0, 0.13 * s), 0.12 * s, fur, scale=(1, 0.9, 1.1)))
    parts.append(sphere("小熊头", (0, -0.01 * s, 0.33 * s), 0.1 * s, fur))
    parts.append(sphere("小熊嘴", (0, -0.09 * s, 0.31 * s), 0.04 * s, M["fur_white"], scale=(1.1, 0.8, 0.8)))
    for sx in (-1, 1):
        parts.append(sphere("小熊耳朵", (sx * 0.075 * s, 0, 0.42 * s), 0.035 * s, fur, scale=(1, 0.6, 1)))
        parts.append(sphere("小熊手", (sx * 0.12 * s, -0.04 * s, 0.17 * s), 0.045 * s, fur, scale=(0.8, 0.8, 1.4)))
        parts.append(sphere("小熊脚", (sx * 0.07 * s, -0.1 * s, 0.04 * s), 0.05 * s, fur, scale=(0.9, 1.3, 0.8)))
        parts.append(sphere("小熊眼睛", (sx * 0.035 * s, -0.085 * s, 0.36 * s), 0.012 * s, M["eye"], seg=12))
    parts.append(sphere("小熊鼻子", (0, -0.125 * s, 0.32 * s), 0.014 * s, M["eye"], seg=12))
    _group(parts, (x, y, z), facing)


def bunny(c, s, fur, M, facing=0.0):
    parts = []
    x, y, z = c
    parts.append(sphere("兔子身体", (0, 0, 0.12 * s), 0.11 * s, fur, scale=(1, 0.9, 1.15)))
    parts.append(sphere("兔子头", (0, -0.01 * s, 0.3 * s), 0.09 * s, fur))
    for sx in (-1, 1):
        # 耳朵根部贴着头顶，往外歪一点
        parts.append(sphere("兔子耳朵", (sx * 0.045 * s, 0.0, 0.44 * s), 0.028 * s, fur, scale=(0.9, 0.5, 3.0),
                            tilt=(0.0, sx * 0.3)))
        parts.append(sphere("兔子手", (sx * 0.1 * s, -0.04 * s, 0.15 * s), 0.035 * s, fur, scale=(0.8, 0.8, 1.4)))
        parts.append(sphere("兔子脚", (sx * 0.06 * s, -0.09 * s, 0.03 * s), 0.045 * s, fur, scale=(0.9, 1.4, 0.7)))
        parts.append(sphere("兔子眼睛", (sx * 0.032 * s, -0.08 * s, 0.32 * s), 0.011 * s, M["eye"], seg=12))
    parts.append(sphere("兔子鼻子", (0, -0.098 * s, 0.29 * s), 0.01 * s, M["rose"], seg=12))
    _group(parts, (x, y, z), facing)


def _group(parts, loc, facing):
    """把玩偶的零件挂在一个空物体下面一起摆放；开了 soft 的话，同一种绒毛的零件融成一整块再长短绒毛。"""
    root = bpy.data.objects.new("玩偶", None)
    K["col"].objects.link(root)
    for p in parts:
        p.parent = root
    root.location = loc
    root.rotation_euler = (0, 0, facing)
    if not K.get("soft", True):
        return
    bpy.context.view_layer.update()
    by_mat = {}
    for p in parts:
        m = p.data.materials[0] if p.data.materials else None
        if m is not None and m.name in FUR_MATS:
            by_mat.setdefault(m.name, []).append(p)
    size = max(p.dimensions.z for p in parts)
    for name, ps in by_mat.items():
        if len(ps) < 2:
            continue
        body = soft.fuse("玩偶身体", ps, K["col"], ps[0].data.materials[0], voxel=max(0.002, size * 0.012))
        soft.fur(body, length=max(0.004, size * 0.05), count=2500, children=10, radius=0.00025, clump=0.1,
                 rough=0.002)


def curtains(rect, M):
    """落地窗两端的白纱帘（拉开状态，堆在两边）。"""
    x0, y0, x1, y1 = rect
    wx = x1 - 0.16
    for name, (a, b) in (("南", (y0 + 0.08, y0 + 0.55)), ("北", (y1 - 0.55, y1 - 0.08))):
        d = drape(f"白纱帘_{name}", a, b, K["CEIL"] - 0.04, 0.01, M["sheer_white"], folds=6, depth=0.06, flare=1.08)
        d.location.x = wx
    K["box"]("窗帘轨道", wx - 0.02, y0 + 0.06, K["CEIL"] - 0.04, wx + 0.02, y1 - 0.06, K["CEIL"] - 0.01,
             M["gold"], K["col"])


BUILDERS = {"bed": bed, "nightstand_l": nightstand, "nightstand_r": nightstand, "desk": desk,
            "desk_chair": fluffy_chair, "vanity": vanity, "loveseat": loveseat, "shelf": shelf, "rug_bed": rug,
            "side_table": side_table}


def build_bedroom(plan, col, kit):
    K.update(kit)
    K["col"] = col
    M = mats()
    room = next(r for r in plan["rooms"] if r["id"] == "bedroom")
    for it in plan["furniture"]["bedroom"]:
        fn = BUILDERS.get(it["id"])
        if fn:
            fn(it, M)
    bed_it = next(i for i in plan["furniture"]["bedroom"] if i["id"] == "bed")
    x0, y0, x1, y1 = bed_it["rect"]
    # 床上的玩偶：一只小熊、两只兔子；地毯边一只大兔子
    teddy(((x0 + x1) / 2 - 0.25, y1 - 0.85, 0.6), 1.25, M["fur_brown"], M, facing=0.0)
    bunny(((x0 + x1) / 2 + 0.28, y1 - 0.8, 0.6), 1.15, M["fur_white"], M, facing=0.15)
    bunny((x0 + 0.25, y1 - 0.85, 0.6), 0.9, M["fur_pink"], M, facing=-0.2)
    curtains(room["rect"], M)

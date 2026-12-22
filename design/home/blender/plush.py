"""玩偶第二版：照着用户挑的设计图（design/home/plush/*_concept.png）做的“真的可爱”的兔子和小熊。

可爱靠的是造型和比例，不是毛：
- 大头、矮胖的坐姿（兔子头宽约为身子宽的 1.28 倍），头稍微扁圆；
- 豆豆眼放得低、分得开（在头的中线以下），小鼻子，“ω”小嘴，两团腮红；
- 兔子：长长的垂耳贴着脸两边垂下来，两只小手在胸前合着，头上一个缎带蝴蝶结，脖子上一个小领结；
- 小熊：圆耳朵，脚底粉色肉垫，脖子上一条粉色针织围巾。

做法：先在“设计坐标”里搭（头宽 = 1，坐着的屁股在原点，脸朝 -y），身子、头、耳朵、手脚融成一整块再长短绒毛；
眼睛、鼻子、嘴、蝴蝶结、围巾是单独的零件。整只玩偶挂在一个空物体下面，按要的高度缩放、摆好、转向。
内耳、腮红、肉垫这些颜色不是贴上去的布片，而是绒毛材质里按“设计坐标”算出来的色块，所以绒毛本身也是那个颜色，
不会出现毛从布片底下扎出来的问题；玩偶多大、转到哪个方向都对得上。
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import furniture as F
import soft
import plush_colors

K = F.K
# 保存程序色块的原始参数，导出时转换为 glTF 顶点色；普通 Blender 渲染仍使用原节点。
_EXPORT_PALETTES = {}

# 坐着时（屁股到头顶）的设计高度：兔子 / 小熊。摆放时按 height / DESIGN_H 缩放
BUNNY_H = 1.43
BEAR_H = 1.43


# ───────────────────────── 小工具 ─────────────────────────

def _ellipsoid(name, c, r, mat, rot_y=0.0, seg=32, taper=0.0):
    """椭球（半径 r = (rx, ry, rz)）；rot_y = 绕 y 轴转多少（耳朵往外歪）；taper = 上头比下头窄多少（勺子形的垂耳）。"""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=1.0)
    for v in bm.verts:
        x, y, z = v.co
        k = 1.0 - taper * (z + 1) / 2 if taper else 1.0       # z 从 -1（下）到 1（上）
        v.co = Vector((x * r[0] * k, y * r[1], z * r[2]))
    if rot_y:
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(rot_y, 3, "Y"), verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(c), verts=bm.verts)
    return F._obj(name, bm, mat)


def _capsule(name, p0, p1, r, mat, seg=24):
    """两头圆的“香肠”（手臂）：从 p0 到 p1。"""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * r, v.co.y * r, v.co.z * (L / 2 + r * 0.6)))
    q = Vector((0, 0, 1)).rotation_difference(d.normalized())
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=q.to_matrix(), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(p0 + p1) / 2, verts=bm.verts)
    return F._obj(name, bm, mat)


def _face_y(head_c, head_r, x, z, out=0.0):
    """头（椭球）正面在 (x, z) 处的 y（脸朝 -y）；out = 再往外挪多少。"""
    cx, cy, cz = head_c
    a, c, b = head_r
    t = 1 - ((x - cx) / a) ** 2 - ((z - cz) / b) ** 2
    return cy - c * math.sqrt(max(0.0, t)) - out


def _curve(name, pts, mat, bevel):
    """一条细线（嘴巴）：经过 pts 的平滑曲线，有粗细。"""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts):
        p.co = (q[0], q[1], q[2], 1.0)
    sp.use_endpoint_u = True
    sp.order_u = 3
    ob = bpy.data.objects.new(name, cu)
    K["col"].objects.link(ob)
    cu.materials.append(mat)
    return ob


def _mouth(head_c, head_r, z, w, mat, s=1.0):
    """“ω”小嘴：两段小弧，在鼻子下面。w = 一段弧多宽。"""
    obs = []
    for side in (-1, 1):
        pts = []
        for i in range(7):
            t = i / 6
            x = side * w * t
            zz = z - 0.035 * s * math.sin(math.pi * t)
            pts.append((x, _face_y(head_c, head_r, x, zz, out=-0.004), zz))
        obs.append(_curve("小嘴", pts, mat, 0.008 * s))
    # 鼻子到嘴中间一小竖
    pts = [(0, _face_y(head_c, head_r, 0, z + 0.035 * s, out=-0.004), z + 0.035 * s),
           (0, _face_y(head_c, head_r, 0, z + 0.015 * s, out=-0.004), z + 0.015 * s),
           (0, _face_y(head_c, head_r, 0, z, out=-0.004), z)]
    obs.append(_curve("人中", pts, mat, 0.008 * s))
    return obs


# ───────────────────────── 材质 ─────────────────────────

def _mat_plush(name, base, blobs, bump=0.5, scale=220.0):
    """玩偶的绒毛材质：基础颜色 + 按设计坐标算出来的色块（内耳、腮红、肉垫）。
    blobs：[(颜色, 中心, 半径(rx, ry, rz), 绕 y 转的角度, 边缘软硬 0~1（越大越软）)]；中心按 |x| 算，左右对称。"""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = F._mat(name, base, rough=0.95, sheen=0.45, sheen_tint="#fff4f2")      # 光泽太白会把颜色冲淡
    _EXPORT_PALETTES[m.name] = plush_colors.prepare_palette(base, blobs)
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    bsdf = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(tc.outputs["Object"], sep.inputs[0])
    ab = N.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    L.new(sep.outputs["X"], ab.inputs[0])
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(ab.outputs[0], comb.inputs["X"])
    L.new(sep.outputs["Y"], comb.inputs["Y"])
    L.new(sep.outputs["Z"], comb.inputs["Z"])
    color = None
    rgb0 = N.new("ShaderNodeRGB")
    rgb0.outputs[0].default_value = K["hexcol"](base)
    color = rgb0.outputs[0]
    for col, c, r, rot, soft_ in blobs:
        sub = N.new("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        sub.inputs[1].default_value = c
        L.new(comb.outputs[0], sub.inputs[0])
        v = sub.outputs[0]
        if rot:
            vr = N.new("ShaderNodeVectorRotate")
            vr.rotation_type = "Y_AXIS"
            vr.inputs["Angle"].default_value = -rot
            L.new(v, vr.inputs["Vector"])
            v = vr.outputs[0]
        sc = N.new("ShaderNodeVectorMath")
        sc.operation = "MULTIPLY"
        sc.inputs[1].default_value = (1 / r[0], 1 / r[1], 1 / r[2])
        L.new(v, sc.inputs[0])
        ln = N.new("ShaderNodeVectorMath")
        ln.operation = "LENGTH"
        L.new(sc.outputs[0], ln.inputs[0])
        mr = N.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 1.0 - soft_
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = 1.0
        mr.inputs["To Max"].default_value = 0.0
        L.new(ln.outputs["Value"], mr.inputs["Value"])
        mix = N.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        # Mix（颜色模式）的接口有好几个同名的，按编号取：0 = 系数，6 = A 颜色，7 = B 颜色，输出 2 = 颜色结果
        L.new(mr.outputs["Result"], mix.inputs[0])
        L.new(color, mix.inputs[6])
        mix.inputs[7].default_value = K["hexcol"](col)
        color = mix.outputs[2]
    L.new(color, bsdf.inputs["Base Color"])
    n = N.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = 8
    bp = N.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    L.new(n.outputs["Fac"], bp.inputs["Height"])
    L.new(bp.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def _mats():
    m = F._mat
    return {
        "eye": m("玩偶豆豆眼", "#120c0e", rough=0.08, coat=1.0),
        "nose_pink": m("兔子鼻子（刺绣粉）", "#e58ea0", rough=0.7, sheen=0.5),
        "nose_brown": m("小熊鼻子（刺绣棕）", "#6b4030", rough=0.7, sheen=0.5),
        "mouth_rose": m("兔子小嘴（刺绣线）", "#9c4f62", rough=0.8),
        "mouth_brown": m("小熊小嘴（刺绣线）", "#5c3426", rough=0.8),
        "satin": m("缎带（灰粉）", "#c48a95", rough=0.28, sheen=0.4, coat=0.3),
        "pearl": m("珍珠", "#fbf6f0", rough=0.12, coat=1.0),
        "scarf": F._mat_knit("围巾（粉色针织）", "#e7a3b0"),
    }


# ───────────────────────── 兔子 ─────────────────────────

BUNNY_HEAD_C, BUNNY_HEAD_R = (0.0, 0.0, 1.0), (0.5, 0.44, 0.43)     # 半径：(x 宽, y 前后, z 高)


def _bunny_ears():
    """两只垂耳：(中心, 半径, 转角)。从头顶两侧贴着脸垂下来，下面比上面宽（勺子形），扁的一面朝前。"""
    out = []
    for sx in (-1, 1):
        top = Vector((sx * 0.42, -0.02, 1.3))
        bot = Vector((sx * 0.7, -0.06, 0.24))
        c = (top + bot) / 2
        d = top - bot
        rot = math.atan2(d.x, d.z)              # 绕 y 转多少，让耳朵的长轴对准 top-bot
        out.append((tuple(c), (0.215, 0.07, d.length / 2 + 0.05), rot))
    return out


def bunny(c, height, M=None, facing=0.0, color="pink", name="兔子"):
    """可爱垂耳兔。c = 屁股着地的位置，height = 坐着屁股到头顶多高（米），facing = 朝向（0 = 脸朝南 -y）。
    color：pink（樱花粉）/ white（奶白，内耳粉色）。"""
    s = height / BUNNY_H
    base, inner = {"pink": ("#eeaab8", "#f5ded4"), "white": ("#f8f2ec", "#f1b8c3")}.get(color, ("#eeaab8", "#f5ded4"))
    ears = _bunny_ears()
    hc, hr = BUNNY_HEAD_C, BUNNY_HEAD_R
    blobs = []
    for ec, er, rot in ears:
        if ec[0] > 0:
            # 内耳：耳朵正面（-y 那面）中间一长条，边缘比较清楚
            blobs.append((inner, (ec[0], ec[1] - er[1] * 0.8, ec[2] - 0.05), (er[0] * 0.7, er[1] * 0.9, er[2] * 0.8),
                          rot, 0.12))
    by = _face_y(hc, hr, 0.3, 0.88)
    blobs.append(("#e98a9e", (0.3, by, 0.88), (0.1, 0.08, 0.075), 0.0, 0.6))          # 腮红（边缘很软）
    fur = _mat_plush(f"{name}绒毛（{color}）", base, blobs)
    mm = _mats()
    parts = [
        _ellipsoid("兔子头", hc, hr, fur, seg=48),
        _ellipsoid("兔子身体", (0, 0.03, 0.36), (0.39, 0.32, 0.30), fur),
    ]
    for (ec, er, rot) in ears:
        parts.append(_ellipsoid("兔子耳朵", ec, er, fur, rot_y=rot, taper=0.3))
    for sx in (-1, 1):
        parts.append(_capsule("兔子手", (sx * 0.27, -0.04, 0.6), (sx * 0.08, -0.29, 0.43), 0.135, fur))
        parts.append(_ellipsoid("兔子脚", (sx * 0.25, -0.27, 0.18), (0.20, 0.23, 0.18), fur))
    details = []
    for sx in (-1, 1):
        x, z = sx * 0.21, 0.94
        details.append(_ellipsoid("豆豆眼", (x, _face_y(hc, hr, x, z, out=-0.004), z), (0.056, 0.034, 0.06), mm["eye"],
                                  seg=24))
    nz = 0.895
    details.append(_ellipsoid("兔子鼻子", (0, _face_y(hc, hr, 0, nz, out=-0.004), nz), (0.034, 0.014, 0.022),
                              mm["nose_pink"], seg=16))
    details += _mouth(hc, hr, nz - 0.035, 0.05, mm["mouth_rose"])
    details += _bow((-0.28, -0.12, 1.36), 0.28, mm, tilt=-0.55)                                # 头顶左边的蝴蝶结
    details += _bow((0.0, -0.25, 0.6), 0.11, mm, tilt=0.0, pearl=False)                        # 脖子上的小领结
    return _assemble(name, parts, details, fur, c, s, facing)


def _bow(c, size, mm, tilt=0.0, pearl=True):
    """缎带蝴蝶结：两个扁扁的环 + 中间一个结 + 两条飘带（中间一颗小珍珠）。"""
    cx, cy, cz = c
    obs = []
    for sx in (-1, 1):
        # 一个环 = 压扁的圆环（缎带的边）+ 里面一片薄薄的（环的内侧），看得出是“环”而不是一团
        e = F.torus("蝴蝶结环", (0, 0, 0), size * 0.25, size * 0.075, mm["satin"], rot=(math.pi / 2, 0, 0))
        e.scale = (1.3, 0.7, 0.85)
        e.rotation_euler = (0, -sx * 0.3, 0)
        e.location = (sx * size * 0.38, 0, size * 0.05)
        obs.append(e)
        f = _ellipsoid("蝴蝶结环内侧", (0, 0, 0), (size * 0.3, size * 0.03, size * 0.2), mm["satin"], seg=20)
        f.rotation_euler = (0, -sx * 0.3, 0)
        f.location = (sx * size * 0.38, size * 0.04, size * 0.05)
        obs.append(f)
        t = _ellipsoid("飘带", (0, 0, 0), (size * 0.12, size * 0.05, size * 0.38), mm["satin"], seg=16)
        t.rotation_euler = (0, -sx * 0.45, 0)
        t.location = (sx * size * 0.2, -size * 0.04, -size * 0.38)
        obs.append(t)
    obs.append(_ellipsoid("蝴蝶结的结", (0, -size * 0.05, 0), (size * 0.16, size * 0.14, size * 0.18), mm["satin"], seg=20))
    if pearl:
        obs.append(F.sphere("小珍珠", (0, -size * 0.2, 0.0), size * 0.06, mm["pearl"], seg=12))
    # 把这几个零件当成一组：绕 y 歪一点，挪到位置上
    R = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(tilt, 4, "Y")
    for ob in obs:
        ob.matrix_world = R @ ob.matrix_basis
    return obs


# ───────────────────────── 小熊 ─────────────────────────

BEAR_HEAD_C, BEAR_HEAD_R = (0.0, 0.0, 0.98), (0.5, 0.43, 0.45)


def bear(c, height, M=None, facing=0.0, color="cream", name="小熊"):
    """可爱小熊。c = 屁股着地的位置，height = 坐着屁股到头顶多高（米），facing = 朝向（0 = 脸朝南 -y）。"""
    s = height / BEAR_H
    base = {"cream": "#eed2a6", "brown": "#c99a72"}.get(color, "#eed2a6")
    pink = "#f0b3bd"
    hc, hr = BEAR_HEAD_C, BEAR_HEAD_R
    ear_c, ear_rot = (0.39, 0.03, 1.32), 0.5
    blobs = [
        (pink, (ear_c[0] - 0.01, ear_c[1] - 0.06, ear_c[2] - 0.02), (0.13, 0.05, 0.125), ear_rot, 0.2),   # 内耳
        ("#ee95a0", (0.31, _face_y(hc, hr, 0.31, 0.87), 0.87), (0.1, 0.08, 0.075), 0.0, 0.6),            # 腮红
        (pink, (0.24, -0.46, 0.14), (0.095, 0.06, 0.08), 0.0, 0.15),                                        # 脚底大肉垫
        (pink, (0.24, -0.45, 0.265), (0.03, 0.06, 0.03), 0.0, 0.2),                                         # 三个小肉垫
        (pink, (0.17, -0.445, 0.24), (0.028, 0.06, 0.027), 0.0, 0.2),
        (pink, (0.31, -0.445, 0.24), (0.028, 0.06, 0.027), 0.0, 0.2),
    ]
    fur = _mat_plush(f"{name}绒毛（{color}）", base, blobs)
    mm = _mats()
    parts = [
        _ellipsoid("小熊头", hc, hr, fur, seg=48),
        _ellipsoid("小熊身体", (0, 0.02, 0.37), (0.39, 0.32, 0.31), fur),
    ]
    for sx in (-1, 1):
        parts.append(_ellipsoid("小熊耳朵", (sx * ear_c[0], ear_c[1], ear_c[2]), (0.21, 0.08, 0.2), fur,
                                rot_y=sx * ear_rot))
        parts.append(_capsule("小熊手", (sx * 0.31, -0.015, 0.57), (sx * 0.40, -0.12, 0.35), 0.14, fur))
        # 双脚略向外展开，脚底朝前；肉垫坐标与前表面一起调整。
        parts.append(_ellipsoid("小熊脚", (sx * 0.24, -0.23, 0.19), (0.205, 0.23, 0.19), fur))
    details = []
    for sx in (-1, 1):
        x, z = sx * 0.22, 0.96
        details.append(_ellipsoid("豆豆眼", (x, _face_y(hc, hr, x, z, out=-0.004), z), (0.058, 0.033, 0.062), mm["eye"],
                                  seg=24))
    nz = 0.915
    details.append(_ellipsoid("小熊鼻子", (0, _face_y(hc, hr, 0, nz, out=-0.006), nz), (0.05, 0.02, 0.034),
                              mm["nose_brown"], seg=16))
    details += _mouth(hc, hr, nz - 0.04, 0.06, mm["mouth_brown"])
    details += _scarf(mm)
    return _assemble(name, parts, details, fur, c, s, facing)


def _scarf(mm):
    """粉色针织围巾：脖子上一圈 + 前面右边垂下来一截（下面一排流苏）。"""
    obs = []
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=48, radius1=0.33, radius2=0.31, depth=0.12)
    ring = F._obj("围巾", bm, mm["scarf"])
    so = ring.modifiers.new("厚度", "SOLIDIFY")
    so.thickness = 0.055
    so.offset = 1
    sd = ring.modifiers.new("圆润", "SUBSURF")
    sd.levels = sd.render_levels = 2
    ring.location = (0, 0.0, 0.62)
    ring.scale = (1.0, 0.92, 1.0)
    obs.append(ring)
    tail = F.soft_box("围巾垂下来", 0.07, -0.4, 0.3, 0.28, -0.32, 0.62, mm["scarf"], round_=0.025)
    obs.append(tail)
    for i in range(8):
        x = 0.09 + i * 0.024
        obs.append(F.cylinder("流苏", (x, -0.36, 0.22), 0.007, 0.085, mm["scarf"], seg=8))
    return obs


# ───────────────────────── 导出色块 ─────────────────────────

def prepare_export_colors():
    """将绒毛的程序色块采样到网格顶点，避免 glTF 导出时把整只玩偶平均成粉色。"""
    for ob in bpy.data.objects:
        if ob.type != 'MESH' or len(ob.data.materials) != 1:
            continue
        material = ob.data.materials[0]
        palette = _EXPORT_PALETTES.get(material.name) if material else None
        if not palette:
            continue
        mesh = ob.data
        colors = mesh.color_attributes.get('PlushColor') or mesh.color_attributes.new(
            name='PlushColor', type='FLOAT_COLOR', domain='POINT')
        for vertex in mesh.vertices:
            colors.data[vertex.index].color = plush_colors.sample_color(vertex.co, palette)
    for name in _EXPORT_PALETTES:
        material = bpy.data.materials.get(name)
        if not material:
            continue
        nodes, links = material.node_tree.nodes, material.node_tree.links
        base = nodes['Principled BSDF'].inputs['Base Color']
        for link in list(base.links):
            links.remove(link)
        attribute = nodes.new('ShaderNodeVertexColor')
        attribute.layer_name = 'PlushColor'
        links.new(attribute.outputs['Color'], base)


# ───────────────────────── 组装 ─────────────────────────

def _assemble(name, parts, details, fur, c, s, facing):
    """身子、头、耳朵、手脚融成一整块（开了 soft 时）再长短绒毛；所有零件挂在一个空物体下面，缩放、摆放、转向。"""
    root = bpy.data.objects.new(name, None)
    K["col"].objects.link(root)
    if K.get("soft", True):
        bpy.context.view_layer.update()
        body = soft.fuse(f"{name}身体", parts, K["col"], fur, voxel=0.012, smooth=4)
        # 毛很短（玩偶用的是短绒）：设计坐标里 0.65%（头宽 30 厘米的玩偶 ≈ 2 毫米）
        # 毛的根数：近景小棚（K["plush_fur"] = 1）用得多；房间里远看不出差别，用少一点，不然内存装不下（整屋 7 只）
        dens = K.get("plush_fur", 0.3)
        soft.fur(body, length=0.0065, count=int(9000 * dens), children=12 if dens >= 1 else 8, radius=0.0007,
                 clump=0.1, rough=0.002)
        parts = [body]
    for ob in parts + details:
        ob.parent = root
    root.scale = (s, s, s)
    root.rotation_euler = (0, 0, facing)
    root.location = c
    return root

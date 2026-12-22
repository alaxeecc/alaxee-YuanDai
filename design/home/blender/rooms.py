"""卧室以外的房间：客厅、开放式厨房、景观浴室、玄关、衣帽间（脚本做的第一版）。

和 furniture.py 一样：每件家具按 floorplan.yaml 里的占地（rect / circle）摆，改户型时跟着动。
形状、材质、小摆件都尽量简单，先把整套房子的布局、比例、光线定下来，细节以后一起打磨。

build_room(rid, plan, col, kit) 返回这个房间家具自带的小灯 [(名字, x, y, z, 瓦数)]，由 build_home 放灯。
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import bath_geometry
import furniture as F
import kitchen_geometry
import soft
import wardrobe_geometry

K = F.K                 # 和 furniture.py 共用：box、plane、hexcol、CEIL、col、soft …
LAMPS: list = []


def box(name, x0, y0, z0, x1, y1, z1, mat, bevel=0.0):
    return K["box"](name, x0, y0, z0, x1, y1, z1, mat, K["col"], bevel=bevel)


def lamp(name, x, y, z, w):
    LAMPS.append((name, x, y, z, w))


# ───────────────────────── 材质 ─────────────────────────

def mats():
    M = F.mats()
    m, fl, tile = F._mat, F._mat_fluffy, K["mat_tile"]
    M.update({
        "cab_pink": m("橱柜（豆沙粉）", "#e9bcc0", rough=0.38, coat=0.25),
        "toe_kick": m("橱柜踢脚（暖灰）", "#bbaaa3", rough=0.7),
        "cab_cream": m("吊柜（奶油白）", "#f2e2d2", rough=0.38, coat=0.25),
        "counter": m("台面（白色石英石）", "#f8f4f0", rough=0.15, coat=0.4),
        "steel": m("不锈钢", "#cfc9c4", rough=0.22, metal=1.0),
        "cooktop": m("电磁炉面板（黑玻璃）", "#141215", rough=0.05, coat=1.0),
        "fridge": m("复古冰箱（樱花粉）", "#f2bcc6", rough=0.22, coat=0.7),
        "sofa": fl("沙发（羊羔绒奶粉）", "#f1cbd0", bump=0.35, scale=110),
        "porcelain": m("陶瓷（白）", "#fbfaf8", rough=0.06, coat=0.7),
        "towel": fl("毛巾（粉）", "#f4c3ce", bump=0.3, scale=140),
        "towel_white": fl("毛巾（白）", "#faf5f1", bump=0.3, scale=140),
        "wood": m("浅木色", "#d8b48e", rough=0.5),
        "tv": m("电视屏幕（黑）", "#0e0d11", rough=0.06, coat=1.0),
        "art_peach": m("画（蜜桃）", "#f4b9a3", rough=0.8),
        "art_rose": m("画（玫瑰）", "#e59aac", rough=0.8),
        "art_cream": m("画（奶油）", "#f7ead9", rough=0.8),
        "art_sage": m("画（灰绿）", "#c4d4bf", rough=0.8),
        "cloth_a": m("衣服（樱花粉）", "#f2b8c6", rough=0.85, sheen=0.6),
        "cloth_b": m("衣服（奶白）", "#f6efe6", rough=0.85, sheen=0.6),
        "cloth_c": m("衣服（浅紫）", "#d9c6e6", rough=0.85, sheen=0.6),
        "cloth_d": m("衣服（燕麦）", "#e3d2bd", rough=0.85, sheen=0.6),
        "cloth_e": m("衣服（天蓝）", "#c9dcef", rough=0.85, sheen=0.6),
        "coat": fl("大衣（奶粉）", "#efc6cc", bump=0.2, scale=90),
        "rug_pink": fl("小地毯（粉）", "#f3c9d2", bump=0.25, scale=100),
        "wall_tile": tile("浴室墙砖（樱花粉）", "#f5dada", "#e8cfcf", scale=(6.25, 12.5, 1.0), offset=0.5, coord="UV",
                          rough=0.12),
        "tray_floor": tile("淋浴地砖", "#ece2da", "#cdbdb2", scale=(10.0, 10.0, 1.0)),
        "water": _mat_water(),
        "foam": fl("泡泡", "#ffffff", bump=0.3, scale=60),
        "fruit_a": m("苹果（红）", "#d9505a", rough=0.35, coat=0.4),
        "fruit_b": m("橙子", "#f0a040", rough=0.5),
        "bread": m("面包", "#d9a565", rough=0.7),
    })
    return M


def _mat_water():
    m = bpy.data.materials.get("洗澡水")
    if m:
        return m
    m = bpy.data.materials.new("洗澡水")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    # 牛奶浴：乳白带一点粉，表面很亮（透明的水在白缸里渲染出来发灰）
    b.inputs["Base Color"].default_value = K["hexcol"]("#f7e3e6")
    b.inputs["Roughness"].default_value = 0.05
    b.inputs["Subsurface Weight"].default_value = 0.3
    b.inputs["Coat Weight"].default_value = 1.0
    return m


def _mat_clear_glass():
    """淋浴间玻璃：几乎全透，只有一点点反光（斜着看也不会发黑）。"""
    m = bpy.data.materials.get("淋浴玻璃")
    if m:
        return m
    m = bpy.data.materials.new("淋浴玻璃")
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    N.remove(N["Principled BSDF"])
    tr = N.new("ShaderNodeBsdfTransparent")
    gl = N.new("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = 0.03
    mix = N.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.06
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(gl.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], N["Material Output"].inputs["Surface"])
    return m


# ───────────────────────── 小工具 ─────────────────────────

def fit(rect, plan):
    """yaml 里的占地有时压到了墙里（画户型时按墙中心线量的）：推到墙面以内。"""
    x0, y0, x1, y1 = rect
    W, H = plan["outline"]
    for a0, b0, a1, b1 in plan["walls"]:
        outer = (a0 == a1 == 0) or (b0 == b1 and b0 in (0, H))
        t = (K["OUTER_T"] if outer else K["WALL_T"]) / 2
        if b0 == b1 and min(a0, a1) < x1 and max(a0, a1) > x0 and y0 < b0 + t and y1 > b0 - t:
            if (y0 + y1) / 2 > b0:
                y0 = b0 + t
            else:
                y1 = b0 - t
        if a0 == a1 and min(b0, b1) < y1 and max(b0, b1) > y0 and x0 < a0 + t and x1 > a0 - t:
            if (x0 + x1) / 2 > a0:
                x0 = a0 + t
            else:
                x1 = a0 - t
    if x1 > W - 0.12:                       # 别顶到落地窗框
        x0, x1 = x0 - (x1 - (W - 0.12)), W - 0.12
    return x0, y0, x1, y1


def tile_wall(name, a, b, at, z0, z1, horiz, inward, mat):
    """贴在墙面上的一片瓷砖（UV 按米算，砖缝不会变形）。horiz：沿 x 的墙（at = 墙面的 y），否则沿 y（at = x）。"""
    off = at + inward * 0.006
    if horiz:
        corners = [(a, off, z0), (b, off, z0), (b, off, z1), (a, off, z1)]
    else:
        corners = [(off, a, z0), (off, b, z0), (off, b, z1), (off, a, z1)]
    uv = [(0, z0), (b - a, z0), (b - a, z1), (0, z1)]
    return K["plane"](name, corners, mat, K["col"], uv=uv)


def plant(c, h, M, leaves=11, spread=0.35, pot_r=0.17, z0=0.0):
    """大盆栽：粉色花盆 + 几根茎 + 一片片大叶子（压扁的椭球）。z0 = 花盆放在多高（放在柜子上时）。"""
    cx, cy = c
    F.cylinder("花盆", (cx, cy, z0), pot_r, pot_r * 1.9, M["pot"], seg=32, r_top=pot_r * 1.12)
    F.cylinder("盆土", (cx, cy, z0 + pot_r * 1.75), pot_r * 1.05, 0.02, M["bread"], seg=32)
    for k in range(leaves):
        a = k * 2.399                                   # 黄金角，叶子不重叠
        t = (k + 1) / leaves
        r = spread * (0.35 + 0.65 * math.sqrt(t))
        z = z0 + pot_r * 1.9 + (h - pot_r * 1.9) * (0.3 + 0.7 * (1 - t) ** 0.7)
        lx, ly = cx + r * math.cos(a), cy + r * math.sin(a)
        stem = F.cylinder("茎", (0, 0, 0), 0.008, 1.0, M["leaf"], seg=8)
        d = Vector((lx - cx, ly - cy, z - z0 - pot_r * 1.8))
        stem.scale = (1, 1, d.length)
        stem.location = (cx, cy, z0 + pot_r * 1.8)
        stem.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        F.sphere("大叶子", (lx, ly, z), 0.16, M["leaf"], scale=(1.0, 0.62, 0.12), seg=16,
                 tilt=(0.5 * math.sin(a), 0.4))


def frame_art(name, x, y, z, w, h, facing, colors, M):
    """墙上的装饰画：金色细框 + 几块柔和的色块。facing：画面朝哪（north / south / east / west）。"""
    d = 0.025
    if facing in ("north", "south"):
        s = 1 if facing == "north" else -1
        box(f"{name}_框", x - w / 2, y, z - h / 2, x + w / 2, y + s * d, z + h / 2, M["gold"])
        box(f"{name}_底", x - w / 2 + 0.03, y + s * d, z - h / 2 + 0.03, x + w / 2 - 0.03, y + s * (d + 0.003),
            z + h / 2 - 0.03, M[colors[0]])
        for i, cname in enumerate(colors[1:]):
            r = (0.32 - 0.07 * i) * min(w, h)
            ob = F.cylinder(f"{name}_色块", (0, 0, 0), r, 0.003, M[cname], seg=48)
            ob.rotation_euler = (math.pi / 2, 0, 0)
            ob.location = (x + (0.12 - 0.2 * i) * w, y + s * (d + 0.006 + 0.002 * i), z + (0.1 - 0.15 * i) * h)
    else:
        s = 1 if facing == "east" else -1
        box(f"{name}_框", x, y - w / 2, z - h / 2, x + s * d, y + w / 2, z + h / 2, M["gold"])
        box(f"{name}_底", x + s * d, y - w / 2 + 0.03, z - h / 2 + 0.03, x + s * (d + 0.003), y + w / 2 - 0.03,
            z + h / 2 - 0.03, M[colors[0]])


def round_mirror(name, c, r, facing, M, frame="gold"):
    """圆镜：镜面 + 金框。facing = 镜面朝向。"""
    x, y, z = c
    rot = {"north": (math.pi / 2, 0, 0), "south": (math.pi / 2, 0, 0),
           "east": (0, math.pi / 2, 0), "west": (0, math.pi / 2, 0)}[facing]
    m = F.cylinder(name, (0, 0, -0.005), r, 0.01, M["mirror"], seg=64)
    m.rotation_euler = rot
    m.location = (x, y, z)
    F.torus(f"{name}_框", (x, y, z), r + 0.015, 0.018, M[frame],
            rot=(math.pi / 2, 0, 0) if facing in ("north", "south") else (0, math.pi / 2, 0))


def stool(c, h, M, seat="velvet"):
    """高脚凳：圆坐垫 + 四根金色细腿 + 一圈踏脚。"""
    cx, cy = c
    F.sphere("凳子坐垫", (cx, cy, h), 0.19, M[seat], scale=(1, 1, 0.3))
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        leg = F.cylinder("凳子腿", (0, 0, 0), 0.011, h, M["gold"], seg=10)
        leg.location = (cx + 0.15 * math.cos(a), cy + 0.15 * math.sin(a), 0)
        leg.rotation_euler = (0.06 * math.sin(a), -0.06 * math.cos(a), 0)
    F.torus("凳子踏脚", (cx, cy, h * 0.35), 0.155, 0.008, M["gold"])


# ───────────────────────── 客厅 ─────────────────────────

def _facing(it, build):
    """家具按“面朝东”写的（靠背在西）。front 是别的方向时：在同样的中心按朝东搭好，再整组转过去。"""
    rot = {"east": 0, "north": 90, "west": 180, "south": -90}[it.get("front", "east")]
    if rot == 0:
        return build(it)
    x0, y0, x1, y1 = it["rect"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, d = (x1 - x0, y1 - y0) if rot in (90, -90) else (y1 - y0, x1 - x0)   # w = 沿靠背的长度，d = 进深
    local = dict(it, rect=[cx - d / 2, cy - w / 2, cx + d / 2, cy + w / 2])
    before = set(K["col"].objects)
    build(local)
    R = Matrix.Translation((cx, cy, 0)) @ Matrix.Rotation(math.radians(rot), 4, "Z") @ Matrix.Translation((-cx, -cy, 0))
    for ob in K["col"].objects:
        if ob not in before and ob.parent is None:
            ob.matrix_world = R @ ob.matrix_world


def sofa(it, M):
    """粉色圆润沙发（羊羔绒）。front = 坐着面朝哪边（默认东 = 看江；现在靠北墙面朝南边的电视）。"""
    _facing(it, lambda it_: _sofa_east(it_, M))


def _sofa_east(it, M):
    x0, y0, x1, y1 = it["rect"]
    sb = F.soft_box
    sb("沙发底座", x0 + 0.04, y0 + 0.04, 0.06, x1, y1 - 0.04, 0.4, M["sofa"], round_=0.12)
    sb("沙发靠背", x0, y0 + 0.06, 0.3, x0 + 0.3, y1 - 0.06, 0.86, M["sofa"], round_=0.14)
    for yy in (y0, y1 - 0.26):
        sb("沙发扶手", x0, yy, 0.25, x1 - 0.02, yy + 0.26, 0.64, M["sofa"], round_=0.12)
    n = 2
    L = (y1 - y0 - 0.52) / n
    for i in range(n):
        a = y0 + 0.26 + i * L
        sb("沙发坐垫", x0 + 0.26, a + 0.01, 0.38, x1 - 0.01, a + L - 0.01, 0.55, M["sofa"], round_=0.1)
        sb("沙发靠垫", x0 + 0.16, a + 0.04, 0.52, x0 + 0.38, a + L - 0.04, 0.95, M["sofa"], round_=0.1)
    for dx in (x0 + 0.1, x1 - 0.1):
        for dy in (y0 + 0.12, y1 - 0.12):
            F.cylinder("沙发脚", (dx, dy, 0), 0.03, 0.06, M["gold"], seg=16)
    # 抱枕：心形（玫瑰粉）、圆的（奶白绒毛）、方的（针织）
    h = soft.heart_cushion("沙发心形抱枕", 0.36, 0.11, K["col"], M["velvet_deep"])
    h.rotation_euler = (math.radians(90), math.radians(-10), math.radians(-90 + 10))
    h.location = (x0 + 0.47, y0 + 0.62, 0.78)
    F.sphere("圆抱枕", (x0 + 0.48, y1 - 0.6, 0.72), 0.17, M["fur_white"], scale=(0.55, 1, 1))
    F.soft_box("针织抱枕", x0 + 0.4, (y0 + y1) / 2 - 0.2, 0.55, x0 + 0.52, (y0 + y1) / 2 + 0.2, 0.93, M["knit"],
               round_=0.06)
    # 搭在扶手上的针织毯
    F.soft_box("针织毯", x0 + 0.3, y1 - 0.3, 0.6, x1 + 0.03, y1 - 0.02, 0.66, M["knit"], round_=0.03)
    F.soft_box("针织毯垂下", x1 - 0.02, y1 - 0.3, 0.22, x1 + 0.04, y1 - 0.04, 0.66, M["knit"], round_=0.02)


def rug_rect(it, M, hair=True):
    x0, y0, x1, y1 = it["rect"]
    F.soft_box("长毛地毯", x0, y0, 0, x1, y1, 0.022, M["rug"], round_=0.01, subd=0)
    if hair and K.get("soft", True):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=0.5)
        bmesh.ops.transform(bm, matrix=Matrix.Diagonal((x1 - x0 - 0.02, y1 - y0 - 0.02, 1, 1)), verts=bm.verts)
        bmesh.ops.translate(bm, vec=Vector(((x0 + x1) / 2, (y0 + y1) / 2, 0.023)), verts=bm.verts)
        top = F._obj("客厅地毯长毛", bm, M["rug"])
        area = (x1 - x0) * (y1 - y0)
        soft.fur(top, length=0.035, count=int(9000 * area), children=8, radius=0.0005, clump=0.35, rough=0.006)


def coffee_table(it, M):
    """圆茶几：白色台面 + 金色喇叭底座；上面一个托盘（茶壶、两个杯子）、一瓶花、两本书、蜡烛。"""
    cx, cy, r = it["circle"]
    h = 0.4
    F.cylinder("茶几面", (cx, cy, h - 0.035), r, 0.035, M["porcelain"], seg=64)
    F.torus("茶几金边", (cx, cy, h - 0.018), r, 0.008, M["gold"])
    F.cylinder("茶几底座", (cx, cy, 0), r * 0.42, h - 0.035, M["gold"], seg=48, r_top=r * 0.18)
    tx, ty = cx - 0.1, cy - 0.08
    F.cylinder("托盘", (tx, ty, h), 0.18, 0.012, M["gold"], seg=48)
    F.sphere("茶壶", (tx, ty + 0.04, h + 0.07), 0.065, M["pot"], scale=(1, 1, 0.85))
    F.cylinder("茶壶嘴", (tx + 0.07, ty + 0.04, h + 0.05), 0.01, 0.06, M["pot"], seg=10)
    for dx, dy in ((-0.09, -0.07), (0.07, -0.09)):
        F.cylinder("茶杯", (tx + dx, ty + dy, h + 0.012), 0.03, 0.05, M["porcelain"], seg=20, r_top=0.035)
    F.cylinder("花瓶", (cx + 0.18, cy + 0.12, h), 0.045, 0.16, M["porcelain"], seg=24)
    for k in range(6):
        a = k * 1.05
        F.sphere("花", (cx + 0.18 + 0.05 * math.cos(a), cy + 0.12 + 0.05 * math.sin(a), h + 0.2 + 0.02 * (k % 2)),
                 0.032, M["rose"] if k % 2 else M["fur_pink"], seg=12)
    box("书", cx - 0.05, cy + 0.12, h, cx + 0.14, cy + 0.27, h + 0.025, M["book_c"])
    box("书", cx - 0.04, cy + 0.13, h + 0.025, cx + 0.12, cy + 0.26, h + 0.045, M["book_a"])
    F.cylinder("蜡烛", (cx + 0.22, cy - 0.15, h), 0.035, 0.07, M["sheet"], seg=16)
    F.sphere("烛光", (cx + 0.22, cy - 0.15, h + 0.09), 0.01, M["fairy"], scale=(1, 1, 1.8), seg=10)


def pouf(it, M):
    cx, cy, r = it["circle"]
    F.sphere("针织软凳", (cx, cy, 0.2), r, M["knit"], scale=(1, 1, 0.68))


def tv(it, M):
    """电视柜：白色矮柜（三扇门、金色细腿）+ 小电视 + 小摆件；上面墙上两幅小画。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 0.5)
    F.soft_box("电视柜", x0, y0, 0.12, x1, y1, h, M["white"], round_=0.01, subd=0)
    n = 3
    w = (x1 - x0) / n
    for i in range(n):
        a = x0 + i * w
        box("电视柜门", a + 0.012, y1, 0.15, a + w - 0.012, y1 + 0.012, h - 0.03, M["white"], bevel=0.003)
        box("电视柜把手", a + w / 2 - 0.05, y1 + 0.012, h - 0.09, a + w / 2 + 0.05, y1 + 0.025, h - 0.08, M["gold"])
    for dx in (x0 + 0.06, x1 - 0.06):
        for dy in (y0 + 0.06, y1 - 0.06):
            F.cylinder("柜脚", (dx, dy, 0), 0.015, 0.12, M["gold"], seg=12)
    cx = (x0 + x1) / 2
    box("电视底座", cx - 0.12, y0 + 0.12, h, cx + 0.12, y0 + 0.28, h + 0.015, M["black"])
    box("电视", cx - 0.49, y0 + 0.17, h + 0.06, cx + 0.49, y0 + 0.2, h + 0.62, M["black"], bevel=0.004)
    box("电视屏幕", cx - 0.475, y0 + 0.2, h + 0.075, cx + 0.475, y0 + 0.202, h + 0.605, M["tv"])
    plant((x0 + 0.18, y0 + 0.25), 0.45, M, leaves=7, spread=0.13, pot_r=0.06, z0=h)
    box("相框", x1 - 0.32, y0 + 0.2, h, x1 - 0.18, y0 + 0.215, h + 0.18, M["gold"])
    box("相片", x1 - 0.31, y0 + 0.215, h + 0.01, x1 - 0.19, y0 + 0.217, h + 0.17, M["art_peach"])
    F.cylinder("香薰蜡烛", (x1 - 0.1, y0 + 0.3, h), 0.04, 0.08, M["pot"], seg=20)
    wall = y0 - 0.03
    frame_art("电视上方小画", cx - 0.32, wall, 1.75, 0.36, 0.46, "north", ("art_cream", "art_rose", "art_peach"), M)
    frame_art("电视上方小画", cx + 0.32, wall, 1.75, 0.36, 0.46, "north", ("art_cream", "art_sage", "art_rose"), M)


def floor_lamp(it, M):
    cx, cy, r = it["circle"]
    F.cylinder("落地灯底座", (cx, cy, 0), 0.15, 0.025, M["gold"], seg=32)
    F.cylinder("落地灯杆", (cx, cy, 0.025), 0.012, 1.35, M["gold"], seg=12)
    F.cylinder("落地灯罩", (cx, cy, 1.28), 0.23, 0.32, M["shade"], r_top=0.16, cap=False, seg=48)
    F.sphere("落地灯泡", (cx, cy, 1.42), 0.035, M["bulb"], seg=12)
    lamp("落地灯", cx, cy, 1.42, 28)


def big_bunny(it, M):
    cx, cy, r = it["circle"]
    F.bunny((cx, cy, 0), 1.75, M["fur_white"], M, facing=math.radians(45))   # 0 = 朝南；45° = 朝东南（看着客厅）


def big_plant(it, M):
    cx, cy, r = it["circle"]
    plant((cx, cy), it.get("h", 1.5), M, leaves=13, spread=r + 0.12, pot_r=0.17)


def living_extras(room, M):
    x0, y0, x1, y1 = room["rect"]
    F.curtains(room["rect"], M)
    # 北墙一幅大画（挂在沙发正上方）
    frame_art("客厅大画", 5.6, y1 - 0.06, 1.65, 0.9, 0.6, "south", ("art_cream", "art_peach", "art_rose", "art_sage"),
              M)


# ───────────────────────── 厨房 ─────────────────────────

def _cab_fronts(name, x0, y0, x1, y1, z0, z1, front, width, M, mat):
    """一排柜门：每扇约 width 宽，中间细缝，金色细长把手。front = 柜门朝哪边。"""
    along = (y0, y1) if front in ("east", "west") else (x0, x1)
    n = max(1, round((along[1] - along[0]) / width))
    w = (along[1] - along[0]) / n
    for i in range(n):
        a, b = along[0] + i * w + 0.004, along[0] + (i + 1) * w - 0.004
        hz = z1 - 0.08 if z0 < 1.0 else z0 + 0.08           # 地柜把手在上，吊柜把手在下
        if front == "east":
            box(f"{name}门", x1, a, z0, x1 + 0.018, b, z1, mat, bevel=0.003)
            hx = b - 0.04 if i % 2 == 0 else a + 0.04
            box(f"{name}把手", x1 + 0.018, hx - 0.006, hz - 0.08, x1 + 0.03, hx + 0.006, hz + 0.08, M["gold"])
        elif front == "west":
            box(f"{name}门", x0 - 0.018, a, z0, x0, b, z1, mat, bevel=0.003)
            hx = b - 0.04 if i % 2 == 0 else a + 0.04
            box(f"{name}把手", x0 - 0.03, hx - 0.006, hz - 0.08, x0 - 0.018, hx + 0.006, hz + 0.08, M["gold"])
        elif front == "south":
            box(f"{name}门", a, y0 - 0.018, z0, b, y0, z1, mat, bevel=0.003)
            hx = b - 0.04 if i % 2 == 0 else a + 0.04
            box(f"{name}把手", hx - 0.006, y0 - 0.03, hz - 0.08, hx + 0.006, y0 - 0.018, hz + 0.08, M["gold"])


def counter_w(it, M):
    """西墙一排地柜（灶台在这一排）+ 吊柜 + 烟机。柜门朝东。"""
    x0, y0, x1, y1 = it["rect"]
    y1 = min(y1, 10.88 - 0.6)                                 # 和北边那排在拐角接上，不重叠
    top = it.get("h", 0.9)
    base_end = y1 + .09  # 与北侧柜体前缘接齐，避免转角露出地面。
    box("地柜踢脚", x0, y0, 0, x1 - 0.06, base_end, 0.1, M["toe_kick"])
    box("地柜", x0, y0, 0.1, x1 - 0.02, base_end, top - 0.04, M["cab_pink"])
    _cab_fronts("地柜", x0, y0, x1 - 0.02, base_end, 0.12, top - 0.06, "east", 0.5, M, M["cab_pink"])
    # 和北侧台面在 x1 处相接，不让两块同高平面重叠产生闪烁。
    box("台面", x0, y0, top - 0.04, x1, y1 + 0.6, top, M["counter"])
    # 电磁炉 + 锅
    sy = (y0 + y1) / 2 + 0.3
    box("电磁炉", x0 + 0.06, sy - 0.3, top, x0 + 0.56, sy + 0.3, top + 0.006, M["cooktop"], bevel=0.002)
    F.cylinder("小汤锅", (x0 + 0.3, sy - 0.13, top + 0.006), 0.1, 0.11, M["pot"], seg=32)
    F.cylinder("锅盖", (x0 + 0.3, sy - 0.13, top + 0.116), 0.105, 0.01, M["porcelain"], seg=32)
    F.cylinder("平底锅", (x0 + 0.3, sy + 0.15, top + 0.006), 0.12, 0.04, M["black"], seg=32)
    box("锅柄", x0 + 0.42, sy + 0.14, top + 0.03, x0 + 0.62, sy + 0.16, top + 0.045, M["wood"])
    # 烟机：奶白的烟囱式
    box("烟机罩", x0, sy - 0.38, 1.55, x0 + 0.5, sy + 0.38, 1.7, M["cab_cream"], bevel=0.01)
    box("烟机烟囱", x0, sy - 0.16, 1.7, x0 + 0.3, sy + 0.16, K["CEIL"], M["cab_cream"])
    # 吊柜（灶台两边）
    for a, b in ((y0, sy - 0.42), (sy + 0.42, y1 + 0.6)):
        if b - a > 0.3:
            box("吊柜", x0, a, 1.45, x0 + 0.34, b, 2.25, M["cab_cream"])
            _cab_fronts("吊柜", x0, a, x0 + 0.34, b, 1.46, 2.24, "east", 0.45, M, M["cab_cream"])
            lamp("柜下灯", x0 + 0.25, (a + b) / 2, 1.4, 6)
    # 台面上的小东西：粉色电水壶、面包机、砧板、调料罐
    F.cylinder("电水壶", (x0 + 0.25, y0 + 0.35, top), 0.08, 0.2, M["fridge"], seg=24, r_top=0.065)
    F.cylinder("水壶盖", (x0 + 0.25, y0 + 0.35, top + 0.2), 0.04, 0.03, M["porcelain"], seg=16)
    F.soft_box("面包机", x0 + 0.1, y0 + 0.65, top, x0 + 0.36, y0 + 0.95, top + 0.18, M["cab_cream"], round_=0.04)
    box("砧板", x0 + 0.08, y1 - 0.75, top, x0 + 0.45, y1 - 0.45, top + 0.02, M["wood"], bevel=0.004)
    F.sphere("砧板上的面包", (x0 + 0.27, y1 - 0.6, top + 0.06), 0.06, M["bread"], scale=(1.6, 0.9, 0.7))
    for k in range(3):
        F.cylinder("调料罐", (x0 + 0.1, y1 - 0.25 + k * 0.08, top), 0.03, 0.11, M["porcelain"], seg=16)
        F.cylinder("调料罐盖", (x0 + 0.1, y1 - 0.25 + k * 0.08, top + 0.11), 0.031, 0.015, M["wood"], seg=16)


def _rect_ring_boxes(name, outer, opening, z0, z1, mat):
    for x0, y0, x1, y1 in kitchen_geometry.rect_ring(outer, opening):
        box(name, x0, y0, z0, x1, y1, z1, mat)


def _sink_basin(opening, top, M):
    """开口、斜壁和底部：台面和柜体均已为水槽留出空间。"""
    x0, y0, x1, y1 = opening
    rim = .03
    _rect_ring_boxes('水槽边缘', (x0 - rim, y0 - rim, x1 + rim, y1 + rim), opening,
                     top - .002, top + .003, M['steel'])
    inset, bottom = .035, top - .12
    high = [(x0, y0, top), (x1, y0, top), (x1, y1, top), (x0, y1, top)]
    low = [(x0 + inset, y0 + inset, bottom), (x1 - inset, y0 + inset, bottom),
           (x1 - inset, y1 - inset, bottom), (x0 + inset, y1 - inset, bottom)]
    bm = bmesh.new()
    a, b = [bm.verts.new(p) for p in high], [bm.verts.new(p) for p in low]
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(tuple(reversed(b)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    F._obj('水槽内壁', bm, M['steel'])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    F.cylinder('水槽排水口', (cx, cy, bottom + .001), .025, .003, M['black'], seg=24)
    F.torus('排水口金属圈', (cx, cy, bottom + .005), .025, .003, M['steel'])


def _faucet(x, back_y, top, M):
    """连续的鹅颈管与下垂出水口，取代完整圆环。"""
    path = kitchen_geometry.faucet_path(x, back_y, top)
    curve = bpy.data.curves.new('鹅颈龙头管', 'CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth, curve.bevel_resolution, curve.resolution_u = .014, 3, 2
    curve.use_fill_caps = True
    spline = curve.splines.new('POLY')
    spline.points.add(len(path) - 1)
    for point, xyz in zip(spline.points, path):
        point.co = (*xyz, 1)
    ob = bpy.data.objects.new('鹅颈龙头', curve)
    K['col'].objects.link(ob)
    curve.materials.append(M['gold'])
    F.cylinder('龙头底座', (x, back_y, top), .035, .015, M['gold'], seg=24)
    F.cylinder('龙头开关', (x + .07, back_y, top), .016, .045, M['gold'], seg=16)
    F.sphere('龙头开关柄', (x + .09, back_y, top + .045), .012, M['gold'], scale=(2.8, .7, .7), seg=12)


def counter_n(it, M):
    """北墙一排地柜（水槽在这一排）+ 开放搁板。柜门朝南。"""
    x0, y0, x1, y1 = it["rect"]
    top = it.get("h", 0.9)
    box("地柜踢脚", x0 + 0.6, y0 + 0.06, 0, x1, y1, 0.1, M["toe_kick"])
    sx = x0 + 1.25
    opening = (sx - .27, y0 + .11, sx + .27, y0 + .47)
    # 槽底低于台面，柜体上部也要留洞，否则会从槽内看到一块粉色平面。
    box("地柜", x0 + 0.6, y0 + 0.02, 0.1, x1, y1, top - .18, M["cab_pink"])
    _rect_ring_boxes('地柜上部', (x0 + .6, y0 + .02, x1, y1), opening,
                     top - .18, top - .04, M['cab_pink'])
    _cab_fronts("地柜", x0 + 0.6, y0 + 0.02, x1, y1, 0.12, top - 0.06, "south", 0.5, M, M["cab_pink"])
    _rect_ring_boxes('台面', (x0 + .6, y0 - .02, x1 + .02, y1), opening,
                     top - .04, top, M['counter'])
    _sink_basin(opening, top, M)
    _faucet(sx, y1 - .08, top, M)
    # 开放搁板：盘子、杯子、小罐子
    for z in (1.5, 1.85):
        box("开放搁板", x0 + 0.7, y1 - 0.24, z, x1, y1, z + 0.03, M["wood"], bevel=0.003)
        for k in range(5):
            xx = x0 + 0.85 + k * (x1 - x0 - 0.95) / 5
            if z < 1.6:
                F.cylinder("杯子", (xx, y1 - 0.12, z + 0.03), 0.04, 0.09, M["porcelain"] if k % 2 else M["pot"],
                           seg=20)
            else:
                F.cylinder("玻璃罐", (xx, y1 - 0.12, z + 0.03), 0.045, 0.14, M["sheer_white"], seg=20)
                F.cylinder("罐盖", (xx, y1 - 0.12, z + 0.17), 0.046, 0.02, M["wood"], seg=20)
    lamp("水槽上方灯", sx, y1 - 0.3, 1.4, 6)
    # 窗台……北墙没有窗：摆一小盆香草
    F.cylinder("香草盆", (x1 - 0.2, y1 - 0.15, top), 0.06, 0.09, M["pot"], seg=20)
    for k in range(5):
        F.sphere("香草", (x1 - 0.2 + 0.03 * math.cos(k * 1.3), y1 - 0.15 + 0.03 * math.sin(k * 1.3), top + 0.14),
                 0.04, M["leaf"], seg=10)


def fridge(it, M):
    """复古圆角冰箱（樱花粉）：上下两扇门，金色把手，门上贴几块冰箱贴。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 1.8)
    F.soft_box("冰箱", x0, y0 + 0.02, 0.0, x1 - 0.02, y1 - 0.02, h, M["fridge"], round_=0.06, subd=1)
    box("冰箱门缝", x1 - 0.022, y0 + 0.06, h * 0.64, x1 - 0.012, y1 - 0.06, h * 0.64 + 0.008, M["black"])
    for z0, z1 in ((h * 0.68, h * 0.85), (h * 0.42, h * 0.6)):
        box("冰箱把手", x1 - 0.01, y1 - 0.12, z0, x1 + 0.02, y1 - 0.09, z1, M["gold"], bevel=0.005)
    for k, (dy, dz, mat) in enumerate(((0.15, 1.45, "art_peach"), (0.3, 1.35, "art_sage"), (0.22, 1.05, "rose"))):
        F.sphere("冰箱贴", (x1 - 0.012, y0 + dy, dz), 0.03, M[mat], scale=(0.3, 1, 1), seg=12)


def bar(it, M):
    """早餐吧台：奶白柜体 + 白台面往东挑出来放腿；东边两把高脚凳；上面三盏球形吊灯。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 1.0)
    box("吧台柜体", x0, y0, 0, x1 - 0.12, y1, h - 0.04, M["cab_cream"])
    _cab_fronts("吧台", x0, y0, x1 - 0.12, y1, 0.05, h - 0.06, "west", 0.5, M, M["cab_cream"])  # 朝厨房（西）的一面
    for k in range(int((y1 - y0) / 0.07)):                     # 朝东那面竖条纹（像护墙板）
        yy = y0 + 0.035 + k * 0.07
        F.cylinder("吧台竖条", (x1 - 0.12, yy, 0.0), 0.016, h - 0.06, M["cab_cream"], seg=12)
    box("吧台面", x0 - 0.03, y0 - 0.03, h - 0.04, x1 + 0.18, y1 + 0.03, h, M["counter"], bevel=0.005)
    for yy in (y0 + 0.55, y1 - 0.55):
        stool((x1 + 0.38, yy), 0.72, M)
    # 台面上：水果盘、两个马克杯、一个小花瓶
    cy = (y0 + y1) / 2
    F.cylinder("水果盘", (x0 + 0.3, cy, h), 0.15, 0.04, M["porcelain"], seg=32, r_top=0.17)
    F.torus('水果盘细边', (x0 + .3, cy, h + .045), .168, .004, M['porcelain'])
    for k, mat in enumerate(("fruit_a", "fruit_b", "fruit_a", "fruit_b")):
        fx, fy = x0 + .3 + .07 * math.cos(k * 1.6), cy + .07 * math.sin(k * 1.6)
        F.sphere('苹果' if mat == 'fruit_a' else '橙子', (fx, fy, h + .07), .045, M[mat],
                 scale=(1, 1, .9 if mat == 'fruit_a' else 1), seg=24)
        if mat == 'fruit_a':
            F.cylinder('苹果梗', (fx, fy, h + .108), .003, .018, M['wood'], seg=8)
            F.sphere('苹果叶', (fx + .012, fy, h + .12), .014, M['leaf'], scale=(1, .45, .18), seg=12)
    F.cylinder("马克杯", (x1 + 0.05, y0 + 0.5, h), 0.04, 0.095, M["pot"], seg=20)
    F.cylinder("马克杯", (x1 + 0.05, y1 - 0.5, h), 0.04, 0.095, M["porcelain"], seg=20)
    # 吊灯
    for k in range(3):
        yy = y0 + 0.4 + k * (y1 - y0 - 0.8) / 2
        F.cylinder("吊灯线", ((x0 + x1) / 2 + 0.05, yy, 1.98), 0.003, K["CEIL"] - 1.98, M["black"], seg=6)
        F.sphere("吊灯罩", ((x0 + x1) / 2 + 0.05, yy, 1.88), 0.12, M["shade"], seg=24)
        F.sphere("吊灯泡", ((x0 + x1) / 2 + 0.05, yy, 1.88), 0.03, M["bulb"], seg=12)
        lamp("吧台吊灯", (x0 + x1) / 2 + 0.05, yy, 1.84, 12)


# ───────────────────────── 浴室 ─────────────────────────

def _superellipse_r(phi, a, b, n=4.0):
    """圆角矩形（超椭圆）在极角 phi 方向上的半径。"""
    c, si = abs(math.cos(phi)), abs(math.sin(phi))
    return 1.0 / ((c / a) ** n + (si / b) ** n) ** (1.0 / n)


def tub(it, M):
    """嵌入式大浴缸：占满落地窗前南墙到北墙那一整段。
    白色台面一整块（窗边、两头都能放东西），中间一个圆角长方形的深缸；朝屋里那面贴粉色墙砖。
    一缸牛奶浴和几团泡泡；台面上金色龙头（南头）、浴枕（北头）、横搭一块木托盘（蜡烛、书、玫瑰）。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 0.56)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    X, Y = (x1 - x0) / 2, (y1 - y0) / 2            # 台面半宽、半长
    a, b = X - 0.12, Y - 0.22                       # 缸口半宽、半长（东西两边台面 12cm，两头 22cm）
    slab = 0.05                                     # 台面厚
    lip = 0.03                                      # 台面朝屋里多出来一点
    # 极角采样：均匀一圈 + 台面四个角的方向（这样外圈正好经过四个角，不会切掉角）
    corners = [math.atan2(sy * Y, sx * (X + (lip if sx < 0 else 0))) for sx in (1, -1) for sy in (1, -1)]
    phis = sorted(set([2 * math.pi * i / 160 - math.pi for i in range(160)] + corners))

    def rect_pt(phi):
        c, si = math.cos(phi), math.sin(phi)
        xe = X + (lip if c < 0 else 0)
        t = min(xe / abs(c) if abs(c) > 1e-9 else 1e9, Y / abs(si) if abs(si) > 1e-9 else 1e9)
        return t * c, t * si

    # 台面：外圈（矩形）到缸口（圆角矩形）之间一圈面 + 四周的边
    bm = bmesh.new()
    outer = [bm.verts.new((cx + rect_pt(p)[0], cy + rect_pt(p)[1], h)) for p in phis]
    rim = [bm.verts.new((cx + _superellipse_r(p, a, b) * math.cos(p), cy + _superellipse_r(p, a, b) * math.sin(p), h))
           for p in phis]
    n = len(phis)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((outer[i], outer[j], rim[j], rim[i]))
    low = [bm.verts.new((v.co.x, v.co.y, h - slab)) for v in outer]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((outer[j], outer[i], low[i], low[j]))
    deck = F._obj("浴缸台面", bm, M["counter"])
    for poly in deck.data.polygons:
        poly.use_smooth = False
    # 缸体：从缸口往下收（侧壁微斜、底部圆角），一个底
    bm = bmesh.new()
    rings = [(0.0, 1.0), (0.015, 0.996), (0.08, 0.985), (0.25, 0.965), (0.36, 0.94), (0.41, 0.9), (0.435, 0.84),
             (0.45, 0.76)]
    loops = []
    for dz, sc in rings:
        loops.append([bm.verts.new((cx + _superellipse_r(p, a, b) * sc * math.cos(p),
                                    cy + _superellipse_r(p, a, b) * sc * math.sin(p), h - dz)) for p in phis])
    for la, lb in zip(loops, loops[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((la[i], la[j], lb[j], lb[i]))
    bm.faces.new(loops[-1])
    F._obj("浴缸", bm, M["porcelain"])
    # 朝屋里那面：粉色墙砖（台面下）+ 底下一条踢脚凹槽
    tile_wall("浴缸裙边瓷砖", y0, y1, x0, 0.06, h - slab, False, -1, M["wall_tile"])
    box("浴缸踢脚", x0 + 0.02, y0, 0, x0 + 0.05, y1, 0.06, M["counter"])
    # 牛奶浴：水面按缸壁在那个深度的形状
    wz = 0.13
    sc_w = 0.985 + (0.965 - 0.985) * (wz - 0.08) / (0.25 - 0.08)
    bm = bmesh.new()
    wv = [bm.verts.new((cx + _superellipse_r(p, a, b) * sc_w * math.cos(p), cy + _superellipse_r(p, a, b) * sc_w * math.sin(p),
                        h - wz)) for p in phis]
    bm.faces.new(wv)
    F._obj("洗澡水", bm, M["water"])
    for k in range(11):
        ang = k * 2.2
        rr = 0.35 + 0.5 * ((k * 37) % 10) / 10
        F.sphere("泡泡", (cx + (a - 0.1) * rr * math.cos(ang), cy + (b - 0.15) * rr * math.sin(ang), h - wz + 0.005),
                 0.06 + 0.03 * (k % 3), M["foam"], scale=(1.1, 1.3, 0.45), seg=16)
    # 龙头：南头台面上，鹅颈出水口朝北伸进缸里
    fx, fy = cx, y0 + 0.1
    F.cylinder("浴缸龙头底座", (fx, fy, h), 0.035, 0.015, M["gold"], seg=24)
    F.cylinder("浴缸龙头", (fx, fy, h), 0.016, 0.26, M["gold"], seg=16)
    sp = F.cylinder("龙头出水口", (0, 0, 0), 0.013, 0.16, M["gold"], seg=16)
    sp.rotation_euler = (-math.radians(90), 0, 0)
    sp.location = (fx, fy, h + 0.25)
    for dx in (-0.07, 0.07):
        F.cylinder("龙头把手", (fx + dx, fy, h), 0.02, 0.05, M["gold"], seg=16)
    # 浴枕：北头靠着缸沿
    F.soft_box("浴枕", cx - 0.17, y1 - 0.24, h - 0.12, cx + 0.17, y1 - 0.13, h + 0.06, M["towel_white"], round_=0.04)
    # 木托盘横搭在缸上（东西向）
    ty = cy - 0.1
    box("浴缸托盘", cx - a - 0.06, ty - 0.12, h, cx + a + 0.06, ty + 0.12, h + 0.02, M["wood"], bevel=0.004)
    F.cylinder("托盘蜡烛", (cx + 0.12, ty, h + 0.02), 0.035, 0.07, M["sheet"], seg=16)
    F.sphere("托盘烛光", (cx + 0.12, ty, h + 0.11), 0.01, M["fairy"], scale=(1, 1, 1.8), seg=10)
    box("托盘上的书", cx - 0.2, ty - 0.07, h + 0.02, cx - 0.02, ty + 0.07, h + 0.045, M["book_a"])
    F.sphere("托盘玫瑰", (cx + 0.02, ty + 0.07, h + 0.04), 0.025, M["rose"], seg=12)
    # 窗边那条台面（中段；两头垂着纱帘）：几个瓶子、一小瓶花、一支香薰蜡烛
    ex = x1 - 0.06
    for k, (yy, hh, mat) in enumerate(((cy + 0.35, 0.18, "porcelain"), (cy + 0.45, 0.14, "pot"), (cy + 0.53, 0.11, "gold"))):
        F.cylinder("浴室瓶子", (ex, yy, h), 0.028, hh, M[mat], seg=16)
    F.cylinder("小花瓶", (ex, cy - 0.5, h), 0.03, 0.12, M["porcelain"], seg=16)
    for k in range(4):
        F.sphere("花", (ex + 0.025 * math.cos(k * 1.6), cy - 0.5 + 0.025 * math.sin(k * 1.6), h + 0.15), 0.022,
                 M["rose"] if k % 2 else M["fur_pink"], seg=10)
    F.cylinder("香薰蜡烛", (ex, cy - 0.3, h), 0.035, 0.07, M["pot"], seg=16)
    # 南头台面（龙头旁边，靠屋里这侧）：一摞叠好的毛巾
    for k in range(3):
        F.soft_box("叠好的毛巾", cx - 0.36, y0 + 0.03, h + k * 0.05, cx - 0.12, y0 + 0.19, h + 0.045 + k * 0.05,
                   M["towel"] if k % 2 == 0 else M["towel_white"], round_=0.015)
    # 缸边地上一块粉色毛绒防滑垫
    F.soft_box("浴室地垫", x0 - 0.6, cy - 0.45, 0, x0 - 0.06, cy + 0.45, 0.02, M["rug_pink"], round_=0.01, subd=0)
    lamp("浴缸边烛光", cx + 0.12, ty, h + 0.18, 3)
    lamp("窗台香薰烛光", ex, cy - 0.3, h + 0.15, 2)


def _vessel_basin(cx, cy, top, M):
    """带外壁、薄口沿与内壁的椭圆台上盆，尺寸以原家具占地为准。"""
    bm = bmesh.new()
    segments, rx, ry = 64, .22, .165
    rings = []
    for height, factor in bath_geometry.vessel_profile():
        rings.append([bm.verts.new((cx + rx * factor * math.cos(2 * math.pi * i / segments),
                                   cy + ry * factor * math.sin(2 * math.pi * i / segments), top + height))
                      for i in range(segments)])
    for a, b in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    F._obj('台上盆', bm, M['porcelain'])
    F.cylinder('台盆排水口', (cx, cy, top + .026), .015, .002, M['steel'], seg=24)


def basin(it, M):
    """洗手台（靠南墙，朝北）：悬空的豆沙粉柜子 + 白台面 + 椭圆台上盆 + 金色壁挂龙头；上面圆镜，镜前一盏灯。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 0.85)
    cx = (x0 + x1) / 2
    box("洗手台柜", x0, y0, 0.3, x1, y1 - 0.02, h - 0.04, M["cab_pink"])
    _cab_fronts_n = (x1 - x0) / 2
    for i in range(2):
        a = x0 + i * _cab_fronts_n
        box("洗手台抽屉", a + 0.006, y1 - 0.02, 0.32, a + _cab_fronts_n - 0.006, y1 - 0.002, h - 0.06, M["cab_pink"],
            bevel=0.003)
        box("抽屉把手", a + _cab_fronts_n / 2 - 0.06, y1 - 0.002, h - 0.13, a + _cab_fronts_n / 2 + 0.06, y1 + 0.01,
            h - 0.12, M["gold"])
    box("洗手台面", x0 - 0.02, y0, h - 0.04, x1 + 0.02, y1 + 0.02, h, M["counter"], bevel=0.004)
    _vessel_basin(cx, (y0 + y1) / 2 + .03, h, M)
    tap = F.cylinder("壁挂龙头", (0, 0, 0), 0.012, 0.18, M["gold"], seg=12)
    tap.rotation_euler = (-math.pi / 2, 0, 0)
    tap.location = (cx, y0, h + 0.28)
    F.cylinder('台盆出水口', (cx, y0 + .18, h + .235), .012, .045, M['gold'], seg=12)
    round_mirror("浴室圆镜", (cx, y0 + 0.012, 1.55), 0.38, "north", M)
    bar_ = F.cylinder("镜前灯", (0, 0, -0.2), 0.022, 0.4, M["bulb"], seg=16)
    bar_.rotation_euler = (0, math.pi / 2, 0)
    bar_.location = (cx, y0 + 0.08, 2.02)
    lamp("镜前灯", cx, y0 + 0.3, 1.95, 16)
    # 台面：牙刷杯、乳液瓶、一小瓶花；旁边墙上毛巾环
    F.cylinder("牙刷杯", (x0 + 0.15, y0 + 0.12, h), 0.035, 0.1, M["pot"], seg=16)
    F.cylinder("乳液瓶", (x1 - 0.18, y0 + 0.12, h), 0.03, 0.15, M["porcelain"], seg=16)
    F.cylinder("乳液瓶", (x1 - 0.1, y0 + 0.14, h), 0.028, 0.12, M["fur_pink"], seg=16)
    F.torus("毛巾环", (x1 + 0.25, y0 + 0.02, 1.25), 0.1, 0.008, M["gold"], rot=(math.pi / 2, 0, 0))
    F.soft_box("挂着的毛巾", x1 + 0.13, y0 + 0.02, 0.75, x1 + 0.37, y0 + 0.07, 1.18, M["towel"], round_=0.02)


def shower(it, M):
    """淋浴间（西南角）：墙面贴到顶的粉色瓷砖、浅色地砖，东边和北边两片玻璃（金色细框），顶喷花洒，墙上一个置物格。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 2.0)
    box("淋浴地台", x0, y0, 0, x1, y1, 0.03, M["tray_floor"])
    glass = _mat_clear_glass()
    for name, (a0, b0, a1, b1) in (("东", (x1 - 0.005, y0, x1 + 0.005, y1)), ("北", (x0, y1 - 0.005, x1, y1 + 0.005))):
        g = K["plane"](f"淋浴玻璃_{name}", [(x0, y1, 0.03), (x1, y1, 0.03), (x1, y1, h), (x0, y1, h)] if name == "北"
                       else [(x1, y0, 0.03), (x1, y1, 0.03), (x1, y1, h), (x1, y0, h)], glass, K["col"])
        g.visible_shadow = False
        # 框：上框 + 立框
        if name == "东":
            box("淋浴框", x1 - 0.012, y0, h - 0.025, x1 + 0.012, y1, h, M["gold"])
            box("淋浴框", x1 - 0.012, y0, 0.03, x1 + 0.012, y0 + 0.025, h, M["gold"])
        else:
            box("淋浴框", x0, y1 - 0.012, h - 0.025, x1, y1 + 0.012, h, M["gold"])
            box("淋浴框", x1 - 0.025, y1 - 0.012, 0.03, x1, y1 + 0.012, h, M["gold"])
            box("淋浴门把手", x1 - 0.32, y1 + 0.005, 0.95, x1 - 0.3, y1 + 0.04, 1.25, M["gold"])
    # 花洒
    hx, hy = x0 + 0.3, (y0 + y1) / 2
    F.cylinder("花洒管", (x0 + 0.005, hy, 0.9), 0.012, 1.3, M["gold"], seg=12)
    arm = F.cylinder("花洒臂", (0, 0, 0), 0.01, 0.3, M["gold"], seg=12)
    arm.rotation_euler = (0, math.pi / 2, 0)
    arm.location = (x0 + 0.005, hy, 2.18)
    F.cylinder("顶喷", (hx, hy, 2.12), 0.13, 0.015, M["gold"], seg=48)
    box("置物格", x0, y0 + 0.25, 1.1, x0 + 0.12, y0 + 0.65, 1.4, M["porcelain"])
    for k, mat in enumerate(("fur_pink", "porcelain", "book_c")):
        F.cylinder("洗发水", (x0 + 0.06, y0 + 0.33 + k * 0.11, 1.1), 0.03, 0.17 - 0.02 * k, M[mat], seg=16)


def toilet(it, M):
    """马桶（靠西墙，朝东）：壁挂水箱盖 + 圆润的座。"""
    x0, y0, x1, y1 = it["rect"]
    cy = (y0 + y1) / 2
    F.soft_box("马桶水箱", x0, cy - 0.22, 0.4, x0 + 0.18, cy + 0.22, 0.8, M["porcelain"], round_=0.03)
    F.sphere("马桶座", (x0 + 0.38, cy, 0.3), 0.21, M["porcelain"], scale=(1.25, 0.9, 0.55))
    F.cylinder("马桶底", (x0 + 0.33, cy, 0), 0.13, 0.25, M["porcelain"], seg=32, r_top=0.16)
    F.soft_box("马桶盖", x0 + 0.17, cy - 0.18, 0.39, x0 + 0.62, cy + 0.18, 0.42, M["porcelain"], round_=0.04)
    # 旁边墙上纸巾架，地上一小块圆地垫
    F.cylinder("纸巾", (0, 0, 0), 0.055, 0.1, M["sheet"], seg=24).location = (x0 + 0.1, y1 + 0.12, 0.65)
    F.cylinder("小圆地垫", (x0 + 0.5, cy, 0), 0.25, 0.015, M["rug_pink"], seg=48)


def bath_extras(room, M, plan):
    """浴室墙面贴砖（洗手台、马桶那几面墙贴到 1.2 米，淋浴间贴到顶）；落地窗两头白纱帘，垂到浴缸台面上方。"""
    x0, y0, x1, y1 = room["rect"]
    t = K["WALL_T"] / 2
    to = K["OUTER_T"] / 2
    sh = next(i for i in plan["furniture"]["bath"] if i["id"] == "shower")
    sx0, sy0, sx1, sy1 = fit(sh["rect"], plan)
    wt = M["wall_tile"]
    W = plan["outline"][0]
    # 南墙（外墙）
    tile_wall("南墙瓷砖_淋浴", x0 + t, sx1, y0 + to, 0, 2.2, True, 1, wt)
    tile_wall("南墙瓷砖", sx1, W - 0.1, y0 + to, 0.09, 1.2, True, 1, wt)
    # 西墙
    tile_wall("西墙瓷砖_淋浴", y0 + to, sy1, x0 + t, 0, 2.2, False, 1, wt)
    tile_wall("西墙瓷砖", sy1, y1 - t, x0 + t, 0.09, 1.2, False, 1, wt)
    # 北墙（门两边）
    door = next(d for d in plan["doors"] if d["id"] == "bath_door")
    da, db = sorted((door["at"][0], door["at"][2]))
    tile_wall("北墙瓷砖", x0 + t, da, y1 - t, 0.09, 1.2, True, -1, wt)
    tile_wall("北墙瓷砖", db, W - 0.1, y1 - t, 0.09, 1.2, True, -1, wt)
    for zb in (1.2,):
        box("瓷砖收边", x0 + t, y0 + to, zb, W - 0.1, y0 + to + 0.015, zb + 0.015, M["gold"])
    # 白纱帘：落地窗两头各收一片（拉开的样子），不落地，垂到浴缸台面上方一点
    tub = next(i for i in plan["furniture"]["bath"] if i["id"] == "tub")
    bottom = tub.get("h", 0.56) + 0.07
    cx = W - 0.145                                  # 贴着窗框里侧（窗框里面是 W - 0.10），台面上的东西放在它外面
    ya, yb = y0 + to + 0.02, y1 - t - 0.02
    for name, (a, b) in (("南", (ya, ya + 0.5)), ("北", (yb - 0.5, yb))):
        d = F.drape(f"浴室纱帘_{name}", a, b, K["CEIL"] - 0.06, bottom, M["sheer_white"], folds=5, depth=0.03, flare=1.04)
        d.location.x = cx
    box("浴室窗帘轨道", cx - 0.015, ya, K["CEIL"] - 0.06, cx + 0.015, yb, K["CEIL"] - 0.03, M["gold"])


# ───────────────────────── 玄关、衣帽间 ─────────────────────────

def shoe_cabinet(it, M):
    """鞋柜（靠西墙，朝东）：两扇门 + 金把手；上面托盘、钥匙、小花瓶；墙上一面圆镜（出门前照一下）。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 1.0)
    box("鞋柜", x0, y0, 0.1, x1 - 0.02, y1, h, M["white"], bevel=0.004)
    box("鞋柜底座", x0, y0 + 0.02, 0, x1 - 0.06, y1 - 0.02, 0.1, M["gold"])
    _cab_fronts("鞋柜", x0, y0, x1 - 0.02, y1, 0.12, h - 0.02, "east", 0.4, M, M["white"])
    F.cylinder("钥匙托盘", ((x0 + x1) / 2, y0 + 0.25, h), 0.09, 0.015, M["gold"], seg=32)
    F.cylinder("小花瓶", ((x0 + x1) / 2, y1 - 0.15, h), 0.04, 0.14, M["pot"], seg=20)
    for k in range(3):
        F.sphere("小花", ((x0 + x1) / 2 + 0.03 * math.cos(k * 2.1), y1 - 0.15 + 0.03 * math.sin(k * 2.1), h + 0.18),
                 0.026, M["rose"], seg=12)
    round_mirror("玄关圆镜", (x0 + 0.012, (y0 + y1) / 2, 1.62), 0.32, "east", M)


def entry_rug(it, M):
    x0, y0, x1, y1 = it["rect"]
    F.soft_box("门口地毯", x0, y0, 0, x1, y1, 0.02, M["rug_pink"], round_=0.01, subd=0)


def coat_rack(it, M):
    cx, cy, r = it["circle"]
    h = it.get("h", 1.75)
    F.cylinder("衣帽架底座", (cx, cy, 0), 0.17, 0.02, M["gold"], seg=32)
    F.cylinder("衣帽架杆", (cx, cy, 0.02), 0.014, h, M["gold"], seg=12)
    for k in range(4):
        a = k * math.pi / 2 + 0.4
        F.sphere("挂钩", (cx + 0.1 * math.cos(a), cy + 0.1 * math.sin(a), h - 0.08), 0.02, M["gold"], seg=10)
    F.soft_box("挂着的大衣", cx - 0.06, cy - 0.24, 0.65, cx + 0.12, cy + 0.2, h - 0.12, M["coat"], round_=0.06)
    F.cylinder("草帽帽檐", (cx - 0.02, cy + 0.12, h - 0.02), 0.18, 0.012, M["bread"], seg=40)
    F.sphere("草帽帽顶", (cx - 0.02, cy + 0.12, h), 0.09, M["bread"], scale=(1, 1, 0.65))
    F.sphere("帽子丝带", (cx - 0.02, cy + 0.12, h + 0.0), 0.092, M["rose"], scale=(1, 1, 0.2))


def _garment(xx, cy, rod_z, length, angle, style, mat):
    """侧挂衣服的立体轮廓；每件独立，便于更换材质。"""
    profile = wardrobe_geometry.garment_profile(length, style)
    bm = bmesh.new()
    co, si = math.cos(angle), math.sin(angle)
    rings = []
    for depth in (-.022, .022):
        ring = []
        for y, z in profile:
            ring.append(bm.verts.new((xx + co * depth - si * y, cy + si * depth + co * y, rod_z + z)))
        rings.append(ring)
    n = len(profile)
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[1])
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((rings[0][i], rings[0][j], rings[1][j], rings[1][i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    ob = F._obj('衣服', bm, mat)
    bevel = ob.modifiers.new('衣物边缘', 'BEVEL')
    bevel.width, bevel.segments = .009, 2
    return ob


def _shoe_upper(x, cy, base, mat):
    """低帮鞋侧轮廓：鞋跟、浅鞋口和鞋头，不再用单个椭球代表整双鞋。"""
    outline = [(-.105, .022), (-.105, .055), (-.078, .065), (-.055, .042),
               (-.02, .036), (.01, .055), (.065, .052), (.10, .042), (.11, .022)]
    bm = bmesh.new()
    sides = [[bm.verts.new((x + dx, cy + y, base + z)) for y, z in outline] for dx in (-.034, .034)]
    bm.faces.new(list(reversed(sides[0])))
    bm.faces.new(sides[1])
    for i in range(len(outline)):
        j = (i + 1) % len(outline)
        bm.faces.new((sides[0][i], sides[0][j], sides[1][j], sides[1][i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    ob = F._obj('鞋面', bm, mat)
    bevel = ob.modifiers.new('鞋面圆边', 'BEVEL')
    bevel.width, bevel.segments = .012, 3
    return ob


def _hanger_segment(bm, start, end):
    a, b = Vector(start), Vector(end)
    direction = b - a
    transform = Matrix.Translation((a + b) * .5) @ Vector((0, 0, 1)).rotation_difference(direction.normalized()).to_matrix().to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=.006, radius2=.006,
                          depth=direction.length, matrix=transform)


def wardrobe(it, M, plan):
    """衣柜：西边那组是关着门的（豆沙粉、金色长把手）；南边那组是开放的：挂衣杆上一排衣服，顶上帽盒，底下鞋。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 2.4)
    if it["id"] == "wardrobe_w":                            # 朝东，关着门
        box("衣柜", x0, y0, 0, x1 - 0.02, y1, h, M["cab_pink"])
        n = max(1, round((y1 - y0) / 0.5))
        w = (y1 - y0) / n
        for i in range(n):
            a = y0 + i * w
            box("衣柜门", x1 - 0.02, a + 0.004, 0.08, x1, a + w - 0.004, h - 0.02, M["cab_pink"], bevel=0.003)
            hy = a + w - 0.05 if i % 2 == 0 else a + 0.05
            box("衣柜把手", x1, hy - 0.007, 0.8, x1 + 0.015, hy + 0.007, 1.4, M["gold"])
        return
    # 南边：开放式，朝北
    t = 0.025
    box("衣柜背板", x0, y0, 0, x1, y0 + t, h, M["white"])
    for xx in (x0, x1 - t, (x0 + x1) / 2 - t / 2):
        box("衣柜侧板", xx, y0, 0, xx + t, y1, h, M["white"])
    for z in (0.0, 0.32, h - 0.42, h - t):
        box("衣柜层板", x0, y0, z, x1, y1, z + t, M["white"])
    rod_z = h - 0.5
    cols = ("cloth_a", "cloth_b", "cloth_c", "cloth_d", "cloth_e", "cloth_a", "cloth_b")
    for half in ((x0 + t, (x0 + x1) / 2 - t / 2), ((x0 + x1) / 2 + t / 2, x1 - t)):
        a, b = half
        rod = F.cylinder("挂衣杆", (0, 0, 0), 0.012, b - a, M["gold"], seg=12)
        rod.rotation_euler = (0, math.pi / 2, 0)
        rod.location = (a, (y0 + y1) / 2, rod_z)
        cy = (y0 + y1) / 2
        hangers = bmesh.new()
        for xx, angle, length, k in wardrobe_geometry.garment_placements(a, b):
            _garment(xx, cy, rod_z, length, angle, k, M[cols[k % len(cols)]])
            # 合并每格里的木衣架，避免每段衣架各占一个绘制对象。
            def point(y, z):
                return (xx - math.sin(angle) * y, cy + math.cos(angle) * y, rod_z + z)
            top, left, right = point(0, -.045), point(-.15, -.125), point(.15, -.125)
            for start, end in ((point(0, 0), top), (top, left), (top, right), (left, right)):
                _hanger_segment(hangers, start, end)
        F._obj('木衣架', hangers, M['wood'])
        # 顶上帽盒、底下鞋
        F.cylinder("帽盒", ((a + b) / 2 - 0.15, (y0 + y1) / 2, h - 0.4 + t), 0.15, 0.18, M["fur_pink"], seg=32)
        F.cylinder("帽盒", ((a + b) / 2 + 0.2, (y0 + y1) / 2, h - 0.4 + t), 0.13, 0.15, M["art_cream"], seg=32)
        for j in range(int((b - a) / 0.22)):
            sx = a + 0.12 + j * 0.22
            for dx in (-0.045, 0.045):
                xshoe, cy = sx + dx, (y0 + y1) / 2
                z = .32 + t
                box('鞋底', xshoe - .036, cy - .11, z, xshoe + .036, cy + .11, z + .022, M['white'], bevel=.01)
                _shoe_upper(xshoe, cy, z, M['rose'] if j % 2 else M['sheet'])


def closet_ottoman(it, M):
    cx, cy, r = it["circle"]
    F.cylinder("换鞋凳", (cx, cy, 0.06), r, 0.3, M["velvet"], seg=48)
    F.sphere("换鞋凳面", (cx, cy, 0.36), r, M["velvet"], scale=(1, 1, 0.22))
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        F.cylinder("凳脚", (cx + r * 0.7 * math.cos(a), cy + r * 0.7 * math.sin(a), 0), 0.015, 0.06, M["gold"], seg=10)


def mirror_arch_frame(x, y, z, radius, tube, mat):
    """只做上半拱，避免完整圆环横穿全身镜。"""
    bm = bmesh.new()
    rows, segments, rings = [], 32, 12
    for i in range(segments + 1):
        a = math.pi * i / segments
        row = []
        for j in range(rings):
            b = 2 * math.pi * j / rings
            r = radius + tube * math.cos(b)
            row.append(bm.verts.new((x + tube * math.sin(b), y + r * math.cos(a), z + r * math.sin(a))))
        rows.append(row)
    for i in range(segments):
        for j in range(rings):
            bm.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][(j + 1) % rings], rows[i][(j + 1) % rings]))
    bm.faces.new(tuple(reversed(rows[0])))
    bm.faces.new(tuple(rows[-1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return F._obj('全身镜拱框', bm, mat)


def full_mirror(it, M):
    """全身镜（靠东墙，镜面朝西）：拱形金框。"""
    x0, y0, x1, y1 = it["rect"]
    h = it.get("h", 1.8)
    cy = (y0 + y1) / 2
    w = (y1 - y0) * 0.55
    xm = x1 - 0.03
    box("全身镜面", xm - 0.005, cy - w / 2, 0.08, xm, cy + w / 2, h - w / 2, M["mirror"])
    top = F.cylinder("全身镜拱顶", (0, 0, -0.0025), w / 2, 0.005, M["mirror"], seg=48)
    top.rotation_euler = (0, math.pi / 2, 0)
    top.location = (xm - 0.0025, cy, h - w / 2)
    for sy in (-1, 1):
        box("全身镜框", xm - 0.02, cy + sy * w / 2 - 0.02, 0.06, xm + 0.005, cy + sy * w / 2 + 0.02, h - w / 2, M["gold"])
    box("全身镜框", xm - 0.02, cy - w / 2 - 0.02, 0.04, xm + 0.005, cy + w / 2 + 0.02, 0.08, M["gold"])
    mirror_arch_frame(xm - 0.008, cy, h - w / 2, w / 2 + 0.005, 0.018, M["gold"])


BUILDERS = {
    "living": {"sofa": sofa, "rug_living": rug_rect, "coffee_table": coffee_table, "pouf": pouf, "tv": tv,
               "plush_bunny": big_bunny, "floor_lamp": floor_lamp, "plant": big_plant},
    "kitchen": {"counter_w": counter_w, "counter_n": counter_n, "fridge": fridge, "bar": bar},
    "bath": {"tub": tub, "basin": basin, "shower": shower, "toilet": toilet},
    "hall": {"shoe_cabinet": shoe_cabinet, "entry_rug": entry_rug, "coat_rack": coat_rack},
    "closet": {"wardrobe_w": wardrobe, "wardrobe_s": wardrobe, "closet_ottoman": closet_ottoman,
               "mirror": full_mirror},
}


def build_room(rid, plan, col, kit):
    K.update(kit)
    K["col"] = col
    LAMPS.clear()
    M = mats()
    room = next(r for r in plan["rooms"] if r["id"] == rid)
    for it in plan["furniture"].get(rid, []):
        fn = BUILDERS.get(rid, {}).get(it["id"])
        if not fn:
            continue
        it = dict(it)
        if "rect" in it:
            it["rect"] = list(fit(it["rect"], plan))
        if fn is wardrobe:
            fn(it, M, plan)
        else:
            fn(it, M)
    if rid == "living":
        living_extras(room, M)
    elif rid == "bath":
        bath_extras(room, M, plan)
    return list(LAMPS)

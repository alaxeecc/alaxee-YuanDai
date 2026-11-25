"""软东西：用 Blender 的布料模拟做被子、枕头；用毛发做长毛地毯和玩偶的绒毛；玩偶的几个球先融成一整块再长毛。

布料模拟会在搭房子时现算（几十秒），算完把结果“定住”成普通模型，渲染时不再动。
"""
from __future__ import annotations

import bmesh
import bpy
from mathutils import Matrix, Vector


# ───────────────────────── 布料 ─────────────────────────

def grid(name, x0, y0, x1, y1, z, step, col, mat=None, noise=0.0, seed=1):
    """水平的一块布（网格），每格约 step 米。noise = 每个点上下随机错开多少米（让布落下时起皱，不会太平整）。"""
    nx = max(2, round((x1 - x0) / step))
    ny = max(2, round((y1 - y0) / step))
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=nx, y_segments=ny, size=0.5)
    bmesh.ops.transform(bm, matrix=Matrix.Diagonal((x1 - x0, y1 - y0, 1, 1)), verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(((x0 + x1) / 2, (y0 + y1) / 2, z)), verts=bm.verts)
    if noise:
        import random
        rnd = random.Random(seed)
        from mathutils import noise as mn
        for v in bm.verts:
            v.co.z += noise * (mn.noise(v.co * 4.0 + Vector((seed, 0, 0))) + 0.3 * (rnd.random() - 0.5))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    if mat:
        me.materials.append(mat)
    return ob


def pillow_blank(name, c, size, col, mat=None, cuts=10):
    """枕头的“空壳”：扁盒子，布料模拟里充气鼓起来。"""
    sx, sy, sz = size
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)
    bmesh.ops.transform(bm, matrix=Matrix.Diagonal((sx, sy, sz, 1)), verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(c), verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    if mat:
        me.materials.append(mat)
    return ob


def make_cloth(ob, *, mass=0.3, stiff=15.0, bend=0.5, pressure=0.0, gravity=1.0, shrink=0.0):
    m = ob.modifiers.new("布料", "CLOTH")
    s = m.settings
    s.quality = 6
    s.mass = mass
    s.tension_stiffness = s.compression_stiffness = stiff
    s.shear_stiffness = stiff * 0.5
    s.bending_stiffness = bend
    s.air_damping = 1.0
    s.effector_weights.gravity = gravity
    if shrink:
        s.shrink_min = shrink
    if pressure:
        s.use_pressure = True
        s.uniform_pressure_force = pressure
    m.collision_settings.distance_min = 0.006
    m.collision_settings.use_self_collision = False
    m.point_cache.frame_start = 1
    m.point_cache.frame_end = 250
    return m


def make_collider(ob, thick=0.006):
    m = ob.modifiers.new("碰撞", "COLLISION")
    ob.collision.thickness_outer = thick
    ob.collision.cloth_friction = 8.0
    return m


def simulate(frames: int):
    sc = bpy.context.scene
    sc.frame_start = 1
    for f in range(1, frames + 1):
        sc.frame_set(f)


def freeze(ob, *, solidify=0.0, subd=1):
    """把模拟好的那一帧定成普通模型（去掉布料修改器），再加厚度、细分、平滑。"""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    mats = list(ob.data.materials)
    name, col = ob.name, ob.users_collection[0]
    bpy.data.objects.remove(ob, do_unlink=True)
    new = bpy.data.objects.new(name, me)
    col.objects.link(new)
    me.materials.clear()
    for m in mats:
        me.materials.append(m)
    for p in me.polygons:
        p.use_smooth = True
    if solidify:
        s = new.modifiers.new("厚度", "SOLIDIFY")
        s.thickness = solidify
        s.offset = 1.0
    if subd:
        d = new.modifiers.new("细分", "SUBSURF")
        d.levels = d.render_levels = subd
    return new


def strip_collision(ob):
    for m in list(ob.modifiers):
        if m.type == "COLLISION":
            ob.modifiers.remove(m)


# ───────────────────────── 毛 ─────────────────────────

NO_FUR = False          # 导出给 UE 时不长毛（glTF 不支持毛发，长了只占内存）


def fur(ob, *, length, count, children=8, radius=0.0004, mat_index=1, clump=0.2, rough=0.004, kink=False):
    """在模型表面长毛（Blender 粒子毛发）。渲染时用 Cycles 的毛发曲线，近看是一根根的毛。"""
    if NO_FUR:
        return
    ps_mod = ob.modifiers.new("毛", "PARTICLE_SYSTEM")
    ps = ps_mod.particle_system
    st = ps.settings
    st.type = "HAIR"
    st.count = count
    st.use_advanced_hair = True
    st.emit_from = "FACE"
    st.use_emit_random = True
    st.distribution = "RAND"
    st.factor_random = 0.0
    st.hair_length = length              # 要最后设：它会改 normal_factor（先设 normal_factor 会把毛变成 1 米长）
    st.child_type = "INTERPOLATED"
    st.child_percent = max(1, children // 2)          # 视图里少一点
    st.rendered_child_count = children
    st.child_length = 1.0
    st.child_length_threshold = 0.3                   # 毛长短不一
    st.clump_factor = clump
    st.roughness_1 = rough
    st.roughness_1_size = 1.0
    st.roughness_endpoint = rough * 0.6
    st.root_radius = radius
    st.tip_radius = 0.0
    st.radius_scale = 1.0
    st.display_step = 3
    st.render_step = 3
    st.material = mat_index
    return ps


# ───────────────────────── 玩偶 ─────────────────────────

def fuse(name, parts, col, mat, voxel=0.004, smooth=6):
    """把几个球（身体、头、耳朵、手脚）融成一整块：体素重建网格 + 平滑，接缝处像真的缝线一样圆润。"""
    bm = bmesh.new()
    dg = bpy.context.evaluated_depsgraph_get()
    for p in parts:
        me = bpy.data.meshes.new_from_object(p.evaluated_get(dg))
        me.transform(p.matrix_world)
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
        bpy.data.objects.remove(p, do_unlink=True)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    r = ob.modifiers.new("融合", "REMESH")
    r.mode = "VOXEL"
    r.voxel_size = voxel
    s = ob.modifiers.new("平滑", "SMOOTH")
    s.iterations = smooth
    s.factor = 0.6
    me2 = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(me)
    ob = bpy.data.objects.new(name, me2)
    col.objects.link(ob)
    me2.materials.clear()
    me2.materials.append(mat)
    for p in me2.polygons:
        p.use_smooth = True
    return ob


# ───────────────────────── 心形抱枕 ─────────────────────────

def heart_cushion(name, width, thick, col, mat):
    """心形抱枕：心形轮廓挤出厚度 → 体素重建 + 平滑（边缘变圆）→ 中间鼓起来。做好后在原点、平躺，自己再转和挪。"""
    import math
    bm = bmesh.new()
    pts = []
    n = 72
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append(bm.verts.new((x * width / 34, y * width / 34, 0)))
    f = bm.faces.new(pts)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    vs = [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, vec=Vector((0, 0, thick)), verts=vs)
    bmesh.ops.translate(bm, vec=Vector((0, 0, -thick / 2)), verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    r = ob.modifiers.new("重建", "REMESH")
    r.mode = "VOXEL"
    r.voxel_size = width / 70
    sm = ob.modifiers.new("圆边", "SMOOTH")
    sm.iterations = 60
    sm.factor = 1.0
    c = ob.modifiers.new("鼓起", "CAST")
    c.cast_type = "SPHERE"
    c.use_x = c.use_y = False
    c.factor = 0.5
    me2 = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(me)
    ob = bpy.data.objects.new(name, me2)
    col.objects.link(ob)
    me2.materials.append(mat)
    for p in me2.polygons:
        p.use_smooth = True
    d = ob.modifiers.new("细分", "SUBSURF")
    d.levels = d.render_levels = 1
    return ob

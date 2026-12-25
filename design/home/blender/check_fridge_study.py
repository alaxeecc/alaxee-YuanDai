"""Limited sampled AABB sweep of editable study doors, not collision proof."""
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()
hinges = [bpy.data.objects[f'冰箱{label}门_铰链_试验'] for label in ('上', '下')]
assert all(h.type == 'EMPTY' and abs(h.rotation_euler.z) < 1e-6 for h in hinges)
doors = [[o for o in hinge.children if o.type == 'MESH'] for hinge in hinges]
assert all(len(group) == 3 for group in doors)
obstacles = [obj for name in ('开放式厨房家具', '客厅家具', '墙和窗', '开放式厨房', '客厅', '玄关 / 走廊家具')
             for obj in bpy.data.collections[name].objects if obj.type == 'MESH' and not obj.name.startswith('冰箱')]
obstacles += [o for o in bpy.data.objects if o.type == 'MESH' and
              (o.name.startswith('冰箱柜体_') or o.name.startswith('冰箱层架_'))]

def bounds(obj):
    obj = obj.evaluated_get(dg)
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), obj.name
    return (tuple(min(p[i] for p in points) for i in range(3)),
            tuple(max(p[i] for p in points) for i in range(3)))


def overlaps(a, b):
    # Ignore contacts smaller than 1 mm to avoid float-noise on touching faces.
    return all(min(a[1][k], b[1][k]) - max(a[0][k], b[0][k]) > .001 for k in range(3))


fixed = [(o.name, bounds(o)) for o in obstacles]
for mode in ('both', 'upper', 'lower'):
    for angle in range(0, 91, 5):
        for index, hinge in enumerate(hinges):
            hinge.rotation_euler.z = -math.radians(angle if mode == 'both' or (mode == 'upper' and index == 0) or (mode == 'lower' and index == 1) else 0)
        dg.update()
        posed = [[(ob.name, bounds(ob)) for ob in group] for group in doors]
        for name, box in posed[0] + posed[1]:
            hits = [other for other, target in fixed if overlaps(box, target)]
            assert not hits, (mode, angle, name, hits)
        assert not [(a, b) for a, ba in posed[0] for b, bb in posed[1] if overlaps(ba, bb)], (mode, angle)
# Independently actuating each hinge should operate only its own preview lamp.
for hinge in hinges:
    hinge.rotation_euler.z = 0
bpy.context.view_layer.update()
for label in ('上', '下'):
    assert abs(bpy.data.objects[f'冰箱{label}门内灯_试验'].evaluated_get(dg).data.energy) < .001
hinges[0].rotation_euler.z = -math.pi / 2
bpy.context.view_layer.update()
assert bpy.data.objects['冰箱上门内灯_试验'].evaluated_get(dg).data.energy > 0
assert abs(bpy.data.objects['冰箱下门内灯_试验'].evaluated_get(dg).data.energy) < .001
assert bpy.data.objects['kitchen_fridge'].type == 'CAMERA'
assert any(i.packed_file for i in bpy.data.images)
assert any(m.type == 'PARTICLE_SYSTEM' and m.show_render for obj in bpy.data.objects for m in obj.modifiers)
print(f'OK: {len(obstacles)} fixed bounds, 19 angles, upper/lower/both, independent lamps')
print('Sampled AABBs are not continuous collision, hair, human, product or ventilation validation.')

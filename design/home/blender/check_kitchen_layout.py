"""Finite mesh bounds and a limited, sampled hypothetical door-sweep check."""
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import kitchen_layout_audit as audit

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()
def bounds(name):
    ob = bpy.data.objects[name].evaluated_get(dg)
    assert ob.type == 'MESH', name
    points = [ob.matrix_world @ Vector(p) for p in ob.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), name
    return tuple(min(p[i] for p in points) for i in range(3)), tuple(max(p[i] for p in points) for i in range(3))

def xy(name):
    low, high = bounds(name)
    return (low[0], low[1], high[0], high[1])

for name in ('冰箱', '冰箱门缝', '冰箱把手', '冰箱把手.001', '冰箱贴', '冰箱贴.001', '冰箱贴.002'):
    r = xy(name); f = audit.FRIDGE
    assert f[0]-.002 <= r[0] < r[2] <= f[2]+.002 and f[1]-.002 <= r[1] < r[3] <= f[3]+.002, (name, r)
for name, expected in (('吧台面', audit.COUNTERTOP), ('凳子坐垫', audit.STOOLS[0]), ('凳子坐垫.001', audit.STOOLS[1])):
    actual = xy(name)
    assert all(abs(a-b) < .01 for a, b in zip(actual, expected)), (name, actual, expected)
    assert not audit.sweep_hits(actual), name
assert len([o for o in bpy.data.objects if o.type == 'LIGHT' and o.name.startswith('吧台吊灯')]) == 3
for name in ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main', 'kitchen_layout'):
    assert bpy.data.objects[name].type == 'CAMERA'
assert any(image.packed_file for image in bpy.data.images)
assert any(m.type == 'PARTICLE_SYSTEM' and m.show_render for o in bpy.data.objects for m in o.modifiers)
print('OK: fridge/island/stool bounds, sampled hypothetical sweep, lights and cameras')
print('Not a functional door, human/ventilation/mesh collision or visual acceptance test.')

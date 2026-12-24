"""Limited structural checks for the composition study; not collision tests."""
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_home as H

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()
def bounds(name):
    ob = bpy.data.objects[name].evaluated_get(dg)
    assert ob.type == 'MESH', name
    points = [ob.matrix_world @ Vector(p) for p in ob.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), name
    return [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]

bed = next(i['rect'] for i in H.PLAN['furniture']['bedroom'] if i['id'] == 'bed')
sofa = next(i['rect'] for i in H.PLAN['furniture']['living'] if i['id'] == 'sofa')
for prefix, rect in (('床头枕_组合', bed), ('沙发抱枕_组合', sofa)):
    for i in range(2):
        low, high = bounds(prefix + str(i))
        assert rect[0] <= low[0] < high[0] <= rect[2], (prefix, low, high)
        assert rect[1] <= low[1] < high[1] <= rect[3], (prefix, low, high)
for name in ('兔子身体.004', '兔子身体.005', '小熊身体.001'):
    low, _ = bounds(name)
    assert .515 <= low[2] <= .535, (name, low)
for name in ('被子_物理', '床尾盖毯_物理', '沙发一体环抱靠背_试验'):
    bounds(name)
assert bpy.data.objects.get('沙发心形抱枕') is None
for name in ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main'):
    assert bpy.data.objects[name].type == 'CAMERA'
assert any(mod.type == 'PARTICLE_SYSTEM' and mod.show_render for ob in bpy.data.objects for mod in ob.modifiers)
assert any(image.packed_file for image in bpy.data.images)
print('OK: cushions, toy height, six cameras, packed image and renderable fur')
print('Not a collision, clearance, material or visual-quality validation.')

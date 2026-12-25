"""Limited mesh-bound checks for the bedroom study, not collision certification."""
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_home as H

path = Path(sys.argv[sys.argv.index('--')+1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()

def bounds(obj):
    obj = obj.evaluated_get(dg)
    assert obj.type == 'MESH', obj.name
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), obj.name
    return (tuple(min(p[i] for p in points) for i in range(3)),
            tuple(max(p[i] for p in points) for i in range(3)))


def overlap(a, b):
    return all(min(a[1][k], b[1][k]) - max(a[0][k], b[0][k]) > .001 for k in range(3))

floor_z = 0.0
for name in ('被子_床组试验', '床尾盖毯_床组试验'):
    ob = bpy.data.objects[name]
    low, high = bounds(ob)
    assert low[2] > floor_z + .05, (name, low, high)
    assert all(m.type not in ('CLOTH', 'COLLISION') for m in ob.modifiers)
# The two mattress pillows are below the top of, and just south of, the headboard.
head_lo, head_hi = bounds(bpy.data.objects['床头软包'])
pillows = [bpy.data.objects[f'床头枕_床组试验{i}'] for i in range(2)]
for ob in pillows:
    low, high = bounds(ob)
    assert 0 <= head_lo[1] - high[1] < .03, (ob.name, low, high, head_lo)
    assert low[2] > .50 and high[2] < head_hi[2]
    assert all(m.type != 'CLOTH' for m in ob.modifiers)
assert not overlap(bounds(pillows[0]), bounds(pillows[1]))
roots = [bpy.data.objects[name] for name in ('兔子.004', '兔子.005', '小熊.001')]
groups = [[o for o in root.children_recursive if o.type == 'MESH'] for root in roots]
assert all(group for group in groups)
for i, group in enumerate(groups):
    for ob in group:
        assert all(not overlap(bounds(ob), bounds(pillow)) for pillow in pillows), ob.name
        for other_group in groups[i+1:]:
            assert all(not overlap(bounds(ob), bounds(other)) for other in other_group), ob.name
mattress_lo, mattress_hi = bounds(bpy.data.objects['床垫'])
assert head_lo[1] > mattress_hi[1]  # headboard stays north of mattress
assert H.PLAN['outline'][0] - mattress_hi[0] > .70  # bounding projection, not walking width
for name in ('纱帐圆环', '纱帐_左', '纱帐_右', '纱帐侧_左', '纱帐侧_右'):
    bounds(bpy.data.objects[name])
for name in ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main'):
    assert bpy.data.objects[name].type == 'CAMERA'
assert sum(m.type == 'PARTICLE_SYSTEM' and m.show_render for o in bpy.data.objects for m in o.modifiers) >= 10
assert any(image.packed_file for image in bpy.data.images)
print('OK: evaluated bedding above floor, bounded pillows/toys, headboard, canopy and six rooms')
print('AABB checks exclude particle hair and are not precise mesh collisions or human clearance.')

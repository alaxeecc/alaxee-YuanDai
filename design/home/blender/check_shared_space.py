"""Limited geometric and packed-asset checks for the shared-space study."""
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()
def bounds(name):
    ob = bpy.data.objects[name].evaluated_get(dg)
    assert ob.type == 'MESH', name
    points = [ob.matrix_world @ Vector(p) for p in ob.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), name
    return (tuple(min(p[i] for p in points) for i in range(3)),
            tuple(max(p[i] for p in points) for i in range(3)))

wall_lo, wall_hi = bounds('客厅北墙整体面层_试验')
sofa_lo, sofa_hi = bounds('沙发一体环抱靠背_试验')
canvas_lo, canvas_hi = bounds('客厅江色画布_试验')
frame_lo, frame_hi = bounds('客厅画框_试验')
assert wall_lo[1] > sofa_hi[1], (wall_lo, sofa_hi)
assert canvas_hi[1] < frame_lo[1] < wall_lo[1] < 10.88
assert wall_lo[0] < frame_lo[0] < canvas_lo[0] < canvas_hi[0] < frame_hi[0] < wall_hi[0]
assert wall_lo[2] < frame_lo[2] < canvas_lo[2] < canvas_hi[2] < frame_hi[2] < wall_hi[2]
lo, hi = bounds('客厅椭圆茶几_试验')
assert all(abs(a-b) < .005 for a, b in zip((lo[0], lo[1], hi[0], hi[1]), (5.05, 8.75, 6.15, 9.45)))
base_lo, _ = bounds('沙发底座_试验')
assert .63 < base_lo[1] - hi[1] < .65
for i in range(4):
    bounds('客厅茶几木腿_试验' + str(i))
# Test conservative XY corners of four objects resting on the oval tabletop.
for name in ('托盘', '花瓶', '书', '蜡烛'):
    a, b = bounds(name)
    assert abs(a[2] - hi[2]) < .003, (name, a, hi)
    for x in (a[0], b[0]):
        for y in (a[1], b[1]):
            assert ((x-5.6)/.55)**2 + ((y-9.1)/.35)**2 < 1, name
hall_lo, hall_hi = bounds('玄关过渡墙面层_试验')
assert 4.6 < hall_lo[1] < hall_hi[1] < 6.94
assert all(bpy.data.objects[name].type == 'CAMERA' for name in
           ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main'))
material = bpy.data.materials['客厅江色画布_试验']
images = [n.image for n in material.node_tree.nodes if n.type == 'TEX_IMAGE']
assert len(images) == 1 and images[0] and images[0].packed_file
assert any(m.type == 'PARTICLE_SYSTEM' and m.show_render for obj in bpy.data.objects for m in obj.modifiers)
print('OK: wall/art geometry, packed artwork, table bounds, top objects and six cameras')
print('Bounds and 0.64m Y projection are not human clearance or visual-quality validation.')

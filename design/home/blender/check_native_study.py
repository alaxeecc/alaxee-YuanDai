"""Limited structural checks for the non-final Blender study (not collisions).

blender -b -P design/home/blender/check_native_study.py -- path/to/study.blend
"""
from pathlib import Path
import math
import sys

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_home as home

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
depsgraph = bpy.context.evaluated_depsgraph_get()


def bounds(name):
    ob = bpy.data.objects.get(name)
    if ob is None or ob.type != 'MESH':
        raise AssertionError(f'missing mesh {name}')
    evaluated = ob.evaluated_get(depsgraph)
    points = [evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), name
    return tuple(min(p[i] for p in points) for i in range(3)), tuple(max(p[i] for p in points) for i in range(3))


plan = home.PLAN
sofa = next(item for item in plan['furniture']['living'] if item['id'] == 'sofa')['rect']
low, high = bounds('沙发一体环抱靠背_试验')
assert low[0] >= sofa[0] - .01 and high[0] <= sofa[2] + .01, (low, high)
assert low[1] >= sofa[1] - .01 and high[1] <= sofa[3] - home.OUTER_T / 2 + .01, (low, high)
for name in ('沙发底座_试验', '沙发坐垫_试验0', '沙发坐垫_试验1', '沙发靠垫_试验0', '沙发靠垫_试验1'):
    bounds(name)
bed = next(item for item in plan['furniture']['bedroom'] if item['id'] == 'bed')['rect']
low, high = bounds('被子_试验')
assert bed[0] - .20 <= low[0] <= bed[0] and bed[2] <= high[0] <= bed[2] + .20, (low, high)
assert low[2] >= .05 and high[0] < plan['outline'][0], (low, high)
bounds('床尾盖毯_试验')
for room in ('卧室', '客厅'):
    for side in ('南', '北'):
        low, high = bounds(f'{room}_侧帘_{side}')
        assert high[0] < plan['outline'][0], (room, side, low, high)
for name in ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main'):
    assert bpy.data.objects.get(name) and bpy.data.objects[name].type == 'CAMERA', name
assert bpy.context.scene.camera.name == 'bedroom_main'
for room in ('closet', 'hall', 'kitchen'):
    light = bpy.data.objects[f'样板日间补光_{room}']
    assert light.type == 'LIGHT' and light.data.energy == 0
    assert light['yuandai_study_day_energy'] > 0
view = next(area.spaces.active for screen in bpy.data.screens if screen.name == 'Layout'
            for area in screen.areas if area.type == 'VIEW_3D')
assert view.shading.type == 'MATERIAL' and view.region_3d.view_perspective == 'CAMERA'
image_nodes = [n for n in bpy.data.materials['窗外江景'].node_tree.nodes if n.type == 'TEX_IMAGE']
assert len(image_nodes) == 1 and image_nodes[0].image and image_nodes[0].image.packed_file
assert any(mod.type == 'PARTICLE_SYSTEM' and mod.show_render for ob in bpy.data.objects for mod in ob.modifiers)
print('OK: bounded study meshes, six cameras, preview mode, packed sky and preserved fur')
print('These bounding checks do not validate human clearance, collisions or rendering quality.')

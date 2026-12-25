"""Verify selected candidate plan projections against a specific Blender scene.

This does not assert all objects, doors, people or formats are aligned.
"""
import hashlib
import math
import sys
from pathlib import Path

import bpy
import yaml
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
scene, plan_path = map(Path, args)
plan = yaml.safe_load(plan_path.read_text(encoding='utf-8'))
meta = plan['candidate_metadata']
with scene.open('rb') as f:
    assert hashlib.file_digest(f, 'sha256').hexdigest() == meta['source_sha256'], 'Scene does not match overlay'
assert scene.name == meta['source_scene']
bpy.ops.wm.open_mainfile(filepath=str(scene.resolve()))
dg = bpy.context.evaluated_depsgraph_get()


def xy_bounds(objects):
    coords = []
    for obj in objects:
        assert obj.type == 'MESH', obj.name
        evaluated = obj.evaluated_get(dg)
        coords.extend(evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box)
    assert coords and all(math.isfinite(v) for p in coords for v in p)
    return [min(p.x for p in coords), min(p.y for p in coords), max(p.x for p in coords), max(p.y for p in coords)]


def assert_rect(actual, expected, tolerance=.003):
    assert len(actual) == len(expected) == 4
    assert all(abs(a - b) <= tolerance for a, b in zip(actual, expected)), (actual, expected)


def furniture(room, ident):
    return next(obj for obj in plan['furniture'][room] if obj['id'] == ident)


def circle_box(circle):
    x, y, r = circle
    return [x-r, y-r, x+r, y+r]

kitchen = bpy.data.collections['开放式厨房家具']
fridge = [obj for obj in kitchen.objects if obj.type == 'MESH' and obj.name.startswith('冰箱')]
assert len(fridge) >= 18
assert_rect(xy_bounds(fridge), furniture('kitchen', 'fridge')['rect'])
assert_rect(xy_bounds([bpy.data.objects['吧台面']]), furniture('kitchen', 'bar')['rect'])
for i in range(2):
    suffix = '' if not i else f'.{i:03d}'
    assert_rect(xy_bounds([bpy.data.objects['凳子坐垫' + suffix]]),
                circle_box(furniture('kitchen', f'bar_stool_{i}')['circle']))
assert_rect(xy_bounds([bpy.data.objects['换鞋凳'], bpy.data.objects['换鞋凳面']]),
            circle_box(furniture('closet', 'closet_ottoman')['circle']))
coat = [o for o in bpy.data.collections['玄关 / 走廊家具'].objects
        if o.type == 'MESH' and o.name.startswith(('玄关壁挂背板', '玄关壁挂搁板', '玄关壁挂钩', '玄关壁挂外套'))]
assert len(coat) == 6
assert_rect(xy_bounds(coat), furniture('hall', 'coat_rack')['rect'])
assert_rect(xy_bounds([bpy.data.objects['客厅椭圆茶几_试验']]), furniture('living', 'coffee_table')['rect'])

# A plan opening is on the wall centreline, not the exact leaf or pivot. Check
# only that the selected hinge lies nearby and turns in the documented direction.
doors = {d['id']: d for d in plan['doors']}
for name, pivot_name, leaf_name, sign in (
    ('closet_door', '衣帽间入门铰链_试验', '衣帽间门_门板', 1),
    ('bath_door', '浴室入门铰链_试验', '浴室门（从卧室进）_门板', -1),
):
    door = doors[name]
    pivot = bpy.data.objects[pivot_name]
    leaf = bpy.data.objects[leaf_name]
    assert leaf.parent == pivot and abs(pivot.rotation_euler.z) < 1e-6
    assert abs(pivot.location.x - door['at'][0]) < .08
    assert abs(pivot.location.y - door['at'][1]) < .08
    assert door['swing'] == ('north' if sign == 1 else 'south')
    before = xy_bounds([leaf])
    pivot.rotation_euler.z = math.radians(30)
    bpy.context.view_layer.update()
    after = xy_bounds([leaf])
    assert sign * ((after[1] + after[3]) - (before[1] + before[3])) > .1, name
    pivot.rotation_euler.z = 0
    bpy.context.view_layer.update()
print('OK: matching scene hash, seven selected furniture projections and two approximate door directions.')
print('Not complete scene alignment, exact door/opening geometry, human movement, Web or UE verification.')

"""Sample independent door angles against selected geometry; not a clearance certification."""
import math
import sys
from itertools import combinations
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from door_box_geometry import overlaps, prism

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()


def bound(obj):
    evaluated = obj.evaluated_get(dg)
    return prism([evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box])


groups = []
for i in range(4):
    suffix = '' if i == 0 else f'.{i:03d}'
    groups.append([bpy.data.objects['衣柜门' + suffix], bpy.data.objects['衣柜把手' + suffix]])
groups.append([bpy.data.objects[name] for name in ('衣帽间门_门板', '衣帽间门_把手', '衣帽间门_把手2')])
pivots = [bpy.data.objects[f'衣柜门铰链_试验{i}'] for i in range(4)]
pivots.append(bpy.data.objects['衣帽间入门铰链_试验'])
assert all(p.type == 'EMPTY' for p in pivots)
assert all(obj.parent == pivots[i] for i, group in enumerate(groups) for obj in group)
assert all(abs(p.rotation_euler.z) < 1e-6 for p in pivots), 'Source should be closed'

# All meshes in three chosen collections with evaluated bounds overlapping this
# coarse region. This is deliberately not a claim about other scene collections.
fixtures = []
skipped_degenerate = []
for collection_name in ('衣帽间家具', '墙和窗', '玄关 / 走廊家具'):
    for obj in bpy.data.collections[collection_name].objects:
        if obj.type != 'MESH' or any(obj in group for group in groups):
            continue
        evaluated = obj.evaluated_get(dg)
        points = [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
        xs, ys, zs = zip(*points)
        if not (max(xs) > 0 and min(xs) < 3.4 and max(ys) > .5 and min(ys) < 3.6 and max(zs) > .07):
            continue
        try:
            shape = prism(points)
        except ValueError as exc:
            if str(exc) not in ('A projected bound needs at least three points', 'Degenerate projected bound'):
                raise
            skipped_degenerate.append(obj.name)
            continue
        fixtures.append((obj.name, shape))
assert len(fixtures) >= 80
assert {'墙6_0', '墙6_踢脚线.002', '衣帽间门_门套', '换鞋凳'} <= {name for name, _ in fixtures}
angles = range(0, 91, 5)
cache = {}
for angle in angles:
    for i, pivot in enumerate(pivots):
        pivot.rotation_euler.z = math.radians(angle) * (1 if i == 4 else -1)
    bpy.context.view_layer.update()
    for i, group in enumerate(groups):
        cache[i, angle] = [(obj.name, bound(obj)) for obj in group]

hits = []
for i in range(len(groups)):
    for angle in angles:
        for name, shape in cache[i, angle]:
            for other, obstacle in fixtures:
                if overlaps(shape, obstacle):
                    hits.append(('fixture', name, angle, other))
for i, j in combinations(range(len(groups)), 2):
    for angle_i in angles:
        for angle_j in angles:
            for name, shape in cache[i, angle_i]:
                for other, obstacle in cache[j, angle_j]:
                    if overlaps(shape, obstacle):
                        hits.append(('doors', name, angle_i, other, angle_j))
if hits:
    raise AssertionError(f'{len(hits)} sampled bound overlaps; first 20: {hits[:20]}')
print(f'OK: {len(fixtures)} selected static mesh bounds, 19 angles per group, '
      '361 independent angle combinations per door pair; overlap tolerance 2 mm.')
print('Conservative evaluated bounding prisms only; no continuous, human, exact mesh or hardware certification.')

print('Skipped degenerate projected bounds:', ', '.join(skipped_degenerate) or 'none')

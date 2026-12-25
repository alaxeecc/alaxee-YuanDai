"""Sample shower motion and static cylindrical proxies; not construction certification."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from door_box_geometry import overlaps, prism
from occupancy_geometry import search_paths

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()


def points(obj):
    evaluated = obj.evaluated_get(dg)
    result = [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
    assert all(math.isfinite(x) for p in result for x in p), obj.name
    return result


def shape(obj):
    """A projected bounding prism; thicken zero-width vertical planes by 2mm."""
    vertices = points(obj)
    try:
        return prism(vertices)
    except ValueError as exc:
        if str(exc) not in ('A projected bound needs at least three points', 'Degenerate projected bound'):
            raise
        xs, ys, zs = zip(*vertices)
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if x1 - x0 < .00001:
            x0 -= .002
            x1 += .002
        if y1 - y0 < .00001:
            y0 -= .002
            y1 += .002
        if max(zs) - min(zs) < .00001:
            return None
        return ([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], min(zs), max(zs))


def within(obj_shape, x0, x1, y0, y1, z0, z1):
    xs, ys = zip(*obj_shape[0])
    return max(xs) > x0 and min(xs) < x1 and max(ys) > y0 and min(ys) < y1 and obj_shape[2] > z0 and obj_shape[1] < z1


pivot = bpy.data.objects['淋浴门铰链_试验']
entry_pivot = bpy.data.objects['浴室入门铰链_试验']
assert all(p.type == 'EMPTY' and abs(p.rotation_euler.z) < 1e-6 for p in (pivot, entry_pivot))
groups = [
    [bpy.data.objects[name] for name in ('淋浴门扇_试验', '淋浴门把手_试验')],
    [bpy.data.objects[name] for name in ('浴室门（从卧室进）_门板', '浴室门（从卧室进）_把手', '浴室门（从卧室进）_把手2')],
]
assert all(obj.parent == hinge for hinge, group in zip((pivot, entry_pivot), groups) for obj in group)
assert bpy.data.objects.get('淋浴玻璃_东') is None
fixed = []
for name in ('景观浴室家具', '墙和窗', '景观浴室', '卧室家具'):
    for obj in bpy.data.collections[name].objects:
        if obj.type != 'MESH' or any(obj in group for group in groups):
            continue
        bound = shape(obj)
        if bound and within(bound, 3.1, 5.6, .05, 3.5, .04, 2.1):
            fixed.append((obj.name, bound))
assert {'马桶座', '洗手台柜', '浴室门（从卧室进）_门套', '淋浴东侧固定玻璃_试验', '淋浴玻璃_北'} <= {n for n, _ in fixed}
assert len(fixed) >= 100
cache = {}
for angle in range(0, 91, 5):
    for hinge in (pivot, entry_pivot):
        hinge.rotation_euler.z = math.radians(angle)
    bpy.context.view_layer.update()
    for index, group in enumerate(groups):
        cache[index, angle] = [(part.name, shape(part)) for part in group]
        for name, box in cache[index, angle]:
            collisions = [other for other, target in fixed if overlaps(box, target, .001)]
            assert not collisions, (angle, name, collisions)
for a in range(0, 91, 5):
    for b in range(0, 91, 5):
        for name, box in cache[0, a]:
            for other, target in cache[1, b]:
                assert not overlaps(box, target, .001), (name, a, other, b)
entry_pivot.rotation_euler.z = 0
bpy.context.view_layer.update()

# Fixed door poses only, with whole-height selected bounds projected as obstacles.
# These routes do not test how a person moves while the leaf is swinging.
for angle in (0, 90):
    pivot.rotation_euler.z = math.radians(angle)
    bpy.context.view_layer.update()
    obstacles = []
    for name in ('景观浴室家具', '墙和窗'):
        for obj in bpy.data.collections[name].objects:
            if obj.type != 'MESH':
                continue
            bound = shape(obj)
            if bound and within(bound, 3.1, 7.5, .05, 2.6, .05, 1.8):
                obstacles.append(bound[0])
    assert len(obstacles) >= 80
    for radius in (.25, .30):
        result = search_paths(obstacles, (3.26, .12, 7.48, 2.54), .02, radius,
                              (255, 90), {'shower': (205, 45), 'toilet': (215, 91)})
        assert result['start_free'] and result['paths']['toilet'] is not None
        assert (result['paths']['shower'] is not None) == (angle == 90), (angle, radius)

# One open-entry, fixed-pose route starts on the bedroom side; the moving door
# remains fixed at 90°, and only these room collections are included.
entry_pivot.rotation_euler.z = math.radians(90)
pivot.rotation_euler.z = math.radians(90)
bpy.context.view_layer.update()
obstacles = []
for name in ('景观浴室家具', '墙和窗', '卧室家具'):
    for obj in bpy.data.collections[name].objects:
        if obj.type != 'MESH':
            continue
        bound = shape(obj)
        if bound and within(bound, 3.1, 7.5, .05, 3.7, .05, 1.8):
            obstacles.append(bound[0])
assert len(obstacles) >= 200
entry_route = search_paths(obstacles, (3.26, .12, 7.48, 3.7), .02, .25,
                           (240, 155), {'shower': (205, 45), 'toilet': (215, 91)})
assert entry_route['start_free'] and all(entry_route['paths'].values())
larger_entry = search_paths(obstacles, (3.26, .12, 7.48, 3.7), .02, .30,
                            (240, 155), {'shower': (205, 45)})
assert not larger_entry['start_free']  # conservative bound of the nearby floor cushion

shade = bpy.data.objects['浴室遮挡帘_试验']
key = shade.data.shape_keys.key_blocks['放下']
light = bpy.data.objects['浴室遮挡补光_试验']
assert key.value == 0
bpy.context.view_layer.update()
assert light.evaluated_get(dg).data.energy < .01
key.value = 1
bpy.context.view_layer.update()
assert light.evaluated_get(dg).data.energy > 50
zs = [p.z for p in points(shade)]
assert abs(min(zs) - .55) < .001 and abs(max(zs) - 2.69) < .001
print(f'OK: 19 angles per door vs {len(fixed)} selected bounding prisms; 361 independent door pairs; shade and fill driver.')
print('Fixed-pose paths found for two circular proxies inside bathroom and one bedroom-side proxy; dynamic occupants and ergonomic use are not tested.')
print('No precise mesh, person while doors move, actual hardware, privacy, illuminance or waterproofing certification.')

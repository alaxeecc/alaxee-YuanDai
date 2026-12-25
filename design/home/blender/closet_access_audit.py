"""Reproducible, conservative closet occupancy study for two fixed poses.

This is a circular cylinder proxy, not a human, reach, or building-code test.
The source Blender file is opened and posed in memory, never saved.
"""
import argparse
import json
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from door_box_geometry import prism
from occupancy_geometry import search_paths

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True)
parser.add_argument('--output-dir', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
args.output_dir.mkdir(parents=True, exist_ok=True)
json_path, svg_path = (args.output_dir / name for name in ('closet-access.json', 'closet-access.svg'))
if json_path.exists() or svg_path.exists():
    raise SystemExit('Refusing to overwrite an existing audit output.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
dg = bpy.context.evaluated_depsgraph_get()
step = .05
bounds = (.12, .12, 3.14, 3.60)
start = (37, 64)  # (1.85, 3.20), corridor side of the entry
# Storage positions are hypothetical centres, not validated reach positions.
goals = {'mirror': (54, 24), 'bay_1': (30, 19), 'bay_2': (30, 29),
         'bay_3': (30, 39), 'bay_4': (30, 49)}


def scene_obstacles():
    result, skipped = [], []
    for cname in ('衣帽间家具', '墙和窗', '玄关 / 走廊家具'):
        for obj in bpy.data.collections[cname].objects:
            if obj.type != 'MESH':
                continue
            evaluated = obj.evaluated_get(dg)
            points = [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
            xs, ys, zs = zip(*points)
            if not (max(xs) > 0 and min(xs) < 3.4 and max(ys) > .5 and min(ys) < 3.6
                    and max(zs) > .05 and min(zs) < 1.8):
                continue
            try:
                poly, _, _ = prism(points)
            except ValueError as exc:
                if str(exc) not in ('A projected bound needs at least three points', 'Degenerate projected bound'):
                    raise
                skipped.append(obj.name)
                continue
            result.append((obj.name, poly))
    return result, skipped


results, diagrams = {}, {}
for label, wardrobe_angle in (('closed', 0), ('open_75', 75)):
    for i in range(4):
        pivot = bpy.data.objects[f'衣柜门铰链_试验{i}']
        pivot.rotation_euler.z = -math.radians(wardrobe_angle)
    bpy.data.objects['衣帽间入门铰链_试验'].rotation_euler.z = math.radians(90)
    bpy.context.view_layer.update()
    obstacles, skipped = scene_obstacles()
    assert len(obstacles) >= 85
    assert {'墙6_0', '衣帽间门_门板', '换鞋凳'} <= {name for name, _ in obstacles}
    polygons = [polygon for _, polygon in obstacles]
    diagrams[label] = obstacles
    scenarios = {}
    for radius in (.25, .30):
        outcome = search_paths(polygons, bounds, step, radius, start, goals)
        outcome['grid_step_m'] = step
        scenarios[f'radius_{radius:.2f}m'] = outcome
    # Recheck the larger proxy on a finer grid. Coarse-grid failure is not proof
    # of blockage, especially where only a narrow range of centres is possible.
    fine_step = .01
    fine_start = tuple(value * 5 for value in start)
    fine_goals = {name: tuple(value * 5 for value in node) for name, node in goals.items()}
    fine = search_paths(polygons, bounds, fine_step, .30, fine_start, fine_goals)
    fine['grid_step_m'] = fine_step
    scenarios['radius_0.30m_fine'] = fine
    results[label] = {'wardrobe_degrees': wardrobe_angle, 'entry_degrees': 90,
                      'obstacle_count': len(obstacles), 'skipped_degenerate': skipped,
                      'scenarios': scenarios}

report = {
    'units': 'metres', 'source': args.source.name,
    'description': 'Vertical circular proxy from z=0.05 to 1.80; not a human or reach test.',
    'collections': ['衣帽间家具', '墙和窗', '玄关 / 走廊家具'],
    'base_grid_step_m': step, 'grid_bounds_m': bounds, 'start_m': [n*step for n in start],
    'goals_m': {name: [n*step for n in node] for name, node in goals.items()},
    'method': '4-neighbour BFS; test each endpoint at radius + half grid step to conservatively cover entire axis-aligned segment. Path nodes are integer coordinates in the grid_step_m of their scenario.',
    'limitations': ['Fixed poses only; does not test door motion or other angles.',
                    'No arms, shoulders, body posture, vision, reach, ergonomics or real person.',
                    'Selected evaluated bounding prisms, not exact meshes; degenerate XY projections skipped.',
                    'Route failure is inconclusive: conservative geometry, grid, buffer and fixed endpoints can all cause it.'],
    'results': results,
}
json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

# Plan view of only the open-75/radius-.25 scenario. Full routes remain in JSON.
scale, left, top = 160, 45, 58
height = (bounds[3] - bounds[1]) * scale

def xy(point):
    return left + (point[0] - bounds[0]) * scale, top + (bounds[3] - point[1]) * scale


def pairs(points):
    return ' '.join(f'{x:.1f},{y:.1f}' for x, y in map(xy, points))

svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="710" height="690" viewBox="0 0 710 690">',
       '<rect width="100%" height="100%" fill="#f8f6f2"/>',
       '<text x="45" y="27" font-family="sans-serif" font-size="18" fill="#292222">Closet access: static proxy study</text>',
       f'<rect x="{left}" y="{top}" width="{(bounds[2]-bounds[0])*scale:.1f}" height="{height:.1f}" fill="#fff" stroke="#9b928c"/>',
       f'<defs><clipPath id="plan"><rect x="{left}" y="{top}" width="{(bounds[2]-bounds[0])*scale:.1f}" height="{height:.1f}"/></clipPath></defs>',
       '<g clip-path="url(#plan)">']
for name, poly in diagrams['open_75']:
    color = '#b9ada4' if name.startswith(('墙', '衣帽间门')) else '#dfd4ca'
    if name.startswith(('换鞋凳', '凳脚')):
        color = '#e5a4a0'
    if name.startswith(('衣柜门', '衣柜把手')):
        color = '#bc897a'
    svg.append(f'<polygon points="{pairs(poly)}" fill="{color}" fill-opacity=".72" stroke="{color}" stroke-width=".6"/>')
svg.append('</g>')
route = results['open_75']['scenarios']['radius_0.25m']['paths']['mirror']
if route:
    svg.append(f'<polyline points="{pairs([(i*step,j*step) for i,j in route])}" fill="none" stroke="#157a73" stroke-width="3"/>')
for name, node in [('start', start), *goals.items()]:
    x, y = xy((node[0]*step, node[1]*step))
    if name == 'mirror':
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{.25*scale:.1f}" fill="#69c5b8" fill-opacity=".25" stroke="#157a73" stroke-width="1.5"/>')
    svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#126f68"/>')
    svg.append(f'<text x="{x+7:.1f}" y="{y-7:.1f}" font-family="sans-serif" font-size="11" fill="#124d4b">{escape(name)}</text>')
svg.extend(['<text x="45" y="640" font-family="sans-serif" font-size="13">Wardrobe 75°, entry 90°; circle: radius 0.25 m, not a person.</text>',
            '<text x="45" y="660" font-family="sans-serif" font-size="12">Static bounding shapes only. Not a reach, clearance, or construction approval.</text>', '</svg>'])
svg_path.write_text('\n'.join(svg) + '\n', encoding='utf-8')
for label, info in results.items():
    for radius, outcome in info['scenarios'].items():
        found = [name for name, path in outcome['paths'].items() if path is not None]
        print(label, radius, 'start_free', outcome['start_free'], 'routes', ','.join(found) or 'none', 'visited', outcome['visited'])
    print('skipped degenerate:', ', '.join(info['skipped_degenerate']) or 'none')
print('WROTE', json_path, svg_path)

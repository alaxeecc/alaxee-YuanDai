"""Generate an isolated partial plan and compare old/current NavGrid results.

Does not change world/room.yaml, formal floorplan, Blender, Web or UE assets.
"""
import argparse
import hashlib
import html
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import candidate_plan
import space_audit
from yuandai.home_nav import NavGrid, _subtract_doors


def analyse(plan, world):
    grid = NavGrid(plan)
    points = {f'room:{name}': room['screen'] for name, room in world['rooms'].items()}
    points.update({f'spot:{name}': spot['pos'] for name, spot in world['spots'].items() if 'pos' in spot})
    statuses = {}
    for name, point in points.items():
        free = grid.is_free(point)
        cell = grid._nearest_free(point)  # This is NavGrid's existing endpoint fallback, not human access.
        nearest = grid.center(*cell) if cell else None
        statuses[name] = {'point': point, 'grid_free': free,
                          'nearest_free_grid_centre': [round(v, 3) for v in nearest] if nearest else None}
    missing, fallbacks, invalid_segments = [], 0, []
    for name, start in points.items():
        for other, end in points.items():
            if name == other:
                continue
            route = grid.route(start, end)
            if route is None:
                missing.append([name, other])
                continue
            if not statuses[name]['grid_free'] or not statuses[other]['grid_free']:
                fallbacks += 1
            # The endpoint fallback is intentional for furniture sit/lie points,
            # but those segments are not necessarily obstacle-free navigation.
            if any(not grid.clear(a, b) for a, b in zip(route, route[1:])):
                invalid_segments.append([name, other])
    return {'point_count': len(points), 'points': statuses,
            'directed_routes': len(points) * (len(points) - 1), 'routes_returned_none': missing,
            'routes_with_blocked_endpoint': fallbacks,
            'routes_with_segment_not_clear_in_grid': invalid_segments}


def route_svg(plan, old_route, new_route):
    """Illustrate a single example; the orange ring is NavGrid's expansion."""
    scale, left, top = 60, 40, 48
    width, height = plan['outline']
    def xy(p):
        return left + p[0] * scale, top + (height - p[1]) * scale
    def polygon(points):
        return ' '.join(f'{x:.1f},{y:.1f}' for x, y in map(xy, points))
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="650" height="820" viewBox="0 0 650 820">',
             '<rect width="100%" height="100%" fill="#f8f6f2"/>',
             '<text x="40" y="25" font-family="sans-serif" font-size="17">Example: old and candidate navigation grids</text>']
    for room in plan['rooms']:
        x0,y0,x1,y1 = room['rect']
        x,y = xy((x0,y1))
        parts.append(f'<rect x="{x}" y="{y}" width="{(x1-x0)*scale}" height="{(y1-y0)*scale}" fill="#fff" stroke="none"/>')
        parts.append(f'<text x="{x+5}" y="{y+15}" font-family="sans-serif" font-size="10" fill="#8b7b74">{html.escape(room["id"])}</text>')
    for wall in plan.get('walls', []):
        for a,b in _subtract_doors(wall, [door['at'] for door in plan['doors']]):
            x0,y0=xy(a);x1,y1=xy(b)
            parts.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="#a99b94" stroke-width="2"/>')
    for window in plan.get('windows', []):
        x0,y0,x1,y1=window['line'];a,b=xy((x0,y0)),xy((x1,y1))
        parts.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="#8bb7c5" stroke-width="2"/>')
    for items in plan['furniture'].values():
        for obj in items:
            if 'rug' in obj['id']:
                continue
            if obj.get('rect'):
                x0,y0,x1,y1=obj['rect'];x,y=xy((x0,y1))
                parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{(x1-x0)*scale:.1f}" height="{(y1-y0)*scale:.1f}" fill="#e7d9d2" fill-opacity=".7" stroke="#bca79e" stroke-width=".6"/>')
            elif obj.get('circle'):
                cx,cy,r=obj['circle'];x,y=xy((cx,cy))
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r*scale:.1f}" fill="#e7d9d2" stroke="#bca79e" stroke-width=".6"/>')
                if obj['id'] == 'closet_ottoman':
                    parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{(r+.18)*scale:.1f}" fill="none" stroke="#d28b35" stroke-width="1.4" stroke-dasharray="4 3"/>')
    parts += [f'<polyline points="{polygon(old_route)}" fill="none" stroke="#bd4b53" stroke-width="3" stroke-dasharray="7 4"/>',
              f'<polyline points="{polygon(new_route)}" fill="none" stroke="#138277" stroke-width="3"/>']
    for label,p in [('start',old_route[0]),('mirror',old_route[-1])]:
        x,y=xy(p);parts.append(f'<circle cx="{x}" cy="{y}" r="4" fill="#25444c"/><text x="{x+6}" y="{y-6}" font-family="sans-serif" font-size="11">{label}</text>')
    parts += ['<text x="40" y="740" font-family="sans-serif" font-size="13" fill="#bd4b53">Dashed red: old-grid path (not clear on candidate grid)</text>',
              '<text x="40" y="760" font-family="sans-serif" font-size="13" fill="#138277">Green: candidate-grid path; orange: ottoman + grid buffer</text>',
              '<text x="40" y="780" font-family="sans-serif" font-size="12">Grid illustration only; not a body, moving-door or mesh collision test.</text>', '</svg>']
    return '\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, default=HERE / 'floorplan.yaml')
    parser.add_argument('--world', type=Path, default=ROOT / 'world/room.yaml')
    parser.add_argument('--scene', type=Path, default=HERE / 'export/yuandai_home_bathroom_study.blend')
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    plan_out = args.output_dir / 'floorplan-study.yaml'
    report_out = args.output_dir / 'navigation-comparison.json'
    svg_out = args.output_dir / 'navigation-example.svg'
    if plan_out.exists() or report_out.exists() or svg_out.exists():
        raise SystemExit('Refusing to overwrite an existing output.')
    baseline = yaml.safe_load(args.baseline.read_text(encoding='utf-8'))
    world = yaml.safe_load(args.world.read_text(encoding='utf-8'))
    candidate = candidate_plan.derive(baseline)
    candidate['candidate_metadata']['source_scene'] = args.scene.name
    with args.scene.open('rb') as source:
        candidate['candidate_metadata']['source_sha256'] = hashlib.file_digest(source, 'sha256').hexdigest()
    pairs, doors, outside = space_audit.audit(candidate)
    # space_audit has an old counter/fridge assembly exemption; explicitly
    # check the relocated fridge against both kitchen counter rectangles.
    kitchen = {o['id']: o for o in candidate['furniture']['kitchen']}
    extra = {name: space_audit.overlap(kitchen['fridge'], kitchen[name])
             for name in ('counter_w', 'counter_n')}
    original, proposed = analyse(baseline, world), analyse(candidate, world)
    changed = {name: {'baseline_free': data['grid_free'], 'candidate_free': proposed['points'][name]['grid_free']}
               for name, data in original['points'].items()
               if data['grid_free'] != proposed['points'][name]['grid_free']}
    # How old paths behave on the candidate grid, restricted to pairs whose
    # endpoints are free on both grids. This excludes intended furniture-endpoint
    # fallback segments and does not assert exact mesh/human collisions.
    old_grid, new_grid = NavGrid(baseline), NavGrid(candidate)
    points = {f'room:{name}': room['screen'] for name, room in world['rooms'].items()}
    points.update({f'spot:{name}': spot['pos'] for name, spot in world['spots'].items() if 'pos' in spot})
    common = [name for name, point in points.items() if old_grid.is_free(point) and new_grid.is_free(point)]
    stale_paths, missing_old_paths = [], []
    checked_paths = 0
    for name in common:
        for other in common:
            if name == other:
                continue
            path = old_grid.route(points[name], points[other])
            if path is None:
                missing_old_paths.append([name, other])
                continue
            checked_paths += 1
            if any(not new_grid.clear(a, b) for a, b in zip(path, path[1:])):
                stale_paths.append([name, other])
    cross_check = {'common_free_points': len(common), 'directed_routes_checked': checked_paths,
                   'old_grid_no_path': missing_old_paths,
                   'old_grid_route_not_clear_on_candidate_grid': stale_paths}
    example_start, example_end = points['room:bedroom'], points['spot:mirror']
    old_path = old_grid.route(example_start, example_end)
    new_path = new_grid.route(example_start, example_end)
    if old_path is None or new_path is None:
        raise ValueError('Example route was not found')
    example = {'from': 'room:bedroom', 'to': 'spot:mirror', 'baseline_path_m': old_path,
               'candidate_path_m': new_path, 'old_path_clear_on_candidate_grid': all(new_grid.clear(a,b) for a,b in zip(old_path,old_path[1:]))}
    report = {'scope': 'isolated approximate plan, not the live navigation or model collision',
              'plan_audit': {'bbox_overlap': pairs, 'sampled_door_contacts': doors, 'outside_room': outside,
                             'fridge_counter_overlap_m2': extra},
              'grid_parameters': {'cell_m': .1, 'furniture_expansion_m': .18, 'wall_expansion_m': .22,
                                  'window_expansion_m': .4},
              'limitations': ['Plan overlay is partial; door opening spans are not exact leaf or hinge geometry.',
                              'NavGrid ignores door leaf poses, z-height, moving objects and human dimensions.',
                              'Blocked endpoints are intentionally joined to the nearest free cell; returned routes may cross obstacles.',
                              'Seated or lying destinations can intentionally lie inside furniture.',
                              'No changes to production floorplan, navigation, Web, UE or real-world construction.'],
              'point_status_changes': changed, 'example': example, 'baseline_routes_on_candidate_grid': cross_check,
              'baseline': original, 'candidate': proposed}
    plan_out.write_text('# Independent study overlay; NOT the production floorplan. See candidate_metadata.\n'
                        + yaml.safe_dump(candidate, allow_unicode=True, sort_keys=False), encoding='utf-8')
    report_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    svg_out.write_text(route_svg(candidate, old_path, new_path), encoding='utf-8')
    print('Plan bbox overlaps:', len(pairs), 'door samples:', len(doors), 'out of room:', len(outside),
          'fridge/counter areas:', extra)
    print('Changed grid points:', changed or 'none')
    print('Old paths not clear on candidate grid:', len(stale_paths), '/', cross_check['directed_routes_checked'])
    for name, data in [('baseline', original), ('candidate', proposed)]:
        print(name, 'routes:', data['directed_routes'], 'none:', len(data['routes_returned_none']),
              'with blocked endpoints:', data['routes_with_blocked_endpoint'],
              'with non-clear segments:', len(data['routes_with_segment_not_clear_in_grid']))
    print('WROTE', plan_out, report_out, svg_out)
    if pairs or doors or outside or any(extra.values()):
        raise SystemExit('Candidate plan audit reported issues; inspect output.')


if __name__ == '__main__':
    main()

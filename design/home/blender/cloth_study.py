"""Separate bedding physics study; never modifies or overwrites the input scene.

The frozen result is a visual experiment, not a collision-certified asset.
Requires Blender 4.3 and the existing candidate produced by native_study.py.
"""
import argparse
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H
import soft

parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_rework_candidate.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
required = ('被子_试验', '床尾盖毯_试验', '床垫', '床架')
if not all(bpy.data.objects.get(name) for name in required):
    raise SystemExit('Expected the original native study candidate as input.')
for name in required[:2]:
    bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
# Reduce simulation memory without changing the saved particle visibility.
particles = [(m, m.show_viewport) for obj in bpy.data.objects for m in obj.modifiers if m.type == 'PARTICLE_SYSTEM']
for modifier, _ in particles:
    modifier.show_viewport = False
mattress, frame = (bpy.data.objects[name] for name in required[2:])
soft.make_collider(mattress, thick=.008)
soft.make_collider(frame, thick=.008)
col = bpy.data.collections['卧室家具']
x0, y0, x1, y1 = next(item['rect'] for item in H.PLAN['furniture']['bedroom'] if item['id'] == 'bed')
duvet = soft.grid('被子_物理', x0-.18, y0-.13, x1+.18, y1-.58, .86, .035, col,
                  bpy.data.materials['床品（浅粉）'], noise=.045, seed=22)
soft.make_cloth(duvet, mass=.32, stiff=8, bend=.06, shrink=-.02)
soft.simulate(60)
duvet = soft.freeze(duvet, solidify=.014, subd=1)
soft.make_collider(duvet, thick=.006)
throw = soft.grid('床尾盖毯_物理', x0-.15, y0+.16, x1+.15, y0+.66, .92, .04, col,
                  bpy.data.materials['针织盖毯（奶油白）'], noise=.028, seed=4)
soft.make_cloth(throw, mass=.30, stiff=8, bend=.08)
soft.simulate(45)
soft.freeze(throw, solidify=.01, subd=1)
for obj in (duvet, mattress, frame):
    soft.strip_collision(obj)
for modifier, visible in particles:
    modifier.show_viewport = visible
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

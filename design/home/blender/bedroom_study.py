"""Rebuild the bed textiles and grouping in a separate Blender study.

Blender 4.3 + PyYAML; this is not a full collision or human-clearance test.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H
import soft

parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_shared_space_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
bed = next(item['rect'] for item in H.PLAN['furniture']['bedroom'] if item['id'] == 'bed')
if bed != [5.1, 4.85, 6.9, 6.95]:
    raise SystemExit('Bed plan changed; the study must be refitted.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
col = bpy.data.collections['卧室家具']
remove = ('被子_物理', '床尾盖毯_物理', '床头枕_组合0', '床头枕_组合1', '小靠枕')
if any(bpy.data.objects.get(name) is None for name in remove):
    raise ValueError('Expected the original shared-space study bedding.')
roots = (('兔子.005', 5.35, 6.10, -.05, -.11),
         ('小熊.001', 5.75, 6.10, .04, .08),
         ('兔子.004', 6.28, 6.15, .08, -.05))
for name, x, y, _, _ in roots:
    ob = bpy.data.objects.get(name)
    if ob is None or ob.type != 'EMPTY' or abs(ob.location.x-x) > .001 or abs(ob.location.y-y) > .001:
        raise ValueError('Unexpected bed toy transform: ' + name)
mattress, frame, floor = (bpy.data.objects[name] for name in ('床垫', '床架', '卧室_地板'))
if any(m.type == 'COLLISION' for ob in (mattress, frame, floor) for m in ob.modifiers):
    raise ValueError('Expected source without existing mattress/frame/floor collision modifiers.')
for name in remove:
    bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
# Particle hair is disabled only in the viewport while calculating cloth, then restored.
particles = [(m, m.show_viewport) for obj in bpy.data.objects for m in obj.modifiers if m.type == 'PARTICLE_SYSTEM']
for modifier, _ in particles:
    modifier.show_viewport = False
scene = bpy.context.scene
old_frame, old_start, old_end = scene.frame_current, scene.frame_start, scene.frame_end
colliders = [(ob, soft.make_collider(ob, thick=.008)) for ob in (mattress, frame, floor)]
x0, y0, x1, y1 = bed
bedmat = bpy.data.materials['床品（浅粉）']
knit = bpy.data.materials['针织盖毯（奶油白）']
# Shorter drop and a floor collider avoid the previous candidate's long fabric
# penetrating the floor; other objects are not collision targets in this sim.
duvet = soft.grid('被子_床组试验', x0-.12, y0-.03, x1+.12, y1-.48, .70, .035,
                  col, bedmat, noise=.018, seed=22)
soft.make_cloth(duvet, mass=.32, stiff=12, bend=.08, shrink=0)
soft.simulate(35)
duvet = soft.freeze(duvet, solidify=.014, subd=1)
duvet_collision = soft.make_collider(duvet, thick=.006)
throw = soft.grid('床尾盖毯_床组试验', x0-.20, y0+.16, x1+.20, y0+.66, .64, .04,
                  col, knit, noise=.006, seed=4)
soft.make_cloth(throw, mass=.30, stiff=10, bend=.08)
soft.simulate(28)
soft.freeze(throw, solidify=.01, subd=1)
duvet.modifiers.remove(duvet_collision)
for obj, modifier in colliders:
    obj.modifiers.remove(modifier)
# A single pressure-inflated pillow shape is frozen, centred and duplicated;
# the copies remain independently editable meshes.
pillow = soft.pillow_blank('床头枕_床组试验0', (0, 0, 3.4), (.72, .52, .065), col,
                           bpy.data.materials['枕头（奶白）'], cuts=14)
soft.make_cloth(pillow, mass=.20, stiff=8, bend=.15, pressure=6, gravity=0)
soft.simulate(36)
pillow = soft.freeze(pillow, subd=1)
centre = sum((v.co for v in pillow.data.vertices), Vector()) / len(pillow.data.vertices)
pillow.data.transform(Matrix.Rotation(math.radians(-55), 4, 'X') @ Matrix.Translation(-centre))
pillow.location = (x0+.46, y1-.29, .74)
second = pillow.copy()
second.data = pillow.data.copy()
second.name = '床头枕_床组试验1'
col.objects.link(second)
second.location = (x1-.46, y1-.29, .74)
for name, _, _, dx, dy in roots:
    obj = bpy.data.objects[name]
    obj.location.x += dx
    obj.location.y += dy
scene.frame_start, scene.frame_end = old_start, old_end
scene.frame_set(old_frame)
for modifier, visible in particles:
    modifier.show_viewport = visible
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

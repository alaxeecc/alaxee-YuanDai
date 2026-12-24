"""Independent bedroom/living composition study based on the cloth lab.

Blender 4.3 + PyYAML. This is a draft; no human or object collision validation.
"""
import argparse
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H
import furniture as F

parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_cloth_lab.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))

def remove_required(names):
    objects = [bpy.data.objects.get(name) for name in names]
    if any(obj is None for obj in objects):
        raise ValueError('Expected cloth study with original cushions: ' + ', '.join(names))
    for obj in objects:
        bpy.data.objects.remove(obj, do_unlink=True)

bed = next(item['rect'] for item in H.PLAN['furniture']['bedroom'] if item['id'] == 'bed')
x0, y0, x1, y1 = bed
F.K.update({'box': H.box, 'col': bpy.data.collections['卧室家具'], 'hexcol': H.hexcol, 'CEIL': H.CEIL})
remove_required(['枕头_0', '枕头_1'])
for i, (a, b) in enumerate(((x0+.15, x0+.84), (x1-.84, x1-.15))):
    F.soft_box(f'床头枕_组合{i}', a, y1-.47, .54, b, y1-.19, 1.02,
               bpy.data.materials['枕头（奶白）'], round_=.11, subd=1)
# The bed toys previously sat 8 cm above the mattress. Move their parent roots,
# preserving all child transforms; further checks are needed for fur and overlaps.
for name in ('兔子.004', '兔子.005', '小熊.001'):
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != 'EMPTY':
        raise ValueError('Expected bed toy root: ' + name)
    obj.location.z -= .075

sofa = next(item['rect'] for item in H.PLAN['furniture']['living'] if item['id'] == 'sofa')
sx0, sy0, sx1, sy1 = sofa
F.K.update({'box': H.box, 'col': bpy.data.collections['客厅家具'], 'hexcol': H.hexcol, 'CEIL': H.CEIL})
# The old accessories belonged to the original sofa orientation. One heart
# cushion is outside the room; do not rotate it blindly into the new sofa.
remove_required(['沙发心形抱枕', '圆抱枕', '针织抱枕', '针织毯', '针织毯垂下'])
for i, (a, b) in enumerate(((sx0+.27, sx0+.67), (sx1-.67, sx1-.27))):
    F.soft_box(f'沙发抱枕_组合{i}', a, sy1-.54, .51, b, sy1-.38, .86,
               bpy.data.materials['床品（浅粉）'], round_=.075, subd=1)
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

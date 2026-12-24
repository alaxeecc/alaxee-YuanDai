"""Kitchen/entry layout study; writes an independent Blender scene.

Requires Blender 4.3 and PyYAML. The relocated fridge is not an opening door.
"""
import argparse, bpy, sys, math
from pathlib import Path
from mathutils import Matrix, Vector
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(HERE.parent)]
import build_home as H, furniture as F, rooms as R
import kitchen_layout_audit as layout
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_interior_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
if any(layout.audit_candidate(H.PLAN)):
    raise SystemExit('Candidate plan failed the approximate footprint audit.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
col=bpy.data.collections['开放式厨房家具']
# Move fridge as a rigid group: original faces east, candidate faces south.
fridge=[o for o in col.objects if o.name.startswith(('冰箱','冰箱门缝','冰箱把手','冰箱贴'))]
if len(fridge) != 7:
 raise ValueError('Expected exactly seven original fridge objects.')
old=Vector((.435,6.30,0));new=Vector((2.76,10.535,0))
M=Matrix.Translation(new) @ Matrix.Rotation(-math.pi/2,4,'Z') @ Matrix.Translation(-old)
for o in fridge:o.matrix_world=M @ o.matrix_world
# Rebuild shortened island and its own seats, lamps and accessories.
prefixes=('吧台柜体','吧台门','吧台把手','吧台竖条','吧台面','凳子坐垫','凳子腿','凳子踏脚','水果盘','苹果','橙子','马克杯','吊灯线','吊灯罩','吊灯泡')
if sum(o.name.startswith('凳子坐垫') for o in col.objects) != 2:
 raise ValueError('Expected two original kitchen stools.')
for o in list(col.objects):
 if o.name.startswith(prefixes):bpy.data.objects.remove(o,do_unlink=True)
for o in list(bpy.data.objects):
 if o.type=='LIGHT' and o.name.startswith('吧台吊灯'):bpy.data.objects.remove(o,do_unlink=True)
F.K.update({'box':H.box,'col':col,'hexcol':H.hexcol,'CEIL':H.CEIL,'mat_tile':H.mat_tile})
R.LAMPS.clear(); mats=R.mats();R.bar({'rect':[1.8,7.6,2.4,9.25], 'h':1.0},mats);H.add_lamps(R.LAMPS,bpy.data.collections['开放式厨房'])
# Separate the south stool from the other to ~67 cm centres, translating whole objects.
dg=bpy.context.evaluated_depsgraph_get()
for o in col.objects:
 if o.name.startswith(('凳子坐垫','凳子腿','凳子踏脚')):
  e=o.evaluated_get(dg); y=sum((e.matrix_world@Vector(v)).y for v in e.bound_box)/8
  if y<8.35:o.location.y-=.12
# Preserve the original kitchen camera for same-view comparison and add an
# optional wider diagnostic view from the living/kitchen threshold.
base = bpy.data.objects['kitchen_main']
camera = base.copy()
camera.data = base.data.copy()
camera.name = 'kitchen_layout'
camera.data.name = camera.name
base.users_collection[0].objects.link(camera)
camera.location = (3.70, 7.60, 1.55)
camera.rotation_euler = (Vector((1.35, 9.90, 1.10)) - camera.location).to_track_quat('-Z', 'Y').to_euler()
camera.data.lens = 22
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

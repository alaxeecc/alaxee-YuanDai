"""Create a separate closet door-swing study; Blender 4.3 + PyYAML."""
import argparse
from pathlib import Path
import bpy,sys
from mathutils import Vector
from mathutils import Matrix
root = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=root / 'design/home/export/yuandai_home_closet_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
 raise SystemExit('Refusing to overwrite an existing output or source.')
if not args.output.parent.is_dir():
 raise SystemExit('Output parent directory must already exist.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
if bpy.data.objects.get('衣帽间入门铰链_试验') is None or bpy.data.objects.get('衣柜门.003') is None:
 raise ValueError('Expected original closet study source.')
# Last leaf ends just before baseboard; preserve the hinge-side edge.
o=bpy.data.objects['衣柜门.003'];anchor=2.234;scale=(2.724-anchor)/(2.736-anchor)
o.matrix_world=Matrix.Translation((0,anchor,0)) @ Matrix.Diagonal((1,scale,1,1)) @ Matrix.Translation((0,-anchor,0)) @ o.matrix_world
# Move handles away from hinge edge on the two originally reversed leaves.
for i in (1,3):
 o=bpy.data.objects[f'衣柜把手.{i:03d}'];o.matrix_world=Matrix.Translation((0,.41 if i==1 else .40,0)) @ o.matrix_world
# Entry leaf inset from jambs and mounted toward the corridor side.
pivot=bpy.data.objects['衣帽间入门铰链_试验'];objects=[bpy.data.objects[n] for n in ('衣帽间门_门板','衣帽间门_把手','衣帽间门_把手2')]
# Detach temporarily to move pivot without moving the leaf.
for o in objects:
 w=o.matrix_world.copy();o.parent=None;o.matrix_world=w
pivot.location=(1.46,2.87,0);bpy.context.view_layer.update()
leaf=objects[0];leaf.matrix_world=Matrix.Translation((1.8,.05,0)) @ Matrix.Diagonal((.68/.72,1,1,1)) @ Matrix.Translation((-1.8,0,0)) @ leaf.matrix_world
for o in objects[1:]:o.matrix_world=Matrix.Translation((-.02,.05,0)) @ o.matrix_world
for o in objects:
 w=o.matrix_world.copy();o.parent=pivot;o.matrix_world=w
base=bpy.data.objects['closet_main']
cam=base.copy(); cam.data=base.data.copy(); cam.name='closet_entry_detail'; cam.data.name=cam.name
base.users_collection[0].objects.link(cam); cam.location=(2.73,1.45,1.55)
cam.rotation_euler=(Vector((1.50,2.82,1.10))-cam.location).to_track_quat('-Z','Y').to_euler(); cam.data.lens=18
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output)

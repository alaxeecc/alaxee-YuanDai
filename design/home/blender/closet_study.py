"""Editable closet and hall study based on the bedroom candidate; not a clearance certification."""
import argparse
import bpy,sys,math
from pathlib import Path
from mathutils import Matrix,Vector
p=Path(__file__).resolve().parents[3];sys.path.insert(0,str(p/'design/home/blender'))
parser=argparse.ArgumentParser()
parser.add_argument('--source',type=Path,default=p/'design/home/export/yuandai_home_bedroom_study.blend')
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve()==args.source.resolve(): raise SystemExit('Refusing to overwrite source or existing output.')
if not args.output.parent.is_dir(): raise SystemExit('Output parent directory must already exist.')
import build_home as H, furniture as F
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
col=bpy.data.collections['衣帽间家具'];hall=bpy.data.collections['玄关 / 走廊家具'];lights=H.collection('衣帽玄关空间灯_试验')
F.K.update({'box':H.box,'col':col,'hexcol':H.hexcol,'CEIL':H.CEIL})
# Reduce ottoman diameter and move it away from both cabinet fronts and mirror.
T=Matrix.Translation((2.20,1.75,0)) @ Matrix.Diagonal((.23/.28,.23/.28,1,1)) @ Matrix.Translation((-1.75,-1.05,0))
for o in col.objects:
 if o.name.startswith(('换鞋凳','凳脚')):o.matrix_world=T @ o.matrix_world
# Replace solid wardrobe with an actual carcass, shelf compartments and pivoted doors.
base=bpy.data.objects['衣柜'];bpy.data.objects.remove(base,do_unlink=True)
white=bpy.data.materials['白色烤漆'];cream=bpy.data.materials['吊柜（奶油白）'];gold=bpy.data.materials['金色'];
H.box('衣柜西墙背板_试验',.12,.70,.0,.145,2.74,2.40,white,col)
for k,y in enumerate((.70,1.205,1.715,2.225,2.715)):
 H.box(f'衣柜竖隔板_试验{k}',.145,y,0,.63,y+.025,2.40,white,col)
for k,z in enumerate((0.0,.40,.90,1.40,1.90,2.375)):
 H.box(f'衣柜横层板_试验{k}',.145,.70,z,.63,2.74,z+.025,white,col)
for i in range(4):
 suffix='' if i==0 else f'.{i:03d}';door=bpy.data.objects['衣柜门'+suffix];handle=bpy.data.objects['衣柜把手'+suffix]
 door.data.materials.clear();door.data.materials.append(cream)
 pivot=bpy.data.objects.new(f'衣柜门铰链_试验{i}',None);col.objects.link(pivot);pivot.location=(.65,.704+.51*i,0);pivot.empty_display_type='CIRCLE';pivot.empty_display_size=.05;bpy.context.view_layer.update()
 for ob in (door,handle):
  world=ob.matrix_world.copy();ob.parent=pivot;ob.matrix_world=world
# Add a small, varied set of folded fabric stacks on the new shelves.
cloth_mats = [bpy.data.materials[n] for n in ('衣服（奶白）', '衣服（樱花粉）', '衣服（燕麦）')]
for k, (bay, level, layers) in enumerate(((0,0,2),(0,2,1),(1,1,2),(1,3,1),(2,0,1),(2,2,2),(3,1,2),(3,3,1))):
 a = .70 + .51*bay
 z = (.425,.925,1.425,1.925)[level]
 for j in range(layers):
  F.soft_box(f'衣柜折叠衣物_试验{k}_{j}', .23,a+.08,z+j*.05,.53,a+.42,z+.045+j*.05,cloth_mats[(k+j)%3],round_=.018,subd=1)
# Replace overlapping planar/disk mirror faces with one continuous arch.
for n in ('全身镜面','全身镜拱顶'):
 bpy.data.objects.remove(bpy.data.objects[n],do_unlink=True)
cy,r,z0,zs=1.2,.33,.08,1.47
points=[(3.105,cy-r,z0),(3.105,cy+r,z0),(3.105,cy+r,zs)]
points += [(3.105,cy+r*math.cos(math.pi*i/32),zs+r*math.sin(math.pi*i/32)) for i in range(1,33)]
mesh=bpy.data.meshes.new('全身镜连续镜面_试验');mesh.from_pydata(points,[],[tuple(reversed(range(len(points))))]);mesh.materials.append(bpy.data.materials['镜子']);mesh.update()
obj=bpy.data.objects.new(mesh.name,mesh);col.objects.link(obj)
# closet access door is also editable but closed by default.
pivot=bpy.data.objects.new('衣帽间入门铰链_试验',None);bpy.data.collections['墙和窗'].objects.link(pivot);pivot.location=(1.4,2.8,0);pivot.empty_display_type='CIRCLE';pivot.empty_display_size=.08;bpy.context.view_layer.update()
for n in ('衣帽间门_门板','衣帽间门_把手','衣帽间门_把手2'):
 ob=bpy.data.objects[n];world=ob.matrix_world.copy();ob.parent=pivot;ob.matrix_world=world
# A restrained flush luminaire and an independently tagged broad hall fill.
diff=F._mat_glow('玄关柔光面板_试验','#fff1df',1.0)
H.box('玄关吸顶柔光面板_试验',1.49,3.95,2.765,1.81,4.75,2.78,diff,hall,bevel=.005)
ld=bpy.data.lights.new('玄关顶面光_试验','AREA');ld.shape='RECTANGLE';ld.size=.75;ld.size_y=1.15;ld.energy=12;ld.color=(1,.87,.75)
l=bpy.data.objects.new(ld.name,ld);l.location=(1.65,4.35,2.75);l['yuandai_study_day_energy']=30.;l.visible_glossy=False;lights.objects.link(l)
# Mirror-side task light, not a substitute for daylight or a physical illuminance design.
ld=bpy.data.lights.new('衣帽镜前光_试验','AREA');ld.shape='RECTANGLE';ld.size=.75;ld.size_y=.7;ld.energy=8;ld.color=(1,.90,.8)
l=bpy.data.objects.new(ld.name,ld);l.location=(2.45,1.2,2.7);l['yuandai_study_day_energy']=12.;l.visible_glossy=False;lights.objects.link(l)
base=bpy.data.objects['closet_main'];cam=base.copy();cam.data=base.data.copy();cam.name='closet_mirror';cam.data.name=cam.name;base.users_collection[0].objects.link(cam);cam.location=(1.12,1.86,1.52);cam.rotation_euler=(Vector((3.08,1.20,1.05))-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.lens=22
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()));print('SAVED',args.output)

"""Generate a non-final Blender study, without overwriting the source baseline.

Candidate: bedding, seating frame, window-side curtains and shared palette.
Its geometry is not yet approved for GLB or UE export.
"""
import sys, math, argparse
from pathlib import Path
import bpy
from mathutils import Vector
HERE = Path(__file__).resolve().parent
root = HERE.parents[2]
sys.path.insert(0, str(HERE))
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=root / 'design/home/export/yuandai_home_review.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
 raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
 raise SystemExit('Output parent directory must already exist.')
import build_home as H
import furniture as F
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
if bpy.data.objects.get('沙发一体环抱靠背_试验'):
 raise ValueError('Source is already a study; use the original dusk review baseline')
# Source scene stays intact. Changes below are a separate visual candidate.
def del_by_names(names):
 for o in list(bpy.data.objects):
  if any(o.name==n or (o.name.startswith(n+'.') and o.name[len(n)+1:].isdigit()) for n in names): bpy.data.objects.remove(o,do_unlink=True)
def mesh_obj(name, verts, faces, mat, col):
 m=bpy.data.meshes.new(name);m.from_pydata(verts,[],faces);m.update();m.materials.append(mat)
 for face in m.polygons:face.use_smooth=True
 obj=bpy.data.objects.new(name,m);col.objects.link(obj);return obj
# Adjust shared large surfaces, keeping a distinctly soft pink palette.
for name, color in {'墙（奶油粉）':'#f0dfdb','沙发（羊羔绒奶粉）':'#edc8cd','床品（浅粉）':'#f3d8db'}.items():
 m=bpy.data.materials.get(name)
 if m and m.use_nodes:
  bs=m.node_tree.nodes.get('Principled BSDF')
  if bs and not bs.inputs['Base Color'].is_linked: bs.inputs['Base Color'].default_value=H.hexcol(color)
# Shared warmer, less orange wood. The procedural textures remain editable in Blender.
floor = bpy.data.materials['木地板'].node_tree.nodes.get('Brick Texture')
for socket, color in {'Color1':'#d6b79f','Color2':'#cba78e','Mortar':'#ab8875'}.items():
 floor.inputs[socket].default_value=H.hexcol(color)
# Add one restrained fabric layer at each end of both window walls; the existing
# white sheers, main opening and window fittings remain untouched.
for room,lo,hi in (('卧室',2.6,7.0),('客厅',7.0,11.0)):
 col=bpy.data.collections[room+'家具']
 F.K.update({'box':H.box,'col':col,'hexcol':H.hexcol,'CEIL':H.CEIL})
 fabric=F._mat('垂帘（暖白亚麻）','#e8d9cf',rough=.88,sheen=.35)
 for label,(a,b) in (('南',(lo+.07,lo+.34)),('北',(hi-.34,hi-.07))):
  curtain=F.drape(f'{room}_侧帘_{label}',a,b,2.76,.025,fabric,folds=4,depth=.045,along='y',flare=1.04)
  curtain.location.x=7.48
# Loft one continuous U-shaped upholstered sofa frame. Geometry in plan metres.
col=bpy.data.collections['客厅家具']; mat=bpy.data.materials['沙发（羊羔绒奶粉）']
del_by_names(['沙发底座','沙发靠背','沙发扶手','沙发坐垫','沙发靠垫','沙发脚'])
F.K.update({'box':H.box,'col':col,'hexcol':H.hexcol,'CEIL':H.CEIL})
sofa = next(item for item in H.PLAN['furniture']['living'] if item['id'] == 'sofa')
x0,y0,x1,y1=sofa['rect']
# The north exterior wall extends inward from the plan centreline.
y1 -= H.OUTER_T / 2
if x1-x0 < 1.8 or y1-y0 < .75:
 raise ValueError('Sofa footprint is too small for this study')
F.soft_box('沙发底座_试验',x0+.04,y0+.04,.10,x1-.04,y1-.08,.38,mat,round_=.10,subd=1)
points=[]
for i in range(9):points.append((x0+.14,y0+.13+(y1-.30-(y0+.13))*i/8))
for i in range(1,9):
 a=math.pi-i*math.pi/16;points.append((x0+.30+.16*math.cos(a),y1-.30+.16*math.sin(a)))
for i in range(1,17):points.append((x0+.30+(x1-x0-.60)*i/16,y1-.14))
for i in range(1,9):
 a=math.pi/2-i*math.pi/16;points.append((x1-.30+.16*math.cos(a),y1-.30+.16*math.sin(a)))
for i in range(1,9):points.append((x1-.14,y1-.30-(y1-.30-(y0+.13))*i/8))
verts=[]; ring=16
for i,(x,y) in enumerate(points):
 prev=Vector(points[max(0,i-1)]);nxt=Vector(points[min(len(points)-1,i+1)]); tangent=(nxt-prev).normalized(); normal=Vector((-tangent.y,tangent.x))
 top=.62+.24*min(1,max(0,(y-(y0+.15))/.55));bot=.26;mid=(top+bot)/2;rad=(top-bot)/2
 for j in range(ring):
  a=2*math.pi*j/ring;verts.append((x+normal.x*.12*math.cos(a),y+normal.y*.12*math.cos(a),mid+rad*math.sin(a)))
faces=[]
for i in range(len(points)-1):
 for j in range(ring):faces.append((i*ring+j,i*ring+(j+1)%ring,(i+1)*ring+(j+1)%ring,(i+1)*ring+j))
faces+=[tuple(reversed(range(ring))),tuple((len(points)-1)*ring+j for j in range(ring))]
mesh_obj('沙发一体环抱靠背_试验',verts,faces,mat,col)
middle=(x0+x1)/2
for i,(a,b) in enumerate(((x0+.20,middle-.01),(middle+.01,x1-.20))):
 F.soft_box(f'沙发坐垫_试验{i}',a,y0+.10,.365,b,y1-.23,.53,mat,round_=.08,subd=1)
 F.soft_box(f'沙发靠垫_试验{i}',a+.025,y1-.29,.50,b-.025,y1-.15,.82,mat,round_=.065,subd=1)
for x in (x0+.15,x1-.15):
 for y in (y0+.15,y1-.20):F.cylinder('沙发矮脚_试验',(x,y,0),.024,.10,bpy.data.materials['浅木色'],seg=12)
# Bed covering: continuous quad surface with controlled drape and softened folds;
# keeps mattress, pillows, canopy, toys and room spatial data unchanged.
col=bpy.data.collections['卧室家具']; bedmat=bpy.data.materials['床品（浅粉）']; knit=bpy.data.materials['针织盖毯（奶油白）']
del_by_names(['被子','床尾盖毯'])
bed = next(item for item in H.PLAN['furniture']['bedroom'] if item['id'] == 'bed')
x0,y0,x1,y1=bed['rect']
if x1-x0 < 1.4 or y1-y0 < 1.8:
 raise ValueError('Bed footprint is too small for this study')
def smooth(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
def height(x,y):
 edge=max(smooth((x0+.02-x)/.18),smooth((x-(x1-.02))/.18),smooth((y0+.05-y)/.13))
 roll=0.018*math.sin((y-y0)*9+math.sin((x-x0)*3))*math.exp(-edge*1.5)
 bulge=.028*math.sin(math.pi*max(0,min(1,(x-x0)/(x1-x0))))
 return .555+bulge+roll-.23*edge
def cloth(name,xa,xb,ya,yb,nx,ny,mat,offset=0):
 verts=[]
 for j in range(ny+1):
  y=ya+(yb-ya)*j/ny
  for i in range(nx+1):
   x=xa+(xb-xa)*i/nx
   z=height(x,y)+offset
   if offset:z+=.012*math.sin((x-xa)*13+(y-ya)*7)
   verts.append((x,y,z))
 faces=[]
 for j in range(ny):
  for i in range(nx):
   a=j*(nx+1)+i;faces.append((a,a+1,a+nx+2,a+nx+1))
 ob=mesh_obj(name,verts,faces,mat,col); mod=ob.modifiers.new('布料厚度','SOLIDIFY');mod.thickness=.012;mod.offset=-1
 sub=ob.modifiers.new('柔和曲面','SUBSURF');sub.levels=1;sub.render_levels=1
 return ob
cloth('被子_试验',x0-.16,x1+.16,y0-.08,y1-.60,68,64,bedmat)
cloth('床尾盖毯_试验',x0-.14,x1+.14,y0+.14,y0+.62,68,24,knit,.025)
# Daytime task/ambient lighting for the windowless closet and deeper interior.
# Saved at zero in this dusk file. review_home.py applies the tagged energies
# only when generating a separate daytime study; nighttime remains unchanged.
light_col = H.collection('样板日间分区光')
for room, factor in (('closet', 1.0), ('hall', .7), ('kitchen', .65)):
 original = bpy.data.objects[f'吸顶暖光_{room}']
 ob = original.copy()
 ob.data = original.data.copy()
 ob.name = f'样板日间补光_{room}'
 ob.data.name = ob.name
 ob['yuandai_study_day_energy'] = float(original.data.energy * factor)
 ob.data.energy = 0
 light_col.objects.link(ob)
# Candidate-only human-height composition: show bed and window together.
# It is not yet the shared production/web camera.
camera=bpy.data.objects['bedroom_main']
camera.location=(3.47, 3.87, 1.48)
target=Vector((6.15,5.45,1.05))
camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.lens=22
bpy.context.scene.camera=camera
# Open on the candidate camera in material preview rather than the default
# all-grey solid mode. It remains possible to switch to solid for speed.
for screen in bpy.data.screens:
 if screen.name == 'Layout':
  for area in screen.areas:
   if area.type == 'VIEW_3D':
    view=area.spaces.active
    view.shading.type='MATERIAL'
    view.shading.use_scene_lights=True
    view.shading.use_scene_world=True
    view.region_3d.view_perspective='CAMERA'
out=args.output.resolve()
bpy.ops.wm.save_as_mainfile(filepath=str(out));print('SAVED',out,flush=True)

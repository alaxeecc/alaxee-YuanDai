"""A shared-space study, generated as a separate Blender scene.

Fitted to the current plan; requires Blender 4.3 and PyYAML. The AI-generated
art image is a packed, replaceable asset, not a final approved design.
"""
import argparse
import bpy
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H, furniture as F
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_fridge_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
sofa = next(i for i in H.PLAN['furniture']['living'] if i['id'] == 'sofa')
table = next(i for i in H.PLAN['furniture']['living'] if i['id'] == 'coffee_table')
if sofa['rect'] != [4.5, 10.05, 6.7, 11.0] or table['circle'] != [5.6, 9.1, .45]:
    raise SystemExit('Plan changed; shared-space study must be refitted.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
living=bpy.data.collections['客厅家具'];hall=bpy.data.collections['玄关 / 走廊家具']
F.K.update({'box':H.box,'col':living,'hexcol':H.hexcol,'CEIL':H.CEIL})
# Remove embedded artwork and the existing bulky pedestal table, leaving tabletop contents.
required = ('客厅大画_框', '茶几面', '茶几金边', '茶几底座', '冰箱上门_铰链_试验')
if not all(bpy.data.objects.get(name) for name in required):
 raise ValueError('Expected the fridge-study source with original table and artwork.')
for ob in list(living.objects):
 if ob.name.startswith(('客厅大画_', '茶几面', '茶几金边','茶几底座')): bpy.data.objects.remove(ob,do_unlink=True)
plaster=H.mat_basic('公共区（柔暖石灰漆）_试验','#e9d9d1',rough=.95)
frame=H.mat_basic('画框（柔雾浅木）_试验','#c6aa94',rough=.65)
H.box('客厅北墙整体面层_试验',3.26,10.861,.11,7.43,10.877,2.66,plaster,living)
# Low-profile continuation on the hall wall, beyond the bedroom door opening.
H.box('玄关过渡墙面层_试验',3.122,4.68,.11,3.136,6.90,2.66,plaster,hall)
# Existing picture was mostly embedded in the 10.88m wall; new frame stands in front.
H.box('客厅画框_试验',4.91,10.831,1.28,6.29,10.860,2.34,frame,living,bevel=.004)
mat=bpy.data.materials.new('客厅江色画布_试验');mat.use_nodes=True
bs=mat.node_tree.nodes.get('Principled BSDF');bs.inputs['Roughness'].default_value=.92
tex=mat.node_tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(ROOT/'design/home/textures/living_river_art.png'),check_existing=True);tex.image.pack();mat.node_tree.links.new(tex.outputs['Color'],bs.inputs['Base Color'])
H.plane('客厅江色画布_试验',[(4.97,10.827,1.34),(6.23,10.827,1.34),(6.23,10.827,2.28),(4.97,10.827,2.28)],mat,living,uv=[(0,0),(1,0),(1,1),(0,1)])
# An oval, lighter-legged table improves the sofa-to-table spacing at unchanged centre.
wood=H.mat_basic('茶几（浅暖木）_试验','#c8ad9a',rough=.72)
top=F.cylinder('客厅椭圆茶几_试验',(0,0,.365),1,.035,bpy.data.materials['台面（白色石英石）'],seg=64)
for v in top.data.vertices: v.co.x=5.6+v.co.x*.55;v.co.y=9.1+v.co.y*.35
bevel=top.modifiers.new('柔和边缘','BEVEL');bevel.width=.009;bevel.segments=3
for i,(x,y) in enumerate(((5.26,8.92),(5.26,9.28),(5.94,8.92),(5.94,9.28))): F.cylinder(f'客厅茶几木腿_试验{i}',(x,y,.01),.028,.355,wood,seg=16)
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

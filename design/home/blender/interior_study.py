"""Interior study from the composition scene; not a production asset.

Requires Blender 4.3 and PyYAML. Output must not already exist.
"""
import argparse, sys
from pathlib import Path
import bpy
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H, furniture as F
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_composition_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
# This geometry is fitted to the current plan, and is not portable to another plan.
expected = {'coat_rack': [0.4, 5.55, 0.22], 'wardrobe_s': [0.05, 0.05, 2.6, 0.65],
            'counter_w': [0.05, 6.6, 0.65, 10.4]}
seen = set()
for group in H.PLAN['furniture'].values():
    for item in group:
        if item['id'] in expected:
            seen.add(item['id'])
            if item.get('circle', item.get('rect')) != expected[item['id']]:
                raise SystemExit('Plan changed: interior study must be refitted.')
if seen != set(expected):
    raise SystemExit('Plan is missing furniture: interior study must be refitted.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
hall=bpy.data.collections['玄关 / 走廊家具']; closet=bpy.data.collections['衣帽间家具']; kitchen=bpy.data.collections['开放式厨房家具']; lamps=H.collection('内区灯光_试验')
for name in ['衣帽架底座','衣帽架杆','挂钩','挂钩.001','挂钩.002','挂钩.003','挂着的大衣','草帽帽檐','草帽帽顶','帽子丝带']:
 o=bpy.data.objects.get(name)
 if not o: raise ValueError(name)
 bpy.data.objects.remove(o,do_unlink=True)
cream=bpy.data.materials['吊柜（奶油白）'];gold=bpy.data.materials['金色把手']; coat=bpy.data.materials['大衣（奶粉）']
H.box('玄关壁挂背板_试验',.122,5.12,.60,.15,5.82,1.91,cream,hall,bevel=.006)
H.box('玄关壁挂搁板_试验',.15,5.12,1.86,.32,5.82,1.90,cream,hall,bevel=.004)
F.K.update({'box':H.box,'col':hall,'hexcol':H.hexcol,'CEIL':H.CEIL})
for y in (5.25,5.47,5.69):
 peg=F.cylinder('玄关壁挂钩_试验',(0,0,0),.018,.07,gold,seg=12);peg.rotation_euler[1]=1.57079632679;peg.location=(.15,y,1.69)
# A thin coat silhouette hangs close to the wall; it does not imply a door-clearance check.
outline=[(5.35,1.61),(5.27,1.55),(5.21,1.40),(5.27,1.35),(5.30,1.40),(5.30,.78),(5.62,.78),(5.62,1.40),(5.65,1.35),(5.71,1.40),(5.65,1.55),(5.57,1.61)]
verts=[(x,y,z) for x in (.18,.25) for y,z in outline];n=len(outline);faces=[tuple(reversed(range(n))),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
me=bpy.data.meshes.new('玄关壁挂外套_试验');me.from_pydata(verts,[],faces);me.materials.append(coat);me.update();ob=bpy.data.objects.new(me.name,me);hall.objects.link(ob);m=ob.modifiers.new('外套柔边','BEVEL');m.width=.014;m.segments=3
# Wardrobe lights fit under the upper shelves, aimed down at garments.
F.K['col']=closet; diffuser=F._mat_glow('柔白灯带_试验','#fff1dd',1.1)
for i,(a,b) in enumerate(((.19,1.30),(1.42,2.53))):
 H.box(f'衣帽间柜内灯带_试验{i}',a,.53,1.955,b,.56,1.965,diffuser,closet)
 ld=bpy.data.lights.new(f'衣帽间柜内照明_试验{i}','AREA');ld.shape='RECTANGLE';ld.size=b-a;ld.size_y=.12;ld.energy=8;ld.color=(1.0,.86,.72)
 obj=bpy.data.objects.new(ld.name,ld);obj.location=((a+b)/2,.54,1.94);obj['yuandai_study_day_energy']=12.;obj.visible_glossy=False;lamps.objects.link(obj)
# Replace isolated point lamps with long under-cabinet lights.
for name in ('柜下灯','柜下灯.001'):
 bpy.data.objects.remove(bpy.data.objects[name],do_unlink=True)
for i,(a,b) in enumerate(((6.68,8.25),(9.23,10.80))):
 H.box(f'厨房柜下灯带_试验{i}',.38,a,1.425,.41,b,1.435,diffuser,kitchen)
 ld=bpy.data.lights.new(f'厨房柜下照明_试验{i}','AREA');ld.shape='RECTANGLE';ld.size=.13;ld.size_y=b-a;ld.energy=9;ld.color=(1,.87,.75)
 obj=bpy.data.objects.new(ld.name,ld);obj.location=(.40,(a+b)/2,1.41);obj['yuandai_study_day_energy']=12.;obj.visible_glossy=False;lamps.objects.link(obj)
# Inset backsplash unifies two work surfaces; does not change the countertop footprint.
backsplash=F._mat('厨房挡水板（暖瓷）_试验','#e7d7ce',rough=.48)
H.box('厨房西侧挡水板_试验',.121,6.61,.905,.126,10.87,1.43,backsplash,kitchen)
H.box('厨房北侧挡水板_试验',.73,10.874,.905,2.41,10.879,1.43,backsplash,kitchen)
# These properties are consumed only by review_home.py's daytime rendering.
# The saved dusk lighting is not a full day/night controller.
bpy.context.scene['yuandai_study_sun_energy_factor'] = .4
bpy.context.scene['yuandai_study_sun_angle_degrees'] = 8.0
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

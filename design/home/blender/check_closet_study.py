"""Limited sampled door-panel AABB checks; not a human or collision certification."""
import bpy,math,sys
from pathlib import Path
from mathutils import Vector
path = Path(sys.argv[sys.argv.index('--')+1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path));dg=bpy.context.evaluated_depsgraph_get()
def bound(o):
 e=o.evaluated_get(dg); p=[e.matrix_world@Vector(v) for v in e.bound_box];return [(min(x[k] for x in p),max(x[k] for x in p)) for k in range(3)]
def hit(a,b):return all(min(x[1],y[1])-max(x[0],y[0])>.001 for x,y in zip(a,b))
leaves=[bpy.data.objects['衣柜门'+('' if i==0 else f'.{i:03d}')] for i in range(4)]
pivots=[bpy.data.objects[f'衣柜门铰链_试验{i}'] for i in range(4)]
door=bpy.data.objects['衣帽间门_门板']; dp=bpy.data.objects['衣帽间入门铰链_试验']
fixtures=[o for o in bpy.data.collections['衣帽间家具'].objects if o.type=='MESH' and (o.name.startswith(('换鞋凳','凳脚','衣柜侧板','衣柜背板','衣柜层板','全身镜')))]
for mode in ('closet','entrance'):
 hits={}
 for ang in range(0,91,5):
  for pi in pivots:pi.rotation_euler.z=-math.radians(ang) if mode=='closet' else 0
  dp.rotation_euler.z=math.radians(ang) if mode=='entrance' else 0
  bpy.context.view_layer.update()
  moving=leaves if mode=='closet' else [door]
  for o in moving:
   for other in fixtures+(leaves if mode=='entrance' else [door]):
    if o!=other and hit(bound(o),bound(other)):hits.setdefault((o.name,other.name),[]).append(ang)
  if mode=='closet':
   for i,a in enumerate(leaves):
    for b in leaves[i+1:]:
     if hit(bound(a),bound(b)):hits.setdefault((a.name,b.name),[]).append(ang)
 print(mode,'hits',len(hits))
 for pair,angles in hits.items(): print(pair,min(angles),max(angles))
 assert not hits, (mode, hits)

assert bpy.data.objects['closet_mirror'].type == 'CAMERA'
assert bpy.data.objects['全身镜连续镜面_试验'].type == 'MESH'
assert bpy.data.objects.get('衣柜') is None
print('OK: sampled panel AABBs only; no handles, walls, human or continuous collision certification')

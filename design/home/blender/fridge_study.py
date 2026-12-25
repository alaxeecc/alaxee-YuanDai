"""Replace the study fridge with an editable two-door Blender study.

The doors are manually rotatable empties, not a physics simulation or a real
appliance specification. Requires Blender 4.3 and PyYAML.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H
import furniture as F

parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_layout_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite an existing file or source.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
col = bpy.data.collections['开放式厨房家具']
old = [o for o in col.objects if o.name.startswith('冰箱')]
if len(old) != 7 or bpy.data.objects.get('冰箱上门_铰链_试验'):
    raise ValueError('Expected the original seven-part layout-study fridge.')
for ob in old:
    bpy.data.objects.remove(ob, do_unlink=True)
F.K.update({'box': H.box, 'col': col, 'hexcol': H.hexcol, 'CEIL': H.CEIL})
pink = bpy.data.materials['复古冰箱（樱花粉）']
white = bpy.data.materials['白色烤漆']
gold = bpy.data.materials['金色']
# The assembly is shifted south by 5 cm from the prior layout to create more
# space behind it. The resulting gap still needs a real appliance specification.
for name, x0, y0, z0, x1, y1, z1, mat in (
    ('侧壁左', 2.48, 10.26, .02, 2.53, 10.80, 1.78, pink),
    ('侧壁右', 2.99, 10.26, .02, 3.04, 10.80, 1.78, pink),
    ('后壁', 2.53, 10.75, .02, 2.99, 10.80, 1.78, white),
    ('底板', 2.53, 10.26, .02, 2.99, 10.80, .07, white),
    ('顶板', 2.53, 10.26, 1.73, 2.99, 10.80, 1.78, white),
    ('分隔板', 2.53, 10.26, 1.14, 2.99, 10.80, 1.16, white),
    ('中横框', 2.48, 10.24, 1.14, 3.04, 10.26, 1.16, pink),
    ('左内衬', 2.53, 10.26, .07, 2.54, 10.75, 1.73, white),
    ('右内衬', 2.98, 10.26, .07, 2.99, 10.75, 1.73, white),
):
    H.box('冰箱柜体_' + name + '_试验', x0, y0, z0, x1, y1, z1, mat, col, bevel=.004)
for i, z in enumerate((.40, .73, 1.43)):
    H.box(f'冰箱层架_试验{i}', 2.54, 10.30, z, 2.98, 10.74, z+.025, white, col, bevel=.003)

for label, z0, z1, h0, h1 in (('下', .03, 1.14, .73, 1.04), ('上', 1.16, 1.77, 1.30, 1.60)):
    hinge = bpy.data.objects.new('冰箱' + label + '门_铰链_试验', None)
    col.objects.link(hinge)
    hinge.location = (2.48, 10.17, 0)
    hinge.empty_display_type = 'CIRCLE'
    hinge.empty_display_size = .08
    hinge['说明'] = '绕 Z 轴旋转 0 到 -90 度，样板手动控制，未做碰撞约束'
    bpy.context.view_layer.update()
    panel = F.soft_box('冰箱' + label + '门_试验', 2.48, 10.17, z0, 3.04, 10.235, z1,
                       pink, round_=.03, subd=1)
    liner = H.box('冰箱' + label + '门内衬_试验', 2.50, 10.235, z0+.025, 3.02, 10.26, z1-.025,
                  white, col, bevel=.006)
    handle = H.box('冰箱' + label + '门把手_试验', 2.94, 10.14, h0, 2.97, 10.17, h1,
                   gold, col, bevel=.006)
    for obj in (panel, liner, handle):
        world = obj.matrix_world.copy()
        obj.parent = hinge
        obj.matrix_world = world
    # The small interior light is driven by this door's angle, and is dark when
    # closed. It is an artistic preview, not a measured appliance lamp.
    lamp = bpy.data.lights.new('冰箱' + label + '门内灯_试验', 'POINT')
    lamp.energy = 0
    lamp.shadow_soft_size = .08
    lamp.color = (1, .90, .78)
    light = bpy.data.objects.new(lamp.name, lamp)
    light.location = (2.76, 10.44, .92 if label == '下' else 1.45)
    light.visible_glossy = False
    col.objects.link(light)
    driver = lamp.driver_add('energy').driver
    driver.type = 'SCRIPTED'
    variable = driver.variables.new()
    variable.name = 'angle'
    variable.type = 'SINGLE_PROP'
    variable.targets[0].id = hinge
    variable.targets[0].data_path = 'rotation_euler[2]'
    driver.expression = 'min(2.0,max(0.0,-angle*3.0))'

# New inspection view; the original layout and six room cameras are unchanged.
base = bpy.data.objects['kitchen_main']
camera = base.copy()
camera.data = base.data.copy()
camera.name = 'kitchen_fridge'
camera.data.name = camera.name
base.users_collection[0].objects.link(camera)
camera.location = (3.85, 8.80, 1.55)
camera.rotation_euler = (Vector((2.76, 10.50, .95)) - camera.location).to_track_quat('-Z', 'Y').to_euler()
camera.data.lens = 25
bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output, flush=True)

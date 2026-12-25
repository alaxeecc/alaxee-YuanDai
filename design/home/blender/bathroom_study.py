"""Inward-opening shower panel and retractable privacy shade as an isolated Blender study.

The proposed geometry is conceptual, not product, waterproofing or accessibility certification.
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_home as H

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, default=ROOT / 'design/home/export/yuandai_home_closet_doors_study.blend')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
if args.output.exists() or args.output.resolve() == args.source.resolve():
    raise SystemExit('Refusing to overwrite source or existing output.')
if not args.output.parent.is_dir():
    raise SystemExit('Output parent directory must already exist.')
bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
col = bpy.data.collections['景观浴室家具']
old_east = bpy.data.objects['淋浴玻璃_东']
old_handle = bpy.data.objects['淋浴门把手']
if old_east.parent or old_handle.parent or '淋浴门扇_试验' in bpy.data.objects:
    raise ValueError('Expected the original, unmodified shower.')
glass = old_east.data.materials[0]
gold = bpy.data.materials['金色']
for ob in (old_east, old_handle):
    bpy.data.objects.remove(ob, do_unlink=True)

# The east return has a short fixed panel and an inward-opening leaf. The
# selected pivot clears the fixed panel while retaining the north-side glass.
fixed = H.box('淋浴东侧固定玻璃_试验', 4.454, .12, .035, 4.460, .43, 1.965, glass, col)
fixed.visible_shadow = False
pivot = bpy.data.objects.new('淋浴门铰链_试验', None)
col.objects.link(pivot)
pivot.location = (4.454, .43, 0)
pivot.empty_display_type = 'CIRCLE'
pivot.empty_display_size = .12
pivot['max_open_degrees'] = 90.0
bpy.context.view_layer.update()
leaf = H.box('淋浴门扇_试验', 4.454, .43, .035, 4.460, 1.25, 1.965, glass, col)
leaf.visible_shadow = False
handle = H.box('淋浴门把手_试验', 4.460, 1.18, .95, 4.492, 1.198, 1.25, gold, col, bevel=.003)
for obj in (leaf, handle):
    world = obj.matrix_world.copy()
    obj.parent = pivot
    obj.matrix_world = world

# Place the existing bathroom entry leaf on a right-side pivot, opening into
# the bathroom as in the baseline plan. Simplified hinge and frame only.
entry_parts = [bpy.data.objects[name] for name in (
    '浴室门（从卧室进）_门板', '浴室门（从卧室进）_把手', '浴室门（从卧室进）_把手2')]
if any(part.parent for part in entry_parts):
    raise ValueError('Expected original static bathroom entry door.')
entry_pivot = bpy.data.objects.new('浴室入门铰链_试验', None)
bpy.data.collections['墙和窗'].objects.link(entry_pivot)
entry_pivot.location = (5.14, 2.53, 0)
entry_pivot.empty_display_type = 'CIRCLE'
entry_pivot.empty_display_size = .1
bpy.context.view_layer.update()
entry_parts[0].matrix_world = (Matrix.Translation((4.8, -.05, 0)) @
    Matrix.Diagonal((.68/.72, 1, 1, 1)) @ Matrix.Translation((-4.8, 0, 0)) @ entry_parts[0].matrix_world)
for part in entry_parts[1:]:
    part.matrix_world = Matrix.Translation((-.56, -.05, 0)) @ part.matrix_world
for part in entry_parts:
    world = part.matrix_world.copy()
    part.parent = entry_pivot
    part.matrix_world = world

# Opaque conceptual shade behind the existing end sheers; shape key retracts by default.
shade_mat = H.mat_basic('浴室遮挡帘_试验', '#e9e1d8', rough=.8)
shade = H.plane('浴室遮挡帘_试验', [(7.49, .14, 2.64), (7.49, 2.52, 2.64),
                                 (7.49, 2.52, 2.69), (7.49, .14, 2.69)], shade_mat, col)
shade.shape_key_add(name='收起')
lowered = shade.shape_key_add(name='放下')
lowered.data[0].co.z = .55
lowered.data[1].co.z = .55
H.box('浴室遮挡帘盒_试验', 7.465, .13, 2.68, 7.515, 2.53, 2.74,
      bpy.data.materials['白色烤漆'], col)
# A conceptual switched fill makes the closed-shade preview usable. It is not
# an illuminance calculation, luminaire specification or electrical design.
light = bpy.data.lights.new('浴室遮挡补光_试验', 'AREA')
light.shape = 'RECTANGLE'
light.size = 1.2
light.size_y = .8
light.color = (1.0, .91, .82)
light.energy = 0
obj = bpy.data.objects.new(light.name, light)
obj.location = (5.8, 1.30, 2.69)
obj.visible_glossy = False
col.objects.link(obj)
driver = light.driver_add('energy').driver
var = driver.variables.new()
var.name = 'lowered'
var.targets[0].id_type = 'KEY'
var.targets[0].id = shade.data.shape_keys
var.targets[0].data_path = 'key_blocks["放下"].value'
bpy.context.scene['yuandai_bath_fill_factor'] = 1.0
factor = driver.variables.new()
factor.name = 'factor'
factor.targets[0].id_type = 'SCENE'
factor.targets[0].id = bpy.context.scene
factor.targets[0].data_path = '["yuandai_bath_fill_factor"]'
driver.expression = '55 * lowered * factor'

base = bpy.data.objects['bath_main']
cam = base.copy()
cam.data = base.data.copy()
cam.name = 'bath_entry_detail'
cam.data.name = cam.name
base.users_collection[0].objects.link(cam)
cam.location = (4.78, 3.43, 1.55)
cam.rotation_euler = (Vector((4.4, 1.35, 1.0)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
cam.data.lens = 20

bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
print('SAVED', args.output)

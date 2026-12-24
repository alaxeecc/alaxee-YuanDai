"""Structural checks for the interior draft, not visual or collision approval."""
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
dg = bpy.context.evaluated_depsgraph_get()

def bounds(name):
    obj = bpy.data.objects[name].evaluated_get(dg)
    assert obj.type == 'MESH', name
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    assert all(math.isfinite(v) for p in points for v in p), name
    return tuple(min(p[i] for p in points) for i in range(3)), tuple(max(p[i] for p in points) for i in range(3))

for name in ('玄关壁挂背板_试验', '玄关壁挂搁板_试验', '玄关壁挂外套_试验'):
    low, high = bounds(name)
    assert .12 <= low[0] and high[0] <= .33 and 5.11 <= low[1] < high[1] <= 5.83, (name, low, high)
assert bpy.data.objects.get('衣帽架底座') is None
for prefix, energy, day in (('衣帽间柜内照明_试验', 8, 12), ('厨房柜下照明_试验', 9, 12)):
    for i in range(2):
        light = bpy.data.objects[prefix + str(i)]
        assert light.type == 'LIGHT' and light.data.type == 'AREA'
        assert light.data.energy == energy and light['yuandai_study_day_energy'] == day
for name in ('衣帽间柜内灯带_试验0', '衣帽间柜内灯带_试验1',
             '厨房柜下灯带_试验0', '厨房柜下灯带_试验1',
             '厨房西侧挡水板_试验', '厨房北侧挡水板_试验'):
    bounds(name)
scene = bpy.context.scene
assert scene['yuandai_study_sun_energy_factor'] == .4
assert scene['yuandai_study_sun_angle_degrees'] == 8
for name in ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main'):
    assert bpy.data.objects[name].type == 'CAMERA'
assert any(m.type == 'PARTICLE_SYSTEM' and m.show_render for obj in bpy.data.objects for m in obj.modifiers)
assert any(image.packed_file for image in bpy.data.images)
print('OK: wall fixture bounds, task lights, study sun, six cameras, fur and packed image')
print('Does not verify door swings, human clearance, intersection, illuminance or visual quality.')

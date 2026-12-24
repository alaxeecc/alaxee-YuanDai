"""Verify the packed six-camera Blender review file in Blender 4.3.

    blender -b -P design/home/blender/check_review.py -- design/home/export/yuandai_home_review.blend

This checks review-file structure, not visual quality, performance or UE compatibility.
"""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_home as home
from review_home import CAMERAS

path = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(path))
for name in CAMERAS:
    camera = bpy.data.objects.get(name)
    assert camera is not None and camera.type == 'CAMERA', name
    expected = home.CAMERAS[name]
    assert (camera.location - Vector(expected['loc'])).length < 1e-4, name
    assert abs(camera.data.lens - expected['lens']) < 1e-4, name
    direction = camera.rotation_euler.to_quaternion() @ Vector((0, 0, -1))
    expected_direction = (Vector(expected['look']) - Vector(expected['loc'])).normalized()
    assert direction.dot(expected_direction) > .99999, name
assert bpy.context.scene.camera.name == 'bedroom_main'
sky = bpy.data.materials['窗外江景']
images = [node.image for node in sky.node_tree.nodes if node.type == 'TEX_IMAGE']
assert len(images) == 1 and images[0] is not None and images[0].packed_file, 'sky not packed'
fur = sum(mod.type == 'PARTICLE_SYSTEM' and mod.show_render for obj in bpy.data.objects for mod in obj.modifiers)
assert fur > 0, 'original renderable particle fur missing'
print(f'OK: {len(CAMERAS)} cameras, packed sky, {fur} renderable particle systems')

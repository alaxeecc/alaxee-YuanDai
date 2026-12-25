"""Prepare and render review views from the packed *dusk* Blender baseline.

Blender 4.3, from the repository root (requires PyYAML in Blender's Python):
    blender -b -P design/home/blender/review_home.py -- --save design/home/export/yuandai_home_review.blend
    blender -b -P design/home/blender/review_home.py -- --time day --render-dir screenshots/home-review/blender-baseline/day

Each invocation reopens the dusk baseline, so light multipliers do not accumulate.
The result is a review of the existing design, not a redesigned or UE scene.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_home as home

CAMERAS = ('bedroom_main', 'living_main', 'kitchen_main', 'bath_main', 'hall_entry', 'closet_main')
DETAIL_CAMERAS = ('bedroom_bed_close', 'living_sofa', 'kitchen_layout', 'kitchen_fridge', 'closet_mirror', 'closet_entry_detail', 'bath_vanity', 'bath_entry_detail')
DEFAULT_SOURCE = home.HOME / 'export' / 'yuandai_home_blender_preview.blend'


def prepare_cameras():
    """Preserve the existing camera; add the other five with source transforms."""
    for name in CAMERAS:
        ob = bpy.data.objects.get(name)
        if ob is None:
            home.setup_camera(name)
        elif ob.type != 'CAMERA':
            raise ValueError(f'{name} exists but is not a camera')
    bpy.context.scene.camera = bpy.data.objects['bedroom_main']


def set_time(time):
    """Change a freshly loaded dusk baseline. Do not call twice on one scene."""
    # Reject previously relit files: otherwise multiplying light energy would
    # silently produce invalid comparison images.
    for rid, energy in home.CEILING_W.items():
        light = bpy.data.lights.get(f'吸顶暖光_{rid}')
        if light is None or abs(light.energy - energy) > 0.01:
            raise ValueError('source is not the unmodified dusk-light baseline')
    if any(o.name.startswith(('太阳', '窗口天光_')) for o in bpy.data.objects):
        raise ValueError('baseline already has day lights')
    scene = bpy.context.scene
    if 'yuandai_bath_fill_factor' in scene:
        scene['yuandai_bath_fill_factor'] = {'day': 1.0, 'dusk': .65, 'night': .40}[time]
    info = home.VIEWS[time]
    sky = bpy.data.materials.get('窗外江景')
    if not sky or not sky.use_nodes:
        raise ValueError('dusk baseline is missing the sky material')
    images = [n for n in sky.node_tree.nodes if n.type == 'TEX_IMAGE']
    emissions = [n for n in sky.node_tree.nodes if n.type == 'EMISSION']
    if len(images) != 1 or len(emissions) != 1:
        raise ValueError('unexpected sky material nodes')
    image = bpy.data.images.load(str(info['image']), check_existing=True)
    image.pack()
    images[0].image = image
    emissions[0].inputs['Strength'].default_value = info['strength']
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (*info['world'], 1)
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value = info['world_strength']
    if time != 'dusk':
        home.apply_time(time, home.collection('时间光照'))
    # Optional art-directed sunlight for a study, applied only to the generated
    # day setup. The saved dusk scene and untagged baselines are unchanged.
    sun_keys = ('yuandai_study_sun_energy_factor', 'yuandai_study_sun_angle_degrees')
    if time == 'day' and any(key in scene for key in sun_keys):
        if not all(key in scene for key in sun_keys):
            raise ValueError('incomplete study sun settings')
        factor, angle = (float(scene[key]) for key in sun_keys)
        if not (math.isfinite(factor) and 0 < factor <= 2 and math.isfinite(angle) and 0 < angle <= 15):
            raise ValueError('invalid study sun settings')
        sun = bpy.data.lights.get('太阳')
        if sun is None or sun.type != 'SUN':
            raise ValueError('study needs a generated day sun')
        sun.energy *= factor
        sun.angle = math.radians(angle)
    # Optional, explicitly tagged study lights. The original baseline has none.
    # They stay off at dusk/night and only fill deep windowless spaces by day.
    if time == 'day':
        for obj in bpy.data.objects:
            if obj.type == 'LIGHT' and 'yuandai_study_day_energy' in obj:
                obj.data.energy = float(obj['yuandai_study_day_energy'])
    scene.view_settings.exposure = info['exposure']


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--save', type=Path)
    parser.add_argument('--render-dir', type=Path)
    parser.add_argument('--time', choices=('day', 'dusk', 'night'), default='dusk')
    parser.add_argument('--size', default='640x360')
    parser.add_argument('--samples', type=int, default=8)
    parser.add_argument('--fridge-open-degrees', type=float, default=None,
                        help='temporary pose of both study fridge doors for rendering (0–90 degrees)')
    parser.add_argument('--closet-open-degrees', type=float, default=None,
                        help='temporarily open wardrobe doors for rendering (0–90 degrees)')
    parser.add_argument('--closet-entry-open-degrees', type=float, default=None,
                        help='temporarily open closet entry door for rendering (0–90 degrees)')
    parser.add_argument('--shower-open-degrees', type=float, default=None,
                        help='temporarily open the study shower door, 0 to 90 degrees')
    parser.add_argument('--bath-entry-open-degrees', type=float, default=None,
                        help='temporarily open the study bathroom entry, 0 to 90 degrees')
    parser.add_argument('--bath-shade-lowered', action='store_true',
                        help='temporarily lower the bathroom study privacy shade')
    parser.add_argument('--draft-no-fur', action='store_true',
                        help='render a faster draft without particle fur; saved scene is unchanged')
    parser.add_argument('--cameras', default=','.join(CAMERAS), help='main or supported detail camera names')
    parser.add_argument('--baseline-bedroom-camera', action='store_true',
                        help='render the original bedroom_main camera for same-view comparison; does not alter saved files')
    args = parser.parse_args(argv)
    if not args.save and not args.render_dir:
        parser.error('specify --save and/or --render-dir')
    if args.samples < 1:
        parser.error('--samples must be positive')
    try:
        width, height = (int(x) for x in args.size.lower().split('x'))
        if width < 1 or height < 1:
            raise ValueError()
    except ValueError:
        parser.error('--size must be WIDTHxHEIGHT')
    cameras = args.cameras.split(',')
    if any(c not in CAMERAS + DETAIL_CAMERAS for c in cameras):
        parser.error('--cameras contains an unsupported camera')
    if args.baseline_bedroom_camera and not args.render_dir:
        parser.error('--baseline-bedroom-camera requires --render-dir')
    if args.fridge_open_degrees is not None and (not args.render_dir or not math.isfinite(args.fridge_open_degrees) or not 0 <= args.fridge_open_degrees <= 90):
        parser.error('--fridge-open-degrees needs --render-dir and a value between 0 and 90')
    for value in (args.closet_open_degrees, args.closet_entry_open_degrees):
        if value is not None and (not args.render_dir or not math.isfinite(value) or not 0 <= value <= 90):
            parser.error('closet door poses need --render-dir and values between 0 and 90')
    if args.shower_open_degrees is not None and (not args.render_dir or not math.isfinite(args.shower_open_degrees) or not 0 <= args.shower_open_degrees <= 90):
        parser.error('--shower-open-degrees needs --render-dir and a value between 0 and 90')
    if args.bath_entry_open_degrees is not None and (not args.render_dir or not math.isfinite(args.bath_entry_open_degrees) or not 0 <= args.bath_entry_open_degrees <= 90):
        parser.error('--bath-entry-open-degrees needs --render-dir and a value between 0 and 90')
    if args.bath_shade_lowered and not args.render_dir:
        parser.error('--bath-shade-lowered requires --render-dir')
    if args.save and args.save.resolve() == args.source.resolve():
        parser.error('refusing to overwrite the source baseline')
    bpy.ops.wm.open_mainfile(filepath=str(args.source.resolve()))
    prepare_cameras()
    set_time(args.time)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(args.save.resolve()))
        print('SAVED', args.save, flush=True)
    if args.render_dir:
        if args.fridge_open_degrees is not None:
            for label in ('上', '下'):
                hinge = bpy.data.objects.get(f'冰箱{label}门_铰链_试验')
                if hinge is None or hinge.type != 'EMPTY':
                    raise ValueError('source does not contain the study fridge hinges')
                hinge.rotation_euler.z = -math.radians(args.fridge_open_degrees)
            bpy.context.view_layer.update()
        if args.closet_open_degrees is not None:
            for index in range(4):
                hinge = bpy.data.objects.get(f'衣柜门铰链_试验{index}')
                if hinge is None or hinge.type != 'EMPTY':
                    raise ValueError('source does not contain study wardrobe hinges')
                hinge.rotation_euler.z = -math.radians(args.closet_open_degrees)
        if args.closet_entry_open_degrees is not None:
            hinge = bpy.data.objects.get('衣帽间入门铰链_试验')
            if hinge is None or hinge.type != 'EMPTY':
                raise ValueError('source does not contain study entry hinge')
            hinge.rotation_euler.z = math.radians(args.closet_entry_open_degrees)
        if args.shower_open_degrees is not None:
            control = bpy.data.objects.get('淋浴门铰链_试验')
            if control is None or control.type != 'EMPTY':
                raise ValueError('source does not contain the study shower door control')
            control.rotation_euler.z = math.radians(args.shower_open_degrees)
        if args.bath_entry_open_degrees is not None:
            hinge = bpy.data.objects.get('浴室入门铰链_试验')
            if hinge is None or hinge.type != 'EMPTY':
                raise ValueError('source does not contain the study bathroom entry hinge')
            hinge.rotation_euler.z = math.radians(args.bath_entry_open_degrees)
        if args.bath_shade_lowered:
            shade = bpy.data.objects.get('浴室遮挡帘_试验')
            if shade is None or shade.type != 'MESH' or not shade.data.shape_keys:
                raise ValueError('source does not contain the study bathroom shade')
            shade.data.shape_keys.key_blocks['放下'].value = 1.0
        bpy.context.view_layer.update()
        for name in cameras:
            if bpy.data.objects.get(name) is None:
                if name not in home.CAMERAS:
                    raise ValueError(f'{name} is available only in a study scene')
                home.setup_camera(name)
        if args.baseline_bedroom_camera:
            from mathutils import Vector
            camera = bpy.data.objects['bedroom_main']
            reference = home.CAMERAS['bedroom_main']
            camera.location = reference['loc']
            camera.rotation_euler = (Vector(reference['look']) - camera.location).to_track_quat('-Z', 'Y').to_euler()
            camera.data.lens = reference['lens']
        if args.draft_no_fur:
            for ob in bpy.data.objects:
                for modifier in ob.modifiers:
                    if modifier.type == 'PARTICLE_SYSTEM':
                        modifier.show_render = False
        args.render_dir.mkdir(parents=True, exist_ok=True)
        for name in cameras:
            scene.camera = bpy.data.objects[name]
            scene.render.filepath = str((args.render_dir / f'{name}.png').resolve())
            bpy.ops.render.render(write_still=True)
            print('RENDERED', name, flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])

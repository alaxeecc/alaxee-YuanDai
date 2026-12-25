"""Tests the optional tagged daytime fill logic without claiming Blender rendering."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'design/home/blender/review_home.py'


class Scene(dict):
    def __init__(self, **attributes):
        super().__init__()
        self.__dict__.update(attributes)


class TaggedLight(dict):
    def __init__(self, energy, **properties):
        super().__init__(properties)
        self.type = 'LIGHT'
        self.data = NS(energy=energy)
        self.name = 'study_fill'


def load_review(monkeypatch, tmp_path):
    day = tmp_path / 'day.jpg'
    day.write_bytes(b'not an image; fake only')
    sky_nodes = [NS(type='TEX_IMAGE', image=None),
                 NS(type='EMISSION', inputs={'Strength': NS(default_value=0)})]
    sky = NS(use_nodes=True, node_tree=NS(nodes=sky_nodes))
    background = NS(inputs={'Color': NS(default_value=None), 'Strength': NS(default_value=None)})
    light = NS(energy=10.0)
    tagged = TaggedLight(0, yuandai_study_day_energy=8.0)
    scene = Scene(world=NS(node_tree=NS(nodes={'Background': background})), view_settings=NS(exposure=0))
    image = NS(pack=lambda: None)
    bpy = NS(data=NS(materials={'窗外江景': sky}, lights={'吸顶暖光_x': light},
                     objects=[tagged], images=NS(load=lambda *a, **kw: image)),
             context=NS(scene=scene))
    info = {'image': day, 'strength': 2.0, 'world': (1, 1, 1), 'world_strength': .5, 'exposure': -.9}
    home = NS(HOME=tmp_path, CEILING_W={'x': 10.0}, VIEWS={'day': info, 'night': info, 'dusk': info},
              apply_time=lambda *args: None, collection=lambda name: name)
    monkeypatch.setitem(sys.modules, 'bpy', bpy)
    monkeypatch.setitem(sys.modules, 'build_home', home)
    spec = importlib.util.spec_from_file_location('home_blender_review_fake', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, tagged, light, scene


def test_tagged_lights_only_activate_for_day(monkeypatch, tmp_path):
    review, tagged, _, _ = load_review(monkeypatch, tmp_path)
    review.set_time('night')
    assert tagged.data.energy == 0
    review.set_time('day')
    assert tagged.data.energy == 8


def test_review_rejects_already_relit_source(monkeypatch, tmp_path):
    review, _, ceiling, _ = load_review(monkeypatch, tmp_path)
    ceiling.energy = 0
    with pytest.raises(ValueError, match='unmodified dusk-light baseline'):
        review.set_time('day')


def test_study_sun_is_day_only_and_validated(monkeypatch, tmp_path):
    review, _, _, scene = load_review(monkeypatch, tmp_path)
    sun = NS(type='SUN', energy=25.0, angle=0)
    review.home.apply_time = lambda *args: review.bpy.data.lights.update({'太阳': sun})
    scene.update(yuandai_study_sun_energy_factor=.4, yuandai_study_sun_angle_degrees=8)
    review.set_time('night')
    assert sun.energy == 25
    # In Blender apply_time creates the sun only for the day setup.
    review.bpy.data.lights.pop('太阳')
    review.set_time('day')
    assert sun.energy == 10
    assert sun.angle == pytest.approx(0.13962634)


def test_study_sun_rejects_partial_setting(monkeypatch, tmp_path):
    review, _, _, scene = load_review(monkeypatch, tmp_path)
    scene['yuandai_study_sun_energy_factor'] = .4
    with pytest.raises(ValueError, match='incomplete study sun'):
        review.set_time('day')


@pytest.mark.parametrize('args', [
    ['--render-dir', 'draft', '--fridge-open-degrees', '-1'],
    ['--render-dir', 'draft', '--fridge-open-degrees', '91'],
    ['--render-dir', 'draft', '--fridge-open-degrees', 'nan'],
    ['--save', 'draft.blend', '--fridge-open-degrees', '30'],
])
def test_fridge_pose_rejects_invalid_arguments_before_loading(monkeypatch, tmp_path, args):
    review, _, _, _ = load_review(monkeypatch, tmp_path)
    with pytest.raises(SystemExit):
        review.main(args)

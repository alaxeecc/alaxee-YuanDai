from pathlib import Path
import math
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'design/home'))
from check_export import read_glb
from mesh_bounds_audit import scene_bounds, transform


def model():
    return {'scenes': [{'nodes': [0]}], 'nodes': [
        {'translation': [1, 2, 3], 'children': [1]},
        {'name': 'bed', 'mesh': 0, 'scale': [2, 1, 1]}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
        'accessors': [{'type': 'VEC3', 'min': [0, 0, 0], 'max': [1, 1, 1]}]}


def test_hierarchy_and_plan_axes():
    result = scene_bounds(model(), ['bed'])['bed'][0]
    assert result[1] == pytest.approx((1, -4, 2))
    assert result[2] == pytest.approx((3, -3, 3))


def test_rotation_and_column_major_matrix():
    g = model()
    g['nodes'][0] = {'matrix': [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 1, 2, 3, 1], 'children': [1]}
    g['nodes'][1]['rotation'] = [0, math.sin(math.pi/4), 0, math.cos(math.pi/4)]
    _, low, high = scene_bounds(g, ['bed'])['bed'][0]
    assert low == pytest.approx((1, -3, 2))
    assert high == pytest.approx((2, -1, 3))
    with pytest.raises(ValueError, match='quaternion'):
        transform({'rotation': [0, 0, 0, 0]})


def test_missing_deformed_and_invalid_hierarchy_fail_closed():
    g = model()
    with pytest.raises(ValueError, match='missing named'):
        scene_bounds(g, ['absent'])
    g['nodes'][1]['skin'] = 0
    with pytest.raises(ValueError, match='deformed'):
        scene_bounds(g, ['bed'])
    del g['nodes'][1]['skin']
    g['nodes'][1]['children'] = [0]
    with pytest.raises(ValueError, match='multiple parents or a cycle'):
        scene_bounds(g, ['bed'])


def test_current_model_bed_and_canopy_are_not_just_floorplan_rectangles():
    glb = Path(__file__).resolve().parents[1] / 'design/home/export/yuandai_home_web.glb'
    if not glb.is_file():
        pytest.skip('optional preview model not present')
    result = scene_bounds(read_glb(glb), ['床架', '纱帐侧_右'])
    assert result['床架'][0][2][0] == pytest.approx(6.88, abs=.02)
    assert result['纱帐侧_右'][0][2][0] > 7.15

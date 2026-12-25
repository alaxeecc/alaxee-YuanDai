"""Regression tests for conservative circular-proxy path search."""
import importlib.util
from pathlib import Path

import pytest

file = Path(__file__).resolve().parents[1] / 'design/home/blender/occupancy_geometry.py'
spec = importlib.util.spec_from_file_location('occupancy_geometry', file)
geom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geom)


def test_point_polygon_distance():
    box = [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert geom.point_polygon_distance((.5, .5), box) == 0
    assert geom.point_polygon_distance((2, .5), box) == pytest.approx(1)
    assert geom.point_polygon_distance((2, 2), box) == pytest.approx(2 ** .5)
    assert geom.point_polygon_distance((.5, .5), list(reversed(box))) == 0
    with pytest.raises(ValueError):
        geom.point_polygon_distance((0, 0), box[:2])


def test_routes_and_conservative_margin():
    # Obstacles create a 0.7 m opening; 0.2m proxy + 0.05m buffer passes,
    # while 0.3m proxy + buffer cannot use an exactly 0.7m gap.
    lower = [(1, 0), (1.2, 0), (1.2, .65), (1, .65)]
    upper = [(1, 1.35), (1.2, 1.35), (1.2, 2), (1, 2)]
    args = ([lower, upper], (0, 0, 2.2, 2), .1)
    start, goals = (5, 10), {'target': (17, 10)}
    small = geom.search_paths(*args, .2, start, goals)
    large = geom.search_paths(*args, .3, start, goals)
    assert small['paths']['target'][0] == start
    assert small['paths']['target'][-1] == goals['target']
    assert large['paths']['target'] is None
    finer = geom.search_paths([lower, upper], (0, 0, 2.2, 2), .02, .3,
                              (25, 50), {'target': (85, 50)})
    assert finer['paths']['target'] is not None
    assert small['effective_radius'] == pytest.approx(.25)


def test_blocked_start_and_bad_parameters():
    obstacle = [(0, 0), (1, 0), (1, 1), (0, 1)]
    result = geom.search_paths([obstacle], (0, 0, 2, 2), .1, .2, (5, 5), {'end': (15, 15)})
    assert not result['start_free']
    assert result['paths']['end'] is None
    with pytest.raises(ValueError):
        geom.search_paths([], (0, 0, 2, 2), 0, .2, (5, 5), {})

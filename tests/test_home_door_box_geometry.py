"""Pure geometry regression tests for the closet door study audit."""
import importlib.util
import math
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'design/home/blender/door_box_geometry.py'
spec = importlib.util.spec_from_file_location('door_box_geometry', path)
geometry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geometry)


def rectangle(cx, cy, w, h, angle=0, z=(0, 2)):
    c, s = math.cos(angle), math.sin(angle)
    return geometry.prism([(cx + x*c - y*s, cy + x*s + y*c, height)
                           for x in (-w/2, w/2) for y in (-h/2, h/2)
                           for height in z])


def test_intersection_and_contact_tolerance():
    a = rectangle(0, 0, 1, 1)
    assert geometry.overlaps(a, rectangle(.5, 0, 1, 1))
    assert not geometry.overlaps(a, rectangle(1, 0, 1, 1))
    assert not geometry.overlaps(a, rectangle(.999, 0, 1, 1))
    assert not geometry.overlaps(a, rectangle(0, 0, 1, 1, z=(2, 3)))


def test_rotated_bounds_are_not_axis_aligned_boxes():
    a = rectangle(0, 0, 2, .1, math.pi/4)
    b = rectangle(-.5, .5, .2, .2)
    assert not geometry.overlaps(a, b)
    assert geometry.overlaps(a, rectangle(.4, .4, .2, .2))


def test_degenerate_and_non_finite_bounds_rejected():
    with pytest.raises(ValueError):
        geometry.prism([(0, 0, 0), (1, 1, 1), (2, 2, 2)])
    with pytest.raises(ValueError):
        geometry.prism([(0, 0, 0), (float('nan'), 1, 0), (1, 0, 1)])

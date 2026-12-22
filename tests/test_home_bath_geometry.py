"""Lightweight checks for bathroom geometry and exportable tile artwork."""
import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'design/home/blender/bath_geometry.py'
spec = importlib.util.spec_from_file_location('bath_geometry', path)
bath = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bath)


def test_vessel_profile_has_a_rim_and_a_lower_inner_bottom():
    profile = bath.vessel_profile()
    assert len(profile) >= 8
    assert all(0 < radius <= 1 and 0 <= height <= .112 for height, radius in profile)
    outer = max(range(len(profile)), key=lambda i: profile[i][0])
    assert profile[outer][1] == 1
    assert profile[-1][0] < profile[outer][0]
    assert profile[-1][1] < profile[outer][1] / 4


def test_tile_pixels_repeat_and_rows_are_staggered():
    a, b = (.8, .5, .5), (.5, .3, .3)
    width, height = 32, 16
    pixels = bath.brick_pixels(a, b, width, height, 1)
    assert len(pixels) == width * height * 4

    def pixel(x, y):
        i = (y * width + x) * 4
        return tuple(pixels[i:i + 4])

    assert pixel(0, 2) == pytest.approx((*b, 1))
    assert pixel(1, 2) == pytest.approx((*a, 1))
    assert pixel(16, 2) == pytest.approx((*b, 1))
    assert pixel(8, 10) == pytest.approx((*b, 1))
    assert pixel(0, 10) == pytest.approx((*a, 1))
    with pytest.raises(ValueError):
        bath.brick_pixels(a, b, 31, height, 1)


def test_floor_tiles_have_even_grid_without_stagger():
    tile, grout = (.8, .7, .6), (.5, .4, .3)
    pixels = bath.floor_pixels(tile, grout, size=16, line=1)
    def pixel(x, y):
        i = (y * 16 + x) * 4
        return tuple(pixels[i:i + 4])
    assert pixel(8, 2) == pytest.approx((*grout, 1))
    assert pixel(8, 10) == pytest.approx((*grout, 1))
    assert pixel(9, 10) == pytest.approx((*tile, 1))
    with pytest.raises(ValueError):
        bath.floor_pixels(tile, grout, size=15)

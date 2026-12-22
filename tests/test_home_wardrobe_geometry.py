"""Wardrobe layout helpers remain within their intended shelf envelope."""
import importlib.util
import math
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'design/home/blender/wardrobe_geometry.py'
spec = importlib.util.spec_from_file_location('wardrobe_geometry', path)
wardrobe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wardrobe)


def test_garment_profiles_are_symmetric_and_fit_closet_depth():
    for length in (.75, .89, 1.03):
        for style in range(3):
            points = wardrobe.garment_profile(length, style)
            assert len(points) == 14
            assert all(-.215 <= y <= .215 and -length <= z <= -.08 for y, z in points)
            assert all((-y, z) in points for y, z in points)
            assert len(set(points)) == len(points)
    with pytest.raises(ValueError):
        wardrobe.garment_profile(.3)


def test_placements_and_rotated_garments_fit_both_shelf_compartments():
    for a, b in ((.075, 1.3125), (1.3375, 2.575)):
        positions = wardrobe.garment_placements(a, b)
        assert len(positions) >= 5
        assert positions == sorted(positions, key=lambda p: p[0])
        for x, angle, length, style in positions:
            for y, _ in wardrobe.garment_profile(length, style):
                for depth in (-.022, .022):
                    px = x + math.cos(angle) * depth - math.sin(angle) * y
                    py = .35 + math.sin(angle) * depth + math.cos(angle) * y
                    assert a <= px <= b
                    assert .05 <= py <= .65
        assert max(p[2] for p in positions) < 1.9 - .345
    with pytest.raises(ValueError):
        wardrobe.garment_placements(0, .2)

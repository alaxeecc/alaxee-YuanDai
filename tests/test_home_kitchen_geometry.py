"""The kitchen sink opening and faucet path should remain geometrically sound."""
import importlib.util
import math
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'design/home/blender/kitchen_geometry.py'
spec = importlib.util.spec_from_file_location('kitchen_geometry', path)
kitchen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kitchen)


def area(rect):
    x0, y0, x1, y1 = rect
    return (x1 - x0) * (y1 - y0)


def test_opening_partitions_counter_without_overlap():
    outer, opening = (.65, 10.33, 2.42, 10.95), (1.03, 10.46, 1.57, 10.82)
    parts = kitchen.rect_ring(outer, opening)
    assert len(parts) == 4
    assert sum(map(area, parts)) == pytest.approx(area(outer) - area(opening))
    for i, a in enumerate(parts):
        assert area(a) > 0
        for b in parts[i + 1:]:
            overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
            assert overlap == pytest.approx(0)
    for invalid in ((.5, 10.46, 1.57, 10.82), (1.03, 10.46, 1.57, 10.95), (math.nan, 0, 1, 1)):
        with pytest.raises(ValueError):
            kitchen.rect_ring(outer, invalid)


def test_gooseneck_is_open_and_points_down_over_sink():
    points = kitchen.faucet_path(1.3, 10.87, .9)
    assert points[0] == pytest.approx((1.3, 10.87, .9))
    assert all(point[0] == pytest.approx(1.3) for point in points)
    assert max(p[2] for p in points) == pytest.approx(1.21)
    assert points[-1][1] == pytest.approx(10.71)
    assert points[-1][2] < points[-2][2]
    assert all(math.dist(a, b) > 0 for a, b in zip(points, points[1:]))

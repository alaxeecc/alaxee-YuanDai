"""Geometry shared by kitchen asset builders and lightweight tests, in metres."""
import math


def rect_ring(outer, opening):
    """Partition a rectangle around an internal rectangular opening.

    Returns four non-overlapping rectangles, suitable for counter and cabinet
    pieces. An invalid or touching opening is rejected instead of silently
    creating inverted geometry.
    """
    x0, y0, x1, y1 = outer
    a, b, c, d = opening
    if not all(math.isfinite(v) for v in (*outer, *opening)):
        raise ValueError('coordinates must be finite')
    if not (x0 < a < c < x1 and y0 < b < d < y1):
        raise ValueError('opening must lie strictly inside the outer rectangle')
    return [(x0, y0, a, y1), (c, y0, x1, y1),
            (a, y0, c, b), (a, d, c, y1)]


def faucet_path(x, back_y, top):
    """Continuous, open gooseneck in the y/z plane; the outlet points down."""
    radius = .08
    center_y, center_z = back_y - radius, top + .23
    points = [(x, back_y, top), (x, back_y, center_z)]
    for i in range(1, 17):
        angle = math.pi * i / 16
        points.append((x, center_y + radius * math.cos(angle), center_z + radius * math.sin(angle)))
    points.append((x, center_y - radius, center_z - .045))
    return points

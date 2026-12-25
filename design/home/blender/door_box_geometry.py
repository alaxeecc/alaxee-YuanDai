"""Conservative vertical-prism intersection for transformed mesh bounding boxes.

Projected convex bounds enclose meshes; this is not exact mesh collision testing.
"""
import math


def convex_hull(points):
    points = sorted(set(points))
    if len(points) < 3:
        raise ValueError('A projected bound needs at least three points')

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    lower, upper = [], []
    for point in points:
        while len(lower) > 1 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    for point in reversed(points):
        while len(upper) > 1 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    result = lower[:-1] + upper[:-1]
    if len(result) < 3:
        raise ValueError('Degenerate projected bound')
    return result


def prism(points):
    if not all(math.isfinite(v) for point in points for v in point):
        raise ValueError('Non-finite bound')
    return (convex_hull([(p[0], p[1]) for p in points]),
            min(p[2] for p in points), max(p[2] for p in points))


def overlaps(a, b, tolerance=.002):
    """Whether all separating-axis overlaps exceed tolerance, in metres."""
    if min(a[2], b[2]) - max(a[1], b[1]) <= tolerance:
        return False
    for polygon in (a[0], b[0]):
        for p, q in zip(polygon, polygon[1:] + polygon[:1]):
            dx, dy = q[0] - p[0], q[1] - p[1]
            length = math.hypot(dx, dy)
            if length < 1e-9:
                continue
            ax, ay = -dy / length, dx / length
            pa = [x * ax + y * ay for x, y in a[0]]
            pb = [x * ax + y * ay for x, y in b[0]]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= tolerance:
                return False
    return True

"""Conservative planar circular-proxy routing, independent of Blender."""
import math
from collections import deque


def point_segment_distance(point, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    length_sq = vx * vx + vy * vy
    if not length_sq:
        return math.hypot(point[0] - a[0], point[1] - a[1])
    t = max(0.0, min(1.0, ((point[0] - a[0]) * vx + (point[1] - a[1]) * vy) / length_sq))
    return math.hypot(point[0] - a[0] - t * vx, point[1] - a[1] - t * vy)


def point_polygon_distance(point, polygon):
    """Distance to a nondegenerate convex polygon, zero inside or on boundary."""
    if len(polygon) < 3:
        raise ValueError('Polygon needs at least three points')
    edges = list(zip(polygon, polygon[1:] + polygon[:1]))
    crosses = [(b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])
               for a, b in edges]
    if all(c >= 0 for c in crosses) or all(c <= 0 for c in crosses):
        return 0.0
    return min(point_segment_distance(point, a, b) for a, b in edges)


def search_paths(polygons, bounds, step, radius, start, goals):
    """Four-neighbour BFS. Inflating radius by step/2 protects entire edges.

    Bounds are (xmin, ymin, xmax, ymax); grid coordinates are integer multiples
    of step. Inputs describe one static pose, not motion or a rotating person.
    """
    if not (math.isfinite(step) and math.isfinite(radius) and step > 0 and radius > 0):
        raise ValueError('step and radius must be finite and positive')
    margin = radius + step / 2
    xmin, ymin, xmax, ymax = bounds
    boxes = [(poly, min(x for x, _ in poly), min(y for _, y in poly),
              max(x for x, _ in poly), max(y for _, y in poly)) for poly in polygons]
    memo = {}

    def free(node):
        if node not in memo:
            x, y = node[0] * step, node[1] * step
            ok = xmin + margin <= x <= xmax - margin and ymin + margin <= y <= ymax - margin
            if ok:
                for poly, x0, y0, x1, y1 in boxes:
                    if x0 - margin <= x <= x1 + margin and y0 - margin <= y <= y1 + margin:
                        if point_polygon_distance((x, y), poly) <= margin:
                            ok = False
                            break
            memo[node] = ok
        return memo[node]

    previous = {}
    if free(start):
        previous[start] = None
        queue = deque([start])
        while queue:
            current = queue.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nxt = (current[0] + dx, current[1] + dy)
                if nxt not in previous and free(nxt):
                    previous[nxt] = current
                    queue.append(nxt)
    paths = {}
    for name, goal in goals.items():
        if goal not in previous:
            paths[name] = None
            continue
        route, node = [], goal
        while node is not None:
            route.append(node)
            node = previous[node]
        paths[name] = list(reversed(route))
    return {'start_free': free(start), 'goals_free': {name: free(goal) for name, goal in goals.items()},
            'visited': len(previous), 'paths': paths, 'effective_radius': margin}

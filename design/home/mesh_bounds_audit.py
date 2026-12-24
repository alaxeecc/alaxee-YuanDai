"""Report conservative world-space bounds of named GLB meshes, in plan coordinates.

Uses POSITION accessor bounds transformed through the active scene hierarchy. A
rotated bounding box can overestimate the actual mesh; this is NOT a collision,
clearance, door-sweep, animation, or human-body test. Run with a current export:
    python design/home/mesh_bounds_audit.py design/home/export/yuandai_home_web.glb
"""
from __future__ import annotations

import argparse
import itertools
import math
from pathlib import Path

from check_export import read_glb


def multiply(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def transform(node):
    if 'matrix' in node:
        m = node['matrix']
        if len(m) != 16:
            raise ValueError('invalid matrix')
        return [[m[4*j+i] for j in range(4)] for i in range(4)]
    t = node.get('translation', [0, 0, 0])
    s = node.get('scale', [1, 1, 1])
    x, y, z, w = node.get('rotation', [0, 0, 0, 1])
    norm = math.sqrt(x*x + y*y + z*z + w*w)
    if not math.isfinite(norm) or abs(norm - 1) > 1e-4:
        raise ValueError('invalid quaternion')
    x, y, z, w = (v / norm for v in (x, y, z, w))
    r = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
         [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
         [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    return [[r[i][j] * s[j] for j in range(3)] + [t[i]] for i in range(3)] + [[0, 0, 0, 1]]


def scene_bounds(gltf, names):
    """Return conservative AABBs for matching named meshes in the active scene.

    Match exact names or Blender's .001 numeric suffix. Fail on missing bounds or
    unsupported deformation rather than silently claiming an object was checked.
    """
    result = {name: [] for name in names}
    nodes = gltf['nodes']
    identity = [[int(i == j) for j in range(4)] for i in range(4)]
    visited = set()

    def visit(index, parent):
        if index in visited:
            raise ValueError('scene node has multiple parents or a cycle')
        visited.add(index)
        node = nodes[index]
        world = multiply(parent, transform(node))
        name = node.get('name', '')
        for wanted in names:
            suffix = name.removeprefix(wanted)
            if name != wanted and not (name.startswith(wanted + '.') and suffix[1:].isdigit()):
                continue
            if 'mesh' not in node:
                continue
            mesh = gltf['meshes'][node['mesh']]
            if 'skin' in node or mesh.get('weights') or node.get('weights'):
                raise ValueError(f'{name}: animated/deformed mesh is unsupported')
            points = []
            for primitive in mesh['primitives']:
                if primitive.get('targets'):
                    raise ValueError(f'{name}: morph targets unsupported')
                accessor = gltf['accessors'][primitive['attributes']['POSITION']]
                if accessor.get('type') != 'VEC3' or 'min' not in accessor or 'max' not in accessor:
                    raise ValueError(f'{name}: missing POSITION bounds')
                for p in itertools.product(*zip(accessor['min'], accessor['max'])):
                    v = [sum(world[i][j] * p[j] for j in range(3)) + world[i][3] for i in range(3)]
                    if not all(math.isfinite(x) for x in v):
                        raise ValueError(f'{name}: invalid world coordinates')
                    # glTF Y-up to Blender/plan: east, north, height.
                    points.append((v[0], -v[2], v[1]))
            if not points:
                raise ValueError(f'{name}: no primitives')
            lower = tuple(min(p[i] for p in points) for i in range(3))
            upper = tuple(max(p[i] for p in points) for i in range(3))
            result[wanted].append((name, lower, upper))
        for child in node.get('children', []):
            visit(child, world)

    for root in gltf['scenes'][gltf.get('scene', 0)]['nodes']:
        visit(root, identity)
    missing = [name for name, entries in result.items() if not entries]
    if missing:
        raise ValueError('missing named meshes: ' + ', '.join(missing))
    return result


DEFAULT_NAMES = ('床架', '床垫', '被子', '床裙_右', '床头软包', '纱帐_右', '纱帐侧_右',
                 '沙发底座', '沙发靠背', '沙发扶手', '沙发坐垫')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    args = parser.parse_args()
    print('保守包围盒（户型东、北、高；米），不是碰撞或人体净空验证：')
    for entries in scene_bounds(read_glb(args.model), DEFAULT_NAMES).values():
        for name, low, high in entries:
            print(f'{name}: ' + ', '.join(f'{v:.3f}' for v in low) + ' → ' +
                  ', '.join(f'{v:.3f}' for v in high))


if __name__ == '__main__':
    main()

"""导航折线在输出精度下仍需经过格子可见性检查。"""
import itertools
from pathlib import Path

import yaml

from yuandai.home_nav import NavGrid

ROOT = Path(__file__).resolve().parents[1]


def test_real_home_routes_keep_clear_segments_after_rounding():
    plan = yaml.safe_load((ROOT / 'design/home/floorplan.yaml').read_text(encoding='utf-8'))
    world = yaml.safe_load((ROOT / 'world/room.yaml').read_text(encoding='utf-8'))
    nav = NavGrid(plan)
    points = {k: v['pos'] for k, v in world['spots'].items() if 'pos' in v}
    points.update({f'screen_{k}': v['screen'] for k, v in world['rooms'].items()})
    for (a, pa), (b, pb) in itertools.permutations(points.items(), 2):
        route = nav.route(pa, pb)
        assert route, (a, b)
        segments = list(zip(route, route[1:]))
        for i, (start, end) in enumerate(segments):
            # 家具内的坐卧地点需进入 / 离开家具；这些段不能当作普通通道验证。
            if (i == 0 and not nav.is_free(pa)) or (i == len(segments) - 1 and not nav.is_free(pb)):
                continue
            assert nav.clear(start, end), (a, b, start, end)


def test_bookshelf_to_tub_does_not_cut_a_blocked_cell():
    plan = yaml.safe_load((ROOT / 'design/home/floorplan.yaml').read_text(encoding='utf-8'))
    nav = NavGrid(plan)
    route = nav.route((3.95, 3.15), (6.45, 1.3))
    assert all(nav.clear(a, b) for a, b in zip(route, route[1:]))

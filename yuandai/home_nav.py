"""她在家里怎么走：按户型图（design/home/floorplan.yaml）绕开墙、落地窗和家具。

以前只按“房间 + 门”走：跨房间经过门口，房间里两点之间直线走——会贴着书桌角、穿过床，
走到窗边的地点时离玻璃只有 35 厘米（用户 2026-11-27：“撞到窗户上”）。

做法：整套房子铺一张 10 厘米的格子；墙（门的地方留空）、落地窗、家具（地毯除外）按人的半径加宽后算“走不了”；
从起点到终点在格子上找最短的路，再把路拉直（两点之间看得见就直接连），只留拐弯的点。
起点 / 终点本身在家具里（坐在沙发上、躺在床上）：先走到离它最近的能站的地方，再过去。

只算二维平面，不管高度；结果是户型图坐标（米）的折线，和 world.route 一样交给渲染端（UE 照着走）。
"""
from __future__ import annotations

import heapq
import math
from pathlib import Path

import yaml

CELL = 0.1          # 格子边长（米）
WALL_R = 0.22       # 离墙至少这么远（人的半径 + 一点余量）
GLASS_R = 0.4       # 离落地窗至少这么远（不贴着玻璃走）
FURN_R = 0.18       # 离家具至少这么远

_CACHE: dict = {}


def _seg_dist(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    k = 0.0 if L < 1e-12 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    return math.hypot(p[0] - (ax + k * dx), p[1] - (ay + k * dy))


def _subtract_doors(wall, doors) -> list:
    """墙上开门的地方挖掉（墙和门都是横平竖直的）。"""
    x0, y0, x1, y1 = (float(v) for v in wall)
    vertical = abs(x0 - x1) < 1e-6
    lo, hi = sorted((y0, y1) if vertical else (x0, x1))
    gaps = []
    for d in doors:
        a0, b0, a1, b1 = (float(v) for v in d)
        if vertical and abs(a0 - x0) < 1e-6 and abs(a1 - x0) < 1e-6:
            gaps.append(tuple(sorted((b0, b1))))
        elif not vertical and abs(b0 - y0) < 1e-6 and abs(b1 - y0) < 1e-6:
            gaps.append(tuple(sorted((a0, a1))))
    parts, cur = [], lo
    for g0, g1 in sorted(gaps):
        if g1 <= cur or g0 >= hi:
            continue
        if g0 > cur:
            parts.append((cur, g0))
        cur = max(cur, g1)
    if cur < hi:
        parts.append((cur, hi))
    if vertical:
        return [((x0, a), (x0, b)) for a, b in parts]
    return [((a, y0), (b, y0)) for a, b in parts]


def is_obstacle(item: dict) -> bool:
    """地毯能踩，其余家具都绕开。"""
    return "rug" not in str(item.get("id", "")).lower()


class NavGrid:
    def __init__(self, plan: dict, cell: float = CELL):
        self.cell = cell
        w, h = (float(v) for v in plan["outline"])
        self.w, self.h = w, h
        self.nx, self.ny = int(math.ceil(w / cell)), int(math.ceil(h / cell))
        doors = [d["at"] for d in plan.get("doors") or []]
        walls = [s for wall in plan.get("walls") or [] for s in _subtract_doors(wall, doors)]
        glass = [((float(g["line"][0]), float(g["line"][1])), (float(g["line"][2]), float(g["line"][3])))
                 for g in plan.get("windows") or [] if g.get("line")]
        furn = [f for items in (plan.get("furniture") or {}).values() for f in items if is_obstacle(f)]
        self.free = [[True] * self.ny for _ in range(self.nx)]
        for i in range(self.nx):
            for j in range(self.ny):
                p = self.center(i, j)
                self.free[i][j] = self._open(p, walls, glass, furn)

    def center(self, i: int, j: int) -> tuple[float, float]:
        return ((i + 0.5) * self.cell, (j + 0.5) * self.cell)

    def cell_of(self, p) -> tuple[int, int]:
        return (min(self.nx - 1, max(0, int(p[0] / self.cell))), min(self.ny - 1, max(0, int(p[1] / self.cell))))

    def _open(self, p, walls, glass, furn) -> bool:
        x, y = p
        if not (WALL_R <= x <= self.w - WALL_R and WALL_R <= y <= self.h - WALL_R):
            return False
        if any(_seg_dist(p, a, b) < WALL_R for a, b in walls):
            return False
        if any(_seg_dist(p, a, b) < GLASS_R for a, b in glass):
            return False
        for f in furn:
            if f.get("rect"):
                x0, y0, x1, y1 = (float(v) for v in f["rect"])
                if x0 - FURN_R <= x <= x1 + FURN_R and y0 - FURN_R <= y <= y1 + FURN_R:
                    # 圆角：长方形四个角外面那一小块算能走
                    cx, cy = min(max(x, x0), x1), min(max(y, y0), y1)
                    if math.hypot(x - cx, y - cy) < FURN_R:
                        return False
            elif f.get("circle"):
                cx, cy, r = (float(v) for v in f["circle"])
                if math.hypot(x - cx, y - cy) < r + FURN_R:
                    return False
        return True

    def is_free(self, p) -> bool:
        i, j = self.cell_of(p)
        return self.free[i][j]

    def clear(self, a, b) -> bool:
        """a 到 b 的直线上每一处都能走。"""
        n = max(1, int(math.dist(a, b) / (self.cell * 0.5)))
        return all(self.is_free((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n)) for k in range(n + 1))

    def _nearest_free(self, p) -> tuple[int, int] | None:
        start = self.cell_of(p)
        if self.free[start[0]][start[1]]:
            return start
        best, best_d = None, math.inf
        for i in range(self.nx):
            for j in range(self.ny):
                if self.free[i][j]:
                    d = math.dist(self.center(i, j), p)
                    if d < best_d:
                        best, best_d = (i, j), d
        return best

    def _astar(self, s, e) -> list | None:
        steps = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                 (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2)), (-1, 1, math.sqrt(2)), (-1, -1, math.sqrt(2))]
        g = {s: 0.0}
        prev: dict = {s: None}
        heap = [(math.dist(s, e), s)]
        done = set()
        while heap:
            _, c = heapq.heappop(heap)
            if c in done:
                continue
            if c == e:
                out = []
                while c is not None:
                    out.append(c)
                    c = prev[c]
                return out[::-1]
            done.add(c)
            for di, dj, w in steps:
                n = (c[0] + di, c[1] + dj)
                if not (0 <= n[0] < self.nx and 0 <= n[1] < self.ny) or not self.free[n[0]][n[1]]:
                    continue
                if di and dj and not (self.free[c[0] + di][c[1]] and self.free[c[0]][c[1] + dj]):
                    continue          # 不从两个障碍物的夹角中间斜着挤过去
                ng = g[c] + w
                if ng < g.get(n, math.inf):
                    g[n], prev[n] = ng, c
                    heapq.heappush(heap, (ng + math.dist(n, e), n))
        return None

    def route(self, a, b) -> list[tuple[float, float]] | None:
        """从 a 走到 b 的折线（米，含起点终点）；走不通返回 None。"""
        a, b = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
        s, e = self._nearest_free(a), self._nearest_free(b)
        if s is None or e is None:
            return None
        cells = self._astar(s, e)
        if cells is None:
            return None
        start = a if self.is_free(a) else self.center(*s)
        end = b if self.is_free(b) else self.center(*e)
        # 输出会保留三位小数；必须用同样的坐标做可见性检查，否则浮点舍入
        # 可能让拉直后的线跨进相邻的障碍格（例如书架到浴缸的第一段）。
        raw = [tuple(round(v, 3) for v in p)
               for p in [start] + [self.center(*c) for c in cells[1:-1]] + [end]]
        pts = [raw[0]]
        k = 0
        while k < len(raw) - 1:          # 拉直：从当前点往后找最远的、看得见的点
            nxt = k + 1
            for m in range(len(raw) - 1, k, -1):
                if self.clear(raw[k], raw[m]):
                    nxt = m
                    break
            pts.append(raw[nxt])
            k = nxt
        out = ([a] if start != a else []) + pts + ([b] if end != b else [])
        clean = []
        for p in out:
            q = (round(p[0], 3), round(p[1], 3))
            if not clean or math.dist(clean[-1], q) > 1e-6:
                clean.append(q)
        return clean if len(clean) >= 2 else [clean[0], clean[0]]


def load(path: str | Path) -> NavGrid | None:
    """读户型图、铺好格子（同一个文件只铺一次，文件改了重铺）。读不了返回 None（退回按门走）。"""
    p = Path(path)
    try:
        key = (str(p.resolve()), p.stat().st_mtime)
    except OSError:
        return None
    if key not in _CACHE:
        try:
            plan = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            _CACHE[key] = NavGrid(plan) if plan.get("outline") else None
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
            _CACHE[key] = None
    return _CACHE[key]

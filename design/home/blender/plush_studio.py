"""玩偶近景小棚：只摆兔子和小熊（不搭房子），用来对着设计图调造型。

    python plush_studio.py --render out.png [--no-soft] [--samples 64] [--size 1200x800] [--angle 0]

--angle：相机绕着玩偶转多少度（0 = 正面，30 = 偏右前方）。
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_home as B  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", required=True)
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--size", default="1200x800")
    ap.add_argument("--angle", type=float, default=0.0)
    ap.add_argument("--no-soft", action="store_true")
    ap.add_argument("--only", default="", help="bunny / bear / white：只摆一只")
    args = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    import furniture as F
    import plush
    col = B.collection("玩偶")
    F.K.update({"box": B.box, "plane": B.plane, "hexcol": B.hexcol, "CEIL": 2.8, "col": col, "soft": not args.no_soft,
              "plush_fur": 1.0})
    floor = F._mat("棚子地面", "#f6e3df", rough=0.8)
    B.box("地面", -3, -3, -0.01, 3, 3, 0, floor, col)
    B.box("背景", -3, 0.6, 0, 3, 0.62, 3, F._mat("棚子背景", "#f8e9e6", rough=0.9), col)
    H = 0.36
    if args.only in ("", "bunny"):
        plush.bunny((-0.22 if not args.only else 0, 0, 0), H, color="pink")
    if args.only in ("", "bear"):
        plush.bear((0.22 if not args.only else 0, 0, 0), H, color="cream")
    if args.only == "white":
        plush.bunny((0, 0, 0), H, color="white")

    # 灯：前上方一盏大柔光 + 侧面补光 + 暖色环境
    for name, loc, size, power in (("主光", (-0.8, -1.4, 1.4), 1.6, 120), ("补光", (1.2, -0.6, 0.6), 1.2, 50)):
        ld = bpy.data.lights.new(name, "AREA")
        ld.size = size
        ld.energy = power
        ld.color = (1.0, 0.94, 0.9)
        lo = bpy.data.objects.new(name, ld)
        col.objects.link(lo)
        lo.location = loc
        dx, dy, dz = (0.0 - loc[0], 0.0 - loc[1], 0.2 - loc[2])
        lo.rotation_euler = (math.atan2(math.hypot(dx, dy), -dz), 0, math.atan2(dy, dx) - math.pi / 2)
    w = bpy.data.worlds.new("棚子")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (1.0, 0.92, 0.9, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.4
    bpy.context.scene.world = w

    a = math.radians(args.angle)
    dist = 1.25 if not args.only else 0.85
    look = (0, 0, 0.17)
    loc = (dist * math.sin(a), -dist * math.cos(a), 0.3)
    B.CAMERAS["_plush"] = {"loc": loc, "look": look, "lens": 50}
    ns = argparse.Namespace(samples=args.samples, size=args.size, exposure=0.0)
    B.setup_render(ns)
    B.setup_camera("_plush")
    sc = bpy.context.scene
    sc.render.filepath = str(Path(args.render).resolve())
    bpy.ops.render.render(write_still=True)
    print("rendered", args.render)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

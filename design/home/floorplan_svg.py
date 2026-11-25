"""户型数据（floorplan.yaml）→ 户型图（floorplan.svg）。

    python design/home/floorplan_svg.py

SVG 里的中文用浏览器的字体显示（直接用浏览器打开 floorplan.svg 看）。
"""
from __future__ import annotations

import sys
from html import escape
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
S = 70.0          # 每米多少像素
PAD = 90.0

ROOM_FILL = {"bedroom": "#fde4ec", "living": "#fff0e6", "kitchen": "#fff7e0", "hall": "#f3eee8", "bath": "#e9f3f5", "closet": "#f6eaf2"}
FURN_FILL = {"bedroom": "#f7b8cb", "living": "#f9c9b0", "kitchen": "#f2dca0", "hall": "#d9cfc4", "bath": "#bfdde3", "closet": "#e3c6d8"}


def render(plan: dict) -> str:
    w, h = plan["outline"]
    W, H = w * S + PAD * 2 + 230, h * S + PAD * 2

    def X(x):
        return PAD + x * S

    def Y(y):
        return PAD + (h - y) * S

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" '
           'font-family="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif">',
           f'<rect width="{W:.0f}" height="{H:.0f}" fill="#fffdfb"/>',
           f'<text x="{PAD}" y="40" font-size="22" fill="#6b4a55" font-weight="bold">{escape(plan["name"])}'
           f'（户型草案 v{plan["version"]}，约 {w * h:.0f} 平方米，层高 {plan["ceiling_m"]} 米）</text>']
    for r in plan["rooms"]:
        x0, y0, x1, y1 = r["rect"]
        out.append(f'<rect x="{X(x0):.1f}" y="{Y(y1):.1f}" width="{(x1 - x0) * S:.1f}" height="{(y1 - y0) * S:.1f}" '
                   f'fill="{ROOM_FILL.get(r["id"], "#eee")}"/>')
    for room, items in plan.get("furniture", {}).items():
        fill = FURN_FILL.get(room, "#ccc")
        for f in items:
            if "circle" in f:
                cx, cy, rad = f["circle"]
                op = "0.45" if "rug" in f["id"] else "0.9"
                out.append(f'<circle cx="{X(cx):.1f}" cy="{Y(cy):.1f}" r="{rad * S:.1f}" fill="{fill}" fill-opacity="{op}" '
                           'stroke="#a07080" stroke-width="1"/>')
                tx, ty = X(cx), Y(cy)
            else:
                x0, y0, x1, y1 = f["rect"]
                op = "0.45" if "rug" in f["id"] else "0.9"
                out.append(f'<rect x="{X(x0):.1f}" y="{Y(y1):.1f}" width="{(x1 - x0) * S:.1f}" height="{(y1 - y0) * S:.1f}" '
                           f'rx="4" fill="{fill}" fill-opacity="{op}" stroke="#a07080" stroke-width="1"/>')
                tx, ty = X((x0 + x1) / 2), Y((y0 + y1) / 2)
            name = f["name"]
            narrow = "rect" in f and min(f["rect"][2] - f["rect"][0], f["rect"][3] - f["rect"][1]) < 0.8
            rot = f' transform="rotate(-90 {tx:.1f} {ty:.1f})"' if narrow and (f["rect"][3] - f["rect"][1]) > \
                (f["rect"][2] - f["rect"][0]) else ""
            out.append(f'<text x="{tx:.1f}" y="{ty + 4:.1f}" font-size="11" text-anchor="middle" fill="#4a3038"{rot}>'
                       f'{escape(name)}</text>')
    for r in plan["rooms"]:
        x0, y0, x1, y1 = r["rect"]
        lx, ly = (X(r["label_at"][0]), Y(r["label_at"][1])) if r.get("label_at") else (X(x0) + 8, Y(y1) + 22)
        label = f'{r["name"]} {((x1 - x0) * (y1 - y0)):.0f}㎡'
        out.append(f'<rect x="{lx - 4:.1f}" y="{ly - 17:.1f}" width="{len(label) * 13 + 8}" height="23" rx="4" '
                   'fill="#ffffff" fill-opacity="0.8"/>')
        out.append(f'<text x="{lx:.1f}" y="{ly:.1f}" font-size="16" font-weight="bold" fill="#8a5a6a">'
                   f'{escape(label)}</text>')
    for x0, y0, x1, y1 in plan["walls"]:
        out.append(f'<line x1="{X(x0):.1f}" y1="{Y(y0):.1f}" x2="{X(x1):.1f}" y2="{Y(y1):.1f}" stroke="#5a4048" '
                   'stroke-width="7" stroke-linecap="square"/>')
    for win in plan.get("windows", []):
        x0, y0, x1, y1 = win["line"]
        out.append(f'<line x1="{X(x0):.1f}" y1="{Y(y0):.1f}" x2="{X(x1):.1f}" y2="{Y(y1):.1f}" stroke="#7fc3e8" '
                   'stroke-width="9"/>')
        n = int((y1 - y0) / win.get("mullion_every_m", 1.5))
        for i in range(1, n + 1):
            yy = y0 + (y1 - y0) * i / (n + 1)
            out.append(f'<line x1="{X(x0) - 5:.1f}" y1="{Y(yy):.1f}" x2="{X(x0) + 5:.1f}" y2="{Y(yy):.1f}" '
                       'stroke="#3d7fa6" stroke-width="2"/>')
        for o in win.get("openable", []):
            a, b = o["y"]
            out.append(f'<path d="M {X(x0):.1f} {Y(a):.1f} L {X(x0) - (b - a) * S:.1f} {Y(a):.1f} A {(b - a) * S:.1f} '
                       f'{(b - a) * S:.1f} 0 0 0 {X(x0):.1f} {Y(b):.1f}" fill="none" stroke="#3d7fa6" '
                       'stroke-dasharray="4 3"/>')
        out.append(f'<text x="{X(x1) + 14:.1f}" y="{Y((y0 + y1) / 2):.1f}" font-size="14" fill="#3d7fa6" '
                   f'transform="rotate(90 {X(x1) + 14:.1f} {Y((y0 + y1) / 2):.1f})" text-anchor="middle">'
                   f'{escape(win["name"])}</text>')
    for d in plan.get("doors", []):
        x0, y0, x1, y1 = d["at"]
        out.append(f'<line x1="{X(x0):.1f}" y1="{Y(y0):.1f}" x2="{X(x1):.1f}" y2="{Y(y1):.1f}" stroke="#fffdfb" '
                   'stroke-width="9"/>')
        L = max(abs(x1 - x0), abs(y1 - y0)) * S
        default = "east" if x0 == x1 else "north"
        dx, dy = {"east": (1, 0), "west": (-1, 0), "north": (0, -1), "south": (0, 1)}[d.get("swing", default)]
        cx, cy = X(x0), Y(y0)                       # 门轴
        sx, sy = cx + dx * L, cy + dy * L           # 门开到 90° 时门扇的另一头
        ex_, ey_ = X(x1), Y(y1)                     # 门关上时门扇的另一头
        sweep = 1 if (sx - cx) * (ey_ - cy) - (sy - cy) * (ex_ - cx) > 0 else 0
        out.append(f'<path d="M {cx:.1f} {cy:.1f} L {sx:.1f} {sy:.1f} A {L:.1f} {L:.1f} 0 0 {sweep} '
                   f'{ex_:.1f} {ey_:.1f}" fill="none" stroke="#a07080" stroke-width="1.5"/>')
    # 江景说明 + 指北针 + 比例尺
    ex = X(w) + 60
    lines = ["→ 东：黄浦江", "对岸：陆家嘴滨江步道", "正前方偏左：东方明珠", "右后：金茂、环球、上海中心", "楼下：外滩（南京东路口）",
             f"约 {plan['floor_height_m']} 米高"]
    for i, t in enumerate(lines):
        out.append(f'<text x="{ex:.1f}" y="{PAD + 40 + i * 24:.1f}" font-size="14" fill="#3d7fa6">{escape(t)}</text>')
    out.append(f'<g transform="translate({ex + 40:.1f},{H - 150:.1f})"><polygon points="0,-30 9,8 0,0 -9,8" fill="#6b4a55"/>'
               '<text x="0" y="28" font-size="14" text-anchor="middle" fill="#6b4a55">北</text></g>')
    out.append(f'<line x1="{PAD}" y1="{H - 40}" x2="{PAD + S}" y2="{H - 40}" stroke="#6b4a55" stroke-width="3"/>'
               f'<text x="{PAD + S + 8}" y="{H - 35}" font-size="13" fill="#6b4a55">1 米</text>')
    out.append("</svg>")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    src = Path(argv[1]) if len(argv) > 1 else HERE / "floorplan.yaml"
    dst = src.with_suffix(".svg")
    plan = yaml.safe_load(src.read_text(encoding="utf-8"))
    dst.write_text(render(plan), encoding="utf-8")
    print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

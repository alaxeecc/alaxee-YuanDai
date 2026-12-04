"""桌面 / 任务栏 / 托盘图标的几个方向（12-03 他说：现在的图标元素很多，和主流图标不一样，放在桌面上并不好看，暂时没有好想法）。

只是给他挑方向用的草图，不进软件。每个方向一个 SVG（256 画布），再出一张“放在桌面上什么样”的对比图：
桌面 48px、任务栏 24px、托盘 16px，深色和浅色桌面各一行，最左边一列是现在的图标。
    python design/ui/icon-directions/make.py      → 本目录下 A-*.svg … 和 preview-*.png（要 Node + puppeteer，见 /tmp/shot）
"""
from __future__ import annotations

import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def facet_star(cx: float, cy: float, R: float, r: float, light: str, dark: str, rot: float = 0) -> str:
    """四角晨星，切成 8 个三角面（一亮一暗），像现在图标里那颗棱镜星，但是平的、小尺寸也清楚。"""
    out = []
    for k in range(4):
        a = math.radians(rot + 90 * k - 90)
        tip = (cx + R * math.cos(a), cy + R * math.sin(a))
        for side, col in ((-1, light), (1, dark)):
            b = a + side * math.radians(45)
            inner = (cx + r * math.cos(b), cy + r * math.sin(b))
            out.append(f'<path d="M{cx:.1f} {cy:.1f} L{tip[0]:.1f} {tip[1]:.1f} L{inner[0]:.1f} {inner[1]:.1f}Z" fill="{col}"/>')
    return "".join(out)


def svg(body: str, defs: str = "") -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs>{defs}</defs>{body}</svg>\n'


GLOW = ('<radialGradient id="glow"><stop offset="0" stop-color="#FFE9F3" stop-opacity=".95"/>'
        '<stop offset=".35" stop-color="#F7A8C8" stop-opacity=".4"/><stop offset="1" stop-color="#F7A8C8" stop-opacity="0"/></radialGradient>')

DIRECTIONS = {
    # A：只有一颗晨星，梅子夜到樱粉的底。主流做法——一个符号、一块底，16px 也认得出
    "A-晨星": svg(
        '<rect width="256" height="256" rx="58" fill="url(#bg)"/>'
        '<circle cx="128" cy="128" r="104" fill="url(#glow)" opacity=".75"/>'
        + facet_star(128, 128, 92, 17, "#FFFFFF", "#FFC9DD"),
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2E1436"/>'
        '<stop offset=".55" stop-color="#7E3466"/><stop offset="1" stop-color="#F0909F"/></linearGradient>' + GLOW),
    # B：月亮托着晨星（现在图标的主角，只留这两个），深夜色的底
    "B-月抱星": svg(
        '<rect width="256" height="256" rx="58" fill="url(#bg)"/>'
        '<g mask="url(#cres)"><circle cx="116" cy="138" r="80" fill="url(#moon)"/></g>'
        '<circle cx="170" cy="92" r="58" fill="url(#glow)" opacity=".8"/>'
        + facet_star(170, 92, 46, 9, "#FFFFFF", "#FFC9DD"),
        '<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2A1238"/><stop offset="1" stop-color="#5E2A5C"/></linearGradient>'
        '<linearGradient id="moon" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFF4F8"/><stop offset="1" stop-color="#F0A6C6"/></linearGradient>'
        '<mask id="cres"><rect width="256" height="256" fill="#fff"/><circle cx="152" cy="110" r="68" fill="#000"/></mask>' + GLOW),
    # C：远山如黛（名字的意思）——两道像眉的远山，一颗星从山后升起，破晓的底
    "C-远山": svg(
        '<rect width="256" height="256" rx="58" fill="url(#bg)"/>'
        '<circle cx="128" cy="118" r="70" fill="url(#glow)"/>'
        + facet_star(128, 112, 50, 10, "#FFFFFF", "#FFD6E4") +
        '<path d="M0 176 C40 150 76 140 112 156 C140 168 170 150 204 140 C226 134 244 138 256 144 L256 256 L0 256Z" fill="#B85C88"/>'
        '<path d="M0 204 C34 186 70 178 108 190 C146 202 180 186 214 180 C234 177 248 180 256 184 L256 256 L0 256Z" fill="#5C2652"/>',
        '<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F6A7C1"/>'
        '<stop offset=".6" stop-color="#FFD0B4"/><stop offset="1" stop-color="#FFE7D2"/></linearGradient>' + GLOW).replace(
        '<rect width="256" height="256" rx="58" fill="url(#bg)"/>', '<clipPath id="sq"><rect width="256" height="256" rx="58"/></clipPath><g clip-path="url(#sq)"><rect width="256" height="256" fill="url(#bg)"/>', 1).replace('</svg>', '</g></svg>'),
    # D：没有底板，只有月亮和星（Windows 11 自带软件那种），颜色是界面上那条地平线的三色
    "D-无底": svg(
        '<g filter="url(#sh)"><g mask="url(#cres)"><circle cx="114" cy="140" r="96" fill="url(#hz)"/></g>'
        + facet_star(178, 84, 60, 12, "#FFFFFF", "#FFC2D8") + '</g>',
        '<linearGradient id="hz" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8E7BEA"/><stop offset=".5" stop-color="#F092C2"/><stop offset="1" stop-color="#FFC59A"/></linearGradient>'
        '<mask id="cres"><rect width="256" height="256" fill="#fff"/><circle cx="160" cy="104" r="80" fill="#000"/></mask>'
        '<filter id="sh" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="6" stdDeviation="7" flood-color="#3A1530" flood-opacity=".35"/></filter>'),
}


def main() -> None:
    for name, text in DIRECTIONS.items():
        (HERE / f"{name}.svg").write_text(text, encoding="utf-8")
    print("写好：", ", ".join(DIRECTIONS))


if __name__ == "__main__":
    main()

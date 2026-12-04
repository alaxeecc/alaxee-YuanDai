"""（历史）桌面 / 任务栏 / 托盘图标的四个方向，每个方向一天四时都做出来（12-03 他说：现在的图标元素很多，和主流图标不一样，
放在桌面上并不好看；先“大概做出来看看效果”）。

  A 晨星    一块底 + 一颗四角晨星（主流做法：一个符号，16px 也认得出）
  B 月抱星  一块底 + 月亮托着晨星（留下现在图标的两个主角）
  C 远山    一块底 + 两道像眉的远山、星从山后升起（远山如黛，名字的意思）
  D 无底    没有底板，只有月亮和星（Windows 11 自带软件那种）

每个方向 × 四个时段（night 守夜 / day 破晓 / morning 晨曦 / noon 白昼）：
  - 本目录 svg/{方向}-{时段}.svg（256 画布）
  - yuandai/webui/icons/try/{方向}-{时段}.png（256，任务栏 / 窗口用）和 {方向}-{时段}-64.png（托盘用；C 换成只有一道山的简化版）
设置里“桌面图标（试用）”选了哪个方向，托盘和任务栏就换成它（yuandai/icon_style.py），用真的桌面看效果；挑定以后再做精、换安装包里的图标。
    python design/ui/icon-directions/make.py           （要 resvg-py，和 design/ui/build_icons.py 一样）
"""
from __future__ import annotations

import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT_PNG = HERE / "png"      # 12-04 挑定了 C（做精的在 design/ui/icon-yuanshan/），试用撤掉，这些图不再进程序
OUT_SVG = HERE / "svg"
PERIODS = ("night", "day", "morning", "noon")
NAMES = {"A": "晨星", "B": "月抱星", "C": "远山", "D": "无底"}

# 一天四时的颜色（和界面的 --x-* 一套：守夜梅子夜、破晓玫瑰到蜜桃、晨曦浅蜜桃、白昼奶白带金）
PAL = {
    "night":   {"bg": ("#24102E", "#4A1E4E", "#7A3466"), "star": ("#FFFFFF", "#FFC6DE"), "glow": "#F7A8C8",
                "moon": ("#FFF4F8", "#E9A2C4"), "far": "#6E3166", "near": "#2A1030", "dot": "#FFE3F0"},
    "day":     {"bg": ("#7E2E62", "#D7608F", "#FFB69A"), "star": ("#FFFFFF", "#FFD3DF"), "glow": "#FFC2C8",
                "moon": ("#FFF6F4", "#F4B0C4"), "far": "#B9568A", "near": "#5A2050", "dot": "#FFE8EE"},
    "morning": {"bg": ("#F3A2C0", "#FFC7B4", "#FFE6CF"), "star": ("#FFFFFF", "#FFC9A6"), "glow": "#FFE0C0",
                "moon": ("#FFF0F5", "#DE7AA8"), "far": "#D97FA8", "near": "#8A3A6E", "dot": "#FFFFFF"},
    "noon":    {"bg": ("#FFE2B8", "#FFD0C8", "#F7B6D2"), "star": ("#FFFFFF", "#FFD27A"), "glow": "#FFF1C2",
                "moon": ("#FFF2EA", "#E283AE"), "far": "#E79BBE", "near": "#B05888", "dot": "#FFFFFF"},
}


def star(cx: float, cy: float, R: float, r: float, light: str, dark: str) -> str:
    """四角晨星，切成 8 个三角面（一亮一暗），像现在图标里那颗棱镜星，但是平的、小尺寸也清楚。"""
    out = []
    for k in range(4):
        a = math.radians(90 * k - 90)
        tip = (cx + R * math.cos(a), cy + R * math.sin(a))
        for side, col in ((-1, light), (1, dark)):
            b = a + side * math.radians(45)
            inner = (cx + r * math.cos(b), cy + r * math.sin(b))
            out.append(f'<path d="M{cx:.1f} {cy:.1f} L{tip[0]:.1f} {tip[1]:.1f} L{inner[0]:.1f} {inner[1]:.1f}Z" fill="{col}"/>')
    return "".join(out)


def sparks(p: dict, pts) -> str:
    return "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{p["dot"]}" opacity="{o}"/>' for x, y, r, o in pts)


def plate(p: dict, period: str, inner: str, extra_defs: str = "") -> str:
    """圆角方的底板（和 Windows / macOS 主流图标一样的外形），上面一层很淡的高光，边上一圈细亮线。"""
    a, b, c = p["bg"]
    vertical = period in ("morning", "noon")
    grad = (f'<linearGradient id="bg" x1="0" y1="0" x2="{0 if vertical else 1}" y2="1">'
            f'<stop offset="0" stop-color="{a}"/><stop offset=".55" stop-color="{b}"/><stop offset="1" stop-color="{c}"/></linearGradient>')
    defs = (grad + f'<radialGradient id="glow"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".95"/>'
            f'<stop offset=".3" stop-color="{p["glow"]}" stop-opacity=".55"/><stop offset="1" stop-color="{p["glow"]}" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".22"/>'
            '<stop offset=".45" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>'
            '<clipPath id="sq"><rect x="8" y="8" width="240" height="240" rx="54"/></clipPath>' + extra_defs)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs>{defs}</defs>'
            '<g clip-path="url(#sq)"><rect width="256" height="256" fill="url(#bg)"/>' + inner +
            '<rect width="256" height="256" fill="url(#sheen)"/></g>'
            '<rect x="8.75" y="8.75" width="238.5" height="238.5" rx="53.3" fill="none" stroke="#FFFFFF" stroke-opacity=".28" stroke-width="1.5"/></svg>\n')


def moon_defs(p: dict, cut: tuple[float, float, float]) -> str:
    cx, cy, r = cut
    return (f'<linearGradient id="moon" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p["moon"][0]}"/>'
            f'<stop offset="1" stop-color="{p["moon"][1]}"/></linearGradient>'
            f'<mask id="cres"><rect width="256" height="256" fill="#fff"/><circle cx="{cx}" cy="{cy}" r="{r}" fill="#000"/></mask>')


def icon_a(period: str, small: bool = False) -> str:
    p = PAL[period]
    inner = (f'<circle cx="128" cy="128" r="{110 if small else 100}" fill="url(#glow)" opacity=".7"/>'
             + star(128, 128, 98 if small else 88, 18 if small else 16, *p["star"]))
    if not small:
        inner += sparks(p, [(64, 62, 3.2, .8), (196, 190, 2.6, .7), (190, 70, 2, .6)])
    return plate(p, period, inner)


def icon_b(period: str, small: bool = False) -> str:
    p = PAL[period]
    inner = ('<g mask="url(#cres)"><circle cx="112" cy="140" r="82" fill="url(#moon)"/></g>'
             '<circle cx="172" cy="90" r="64" fill="url(#glow)" opacity=".85"/>'
             + star(172, 90, 54 if small else 48, 10, *p["star"]))
    if not small:
        inner += sparks(p, [(60, 58, 3, .75), (206, 196, 2.4, .6)])
    return plate(p, period, inner, moon_defs(p, (150, 112, 70)))


def icon_c(period: str, small: bool = False) -> str:
    p = PAL[period]
    if small:   # 托盘只有 16 像素：一道山、一颗大星
        inner = ('<circle cx="128" cy="112" r="84" fill="url(#glow)"/>' + star(128, 110, 70, 13, *p["star"]) +
                 f'<path d="M0 182 C44 156 84 150 128 166 C170 180 210 160 256 150 L256 256 L0 256Z" fill="{p["near"]}"/>')
        return plate(p, period, inner)
    inner = ('<circle cx="128" cy="116" r="72" fill="url(#glow)"/>' + star(128, 112, 52, 10, *p["star"]) +
             f'<path d="M0 172 C40 148 78 138 114 154 C142 166 172 148 206 138 C228 132 244 136 256 142 L256 256 L0 256Z" fill="{p["far"]}"/>'
             f'<path d="M0 204 C34 186 70 178 108 190 C146 202 180 186 214 180 C234 177 248 180 256 184 L256 256 L0 256Z" fill="{p["near"]}"/>')
    if period == "night":
        inner += sparks(p, [(50, 54, 2.6, .8), (82, 88, 1.8, .6), (204, 60, 2.2, .7), (186, 104, 1.6, .5)])
    return plate(p, period, inner)


def icon_d(period: str, small: bool = False) -> str:
    p = PAL[period]
    hz = {"night": ("#8E7BEA", "#F092C2", "#FFD09E"), "day": ("#C9568E", "#EE8FB0", "#FFC9A4"),
          "morning": ("#E07AAE", "#FFA894", "#FFD9A8"), "noon": ("#F2A0C4", "#FFB49A", "#FFD27A")}[period]
    defs = (f'<linearGradient id="hz" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{hz[0]}"/>'
            f'<stop offset=".5" stop-color="{hz[1]}"/><stop offset="1" stop-color="{hz[2]}"/></linearGradient>'
            '<mask id="cres"><rect width="256" height="256" fill="#fff"/><circle cx="160" cy="104" r="80" fill="#000"/></mask>'
            '<filter id="sh" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="6" stdDeviation="7" flood-color="#3A1530" flood-opacity=".38"/></filter>'
            '<filter id="edge" x="-10%" y="-10%" width="120%" height="120%"><feMorphology operator="dilate" radius="3" in="SourceAlpha"/>'
            '<feFlood flood-color="#3A1530" flood-opacity=".55"/><feComposite operator="in" in2="SourceAlpha"/></filter>')
    light, dark = ("#FFFFFF", "#FFC2D8") if period in ("night", "day") else ("#FFFFFF", "#F59AB8")
    body = ('<g mask="url(#cres)"><circle cx="114" cy="140" r="96" fill="url(#hz)"/></g>'
            + star(178, 84, 64 if small else 60, 12, light, dark))
    # 浅色桌面上星看不清：描一圈很细的深梅子色边
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs>{defs}</defs>'
            f'<g filter="url(#sh)"><g stroke="#4A1E44" stroke-opacity=".5" stroke-width="5" stroke-linejoin="round">{body}</g>{body}</g></svg>\n')


MAKERS = {"A": icon_a, "B": icon_b, "C": icon_c, "D": icon_d}


def main() -> None:
    import resvg_py  # type: ignore
    OUT_PNG.mkdir(parents=True, exist_ok=True)
    OUT_SVG.mkdir(parents=True, exist_ok=True)
    for old in OUT_SVG.glob("*.svg"):
        old.unlink()
    for old in HERE.glob("?-*.svg"):          # 第一版草图（只有一个时段）
        old.unlink()
    for key, make in MAKERS.items():
        for period in PERIODS:
            big, small = make(period), make(period, small=True)
            (OUT_SVG / f"{key}-{period}.svg").write_text(big, encoding="utf-8")
            (OUT_SVG / f"{key}-{period}-small.svg").write_text(small, encoding="utf-8")
            (OUT_PNG / f"{key}-{period}.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=big, width=256, height=256)))
            (OUT_PNG / f"{key}-{period}-64.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=small, width=64, height=64)))
    print("写好：", ", ".join(f"{k} {v}" for k, v in NAMES.items()), "× 四个时段 →", OUT_PNG.relative_to(ROOT))


if __name__ == "__main__":
    main()

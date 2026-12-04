"""远山 v15：在现在这版（v14 远山）上改，不换创意（12-04 他说“还是从远黛原本的图标和 UI 风格上下功夫，改这一版”）。

和 v14 比改了什么——都从图标 V13 / 曦光界面里拿：
  1. 晨星：v14 是 8 个直边三角拼的十字，硬；改成 V13 那颗棱镜星的弧边：四个尖之间是向里弯的弧，切面一亮一暗还在。
  2. 天色：v14 的破晓是深梅子色，和软件不像；改成 V13 / 界面的玫瑰到蜜桃（守夜还是深夜色）。
  3. 远山：三道眉还在，山脊上加一道被晨光照亮的细边，远处那道柔一点（雾里），山和山之间的雾更软。
  4. 边框：V13 那圈珍珠色的亮边 + 顶上的柔光，不再是一条细线。
  5. 月牙（可选，preview 里 B 行）：V13 的“月牙守夜，晨星破晓”——一弯半透明的月牙在星的左后方。

只出预览（preview_v15.png），他点头之后再把 make.py 换成这一版、重新生成 icons/desk 和 app.ico。

    .venv/bin/python design/ui/icon-yuanshan/make_v15.py
"""
from __future__ import annotations

import io
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make as v14  # noqa: E402

PERIODS = ("night", "day", "morning", "noon")

PAL = {
    "night": dict(sky=("#1E0E28", "#3E1A47", "#6E2E62"), halo="#F7A8C8", halo_o=.9,
                  far="#9A5288", mid="#58265A", near="#24102C", lit="#FFC6E0", lit_o=.55, mist="#F3B5D3", mist_o=.18,
                  star=("#FFFFFF", "#FFBFDA"), moon="#F6E6F4", moon_o=.42, dots=True, rim=None,
                  frame=("#F6D9EA", .45)),
    "day": dict(sky=("#B84A88", "#E6869F", "#FFC2AC"), halo="#FFE4CC", halo_o=1,
                far="#EFA2C2", mid="#C46A9C", near="#7A3266", lit="#FFE8DC", lit_o=.75, mist="#FFE6E0", mist_o=.38,
                star=("#FFFFFF", "#E2709E"), moon="#FFFFFF", moon_o=.38, dots=False, rim=("#8E3468", .42), core=.55,
                frame=("#FFFFFF", .55)),
    "morning": dict(sky=("#D873A6", "#F2A6BC", "#FFDCC8"), halo="#FFF4DC", halo_o=1,
                    far="#F3B6CE", mid="#D47DA8", near="#94467A", lit="#FFF4EA", lit_o=.8, mist="#FFFFFF", mist_o=.45,
                    star=("#FFFFFF", "#D9659C"), moon="#FFFFFF", moon_o=.42, dots=False, rim=("#94407A", .45), core=.45,
                    frame=("#FFFFFF", .6)),
    "noon": dict(sky=("#EC98B8", "#FFCCD4", "#FFEEE2"), halo="#FFF6D6", halo_o=1,
                 far="#F6BED4", mid="#E192B6", near="#AE5888", lit="#FFFFFF", lit_o=.8, mist="#FFFFFF", mist_o=.5,
                 star=("#FFFFFF", "#E0952A"), moon="#FFFFFF", moon_o=.45, dots=False, rim=("#A0507A", .45), core=.45,
                 frame=("#FFFFFF", .6)),
}


SMALL_DARK = {"night": "#FFD6E8", "day": "#FFD9E6", "morning": "#FFD3E2", "noon": "#F6C27A"}


def _pt(cx, cy, rad, ang):
    a = math.radians(ang)
    return (cx + rad * math.cos(a), cy + rad * math.sin(a))


def star(cx: float, cy: float, R: float, r: float, light: str, dark: str, mono: str | None = None) -> str:
    """V13 那颗棱镜星（✦）：四个尖，尖和尖之间是向里收的弧（不是直边），竖的尖长一点；每个尖左右两半一亮一暗。
    r 是星腰（两尖之间最窄处离中心多远）。"""
    def rad(ang):                                     # 竖的两个尖长，横的短一点
        return R if round(ang) % 180 in (90, -90 % 180) else R * .82
    k = max(0.0, (r - .177 * R) / .75)                # 由星腰反推控制点离中心多远（三次贝塞尔中点公式）
    out = []
    for i in range(4):
        ang = 90 * i - 90
        tip = _pt(cx, cy, rad(ang), ang)
        for side, col in ((-1, light), (1, dark)):
            ang2 = ang + side * 90
            nxt = _pt(cx, cy, rad(ang2), ang2)
            c1 = _pt(cx, cy, k, ang + side * 25)
            c2 = _pt(cx, cy, k, ang2 - side * 25)
            # de Casteljau：在 t=.5 把弧切开，只要靠这个尖的前一半
            L = lambda p0, p1: ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
            a1 = L(tip, c1); bb = L(c1, c2); a2 = L(a1, bb); m = L(a2, L(bb, L(c2, nxt)))
            out.append(f'<path d="M{cx:.2f} {cy:.2f}L{tip[0]:.2f} {tip[1]:.2f}C{a1[0]:.2f} {a1[1]:.2f} {a2[0]:.2f} {a2[1]:.2f} {m[0]:.2f} {m[1]:.2f}Z" '
                       f'fill="{mono or col}"/>')
    return "".join(out)


def svg(period: str, small: bool = False, moon: bool = False, pulse: float = 0.0, sleep: bool = False) -> str:
    p = PAL[period]
    a, b, c = p["sky"]
    halo_o = p["halo_o"] * (0.55 if sleep else 1.0) * (0.8 + 0.2 * pulse)
    grow = 1 + 0.1 * pulse - (0.14 if sleep else 0)
    light, dark = p["star"]
    if sleep:
        light, dark = "#E9D6E6", "#B58FB4"
    defs = (
        f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{a}"/>'
        f'<stop offset=".55" stop-color="{b}"/><stop offset="1" stop-color="{c}"/></linearGradient>'
        f'<radialGradient id="halo"><stop offset="0" stop-color="#FFFFFF" stop-opacity="{p.get("core", .95)}"/>'
        f'<stop offset=".25" stop-color="{p["halo"]}" stop-opacity=".75"/><stop offset="1" stop-color="{p["halo"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="far" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["far"]}"/><stop offset="1" stop-color="{p["mid"]}"/></linearGradient>'
        f'<linearGradient id="mid" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["mid"]}"/><stop offset="1" stop-color="{p["near"]}"/></linearGradient>'
        f'<linearGradient id="near" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["near"]}"/><stop offset="1" stop-color="{p["near"]}" stop-opacity=".92"/></linearGradient>'
        f'<linearGradient id="mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["mist"]}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{p["mist"]}" stop-opacity="{p["mist_o"]}"/><stop offset="1" stop-color="{p["mist"]}" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".22"/>'
        '<stop offset=".35" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>'
        f'<radialGradient id="moonG" cx=".75" cy=".3" r=".9"><stop offset="0" stop-color="{p["moon"]}" stop-opacity="1"/>'
        f'<stop offset="1" stop-color="{p["moon"]}" stop-opacity=".55"/></radialGradient>'
        '<mask id="cres"><rect width="256" height="256" fill="#000"/><circle cx="84" cy="100" r="56" fill="#fff"/>'
        '<circle cx="110" cy="84" r="50" fill="#000"/></mask>'
        '<filter id="soft" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="1.6"/></filter>'
        '<filter id="softer" x="-10%" y="-20%" width="120%" height="140%"><feGaussianBlur stdDeviation="4"/></filter>'
        '<clipPath id="sq"><rect x="8" y="8" width="240" height="240" rx="56"/></clipPath>'
    )
    rim = ""
    if small:
        # 小尺寸：星胖一点、切面差别小一点（小了一亮一暗会糊成碎块），浅色天上描一圈更明显的梅子色边
        cx, cy, R, r = 128, 112, 90 * grow, 34 * grow
        sl, sd = (light, SMALL_DARK.get(period, light)) if not sleep else (light, dark)
        if p["rim"]:
            col, op = p["rim"]
            rim = (f'<g opacity="{min(1, op * 1.5):.2f}" stroke="{col}" stroke-width="16" stroke-linejoin="round">'
                   + star(cx, cy, R, r, col, col, col) + '</g>')
        body = (f'<circle cx="{cx}" cy="{cy}" r="{98 * (1 + .1 * pulse):.1f}" fill="url(#halo)" opacity="{halo_o * .7:.2f}"/>'
                + rim + star(cx, cy, R, r, sl, sd)
                + f'<path d="{v14.ONE}" fill="url(#near)"/>'
                + f'<path d="{v14.ONE}" fill="none" stroke="{p["lit"]}" stroke-opacity="{p["lit_o"]}" stroke-width="7"/>')
    else:
        cx, cy, R, r = (146, 110, 62 * grow, 19 * grow) if moon else (128, 114, 66 * grow, 20 * grow)
        dots = ""
        if p["dots"] and not sleep:
            dots = "".join(f'<circle cx="{x}" cy="{y}" r="{rr}" fill="#FFE6F2" opacity="{o}"/>'
                           for x, y, rr, o in ((206, 52, 2.4, .85), (60, 52, 1.8, .6), (222, 96, 1.5, .5), (176, 40, 1.4, .5), (40, 92, 1.3, .4)))
        moon_svg = (f'<rect width="256" height="256" fill="url(#moonG)" mask="url(#cres)" opacity="{p["moon_o"] * (0.7 if sleep else 1):.2f}"/>'
                    if moon else "")
        if p["rim"]:
            col, op = p["rim"]
            rim = f'<g opacity="{op}" filter="url(#soft)">{star(cx, cy, R + 4, r + 4, col, col, col)}</g>'
        lit = lambda d, w, o: f'<path d="{d}" fill="none" stroke="{p["lit"]}" stroke-opacity="{p["lit_o"] * o:.2f}" stroke-width="{w}"/>'
        body = (dots + moon_svg
                + f'<circle cx="{cx}" cy="{cy + 6}" r="{96 * (1 + .1 * pulse):.1f}" fill="url(#halo)" opacity="{halo_o:.2f}"/>'
                + rim + star(cx, cy, R, r, light, dark)
                + f'<g filter="url(#soft)"><path d="{v14.FAR}" fill="url(#far)"/>{lit(v14.FAR, 2, .6)}</g>'
                + '<rect x="0" y="132" width="256" height="78" fill="url(#mist)" filter="url(#softer)"/>'
                + f'<path d="{v14.MID}" fill="url(#mid)"/>{lit(v14.MID, 2.2, .8)}'
                + '<rect x="0" y="172" width="256" height="48" fill="url(#mist)" opacity=".75" filter="url(#softer)"/>'
                + f'<path d="{v14.NEAR}" fill="url(#near)"/>{lit(v14.NEAR, 2.4, 1)}')
    fc, fo = p["frame"]
    sw = 7 if small else 4
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs>{defs}</defs>'
            f'<g clip-path="url(#sq)"><rect width="256" height="256" fill="url(#sky)"/>{body}'
            '<rect width="256" height="256" fill="url(#sheen)"/></g>'
            f'<rect x="{8 + sw / 2:.1f}" y="{8 + sw / 2:.1f}" width="{240 - sw:.1f}" height="{240 - sw:.1f}" rx="{56 - sw / 2:.1f}" '
            f'fill="none" stroke="{fc}" stroke-opacity="{fo}" stroke-width="{sw}"/>'
            f'<rect x="{8 + sw + 1:.1f}" y="{8 + sw + 1:.1f}" width="{240 - 2 * sw - 2:.1f}" height="{240 - 2 * sw - 2:.1f}" rx="{56 - sw - 1:.1f}" '
            f'fill="none" stroke="#FFFFFF" stroke-opacity=".12" stroke-width="1.2"/></svg>\n')


def preview() -> None:
    """一张图对比：v14（现在桌面上那版）/ v15 A（改好的）/ v15 B（再加 V13 的月牙），四个时段，各放在深浅桌面和任务栏、托盘里。"""
    from PIL import Image, ImageDraw, ImageFont
    font = None
    for f in ("/tmp/fonts/NotoSansSC_400Regular.ttf",):
        try:
            font = ImageFont.truetype(f, 20); small_font = ImageFont.truetype(f, 14)
        except OSError:
            pass
    if font is None:
        font = small_font = ImageFont.load_default()
    R = lambda s, n: Image.open(io.BytesIO(v14.render(s, n))).convert("RGBA")
    rows = [("现在（v14）", lambda p, sm=False: v14.svg(p, small=sm)),
            ("改后 A", lambda p, sm=False: svg(p, small=sm)),
            ("改后 B · 加月牙", lambda p, sm=False: svg(p, small=sm, moon=True))]
    colw, rowh, left, top = 300, 200, 190, 50
    W, H = left + colw * 4, top + rowh * len(rows) + 30
    im = Image.new("RGB", (W, H), (22, 16, 22))
    d = ImageDraw.Draw(im)
    names = {"night": "守夜", "day": "破晓", "morning": "晨曦", "noon": "白昼"}
    for j, p in enumerate(PERIODS):
        d.text((left + j * colw + 10, 12), names[p], fill=(235, 220, 228), font=font)
    d.text((14, H - 26), "每格：左边大图；右边上下是深色 / 浅色桌面上的桌面图标、任务栏、托盘", fill=(150, 135, 145), font=small_font)
    for i, (label, fn) in enumerate(rows):
        y = top + i * rowh
        d.text((14, y + 80), label, fill=(240, 220, 230), font=font)
        for j, p in enumerate(PERIODS):
            x = left + j * colw
            big = R(fn(p), 120)
            im.paste(big, (x + 6, y + 6), big)
            for k, (bg, bar) in enumerate((((18, 40, 78), (32, 32, 32)), ((196, 214, 232), (243, 243, 243)))):
                bx, by = x + 140, y + 6 + k * 92
                d.rectangle([bx, by, bx + 150, by + 86], fill=bg)
                d.rectangle([bx, by + 52, bx + 150, by + 86], fill=bar)
                ic = R(fn(p), 44); im.paste(ic, (bx + 8, by + 4), ic)
                tb = R(fn(p, True), 30); im.paste(tb, (bx + 10, by + 54), tb)
                tr = R(fn(p, True), 20); im.paste(tr, (bx + 120, by + 59), tr)
                if i == 0 and j == 0:
                    pass
    im.save(HERE / "preview_v15.png")


if __name__ == "__main__":
    (HERE / "svg_v15").mkdir(exist_ok=True)
    for p in PERIODS:
        (HERE / "svg_v15" / f"v15-{p}.svg").write_text(svg(p), encoding="utf-8")
        (HERE / "svg_v15" / f"v15-{p}-moon.svg").write_text(svg(p, moon=True), encoding="utf-8")
        (HERE / "svg_v15" / f"v15-{p}-small.svg").write_text(svg(p, small=True), encoding="utf-8")
    preview()
    print("preview_v15.png")

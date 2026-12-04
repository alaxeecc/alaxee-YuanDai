"""远黛的桌面图标：C 远山（12-04 他从 A～D 里挑定 C，“图标可以开始”）。

远山如黛——名字的意思：一块天色的底，三道像眉的远山一层比一层深，山间一层雾，晨星从山后升起。
和图标 V13 一样跟着一天四时换天色（守夜 / 破晓 / 晨曦 / 白昼），也跟着她：在想事情时托盘里的星呼吸，睡着了星暗下去。

只用在桌面上：桌面快捷方式、远黛.exe、安装包、任务栏 / Alt+Tab、托盘。软件里面照旧是无框的 V13 图标和动画（他定的）。

每个尺寸单独画、单独渲染（不是从 256 缩小）：
  16–32 像素   一道山、一颗大星（小了三道山会糊成一片）
  48 以上       三道山 + 雾 + 星光
输出（yuandai/webui/icons/desk/）：
  yuanshan-{时段}.ico          任务栏 / 窗口图标（16 20 24 32 40 48 64 128 256）
  yuanshan-{时段}-256.png      预览
  yuanshan-{时段}-64.png       托盘
  yuanshan-{时段}-think-NN.png 托盘：她在想事情，星呼吸（12 帧）
  yuanshan-sleep-64.png        托盘：她睡着了
  ../app.ico                   远黛.exe / 安装包 / 快捷方式（破晓那张：桌面上一直是它，Windows 不会按钟点换快捷方式的图标）
  本目录 svg/ 和 preview.png（深色 / 浅色桌面、任务栏、托盘里的样子）

    .venv/bin/python design/ui/icon-yuanshan/make.py      （要 resvg-py、Pillow）
"""
from __future__ import annotations

import io
import math
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "yuandai" / "webui" / "icons" / "desk"
APP_ICO = ROOT / "yuandai" / "webui" / "icons" / "app.ico"
PERIODS = ("night", "day", "morning", "noon")
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SMALL_MAX = 32          # 这个尺寸及以下用简化版
FRAMES = 12

# 一天四时（和界面 --x-* 、图标 V13 一套）
PAL = {
    "night": dict(sky=("#1A0C26", "#36163F", "#62295A"), halo="#F7A8C8", halo_o=.85,
                  far="#8A4580", mid="#4E2052", near="#21102A", mist="#F3B5D3", mist_o=.16,
                  star=("#FFFFFF", "#FFC2DC"), edge=("#FFFFFF", .22), dots=True),
    "day": dict(sky=("#5A2256", "#B94E80", "#FFA48E"), halo="#FFD0A8", halo_o=.9,
                far="#D27AA2", mid="#93386F", near="#4A1A44", mist="#FFE0DA", mist_o=.3,
                star=("#FFFFFF", "#FFC8D6"), edge=("#FFFFFF", .26), dots=False),
    "morning": dict(sky=("#F2A2C2", "#FFC6B6", "#FFE6D2"), halo="#FFF3DC", halo_o=1,
                    far="#ECA6C4", mid="#D16F9F", near="#8C3A6E", mist="#FFFFFF", mist_o=.5,
                    star=("#FFFFFF", "#E8798E"), edge=("#8C3A6E", .22), dots=False, rim=("#B04A7C", .26), core=.45),
    "noon": dict(sky=("#FFF0DC", "#FFD9C9", "#F8BFD3"), halo="#FFF6D6", halo_o=1,
                 far="#F2B3CD", mid="#DC84AE", near="#A44A7E", mist="#FFFFFF", mist_o=.55,
                 star=("#FFFFFF", "#E59A2C"), edge=("#A44A7E", .22), dots=False, rim=("#B0587F", .26), core=.45),
}

# 三道远山（像眉：两个缓缓的峰，一层比一层近、一层比一层深）
FAR = "M0 166 C30 150 58 134 92 142 C116 148 130 160 156 150 C182 140 214 122 256 136 V256 H0Z"
MID = "M0 190 C30 178 64 166 100 175 C132 184 158 178 190 166 C216 158 238 160 256 166 V256 H0Z"
NEAR = "M0 216 C40 202 82 198 122 208 C160 218 200 204 256 196 V256 H0Z"
ONE = "M0 178 C52 150 96 150 132 166 C170 182 210 168 256 152 V256 H0Z"     # 小尺寸：一道山


def star(cx: float, cy: float, R: float, r: float, light: str, dark: str) -> str:
    """四角晨星：8 个三角面一亮一暗，和 V13 那颗棱镜星同一个形状，平涂、小也清楚。"""
    out = []
    for k in range(4):
        a = math.radians(90 * k - 90)
        tip = (cx + R * math.cos(a), cy + R * math.sin(a))
        for side, col in ((-1, light), (1, dark)):
            b = a + side * math.radians(45)
            inner = (cx + r * math.cos(b), cy + r * math.sin(b))
            out.append(f'<path d="M{cx:.2f} {cy:.2f}L{tip[0]:.2f} {tip[1]:.2f}L{inner[0]:.2f} {inner[1]:.2f}Z" fill="{col}"/>')
    return "".join(out)


def rim(p: dict, cx: float, cy: float, R: float, r: float, w: float) -> str:
    """浅色天（晨曦 / 白昼）上白星会化在光里：星后面描一圈很淡的梅子色边，把星的形状托出来。"""
    if "rim" not in p:
        return ""
    col, op = p["rim"]
    return (f'<g stroke="{col}" stroke-opacity="{op}" stroke-width="{w}" stroke-linejoin="round" fill="{col}" fill-opacity="{op}">'
            + star(cx, cy, R, r, col, col).replace(f' fill="{col}"', "") + '</g>')


def svg(period: str, small: bool = False, pulse: float = 0.0, sleep: bool = False) -> str:
    """pulse 0～1：在想事情时星和光晕一起亮一点、大一点；sleep：星暗下去、光晕收起来。"""
    p = PAL[period]
    a, b, c = p["sky"]
    halo_o = p["halo_o"] * (0.55 if sleep else 1.0) * (0.78 + 0.22 * pulse)
    grow = 1 + 0.12 * pulse - (0.14 if sleep else 0)
    defs = (
        f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{a}"/>'
        f'<stop offset=".55" stop-color="{b}"/><stop offset="1" stop-color="{c}"/></linearGradient>'
        f'<radialGradient id="halo"><stop offset="0" stop-color="#FFFFFF" stop-opacity="{p.get("core", .95)}"/>'
        f'<stop offset=".28" stop-color="{p["halo"]}" stop-opacity=".7"/><stop offset="1" stop-color="{p["halo"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="far" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["far"]}"/><stop offset="1" stop-color="{p["mid"]}"/></linearGradient>'
        f'<linearGradient id="mid" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["mid"]}"/><stop offset="1" stop-color="{p["near"]}"/></linearGradient>'
        f'<linearGradient id="mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["mist"]}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{p["mist"]}" stop-opacity="{p["mist_o"]}"/><stop offset="1" stop-color="{p["mist"]}" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".12"/>'
        '<stop offset=".4" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>'
        '<clipPath id="sq"><rect x="8" y="8" width="240" height="240" rx="56"/></clipPath>'
    )
    light, dark = p["star"]
    if sleep:
        light, dark = "#E9D6E6", "#B58FB4"
    if small:
        cx, cy, R, r = 128, 116, 78 * grow, 22 * grow
        body = (f'<circle cx="{cx}" cy="{cy}" r="{96 * (1 + .1 * pulse):.1f}" fill="url(#halo)" opacity="{halo_o:.2f}"/>'
                + rim(p, cx, cy, R, r, 10)
                + star(cx, cy, R, r, light, dark)
                + f'<path d="{ONE}" fill="{p["near"]}"/>')
    else:
        cx, cy, R, r = 128, 122, 58 * grow, 14 * grow
        dots = ""
        if p["dots"] and not sleep:
            dots = "".join(f'<circle cx="{x}" cy="{y}" r="{rr}" fill="#FFE6F2" opacity="{o}"/>'
                           for x, y, rr, o in ((54, 56, 2.6, .85), (84, 92, 1.7, .6), (200, 58, 2.2, .75), (184, 98, 1.5, .5), (226, 92, 1.4, .45)))
        body = (dots
                + f'<circle cx="{cx}" cy="{cy + 6}" r="{92 * (1 + .1 * pulse):.1f}" fill="url(#halo)" opacity="{halo_o:.2f}"/>'
                + rim(p, cx, cy, R, r, 4)
                + star(cx, cy, R, r, light, dark)
                + f'<path d="{FAR}" fill="url(#far)"/>'
                + '<rect x="0" y="138" width="256" height="70" fill="url(#mist)"/>'
                + f'<path d="{MID}" fill="url(#mid)"/>'
                + '<rect x="0" y="176" width="256" height="44" fill="url(#mist)" opacity=".7"/>'
                + f'<path d="{NEAR}" fill="{p["near"]}"/>')
    ec, eo = p["edge"]
    sw = 6 if small else 1.6          # 小尺寸边线要粗一点才看得见（浅色桌面上浅色的底靠它分出来）
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs>{defs}</defs>'
            f'<g clip-path="url(#sq)"><rect width="256" height="256" fill="url(#sky)"/>{body}'
            '<rect width="256" height="256" fill="url(#sheen)"/></g>'
            f'<rect x="{8 + sw / 2:.1f}" y="{8 + sw / 2:.1f}" width="{240 - sw:.1f}" height="{240 - sw:.1f}" rx="{56 - sw / 2:.1f}" '
            f'fill="none" stroke="{ec}" stroke-opacity="{eo}" stroke-width="{sw}"/></svg>\n')


def render(s: str, size: int) -> bytes:
    import resvg_py  # type: ignore
    return bytes(resvg_py.svg_to_bytes(svg_string=s, width=size, height=size))


def write_ico(path: Path, pngs: dict[int, bytes]) -> None:
    """多尺寸 .ico，每个尺寸放自己渲染的 PNG（Vista 以后的 Windows 都认）。"""
    sizes = sorted(pngs)
    head = struct.pack("<HHH", 0, 1, len(sizes))
    off = 6 + 16 * len(sizes)
    entries, blobs = b"", b""
    for s in sizes:
        data = pngs[s]
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), off + len(blobs))
        blobs += data
    path.write_bytes(head + entries + blobs)


def ico_pngs(period: str) -> dict[int, bytes]:
    return {s: render(svg(period, small=s <= SMALL_MAX), s) for s in ICO_SIZES}


def preview() -> None:
    """深色 / 浅色桌面上的快捷方式、任务栏、托盘：一张图看全四时。"""
    from PIL import Image, ImageDraw
    W, H = 1180, 520
    im = Image.new("RGB", (W, H), (22, 16, 22))
    d = ImageDraw.Draw(im)
    for row, period in enumerate(PERIODS):
        y = 20 + row * 125
        big = Image.open(io.BytesIO(render(svg(period), 96))).convert("RGBA")
        im.paste(big, (20, y), big)
        for col, (bg, bar) in enumerate((((16, 34, 66), (24, 26, 34)), ((198, 220, 246), (236, 240, 246)))):
            x0 = 160 + col * 500
            d.rectangle([x0, y, x0 + 470, y + 105], fill=bg)
            d.rectangle([x0, y + 70, x0 + 470, y + 105], fill=bar)
            ic = Image.open(io.BytesIO(render(svg(period), 48))).convert("RGBA")
            im.paste(ic, (x0 + 24, y + 10), ic)
            tb = Image.open(io.BytesIO(render(svg(period, small=True), 24))).convert("RGBA")
            for k, colr in enumerate(((66, 133, 244), None, (245, 166, 35))):
                bx = x0 + 24 + k * 36
                if colr:
                    d.rounded_rectangle([bx, y + 76, bx + 24, y + 100], 5, fill=colr)
                else:
                    im.paste(tb, (bx, y + 76), tb)
            tr = Image.open(io.BytesIO(render(svg(period, small=True), 16))).convert("RGBA")
            im.paste(tr, (x0 + 400, y + 80), tr)
            th = Image.open(io.BytesIO(render(svg(period, small=True, pulse=1), 16))).convert("RGBA")
            im.paste(th, (x0 + 424, y + 80), th)
    im.save(HERE / "preview.png")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (HERE / "svg").mkdir(exist_ok=True)
    for period in PERIODS:
        (HERE / "svg" / f"yuanshan-{period}.svg").write_text(svg(period), encoding="utf-8")
        (HERE / "svg" / f"yuanshan-{period}-small.svg").write_text(svg(period, small=True), encoding="utf-8")
        write_ico(OUT / f"yuanshan-{period}.ico", ico_pngs(period))
        (OUT / f"yuanshan-{period}-256.png").write_bytes(render(svg(period), 256))
        (OUT / f"yuanshan-{period}-64.png").write_bytes(render(svg(period, small=True), 64))
        for k in range(FRAMES):
            pulse = (1 - math.cos(2 * math.pi * k / FRAMES)) / 2          # 0 → 1 → 0，缓进缓出
            (OUT / f"yuanshan-{period}-think-{k:02d}.png").write_bytes(render(svg(period, small=True, pulse=pulse), 64))
    (OUT / "yuanshan-sleep-64.png").write_bytes(render(svg("night", small=True, sleep=True), 64))
    write_ico(APP_ICO, ico_pngs("day"))
    preview()
    print("写好：", OUT.relative_to(ROOT), "和", APP_ICO.relative_to(ROOT))


if __name__ == "__main__":
    main()

"""远黛.exe 的启动画面：就是图标自己的动画，没有外框（12-03 他说启动动画用图标本身的动画、不要外框）。

画的是“破晓开场”（icon-day-rise-bare）：整幅画从桌面上慢慢浮出来、晨星从云海后升起闪一下，之后进入平时的呼吸。
- 和软件左上角一样是去掉底色的无框图标：只有画里的东西（晨星、月亮、云……）浮在桌面上，每一帧的透明都不一样；
  每帧存成一张上下两半的 JPEG（小）：上半是颜色（预乘过透明，就是画在黑底上），下半是透明度（灰度，白 = 不透明），
  launcher.c 把两半拼成带透明的一帧；
- intro-*.jpg：开场（0 秒起，到进入呼吸后再多几帧）；loop-*.jpg：之后一直循环的一次呼吸。
  循环接缝处慢慢叠到下一圈（云、星点的周期和呼吸不一样长，直接接会跳一下）；
- slow.png：等太久（第一次打开）时下面加的一行字。

改了图标（design/ui/build_icons.py）以后重新生成：
    python packaging/windows/splash/make.py
需要 Node（puppeteer-core + Chromium，见 render.js）和 Pillow。生成的文件进仓库，打包时（art.py）直接用。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ICON = ROOT / "yuandai" / "webui" / "icons" / "icon-day-rise-bare.svg"
FPS = 15
INTRO_S = 3.6        # 开场多长：天亮、星升起、光圈散开（最后一段在 3.4 秒结束）
LOOP_S = 3.6         # 一次呼吸（BREATH["day"]）
BLEND = 9            # 循环接缝叠化几帧
SIZE = 320           # 帧的边长（launcher.c 按屏幕缩放画成 200 像素，200% 缩放时放大一点）
SLOW_TEXT = "还在准备，第一次打开会慢一点……"
SLOW_SIZE = (600, 64)  # 2 倍画：100% 缩放时 300×32


def times() -> tuple[list[float], int, int]:
    dt = 1 / FPS
    n_intro = round(INTRO_S * FPS) + BLEND
    n_loop = round(LOOP_S * FPS)
    ts = [i * dt for i in range(n_intro)]                       # 开场
    ts += [INTRO_S + i * dt for i in range(n_loop)]             # 循环的一圈
    ts += [INTRO_S + LOOP_S + i * dt for i in range(BLEND)]     # 下一圈的开头：叠到循环开头，接缝不跳
    return ts, n_intro, n_loop


def frame_jpeg(im: Image.Image) -> Image.Image:
    """带透明的一帧 → 上下两半：上 = 预乘过透明的颜色（画在黑底上），下 = 透明度（白 = 不透明）。"""
    r, g, b, a = im.convert("RGBA").split()
    out = Image.new("RGB", (im.width, im.height * 2))
    out.paste(Image.merge("RGB", [ImageChops.multiply(c, a) for c in (r, g, b)]), (0, 0))
    out.paste(Image.merge("RGB", [a, a, a]), (0, im.height))
    return out


def main() -> None:
    node = shutil.which("node")
    if not node:
        sys.exit("要先装 Node（和 puppeteer-core）")
    ts, n_intro, n_loop = times()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "t.json").write_text(json.dumps(ts), encoding="utf-8")
        (tmp / "f").mkdir()
        subprocess.run([node, str(HERE / "render.js"), "svg", str(ICON), str(tmp / "f"), str(SIZE), str(tmp / "t.json")], check=True)
        frames = [Image.open(tmp / "f" / f"{i:03d}.png").convert("RGBA") for i in range(len(ts))]
        html = tmp / "slow.html"
        html.write_text(
            '<html><body style="margin:0;background:transparent;display:flex;align-items:center;justify-content:center;'
            f'width:{SLOW_SIZE[0]}px;height:{SLOW_SIZE[1]}px;font:400 26px \'Microsoft YaHei UI\',\'Noto Sans SC\',\'Noto Sans CJK SC\',sans-serif;'
            f'letter-spacing:2px;color:#F6EEF3;text-shadow:0 2px 10px rgba(30,10,24,.85),0 0 3px rgba(30,10,24,.7)">{SLOW_TEXT}</body></html>',
            encoding="utf-8")
        subprocess.run([node, str(HERE / "render.js"), "html", str(html), str(tmp / "slow.png"), *map(str, SLOW_SIZE)], check=True)
        for old in list(HERE.glob("intro-*.jpg")) + list(HERE.glob("loop-*.jpg")) + list(HERE.glob("mask.png")):
            old.unlink()
        intro, loop, nxt = frames[:n_intro], frames[n_intro:n_intro + n_loop], frames[n_intro + n_loop:]
        for i, im in enumerate(intro):
            frame_jpeg(im).save(HERE / f"intro-{i:03d}.jpg", quality=90, subsampling=0, optimize=True)
        for i, im in enumerate(loop):
            if i < BLEND:            # 开头几帧 = 下一圈的同一时刻慢慢过渡到这一圈：从最后一帧接回来是连着的
                im = Image.blend(nxt[i], im, i / BLEND)
            frame_jpeg(im).save(HERE / f"loop-{i:03d}.jpg", quality=90, subsampling=0, optimize=True)
        Image.open(tmp / "slow.png").convert("RGBA").save(HERE / "slow.png", optimize=True)
    meta = {"fps": FPS, "intro": n_intro, "loop": n_loop, "loop_from": BLEND, "size": SIZE, "icon": ICON.name, "layout": "color-over-alpha"}
    (HERE / "frames.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"写好：开场 {n_intro} 帧、循环 {n_loop} 帧（{FPS} 帧/秒）、slow.png")


if __name__ == "__main__":
    main()

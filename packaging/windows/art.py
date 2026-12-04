"""安装包和启动画面用的图（packaging/windows/build.ps1 打包时生成，不进仓库）。

都从品牌素材拼（design/alaxee-kit/brand：竖版 / 横版 logo、图标），不用另外装字体：
- 启动画面不在这里画：是图标自己的动画（packaging/windows/splash/ 里预先画好的帧，make.py 生成），这里只写进 launcher.rc
- wizard-*.bmp     安装向导左边的大图（欢迎页、完成页）和右上角的小图标，各一份 100% / 200%
- launcher.rc      远黛.exe 的图标、启动画面的帧、版本信息、清单

    python packaging/windows/art.py <输出文件夹> <版本号，例如 2026.1202.1337>
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "design" / "alaxee-kit" / "brand"
ICON = ROOT / "yuandai" / "webui" / "icons" / "app.ico"      # 桌面图标：远山 · 破晓（design/ui/icon-yuanshan/make.py）

BG_TOP = (0x1A, 0x12, 0x18)        # 和窗口、标题栏一个底色（native_window.BACKGROUND / CAPTION）
BG_BOTTOM = (0x2B, 0x17, 0x26)
GLOW = (0xD9, 0x65, 0x9C)          # 品牌粉

SPLASH_DIR = Path(__file__).with_name("splash")   # 启动画面的帧（make.py 生成，进仓库）
RES_INTRO, RES_LOOP, RES_SLOW = 200, 300, 400      # 和 launcher.c 里的资源编号一致
WIZ_LARGE = {100: (164, 314), 200: (328, 628)}
WIZ_SMALL = {100: (55, 55), 200: (110, 110)}


def backdrop(size: tuple[int, int], glow_at: tuple[float, float] = (0.5, 0.42), glow: float = 0.55) -> Image.Image:
    """深梅色竖向渐变 + 一团柔和的粉色光（和远黛的房间、窗口一个调子）。"""
    w, h = size
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM))
        for x in range(w):
            px[x, y] = c
    light = Image.new("L", size, 0)
    r = int(min(w, h) * glow)
    cx, cy = int(w * glow_at[0]), int(h * glow_at[1])
    ImageDraw.Draw(light).ellipse((cx - r, cy - r, cx + r, cy + r), fill=70)
    light = light.filter(ImageFilter.GaussianBlur(r * 0.55))
    pink = Image.new("RGB", size, GLOW)
    return Image.composite(pink, im, light)


def place(base: Image.Image, art: Image.Image, width: int, center: tuple[float, float]) -> Image.Image:
    art = art.convert("RGBA")
    h = round(art.height * width / art.width)
    art = art.resize((width, h), Image.LANCZOS)
    out = base.convert("RGBA")
    x = round(base.width * center[0] - width / 2)
    y = round(base.height * center[1] - h / 2)
    out.alpha_composite(art, (x, y))
    return out


def write_bmp(im: Image.Image, path: Path, alpha: bool = False) -> None:
    """BMP（BITMAPINFOHEADER、不压缩、自下而上）。alpha=True：32 位预乘透明（Inno 的 WizardImageAlphaFormat=premultiplied）。
    自己写：Pillow 存 32 位 BMP 用的头 Inno / LoadImage 不一定认。"""
    im = im.convert("RGBA" if alpha else "RGB")
    w, h = im.size
    bpp = 32 if alpha else 24
    row = (w * bpp // 8 + 3) & ~3
    data = bytearray()
    px = im.load()
    for y in range(h - 1, -1, -1):
        line = bytearray()
        for x in range(w):
            if alpha:
                r, g, b, a = px[x, y]
                line += bytes((b * a // 255, g * a // 255, r * a // 255, a))
            else:
                r, g, b = px[x, y]
                line += bytes((b, g, r))
        line += b"\0" * (row - len(line))
        data += line
    header = struct.pack("<IiiHHIIiiII", 40, w, h, 1, bpp, 0, len(data), 2835, 2835, 0, 0)
    path.write_bytes(b"BM" + struct.pack("<IHHI", 14 + 40 + len(data), 0, 0, 54) + header + data)


def splash_resources() -> str:
    """启动画面的帧写进 launcher.rc：开场 200 起、循环 300 起、“还在准备”那行字 400、透明遮罩 401。"""
    def path(p: Path) -> str:
        return str(p.resolve()).replace("\\", "/")
    lines = [f'{RES_INTRO + i} RCDATA "{path(f)}"' for i, f in enumerate(sorted(SPLASH_DIR.glob("intro-*.jpg")))]
    lines += [f'{RES_LOOP + i} RCDATA "{path(f)}"' for i, f in enumerate(sorted(SPLASH_DIR.glob("loop-*.jpg")))]
    lines.append(f'{RES_SLOW} RCDATA "{path(SPLASH_DIR / "slow.png")}"')
    return "\n".join(lines)


def wizard_large(size: tuple[int, int]) -> Image.Image:
    im = backdrop(size, (0.5, 0.36), 0.75)
    return place(im, Image.open(BRAND / "logo" / "logo-v-dark.png"), round(size[0] * 0.78), (0.5, 0.44)).convert("RGB")


def wizard_small(size: tuple[int, int]) -> Image.Image:
    desk = ROOT / "yuandai" / "webui" / "icons" / "desk" / "yuanshan-day-256.png"      # 和桌面图标一样：远山 · 破晓
    icon = Image.open(desk if desk.exists() else BRAND / "icons" / "png" / "icon-day-256.png").convert("RGBA")
    return icon.resize(size, Image.LANCZOS)


RC = r'''#pragma code_page(65001)
#include <windows.h>

1 ICON "{icon}"
{splash}
1 24 "launcher.manifest"

VS_VERSION_INFO VERSIONINFO
FILEVERSION {v1},{v2},{v3},0
PRODUCTVERSION {v1},{v2},{v3},0
FILEOS VOS_NT_WINDOWS32
FILETYPE VFT_APP
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "080404b0"
    BEGIN
      VALUE "CompanyName", "Alaxee"
      VALUE "FileDescription", "远黛"
      VALUE "FileVersion", "{version}"
      VALUE "InternalName", "YuanDai"
      VALUE "OriginalFilename", "远黛.exe"
      VALUE "ProductName", "远黛"
      VALUE "ProductVersion", "{version}"
      VALUE "LegalCopyright", "Alaxee"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x804, 1200
  END
END
'''


def main(out: Path, version: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for pct, size in WIZ_LARGE.items():
        write_bmp(wizard_large(size), out / f"wizard-large-{pct}.bmp")
    for pct, size in WIZ_SMALL.items():
        write_bmp(wizard_small(size), out / f"wizard-small-{pct}.bmp", alpha=True)
    parts = [int(p) for p in version.split(".")[:3]] + [0, 0, 0]
    rc = RC.format(icon=str(ICON).replace("\\", "/"), splash=splash_resources(), version=version, v1=parts[0], v2=parts[1], v3=parts[2])
    (out / "launcher.rc").write_text(rc, encoding="utf-8")
    manifest = Path(__file__).with_name("launcher") / "launcher.manifest"
    (out / "launcher.manifest").write_bytes(manifest.read_bytes())


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "0.0.0")

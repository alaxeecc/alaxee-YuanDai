"""会动的 logo（SVG）：图标照常呼吸，“远黛 / YUANDAI”在开场时依次浮现。
字已经转成路径，放到 GitHub README、网页里都不用装字体。

用法：python design/brand/build_logo.py （需要 fonttools、brotli）→ design/brand/logo-h-*-animated.svg
在 README 里跟着系统深浅色换：
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="logo-h-dark-animated.svg">
    <img src="logo-h-light-animated.svg" alt="远黛" width="390">
  </picture>
"""
from __future__ import annotations

import re
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent.parent / "yuandai" / "webui" / "fonts"


def glyph_paths(font_file: Path, text: str, size: float, x: float, baseline: float, spacing: float) -> list[str]:
    font = TTFont(font_file)
    cmap, glyphs, upm = font.getBestCmap(), font.getGlyphSet(), font["head"].unitsPerEm
    k = size / upm
    out = []
    for ch in text:
        name = cmap[ord(ch)]
        pen = SVGPathPen(glyphs)
        glyphs[name].draw(pen)
        out.append(f'<g><path transform="translate({x:.1f} {baseline:.1f}) scale({k:.5f} {-k:.5f})" d="{pen.getCommands()}"/></g>')
        x += glyphs[name].width * k + spacing
    return out


def icon_inner(svg: str, prefix: str) -> str:
    """把图标 SVG 拆出来嵌进 logo；id 加前缀，免得两个图标放一页时打架。"""
    inner = svg[svg.index(">", svg.index("<svg")) + 1:svg.rindex("</svg>")]
    ids = set(re.findall(r'id="([^"]+)"', inner))
    inner = re.sub(r'id="([^"]+)"', lambda m: f'id="{prefix}{m.group(1)}"', inner)
    return re.sub(r'(href="#|url\(#)([^")]+)', lambda m: m.group(1) + (prefix + m.group(2) if m.group(2) in ids else m.group(2)), inner)


def build(icon_file: str, ink: str, sub: str, out: str) -> None:
    cn = glyph_paths(FONTS / "serif-sc-600.woff2", "远黛", 150, 364, 214, 22)
    en = glyph_paths(FONTS / "serif-latin-400.woff2", "YUANDAI", 44, 370, 284, 16)
    icon = icon_inner((HERE / icon_file).read_text(encoding="utf-8"), "i-")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 356" width="780" height="356">
<style>
  .cn > g, .en {{ opacity: 0; animation: rise 1.1s cubic-bezier(.2,.8,.2,1) forwards; }}
  .cn > g:nth-child(1) {{ animation-delay: .9s; }}
  .cn > g:nth-child(2) {{ animation-delay: 1.15s; }}
  .en {{ animation: spread 1.6s cubic-bezier(.2,.8,.2,1) 1.5s forwards; }}
  @keyframes rise {{ from {{ opacity: 0; translate: 0 14px; filter: blur(4px); }} to {{ opacity: 1; translate: 0 0; filter: blur(0); }} }}
  @keyframes spread {{ from {{ opacity: 0; translate: -10px 0; }} to {{ opacity: 1; translate: 0 0; }} }}
  @media (prefers-reduced-motion: reduce) {{ .cn > g, .en {{ animation: none; opacity: 1; }} }}
</style>
<svg x="48" y="48" width="260" height="260" viewBox="0 0 140 140">{icon}</svg>
<g class="cn" fill="{ink}">{''.join(cn)}</g>
<g class="en" fill="{sub}">{''.join(en)}</g>
</svg>
"""
    (HERE / out).write_text(svg, encoding="utf-8")
    print(out, len(svg) // 1024, "KB")


if __name__ == "__main__":
    build("icon-day-rise.svg", "#4A3340", "#9C7E8A", "logo-h-light-animated.svg")
    build("icon-night-animated.svg", "#F3EDE7", "#B5A9A4", "logo-h-dark-animated.svg")

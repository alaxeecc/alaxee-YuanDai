"""把图标、logo、字体、设计变量、界面模板整理成一个能整个拿走的文件夹：design/alaxee-kit/。

先跑 build_icons.py（图标有改动时），再跑这个：
    PYTHONPATH=... python design/ui/build_icons.py
    PYTHONPATH=... python design/ui/build_kit.py [--zip /tmp/alaxee-kit.zip]
需要 fonttools、brotli、resvg-py、Pillow。

alaxee-kit/ui/ 里的界面模板（css、js、组件页）是手写的，就在 kit 里改；brand/icons/png、ico 由 build_icons.py 生成；brand/preview 里的动效预览是另外录的；其余（brand/ 的 SVG、logo、web、tray、xi，fonts/，tokens/）由这里生成，别手改。
"""
from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "design" / "alaxee-kit"
ICONS = ROOT / "yuandai" / "webui" / "icons"       # build_icons.py 写出来的 SVG、托盘帧
FONTS = ROOT / "yuandai" / "webui" / "fonts"
CSS = KIT / "ui" / "alaxee-ui.css"

PERIODS = ("night", "day", "morning", "noon")
PERIOD_INFO = {
    "night": ("守夜", "19:00–5:00", "月亮退后，晨星最亮"),
    "day": ("破晓", "5:00–7:00，17:00–19:00", "晨星从云海后升起"),
    "morning": ("晨曦", "7:00–10:00", "太阳从云海升起，晨星还挂着"),
    "noon": ("白昼", "10:00–17:00", "太阳就是那颗星，彩虹日晕"),
}


def still(svg: str) -> str:
    """去掉所有 SMIL 动画，留下第一帧的样子（和 PNG 一样）。"""
    svg = re.sub(r"<animate(?:Transform|Motion)?\b[^>]*/>", "", svg)
    return re.sub(r"<(animate(?:Transform|Motion)?)\b[^>]*>.*?</\1>", "", svg, flags=re.S)


def render(svg: str, w: int, h: int | None = None):
    import resvg_py
    from PIL import Image
    return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h or w)))).convert("RGBA")


def fresh(d: Path) -> Path:
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    return d


def build_icons() -> None:
    anim = fresh(KIT / "brand" / "icons" / "animated")
    stat = fresh(KIT / "brand" / "icons" / "static")
    for f in sorted(ICONS.glob("icon-*.svg")):
        shutil.copy(f, anim / f.name)
        if "-think" in f.name or "-rise" in f.name:     # 想事情 / 破晓开场只在动的时候和平常不一样
            continue
        (stat / f.name).write_text(still(f.read_text(encoding="utf-8")), encoding="utf-8")
    missing = [f for p in PERIODS + ("night-sleep",) for f in (f"icon-{p}-1024.png", f"icon-{p}-small-16.png") if not (KIT / "brand" / "icons" / "png" / f).exists()]
    if missing:                                       # PNG、ico 是 build_icons.py 直接写进来的
        raise SystemExit(f"缺 {missing[:3]}…，先跑 design/ui/build_icons.py")

    tray = fresh(KIT / "brand" / "tray")
    for f in sorted((ICONS / "tray").glob("*.png")):
        shutil.copy(f, tray / f.name)
    for p in PERIODS:                              # 托盘平常用的那张（64 像素静止）
        render((stat / f"icon-{p}-small.svg").read_text(encoding="utf-8"), 64).save(tray / f"{p}.png", optimize=True)
    shutil.copy(ICONS / "icon-night-sleep-small-64.png", tray / "night-sleep.png")

    xi = fresh(KIT / "brand" / "xi")
    for f in ("xi-day.svg", "xi-night.svg"):
        shutil.copy(ICONS / f, xi / f)


def build_web() -> None:
    from PIL import Image
    web = fresh(KIT / "brand" / "web")
    stat = KIT / "brand" / "icons" / "static"
    shutil.copy(KIT / "brand" / "icons" / "ico" / "icon-day.ico", web / "favicon.ico")
    shutil.copy(KIT / "brand" / "icons" / "animated" / "icon-day-small.svg", web / "favicon.svg")
    full = (stat / "icon-day.svg").read_text(encoding="utf-8")
    for s in (192, 512):
        render(full, s).save(web / f"icon-{s}.png", optimize=True)
    # iOS 主屏幕：系统自己切圆角、透明的地方会变黑，所以垫一层天空色，正好被圆角切掉
    bg = Image.new("RGBA", (180, 180), (217, 112, 159, 255))
    bg.alpha_composite(render(full, 180))
    bg.convert("RGB").save(web / "apple-touch-icon.png", optimize=True)
    # 安卓“可遮罩”图标：四周留 10% 的安全边，底色同上
    m = Image.new("RGBA", (512, 512), (217, 112, 159, 255))
    m.alpha_composite(render(full, 410), (51, 51))
    m.convert("RGB").save(web / "icon-maskable-512.png", optimize=True)
    (web / "site.webmanifest").write_text(json.dumps({
        "name": "Alaxee", "short_name": "Alaxee",
        "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
                  {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
        "theme_color": "#D9659C", "background_color": "#FAF6F4", "display": "standalone"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (web / "head.html").write_text("""<!-- 网页图标：把 brand/web/ 放到网站根目录（或改下面的路径），这几行贴进 <head> -->
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">  <!-- 会动的小图标；想跟着时段换，加 data-ax-icon（见 README） -->
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">               <!-- 记得把里面的 name 改成你的应用名 -->
<meta name="theme-color" content="#FAF6F4" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#141013" media="(prefers-color-scheme: dark)">
""", encoding="utf-8")


def build_fonts() -> None:
    out = fresh(KIT / "fonts")
    for f in ("serif-sc-400.woff2", "serif-sc-600.woff2", "serif-latin-400.woff2", "serif-latin-600.woff2", "OFL-NotoSerifSC.txt"):
        shutil.copy(FONTS / f, out / f)
    (out / "fonts.css").write_text("""/* 宋体标题：Noto Serif SC（思源宋体），SIL OFL 授权，可以商用。
   引入这个文件以后，--ax-serif 里的 "Noto Serif SC" 就用这里的字体，不用联网。 */
@font-face { font-family: "Noto Serif SC"; src: url("serif-latin-400.woff2") format("woff2"); font-weight: 400; font-display: swap; unicode-range: U+0000-00FF, U+2000-206F; }
@font-face { font-family: "Noto Serif SC"; src: url("serif-latin-600.woff2") format("woff2"); font-weight: 600; font-display: swap; unicode-range: U+0000-00FF, U+2000-206F; }
@font-face { font-family: "Noto Serif SC"; src: url("serif-sc-400.woff2") format("woff2"); font-weight: 400; font-display: swap; }
@font-face { font-family: "Noto Serif SC"; src: url("serif-sc-600.woff2") format("woff2"); font-weight: 600; font-display: swap; }
""", encoding="utf-8")


def build_tokens() -> None:
    """从 alaxee-ui.css 的“设计变量”一节读出变量：tokens.css（只有变量）、tokens.json、tailwind 预设。"""
    css = CSS.read_text(encoding="utf-8")
    sec = css[css.index("/* ------------------------------------------------------------------ 1."):css.index("/* ------------------------------------------------------------------ 2.")]
    out = fresh(KIT / "tokens")
    (out / "tokens.css").write_text("/* Alaxee 曦 · 设计变量（从 ui/alaxee-ui.css 第 1 节抽出来的，只要颜色、字号、圆角、动效时用它） */\n" + sec.split("*/", 1)[1].lstrip(), encoding="utf-8")
    blocks = re.findall(r"(?s)([^{}]+)\{([^{}]*)\}", sec)
    common, themes = {}, {}
    for sel, body in blocks:
        sel = re.sub(r"/\*.*?\*/", "", sel, flags=re.S).strip()
        vars_ = dict(re.findall(r"--ax-([\w-]+)\s*:\s*([^;]+);", body))
        names = re.findall(r'data-ax-theme="(\w+)"', sel)
        if sel == ":root":
            common.update(vars_)
        for n in names:
            themes.setdefault(n, {}).update(vars_)
    tokens = {
        "name": "Alaxee 曦",
        "common": common,
        "themes": themes,
        "brand": {"accent": "#D9659C", "accent_on_dark": "#F28DB8",
                  "logo_ink": {"light": "#4A3340", "light_sub": "#9C7E8A", "dark": "#F3EDE7", "dark_sub": "#B5A9A4"},
                  "breath": {"scale": [0.84, 1.26], "duration": "3.6s", "ease": "cubic-bezier(.4, 0, .6, 1)",
                             "per_period": {"night": "5s", "day": "3.6s", "morning": "3.6s", "noon": "4s"}, "thinking": "x0.45"}},
        "periods": {p: {"name": n, "hours": h, "look": d} for p, (n, h, d) in PERIOD_INFO.items()},
    }
    (out / "tokens.json").write_text(json.dumps(tokens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sem = ["bg", "bg-2", "surface", "surface-2", "sunken", "ink", "muted", "faint", "line", "line-strong", "accent", "accent-hover", "accent-soft", "on-accent", "focus", "glow"]
    brand = ["sakura", "rose", "peach", "gold", "violet", "night", "moon", "plum", "success", "warning", "danger", "info"]
    colors = {k: f"var(--ax-{k})" for k in sem} | {k: common[k] for k in brand if k in common}
    radius = {k[2:]: f"var(--ax-{k})" for k in common if k.startswith("r-")}
    preset = {
        "theme": {"extend": {
            "colors": {"ax": colors},
            "borderRadius": {f"ax-{k}": v for k, v in radius.items()},
            "fontFamily": {"ax": ["var(--ax-font)"], "ax-serif": ["var(--ax-serif)"], "ax-mono": ["var(--ax-mono)"]},
            "backgroundImage": {"ax-dawn": "var(--ax-grad-dawn)", "ax-cta": "var(--ax-grad-cta)", "ax-sky": "var(--ax-grad-sky)", "ax-bar": "var(--ax-grad-bar)"},
            "boxShadow": {"ax-sm": "var(--ax-shadow-sm)", "ax-md": "var(--ax-shadow-md)", "ax-lg": "var(--ax-shadow-lg)"},
            "transitionTimingFunction": {"ax": "var(--ax-ui-ease)", "ax-breath": "var(--ax-breath-ease)", "ax-spring": "var(--ax-spring)"},
            "transitionDuration": {"ax": "200ms", "ax-page": "360ms"},
            "keyframes": {"ax-breathe": {"0%, 100%": {"transform": "scale(.84)"}, "50%": {"transform": "scale(1.26)"}}},
            "animation": {"ax-breathe": "ax-breathe 3.6s cubic-bezier(.4, 0, .6, 1) infinite"},
        }}}
    (out / "tailwind.preset.js").write_text(
        "// Alaxee 曦 · Tailwind 预设（颜色都指向 CSS 变量，所以换 data-ax-theme 时一起变）。\n"
        "// 先引入 tokens/tokens.css（或 ui/alaxee-ui.css），然后在 tailwind.config.js 里：presets: [require('./alaxee-kit/tokens/tailwind.preset.js')]\n"
        "// 用法：bg-ax-surface text-ax-ink border-ax-line rounded-ax-lg bg-ax-dawn shadow-ax-md animate-ax-breathe\n"
        "module.exports = " + json.dumps(preset, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8")


def build_logos() -> None:
    sys.path.insert(0, str(KIT / "tools"))
    import make_logo
    out = fresh(KIT / "brand" / "logo")
    make_logo.make_all("远黛", "YUANDAI", out)


def make_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(KIT.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, Path("alaxee-kit") / f.relative_to(KIT))
    print("压缩包：", path, f"{path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", help="另外打一个压缩包（不放进仓库）")
    a = ap.parse_args()
    build_icons()
    build_web()
    build_fonts()
    build_tokens()
    build_logos()
    n = sum(1 for f in KIT.rglob("*") if f.is_file())
    print(f"写好 design/alaxee-kit/（{n} 个文件）")
    if a.zip:
        make_zip(Path(a.zip))

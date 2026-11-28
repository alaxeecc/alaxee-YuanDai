"""把用户的 ALAXEE V11 图标（alaxee-v11/1-icons-wordmark.svg）换成她房间的粉色，动效一点不动。

- 白天（晨粉 A）= V11「破晓 · 初光（主版）」：强呼吸主星 ±21%、光晕 ±35%、双涟漪、十字光芒同频、
  双轨道公转、两层云视差、流星、星点闪烁 —— 只改天空 / 海面 / 月亮 / 云的颜色，冷紫换成樱粉蜜桃。
- 晚上（暮粉 B）= V11「深夜 · 守夜」：月晕双环呼吸、星座连线、极光三层、双流星、沉睡晨星 + zZ ——
  冷蓝夜空换成暖梅子色，极光换成粉金。
- 小曦：沿用 V11 的表情（白天伸懒腰、晚上睡帽），颜色本来就是暖的，不改。

动画全是 SVG 自带的 <animate>（SMIL），<img> 里也会动；系统“减少动态效果”时由界面自己换静态图。

V12 打磨（2026-11-28，动效和构图都不改，只是让它更好）：
- 缓动：原来除了主星，其余来回的动画都是匀速折返（到头“咯噔”一下）；全部换成呼吸式缓入缓出，光晕、月边、光芒和主星一起起伏。
- 小尺寸：16–32 像素（任务栏、托盘、网页标签）原图会糊成一团、那颗“曦”星看不见；另画一版只留月牙 + 胖四角星 + 光晕的小图标。
- 破晓开场（-rise.svg）：天从梅子夜色亮起来，晨星从云海后面升起、闪一下，再进入平时的呼吸；用在启动画面、网页首屏。
- 只留用到的部分：原文件把四种天色、字标、小曦都带着（54 KB），现在每个图标只带自己用到的。

用法：python design/ui/build_icons.py   → 写到 yuandai/webui/icons/ 和 design/brand/
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "alaxee-v11" / "1-icons-wordmark.svg"
ROOT = HERE.parent.parent
OUTS = [ROOT / "yuandai" / "webui" / "icons"]
BRAND = ROOT / "design" / "brand"
KIT = ROOT / "design" / "alaxee-ui" / "assets"     # 界面模板里带的图标


def grad(kind: str, gid: str, attrs: str, stops: list[tuple]) -> str:
    s = "".join(
        f'<stop offset="{o}" stop-color="{c}"' + (f' stop-opacity="{a}"' if a is not None else "") + "/>"
        for o, c, *rest in stops for a in [rest[0] if rest else None])
    return f'<{kind}Gradient id="{gid}" {attrs}>{s}</{kind}Gradient>'


# 晨粉：天空从玫瑰粉到蜜桃再到晨金（V11 的破晓是深蓝→紫→粉→金，去掉冷的那一半）
DAY = {
    "skyDawn": grad("linear", "skyDawn", 'x1=".1" y1="0" x2=".7" y2=".85"', [
        (0, "#D9709F"), (".22", "#E583AA"), (".44", "#EF96B3"), (".62", "#F6A7B8"),
        (".74", "#FBB3B3"), (".86", "#FFC0A6"), (".94", "#FFD8B0"), (1, "#FFF2D2")]),
    "seaDawn": grad("linear", "seaDawn", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#FFE2C2"), (".18", "#F7A8C2"), (".5", "#D98CAF"), (1, "#A9658E")]),
    "moonG": grad("radial", "moonG", 'cx=".78" cy=".32" r=".82"', [
        (0, "#FFFEFA"), (".28", "#FFF1F5"), (".6", "#F9D2E2"), (".85", "#E6A6C3"), (1, "#EEADC9")]),
    "fCold": grad("linear", "fCold", 'x1="0" y1="1" x2="1" y2="0"', [(0, "#F2A0C4"), (1, "#FFE2EE")]),
    "cloudMid": grad("linear", "cloudMid", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#FFF6E4", ".85"), (".55", "#FFC8DA", ".72"), (1, "#DA8DB2", ".62")]),
    "orbitF": grad("linear", "orbitF", 'x1="0" y1="0" x2="1" y2="0"', [
        (0, "#FFC8DC", ".4"), (".5", "#FFF4D6"), (1, "#FFB2A8", ".45")]),
}
DAY_SCENE = {"#403A88": "#B0688E", "#F0EAFF": "#FFF0F6", "#C0C6F8": "#FFD6E4"}

# 暮粉：暖梅子夜空，极光换粉金，月亮带一点粉
NIGHT = {
    "skyNight": grad("linear", "skyNight", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#1E0E1A"), (".5", "#381B2E"), (".82", "#552843"), (1, "#6E3556")]),
    "seaNight": grad("linear", "seaNight", 'x1="0" y1="0" x2="0" y2="1"', [(0, "#5C2B49"), (1, "#1E0E1A")]),
    "milky": grad("radial", "milky", "", [(0, "#FFB8D2", ".28"), (1, "#FFB8D2", "0")]),
    "aurora": grad("linear", "aurora", 'x1="0" y1="0" x2="1" y2="0"', [
        (0, "#FF9EC4", "0"), (".4", "#FFB4CC", ".55"), (".7", "#FFD2A8", ".45"), (1, "#FFD2A8", "0")]),
    "moonNight": grad("radial", "moonNight", 'cx=".78" cy=".32" r=".82"', [
        (0, "#FFFFFF"), (".5", "#FFE6EE"), (1, "#E2A2C0")]),
    "auraCold": grad("radial", "auraCold", "", [
        (0, "#FFE8F0", ".7"), (".4", "#F4A0C0", ".25"), (1, "#F4A0C0", "0")]),
    "reflCold": grad("linear", "reflCold", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#FFE0EA", ".55"), (1, "#FFE0EA", "0")]),
}
NIGHT_SCENE = {"#E6E4FF": "#FFE8F0", "#C8D0FF": "#FFD0E0", "#4A4E9A": "#8A4A6A", "#DCE0FF": "#FFE0EA",
               "#C8C4FF": "#FFC8DA", "#E4E8FF": "#FFE8EE", "#DCD6FF": "#FFDCE6", "#B8C0FF": "#FFC0D4"}


def swap_gradients(defs: str, table: dict[str, str]) -> str:
    for gid, new in table.items():
        pat = re.compile(rf'<(linear|radial)Gradient id="{gid}"[^>]*>.*?</\1Gradient>', re.S)
        defs, n = pat.subn(new, defs, count=1)
        assert n == 1, gid
    return defs


def recolor_group(defs: str, gid: str, table: dict[str, str]) -> str:
    """只在某个 <g id=...> 里换颜色（别的图形不受影响）。"""
    start = defs.index(f'<g id="{gid}">')
    depth, i = 0, start
    for m in re.finditer(r"<g\b|</g>", defs[start:]):
        depth += 1 if m.group() == "<g" else -1
        if depth == 0:
            i = start + m.end()
            break
    block = defs[start:i]
    for old, new in table.items():
        block = re.sub(re.escape(old), new, block, flags=re.I)
    return defs[:start] + block + defs[i:]


def build(scene: str, frame: str, grads: dict, scene_colors: dict, mascot: str | None) -> str:
    text = SRC.read_text(encoding="utf-8")
    defs = text[text.index("<defs>"):text.index("</defs>") + len("</defs>")]
    defs = swap_gradients(defs, grads)
    defs = recolor_group(defs, scene, scene_colors)
    defs = recolor_group(defs, frame, scene_colors)
    defs = re.sub(r'(<filter id="moonDrop".*?flood-color=")#1A1450', r"\g<1>#8A3A60", defs, flags=re.S)
    body = f'<use href="#{frame}"/><g clip-path="url(#ic)"><use href="#glass"/></g>'
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 140" width="140" height="140">\n'
            f"{defs}\n{body}\n</svg>\n")


def build_mascot(gid: str, grads: dict, scale: float = 1.0) -> str:
    text = SRC.read_text(encoding="utf-8")
    defs = swap_gradients(text[text.index("<defs>"):text.index("</defs>") + len("</defs>")], grads)
    # 睡帽和 zZ 原来是冷紫，换成梅子粉；眼睛线条从蓝紫换成暖梅子棕
    defs = recolor_group(defs, "xiNight", {"#6E5CD2": "#C9608F", "#C8C4FF": "#FFC8DA", "#3A2C6A": "#5A2E45"})
    defs = recolor_group(defs, "xiDawn", {"#3A2C6A": "#5A2E45"})
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-60 -60 120 120" width="120" height="120">\n'
            f'{defs}\n<use href="#{gid}" transform="scale({scale})"/>\n</svg>\n')


EASE = ".45 0 .55 1"          # 呼吸式缓入缓出（和主星的 .4 0 .6 1 一个味道，稍柔一点）
EASE_OUT = ".2 .6 .35 1"      # 涟漪：一下推开、越走越慢


def ease_loops(svg: str) -> str:
    """来回的动画（a;b;a）加缓动；涟漪扩散（r 从小到大）用缓出。已有 calcMode / keyTimes 的不动。"""
    def fix(m: re.Match) -> str:
        tag = m.group(0)
        if "calcMode" in tag or "keyTimes" in tag or "values=" not in tag:
            return tag
        vals = re.search(r'values="([^"]+)"', tag).group(1).split(";")
        if len(vals) == 3 and vals[0].strip() == vals[2].strip():
            add = f' calcMode="spline" keyTimes="0;.5;1" keySplines="{EASE};{EASE}"'
        elif len(vals) == 2 and 'attributeName="r"' in tag:
            add = f' calcMode="spline" keyTimes="0;1" keySplines="{EASE_OUT}"'
        else:
            return tag
        return tag[:-2] + add + "/>" if tag.endswith("/>") else tag[:-1] + add + ">"
    return re.sub(r"<animate(?:Transform)?\b[^>]*>", fix, svg)


def prune(svg: str) -> str:
    """去掉 <defs> 里没用到的东西（四种天色、字标、小曦都在一个文件里，每个图标只留自己的）。"""
    head, rest = svg.split("<defs>", 1)
    defs, tail = rest.split("</defs>", 1)
    items, i = [], 0
    pat = re.compile(r"<(\w+)\b[^>]*?\bid=\"([^\"]+)\"[^>]*?(/?)>")
    while True:
        m = pat.search(defs, i)
        if not m:
            break
        tag, gid, selfclose = m.group(1), m.group(2), m.group(3)
        if selfclose:
            end = m.end()
        else:                                             # 找到同名标签的配对结尾
            depth, j = 1, m.end()
            for t in re.finditer(rf"<{tag}\b[^>]*?(/?)>|</{tag}>", defs[m.end():]):
                if t.group(0).startswith("</"):
                    depth -= 1
                elif not t.group(1):
                    depth += 1
                if depth == 0:
                    j = m.end() + t.end()
                    break
            end = j
        items.append((gid, m.start(), end))
        i = end
    keep: set[str] = set()
    todo = re.findall(r'(?:href="#|url\(#)([^")]+)', head + tail)
    body = {gid: defs[a:b] for gid, a, b in items}
    while todo:
        gid = todo.pop()
        if gid in keep or gid not in body:
            continue
        keep.add(gid)
        todo += re.findall(r'(?:href="#|url\(#)([^")]+)', body[gid])
    out = "".join(defs[a:b] + "\n" for gid, a, b in items if gid in keep)
    return f"{head}<defs>\n{out}</defs>{tail}"


def add_rise(svg: str) -> str:
    """破晓开场：天从梅子夜色亮起、晨星从云海后升起闪一下，2.4 秒后进入平时的呼吸（只放一次）。"""
    star = '<g transform="translate(88 53)">'
    assert svg.count(star) == 1
    night = ('<rect width="140" height="140" fill="#2B1428" opacity="0">'
             '<animate attributeName="opacity" values=".92;.92;0" keyTimes="0;.15;1" dur="2.4s" fill="freeze"'
             f' calcMode="spline" keySplines="0 0 1 1;{EASE}"/></rect>')
    rise = ('<animate attributeName="opacity" values="0;0;1;1" keyTimes="0;.18;.42;1" dur="2.2s" fill="freeze"/>'
            f'<animateTransform attributeName="transform" type="translate" additive="sum" values="0 58;0 58;0 0"'
            f' keyTimes="0;.12;1" dur="2.2s" fill="freeze" calcMode="spline" keySplines="0 0 1 1;.2 .7 .25 1"/>'
            f'<animateTransform attributeName="transform" type="scale" additive="sum" values=".35;.35;1"'
            f' keyTimes="0;.12;1" dur="2.2s" fill="freeze" calcMode="spline" keySplines="0 0 1 1;.3 .6 .3 1"/>'
            '<circle r="10" fill="none" stroke="#FFF6DC" stroke-width="2.4" opacity="0">'
            f'<animate attributeName="r" values="10;96" begin="1.9s" dur="1.5s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines="{EASE_OUT}"/>'
            '<animate attributeName="opacity" values=".95;0" begin="1.9s" dur="1.5s" fill="freeze"/></circle>'
            '<circle r="22" fill="#FFFDF2" opacity="0" filter="url(#soft)">'
            '<animate attributeName="opacity" values="0;.95;0" keyTimes="0;.3;1" begin="1.8s" dur="1s" fill="freeze"/></circle>')
    svg = svg.replace(star, night + star + rise, 1)
    veil = ('<rect width="140" height="140" fill="#2B1428" opacity="0">'
            '<animate attributeName="opacity" values=".55;.55;0" keyTimes="0;.15;1" dur="2s" fill="freeze"/></rect>')
    last = svg.rindex('<use href="#glass"/>\n  </g>')                # 云在晨星前面，也跟着从夜色里亮起来
    return svg[:last] + veil + svg[last:]


def build_small(night: bool) -> str:
    """16–32 像素用：只留月牙 + 胖四角星 + 光晕，颜色更饱和，边更清楚。"""
    if night:
        sky = '<stop offset="0" stop-color="#2A1424"/><stop offset=".6" stop-color="#4A2240"/><stop offset="1" stop-color="#6E3556"/>'
        moon = '<stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#FFE0EC"/><stop offset="1" stop-color="#E9A6C6"/>'
        star_fill, glow, star_at, star_s, rim = "#FFE6EF", "#FFC4DA", (98, 46), 22, "#FFD6E6"
    else:
        sky = '<stop offset="0" stop-color="#D9659C"/><stop offset=".55" stop-color="#EE8FB0"/><stop offset="1" stop-color="#FFC9A4"/>'
        moon = '<stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#FFEAF2"/><stop offset="1" stop-color="#F5B9D2"/>'
        star_fill, glow, star_at, star_s, rim = "#FFF8E8", "#FFE7B8", (97, 47), 27, "#FFFFFF"
    x, y = star_at
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 140" width="140" height="140">
<defs>
  <linearGradient id="k" x1=".1" y1="0" x2=".7" y2="1">{sky}</linearGradient>
  <radialGradient id="m" cx=".75" cy=".3" r=".85">{moon}</radialGradient>
  <radialGradient id="g"><stop offset="0" stop-color="{glow}" stop-opacity=".95"/><stop offset=".45" stop-color="{glow}" stop-opacity=".35"/><stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient>
  <mask id="c" maskUnits="userSpaceOnUse" x="0" y="0" width="140" height="140"><rect width="140" height="140" fill="#fff"/><circle cx="84" cy="54" r="38" fill="#000"/></mask>
  <clipPath id="r"><rect width="140" height="140" rx="32"/></clipPath>
</defs>
<g clip-path="url(#r)">
  <rect width="140" height="140" fill="url(#k)"/>
  <circle cx="{x}" cy="{y}" r="46" fill="url(#g)"/>
  <circle cx="58" cy="72" r="50" fill="url(#m)" mask="url(#c)"/>
  <path transform="translate({x} {y}) scale({star_s})" d="M0 -1 C.2 -.3 .3 -.2 1 0 C.3 .2 .2 .3 0 1 C-.2 .3 -.3 .2 -1 0 C-.3 -.2 -.2 -.3 0 -1Z" fill="{star_fill}"/>
  <circle cx="{x}" cy="{y}" r="{star_s * .22:.1f}" fill="#FFF"/>
</g>
<rect x="2" y="2" width="136" height="136" rx="30" fill="none" stroke="{rim}" stroke-opacity=".55" stroke-width="4"/>
</svg>
"""


def main() -> None:
    files = {
        "icon-day.svg": build("sDawn", "eDawn", DAY, DAY_SCENE, None),
        "icon-night.svg": build("sNight", "eNight", NIGHT, NIGHT_SCENE, None),
    }
    text = SRC.read_text(encoding="utf-8")
    for name, gid, grads in (("xi-day.svg", "xiDawn", DAY), ("xi-night.svg", "xiNight", NIGHT)):
        if f'id="{gid}"' in text:
            files[name] = build_mascot(gid, grads)
    files["icon-day-rise.svg"] = add_rise(files["icon-day.svg"])
    files = {name: prune(ease_loops(svg)) for name, svg in files.items()}
    files["icon-day-small.svg"] = build_small(night=False)
    files["icon-night-small.svg"] = build_small(night=True)
    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
        for name, svg in files.items():
            if name != "icon-day-rise.svg":
                (out / name).write_text(svg, encoding="utf-8")
    BRAND.mkdir(parents=True, exist_ok=True)
    for name, svg in files.items():
        brand_name = name.replace(".svg", "-animated.svg") if name in ("icon-day.svg", "icon-night.svg") else name
        (BRAND / brand_name).write_text(svg, encoding="utf-8")
    KIT.mkdir(parents=True, exist_ok=True)
    for name, svg in files.items():
        (KIT / name).write_text(svg, encoding="utf-8")
    print("写好：", ", ".join(f"{n}（{len(v) // 1024} KB）" for n, v in files.items()))
    write_bitmaps(files)


def write_bitmaps(files: dict) -> None:
    """桌面快捷方式、任务栏、托盘要位图：把图标静止的样子画成 PNG 和多尺寸 .ico（需要 resvg-py、Pillow）。
    32 像素及以下用小图标那一版（原图在那么小时会糊成一团），40 像素起用完整的。"""
    import io

    import resvg_py
    from PIL import Image

    def render(svg: str, size: int) -> Image.Image:
        return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=size, height=size)))).convert("RGBA")

    for name in ("icon-day", "icon-night"):
        full, small = files[name + ".svg"], files[name + "-small.svg"]
        sizes = {s: render(small if s <= 32 else full, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)}
        for out in OUTS:
            sizes[256].save(out / f"{name}-256.png", optimize=True)
            render(small, 64).save(out / f"{name}-small-64.png", optimize=True)
            sizes[256].save(out / f"{name}.ico", sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])
        for size in (1024, 512, 256, 128, 64):
            render(full, size).save(BRAND / f"{name}-{size}.png", optimize=True)
        for size in (32, 24, 16):
            render(small, size).save(BRAND / f"{name}-{size}.png", optimize=True)
        sizes[256].save(BRAND / f"{name}.ico", sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])
    print("位图：icon-day/night 各尺寸 PNG、.ico（小尺寸用小图标）")

if __name__ == "__main__":
    main()

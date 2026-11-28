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


# 晨曦：太阳从云海升起；冷蓝紫的天换成玫瑰到蜜桃金，鸟群换成梅子色
MORN = dict(DAY, **{
    "skyMorn": grad("linear", "skyMorn", 'x1=".1" y1="0" x2=".6" y2=".9"', [
        (0, "#C25F96"), (".3", "#E384AE"), (".55", "#F6A6BA"), (".78", "#FFBFA0"), (1, "#FFF0CE")]),
    "seaMorn": grad("linear", "seaMorn", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#FFE2BE"), (".25", "#F6A2BE"), (".6", "#C97BA6"), (1, "#8C4C7A")]),
    "cloudMorn": grad("linear", "cloudMorn", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#FFF4EA", ".92"), (".55", "#FFC4D8", ".8"), (1, "#C97BA6", ".6")]),
})
MORN_SCENE = {"#4A3070": "#A0587E"}

# 白昼：亮堂的粉白天空、晴天的积云、海面碎光；彩虹日晕留着，颜色更柔
NOON = dict(DAY, **{
    "skyDay": grad("linear", "skyDay", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#E97DAE"), (".4", "#F4A3C3"), (".72", "#FFD0DE"), (1, "#FFF4E6")]),
    "seaDay": grad("linear", "seaDay", 'x1="0" y1="0" x2="0" y2="1"', [
        (0, "#FFF2E4"), (".25", "#FBC4D4"), (".7", "#E592B4"), (1, "#B8638C")]),
    "cloudDay": grad("linear", "cloudDay", 'x1="0" y1="0" x2="0" y2="1"', [(0, "#FFFFFF"), (1, "#FFE0EA")]),
    "rainbow": grad("linear", "rainbow", 'x1="0" y1="0" x2="1" y2="1"', [
        (0, "#FFB0C8"), (".35", "#FFE4A8"), (".65", "#CFF2E2"), (1, "#E6C8FF")]),
})
NOON_SCENE = {"#3A5A9E": "#B86A90"}

# 四个时段：守夜 0–5、19–24 点；破晓 5–7、17–19 点（傍晚也用它）；晨曦 7–10 点；白昼 10–17 点
# 文件名：icon-night / icon-day（破晓，沿用原来的名字）/ icon-morning / icon-noon
PERIODS = {
    "night": ("sNight", "eNight", NIGHT, NIGHT_SCENE),
    "day": ("sDawn", "eDawn", DAY, DAY_SCENE),
    "morning": ("sMorn", "eMorn", MORN, MORN_SCENE),
    "noon": ("sDay", "eDay", NOON, NOON_SCENE),
}
BREATH = {"night": "5s", "day": "3.6s", "morning": "3.6s", "noon": "4s"}   # 各时段主星的呼吸节奏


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


THINK = .45      # 她在想事情：主星呼吸快到原来的 0.45 倍（3.6 秒 → 1.6 秒）


def add_think(svg: str, period: str) -> str:
    """“她在想”版：和主星同一个节奏的动画（呼吸、光晕、涟漪、月边）一起变快。"""
    base = BREATH[period]
    fast = f"{float(base[:-1]) * THINK:.2f}s"
    return svg.replace(f'dur="{base}"', f'dur="{fast}"')


# ---------------------------------------------------------------- 小图标（16–48 像素、托盘、网页标签）
# 不是简化成一个符号，而是同一幅画“放大主角、加粗线条”：月牙更厚、晨星更大，光晕、涟漪、光芒、
# 星点、云、海面碎光都留着，也都在动；只去掉小到看不见的细线和小点。
MINI_HEAD = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 140" width="140" height="140">"""
MINI_COMMON = """<defs>
  <mask id="mm" maskUnits="userSpaceOnUse" x="-20" y="-20" width="180" height="180"><rect x="-20" y="-20" width="180" height="180" fill="#fff"/><circle cx="80" cy="54" r="39" fill="#000"/></mask>
  <clipPath id="mo"><circle cx="54" cy="70" r="50"/></clipPath>
  <clipPath id="mc"><rect width="140" height="140" rx="32"/></clipPath>
</defs>"""
MOON_ARC = '<path d="M37.6 24.9 A48 48 0 0 0 8.9 86.4" fill="none" stroke="#FFF" stroke-width="3.2" stroke-linecap="round" opacity=".85"/>'


def twinkle(x: float, y: float, sx: float, sy: float, color: str, dur: str, begin: str = "0s") -> str:
    return (f'<g transform="translate({x} {y})"><g><use href="#sp" transform="rotate(45) scale({sx} {sy})" fill="{color}"/>'
            f'<animateTransform attributeName="transform" type="scale" values=".35;1.25;.35" dur="{dur}" begin="{begin}" repeatCount="indefinite"/></g></g>')


def hero_star(x: float, y: float, scale: float, breath: str, ripple: str = "#FFF4D4") -> str:
    """晨星：光晕呼吸 + 涟漪 + 十字光芒 + 旋转的光冠 + 棱镜星本体强呼吸。"""
    return f"""<!--hero--><g transform="translate({x} {y})">
  <circle r="40" fill="url(#aura)"><animate attributeName="r" values="28;48;28" dur="{breath}" repeatCount="indefinite"/><animate attributeName="opacity" values=".7;1;.7" dur="{breath}" repeatCount="indefinite"/></circle>
  <circle r="12" fill="none" stroke="{ripple}" stroke-width="3"><animate attributeName="r" values="10;58" dur="{breath}" repeatCount="indefinite"/><animate attributeName="opacity" values=".9;0" dur="{breath}" repeatCount="indefinite"/></circle>
  <g><use href="#sp" transform="scale({58 * scale:.1f} 3.2)" fill="#FFF"/><use href="#sp" transform="scale(3.2 {46 * scale:.1f})" fill="#FFF"/><animate attributeName="opacity" values=".4;1;.4" dur="{breath}" repeatCount="indefinite"/></g>
  <g opacity=".45"><use href="#sp" transform="rotate(22.5) scale({30 * scale:.1f})" fill="#FFE4B8"/><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="28.8s" repeatCount="indefinite"/></g>
  <g filter="url(#starDrop)"><use href="#prism" transform="scale({1.32 * scale:.2f})"/><circle r="6" fill="#FFF" filter="url(#soft)"><animate attributeName="r" values="4.5;8;4.5" dur="{breath}" repeatCount="indefinite"/></circle>
    <animateTransform attributeName="transform" type="scale" values=".84;1.26;.84" dur="{breath}" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" repeatCount="indefinite"/></g>
</g><!--/hero-->"""


def moon(fill: str, rim: bool, float_dur: str = "7.2s", opacity: str = "1") -> str:
    glow = ('<circle cx="80" cy="54" r="39" fill="none" stroke="url(#moonRim)" stroke-width="4.5" clip-path="url(#mo)">'
            '<animate attributeName="opacity" values=".3;1;.3" dur="3.6s" repeatCount="indefinite"/></circle>') if rim else ""
    edge = ('<circle cx="54" cy="70" r="51.5" fill="none" stroke="#7E3462" stroke-opacity=".38" stroke-width="3" mask="url(#mm)"/>'
            if fill != "url(#moonNight)" else "")     # 小尺寸下粉月亮压在粉天空上会糊：描一圈淡梅子色的边
    return (f'<g opacity="{opacity}">{edge}<circle cx="54" cy="70" r="50" fill="{fill}" mask="url(#mm)" filter="url(#moonDrop)"/>{MOON_ARC}{glow}'
            f'<animateTransform attributeName="transform" type="translate" values="0,-3;0,3;0,-3" dur="{float_dur}" repeatCount="indefinite"/></g>')


def meteor(x: float, y: float, angle: float, dur: str, at: str) -> str:
    return (f'<g transform="translate({x} {y}) rotate({angle})"><g opacity="0"><line x1="-34" y1="0" x2="0" y2="0" stroke="url(#meteor)" stroke-width="3.2" stroke-linecap="round"/><circle r="2.4" fill="#FFF"/>'
            f'<animateTransform attributeName="transform" type="translate" values="0,0;0,0;80,0;80,0" keyTimes="0;{at};.62;1" dur="{dur}" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;{at};.45;.62;1" dur="{dur}" repeatCount="indefinite"/></g></g>')


def birds(color: str, dur: str, y0: int, y1: int) -> str:
    return (f'<g fill="none" stroke="{color}" stroke-width="2.6" stroke-linecap="round"><g><path d="M0 0 q4.5 -4.5 9 0 q4.5 -4.5 9 0"/><path d="M18 9 q3.5 -3.5 7 0 q3.5 -3.5 7 0"/>'
            f'<animateTransform attributeName="transform" type="translate" values="-40,{y0};150,{y1}" dur="{dur}" repeatCount="indefinite"/></g></g>')


def mini_scene(period: str) -> str:
    if period == "day":            # 破晓：粉色天、晨星从云海上升起的那一刻
        return f"""<rect width="140" height="140" fill="url(#skyDawn)"/>
<g transform="translate(96 52)"><g>
  <polygon points="0,0 -44,-76 -20,-82" fill="url(#ray)"/><polygon points="0,0 -8,-86 16,-84" fill="url(#ray)"/>
  <polygon points="0,0 30,-76 52,-62" fill="url(#ray)"/><polygon points="0,0 64,-34 68,-8" fill="url(#ray)" opacity=".7"/>
  <animateTransform attributeName="transform" type="rotate" values="-6;6;-6" dur="7.2s" repeatCount="indefinite"/><animate attributeName="opacity" values=".55;1;.55" dur="3.6s" repeatCount="indefinite"/></g></g>
{twinkle(20, 22, 4.5, 6.8, "#FFF4FA", "2.4s")}{twinkle(130, 74, 3.4, 5, "#FFF4D8", "1.8s", ".6s")}{twinkle(56, 12, 3, 4.4, "#FFFFFF", "3s", "1.2s")}
<path d="M0 -10 A10 10 0 0 0 0 10 A7.4 10 0 0 1 0 -10 Z" fill="#FFF8FA" transform="translate(124 20) rotate(26)"/>
<rect y="104" width="140" height="36" fill="url(#seaDawn)"/>
<rect y="102.6" width="140" height="3" fill="url(#horizon)"/>
<rect x="84" y="106" width="22" height="30" fill="url(#refl)" opacity=".8"/>
<line x1="80" y1="113" x2="112" y2="113" stroke="#FFF4D2" stroke-width="4" stroke-linecap="round"><animate attributeName="x1" values="80;70;80" dur="3.6s" repeatCount="indefinite"/><animate attributeName="x2" values="112;122;112" dur="3.6s" repeatCount="indefinite"/></line>
<line x1="86" y1="122" x2="106" y2="122" stroke="#FFC4DC" stroke-width="2.6" stroke-linecap="round" opacity=".7"/>
{moon("url(#moonG)", rim=True)}
{hero_star(96, 52, 1, "3.6s")}
<g><path d="M-10 108 L-10 99 Q8 89 24 96 Q42 85 60 93 Q78 83 96 93 Q114 85 132 93 Q148 87 152 99 L152 108 Z" fill="url(#cloudMid)"/><animateTransform attributeName="transform" type="translate" values="-6,0;6,0;-6,0" dur="7.2s" repeatCount="indefinite"/></g>
<g transform="translate(70 66) rotate(-21)"><path d="M-60 0 A60 18 0 0 0 60 0" fill="none" stroke="url(#orbitF)" stroke-width="3.4" stroke-linecap="round"/>
  <g><circle r="9" fill="#FFE8BE" opacity=".45" filter="url(#soft)"/><circle r="5.4" fill="url(#pearl)"/>
    <animateMotion path="M 60 0 A 60 18 0 0 1 -60 0" dur="7.2s" calcMode="spline" keyTimes="0;1" keySplines=".45 0 .55 1" repeatCount="indefinite"/></g></g>
<g><path d="M44 110 Q60 99 78 105 Q96 95 116 103 Q132 97 152 105 L152 110 Z" fill="url(#cloudNear)"/><animateTransform attributeName="transform" type="translate" values="5,0;-5,0;5,0" dur="10.8s" repeatCount="indefinite"/></g>
{meteor(18, 14, 24, "7.2s", ".2")}"""
    if period == "night":          # 守夜：梅子夜空、星座、极光，月亮守着睡着的晨星
        return f"""<rect width="140" height="140" fill="url(#skyNight)"/>
<ellipse cx="82" cy="34" rx="92" ry="18" fill="url(#milky)" transform="rotate(-22 82 34)"/>
<g fill="#FFE8F0">
  <circle cx="14" cy="16" r="2"><animate attributeName="opacity" values=".3;1;.3" dur="2.1s" repeatCount="indefinite"/></circle>
  <circle cx="128" cy="14" r="1.8"><animate attributeName="opacity" values="1;.25;1" dur="3.1s" repeatCount="indefinite"/></circle>
  <circle cx="124" cy="80" r="1.7"><animate attributeName="opacity" values=".2;.95;.2" dur="2.4s" repeatCount="indefinite"/></circle>
  <circle cx="64" cy="20" r="1.5"><animate attributeName="opacity" values=".4;1;.4" dur="1.8s" repeatCount="indefinite"/></circle>
</g>
<g stroke="#FFD0E0" stroke-width="1.8" opacity=".75" fill="#FFF"><polyline points="14,26 36,14 58,22 80,12" fill="none" stroke-dasharray="3.5 3.5"/>
  <circle cx="14" cy="26" r="2.6"/><circle cx="36" cy="14" r="2.2"/><circle cx="58" cy="22" r="2.4"/><circle cx="80" cy="12" r="2"/></g>
<path d="M-10 72 Q30 52 70 66 T150 56 L150 80 Q110 94 70 84 T-10 92 Z" fill="url(#aurora)"><animate attributeName="opacity" values=".35;.95;.35" dur="6s" repeatCount="indefinite"/><animateTransform attributeName="transform" type="translate" values="-6,0;6,-2;-6,0" dur="9s" repeatCount="indefinite"/></path>
<circle cx="50" cy="70" r="58" fill="url(#auraCold)"><animate attributeName="r" values="50;68;50" dur="5s" repeatCount="indefinite"/><animate attributeName="opacity" values=".6;1;.6" dur="5s" repeatCount="indefinite"/></circle>
<g transform="translate(72 64) rotate(-21)"><ellipse rx="60" ry="18" fill="none" stroke="#FFD0E0" stroke-width="2.6" stroke-dasharray="1 9" stroke-linecap="round" opacity=".9"><animate attributeName="stroke-dashoffset" values="0;-30" dur="3.5s" repeatCount="indefinite"/></ellipse></g>
<rect y="106" width="140" height="34" fill="url(#seaNight)"/>
<rect y="105.4" width="140" height="1.6" fill="#FFC0D4" opacity=".55"/>
<line x1="20" y1="114" x2="56" y2="114" stroke="#FFE8EE" stroke-width="3" stroke-linecap="round"><animate attributeName="opacity" values=".25;.9;.25" dur="3s" repeatCount="indefinite"/></line>
<line x1="27" y1="123" x2="49" y2="123" stroke="#FFE8EE" stroke-width="2.4" stroke-linecap="round"><animate attributeName="opacity" values=".8;.2;.8" dur="3.6s" repeatCount="indefinite"/></line>
{moon("url(#moonNight)", rim=False, float_dur="10s")}
<!--hero--><g transform="translate(100 48)">
  <circle r="24" fill="url(#auraCold)"><animate attributeName="r" values="18;30;18" dur="5s" repeatCount="indefinite"/></circle>
  <g><use href="#fat" transform="rotate(45) scale(13 19)" fill="#FFE0EA"/><use href="#fat" transform="rotate(45) scale(5.5 8.5)" fill="#FFF"/>
    <animateTransform attributeName="transform" type="scale" values=".8;1.2;.8" dur="5s" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" repeatCount="indefinite"/></g>
  <g fill="none" stroke="#FFC8DA" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 -20 h7 l-7 8 h7"><animate attributeName="opacity" values="0;1;0" dur="2.5s" repeatCount="indefinite"/><animateTransform attributeName="transform" type="translate" values="0,0;4,-8" dur="2.5s" repeatCount="indefinite"/></path>
    <path d="M22 -30 h5 l-5 6 h5" opacity="0"><animate attributeName="opacity" values="0;1;0" dur="2.5s" begin="1.25s" repeatCount="indefinite"/><animateTransform attributeName="transform" type="translate" values="0,0;4,-8" dur="2.5s" begin="1.25s" repeatCount="indefinite"/></path>
  </g>
</g><!--/hero-->
{meteor(74, 8, 28, "6s", ".4")}{meteor(28, 34, 32, "8s", ".55")}"""
    if period == "morning":        # 晨曦：太阳从云海里升起，晨星还挂着，鸟飞过
        return f"""<rect width="140" height="140" fill="url(#skyMorn)"/>
<g transform="translate(90 106)"><g>
  <polygon points="0,0 -74,-98 -46,-108" fill="url(#ray)"/><polygon points="0,0 -18,-112 14,-112" fill="url(#ray)"/>
  <polygon points="0,0 30,-110 64,-92" fill="url(#ray)"/><polygon points="0,0 70,-66 84,-40" fill="url(#ray)"/>
  <polygon points="0,0 -84,-50 -74,-28" fill="url(#ray)" opacity=".7"/>
  <animateTransform attributeName="transform" type="rotate" values="-5;5;-5" dur="7.2s" repeatCount="indefinite"/><animate attributeName="opacity" values=".6;1;.6" dur="3.6s" repeatCount="indefinite"/></g></g>
<circle cx="90" cy="106" r="52" fill="url(#sunGlow)"><animate attributeName="r" values="44;60;44" dur="3.6s" repeatCount="indefinite"/></circle>
<circle cx="90" cy="104" r="26" fill="url(#sunG)"><animate attributeName="cy" values="112;98;112" dur="9s" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" repeatCount="indefinite"/></circle>
{moon("url(#moonG)", rim=False, opacity=".78")}
<g opacity=".6"><path d="M-10 66 Q14 54 34 61 Q56 50 78 59 Q104 50 150 61 L150 74 L-10 74 Z" fill="url(#cloudMorn)"/><animateTransform attributeName="transform" type="translate" values="-8,0;8,0;-8,0" dur="12s" repeatCount="indefinite"/></g>
<rect y="104" width="140" height="36" fill="url(#seaMorn)"/>
<rect y="102.6" width="140" height="3" fill="url(#horizon)"/>
<rect x="76" y="106" width="28" height="32" fill="url(#refl)"><animate attributeName="opacity" values=".6;1;.6" dur="3.6s" repeatCount="indefinite"/></rect>
<line x1="68" y1="113" x2="112" y2="113" stroke="#FFF4D2" stroke-width="4" stroke-linecap="round"><animate attributeName="opacity" values=".45;1;.45" dur="2.4s" repeatCount="indefinite"/></line>
<line x1="76" y1="122" x2="104" y2="122" stroke="#FFE4C0" stroke-width="3" stroke-linecap="round"><animate attributeName="opacity" values="1;.35;1" dur="3s" repeatCount="indefinite"/></line>
<g><path d="M-8 106 L-8 96 Q10 85 26 92 Q42 81 60 89 Q74 81 90 91 Q108 83 126 91 Q142 85 152 96 L152 106 Z" fill="url(#cloudMorn)"/>
  <path d="M-6 96 Q10 85 26 92 Q42 81 60 89 Q74 81 90 91 Q108 83 126 91 Q142 85 150 96" fill="none" stroke="#FFF6DC" stroke-width="2.6" opacity=".85"/>
  <animateTransform attributeName="transform" type="translate" values="-6,0;6,0;-6,0" dur="8s" repeatCount="indefinite"/></g>
{hero_star(94, 40, .82, "3.6s")}
{birds("#A0587E", "13s", 40, 20)}
{twinkle(22, 20, 3.6, 5.4, "#FFF6E8", "2.4s")}"""
    if period == "noon":           # 白昼：太阳就是那颗星，彩虹日晕、旋转的光冠、积云、海面碎光
        clouds = ('<g fill="url(#cloudDay)"><g><circle cx="22" cy="40" r="10"/><circle cx="34" cy="35" r="13"/><circle cx="47" cy="41" r="9"/><rect x="12" y="40" width="44" height="11" rx="5.5"/>'
                  '<animateTransform attributeName="transform" type="translate" values="-6,0;12,0;-6,0" dur="13s" repeatCount="indefinite"/></g>'
                  '<g opacity=".92"><circle cx="110" cy="92" r="8"/><circle cx="120" cy="88" r="10"/><circle cx="131" cy="93" r="7"/><rect x="102" y="92" width="36" height="8" rx="4"/>'
                  '<animateTransform attributeName="transform" type="translate" values="6,0;-10,0;6,0" dur="11s" repeatCount="indefinite"/></g></g>')
        sparks = "".join(f'<use href="#sp" transform="translate({x} {y}) scale({k})"><animate attributeName="opacity" values="{v}" dur="{d}" repeatCount="indefinite"/></use>'
                         for x, y, k, v, d in ((38, 118, 4, "0;1;0", "1.5s"), (88, 116, 5, "1;0;1", "1.3s"), (118, 128, 3.6, "0;1;0", "1.9s"), (62, 130, 3, "1;0;1", "1.7s")))
        return f"""<rect width="140" height="140" fill="url(#skyDay)"/>
<circle cx="54" cy="70" r="50" fill="#FFF" opacity=".28" mask="url(#mm)"/>
<circle cx="54" cy="70" r="50" fill="none" stroke="#FFF" stroke-width="2" stroke-dasharray="5 6" opacity=".55"/>
{MOON_ARC}
{clouds}
<!--hero--><g transform="translate(92 52)">
  <circle r="56" fill="url(#auraDay)"><animate attributeName="r" values="46;64;46" dur="4s" repeatCount="indefinite"/></circle>
  <circle r="14" fill="none" stroke="#FFF" stroke-width="3"><animate attributeName="r" values="12;60" dur="4s" repeatCount="indefinite"/><animate attributeName="opacity" values=".8;0" dur="4s" repeatCount="indefinite"/></circle>
  <g opacity=".55"><use href="#sp" transform="scale(62)" fill="#FFF"/><use href="#sp" transform="rotate(22.5) scale(48)" fill="#FFF6D8"/><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="28.8s" repeatCount="indefinite"/></g>
  <circle r="40" fill="none" stroke="url(#rainbow)" stroke-width="4" opacity=".75"><animate attributeName="r" values="37;43;37" dur="4s" repeatCount="indefinite"/></circle>
  <circle r="30" fill="none" stroke="url(#rainbow)" stroke-width="2.6" opacity=".55"><animate attributeName="r" values="32;27;32" dur="4s" repeatCount="indefinite"/></circle>
  <circle r="23" fill="url(#sunDay)"><animate attributeName="r" values="21;25;21" dur="4s" repeatCount="indefinite"/></circle>
  <g><use href="#prism" transform="scale(.66)"/><animateTransform attributeName="transform" type="scale" values=".88;1.16;.88" dur="4s" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" repeatCount="indefinite"/></g>
</g><!--/hero-->
{birds("#B86A90", "15s", 70, 56)}
<rect y="106" width="140" height="34" fill="url(#seaDay)"/>
<rect y="104.6" width="140" height="3" fill="url(#horizon)"/>
<rect x="80" y="108" width="24" height="30" fill="#FFF" opacity=".35"><animate attributeName="opacity" values=".2;.5;.2" dur="4s" repeatCount="indefinite"/></rect>
<g fill="#FFF">{sparks}</g>"""
    raise ValueError(period)


def build_mini(period: str, full_svg: str) -> str:
    """小图标：用这个时段完整图标的颜色和零件（渐变、棱镜星、玻璃边），重新排一幅主角更大的画。"""
    defs = full_svg[full_svg.index("<defs>"):full_svg.index("</defs>") + len("</defs>")]
    rim = "#FFD0E0" if period == "night" else "#FFF"
    body = (f'{MINI_COMMON}\n<g clip-path="url(#mc)">\n{mini_scene(period)}\n<use href="#glass"/>\n</g>\n'
            f'<rect x="1" y="1" width="138" height="138" rx="31" fill="none" stroke="{rim}" stroke-opacity=".35" stroke-width="2"/>')
    return f"{MINI_HEAD}\n{defs}\n{body}\n</svg>\n"


def split_hero(svg: str) -> tuple[str, str]:
    """托盘动画用：(去掉晨星的底图, 只有晨星的一层)。"""
    a, rest = svg.split("<!--hero-->", 1)
    hero, b = rest.split("<!--/hero-->", 1)
    base = a + b
    head, tail = svg.split('<g clip-path="url(#mc)">', 1)
    only = head + '<g clip-path="url(#mc)">' + hero + "</g>\n</svg>\n"
    return base, only


def main() -> None:
    files: dict[str, str] = {}
    for period, (scene, frame, grads, colors) in PERIODS.items():
        full = build(scene, frame, grads, colors, None)
        files[f"icon-{period}.svg"] = full
        files[f"icon-{period}-think.svg"] = add_think(full, period)
        if period == "day":
            files["icon-day-rise.svg"] = add_rise(full)
        files[f"icon-{period}-small.svg"] = build_mini(period, full)
    text = SRC.read_text(encoding="utf-8")
    for name, gid, grads in (("xi-day.svg", "xiDawn", DAY), ("xi-night.svg", "xiNight", NIGHT)):
        if f'id="{gid}"' in text:
            files[name] = build_mascot(gid, grads)
    files = {name: prune(ease_loops(svg)) for name, svg in files.items()}
    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
        for name, svg in files.items():
            (out / name).write_text(svg, encoding="utf-8")
    for folder in (BRAND, KIT):
        folder.mkdir(parents=True, exist_ok=True)
        for name, svg in files.items():
            plain = name.removesuffix(".svg")
            brand_name = f"{plain}-animated.svg" if folder == BRAND and plain in (f"icon-{p}" for p in PERIODS) else name
            (folder / brand_name).write_text(svg, encoding="utf-8")
    print("写好：", ", ".join(f"{n}（{len(v) // 1024} KB）" for n, v in files.items()))
    write_bitmaps(files)


TRAY_FRAMES = 12


def write_bitmaps(files: dict) -> None:
    """桌面快捷方式、任务栏、托盘要位图：PNG、多尺寸 .ico（32 像素及以下用小图标那一版）、托盘的呼吸动画帧。
    需要 resvg-py、Pillow。"""
    import io
    import math

    import resvg_py
    from PIL import Image

    def render(svg: str, size: int) -> Image.Image:
        return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=size, height=size)))).convert("RGBA")

    for period in PERIODS:
        name = f"icon-{period}"
        full, small = files[name + ".svg"], files[name + "-small.svg"]
        sizes = {s: render(small if s <= 32 else full, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)}
        for out in OUTS:
            sizes[256].save(out / f"{name}-256.png", optimize=True)
            render(small, 64).save(out / f"{name}-small-64.png", optimize=True)
            sizes[256].save(out / f"{name}.ico", sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])
        for size in (1024, 512, 256, 128, 64):
            render(full, size).save(BRAND / f"{name}-{size}.png", optimize=True)
        for size in (48, 32, 24, 16):
            render(small, size).save(BRAND / f"{name}-small-{size}.png", optimize=True)
        sizes[256].save(BRAND / f"{name}.ico", sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])

        # 托盘：她在想事情时，晨星在托盘里呼吸（底图 + 一层晨星，按呼吸曲线放大缩小）
        base_svg, hero_svg = split_hero(small)
        big = 4                                     # 先画大再缩小，边缘干净
        base = render(base_svg, 64 * big)
        hero = render(hero_svg, 64 * big)
        cx, cy = _hero_center(small)
        mask = render(small, 64 * big).getchannel("A")
        for out in OUTS:
            (out / "tray").mkdir(exist_ok=True)
        for i in range(TRAY_FRAMES):
            t = i / TRAY_FRAMES
            k = .84 + .42 * (1 - math.cos(2 * math.pi * t)) / 2
            w = round(hero.width * k)
            layer = hero.resize((w, w), Image.LANCZOS)
            frame = base.copy()
            px, py = round(cx / 140 * base.width * (1 - k)), round(cy / 140 * base.height * (1 - k))
            tmp = Image.new("RGBA", base.size, (0, 0, 0, 0))
            tmp.paste(layer, (px, py), layer)
            frame.alpha_composite(tmp)
            frame.putalpha(Image.composite(mask, Image.new("L", mask.size, 0), mask))
            frame = frame.resize((64, 64), Image.LANCZOS)
            for out in OUTS:
                frame.save(out / "tray" / f"{period}-{i:02d}.png", optimize=True)
    print("位图：四个时段的 PNG、.ico（小尺寸用小图标）、托盘呼吸帧")


def _hero_center(svg: str) -> tuple[float, float]:
    m = re.search(r'<!--hero--><g transform="translate\(([\d.]+) ([\d.]+)\)"', svg)
    return float(m.group(1)), float(m.group(2))

if __name__ == "__main__":
    main()

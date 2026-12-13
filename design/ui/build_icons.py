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

用法：python design/ui/build_icons.py   → 写到 yuandai/webui/icons/（远黛用）和 design/alaxee-kit/brand/icons/（PNG、ico）
然后跑 design/ui/build_kit.py 把整套（图标、logo、字体、变量、界面模板）整理好。
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "alaxee-v11" / "1-icons-wordmark.svg"
ROOT = HERE.parent.parent
OUTS = [ROOT / "yuandai" / "webui" / "icons"]
KIT_ICONS = ROOT / "design" / "alaxee-kit" / "brand" / "icons"   # 拿去别的项目用的那一套：PNG、ico 直接写进去，SVG 由 build_kit.py 整理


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


# ---------------------------------------------------------------- 软件里用的无框版（12-03 他说：软件内的图标不要外框，像融在界面里，不像嵌进去的）
# 同一幅画（大图标，不是删减过的小图标）、同样的动画，只是去掉圆角方框、玻璃高光和描边，四边柔柔地淡进背景里。
# 12-03 第一版用圆形羽化，四个角上的东西（云、鸟、城市剪影、极光）被淡掉了，看着像小图标；
# 第二版是羽化的圆角方形：整幅都在了，但还是一块方的底，和周围割裂；
# 现在（第三版）去掉画的底——天空、海面、地平线那几块铺满的底色，只留画里的东西（晨星、月亮、云、星点、
# 鸟、城市剪影、极光、光晕），直接浮在界面上，和启动画面一样。伸到边上的东西（极光、云带、光晕）在边上柔柔淡掉。
# 应用图标、任务栏、托盘、网页标签还是带框的那一套（系统里要有一个“形状”）。
BARE_MASK = ('<filter id="bareF" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="9"/></filter>'
             '<mask id="bare" maskUnits="userSpaceOnUse" x="-10" y="-10" width="160" height="160">'
             '<rect x="16" y="14" width="108" height="112" rx="34" fill="#fff" filter="url(#bareF)"/>'
              # 月亮本体要清楚：裁剪框只管整体毛边，月亮区域再压一块实心（12-13 主人：月亮左半边虚化）
              '<rect x="2" y="12" width="110" height="110" fill="#fff"/></mask>'
             '<linearGradient id="bareSeaG" gradientUnits="userSpaceOnUse" x1="0" y1="96" x2="0" y2="108">'
             '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
             '<mask id="bareSea" maskUnits="userSpaceOnUse" x="-20" y="-20" width="180" height="180">'
             '<rect x="-20" y="-20" width="180" height="180" fill="url(#bareSeaG)"/></mask>'
             # 12-03 他说左上角的小图标“似乎有一些小问题”：底色去掉以后，云带、城市剪影、海雾的底边是一条平的直线，
             # 浮在界面上很硬——底边这一截柔柔淡掉（只看自己的上下：上面的波浪轮廓都留着）
             '<linearGradient id="bareFeatherG" x1="0" y1="0" x2="0" y2="1">'
             '<stop offset="0" stop-color="#fff"/><stop offset=".45" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
             '<mask id="bareFeather" maskContentUnits="objectBoundingBox"><rect width="1" height="1" fill="url(#bareFeatherG)"/></mask>'
             # 白天的淡月（白色 30%）是叠在粉色天空上才好看的：浮在深色房间上变成一块灰盘子。换成月亮自己的颜色
             '<radialGradient id="bareMoon" cx=".78" cy=".32" r=".82"><stop offset="0" stop-color="#FFFEFA"/>'
             '<stop offset=".5" stop-color="#FCE4EE"/><stop offset="1" stop-color="#EBB0CB"/></radialGradient>')
_TAIL = r'[^>]*?(?:/>|>.*?</%s>)'


def _drop(svg: str, head: str, tag: str) -> str:
    return re.sub(head + _TAIL % tag, "", svg, flags=re.S)


def bare(svg: str) -> str:
    """带框的大图标 → 无框版：去掉框和玻璃，再去掉画的底色，只留画里的东西。"""
    svg = svg.replace('<use href="#glass"/>', "")
    svg = re.sub(r'<rect[^>]*rx="3\d(?:\.\d)?"[^>]*fill="none"[^>]*/>', "", svg)       # 外框描边、顶上那道亮边
    assert 'fill="none" stroke="url(#rimTop)"' not in svg.split("</defs>", 1)[-1]
    n = len(svg)
    svg = _drop(svg, r'<rect (?:y="[\d.]+" )?width="140" height="[\d.]+" fill="(?!none)', "rect")   # 天空、海面、大气带、地平线、破晓的夜色
    assert len(svg) < n, "没找到画的底色"
    svg = _drop(svg, r'<ellipse cx="[\d.]+" cy="[\d.]+" rx="1[01]\d"', "ellipse")               # 贴着地平线铺开的大光晕
    svg = _drop(svg, r'<line x1="[\d.]+" y1="(1(?:0[6-9]|[1-3]\d))(?:\.0)?" x2="[\d.]+" y2="\1(?:\.0)?"', "line")  # 海面上的碎光
    svg = _drop(svg, r'<rect x="[\d.]+" y="10[6-9]"', "rect")                                        # 海里的倒影
    svg = _drop(svg, r'<ellipse cx="[\d.]+" cy="1[1-3]\d"', "ellipse")
    svg = re.sub(r'(<circle cx="[\d.]+" cy="10[4-9]" r="\d+" fill="url\(#sunG\)")', r'\1 mask="url(#bareSea)"', svg)  # 半露出海面的太阳：下沿淡进去，不是一刀切
    svg = re.sub(r'(<path d="M-?\d+ \d+[^"]*Z" fill="(?:url\(#(?:cloud\w*|n13Mist)\)|#2C1430)")', r'\1 mask="url(#bareFeather)"', svg)   # 云带、海雾、城市剪影的平底
    svg = re.sub(r'(<path d="M56 104 [^"]*" fill="none" stroke="#FFB0D0")', r'\1 mask="url(#bareFeather)"', svg)   # 城市剪影的描边
    svg = re.sub(r'(<rect x="[\d.]+" y="[\d.]+" width="[\d.]+" height="26" fill="url\(#n13Curtain\)")', r'\1 filter="url(#soft)"', svg)  # 极光的光帘：方边柔开
    # 守夜醒着时月亮压暗一半（让晨星最亮）：在夜空上是暗下去，浮在界面上是半透明、透出后面的极光，像个影子
    svg = re.sub(r'<g opacity="\.5"><use href="#cres" fill="url\(#moonNight\)"', '<g opacity=".86"><use href="#cres" fill="url(#moonNight)"', svg)
    svg = svg.replace('<use href="#cres" fill="#FFF" opacity=".3"/>', '<use href="#cres" fill="url(#bareMoon)" opacity=".72"/>')   # 白天的淡月
    # 白昼月亮外那圈虚线轨道：带框版铺在粉天上是一圈淡淡的白点；无框版浮在深色界面上，3/4 的短划贴着月亮边像锯齿（12-03 他说的“虚线描边”）。
    # 换成很细的圆点、再淡一点：轨道还在，不再像给月亮描了一圈边
    svg = svg.replace('stroke="#FFF" stroke-width=".9" stroke-dasharray="3 4" opacity=".5"', 'stroke="#FFF" stroke-width=".8" stroke-dasharray=".3 3.6" stroke-linecap="round" opacity=".42"')
    svg = re.sub(r'(<use href="#cres" fill="url\(#moonG\)"><animate attributeName="opacity" values=")\.3;\.6;\.3', r'\1.62;.9;.62', svg)   # 晨曦的淡月
    svg = svg.replace('clip-path="url(#ic)"', 'mask="url(#bare)"')
    assert 'id="bare"' not in svg
    return svg.replace("<defs>", "<defs>" + BARE_MASK, 1)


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
    if period.startswith("night"):  # 守夜：和大图标同一幅夜，主角放大、线条加粗
        return night_scene(small=True, sleep=period == "night-sleep")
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


# ---------------------------------------------------------------- 守夜（V13 重画）
# V11 的夜景粉色化以后最空：大片暗色、极光发灰发棕、星星少、海面一块灰框。重画成一幅更满的夜：
# 天边一圈玫瑰色的光、密的星和闪烁的四角星、粉紫薄荷三色极光、流星、轨道上走的珍珠、
# 地平线上远远的外滩（东方明珠 + 一点点亮着的窗）、海面月光和星光的倒影、往上飘的光点；
# 晨星睡着（呼吸慢、冒 z），月亮守着它。
NIGHT_DEFS = """<defs>
  <linearGradient id="n13Sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1C0E24"/><stop offset=".42" stop-color="#36193C"/><stop offset=".74" stop-color="#5E2D56"/><stop offset=".92" stop-color="#9A4E78"/><stop offset="1" stop-color="#C06A8E"/></linearGradient>
  <linearGradient id="n13Sea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7A3A66"/><stop offset=".35" stop-color="#4A2148"/><stop offset="1" stop-color="#22102A"/></linearGradient>
  <linearGradient id="n13Aur" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#FF8EC2" stop-opacity="0"/><stop offset=".2" stop-color="#FF8EC2" stop-opacity=".75"/><stop offset=".55" stop-color="#C9A0FF" stop-opacity=".7"/><stop offset=".85" stop-color="#9EE8D6" stop-opacity=".6"/><stop offset="1" stop-color="#9EE8D6" stop-opacity="0"/></linearGradient>
  <linearGradient id="n13Curtain" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity="0"/><stop offset=".5" stop-color="#FFC4E0" stop-opacity=".55"/><stop offset="1" stop-color="#FFC4E0" stop-opacity="0"/></linearGradient>
  <radialGradient id="n13Glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFD6E8" stop-opacity=".75"/><stop offset=".45" stop-color="#F29AC4" stop-opacity=".28"/><stop offset="1" stop-color="#F29AC4" stop-opacity="0"/></radialGradient>
  <radialGradient id="n13Horizon" cx=".5" cy="1" r=".6"><stop offset="0" stop-color="#FFB6CF" stop-opacity=".7"/><stop offset="1" stop-color="#FFB6CF" stop-opacity="0"/></radialGradient>
  <linearGradient id="n13Mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E9A6C8" stop-opacity=".55"/><stop offset="1" stop-color="#7A3A66" stop-opacity="0"/></linearGradient>
  <linearGradient id="n13Refl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE0EC" stop-opacity=".75"/><stop offset="1" stop-color="#FFE0EC" stop-opacity="0"/></linearGradient>
  <radialGradient id="n13Star" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".3" stop-color="#FFEAF4"/><stop offset=".7" stop-color="#FFB8D8"/><stop offset="1" stop-color="#EE8CBC"/></radialGradient>
  <radialGradient id="n13Bloom" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFE6F2" stop-opacity=".6"/><stop offset=".25" stop-color="#FFD0E6" stop-opacity=".42"/><stop offset=".6" stop-color="#E890C0" stop-opacity=".18"/><stop offset="1" stop-color="#E890C0" stop-opacity="0"/></radialGradient>
  <linearGradient id="n13Met" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#FFC4DC" stop-opacity="0"/><stop offset="1" stop-color="#FFFFFF"/></linearGradient>
  <linearGradient id="n13FHot" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#FFE8F4"/></linearGradient>
  <linearGradient id="n13FWarm" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFD8EC"/><stop offset="1" stop-color="#F488BE"/></linearGradient>
  <linearGradient id="n13FRose" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE4F2"/><stop offset="1" stop-color="#D46AB2"/></linearGradient>
  <linearGradient id="n13FCold" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#B496F2"/><stop offset="1" stop-color="#F2E4FF"/></linearGradient>
  <g id="n13Prism"><g transform="rotate(45)">
    <path d="M0 0 L-5.8 -5.8 Q-2 -17 0 -41 Z" fill="url(#n13FHot)"/><path d="M0 0 L0 -41 Q2 -17 5.8 -5.8 Z" fill="url(#n13FWarm)"/>
    <path d="M0 0 L5.8 -5.8 Q12 -1.6 27 0 Z" fill="url(#n13FHot)"/><path d="M0 0 L27 0 Q12 1.6 5.8 5.8 Z" fill="url(#n13FRose)"/>
    <path d="M0 0 L5.8 5.8 Q2 17 0 41 Z" fill="url(#n13FRose)"/><path d="M0 0 L0 41 Q-2 17 -5.8 5.8 Z" fill="url(#n13FCold)"/>
    <path d="M0 0 L-5.8 5.8 Q-12 1.6 -27 0 Z" fill="url(#n13FCold)"/><path d="M0 0 L-27 0 Q-12 -1.6 -5.8 -5.8 Z" fill="url(#n13FHot)"/>
    <line x1="0" y1="-39" x2="0" y2="39" stroke="#FFF" stroke-width=".9" opacity=".9"/><line x1="-25" y1="0" x2="25" y2="0" stroke="#FFF" stroke-width=".75" opacity=".8"/>
    <polygon points="0,-6.2 4.6,0 0,6.2 -4.6,0" fill="#FFF"/></g></g>
</defs>"""


def _a(attr: str, values: str, dur: str, begin: str = "0s") -> str:
    return f'<animate attributeName="{attr}" values="{values}" dur="{dur}" begin="{begin}" repeatCount="indefinite"/>'


def night_scene(small: bool, sleep: bool = False) -> str:
    import random
    rnd = random.Random(13)
    k = 2.2 if small else 1.0                    # 小图标：线条和点都加粗
    hz = 106 if small else 104                    # 地平线
    if sleep:                                     # 晨星：睡着时缩在右上
        sx, sy = (100, 46) if small else (96, 48)
    else:                                         # 醒着：站到画面中间偏右，和破晓同一个位置
        sx, sy = (84, 56) if small else (86, 52)
    dim = "1" if sleep else ".5"                  # 醒着时月亮退后当背景（像破晓那样半透明），睡着时月亮守着她
    out = [f'<rect width="140" height="140" fill="url(#n13Sky)"/>',
           f'<ellipse cx="70" cy="{hz}" rx="110" ry="40" fill="url(#n13Horizon)">{_a("opacity", ".7;1;.7", "6s")}</ellipse>',
           '<ellipse cx="84" cy="32" rx="96" ry="17" fill="url(#milky)" transform="rotate(-22 84 32)"/>']
    # 星空：密的小星 + 一部分在闪
    dots = []
    for i in range(14 if small else 46):
        x, y = rnd.uniform(4, 136), rnd.uniform(4, hz - 14)
        r = rnd.uniform(.35, .95) * (1.6 if small else 1)
        if i % 3 == 0:
            d = f"{rnd.uniform(1.6, 3.4):.1f}s"
            dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}">{_a("opacity", ".2;1;.2", d, f"{rnd.uniform(0, 2):.1f}s")}</circle>')
        else:
            dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}" opacity="{rnd.uniform(.35, .8):.2f}"/>')
    out.append(f'<g fill="#FFE8F2">{"".join(dots)}</g>')
    # 闪烁的四角星
    for x, y, sz, col, d, b in ((20, 22, 3.2, "#FFF4FA", "2.6s", "0s"), (128, 70, 2.6, "#FFE4F0", "2s", ".8s"),
                                (62, 10, 2.2, "#FFFFFF", "3.2s", "1.4s"), (122, 18, 2.8, "#F4E4FF", "2.3s", ".4s")):
        sz *= 1.5 if small else 1
        out.append(f'<g transform="translate({x} {y})"><g><use href="#sp" transform="scale({sz:.1f} {sz * 1.6:.1f})" fill="{col}"/><use href="#sp" transform="scale({sz * 1.6:.1f} {sz:.1f})" fill="{col}" opacity=".6"/>'
                   f'<animateTransform attributeName="transform" type="scale" values=".3;1.2;.3" dur="{d}" begin="{b}" repeatCount="indefinite"/></g></g>')
    if not small:                                  # 星座（小图标里太细，不要）
        out.append('<g stroke="#FFD0E0" stroke-width=".6" opacity=".7" fill="#FFF"><polyline points="12,22 30,13 50,19 70,9 86,15" fill="none" stroke-dasharray="1.6 1.8"/>'
                   '<circle cx="12" cy="22" r="1.2"/><circle cx="30" cy="13" r="1"/><circle cx="50" cy="19" r="1.3"/><circle cx="70" cy="9" r=".9"/><circle cx="86" cy="15" r="1.1"/></g>')
    # 极光：两条丝带 + 垂下来的光幕
    out.append(f'<g>{_a("opacity", ".55;1;.55", "6s")}<animateTransform attributeName="transform" type="translate" values="-5,0;5,-2;-5,0" dur="9s" repeatCount="indefinite"/>'
               f'<path d="M-10 70 Q24 50 62 62 T150 50 L150 60 Q110 74 66 70 T-10 82 Z" fill="url(#n13Aur)"/>'
               f'<path d="M-10 56 Q40 40 84 50 T150 40 L150 46 Q100 58 60 54 T-10 62 Z" fill="url(#n13Aur)" opacity=".55"/>'
               + "".join(f'<rect x="{x}" y="{y}" width="{w}" height="26" fill="url(#n13Curtain)" opacity=".5">{_a("opacity", f"{o1};{o2};{o1}", d)}</rect>'
                         for x, y, w, o1, o2, d in ((70, 50, 5, ".1", ".6", "3.4s"), (84, 46, 4, ".5", ".1", "4.2s"), (112, 42, 6, ".15", ".55", "3.8s"), (128, 40, 4, ".5", ".1", "2.9s")))
               + "</g>")
    # 流星
    for x, y, ang, d, at in ((70, 6, 26, "6s", ".35"), (22, 30, 32, "8.4s", ".6")) if not small else ((60, 8, 28, "6s", ".4"),):
        out.append(f'<g transform="translate({x} {y}) rotate({ang})"><g opacity="0"><line x1="{-30 * (1.1 if small else 1):.0f}" y1="0" x2="0" y2="0" stroke="url(#n13Met)" stroke-width="{1.2 * k:.1f}" stroke-linecap="round"/><circle r="{.9 * k:.1f}" fill="#FFF"/>'
                   f'<animateTransform attributeName="transform" type="translate" values="0,0;0,0;70,0;70,0" keyTimes="0;{at};.6;1" dur="{d}" repeatCount="indefinite"/>'
                   f'<animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;{at};{float(at)+0.12:.2f};{min(float(at)+0.35,0.95):.2f};1" dur="{d}" repeatCount="indefinite"/></g></g>')
    # 月晕
    mx, my = (54, 70) if small else (46, 66)
    out.append(f'<circle cx="{mx}" cy="{my}" r="62" fill="url(#n13Glow)">{_a("r", "52;68;52", "5s")}{_a("opacity", ".7;1;.7" if sleep else ".3;.45;.3", "5s")}</circle>')
    out.append(f'<circle cx="{mx}" cy="{my}" r="56" fill="none" stroke="#FFD6E6" stroke-width="{.7 * k:.1f}" opacity=".4">{_a("r", "52;62;52", "5s")}{_a("opacity", ".5;.15;.5", "5s")}</circle>')
    # 轨道和走着的珍珠
    out.append(f'<g transform="translate(72 64) rotate(-21)"><ellipse rx="60" ry="18" fill="none" stroke="#FFD0E0" stroke-width="{1.1 * k:.1f}" stroke-dasharray="{.6 * k:.1f} {5.5 * k:.1f}" stroke-linecap="round" opacity=".85">{_a("stroke-dashoffset", "0;-26", "3.5s")}</ellipse>'
               f'<g><circle r="{4 * k:.1f}" fill="#FFC8DE" opacity=".45" filter="url(#soft)"/><circle r="{2.4 * k:.1f}" fill="url(#pearl)"/>'
               '<animateMotion path="M 60 0 A 60 18 0 1 1 -60 0 A 60 18 0 1 1 60 0" dur="14s" repeatCount="indefinite"/></g></g>')
    # 远处的外滩（只在大图标里）
    if not small:
        b = hz
        city = (f'M56 {b} L56 {b-3} L62 {b-3} L62 {b-5} L67 {b-5} L67 {b-3.5} L73 {b-3.5} L73 {b-7} L77 {b-7} L77 {b-5} L84 {b-5} '
                f'L84 {b-11} L86 {b-11} L86 {b-13} L88 {b-13} L88 {b-11} L90 {b-11} L90 {b-4} L100 {b-4} L100 {b-6.5} L106 {b-6.5} L106 {b-4.5} '
                f'L117 {b-4.5} L117 {b-8} L121 {b-8} L121 {b-14} L123 {b-14} L123 {b-17} L124 {b-21} L125 {b-17} L125 {b-14} L127 {b-14} L127 {b-8} '
                f'L131 {b-8} L131 {b-5} L135 {b-5} L135 {b-7.5} L140 {b-7.5} L140 {b} Z')
        tower = (f'<line x1="110" y1="{b}" x2="110" y2="{b-26}" stroke="#2C1430" stroke-width="1.3"/>'
                 f'<circle cx="110" cy="{b-9}" r="3.2" fill="#2C1430"/><circle cx="110" cy="{b-18}" r="2" fill="#2C1430"/>'
                 f'<circle cx="110" cy="{b-26.5}" r=".9" fill="#FF9AC6">{_a("opacity", "1;.2;1", "1.6s")}</circle>'
                 f'<circle cx="110" cy="{b-9}" r="3.2" fill="none" stroke="#FFB0D0" stroke-width=".5" opacity=".7"/><circle cx="110" cy="{b-18}" r="2" fill="none" stroke="#FFB0D0" stroke-width=".45" opacity=".7"/>')
        lights = "".join(f'<rect x="{x}" y="{y}" width=".9" height=".9" fill="#FFD9A8">{_a("opacity", f"{o};1;{o}", d, bg)}</rect>'
                         for x, y, o, d, bg in ((66, b-4.6, ".3", "3s", "0s"), (78, b-6.6, ".5", "2.4s", ".6s"), (90, b-9, ".2", "3.6s", "1s"),
                                                (106, b-5.8, ".4", "2.8s", ".3s"), (120, b-8, ".3", "3.2s", "1.4s"), (130, b-4.6, ".5", "2.2s", ".9s"), (84, b-3.6, ".3", "4s", "2s")))
        out.append(f'<g opacity=".92"><path d="{city}" fill="#2C1430"/><path d="{city}" fill="none" stroke="#FFB0D0" stroke-width=".4" opacity=".45"/>{tower}{lights}</g>')
    # 海
    out.append(f'<rect y="{hz}" width="140" height="{140 - hz}" fill="url(#n13Sea)"/>')
    out.append(f'<rect y="{hz - .6}" width="140" height="{1.4 * k:.1f}" fill="#FFC6DA" opacity=".7"/>')
    # 月光倒影：一列碎光
    rows = ((hz + 5, 30, 26), (hz + 11, 34, 18), (hz + 18, 28, 14), (hz + 26, 36, 10)) if not small else ((hz + 7, 34, 30), (hz + 17, 38, 20), (hz + 27, 32, 12))
    for i, (y, cx, w) in enumerate(rows):
        out.append(f'<line x1="{cx - w / 2}" y1="{y}" x2="{cx + w / 2}" y2="{y}" stroke="#FFE6EF" stroke-width="{1.4 * k:.1f}" stroke-linecap="round">'
                   f'{_a("opacity", ".25;.9;.25" if i % 2 else ".9;.25;.9", f"{2.6 + i * .5:.1f}s")}<animateTransform attributeName="transform" type="translate" values="-2,0;2,0;-2,0" dur="{3.4 + i * .6:.1f}s" repeatCount="indefinite"/></line>')
    # 晨星的倒影
    out.append(f'<ellipse cx="{sx}" cy="{hz + 12}" rx="{5 * (1.3 if small else 1):.1f}" ry="14" fill="url(#n13Refl)" filter="url(#soft)" opacity=".5">{_a("opacity", ".25;.6;.25", "5s")}</ellipse>')
    for y, w in ((hz + 8, 12), (hz + 16, 8)):
        out.append(f'<line x1="{sx - w / 2}" y1="{y}" x2="{sx + w / 2}" y2="{y}" stroke="#FFF" stroke-width="{1.1 * k:.1f}" stroke-linecap="round">{_a("opacity", ".2;.8;.2", "5s")}</line>')
    # 低低的夜雾（粉边）
    out.append(f'<g><path d="M-10 {hz + 2} Q12 {hz - 7} 30 {hz - 3} Q48 {hz - 10} 66 {hz - 2} L66 {hz + 2} Z" fill="url(#n13Mist)"/>'
               f'<path d="M80 {hz + 2} Q98 {hz - 6} 114 {hz - 2} Q130 {hz - 8} 152 {hz - 1} L152 {hz + 2} Z" fill="url(#n13Mist)" opacity=".8"/>'
               '<animateTransform attributeName="transform" type="translate" values="-6,0;6,0;-6,0" dur="12s" repeatCount="indefinite"/></g>')
    # 往上飘的光点
    for x, d, b, r in ((24, "7s", "0s", 1.0), (66, "9s", "2.5s", .8), (118, "8s", "1.2s", .9), (90, "10s", "4s", .7)) if not small else ((26, "7s", "0s", 1.0), (122, "8s", "2s", .9)):
        out.append(f'<circle cx="{x}" cy="{hz}" r="{r * k:.1f}" fill="#FFD6E8" filter="url(#soft)" opacity="0">'
                   f'<animate attributeName="cy" values="{hz};{hz - 40}" dur="{d}" begin="{b}" repeatCount="indefinite"/>{_a("opacity", "0;.9;0", d, b)}</circle>')
    # 月亮
    if small:
        out.append(moon("url(#moonNight)", rim=False, float_dur="5s", opacity=dim))
    else:
        out.append(f'<g opacity="{dim}"><use href="#cres" fill="url(#moonNight)" filter="url(#moonDrop)"/>'
                   '<g mask="url(#moonMask)" fill="#8A4A6A"><circle cx="36" cy="50" r="4.2" opacity=".2"/><circle cx="34" cy="74" r="3.6" opacity=".18"/><circle cx="46" cy="88" r="2.8" opacity=".16"/><circle cx="40" cy="62" r="2" opacity=".16"/><circle cx="28" cy="60" r="1.6" opacity=".14"/></g>'
                   '<path d="M56 17 A49 49 0 0 0 10 83" fill="none" stroke="#FFF" stroke-width="1.6" stroke-linecap="round"/>'
                   f'<path d="M56 17 A49 49 0 0 0 10 83" fill="none" stroke="#FFD6E8" stroke-width="4" stroke-linecap="round" opacity=".3" filter="url(#soft)">{_a("opacity", ".15;.5;.15", "5s")}</path>'
                   '<animateTransform attributeName="transform" type="translate" values="0,-3;0,3;0,-3" dur="5s" repeatCount="indefinite"/></g>')
    if not sleep:
        # 守夜的星：夜里正是它最亮的时候。和白天是同一颗棱镜星（同样的切面），夜色里换成珍珠白-粉-淡紫，
        # 个头是四个时段里最大的（破晓的 1.25 倍）；长长的十字光芒、慢慢转的光冠、两圈涟漪、光芒尖上一闪一闪。
        # 光晕不能太白太浓，不然星的形状被糊成一团亮斑（V13 第一版就是这样）。
        ps = 1.26 if small else 1.25                       # 棱镜星的大小（破晓大图标是 1，小图标 1.32）
        rx_, ry_ = (64, 52) if small else (66, 54)          # 十字光芒的长短
        tips = "".join(f'<g transform="translate({x} {y})"><g><use href="#sp" transform="scale({2.8 * (1.6 if small else 1):.1f})" fill="#FFF"/>'
                       f'<animateTransform attributeName="transform" type="scale" values="0;1.2;0;0" keyTimes="0;.15;.3;1" dur="5s" begin="{b}" repeatCount="indefinite"/></g></g>'
                       for x, y, b in ((-rx_ + 8, 0, "0s"), (0, -ry_ + 8, "1.2s"), (rx_ - 8, 0, "2.5s"), (0, ry_ - 8, "3.7s")))
        out.append(f'<!--hero--><g transform="translate({sx} {sy})">'
                   f'<circle r="54" fill="url(#n13Bloom)">{_a("r", "42;60;42", "5s")}{_a("opacity", ".7;1;.7", "5s")}</circle>'
                   f'<circle r="14" fill="none" stroke="#FFE0EE" stroke-width="{1.4 * k:.1f}">{_a("r", "12;62", "5s")}{_a("opacity", ".85;0", "5s")}</circle>'
                   f'<circle r="14" fill="none" stroke="#E8D4FF" stroke-width="{1.1 * k:.1f}">{_a("r", "12;62", "5s", "2.5s")}{_a("opacity", ".65;0", "5s", "2.5s")}</circle>'
                   f'<g><use href="#sp" transform="scale({rx_} {2.2 * (1.5 if small else 1):.1f})" fill="#FFF"/><use href="#sp" transform="scale({2.2 * (1.5 if small else 1):.1f} {ry_})" fill="#FFF"/>'
                   f'{_a("opacity", ".4;1;.4", "5s")}</g>'
                   '<g opacity=".42"><use href="#sp" transform="scale(46)" fill="#FFD6EC"/><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="28.8s" repeatCount="indefinite"/></g>'
                   '<g opacity=".55"><use href="#sp" transform="rotate(22.5) scale(30)" fill="#EBD8FF"/><animateTransform attributeName="transform" type="rotate" from="360" to="0" dur="16s" repeatCount="indefinite"/></g>'
                   f'<g filter="url(#starDrop)"><use href="#n13Prism" transform="scale({ps})"/>'
                   f'<circle r="5" fill="#FFF" filter="url(#soft)">{_a("r", "3.6;6.6;3.6", "5s")}</circle>'
                   '<animateTransform attributeName="transform" type="scale" values=".9;1.14;.9" dur="5s" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" repeatCount="indefinite"/></g>'
                   f'{tips}</g><!--/hero-->')
        return "\n".join(out)
    # 她睡着了：守夜那颗打盹的星——光晕 + 慢呼吸 + 一串 z
    zs = 1.6 if small else 1.0
    out.append(f'<!--hero--><g transform="translate({sx} {sy})">'
               f'<circle r="26" fill="url(#n13Glow)">{_a("r", "18;30;18", "5s")}</circle>'
               f'<circle r="8" fill="none" stroke="#FFD6E8" stroke-width="{.8 * k:.1f}">{_a("r", "8;34", "5s")}{_a("opacity", ".7;0", "5s")}</circle>'
               f'<g opacity=".5"><use href="#sp" transform="scale({30 if not small else 40} {1.1 * k:.1f})" fill="#FFE6F0"/><use href="#sp" transform="scale({1.1 * k:.1f} {24 if not small else 32})" fill="#FFE6F0"/>{_a("opacity", ".25;.7;.25", "5s")}</g>'
               f'<g filter="url(#starDrop)"><use href="#sp" transform="rotate(45) scale({13 * (1.15 if small else 1):.1f} {20 * (1.15 if small else 1):.1f})" fill="#FFE0EA"/><use href="#sp" transform="rotate(45) scale(5.2 8)" fill="#FFF"/>'
               f'<circle r="2.6" fill="#FFF" filter="url(#soft)">{_a("r", "2;3.6;2", "5s")}</circle>'
               '<animateTransform attributeName="transform" type="scale" values=".82;1.18;.82" dur="5s" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" repeatCount="indefinite"/></g>'
               f'<g fill="none" stroke="#FFC8DA" stroke-width="{1.1 * k:.1f}" stroke-linecap="round" stroke-linejoin="round">'
               + "".join(f'<path d="M{x} {y} h{w} l-{w} {w * 1.1:.1f} h{w}" opacity="0">{_a("opacity", "0;1;0", "3s", b)}'
                         f'<animateTransform attributeName="transform" type="translate" values="0,0;{4 * zs:.0f},-{9 * zs:.0f}" dur="3s" begin="{b}" repeatCount="indefinite"/></path>'
                         for x, y, w, b in ((12 * zs, -16 * zs, 4 * zs, "0s"), (19 * zs, -24 * zs, 5 * zs, "1s"), (27 * zs, -33 * zs, 6 * zs, "2s")))
               + "</g></g><!--/hero-->")
    return "\n".join(out)


def build_night(full: str, sleep: bool = False) -> str:
    """把 V11 夜景换成 V13 重画的守夜；sleep=True 是她睡着时那一版（星在打盹）。"""
    full = full.replace('<use href="#sNight"/>', '<use href="#sNight13"/>')
    grads = NIGHT_DEFS.removeprefix("<defs>").removesuffix("</defs>")
    return full.replace("</defs>", f'{grads}\n<g id="sNight13">\n{night_scene(small=False, sleep=sleep)}\n</g>\n</defs>', 1)


def build_mini(period: str, full_svg: str) -> str:
    """小图标：用这个时段完整图标的颜色和零件（渐变、棱镜星、玻璃边），重新排一幅主角更大的画。"""
    defs = full_svg[full_svg.index("<defs>"):full_svg.index("</defs>") + len("</defs>")]
    if period.startswith("night") and "n13Sky" not in defs:
        defs = defs.replace("</defs>", NIGHT_DEFS.removeprefix("<defs>").removesuffix("</defs>") + "</defs>")
    rim = "#FFD0E0" if period.startswith("night") else "#FFF"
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
        if period == "night":
            sleepy = build_night(full, sleep=True)
            files["icon-night-sleep.svg"] = sleepy
            files["icon-night-sleep-small.svg"] = build_mini("night-sleep", sleepy)
            full = build_night(full)
        files[f"icon-{period}.svg"] = full
        files[f"icon-{period}-think.svg"] = add_think(full, period)
        if period == "day":
            files["icon-day-rise.svg"] = add_rise(full)
        files[f"icon-{period}-small.svg"] = build_mini(period, full)
    for name in [n for n in files if not n.endswith("-small.svg")]:
        files[name.replace(".svg", "-bare.svg")] = bare(files[name])
    # 破晓开场的无框版没有天可以亮起来：整幅画先从背景里慢慢浮出来，晨星再从云后升起
    rise, grp = files["icon-day-rise-bare.svg"], '<g id="eDawn"><g mask="url(#bare)">'
    assert rise.count(grp) == 1
    files["icon-day-rise-bare.svg"] = rise.replace(
        grp, grp + f'<animate attributeName="opacity" values="0;1" dur="1.4s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines="{EASE}"/>')
    text = SRC.read_text(encoding="utf-8")
    for name, gid, grads in (("xi-day.svg", "xiDawn", DAY), ("xi-night.svg", "xiNight", NIGHT)):
        if f'id="{gid}"' in text:
            files[name] = build_mascot(gid, grads)
    files = {name: prune(ease_loops(svg)) for name, svg in files.items()}
    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
        for name, svg in files.items():
            (out / name).write_text(svg, encoding="utf-8")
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

    for out in OUTS:                               # 她睡着时托盘用的那张
        render(files["icon-night-sleep-small.svg"], 64).save(out / "icon-night-sleep-small-64.png", optimize=True)
    for sub in ("png", "ico"):
        (KIT_ICONS / sub).mkdir(parents=True, exist_ok=True)
    for size in (1024, 512, 256, 128, 64):         # 她睡着时那一版，给别的项目也备好位图
        render(files["icon-night-sleep.svg"], size).save(KIT_ICONS / "png" / f"icon-night-sleep-{size}.png", optimize=True)
    for size in (48, 32, 24, 16):
        render(files["icon-night-sleep-small.svg"], size).save(KIT_ICONS / "png" / f"icon-night-sleep-small-{size}.png", optimize=True)
    for period in PERIODS:
        name = f"icon-{period}"
        full, small = files[name + ".svg"], files[name + "-small.svg"]
        sizes = {s: render(small if s <= 32 else full, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)}
        for out in OUTS:
            sizes[256].save(out / f"{name}-256.png", optimize=True)
            render(small, 64).save(out / f"{name}-small-64.png", optimize=True)
            sizes[256].save(out / f"{name}.ico", sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])
        for size in (1024, 512, 256, 128, 64):
            render(full, size).save(KIT_ICONS / "png" / f"{name}-{size}.png", optimize=True)
        for size in (48, 32, 24, 16):
            render(small, size).save(KIT_ICONS / "png" / f"{name}-small-{size}.png", optimize=True)
        sizes[256].save(KIT_ICONS / "ico" / f"{name}.ico", sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])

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

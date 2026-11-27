"""把用户的 ALAXEE V11 图标（alaxee-v11/1-icons-wordmark.svg）换成她房间的粉色，动效一点不动。

- 白天（晨粉 A）= V11「破晓 · 初光（主版）」：强呼吸主星 ±21%、光晕 ±35%、双涟漪、十字光芒同频、
  双轨道公转、两层云视差、流星、星点闪烁 —— 只改天空 / 海面 / 月亮 / 云的颜色，冷紫换成樱粉蜜桃。
- 晚上（暮粉 B）= V11「深夜 · 守夜」：月晕双环呼吸、星座连线、极光三层、双流星、沉睡晨星 + zZ ——
  冷蓝夜空换成暖梅子色，极光换成粉金。
- 小曦：沿用 V11 的表情（白天伸懒腰、晚上睡帽），颜色本来就是暖的，不改。

动画全是 SVG 自带的 <animate>（SMIL），<img> 里也会动；系统“减少动态效果”时由界面自己换静态图。

用法：python design/ui/build_icons.py   → 写到 yuandai/webui/icons/
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "alaxee-v11" / "1-icons-wordmark.svg"
OUTS = [HERE.parent.parent / "yuandai" / "webui" / "icons"]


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


def main() -> None:
    files = {
        "icon-day.svg": build("sDawn", "eDawn", DAY, DAY_SCENE, None),
        "icon-night.svg": build("sNight", "eNight", NIGHT, NIGHT_SCENE, None),
    }
    text = SRC.read_text(encoding="utf-8")
    for name, gid, grads in (("xi-day.svg", "xiDawn", DAY), ("xi-night.svg", "xiNight", NIGHT)):
        if f'id="{gid}"' in text:
            files[name] = build_mascot(gid, grads)
    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
        for name, svg in files.items():
            (out / name).write_text(svg, encoding="utf-8")
    print("写好：", ", ".join(files), "→", ", ".join(str(o) for o in OUTS))
    write_bitmaps(files)


def write_bitmaps(files: dict) -> None:
    """桌面快捷方式、任务栏、托盘要位图：把图标静止的样子画成 PNG 和多尺寸 .ico（需要 resvg-py、Pillow）。"""
    import io

    import resvg_py
    from PIL import Image

    for out in OUTS:
        for name in ("icon-day", "icon-night"):
            png = bytes(resvg_py.svg_to_bytes(svg_string=files[name + ".svg"], width=256, height=256))
            img = Image.open(io.BytesIO(png)).convert("RGBA")
            img.save(out / f"{name}-256.png", optimize=True)
            img.save(out / f"{name}.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48),
                                                 (64, 64), (128, 128), (256, 256)])
    print("位图：icon-day/night-256.png、.ico")


if __name__ == "__main__":
    main()

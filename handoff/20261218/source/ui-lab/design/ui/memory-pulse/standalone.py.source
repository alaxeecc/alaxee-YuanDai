"""Inline the repository's room, type, kit, THREE, and the fictional study only."""
import base64
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def read(path):
    return path.read_text(encoding='utf-8')


def inline(path):
    mime = {'.svg': 'image/svg+xml', '.jpg': 'image/jpeg', '.woff2': 'font/woff2'}[path.suffix]
    return f'data:{mime};base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def style(tag):
    src = HERE / tag[1]
    css = re.sub(r'''url\(["']([\w./-]+\.(?:woff2|jpg))["']\)''',
                 lambda m: 'url("' + inline(src.parent / m[1]) + '")', read(src))
    return f'<style>{css}</style>'


def script(tag):
    js = read(HERE / tag[1])
    assert '</script' not in js.lower()
    return f'<script>{js}</script>'


def build():
    page = read(HERE / 'index.html')
    page = re.sub(r'<script src="([\w./-]+)"></script>', script, page)
    page = re.sub(r'<link rel="stylesheet" href="([\w./-]+)">', style, page)
    icon = '../../../yuandai/webui/icons/icon-night-bare.svg'
    page = page.replace(icon, inline(HERE / icon))
    notice = read(HERE / '../../alaxee-kit/fonts/OFL-NotoSerifSC.txt') + '\n' + read(ROOT / 'yuandai/webui/vendor/three.LICENSE')
    return page.replace('</head>', f'<!--\n{notice}\n-->\n</head>')


if __name__ == '__main__':
    out = ROOT / 'tmp_star_sea' / 'Yuandai-Pulse.html'
    out.parent.mkdir(exist_ok=True)
    out.write_text(build(), encoding='utf-8')
    print(out.name, out.stat().st_size, 'bytes')

"""Inline the static illustrated story reel. No network, photo models or source portraits."""
from pathlib import Path
import base64
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def read(p):
    return p.read_text(encoding='utf8')


def uri(p):
    mime = {'.svg':'image/svg+xml', '.webp':'image/webp', '.woff2':'font/woff2', '.png':'image/png'}[p.suffix]
    return 'data:' + mime + ';base64,' + base64.b64encode(p.read_bytes()).decode()


def style(tag):
    path = HERE / tag[1]
    css = re.sub(r'url\("([\w-]+\.woff2)"\)', lambda m: 'url("' + uri(path.parent / m[1]) + '")', read(path))
    return '<style>' + css + '</style>'


def script(tag):
    js = read(HERE / tag[1])
    if tag[1] == 'reader.js':
        for src in ('../../../yuandai/webui/icons/icon-day-bare.svg', 'cloud.webp', 'touch.webp', 'grain.png'):
            js = js.replace("'" + src + "'", "'" + uri(HERE / src) + "'")
    assert '</script' not in js.lower()
    return '<script>' + js + '</script>'


def build():
    page = read(HERE / 'index.html')
    page = re.sub(r'<link rel="stylesheet" href="([\w./-]+)">', style, page)
    page = re.sub(r'<script src="([\w./-]+)"></script>', script, page)
    notice = read(HERE / '../../alaxee-kit/fonts/OFL-NotoSerifSC.txt')
    return page.replace('</head>', f'<!--\n{notice}\n-->\n</head>')


if __name__ == '__main__':
    out = ROOT / 'tmp_star_sea' / 'Yuandai-Rain-Storyboard.html'
    out.parent.mkdir(exist_ok=True)
    out.write_text(build(),encoding='utf8')
    print(out.name, out.stat().st_size, 'bytes')

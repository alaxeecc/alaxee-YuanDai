"""Produce one local HTML preview with the kit, example records and font notice."""
import base64
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def text(path):
    return path.read_text(encoding='utf-8')


def data(path, mime):
    return f'data:{mime};base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def css(match):
    src = HERE / match[1]
    style = re.sub(r'url\("([\w-]+\.woff2)"\)',
                   lambda m: 'url("' + data(src.parent / m[1], 'font/woff2') + '")', text(src))
    return f'<style>{style}</style>'


def build():
    page = text(HERE / 'index.html')
    icon = '../../../yuandai/webui/icons/icon-night-bare.svg'
    page = page.replace(icon, data(HERE / icon, 'image/svg+xml'))
    page = re.sub(r'<link rel="stylesheet" href="([^"]+)">', css, page)
    page = re.sub(r'<script src="([\w-]+\.js)"></script>',
                  lambda m: '<script>' + text(HERE / m[1]) + '</script>', page)
    notice = text(HERE / '../../alaxee-kit/fonts/OFL-NotoSerifSC.txt')
    return page.replace('</head>', f'<!--\n{notice}\n-->\n</head>')


if __name__ == '__main__':
    output = ROOT / 'tmp_star_sea' / 'Yuandai-Imprint.html'
    output.parent.mkdir(exist_ok=True)
    output.write_text(build(), encoding='utf-8')
    print(output.name, output.stat().st_size, 'bytes')

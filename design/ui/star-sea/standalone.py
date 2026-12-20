"""生成可直接离线打开的样片。只嵌入仓库中的固定依赖，不改正式应用。"""
import base64
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WEB = ROOT / 'yuandai' / 'webui'
KIT = ROOT / 'design' / 'alaxee-kit'


def text(path):
    return path.read_text(encoding='utf-8')


def data_uri(path, mime):
    return 'data:' + mime + ';base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def build():
    page = text(HERE / 'index.html')
    icon = data_uri(WEB / 'icons/icon-night-bare.svg', 'image/svg+xml')
    page = page.replace('../../../yuandai/webui/icons/icon-night-bare.svg', icon)
    for src in ('../../alaxee-kit/tokens/tokens.css', '../../alaxee-kit/fonts/fonts.css', 'lab.css'):
        path = HERE / src
        css = text(path)
        if src.endswith('fonts.css'):
            css = re.sub(r'url\("([\w-]+\.woff2)"\)',
                         lambda m: 'url("' + data_uri(path.parent / m[1], 'font/woff2') + '")', css)
        page = page.replace(f'<link rel="stylesheet" href="{src}">', f'<style>{css}</style>')
    for src in ('../../../yuandai/webui/vendor/three.min.js', 'vault-five.js', 'archipelago.js', 'whale.js', 'flight.js', 'voyage.js'):
        page = page.replace(f'<script src="{src}"></script>', f'<script>{text(HERE / src)}</script>')
    licenses = text(WEB / 'vendor/three.LICENSE') + '\n' + text(KIT / 'fonts/OFL-NotoSerifSC.txt')
    return page.replace('</head>', f'<!--\n{licenses}\n-->\n</head>')


if __name__ == '__main__':
    output = ROOT / 'tmp_star_sea' / 'Yuandai-Star-Sea-05.html'
    output.parent.mkdir(exist_ok=True)
    output.write_text(build(), encoding='utf-8')
    print(output.name, output.stat().st_size, 'bytes')

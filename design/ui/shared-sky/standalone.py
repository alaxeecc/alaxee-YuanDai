"""Build the standalone local lighting proof without changing the original studies."""
import re
import base64
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def text(path):
    return path.read_text(encoding='utf8')


def uri(path, mime):
    return 'data:' + mime + ';base64,' + base64.b64encode(path.read_bytes()).decode()


def css(tag):
    path = HERE / tag[1]
    source = re.sub(r'url\("([\w-]+\.woff2)"\)',
                    lambda m: 'url("' + uri(path.parent / m[1], 'font/woff2') + '")', text(path))
    return f'<style>{source}</style>'


def script(tag):
    source = text(HERE / tag[1])
    assert '</script' not in source.lower()
    return f'<script>{source}</script>'


def build(include_room=True):
    page = text(HERE / 'index.html')
    if not include_room:
        for name in ('plates.js', 'temporary-room.js'):
            page = page.replace(f'<script src="{name}"></script>', '')
    page = re.sub(r'<script src="([\w./-]+)"></script>', script, page)
    page = re.sub(r'<link rel="stylesheet" href="([\w./-]+)">', css, page)
    page = re.sub(r'\.\./\.\./\.\./yuandai/webui/icons/icon-\w+-bare.svg',
                  lambda m: uri(HERE / m[0], 'image/svg+xml'), page)
    notices = text(HERE / '../../alaxee-kit/fonts/OFL-NotoSerifSC.txt') + '\n' + text(ROOT / 'yuandai/webui/vendor/three.LICENSE')
    return page.replace('</head>', f'<!--\n{notices}\n-->\n</head>')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--without-room', action='store_true', help='Omit both the temporary room shader and its images')
    args = parser.parse_args()
    out = (ROOT / '.pytest_cache' / 'solar-standalone-no-room.html' if args.without_room
           else ROOT / 'tmp_star_sea' / 'Yuandai-Shared-Sky.html')
    out.parent.mkdir(exist_ok=True)
    out.write_text(build(not args.without_room), encoding='utf-8')
    print(out.name, out.stat().st_size, 'bytes')

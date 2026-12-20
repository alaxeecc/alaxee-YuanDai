"""Make a standalone proofing page and plain 8:3 prompt from the same source."""
import base64
from pathlib import Path
import re
import sys
from html import unescape

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[2] / 'tmp_star_sea'


def read(path):
    return path.read_text(encoding='utf-8')


def uri(path, mime):
    return 'data:' + mime + ';base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def style(match):
    path = HERE / match[1]
    css = re.sub(r'url\("([\w-]+\.woff2)"\)',
                 lambda m: 'url("' + uri(path.parent / m[1], 'font/woff2') + '")', read(path))
    return '<style>' + css + '</style>'


def build():
    html = read(HERE / 'index.html')
    paragraphs = html.split('<div id="prompt">', 1)[1].split('</div>', 1)[0]
    prompt = re.findall(r'<p[^>]*>([^<]+)</p>', paragraphs)
    assert len(prompt) == 6 and '8:3' in prompt[0]
    js = read(HERE / 'still.js')
    assert '</script' not in js.lower()
    html = re.sub(r'<link rel="stylesheet" href="([\w./-]+)">', style, html)
    html = html.replace('<script src="still.js"></script>', '<script>' + js + '</script>')
    # The save link uses the img's src after load. Don't duplicate the PNG.
    png = uri(HERE / 'reading-8x3.png', 'image/png')
    html = html.replace(' href="reading-8x3.png"', '').replace('src="reading-8x3.png"', f'src="{png}"')
    license_text = read(HERE / '../../alaxee-kit/fonts/OFL-NotoSerifSC.txt')
    html = html.replace('</head>', '<!--\n' + license_text + '\n-->\n</head>')
    return {'Yuandai-Rain-01.html': html, 'Reading-8x3.txt': unescape('\n\n'.join(prompt)) + '\n'}


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--check']):
        raise SystemExit('Usage: build.py [--check]')
    for name, content in build().items():
        path = OUT / name
        if sys.argv[1:]:
            assert read(path) == content, f'Out of date: {name}'
            print(name, 'matches the source.')
        else:
            OUT.mkdir(exist_ok=True)
            path.write_text(content, encoding='utf-8')
            print(name, path.stat().st_size, 'bytes')

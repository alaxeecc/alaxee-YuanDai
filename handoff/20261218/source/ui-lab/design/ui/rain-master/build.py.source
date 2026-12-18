"""Package the review as one offline HTML file. No model, photo or browser input."""
import base64
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUTPUT = ROOT / 'tmp_star_sea' / 'Yuandai-Rain-Master.html'


def read(path):
    return path.read_text(encoding='utf-8')


def poses():
    # The original storyboard is a closed IIFE. Keep its artwork intact and
    # snapshot just the existing pose + pen primitives, not its set or framing.
    art = read(HERE / '../rain-story/art.js')
    start = art.index('  let c,seed;')
    pens = art[start:art.index('  function river(')]
    drawings = art[art.index('  const hair='):art.index('  function chat(')]
    return ('// Derived from ../rain-story/art.js by build.py. No new character art.\n'
            'function storyboardPens(context) {\n' + pens + drawings + '''  c=context;
  function pose(i){seed=4421;figure(i);book(i);}
  return {pose,path,line,rect,oval,grad,glow,halo,clip,txt,star,top,rail,glass,input};
}
''')


def uri(path):
    mime = {'.woff2': 'font/woff2', '.webp': 'image/webp', '.png': 'image/png', '.svg': 'image/svg+xml'}
    return 'data:' + mime[path.suffix] + ';base64,' + base64.b64encode(path.read_bytes()).decode()


def style(match):
    path = HERE / match[1]
    text = re.sub(r'url\("([\w-]+\.woff2)"\)', lambda m: 'url("' + uri(path.parent / m[1]) + '")', read(path))
    return '<style>' + text + '</style>'


def script(match):
    js = read(HERE / match[1])
    if match[1] == 'review.js':
        for name in ('../../../yuandai/webui/icons/icon-day-bare.svg', '../rain-story/cloud.webp',
                     '../rain-story/touch.webp', '../rain-story/grain.png'):
            assert js.count("'" + name + "'") == 1
            js = js.replace("'" + name + "'", "'" + uri(HERE / name) + "'")
    assert '</script' not in js.lower()
    return '<script>' + js + '</script>'


def build():
    assert read(HERE / 'pose.js') == poses(), 'Story artwork changed; review the diff before refreshing pose.js.'
    html = re.sub(r'<link rel="stylesheet" href="([\w./-]+)">', style, read(HERE / 'index.html'))
    html = re.sub(r'<script src="([\w./-]+)"></script>', script, html)
    license_text = read(HERE / '../../alaxee-kit/fonts/OFL-NotoSerifSC.txt')
    return html.replace('</head>', '<!--\n' + license_text + '\n-->\n</head>')


if __name__ == '__main__':
    if sys.argv[1:] == ['--extract']:
        with (HERE / 'pose.js').open('x', encoding='utf-8') as out:
            out.write(poses())
    elif sys.argv[1:] == ['--check']:
        assert read(OUTPUT) == build(), 'Standalone review is out of date'
        print('Offline review matches the design source.')
    elif len(sys.argv) == 1:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(build(), encoding='utf-8')
        print(OUTPUT.name, OUTPUT.stat().st_size, 'bytes')
    else:
        raise SystemExit('Usage: build.py [--check | --extract]')

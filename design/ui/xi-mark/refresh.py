"""Refresh the offline specimen's embedded art. Run locally with Python + Pillow."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from PIL import Image

HERE = Path(__file__).resolve().parent
UI = HERE.parent
ICONS = UI.parents[1] / 'yuandai/webui/icons'
SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)


def old_signature():
    # Take only the historical wDawn drawing and its dependencies, not the artboard.
    source = ET.parse(UI / 'alaxee-v11/1-icons-wordmark.svg')
    defs = source.find(f'{{{SVG}}}defs')
    library = {node.get('id'): node for node in defs if node.get('id')}
    pending, used = ['wDawn'], set()
    while pending:
        name = pending.pop()
        if name not in used:
            used.add(name)
            raw = ET.tostring(library[name], encoding='unicode')
            pending.extend(re.findall(r'(?:href="|url\()#([\w-]+)', raw))
    nodes = ''.join(ET.tostring(node, encoding='unicode') for node in defs if node.get('id') in used)
    return f'<svg xmlns="{SVG}" viewBox="-6 -115 458 143"><defs>{nodes}</defs><use href="#wDawn"/></svg>'


def wall(name):
    # Empty strips only. At x=933 the archived night view already contains a button.
    with Image.open(UI / f'flow-v8-live/{name}.webp') as image:
        fp = BytesIO()
        image.crop((270, 0, 900, 104)).save(fp, 'PNG')
        return 'data:image/png;base64,' + b64encode(fp.getvalue()).decode('ascii')


def content():
    art = {stem: (HERE / f'{stem}.svg').read_text(encoding='utf-8').strip()
           for stem in ('mark', 'wordmark', 'micro')}
    art['archive'] = old_signature()
    art['desk'] = (UI / 'icon-yuanshan/svg/yuanshan-day.svg').read_text(encoding='utf-8')
    for period in ('night', 'day', 'morning', 'noon'):
        art[period] = (ICONS / f'icon-{period}-bare.svg').read_text(encoding='utf-8')
    for name, source in art.items():
        root = ET.fromstring(source)
        for tag in root.iter():
            if tag.tag.rsplit('}', 1)[-1] in ('script', 'foreignObject', 'image'):
                raise ValueError(f'Unexpected embedded content: {name}')
            for key, value in tag.items():
                if key.startswith('on') or (key.endswith('href') and not value.startswith('#')):
                    raise ValueError(f'Expected local drawing only: {name}')
        if re.search(r'@import|url\(\s*[^#]', source, flags=re.I):
            raise ValueError(f'Nonlocal style: {name}')
    art.update(darkWall=wall('home'), lightWall=wall('repair-room'))
    return json.dumps(art, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')


if __name__ == '__main__':
    page = HERE / 'index.html'
    source = page.read_text(encoding='utf-8')
    prefix, suffix = '<script type="application/json" id="art">', '</script>'
    if source.count(prefix) != 1:
        raise ValueError('Expected exactly one artwork block')
    before, _, body = source.partition(prefix)
    _, end, after = body.partition(suffix)
    if not end:
        raise ValueError('Unclosed artwork block')
    updated = before + prefix + content() + suffix + after
    if updated != source:
        page.write_text(updated, encoding='utf-8', newline='\n')
    print('Updated embedded artwork' if updated != source else 'Artwork in sync')

"""python design/ui/mockups/v8/build.py → 可直接下载、离线打开的 index.html。"""
import base64
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parents[2] / 'alaxee-kit'
WEB = HERE.parents[3] / 'yuandai/webui'
V7 = HERE.parent / 'v7'


def read(path):
    return path.read_text(encoding='utf-8')


def section(source, start, end):
    i = source.index(start)
    return source[i:source.index(end, i)]


def assets():
    rooms = {p.stem: 'data:image/jpeg;base64,' + base64.b64encode(p.read_bytes()).decode()
             for p in sorted((WEB / 'rooms').glob('living_*.jpg'))}
    icons = {p.name[5:-9]: read(p) for p in sorted((WEB / 'icons').glob('icon-*-bare.svg'))}
    return 'const art = ' + json.dumps(dict(rooms=rooms, icons=icons), indent=1) + ';'


def build():
    # 从冻结的 v7 复用四时、原版通话与星海；不要求用户另外下载它们。
    old, js = read(V7 / 'index.html'), read(V7 / 'proto.js')
    css = [read(KIT / 'tokens/tokens.css'), section(old, ':root {', '/* ---- 原样'),
           section(old, '/* ---- 记忆：', '/* ---- 开场'),
           '@media(max-width:760px){' + section(old, '  .sea-search { left: auto;', '  .proto { top: auto;') + '}',
           read(KIT / 'ui/light.css'), read(HERE / 'room.css')]
    simulation = section(js, 'const voice =', '/* ---------- 键盘')
    data = section(js, 'const TALK =', 'let replyAt')
    source = read(HERE / 'room.html').replace('<!-- sea -->', section(old, '<section class="sea"', '<div class="intro"'))
    source = source.replace('<!-- styles -->', '<style>\n' + '\n'.join(css) + '</style>')
    scripts = [read(WEB / 'vendor/three.min.js'), read(V7 / 'fish.js'), assets(), data,
               read(KIT / 'ui/light.js'), read(HERE / 'logo.js'), read(HERE / 'room.js'),
               simulation, 'init();']
    assert all('</script' not in s.lower() for s in scripts)
    return source.replace('<!-- scripts -->', '\n'.join('<script>\n' + s + '\n</script>' for s in scripts))


if __name__ == '__main__':
    (HERE / 'index.html').write_text(build(), encoding='utf-8', newline='\n')

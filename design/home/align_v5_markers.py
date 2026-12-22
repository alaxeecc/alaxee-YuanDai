"""为已知 v5 GLB 生成两个窗边标记与 v6 一致的副本；不改网格或原文件。"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from check_export import compare_markers, read_glb
import yaml

SOURCE_SHA256 = '872014e34fe4b71585ccf8b0b4011f1fdd1698cbbadb1d45b971e70267e6209e'
WORLD = Path(__file__).resolve().parents[2] / 'world/room.yaml'


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    source = args.source.read_bytes()
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        p.error('源文件不是已知的 v5 导出件；拒绝修改')
    if args.source.resolve() == args.output.resolve() or args.output.exists():
        p.error('输出必须是不存在的新文件')
    gltf = read_glb(args.source)
    world = yaml.safe_load(WORLD.read_text(encoding='utf-8'))
    for name, x, y in [('spot_window', 7.0, 4.65), ('spot_living_window', 7.0, 9.6)]:
        if world['spots'][name.removeprefix('spot_')]['pos'] != [x, y]:
            p.error('当前世界定义已变化；请重新核验')
        nodes = [node for node in gltf['nodes'] if node.get('name') == name]
        if len(nodes) != 1 or abs(nodes[0]['translation'][0] - 7.25) > 1e-5:
            p.error(f'{name} 源位置不符合预期')
        nodes[0]['translation'][0] = x
    errors = compare_markers(gltf, world)
    if errors:
        p.error('修改后仍不一致：' + '; '.join(errors))
    size, _ = struct.unpack_from('<I4s', source, 12)
    remainder = source[20 + size:]
    data = json.dumps(gltf, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    data += b' ' * (-len(data) % 4)
    result = struct.pack('<4sII', b'glTF', 2, 20 + len(data) + len(remainder)) + struct.pack('<I4s', len(data), b'JSON') + data + remainder
    with args.output.open('xb') as f:
        f.write(result)
    print('已生成未做 UE 验证的副本；SHA-256：', hashlib.sha256(result).hexdigest())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

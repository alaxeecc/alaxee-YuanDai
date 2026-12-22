"""只读检查 Blender 导出的房屋 GLB 与当前 world/room.yaml 的位置一致性。"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import struct
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def read_glb(path: Path) -> dict:
    with path.open('rb') as f:
        header = f.read(12)
        if len(header) != 12:
            raise ValueError('GLB 头不完整')
        magic, version, length = struct.unpack('<4sII', header)
        if magic != b'glTF' or version != 2 or length != path.stat().st_size:
            raise ValueError('不是完整的 glTF 2.0 二进制文件')
        chunk = f.read(8)
        if len(chunk) != 8:
            raise ValueError('缺少 JSON 块')
        size, kind = struct.unpack('<I4s', chunk)
        if kind != b'JSON' or size > length - 20 or size % 4:
            raise ValueError('JSON 块无效')
        data = f.read(size)
        if len(data) != size:
            raise ValueError('JSON 块不完整')
        gltf = json.loads(data)
        chunks = []
        while f.tell() < length:
            chunk_header = f.read(8)
            if len(chunk_header) != 8:
                raise ValueError('块头不完整')
            chunk_size, chunk_type = struct.unpack('<I4s', chunk_header)
            if chunk_size % 4 or chunk_size > length - f.tell():
                raise ValueError('块长度无效')
            chunks.append((chunk_type, chunk_size))
            f.seek(chunk_size, 1)
        buffers = gltf.get('buffers', [])
        if len(buffers) > 1 or any('uri' in b for b in buffers):
            raise ValueError('不支持外部缓冲区或多个缓冲区，未检查')
        bin_chunks = [size for kind, size in chunks if kind == b'BIN\x00']
        if buffers:
            byte_length = buffers[0]['byteLength']
            if not isinstance(byte_length, int) or byte_length < 0 or len(bin_chunks) != 1 or not byte_length <= bin_chunks[0] <= byte_length + 3:
                raise ValueError('BIN 数据块长度与声明不一致')
        elif bin_chunks:
            raise ValueError('BIN 数据块没有对应缓冲区')
        for view in gltf.get('bufferViews', []):
            offset, size = view.get('byteOffset', 0), view['byteLength']
            if view.get('buffer') != 0 or not isinstance(offset, int) or not isinstance(size, int) or offset < 0 or size < 0 or not buffers or offset + size > buffers[0]['byteLength']:
                raise ValueError('bufferView 超出缓冲区')
        return gltf


def load_camera_positions(path: Path) -> dict:
    """只解析源码中的字面量，不导入 bpy 或执行 Blender 脚本。"""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    matches = [node.value for node in tree.body if isinstance(node, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'CAMERAS' for t in node.targets)]
    if len(matches) != 1:
        raise ValueError('无法唯一读取 CAMERAS')
    return ast.literal_eval(matches[0])


def compare_cameras(gltf: dict, world: dict, cameras: dict, tolerance_m: float = 0.01) -> list[str]:
    """比较根镜头位置、目标方向及横向适配视野；不判断滚转或 UE 导入结果。"""
    if not math.isfinite(tolerance_m) or tolerance_m < 0:
        raise ValueError('容差必须是非负有限数')
    nodes = gltf.get('nodes', [])
    roots = set(gltf['scenes'][gltf.get('scene', 0)]['nodes'])
    errors = []
    for info in world['rooms'].values():
        name = info['camera']
        if name not in cameras or 'loc' not in cameras[name]:
            errors.append(f'{name}：Blender 源码中缺少位置')
            continue
        found = [(i, node) for i, node in enumerate(nodes) if node.get('name') == name]
        if len(found) != 1 or found[0][0] not in roots or 'matrix' in found[0][1]:
            errors.append(f'{name}：镜头节点不能安全比较位置')
            continue
        xyz = found[0][1].get('translation', [0, 0, 0])
        if len(xyz) != 3 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in xyz):
            errors.append(f'{name}：镜头坐标无效')
            continue
        actual = (xyz[0], -xyz[2], xyz[1])
        delta = math.dist(actual, cameras[name]['loc'])
        if delta > tolerance_m:
            errors.append(f'{name}：镜头位置与 Blender 源码相差 {delta:.2f} m')
        c = cameras[name]
        if 'look' not in c:
            errors.append(f'{name}：Blender 源码中缺少朝向目标')
            continue
        q = found[0][1].get('rotation', [0, 0, 0, 1])
        if len(q) != 4 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in q):
            errors.append(f'{name}：旋转四元数无效')
            continue
        norm = math.sqrt(sum(x * x for x in q))
        if abs(norm - 1) > 1e-4:
            errors.append(f'{name}：旋转四元数未归一化')
            continue
        x, y, z, w = (v / norm for v in q)
        # glTF 镜头沿局部 -Z 看，换回 Blender 的 x/y/z 坐标。
        direction = (-2 * (x*z + w*y), 1 - 2 * (x*x + y*y), -2 * (y*z - w*x))
        if len(c['loc']) != 3 or len(c['look']) != 3:
            errors.append(f'{name}：源码镜头坐标无效')
            continue
        target = tuple(b - a for a, b in zip(c['loc'], c['look']))
        length = math.sqrt(sum(v*v for v in target))
        if not math.isfinite(length) or length == 0:
            errors.append(f'{name}：源码镜头朝向目标无效')
            continue
        cosine = sum(a*b for a, b in zip(direction, target)) / length
        angle = math.degrees(math.acos(max(-1, min(1, cosine))))
        if angle > 0.1:
            errors.append(f'{name}：镜头朝向与 Blender 源码相差 {angle:.2f}°')
        index = found[0][1].get('camera')
        if not isinstance(index, int) or not 0 <= index < len(gltf.get('cameras', [])):
            errors.append(f'{name}：缺少有效镜头，无法比较视野')
            continue
        camera = gltf['cameras'][index]
        perspective = camera.get('perspective', {})
        aspect, yfov, lens = perspective.get('aspectRatio'), perspective.get('yfov'), c.get('lens')
        if camera.get('type') != 'perspective' or not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in (aspect, yfov, lens)) or aspect < 1:
            errors.append(f'{name}：视野信息缺失或不是可比较的横向透视镜头')
            continue
        # setup_camera 中宽 36 mm，默认 AUTO 横向适配；只适用于横屏。
        expected = 2 * math.atan(36 / (2 * lens * aspect))
        if abs(math.degrees(yfov - expected)) > 0.1:
            errors.append(f'{name}：垂直视野与 Blender 源码相差 {abs(math.degrees(yfov - expected)):.2f}°')
    return errors


def compare_markers(gltf: dict, world: dict, tolerance_m: float = 0.01) -> list[str]:
    """比较根节点：Blender 导出 Y-up 后，户型 (x,y,z) 对应 glTF (x,z,-y)。"""
    if not math.isfinite(tolerance_m) or tolerance_m < 0:
        raise ValueError('容差必须是非负有限数')
    nodes = gltf.get('nodes', [])
    root_ids = set(gltf['scenes'][gltf.get('scene', 0)]['nodes'])
    names: dict[str, list[tuple[int, dict]]] = {}
    for index, node in enumerate(nodes):
        names.setdefault(node.get('name', ''), []).append((index, node))
    errors = []

    def node_for(name: str) -> dict | None:
        found = names.get(name, [])
        if len(found) != 1:
            errors.append(f'{name}：应有一个节点，实际 {len(found)} 个')
            return None
        index, node = found[0]
        if index not in root_ids or 'matrix' in node:
            errors.append(f'{name}：不是直接使用 TRS 的场景根节点，未比较坐标')
            return None
        return node

    def check_position(name: str, pos: list, room: str, face: float | None = None) -> None:
        node = node_for(name)
        if node is None:
            return
        xyz = node.get('translation', [0, 0, 0])
        if len(xyz) != 3 or not all(isinstance(n, (int, float)) and math.isfinite(n) for n in xyz):
            errors.append(f'{name}：坐标无效')
            return
        actual = (xyz[0], -xyz[2])
        delta = math.dist(actual, pos)
        if delta > tolerance_m:
            errors.append(f'{name}：GLB ({actual[0]:.2f}, {actual[1]:.2f})，当前 ({pos[0]:.2f}, {pos[1]:.2f})，相差 {delta:.2f} m')
        if node.get('extras', {}).get('room') != room:
            errors.append(f'{name}：房间标记不匹配')
        if face is not None:
            q = node.get('rotation', [0, 0, 0, 1])
            if len(q) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in q):
                errors.append(f'{name}：旋转四元数无效')
                return
            norm = math.sqrt(sum(v*v for v in q))
            if abs(norm - 1) > 1e-4:
                errors.append(f'{name}：旋转四元数未归一化')
                return
            x, y, z, w = (v / norm for v in q)
            # 标记沿局部 +X 朝向；换算回户型坐标后比较北向方位角。
            east, north, up = 1 - 2*(y*y + z*z), -2*(x*z - w*y), 2*(x*y + w*z)
            actual_face = math.degrees(math.atan2(east, north)) % 360
            delta_face = abs((actual_face - face + 180) % 360 - 180)
            if abs(up) > 0.002 or delta_face > 0.1:
                errors.append(f'{name}：朝向与当前世界定义相差 {delta_face:.2f}° 或标记倾斜')

    for room, info in world['rooms'].items():
        check_position(f'screen_{room}', info['screen'], room)
        name = info['camera']
        node = node_for(name)
        if node is not None and ('camera' not in node or not isinstance(node['camera'], int) or not 0 <= node['camera'] < len(gltf.get('cameras', []))):
            errors.append(f'{name}：缺少有效镜头')
    for spot, info in world['spots'].items():
        if 'pos' in info:
            check_position(f'spot_{spot}', info['pos'], info['room'], info.get('face', 0))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('glb', type=Path)
    parser.add_argument('--world', type=Path, default=ROOT / 'world/room.yaml')
    args = parser.parse_args()
    try:
        gltf = read_glb(args.glb)
        world = yaml.safe_load(args.world.read_text(encoding='utf-8'))
        cameras = load_camera_positions(ROOT / 'design/home/blender/build_home.py')
        errors = compare_markers(gltf, world) + compare_cameras(gltf, world, cameras)
    except (OSError, ValueError, KeyError, TypeError, IndexError, SyntaxError, yaml.YAMLError) as exc:
        print(f'检查失败：{exc}')
        return 2
    print('SHA-256:', hashlib.sha256(args.glb.read_bytes()).hexdigest())
    print(f"节点 {len(gltf.get('nodes', []))}，网格 {len(gltf.get('meshes', []))}，镜头 {len(gltf.get('cameras', []))}")
    for error in errors:
        print('不一致：', error)
    print('一致' if not errors else f'发现 {len(errors)} 处不一致')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())

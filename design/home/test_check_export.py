"""无 Blender 或 UE 也可运行的导出检查器测试。"""
import importlib.util
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('check_export', Path(__file__).with_name('check_export.py'))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class CheckExportTest(unittest.TestCase):
    def setUp(self):
        self.world = {'rooms': {'a': {'screen': [1, 2], 'camera': 'cam'}},
                      'spots': {'window': {'pos': [3, 4], 'room': 'a', 'face': 90}, 'screen_front': {}}}
        self.gltf = {'scenes': [{'nodes': [0, 1, 2]}], 'cameras': [{}], 'nodes': [
            {'name': 'cam', 'camera': 0},
            {'name': 'screen_a', 'translation': [1, 0, -2], 'extras': {'room': 'a'}},
            {'name': 'spot_window', 'translation': [3, 0, -4], 'extras': {'room': 'a'}}]}

    def test_matching_and_tolerance(self):
        self.assertEqual(check.compare_markers(self.gltf, self.world), [])
        self.gltf['nodes'][2]['translation'][0] += .25
        self.assertTrue(any('0.25 m' in e for e in check.compare_markers(self.gltf, self.world)))

    def test_marker_facing_and_rotation_validation(self):
        self.gltf['nodes'][2]['rotation'] = [0, 1, 0, 0]
        self.assertTrue(any('朝向' in e for e in check.compare_markers(self.gltf, self.world)))
        self.gltf['nodes'][2]['rotation'] = [0, 0, 0, 0]
        self.assertTrue(any('未归一化' in e for e in check.compare_markers(self.gltf, self.world)))

    def test_missing_duplicate_parent_and_room(self):
        self.gltf['nodes'][0].pop('camera')
        self.gltf['nodes'][1]['extras']['room'] = 'wrong'
        self.gltf['scenes'][0]['nodes'].remove(2)
        errors = check.compare_markers(self.gltf, self.world)
        self.assertEqual(len(errors), 3)
        self.gltf['nodes'].append({'name': 'cam'})
        self.assertTrue(any('实际 2 个' in e for e in check.compare_markers(self.gltf, self.world)))

    def test_camera_positions_and_missing_source(self):
        cameras = {'cam': {'loc': [1, 2, 1.5], 'look': [1, 3, 1.5], 'lens': 24}}
        self.gltf['cameras'][0] = {'type': 'perspective', 'perspective': {'aspectRatio': 16/9, 'yfov': 2*math.atan(36/(2*24*(16/9)))}}
        self.gltf['nodes'][0]['translation'] = [1, 1.5, -2]
        self.assertEqual(check.compare_cameras(self.gltf, self.world, cameras), [])
        self.gltf['cameras'][0]['perspective']['yfov'] += 0.1
        self.assertTrue(any('垂直视野' in e for e in check.compare_cameras(self.gltf, self.world, cameras)))
        self.gltf['cameras'][0]['perspective']['yfov'] -= 0.1
        self.gltf['nodes'][0]['translation'][1] = 1.75
        self.assertTrue(any('0.25 m' in e for e in check.compare_cameras(self.gltf, self.world, cameras)))
        self.gltf['nodes'][0]['rotation'] = [0, 1, 0, 0]
        self.assertTrue(any('朝向' in e for e in check.compare_cameras(self.gltf, self.world, cameras)))
        self.gltf['nodes'][0]['rotation'] = [0, 0, 0, 0]
        self.assertTrue(any('未归一化' in e for e in check.compare_cameras(self.gltf, self.world, cameras)))
        self.assertTrue(any('缺少位置' in e for e in check.compare_cameras(self.gltf, self.world, {})))
        self.gltf['scenes'][0]['nodes'].remove(0)
        self.assertTrue(any('不能安全比较' in e for e in check.compare_cameras(self.gltf, self.world, cameras)))

    def test_camera_source_is_not_executed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cameras.py'
            path.write_text("raise RuntimeError('must not execute')\nCAMERAS = {'cam': {'loc': (1, 2, 3)}}\n")
            self.assertEqual(check.load_camera_positions(path)['cam']['loc'], (1, 2, 3))
            path.write_text("CAMERAS = dict(cam=1)\n")
            with self.assertRaises(ValueError):
                check.load_camera_positions(path)

    def test_binary_buffer_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.glb'
            gltf = {**self.gltf, 'buffers': [{'byteLength': 4}],
                    'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 4}]}
            def write():
                data = json.dumps(gltf).encode()
                data += b' ' * (-len(data) % 4)
                binary = struct.pack('<I4s', 4, b'BIN\0') + b'1234'
                path.write_bytes(struct.pack('<4sII', b'glTF', 2, 20 + len(data) + len(binary)) + struct.pack('<I4s', len(data), b'JSON') + data + binary)
            write()
            self.assertEqual(check.read_glb(path), gltf)
            gltf['bufferViews'][0]['byteOffset'] = 1
            write()
            with self.assertRaisesRegex(ValueError, 'bufferView'):
                check.read_glb(path)
            gltf['bufferViews'][0]['byteOffset'] = 0
            gltf['buffers'][0]['byteLength'] = 9
            write()
            with self.assertRaisesRegex(ValueError, 'BIN'):
                check.read_glb(path)

    def test_glb_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.glb'
            data = json.dumps(self.gltf).encode()
            data += b' ' * (-len(data) % 4)
            path.write_bytes(struct.pack('<4sII', b'glTF', 2, 20 + len(data)) + struct.pack('<I4s', len(data), b'JSON') + data)
            self.assertEqual(check.read_glb(path), self.gltf)
            path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaises(ValueError):
                check.read_glb(path)


if __name__ == '__main__':
    unittest.main()

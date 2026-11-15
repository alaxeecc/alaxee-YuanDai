# PI-0.1 Regression Tests for Python _read_jsonl
import unittest
import json
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp.server import _read_jsonl


def test(name, content, expect_len, expect_check=None):
    with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False, dir=tempfile.gettempdir(), encoding='utf-8') as f:
        f.write(content)
        f.flush()
        tmp_path = Path(f.name)
    try:
        result = _read_jsonl(tmp_path)
        len_ok = len(result) == expect_len
        check_ok = not expect_check or expect_check(result)
        if len_ok and check_ok:
            print(f'OK {name}: got {len(result)} (expected {expect_len})')
            return True
        else:
            print(f'FAIL {name}: got {len(result)} (expected {expect_len})')
            if not len_ok:
                print(f'  result={json.dumps(result[:3])}...')
            if not check_ok:
                print('  expect_check failed')
            return False
    finally:
        tmp_path.unlink(missing_ok=True)


class TestReadJsonl(unittest.TestCase):
    def setUp(self):
        self.passed = 0
        self.failed = 0

    def run_test(self, name, content, expect_len, expect_check=None):
        if test(name, content, expect_len, expect_check):
            self.passed += 1
        else:
            self.failed += 1

    def test_single_prettified_object(self):
        self.run_test('prettified single object', json.dumps({"name": "test", "value": 42}, indent=2), 1)

    def test_json_array(self):
        self.run_test('JSON array of 2 objects', json.dumps([{"a": 1}, {"b": 2}]), 2)

    def test_single_jsonl_line(self):
        self.run_test('single JSONL line', json.dumps({"x": 1}), 1)

    def test_jsonl_3_lines(self):
        self.run_test('JSONL 3 lines', '{"a":1}\n{"b":2}\n{"c":3}', 3)

    def test_jsonl_empty_lines(self):
        self.run_test('JSONL with empty lines', '{"a":1}\n\n{"b":2}\n\n', 2)

    def test_two_prettified_objects(self):
        obj1 = json.dumps({"id": 1}, indent=2)
        obj2 = json.dumps({"id": 2}, indent=2)
        self.run_test('two prettified objects', obj1 + '\n' + obj2, 2)

    def test_empty_file(self):
        self.run_test('empty file', '', 0)

    def test_whitespace_only(self):
        self.run_test('whitespace only', '   \n\n  ', 0)

    def test_unicode(self):
        self.run_test('unicode in JSONL', json.dumps({"text": "你好世界🌍", "emoji": "🎉"}, ensure_ascii=False), 1)

    def test_escape_chars(self):
        self.run_test('escape chars', json.dumps({"msg": "line1\\nline2"}), 1)

    def test_empty_object(self):
        self.run_test('empty object', '{}', 1, lambda r: isinstance(r[0], dict) and len(r[0]) == 0)

    def test_nested_object(self):
        self.run_test('nested object', json.dumps({"level1": {"level2": "deep"}}, indent=2), 1)

    def test_top_level_scalar_number(self):
        self.run_test('scalar number', '42', 1, lambda r: r[0] == 42)

    def test_top_level_scalar_string(self):
        self.run_test('scalar string', '"hello"', 1, lambda r: r[0] == "hello")

    def test_top_level_scalar_boolean(self):
        self.run_test('scalar boolean', 'true', 1, lambda r: r[0] is True)

    def test_top_level_scalar_null(self):
        self.run_test('scalar null', 'null', 1, lambda r: r[0] is None)

    def test_corrupted_outer_with_nested(self):
        corrupted = '{"broken": value}'
        content = corrupted + '\n' + json.dumps({"nested": {"deep": "value"}})
        self.run_test('corrupted outer + nested object', content, 1, lambda r: r[0]["nested"]["deep"] == "value")

    def test_corrupted_outer_followed_by_valid(self):
        corrupted = '{"broken": value}'
        content = corrupted + '\n' + json.dumps({"valid": True})
        self.run_test('corrupted outer + valid object', content, 1, lambda r: r[0]["valid"] is True)

    def test_unclosed_outer_followed_by_valid(self):
        malformed = '{ "incomplete": true\n{"a":1}\n{"b":2}'
        self.run_test('malformed object + valid JSONL', malformed, 0)

    def test_non_json_between_objects(self):
        obj1 = json.dumps({"a": 1}, indent=2)
        obj2 = json.dumps({"b": 2}, indent=2)
        content = obj1 + '\nRANDOM TEXT\n' + obj2
        self.run_test('multiple nested with non-JSON between', content, 2)

    def test_only_non_json(self):
        self.run_test('only non-JSON text', 'this is just plain text with no json', 0)

    def test_object_with_trailing_non_json(self):
        content = json.dumps({"key": "value"}) + ' garbage after'
        self.run_test('object with trailing non-JSON', content, 1)

    def test_empty_braces_with_trailing(self):
        content = '{}' + ' more stuff'
        self.run_test('empty object with trailing', content, 1)

    def test_objects_with_empty_lines_scan(self):
        obj1 = json.dumps({"x": 1})
        obj2 = json.dumps({"y": 2})
        content = obj1 + '\n\n' + obj2
        self.run_test('objects with empty lines (scan)', content, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)

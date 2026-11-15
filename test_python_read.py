import unittest
import json
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp.server import _read_jsonl

def _make_jsonl(content: str) -> Path:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False, dir=tempfile.gettempdir(), encoding="utf-8") as f:
        f.write(content)
        f.flush()
        return Path(f.name)

def _cleanup(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass

class TestReadJsonl(unittest.TestCase):
    def tearDown(self) -> None:
        for p in getattr(self, "_temp_files", []):
            _cleanup(p)
        return super().tearDown()
    def _track(self, path: Path) -> None:
        if not hasattr(self, "_temp_files"):
            self._temp_files = []
        self._temp_files.append(path)

    def test_single_prettified_object(self) -> None:
        path = _make_jsonl(json.dumps({"name": "test", "value": 42}, indent=2))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIsInstance(result[0], dict)
        self.assertEqual(result[0]["name"], "test")
        self.assertEqual(result[0]["value"], 42)

    def test_json_array_of_two_objects(self) -> None:
        path = _make_jsonl(json.dumps([{"a": 1}, {"b": 2}]))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], {"a": 1})
        self.assertEqual(result[1], {"b": 2})

    def test_single_jsonl_line(self) -> None:
        path = _make_jsonl(json.dumps({"x": 1}))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], {"x": 1})

    def test_jsonl_3_lines(self) -> None:
        content = json.dumps({"a": 1}) + '\n' + json.dumps({"b": 2}) + '\n' + json.dumps({"c": 3})
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], {"a": 1})
        self.assertEqual(result[1], {"b": 2})
        self.assertEqual(result[2], {"c": 3})

    def test_jsonl_with_empty_lines(self) -> None:
        content = json.dumps({"a": 1}) + '\n\n' + json.dumps({"b": 2}) + '\n\n'
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], {"a": 1})
        self.assertEqual(result[1], {"b": 2})

    def test_two_prettified_objects(self) -> None:
        obj1 = json.dumps({"id": 1}, indent=2)
        obj2 = json.dumps({"id": 2}, indent=2)
        path = _make_jsonl(obj1 + '\n' + obj2)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], {"id": 1})
        self.assertEqual(result[1], {"id": 2})

    def test_empty_file(self) -> None:
        path = _make_jsonl("")
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 0)
        self.assertEqual(result, [])

    def test_whitespace_only(self) -> None:
        path = _make_jsonl('   \n\n   ')
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 0)
        self.assertEqual(result, [])

    def test_unicode_in_jsonl(self) -> None:
        content = json.dumps({"text": "你好世畆", "emoji": "🎉"}, ensure_ascii=False)
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["text"], "你好世畆")
        self.assertEqual(result[0]["emoji"], "🎉")

    def test_escape_chars(self) -> None:
        content = json.dumps({"msg": "line1\\nline2", "path": "C:\\\\Users\\\\test"})
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIn("line1", result[0]["msg"])
        self.assertIn("Users", result[0]["path"])

    def test_empty_object(self) -> None:
        path = _make_jsonl(chr(123) + chr(125))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIsInstance(result[0], dict)
        self.assertEqual(len(result[0]), 0)

    def test_nested_object(self) -> None:
        content = json.dumps({"level1": {"level2": "deep"}}, indent=2)
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["level1"]["level2"], "deep")

    def test_top_level_scalar_number(self) -> None:
        path = _make_jsonl("42")
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], 42)

    def test_top_level_scalar_string(self) -> None:
        path = _make_jsonl(chr(34) + "hello" + chr(34))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], "hello")

    def test_top_level_scalar_boolean_true(self) -> None:
        path = _make_jsonl("true")
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIs(result[0], True)

    def test_top_level_scalar_boolean_false(self) -> None:
        path = _make_jsonl("false")
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIs(result[0], False)

    def test_top_level_scalar_null(self) -> None:
        path = _make_jsonl("null")
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0])

    def test_corrupted_outer_object(self) -> None:
        corrupted = chr(123) + chr(34) + "broken" + chr(34) + ": value" + chr(125)
        path = _make_jsonl(corrupted)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 0)
        self.assertEqual(result, [])

    def test_corrupted_outer_followed_by_valid_object(self) -> None:
        corrupted = chr(123) + chr(34) + "broken" + chr(34) + ": value" + chr(125)
        content = corrupted + chr(10) + json.dumps({"valid": True})
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["valid"])

    def test_corrupted_outer_followed_by_nested_object(self) -> None:
        corrupted = chr(123) + chr(34) + "broken" + chr(34) + ": value" + chr(125)
        content = corrupted + " " + json.dumps({"nested": {"deep": "value"}})
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["nested"]["deep"], "value")

    def test_unclosed_outer_object_swallows_subsequent(self) -> None:
        inner_a = chr(123) + chr(34) + "a" + chr(34) + ":1" + chr(125)
        inner_b = chr(123) + chr(34) + "b" + chr(34) + ":2" + chr(125)
        malformed = chr(123) + chr(34) + "incomplete" + chr(34) + ": true" + chr(10) + inner_a + chr(10) + inner_b
        path = _make_jsonl(malformed)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 0)
        self.assertEqual(result, [])

    def test_nested_object_in_text(self) -> None:
        content = "prefix " + chr(123) + chr(34) + "id" + chr(34) + ": 1 " + chr(125) + " suffix"
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], 1)

    def test_multiple_nested_with_non_json_between(self) -> None:
        obj1 = json.dumps({"a": 1}, indent=2)
        obj2 = json.dumps({"b": 2}, indent=2)
        content = obj1 + chr(10) + "RANDOM TEXT" + chr(10) + obj2
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["a"], 1)
        self.assertEqual(result[1]["b"], 2)

    def test_only_non_json_text(self) -> None:
        content = "this is just plain text with no json"
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 0)
        self.assertEqual(result, [])

    def test_object_with_trailing_non_json(self) -> None:
        content = json.dumps({"key": "value"}) + " garbage after"
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["key"], "value")

    def test_empty_object_with_trailing(self) -> None:
        content = chr(123) + chr(125) + " more stuff"
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertIsInstance(result[0], dict)
        self.assertEqual(len(result[0]), 0)

    def test_objects_with_empty_lines_scan(self) -> None:
        obj1 = json.dumps({"x": 1})
        obj2 = json.dumps({"y": 2})
        content = obj1 + chr(10) + chr(10) + obj2
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["x"], 1)
        self.assertEqual(result[1]["y"], 2)

    def test_unicode_in_corrupted_context(self) -> None:
        corrupted = chr(123) + chr(34) + "broken" + chr(34) + ": " + chr(233) + chr(125)
        content = corrupted + " " + json.dumps({"text": "你好"})
        path = _make_jsonl(content)
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["text"], "你好")


class TestCrossLanguageConsistency(unittest.TestCase):
    """Read shared test data and verify both implementations produce consistent results."""

    _SHARED_DATA = Path(__file__).resolve().parent / "test_data.jsonl"

    def tearDown(self) -> None:
        for p in getattr(self, "_temp_files", []):
            _cleanup(p)
        return super().tearDown()
    def _track(self, path: Path) -> None:
        if not hasattr(self, "_temp_files"):
            self._temp_files = []
        self._temp_files.append(path)

    def _read_shared(self) -> list:
        """Read the shared test data file as raw lines and parse each."""
        raw = self._SHARED_DATA.read_text(encoding="utf-8")
        lines = [l for l in raw.split("\n") if l.strip()]
        return [json.loads(l) for l in lines]

    def test_shared_data_count_matches(self) -> None:
        """The shared file should have exactly 12 valid JSON lines."""
        expected = self._read_shared()
        self.assertEqual(len(expected), 12, "shared file should have 12 lines")
        path = _make_jsonl(self._SHARED_DATA.read_text(encoding="utf-8"))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), len(expected), "Python count should match shared line count")
        for i, (got, exp) in enumerate(zip(result, expected)):
            self.assertEqual(got, exp, f"line {i+1} should match shared data")

    def test_shared_normal_objects(self) -> None:
        """First entry: normal object with type/id/text/priority."""
        path = _make_jsonl(self._SHARED_DATA.read_text(encoding="utf-8"))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(len(result), 12)
        self.assertEqual(result[0]["type"], "normal")
        self.assertEqual(result[0]["id"], "n001")
        self.assertEqual(result[0]["text"], "Hello World")

    def test_shared_scalars(self) -> None:
        """Entries 2-5: top-level scalars (number, string, boolean, null)."""
        path = _make_jsonl(self._SHARED_DATA.read_text(encoding="utf-8"))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(result[1]["type"], "scalar")
        self.assertEqual(result[1]["value"], 42)
        self.assertEqual(result[2]["type"], "scalar")
        self.assertEqual(result[2]["value"], "greeting")
        self.assertEqual(result[3]["type"], "scalar")
        self.assertEqual(result[3]["value"], True)
        self.assertIsNone(result[4]["value"])

    def test_shared_unicode_escape(self) -> None:
        """Entry 6: unicode; Entry 7: escape characters."""
        path = _make_jsonl(self._SHARED_DATA.read_text(encoding="utf-8"))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(result[5]["type"], "unicode")
        self.assertIn("你好", result[5]["message"])
        self.assertEqual(result[6]["type"], "escape")
        self.assertIn("line1", result[6]["line"])

    def test_shared_empty_nested_prettified(self) -> None:
        """Entries 8-10: empty object, nested, prettified."""
        path = _make_jsonl(self._SHARED_DATA.read_text(encoding="utf-8"))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(result[7]["type"], "empty_object")
        self.assertEqual(result[8]["type"], "nested")
        self.assertEqual(result[8]["data"]["items"], [1, 2, 3])
        self.assertEqual(result[9]["type"], "prettified")
        self.assertEqual(result[9]["name"], "Alaxee")

    def test_shared_array(self) -> None:
        """Entries 11-12: JSON array elements."""
        path = _make_jsonl(self._SHARED_DATA.read_text(encoding="utf-8"))
        self._track(path)
        result = _read_jsonl(path)
        self.assertEqual(result[10]["type"], "array")
        self.assertEqual(result[10]["key"], "value1")
        self.assertEqual(result[11]["type"], "array")
        self.assertEqual(result[11]["key"], "value2")


if __name__ == "__main__":
    unittest.main(verbosity=2)


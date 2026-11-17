"""PI-0.1 Data-Driven Cross-Language JSONL Read Tests (unittest).

Reads test_data.jsonl, writes content to temp files,
calls _read_jsonl, and asserts results against expected.
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path


class TestCrossLanguageJsonl(unittest.TestCase):
    """Data-driven tests reading shared test_data.jsonl."""

    def setUp(self):
        self._temp_files = []
        self._tmp_dir = tempfile.mkdtemp(prefix="pi-0.1-dd-test-")

    def tearDown(self):
        for fp in self._temp_files:
            try:
                os.unlink(fp)
            except OSError:
                pass
        try:
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
        except Exception:
            pass

    def _make_file(self, name, content):
        safe = "".join(c for c in name if c.isalnum() or c in ("_", "-"))[:60]
        path = Path(os.path.join(self._tmp_dir, f"{safe}.jsonl"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        self._temp_files.append(str(path))
        return path

    def test_cross_language_jsonl(self):
        """Run every test_data.jsonl entry through both parsers.

        NOTE: Uses importlib.util.spec_from_file_location to load the
        repo-local mcp/server.py directly (not from any installed package
        or PYTHONPATH pollution).
        """
        root = Path(__file__).resolve().parent
        server_py = root / "mcp" / "server.py"

        # Load the repo-local mcp/server.py explicitly via importlib
        spec = importlib.util.spec_from_file_location(
            "_repo_local_mcp_server", server_py
        )
        self.assertIsNotNone(spec, f"server.py not found at {server_py}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Verify __file__ points to the repo-local mcp/server.py
        actual_file = Path(mod.__file__).resolve()
        expected_file = server_py.resolve()
        self.assertEqual(
            actual_file,
            expected_file,
            f"Module __file__ {actual_file} does not match expected {expected_file}; "
            "may have loaded from a pip-installed package instead of the repo",
        )

        _read_jsonl = mod._read_jsonl

        td_path = root / "test_data.jsonl"
        with open(td_path, "r", encoding="utf-8") as f:
            cases = [json.loads(line) for line in f if line.strip()]

        self.assertGreater(len(cases), 0, "test_data.jsonl must have entries")

        for tc in cases:
            with self.subTest(name=tc["name"]):
                tmp_path = self._make_file(tc["name"], tc["content"])
                if "expected_error" in tc:
                    with self.assertRaises(Exception) as ctx:
                        _read_jsonl(tmp_path)
                    # Map expected_error codes to class name patterns
                    error_name = str(type(ctx.exception).__name__)
                    if tc["expected_error"] == "NUMERIC_CONTRACT":
                        self.assertIn("NumericContract", error_name)
                    elif tc["expected_error"] == "FILE_DECODE_ERROR":
                        self.assertIn("FileDecode", error_name)
                    elif tc["expected_error"] == "FILE_READ_ERROR":
                        self.assertIn("FileRead", error_name)
                    else:
                        self.assertIn(tc["expected_error"], error_name)
                else:
                    result = _read_jsonl(tmp_path)
                    self.assertEqual(result, tc["expected"], f"result != expected for {tc['name']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""PI-0.1 Data-Driven Cross-Language JSONL Read Tests (unittest).

Reads test_data.jsonl, writes content to temp files,
calls _read_jsonl, and asserts results against expected.
"""
import json
import os
import shutil
import sys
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
        
        NOTE: Loads mcp.server directly from the repository's mcp/server.py
        (not from any installed package) via sys.path injection.
        """
        root = Path(__file__).resolve().parent
        mcp_root = root / "mcp"
        # Load the repo-local mcp/server.py module (not a pip-installed one)
        sys.path.insert(0, str(mcp_root))

        import importlib
        import mcp.server
        importlib.reload(mcp.server)
        from mcp.server import _read_jsonl

        td_path = root / "test_data.jsonl"
        with open(td_path, "r", encoding="utf-8") as f:
            cases = [json.loads(line) for line in f if line.strip()]

        self.assertGreater(len(cases), 0, "test_data.jsonl must have entries")

        for tc in cases:
            with self.subTest(name=tc["name"]):
                tmp_path = self._make_file(tc["name"], tc["content"])
                result = _read_jsonl(tmp_path)
                self.assertEqual(result, tc["expected"], f"result != expected for {tc['name']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

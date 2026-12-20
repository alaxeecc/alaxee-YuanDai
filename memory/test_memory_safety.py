"""Synthetic-only regressions for the approved PI-0.1 stabilization patch."""
import ast
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "mcp"))
import server


def fact(fact_id="target", value=0):
    return {"fact_id": fact_id, "value": value, "history": []}


def record_args(fact_id="target"):
    return {"fact_id": fact_id, "entity_id": "synthetic", "name": "test", "value": 1}


class TestMemorySafety(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pi-memory-safety-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        self.memory = self.data / "memory"
        for name in ("memory", "models", "machine"):
            (self.data / name).mkdir(parents=True)
        self.tools = server.create_tools(self.data)

    def write(self, name, value):
        path = self.memory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else (json.dumps(value) + "\n").encode("utf8"))
        return path

    def snapshot(self):
        return {path.relative_to(self.memory).as_posix(): path.read_bytes()
                for path in self.memory.rglob("*") if path.is_file() and not path.is_symlink()}

    def make_link(self, callback):
        try:
            callback()
        except OSError as error:
            # Windows 非提权时 os.symlink 报 WinError 1314（映射成 errno.EINVAL），和 POSIX 的 EPERM 一样是“建不了链接”，跳过而不是失败
            if error.errno not in (errno.EPERM, errno.EACCES, errno.ENOSYS, errno.ENOTSUP) and getattr(error, "winerror", None) != 1314:
                raise
            self.skipTest(f"Link creation unsupported: {error}")

    def test_initialization_has_no_filesystem_side_effects(self):
        missing = self.root / "not-created"
        tools = server.create_tools(missing)
        self.assertEqual(len(tools), 9)
        self.assertFalse(missing.exists())

    def test_shared_parameter_priority_and_dispatch(self):
        rows = [json.loads(line) for line in (ROOT / "test_request_data.jsonl").read_text("utf8").splitlines()]
        self.assertEqual(len(rows), 16)
        for row in rows:
            with self.subTest(name=row["name"]):
                method, args = server._resolve_request_params(row["request"])
                self.assertEqual(method, row["method"])
                if row.get("invalid"):
                    self.assertIs(args, server._INVALID_PARAMS)
                    expected = {"error": "INVALID_PARAMS"}
                else:
                    self.assertEqual(args, row["args"])
                    expected = {"result": row["args"]}
                self.assertEqual(server.handle_request(row["request"], {"echo": lambda **kw: kw}), expected)

    def test_only_registered_string_methods_are_dispatched(self):
        for method in ("constructor", "__proto__", "toString"):
            self.assertEqual(server.handle_request({"method": method}, self.tools), {"error": f"unknown method: {method}"})
        for method in ([], {}, 3, True):
            self.assertEqual(server.handle_request({"method": method}, self.tools), {"error": "INVALID_PARAMS"})

    def test_requests_cannot_override_storage_roots(self):
        outside = self.root / "outside"
        outside.mkdir()
        self.write("facts.jsonl", fact())
        before = self.snapshot()
        for key in ("__extra_mem_dir", "dataDir", "memoryDir"):
            for method, args in (("memory_record", record_args("new")),
                                 ("memory_update", {"fact_id": "target", "new_value": 2})):
                with self.subTest(key=key, method=method):
                    args = {**args, key: str(outside)}
                    request = {"method": method, "params": {"arguments": args}}
                    self.assertEqual(server.handle_request(request, self.tools), {"error": "INVALID_PARAMS"})
                    with self.assertRaises(TypeError):
                        self.tools[method](**args)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.snapshot(), before)

    def test_trusted_instances_are_isolated(self):
        other = self.root / "other"
        (other / "memory").mkdir(parents=True)
        tools = server.create_tools(other)
        self.tools["memory_record"](**record_args("a"))
        before = self.snapshot()
        tools["memory_record"](**record_args("b"))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.tools["memory_get"]("b")["status"], "not_found")
        self.assertEqual(tools["memory_get"]("a")["status"], "not_found")

    def test_record_duplicate_never_appends(self):
        self.assertEqual(self.tools["memory_record"](**record_args()), {"status": "ok", "fact_id": "target"})
        before = self.snapshot()
        self.assertEqual(self.tools["memory_record"](**record_args()), {"status": "duplicate", "fact_id": "target"})
        self.assertEqual(self.snapshot(), before)

    def test_all_nine_tool_names_keep_synthetic_store_call_paths(self):
        model = {"model_key": "synthetic-model", "name": "Test model"}
        (self.data / "models/assets.jsonl").write_text(json.dumps(model), "utf8")
        (self.data / "machine/machine_id.txt").write_text("synthetic-machine\n", "utf8")

        def invoke(method, args=None):
            return server.handle_request({"method": method, "arguments": {} if args is None else args}, self.tools)["result"]

        self.assertEqual(invoke("memory_record", record_args()), {"status": "ok", "fact_id": "target"})
        self.assertEqual(invoke("memory_get", {"fact_id": "target"})["fact"]["value"], 1)
        self.assertEqual(invoke("memory_search", {"query": "SYNTHETIC"})["count"], 1)
        self.assertEqual(invoke("memory_search", {"q": "SYNTHETIC"})["count"], 1)
        self.assertEqual(invoke("memory_search", {"query": " "})["count"], 0)
        self.assertEqual(invoke("memory_history", {"fact_id": "target"}), {"status": "ok", "fact_id": "target", "history": []})
        self.assertEqual(invoke("model_profile", {"model_key": "synthetic-model"}), {"status": "ok", "model": model})
        self.assertEqual(invoke("environment_check")["machine_id"], "synthetic-machine")
        self.assertEqual(invoke("memory_status"), {
            "status": "ok", "machine_id": "synthetic-machine", "facts_count": 1, "models_count": 1, "data_dir": str(self.data),
        })
        before_sync = self.snapshot()
        self.assertEqual(invoke("memory_sync"), {"status": "ok", "command": "scripts\\sync.ps1"})
        self.assertEqual(self.snapshot(), before_sync)
        invoke("memory_update", {"fact_id": "target", "new_value": 2})
        # PI-0.2 now verifies current readback rather than locking in the old bug.
        self.assertEqual(invoke("memory_get", {"fact_id": "target"})["fact"]["value"], 2)
        history = invoke("memory_history", {"fact_id": "target"})["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["old_value"], 1)
        self.assertEqual(history[0]["new_value"], 2)
        self.assertEqual(invoke("memory_status")["facts_count"], 1)
        self.assertEqual(server._read_jsonl(self.memory / "facts.jsonl")[-1]["value"], 2)

    def test_updates_append_one_version_not_every_historical_row(self):
        path = self.write("facts.jsonl", fact())
        initial = path.read_bytes()
        counts = [len(server._read_jsonl(path))]
        for value in range(1, 5):
            self.assertEqual(self.tools["memory_update"]("target", value), {"status": "ok", "fact_id": "target"})
            counts.append(len(server._read_jsonl(path)))
            self.assertEqual(server._read_jsonl(path)[-1]["value"], value)
            self.assertTrue(path.read_bytes().startswith(initial))
        self.assertEqual(counts, [1, 2, 3, 4, 5])

    def test_cross_file_ambiguity_cannot_overwrite_either_copy(self):
        first = self.write("a.jsonl", fact())
        other = self.write("nested/z.jsonl", fact("target", 9))
        before = self.snapshot()
        with self.assertRaises(server.MemoryConflictError):
            self.tools["memory_update"]("target", 2)
        with self.assertRaises(server.MemoryConflictError):
            self.tools["memory_get"]("target")
        self.assertEqual(len(server._read_jsonl(first)), 1)
        self.assertEqual(len(server._read_jsonl(other)), 1)
        self.assertEqual(self.snapshot(), before)

    def _update_scan_error(self, kind, order):
        valid = self.write("z_valid.jsonl" if order == "before" else "a_valid.jsonl", fact())
        bad = self.write("a_bad.jsonl" if order == "before" else "z_bad.jsonl",
                         b"\xff\xfe" if kind == "decode" else b'{"value":NaN}')
        before, reads, original = self.snapshot(), [], server._read_jsonl

        def observe(path):
            reads.append(path)
            return original(path)

        with patch.object(server, "_read_jsonl", observe):
            with self.assertRaises(RuntimeError) as caught:
                self.tools["memory_update"]("target", 2)
        self.assertEqual(caught.exception.code, "FILE_DECODE_ERROR" if kind == "decode" else "NUMERIC_CONTRACT")
        self.assertEqual(reads, [bad, valid] if order == "before" else [valid, bad])
        self.assertEqual(self.snapshot(), before)

    def test_decode_error_before_target_no_write(self):
        self._update_scan_error("decode", "before")

    def test_decode_error_after_target_no_write(self):
        self._update_scan_error("decode", "after")

    def test_numeric_error_before_target_no_write(self):
        self._update_scan_error("numeric", "before")

    def test_numeric_error_after_target_no_write(self):
        self._update_scan_error("numeric", "after")

    def test_duplicate_does_not_suppress_later_errors(self):
        self.write("a_duplicate.jsonl", fact())
        self.write("z_bad.jsonl", b"\xff")
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "FILE_DECODE_ERROR"):
            self.tools["memory_record"](**record_args())
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.memory / "facts.jsonl").exists())

    def test_missing_target_does_not_hide_scan_errors(self):
        self.write("bad.jsonl", b'{"n":Infinity}')
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "NUMERIC_CONTRACT"):
            self.tools["memory_update"]("missing", 2)
        self.assertEqual(self.snapshot(), before)

    def test_first_error_retained_and_later_files_really_read(self):
        first = self.write("a.jsonl", b'{"n":NaN}')
        second = self.write("b.jsonl", b"\xff")
        last = self.write("z.jsonl", fact())
        before, reads, original = self.snapshot(), [], server._read_jsonl

        def observe(path):
            reads.append(path)
            return original(path)

        with patch.object(server, "_read_jsonl", observe):
            with self.assertRaises(RuntimeError) as caught:
                self.tools["memory_update"]("target", 2)
        self.assertEqual(caught.exception.code, "NUMERIC_CONTRACT")
        self.assertIn(str(first), str(caught.exception))
        self.assertNotIn(str(second), str(caught.exception))
        self.assertEqual(reads, [first, second, last])
        self.assertEqual(self.snapshot(), before)

    def test_directory_access_failure_is_not_silently_ignored(self):
        self.write("blocked/duplicate.jsonl", fact())
        before, original = self.snapshot(), os.scandir
        calls = []

        def denied(path):
            if Path(path) == self.memory / "blocked":
                calls.append(path)
                raise PermissionError(errno.EACCES, "synthetic access denial")
            return original(path)

        with patch.object(os, "scandir", denied):
            with self.assertRaises(server.FileReadError):
                self.tools["memory_record"](**record_args())
            with self.assertRaises(server.FileReadError):
                self.tools["memory_update"]("target", 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.snapshot(), before)

    def test_file_disappearing_during_read_has_no_write(self):
        self.write("facts.jsonl", fact())
        before = self.snapshot()
        with patch.object(Path, "read_bytes", side_effect=FileNotFoundError(errno.ENOENT, "synthetic read race")):
            with self.assertRaisesRegex(RuntimeError, "FILE_READ_ERROR"):
                self.tools["memory_record"](**record_args("new"))
            with self.assertRaisesRegex(RuntimeError, "FILE_READ_ERROR"):
                self.tools["memory_update"]("target", 2)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_matched_history_fails_before_write(self):
        self.write("facts.jsonl", {"fact_id": "target", "value": 0, "history": {}})
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "RECORD_SCHEMA"):
            self.tools["memory_update"]("target", 2)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_parameters_and_numbers_fail_before_scan(self):
        before = self.snapshot()
        with patch.object(os, "scandir", side_effect=AssertionError("must not scan invalid requests")):
            for value in (float("nan"), float("inf"), -float("inf"), 9007199254740992, {"nested": float("inf")}):
                with self.subTest(value=repr(value)):
                    with self.assertRaises(server.NumericContractError):
                        self.tools["memory_record"](**{**record_args(), "value": value})
                    with self.assertRaises(server.NumericContractError):
                        self.tools["memory_update"]("target", value)
            for args in ({}, {**record_args(), "fact_id": ""}, {**record_args(), "name": []}):
                self.assertEqual(server.handle_request({"method": "memory_record", "arguments": args}, self.tools),
                                 {"error": "INVALID_PARAMS"})
        self.assertEqual(self.snapshot(), before)

    def test_real_invalid_utf8_and_legitimate_replacement_character(self):
        bad = self.write("bad.jsonl", b"\xff\xfe")
        with self.assertRaises(server.FileDecodeError):
            server._read_jsonl(bad)
        good = self.write("good.jsonl", '{"value":"\uFFFD"}'.encode("utf8"))
        self.assertIn(b"\xef\xbf\xbd", good.read_bytes())
        self.assertEqual(server._read_jsonl(good)[0]["value"], "\uFFFD")

    def test_actual_scanner_unicode_posix_order_and_extension_filter(self):
        expected = [".hidden/x.jsonl", "a/z.jsonl", "\uE000/x.jsonl", "\U00010000/x.jsonl"]
        for path in reversed(expected):
            self.write(path, {})
        self.write("skip.JSONL", {})
        self.write("skip.json", {})
        self.assertEqual(server.scan_jsonl_files(self.memory), expected)

    def test_file_and_directory_symlinks_are_not_scanned(self):
        external = self.root / "external"
        external.mkdir()
        path = external / "fact.jsonl"
        path.write_text(json.dumps(fact()), "utf8")

        def links():
            os.symlink(path, self.memory / "file-link.jsonl")
            os.symlink(external, self.memory / "dir-link", target_is_directory=True)

        self.make_link(links)
        self.assertEqual(server.scan_jsonl_files(self.memory), [])
        self.assertEqual(self.tools["memory_record"](**record_args())["status"], "ok")
        self.assertEqual(len(server._read_jsonl(path)), 1)

    def test_facts_symlink_cannot_redirect_append(self):
        external = self.root / "external.jsonl"
        external.write_text(json.dumps(fact("outside")), "utf8")
        before = external.read_bytes()
        self.make_link(lambda: os.symlink(external, self.memory / "facts.jsonl"))
        with self.assertRaises(server.FileReadError):
            self.tools["memory_record"](**record_args())
        self.assertEqual(external.read_bytes(), before)

    def test_symlink_memory_root_is_rejected(self):
        external = self.root / "external"
        external.mkdir()
        self.memory.rmdir()
        self.make_link(lambda: os.symlink(external, self.memory, target_is_directory=True))
        with self.assertRaises(server.FileReadError):
            self.tools["memory_record"](**record_args())
        self.assertEqual(list(external.iterdir()), [])

    def test_multiply_linked_files_cannot_be_appended(self):
        external = self.root / "external.jsonl"
        external.write_text(json.dumps(fact("outside")), "utf8")
        self.make_link(lambda: os.link(external, self.memory / "facts.jsonl"))
        before = external.read_bytes()
        with self.assertRaises(server.FileWriteError):
            self.tools["memory_record"](**record_args())
        self.assertEqual(external.read_bytes(), before)

    def test_unicode_and_escaped_surrogate_write_read(self):
        value = {"text": "你好\uFFFD", "escaped": "\ud800"}
        self.tools["memory_record"](**{**record_args(), "value": value})
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], value)

    def test_binary64_subnormal_comparison_uses_rounded_values(self):
        self.assertEqual(server.binary64_compare(3e-324, 5e-324)["status"], "EQUAL")

    def test_formal_python_tests_have_unique_discoverable_definitions(self):
        for filename in ("test_v2_python.py", "test_python_read.py", "test_memory_safety.py"):
            syntax = ast.parse((ROOT / filename).read_text("utf8"))
            classes = [node for node in syntax.body if isinstance(node, ast.ClassDef)]
            self.assertEqual(len(classes), len({node.name for node in classes}), filename)
            for cls in classes:
                methods = [node.name for node in cls.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
                self.assertEqual(len(methods), len(set(methods)), f"{filename}:{cls.name}")
        import test_v2_python
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_v2_python)
        self.assertEqual(suite.countTestCases(), 57)
        self.assertTrue(hasattr(test_v2_python, "TestA33HandleRequest"))

    def test_cli_boundary_uses_staged_copy_not_real_data(self):
        mcp, outside = self.root / "mcp", self.root / "outside"
        mcp.mkdir()
        outside.mkdir()
        path = mcp / "server.py"
        shutil.copyfile(ROOT / "mcp/server.py", path)

        def invoke(args):
            return subprocess.run([sys.executable, "-B", str(path), "memory_record", json.dumps(args)],
                                  cwd=self.root, text=True, capture_output=True, timeout=5, check=False)

        valid = invoke(record_args())
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(json.loads(valid.stdout), {"status": "ok", "fact_id": "target"})
        value = {"text": "你好\uFFFD", "escaped": "\ud800"}
        string_write = invoke({**record_args("unicode"), "value": value})
        self.assertEqual(string_write.returncode, 0, string_write.stderr)
        readback = subprocess.run([sys.executable, "-B", str(path), "memory_get", json.dumps({"fact_id": "unicode"})],
                                  cwd=self.root, text=True, capture_output=True, timeout=5, check=False)
        self.assertEqual(readback.returncode, 0, readback.stderr)
        self.assertEqual(json.loads(readback.stdout)["fact"]["value"], value)
        before = self.snapshot()
        rejected = invoke({**record_args("escape"), "__extra_mem_dir": str(outside)})
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        self.assertEqual(json.loads(rejected.stdout), {"error": "INVALID_PARAMS"})
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

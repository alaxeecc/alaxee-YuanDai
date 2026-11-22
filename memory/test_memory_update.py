"""PI-0.2 production regressions. All data and injected failures are synthetic."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "mcp"))
import server


def basic(value):
    return {"fact_id": "target", "name": "synthetic", "value": value, "history": []}


class TestMemoryUpdates(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pi02-update-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.memory = self.root / "memory"
        for name in ("memory", "models", "machine"):
            (self.root / name).mkdir()
        (self.root / "models/assets.jsonl").write_text("[]", "utf8")
        self.tools = server.create_tools(self.root)

    def seed(self, files):
        for name, records in files.items():
            path = self.memory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            content = records if type(records) is str else "".join(json.dumps(record) + "\n" for record in records)
            path.write_bytes(content.encode("utf8"))

    def snapshot(self):
        state = {}
        for path in self.memory.rglob("*"):
            name = path.relative_to(self.memory).as_posix()
            state[name + "/" if path.is_dir() else name] = "directory" if path.is_dir() else path.read_bytes()
        return state

    def no_scratch(self):
        self.assertFalse(any(part.startswith(".pi-write") for path in self.snapshot() for part in path.split("/")))

    def assert_json_same(self, actual, expected):
        # unittest's True == 1 must not hide a JSON boolean/number regression.
        self.assertEqual(json.dumps(actual, sort_keys=True), json.dumps(expected, sort_keys=True))

    def test_shared_update_fixtures(self):
        cases = [json.loads(line) for line in (ROOT / "test_update_data.jsonl").read_text("utf8").splitlines()]
        self.assertEqual(len(cases), 18)
        self.assertEqual(len({row["name"] for row in cases}), len(cases))
        for index, row in enumerate(cases):
            with self.subTest(name=row["name"]):
                # Each row has an independent data root; no row can alter another.
                previous_memory, previous_tools = self.memory, self.tools
                self.memory = self.root / ("case-" + str(index)) / "memory"
                self.memory.mkdir(parents=True)
                self.tools = server.create_tools(self.memory.parent)
                try:
                    self.seed(row["files"])
                    before = self.snapshot()
                    if row.get("read_error"):
                        with self.assertRaises(Exception) as caught:
                            self.tools["memory_get"]("target")
                        self.assertEqual(getattr(caught.exception, "code", None), row["read_error"])
                    else:
                        current = self.tools["memory_get"]("target")["fact"]
                        if row.get("missing_value"):
                            self.assertNotIn("value", current)
                        else:
                            self.assert_json_same(current["value"], row["expected_value"])
                        self.assert_json_same(current["history"], row["expected_history"])
                    args = {"fact_id": "target", **row["action"]}
                    if row.get("write_error"):
                        with self.assertRaises(Exception) as caught:
                            self.tools["memory_update"](**args)
                        self.assertEqual(getattr(caught.exception, "code", None), row["write_error"])
                        self.assertEqual(self.snapshot(), before)
                    else:
                        self.assertEqual(self.tools["memory_update"](**args), {"status": row["expected_status"], "fact_id": "target"})
                        current = self.tools["memory_get"]("target")["fact"]
                        self.assert_json_same(current["value"], row["action"]["new_value"])
                        if row["expected_status"] == "unchanged":
                            self.assertEqual(self.snapshot(), before)
                            self.assert_json_same(current["history"], row["expected_history"])
                        else:
                            self.assert_json_same(current["history"][:-1], row["expected_history"])
                            event = current["history"][-1]
                            self.assert_json_same(event["old_value"], row["expected_value"])
                            self.assert_json_same(event["new_value"], row["action"]["new_value"])
                            self.assertRegex(event["timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
                            self.assertEqual(event["source"], "memory_update")
                        if row.get("expected_current_status"):
                            self.assertEqual(current["current_status"], row["expected_current_status"])
                    self.no_scratch()
                finally:
                    self.memory, self.tools = previous_memory, previous_tools

    def test_five_updates_show_current_value_and_one_search_result(self):
        self.tools["memory_record"]("target", "example", "note", "retired-marker")
        for value in range(1, 6):
            self.tools["memory_update"]("target", "current-" + str(value))
            self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], "current-" + str(value))
            self.assertEqual(len(self.tools["memory_history"]("target")["history"]), value)
            self.assertEqual(self.tools["memory_status"]()["facts_count"], 1)
            self.assertEqual(self.tools["memory_search"]("current-" + str(value))["count"], 1)
        self.assertEqual(self.tools["memory_search"]("retired-marker")["count"], 0)
        self.assertEqual(self.tools["memory_search"]("current-1")["count"], 0)
        self.assertEqual(len(server._read_jsonl(self.memory / "facts.jsonl")), 6)
        self.no_scratch()

    def test_no_op_keeps_bytes_and_inode_without_os_write(self):
        self.seed({"facts.jsonl": [basic({"a": 1, "b": 2})]})
        path = self.memory / "facts.jsonl"
        before, inode = path.read_bytes(), path.stat().st_ino
        with patch.object(os, "write", side_effect=AssertionError("no-op must not write")):
            self.assertEqual(self.tools["memory_update"]("target", {"b": 2, "a": 1})["status"], "unchanged")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_ino, inode)
        self.no_scratch()

    def _atomic_failure(self, phase):
        self.seed({"facts.jsonl": [basic(0)]})
        before = self.snapshot()
        original = getattr(os, phase)
        calls = 0

        def fail(*args):
            nonlocal calls
            if phase == "write" and calls == 0:
                calls += 1
                return original(args[0], args[1][:7])
            raise OSError(errno.ENOSPC, "synthetic " + phase + " failure")

        with patch.object(os, phase, fail):
            with self.assertRaises(server.FileWriteError):
                self.tools["memory_update"]("target", 1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 0)
        self.no_scratch()

    def test_partial_temporary_write_failure_preserves_original(self):
        self._atomic_failure("write")

    def test_fsync_failure_preserves_original(self):
        self._atomic_failure("fsync")

    def test_replace_failure_preserves_original(self):
        self._atomic_failure("replace")

    def test_short_successful_writes_are_retried_to_completion(self):
        self.seed({"facts.jsonl": [basic(0)]})
        original = os.write
        calls = 0

        def short_write(descriptor, data):
            nonlocal calls
            calls += 1
            return original(descriptor, data[:11])

        with patch.object(os, "write", short_write):
            self.assertEqual(self.tools["memory_update"]("target", "complete-version")["status"], "ok")
        self.assertGreater(calls, 1)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], "complete-version")
        self.assertEqual(len(server._read_jsonl(self.memory / "facts.jsonl")), 2)
        self.no_scratch()

    def test_keyboard_interrupt_before_replace_also_cleans_lock_and_temporary_file(self):
        self.seed({"facts.jsonl": [basic(0)]})
        before = self.snapshot()
        with patch.object(os, "fsync", side_effect=KeyboardInterrupt("synthetic interruption")):
            with self.assertRaises(KeyboardInterrupt):
                self.tools["memory_update"]("target", 1)
        self.assertEqual(self.snapshot(), before)
        self.no_scratch()

    def test_failed_first_creation_leaves_no_file_or_scratch(self):
        with patch.object(os, "write", side_effect=OSError(errno.ENOSPC, "synthetic disk full")):
            with self.assertRaises(server.FileWriteError):
                self.tools["memory_record"]("target", "e", "n", 0)
        self.assertEqual(self.snapshot(), {})

    def test_zero_length_write_is_not_success(self):
        self.seed({"facts.jsonl": [basic(0)]})
        before = self.snapshot()
        with patch.object(os, "write", return_value=0):
            with self.assertRaises(server.FileWriteError):
                self.tools["memory_update"]("target", 1)
        self.assertEqual(self.snapshot(), before)

    def test_shared_lock_is_never_stolen_and_does_not_block_reads(self):
        self.seed({"facts.jsonl": [basic(0)]})
        lock = self.memory / ".pi-write.lock"
        lock.mkdir()
        before = self.snapshot()
        with self.assertRaises(server.MemoryBusyError):
            self.tools["memory_update"]("target", 1)
        with self.assertRaises(server.MemoryBusyError):
            self.tools["memory_record"]("other", "e", "n", 0)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 0)
        lock.rmdir()
        self.assertEqual(self.tools["memory_update"]("target", 1)["status"], "ok")
        self.no_scratch()

    def test_disappearing_writer_scratch_does_not_break_current_reads(self):
        self.seed({"facts.jsonl": [basic(0)], ".hidden/other.jsonl": [{"fact_id": "other", "value": 9}]})
        lock = self.memory / ".pi-write.lock"
        temporary = self.memory / ".pi-write-synthetic.tmp"
        lock.mkdir()
        temporary.write_bytes(b"temporary incomplete bytes")
        original = os.scandir
        removed = False

        @contextmanager
        def scan(path):
            nonlocal removed
            with original(path) as entries:
                yield entries
            if Path(path) == self.memory and not removed:
                lock.rmdir()
                temporary.unlink()
                removed = True

        with patch.object(os, "scandir", scan):
            self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 0)
        self.assertTrue(removed)
        self.assertEqual(self.tools["memory_get"]("other")["fact"]["value"], 9)
        self.no_scratch()

    def test_post_commit_lock_cleanup_warning_reports_success(self):
        self.seed({"facts.jsonl": [basic(0)]})
        lock = self.memory / ".pi-write.lock"
        original = os.rmdir

        def fail(path, *args, **kwargs):
            if Path(path) == lock:
                raise OSError(errno.EACCES, "synthetic lock cleanup failure")
            return original(path, *args, **kwargs)

        with patch.object(os, "rmdir", fail):
            result = self.tools["memory_update"]("target", 1)
        self.assertEqual(result, {"status": "ok", "fact_id": "target", "warning": "WRITE_LOCK_CLEANUP_REQUIRED"})
        lock.rmdir()
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 1)
        self.no_scratch()

    def test_external_change_observed_before_replace_is_not_overwritten(self):
        self.seed({"facts.jsonl": [basic(0)]})
        path = self.memory / "facts.jsonl"
        before, external = path.read_bytes(), (json.dumps(basic(9)) + "\n").encode("utf8")
        original = os.fsync

        def mutate(descriptor):
            original(descriptor)
            with path.open("ab") as stream:
                stream.write(external)

        with patch.object(os, "fsync", mutate):
            with self.assertRaises(server.MemoryConflictError):
                self.tools["memory_update"]("target", 1)
        self.assertEqual(path.read_bytes(), before + external)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 9)
        self.no_scratch()

    def test_unsafe_legacy_extension_refuses_without_reformatting(self):
        for content in ('[]', '[{"fact_id":"target","value":0,"history":[]}]', '{"incomplete":'):
            with self.subTest(content=content):
                path = self.memory / "facts.jsonl"
                path.write_text(content, "utf8")
                before = self.snapshot()
                with self.assertRaises(server.RecordSchemaError):
                    if content.startswith('[{'):
                        self.tools["memory_update"]("target", 1)
                    else:
                        self.tools["memory_record"]("new", "e", "n", 0)
                self.assertEqual(self.snapshot(), before)

    def test_pretty_legacy_objects_extend_without_rewriting_existing_bytes(self):
        path = self.memory / "nested/facts.jsonl"
        path.parent.mkdir()
        other = {"fact_id": "other", "value": "untouched", "unknown_extension": {"keep": True}, "history": []}
        original = (json.dumps(other, indent=2) + "\n" + json.dumps(basic(0), indent=2)).encode("utf8")
        path.write_bytes(original)
        self.tools["memory_update"]("target", 1)
        self.assertTrue(path.read_bytes().startswith(original))
        self.assertEqual(self.tools["memory_get"]("other")["fact"], other)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 1)
        self.no_scratch()

    def test_schema_error_is_retained_before_later_numeric_error(self):
        self.seed({"a.jsonl": [{**basic(0), "history": None}], "z.jsonl": '{"n":NaN}'})
        before = self.snapshot()
        with self.assertRaises(RuntimeError) as caught:
            self.tools["memory_update"]("target", 1)
        self.assertEqual(caught.exception.code, "RECORD_SCHEMA")
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Real Node/Python processes sharing ONLY an isolated synthetic JSONL store."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "mcp"))
import server


class TestCrossRuntimeWriters(unittest.TestCase):
    def setUp(self):
        # Locate without executing. No assumption that Node exists on every host.
        node = os.environ.get("PI_TEST_NODE") or shutil.which("node")
        if not node or not Path(node).is_file() or not os.access(node, os.X_OK):
            self.skipTest("Node executable not available; cross-runtime processes not validated")
        self.node = str(Path(node).absolute())
        self.temporary = tempfile.TemporaryDirectory(prefix="pi02-cross-runtime-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        for name in ("memory", "models", "machine"):
            (self.data / name).mkdir(parents=True)
        self.memory = self.data / "memory"
        self.tools = server.create_tools(self.data)
        self.node_helper = self.root / "actor.mjs"
        self.node_helper.write_text("""import {createTools,_writer} from """ + json.dumps((ROOT / "mcp/server.mjs").as_uri()) + """;
const tools=createTools({dataDir:process.argv[2]}), action=process.argv[3], value=Number(process.argv[4]);
if(action==='crash')_writer.renameSync=()=>process.exit(27);
try {
 const result=action==='record'?tools.memory_record({fact_id:'target',entity_id:'synthetic',name:'test',value:0})
  :action==='get'?tools.memory_get('target'):action==='history'?tools.memory_history({fact_id:'target'})
  :tools.memory_update({fact_id:'target',new_value:value});
 console.log(JSON.stringify({result}));
} catch(error){console.log(JSON.stringify({error:error.code??error.name}));process.exitCode=1;}
""", "utf8")
        self.python_helper = self.root / "actor.py"
        self.python_helper.write_text("""import json,sys
from pathlib import Path
sys.path.insert(0,""" + repr(str(ROOT / "mcp")) + """)
import server
tools=server.create_tools(Path(sys.argv[1]));action=sys.argv[2];value=int(sys.argv[3])
try:
 result=tools['memory_record']('target','synthetic','test',0) if action=='record' else tools['memory_get']('target') if action=='get' else tools['memory_history']('target') if action=='history' else tools['memory_update']('target',value)
 print(json.dumps({'result':result}))
except Exception as error:
 print(json.dumps({'error':getattr(error,'code',type(error).__name__)}));sys.exit(1)
""", "utf8")

    def command(self, language, action, value=0):
        if language == "node":
            return [self.node, str(self.node_helper), str(self.data), action, str(value)]
        return [sys.executable, "-B", str(self.python_helper), str(self.data), action, str(value)]

    def invoke(self, language, action, value=0, expected_exit=0):
        result = subprocess.run(self.command(language, action, value), text=True, capture_output=True, timeout=15, check=False)
        self.assertEqual(result.returncode, expected_exit, result.stderr)
        return json.loads(result.stdout)

    def test_node_and_python_read_each_others_latest_writes(self):
        self.invoke("node", "record")
        self.invoke("python", "update", 1)
        self.invoke("node", "update", 2)
        self.assertEqual(self.invoke("python", "get")["result"]["fact"]["value"], 2)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 2)
        history = self.invoke("node", "history")["result"]["history"]
        self.assertEqual([(entry["old_value"], entry["new_value"]) for entry in history], [(0, 1), (1, 2)])
        self.assertEqual(len(server._read_jsonl(self.memory / "facts.jsonl")), 3)

    def test_same_lock_blocks_both_languages_and_is_not_stolen(self):
        self.invoke("python", "record")
        path = self.memory / "facts.jsonl"
        before = path.read_bytes()
        lock = self.memory / ".pi-write.lock"
        lock.mkdir()
        for language in ("node", "python"):
            self.assertEqual(self.invoke(language, "update", 1, expected_exit=1), {"error": "WRITE_BUSY"})
            self.assertEqual(self.invoke(language, "get")["result"]["fact"]["value"], 0)
        self.assertTrue(lock.is_dir())
        self.assertEqual(path.read_bytes(), before)
        lock.rmdir()
        self.invoke("node", "update", 1)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 1)

    def test_parallel_processes_keep_every_successful_update(self):
        self.tools["memory_record"]("target", "synthetic", "test", 0)
        children = []
        try:
            for value in range(1, 13):
                language = "node" if value % 2 else "python"
                child = subprocess.Popen(self.command(language, "update", value), text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                children.append((value, child))
            successful = []
            for value, child in children:
                stdout, stderr = child.communicate(timeout=20)
                reply = json.loads(stdout)
                if child.returncode == 0:
                    self.assertEqual(reply, {"result": {"status": "ok", "fact_id": "target"}})
                    successful.append(value)
                else:
                    self.assertEqual(child.returncode, 1, stderr)
                    self.assertEqual(reply, {"error": "WRITE_BUSY"}, stderr)
            self.assertGreater(len(successful), 0)
            current = self.tools["memory_get"]("target")["fact"]
            history = current["history"]
            self.assertEqual(len(history), len(successful))
            self.assertEqual(sorted(entry["new_value"] for entry in history), sorted(successful))
            prior = 0
            for entry in history:
                self.assertEqual(entry["old_value"], prior)
                prior = entry["new_value"]
            self.assertEqual(current["value"], prior)
            self.assertEqual(len(server._read_jsonl(self.memory / "facts.jsonl")), 1 + len(successful))
            self.assertFalse(any(path.name.startswith(".pi-write") for path in self.memory.iterdir()))
        finally:
            for _, child in children:
                if child.poll() is None:
                    child.kill()
                    child.communicate(timeout=5)

    def test_abrupt_exit_before_replace_preserves_old_file_and_blocks_recovery_guess(self):
        self.tools["memory_record"]("target", "synthetic", "test", 0)
        path = self.memory / "facts.jsonl"
        before = path.read_bytes()
        crash = subprocess.run(self.command("node", "crash", 1), text=True, capture_output=True, timeout=15, check=False)
        self.assertEqual(crash.returncode, 27, crash.stderr)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.tools["memory_get"]("target")["fact"]["value"], 0)
        self.assertTrue((self.memory / ".pi-write.lock").is_dir())
        self.assertEqual(self.invoke("python", "update", 1, expected_exit=1), {"error": "WRITE_BUSY"})
        self.assertEqual(path.read_bytes(), before)
        # Teardown only removes this test's mkdtemp tree, never real runtime data.


if __name__ == "__main__":
    unittest.main(verbosity=2)

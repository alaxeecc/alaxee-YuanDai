"""PI-0.1 Data-Driven Cross-Language JSONL Read Tests.

Reads test_data.jsonl, writes content to temp files,
calls _read_jsonl, and asserts results against expected.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

# Ensure mcp directory is in sys.path for imports
root = Path(__file__).resolve().parent
mcp_root = root / 'mcp'
sys.path.insert(0, str(mcp_root))

from server import _read_jsonl


def cleanup_dir(d):
    try:
        if os.path.isdir(d):
            for entry in os.listdir(d):
                fp = os.path.join(d, entry)
                if os.path.isdir(fp):
                    import shutil
                    shutil.rmtree(fp, ignore_errors=True)
                else:
                    os.unlink(fp)
            os.rmdir(d)
    except OSError:
        pass


# Create temp directory
td = tempfile.mkdtemp(prefix='pi-0.1-dd-test-')
try:
    # Read shared test data
    td_path = root / 'test_data.jsonl'
    with open(td_path, 'r', encoding='utf-8') as f:
        cases = [json.loads(line) for line in f if line.strip()]

    print(f"Loaded {len(cases)} test cases from test_data.jsonl")

    passed = 0
    failed = 0

    for tc in cases:
        safe = tc['name'].replace(' ', '_').replace('/', '_').replace('\\', '_')
        safe = ''.join(c for c in safe if c.isalnum() or c in ('_', '-'))[:60]
        tmp_path = Path(os.path.join(td, f'{safe}.jsonl'))
        with open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(tc['content'])
        result = _read_jsonl(tmp_path)
        try:
            assert result == tc['expected'], f"result != expected for {tc['name']}"
            print(f"  PASS: {tc['name']}")
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {tc['name']}")
            print(f"    Expected: {json.dumps(tc['expected'], ensure_ascii=False)}")
            print(f"    Got:      {json.dumps(result, ensure_ascii=False)}")
            failed += 1
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    print(f"\n{passed}/{len(cases)} tests passed")
    if failed > 0:
        sys.exit(1)
finally:
    cleanup_dir(td)

#!/usr/bin/env python3
"""分析 Python _strict_decode 行为"""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("srv", Path("mcp/server.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

tests = [
    "[1 Infinity]",
    '{"a":1 NaN}',
    "broken NaN text",
    '{"a": NaN}',
    '{"a": NaN}',
    '{"message":"NaN"}',
]

print("=== _strict_decode 测试 ===")
for t in tests:
    try:
        result = mod._strict_decode(t)
        print(f"输入: {t!r}")
        print(f"  _strict_decode 成功: {result}")
    except Exception as e:
        print(f"输入: {t!r}")
        print(f"  _strict_decode 失败: {type(e).__name__} code={getattr(e, 'code', None)} msg={e}")
    print()

print("=== _read_jsonl 测试 ===")
for t in tests:
    try:
        result = mod._read_jsonl(Path("/tmp/test.txt"))
    except:
        pass
    # 用临时文件
    import tempfile
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False)
    tmp.write(t)
    tmp.close()
    try:
        result = mod._read_jsonl(Path(tmp.name))
        print(f"输入: {t!r}")
        print(f"  _read_jsonl: {result}")
    except Exception as e:
        print(f"输入: {t!r}")
        print(f"  _read_jsonl 失败: {type(e).__name__} code={getattr(e, 'code', None)}")
    print()
    import os
    os.unlink(tmp.name)

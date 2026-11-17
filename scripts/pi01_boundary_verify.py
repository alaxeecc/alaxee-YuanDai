#!/usr/bin/env python3
"""PI-0.1 定向边界验证 - Python 实现"""
import tempfile, os, importlib.util, json
from pathlib import Path

# 加载 server.py
spec = importlib.util.spec_from_file_location("srv", Path("mcp/server.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# 测试输入
tests = [
    ("[1 Infinity]", "JSON语法错误/恢复，不能是 NUMERIC_CONTRACT"),
    ('{"a":1 NaN}', "JSON语法错误/恢复，不能是 NUMERIC_CONTRACT"),
    ("broken NaN text", "普通坏数据，不能是 NUMERIC_CONTRACT"),
    ('{"a": NaN}', "必须 NUMERIC_CONTRACT"),
    ('{"message":"NaN"}', "正常解析，字符串值保持"),
    ('{"message":"Infinity"}', "正常解析，字符串值保持"),
]

tmp_dir = Path(tempfile.mkdtemp())
results = []

for i, (content, expectation) in enumerate(tests, 1):
    tmp_file = tmp_dir / f"test_{i}.jsonl"
    tmp_file.write_text(content, "utf-8")
    try:
        result = mod._read_jsonl(tmp_file)
        is_numeric_contract = False
    except Exception as e:
        is_numeric_contract = getattr(e, "code", None) == "NUMERIC_CONTRACT"
    results.append((content, expectation, is_numeric_contract, result))
    print(f"测试 {i}: {content!r}")
    print(f"  预期: {expectation}")
    if is_numeric_contract:
        print(f"  实际: NUMERIC_CONTRACT (NumericContractError)")
    else:
        print(f"  实际结果: {result}")
    print()

print("=" * 70)
print("Python 测试结果汇总:")
all_pass = True
for i, (content, expectation, is_numeric_contract, result) in enumerate(results, 1):
    # 判断
    # 预期是 NUMERIC_CONTRACT 的测试
    if "必须 NUMERIC_CONTRACT" in expectation:
        passed = is_numeric_contract
    elif "不能是 NUMERIC_CONTRACT" in expectation:
        passed = not is_numeric_contract
    else:  # 正常解析
        passed = not is_numeric_contract and isinstance(result, list) and len(result) == 1
    status = "✅ PASS" if passed else "❌ FAIL"
    if not passed:
        all_pass = False
    print(f"  [{status}] 测试 {i}: {content!r}")
    if is_numeric_contract:
        print(f"         实际: NUMERIC_CONTRACT")
    else:
        print(f"         实际结果: {result}")

print()
if all_pass:
    print("PI-0.1 最后一个边界验证: 全部通过 ✅")
else:
    print("PI-0.1 最后一个边界验证: 发现不一致 ❌")
import shutil
shutil.rmtree(tmp_dir)

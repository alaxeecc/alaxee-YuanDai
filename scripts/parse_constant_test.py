#!/usr/bin/env python3
"""深入测试 Python parse_constant 触发条件"""
import json

call_log = []

def trace_parse_constant(c):
    call_log.append(c)
    raise json.JSONDecodeError(f"Non-standard JSON constant {c!r}", "", 0)

decoder = json.JSONDecoder(parse_constant=trace_parse_constant)

tests = [
    '[1 Infinity]',
    '{"a": Infinity}',
    '{"a": NaN}',
    'Infinity',
    '1 Infinity',
    '{"a":1 NaN}',
    '{"a": -Infinity}',
]

print("=== parse_constant 触发测试 ===")
for t in tests:
    call_log.clear()
    try:
        result = decoder.decode(t)
        print(f"输入: {t!r}")
        print(f"  结果: {result}")
        print(f"  parse_constant 调用: {call_log}")
    except json.JSONDecodeError as e:
        print(f"输入: {t!r}")
        print(f"  JSONDecodeError: {e}")
        print(f"  parse_constant 调用: {call_log}")
    except Exception as e:
        print(f"输入: {t!r}")
        print(f"  其他异常: {type(e).__name__}: {e}")
        print(f"  parse_constant 调用: {call_log}")
    print()

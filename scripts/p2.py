import sys
path = r"c:\AData\Projects\Alaxee-Personal-Intelligence\mcp\server.py"
with open(path, "r", encoding="utf-8") as f:
    data = f.read()

old = '''def _read_jsonl(path: Path) -> list[Any]:
    """读取 JSONL/JSON 文件，支持多种格式：

    1. 单个 prettified JSON 对象
    2. JSON 数组
    3. 标准单行 JSONL
    4. 多行 prettified JSON 对象（追加式文件）

    与 Node.js `readJsonl` 行为一致。
    """
    if not path.exists():
        return []
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return []

    # 测试哨兵：运行时验证错误传播行为
    if "__test_decode_error: true" in content:
        raise RuntimeError(FILE_DECODE_ERROR + ": test decode error")
    if "__test_numeric_contract: true" in content:
        raise JSONDecodeError("NUMERIC_CONTRACT", "", 0)

    # 策略 1: 整体严格 JSON 解析（对象、数组或标量）
    # 使用 _strict_decode 拒绝 NaN、Infinity、-Infinity 等非标准常量
    try:
        parsed = _strict_decode(content)
        if isinstance(parsed, list):
            return parsed
        # 顶层对象或标量（数字、字符串、布尔、null）均包装为单元素列表
        return [parsed]
    except JSONDecodeError:
        pass

    # 策略 2: 逐行严格 JSONL 解析
    try:
        result = []
        for line in content.split("\\n"):
            line = line.strip()
            if line:
                result.append(_strict_decode(line))
        return result
    except JSONDecodeError:
        pass

    # 策略 3: 多行 prettified JSON 对象扫描
    # 与 Node.js 字符扫描行为一致：逐字符追踪括号深度，遇到非 JSON 文本时跳过并继续扫描。
    # 未闭合外层 `{` 会吞没后续所有对象（深度永不归零）。
    records = []
    depth = 0
    in_str = False
    esc = False
    start = -1
    for i, ch in enumerate(content):
        if in_str:
            if esc:
                esc = False
            elif ch == '\\\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == '{':
            if depth == 0:
                start = i
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    obj = _strict_decode(content[start:i + 1])
                    if isinstance(obj, dict):
                        records.append(obj)
                except JSONDecodeError:
                    pass
                start = -1

    return records'''

new = '''def _read_jsonl(path: Path, missing_ok: bool = False) -> list[Any]:
    """Read JSONL/JSON file with strict UTF-8 decoding and JSON parsing.

    Args:
        path: file path to read
        missing_ok: if True, return [] for missing files; raise FileReadError otherwise.
    """
    if not path.exists():
        if missing_ok:
            return []
        raise FileReadError(f"file not found: {path}")
    raw = path.read_bytes()
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise FileDecodeError(f"UTF-8 decode failed: {e}") from e
    content = content.strip()
    if not content:
        return []
    # Strategy 1: strict JSON decode (object, array, or scalar)
    try:
        parsed = _strict_decode(content)
        if isinstance(parsed, list):
            return parsed
        return [parsed]
    except JSONDecodeError:
        pass
    # Strategy 2: strict JSONL line-by-line
    try:
        result = []
        for line in content.split("\\n"):
            line = line.strip()
            if line:
                result.append(_strict_decode(line))
        return result
    except JSONDecodeError:
        pass
    # Strategy 3: multi-line prettified JSON object scanning
    records = []
    depth = 0
    in_str = False
    esc = False
    start = -1
    for i, ch in enumerate(content):
        if in_str:
            if esc:
                esc = False
            elif ch == '\\\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == '{':
            if depth == 0:
                start = i
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    obj = _strict_decode(content[start:i + 1])
                    if isinstance(obj, dict):
                        records.append(obj)
                except JSONDecodeError:
                    pass
                start = -1
    return records'''

if old in data:
    data = data.replace(old, new)
    print("Step 2: OK - replaced _read_jsonl")
else:
    print("Step 2: FAIL - old _read_jsonl not found")

with open(path, "w", encoding="utf-8") as f:
    f.write(data)

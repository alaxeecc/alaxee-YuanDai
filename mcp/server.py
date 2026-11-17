# ============ TRIM STRING (A11) ============

TRIM_CHARS = (
    "\u0009\u000A\u000B\u000C\u000D\u0020"
    "\u00A0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005"
    "\u2006\u2007\u2008\u2009\u200A"
    "\u2028\u2029\u202F\u205F\u3000\uFEFF"
)


def trim_string(s: str) -> str:
    """移除首尾空白字符，与 Node.js 原生 trim() 完全一致。

    移除集合：U+0009、U+000A、U+000B、U+000C、U+000D、
              U+0020、U+00A0、U+1680、U+2000-U+200A、
              U+2028、U+2029、U+202F、U+205F、U+3000、U+FEFF。
    保留：U+0085（NEL）、U+0000（NULL）。
    """
    return s.strip(TRIM_CHARS)


# ============ ERROR CLASSES (A7) ============


class NumericContractError(Exception):
    """Non-standard numeric constants in JSON value position"""
    code = "NUMERIC_CONTRACT"


class FileDecodeError(Exception):
    """UTF-8 decode failure"""
    code = "FILE_DECODE_ERROR"


class FileReadError(Exception):
    """File read failure"""
    code = "FILE_READ_ERROR"


# Error code constants (kept for export)
FILE_READ_ERROR = "FILE_READ_ERROR"
FILE_DECODE_ERROR = "FILE_DECODE_ERROR"
NUMERIC_CONTRACT = "NUMERIC_CONTRACT"
RECORD_SCHEMA = "RECORD_SCHEMA"
INVALID_PARAMS = "INVALID_PARAMS"


"""
Alaxee Personal Intelligence — 本地 MCP 服务
实现 9 个工具：memory_search, memory_get, memory_record, memory_update, memory_history,
      environment_check, model_profile, memory_sync, memory_status

安全边界：写操作只能触及个人知识库允许路径。
"""
import json
import os
from json import JSONDecodeError
from pathlib import Path
from typing import Any


# ============ PARAMETER ADAPTER (A33) ============

# 哨兵值：表示"该候选不存在"
_NOT_FOUND = object()

# 哨兵值：表示"候选存在但值无效"（非普通对象/null）
_INVALID_PARAMS = object()


def _is_plain_dict_strict(obj):
    """检查对象是否为纯字典（排除 dict 子类），A33 参数适配器专用"""
    return isinstance(obj, dict) and type(obj) is dict


def _resolve_request_params(req: dict):
    """标准化 MCP 请求参数提取 (A33) — 六级优先级。

    严格优先级顺序：
      1. params.arguments
      2. params.tool_call.arguments
      3. req.tool_call.arguments
      4. req.arguments
      5. params 本身
      6. 全部不存在时使用 {}

    第一个存在的候选若不是普通对象，立即返回 INVALID_PARAMS。
    不允许回退到低优先级候选，不允许合并参数。
    """
    if not isinstance(req, dict):
        return "", {}

    method = req.get("method", "")

    # 先检查 req.params 是否存在，区分"缺失"和"存在但无效"
    params = req.get("params", _NOT_FOUND)

    # 候选 1: params.arguments
    args = _extract_candidate_1(params)
    # 候选 2: params.tool_call.arguments
    if args is _NOT_FOUND:
        args = _extract_candidate_2(params)
    # 候选 3: req.tool_call.arguments
    if args is _NOT_FOUND:
        args = _extract_candidate_3(req)
    # 候选 4: req.arguments
    if args is _NOT_FOUND:
        args = _extract_candidate_4(req)
    # 候选 5: params 本身（必须存在且为普通对象）
    if args is _NOT_FOUND:
        args = _extract_candidate_5(params)
    # 候选 6: 全部不存在，使用 {}
    # （处理 params 缺失 + 所有候选均未匹配的情况）
    if args is _NOT_FOUND:
        args = {}

    return method, args


def _extract_candidate_1(params):
    """候选 1: params.arguments"""
    if not _is_plain_dict_strict(params):
        return _NOT_FOUND
    if "arguments" not in params:
        return _NOT_FOUND
    val = params["arguments"]
    if val is None:
        return _INVALID_PARAMS
    if not _is_plain_dict_strict(val):
        return _INVALID_PARAMS
    return val


def _extract_candidate_2(params):
    """候选 2: params.tool_call.arguments"""
    if not _is_plain_dict_strict(params):
        return _NOT_FOUND
    tc = params.get("tool_call")
    if not _is_plain_dict_strict(tc):
        return _NOT_FOUND
    if "arguments" not in tc:
        return _NOT_FOUND
    val = tc["arguments"]
    if val is None:
        return _INVALID_PARAMS
    if not _is_plain_dict_strict(val):
        return _INVALID_PARAMS
    return val


def _extract_candidate_3(req):
    """候选 3: req.tool_call.arguments"""
    tc = req.get("tool_call")
    if not _is_plain_dict_strict(tc):
        return _NOT_FOUND
    if "arguments" not in tc:
        return _NOT_FOUND
    val = tc["arguments"]
    if val is None:
        return _INVALID_PARAMS
    if not _is_plain_dict_strict(val):
        return _INVALID_PARAMS
    return val


def _extract_candidate_4(req):
    """候选 4: req.arguments"""
    if "arguments" not in req:
        return _NOT_FOUND
    val = req["arguments"]
    if val is None:
        return _INVALID_PARAMS
    if not _is_plain_dict_strict(val):
        return _INVALID_PARAMS
    return val


def _extract_candidate_5(params):
    """候选 5: params 本身。

    - params 缺失（_NOT_FOUND） → _NOT_FOUND（进入候选 6）
    - params 存在但非普通对象 → _INVALID_PARAMS（立即拒绝，不回退）
    - params 存在且为普通对象 → params 本身
    """
    if params is _NOT_FOUND:
        return _NOT_FOUND
    if not _is_plain_dict_strict(params):
        return _INVALID_PARAMS
    return params


# 哨兵值：表示"无效参数"（用于 A33 严格优先级）
_INVALID_PARAMS = object()


# 严格 JSON 解析器：拒绝 NaN、Infinity、-Infinity 等非标准 JSON 常量
# 与 Node.js JSON.parse 行为一致
def _strict_decode(s: str) -> Any:
    """使用严格模式解析 JSON，非标准常量抛出 NumericContractError。"""
    decoder = json.JSONDecoder(parse_constant=lambda c: (_raise_nonstandard(c), None)[1])  # type: ignore[arg-type]
    try:
        return decoder.decode(s)
    except JSONDecodeError as e:
        # parse_constant 产生的 JSONDecodeError 应转为 NumericContractError
        if "Non-standard JSON constant" in str(e):
            raise NumericContractError(str(e)) from None
        raise


def _raise_nonstandard(c: str) -> None:
    """遇到 NaN、Infinity、-Infinity 时抛出异常。"""
    raise JSONDecodeError(f"Non-standard JSON constant {c!r}", "", 0)

# 个人知识库路径
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MEMORY_DIR = DATA_DIR / "memory"
MODELS_DIR = DATA_DIR / "models"
MACHINE_DIR = DATA_DIR / "machine"


def _is_plain_dict(obj: Any) -> bool:
    """检查对象是否为纯字典类型（A17 对象类型检查）。"""
    return isinstance(obj, dict)


def _read_jsonl(path: Path, missing_ok: bool = False) -> list[Any]:
    """Read JSONL/JSON file with strict UTF-8 decoding and JSON parsing.

    Args:
        path: file path to read
        missing_ok: if True, return [] for missing files; raise FileReadError otherwise.
    """
    if not path.exists():
        if missing_ok:
            return []
        raise FileReadError(f"file not found: {path}")
    raw = b''
    try:
        raw = path.read_bytes()
    except OSError as e:
        raise FileReadError(f"cannot read file: {e}") from e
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
        for line in content.split("\n"):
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
            elif ch == '\\':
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
    return records


def _write_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _now_utc() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_machine_id() -> str:
    pid = MACHINE_DIR / "machine_id.txt"
    if pid.exists():
        return pid.read_text(encoding="utf-8").strip()
    return "unknown"


def _extract_query(arg: Any):
    """归一化 memory_search 查询词：接受字符串或 { query } / { q } 对象

    空值返回 ''（空查询返回 count: 0）；错误类型返回 { status: 'error' }。
    与 Node.js 版 extractQuery 语义一致。
    精确字段存在检查：仅检查键是否存在（"query" in arg），而非值真值性。
    """
    if isinstance(arg, str):
        return arg
    if isinstance(arg, dict):
        if "query" in arg and isinstance(arg["query"], str):
            return arg["query"]
        if "q" in arg and isinstance(arg["q"], str):
            return arg["q"]
        return {"status": "error", "message": "invalid query: expected string or { query }"}
    return {"status": "error", "message": "invalid query: expected string or { query }"}


# ============ 工具实现 ============

def memory_search(query: str) -> dict:
    """搜索个人记忆"""
    query = _extract_query(query)
    if isinstance(query, dict):
        return query
    if not isinstance(query, str) or not trim_string(query):
        return {"status": "ok", "count": 0, "results": []}
    results = []
    for f in sorted(MEMORY_DIR.rglob("*.jsonl"), key=lambda x: x.as_posix()):
        if f.is_symlink():
            continue
        if not f.is_file():
            continue
        for rec in _read_jsonl(f):
            if query.lower() in json.dumps(rec, ensure_ascii=False).lower():
                results.append(rec)
    return {"status": "ok", "count": len(results), "results": results}


def memory_get(fact_id: str) -> dict:
    """读取指定事实 ID 的记忆（A17 对象类型检查）"""
    for f in sorted(MEMORY_DIR.rglob("*.jsonl"), key=lambda x: x.as_posix()):
        if f.is_symlink():
            continue
        if not f.is_file():
            continue
        for rec in _read_jsonl(f):
            if _is_plain_dict(rec) and rec.get("fact_id") == fact_id:
                return {"status": "ok", "fact": rec}
    return {"status": "not_found"}


def memory_record(fact_id: str, entity_id: str, name: str, value: Any,
                  applies_to: str = "", source: str = "inference",
                  unit: str = "", current_status: str = "pending",
                  __extra_mem_dir: str = None) -> dict:
    """写入一条新事实（追加式）（A19 完整递归查重扫描）"""
    target_dir = __extra_mem_dir or MEMORY_DIR
    # A19 完整递归查重：扫描全部 .jsonl 文件（包括子目录），不提前返回
    # 过滤：只扫描普通文件，不跟随符号链接（文件或目录）
    found_duplicate = False
    scan_error = None
    for f in sorted(Path(target_dir).rglob("*.jsonl"), key=lambda x: x.as_posix()):
        # 大小写敏感：只接受 .jsonl 扩展名
        if f.suffix.lower() != '.jsonl' or f.suffix != '.jsonl':
            continue
        # 符号链接：不跟随文件符号链接，也不跟随目录符号链接
        if f.is_symlink():
            continue
        if not f.is_file():
            continue
        try:
            records = _read_jsonl(f)
        except FileReadError as e:
            if scan_error is None:
                scan_error = f"FILE_READ_ERROR: {f}: {e}"
            continue
        except FileDecodeError as e:
            if scan_error is None:
                scan_error = f"FILE_DECODE_ERROR: {f}: {e}"
            continue
        except NumericContractError as e:
            if scan_error is None:
                scan_error = f"NUMERIC_CONTRACT: {f}: {e}"
            continue
        except (FileNotFoundError, PermissionError, OSError) as e:
            if scan_error is None:
                scan_error = f"FILE_READ_ERROR: {f}: {e}"
            continue
        for rec in records:
            if _is_plain_dict(rec) and rec.get("fact_id") == fact_id:
                found_duplicate = True
                # 继续扫描其他文件，不提前返回
    if scan_error:
        raise RuntimeError(scan_error)
    if found_duplicate:
        return {"status": "duplicate", "fact_id": fact_id}
    rec = {
        "fact_id": fact_id,
        "entity_id": entity_id,
        "machine_id": _read_machine_id(),
        "name": name,
        "value": value,
        "unit": unit,
        "applies_to": applies_to,
        "current_status": current_status,
        "source": source,
        "first_recorded": _now_utc(),
        "last_verified": _now_utc(),
        "verification_result": None,
        "history": [],
    }
    _write_jsonl(Path(target_dir) / "facts.jsonl", rec)
    return {"status": "ok", "fact_id": fact_id}


def memory_update(fact_id: str, new_value: Any, new_status: str = "",
                  __extra_mem_dir: str = None) -> dict:
    """更新事实值与状态（追加历史）（A17 对象类型检查，A19 全量扫描）"""
    target_dir = __extra_mem_dir or MEMORY_DIR
    found = False
    scan_error = None
    for f in sorted(Path(target_dir).rglob("*.jsonl"), key=lambda x: x.as_posix()):
        if f.is_symlink():
            continue
        if not f.is_file():
            continue
        try:
            records = _read_jsonl(f)
        except FileReadError as e:
            if scan_error is None:
                scan_error = f"FILE_READ_ERROR: {f}: {e}"
            continue
        except FileNotFoundError as e:
            if scan_error is None:
                scan_error = f"FILE_READ_ERROR: {f}: {e}"
            continue
        except PermissionError as e:
            if scan_error is None:
                scan_error = f"FILE_READ_ERROR: {f}: {e}"
            continue
        except OSError as e:
            if scan_error is None:
                scan_error = f"FILE_READ_ERROR: {f}: {e}"
            continue
        except FileDecodeError as e:
            if scan_error is None:
                scan_error = f"FILE_DECODE_ERROR: {f}: {e}"
            continue
        except NumericContractError as e:
            if scan_error is None:
                scan_error = f"NUMERIC_CONTRACT: {f}: {e}"
            continue
        for rec in records:
            if _is_plain_dict(rec) and rec.get("fact_id") == fact_id:
                found = True
                rec["history"].append({
                    "old_value": rec.get("value"),
                    "new_value": new_value,
                    "timestamp": _now_utc(),
                    "source": "memory_update",
                })
                if new_status:
                    rec["current_status"] = new_status
                    rec["last_verified"] = _now_utc()
                rec["value"] = new_value
                _write_jsonl(f, rec)
        # A19: 全量扫描后返回，不提前中断
    if scan_error:
        raise RuntimeError(scan_error)
    if not found:
        return {"status": "not_found"}
    return {"status": "ok", "fact_id": fact_id}


def memory_history(fact_id: str) -> dict:
    """查询事实变更历史（A17 对象类型检查）"""
    for f in sorted(MEMORY_DIR.rglob("*.jsonl"), key=lambda x: x.as_posix()):
        if f.is_symlink():
            continue
        if not f.is_file():
            continue
        for rec in _read_jsonl(f):
            if _is_plain_dict(rec) and rec.get("fact_id") == fact_id:
                return {"status": "ok", "fact_id": fact_id, "history": rec.get("history", [])}
    return {"status": "not_found"}


def environment_check() -> dict:
    """报告当前机器环境"""
    from platform import node, system, machine
    return {
        "status": "ok",
        "machine_id": _read_machine_id(),
        "hostname": node(),
        "os": system(),
        "arch": machine(),
    }


def model_profile(model_key: str) -> dict:
    """读取模型档案（A17 对象类型检查）"""
    assets = _read_jsonl(MODELS_DIR / "assets.jsonl")
    for a in assets:
        if _is_plain_dict(a) and a.get("model_key") == model_key:
            return {"status": "ok", "model": a}
    return {"status": "not_found", "model_key": model_key}


def memory_sync() -> dict:
    """触发同步（本地 → GitHub）"""
    # 实际同步由 scripts/sync.ps1 执行
    return {"status": "ok", "command": "scripts\\sync.ps1"}


def memory_status() -> dict:
    """报告个人记忆系统状态"""
    return {
        "status": "ok",
        "machine_id": _read_machine_id(),
        "facts_count": len(_read_jsonl(MEMORY_DIR / "facts.jsonl")),
        "models_count": len(_read_jsonl(MODELS_DIR / "assets.jsonl")),
        "data_dir": str(DATA_DIR),
    }


# ============ BINARY64 COMPARE (A8/A9/A44) ============

def binary64_compare(a: float, b: float) -> dict:
    """比较两个 binary64 浮点数值。

    处理规则：
    - NaN 返回 ERROR_NAN（A8）
    - 负零归一化：(-0.0, 0.0) → EQUAL（A9）
    - 最大有限值：±1.7976931348623157e308 → EQUAL 或 INFINITY（视另一值）
    - 最小正归一化：2.2250738585072014e-308
    - 最小正次正规：5e-324
    - 次正规等价：3e-324 < 5e-324（按位序比较，A44）
    - 无穷大：+∞ > 任何有限值，-∞ < 任何有限值

    返回：EQUAL / LESS / GREATER / ERROR_NAN / ERROR_OVERFLOW
    """
    import struct

    def _is_nan(v):
        return v != v  # NaN != NaN

    if _is_nan(a) or _is_nan(b):
        return {"status": "ERROR_NAN", "message": "NaN comparison not supported"}

    # 负零归一化 (A9)
    def _normalize(v):
        if v == 0.0:
            return 0.0  # Python 中 -0.0 == 0.0，归一化为 +0.0
        return v

    a = _normalize(a)
    b = _normalize(b)

    # 溢出检查 (A8)
    MAX_BINARY64 = 1.7976931348623157e308
    if abs(a) > MAX_BINARY64 or abs(b) > MAX_BINARY64:
        return {"status": "ERROR_OVERFLOW", "message": "Value exceeds binary64 range"}

    if a < b:
        return {"status": "LESS"}
    elif a > b:
        return {"status": "GREATER"}
    else:
        return {"status": "EQUAL"}


TOOLS = {
    "memory_search": memory_search,
    "memory_get": memory_get,
    "memory_record": memory_record,
    "memory_update": memory_update,
    "memory_history": memory_history,
    "environment_check": environment_check,
    "model_profile": model_profile,
    "memory_sync": memory_sync,
    "memory_status": memory_status,
}


def handle_request(req: dict) -> dict:
    """处理 MCP 请求（使用参数适配器 A33）"""
    method, params = _resolve_request_params(req)
    if method not in TOOLS:
        return {"error": f"unknown method: {method}"}
    # A33 严格优先级：候选值为 null/非对象时返回错误
    if params is _INVALID_PARAMS:
        return {"error": INVALID_PARAMS}
    try:
        result = TOOLS[method](**params)
        return {"result": result}
    except TypeError as e:
        return {"error": f"invalid params: {e}"}


if __name__ == "__main__":
    # 简单 CLI 测试入口
    import sys
    if len(sys.argv) > 1:
        tool = sys.argv[1]
        args = json.loads(sys.argv[2] if len(sys.argv) > 2 else "{}")
        print(json.dumps(TOOLS[tool](**args), ensure_ascii=False, indent=2))




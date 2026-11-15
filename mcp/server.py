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


# 严格 JSON 解析器：拒绝 NaN、Infinity、-Infinity 等非标准 JSON 常量
# 与 Node.js JSON.parse 行为一致
def _strict_decode(s: str) -> Any:
    """使用严格模式解析 JSON，非标准常量抛出 JSONDecodeError。"""
    decoder = json.JSONDecoder(parse_constant=lambda c: (_raise_nonstandard(c), None)[1])  # type: ignore[arg-type]
    return decoder.decode(s)


def _raise_nonstandard(c: str) -> None:
    """遇到 NaN、Infinity、-Infinity 时抛出异常。"""
    raise JSONDecodeError(f"Non-standard JSON constant {c!r}", "", 0)

# 个人知识库路径
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MEMORY_DIR = DATA_DIR / "memory"
MODELS_DIR = DATA_DIR / "models"
MACHINE_DIR = DATA_DIR / "machine"


def _read_jsonl(path: Path) -> list[Any]:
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
        for line in content.split("\n"):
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
    """
    if isinstance(arg, str):
        return arg
    if isinstance(arg, dict):
        if isinstance(arg.get("query"), str):
            return arg["query"]
        if isinstance(arg.get("q"), str):
            return arg["q"]
        return {"status": "error", "message": "invalid query: expected string or { query }"}
    return {"status": "error", "message": "invalid query: expected string or { query }"}


# ============ 工具实现 ============

def memory_search(query: str) -> dict:
    """搜索个人记忆"""
    query = _extract_query(query)
    if isinstance(query, dict):
        return query
    if not isinstance(query, str) or not query.strip():
        return {"status": "ok", "count": 0, "results": []}
    results = []
    for f in MEMORY_DIR.rglob("*.jsonl"):
        for rec in _read_jsonl(f):
            if query.lower() in json.dumps(rec, ensure_ascii=False).lower():
                results.append(rec)
    return {"status": "ok", "count": len(results), "results": results}


def memory_get(fact_id: str) -> dict:
    """读取指定事实 ID 的记忆"""
    for f in MEMORY_DIR.rglob("*.jsonl"):
        for rec in _read_jsonl(f):
            if rec.get("fact_id") == fact_id:
                return {"status": "ok", "fact": rec}
    return {"status": "not_found"}


def memory_record(fact_id: str, entity_id: str, name: str, value: Any,
                  applies_to: str = "", source: str = "inference",
                  unit: str = "", current_status: str = "pending") -> dict:
    """写入一条新事实（追加式）"""
    # 查重：fact_id 已存在时返回 duplicate，不追加、不修改原记录
    # 并发安全：memory_get 与 _write_jsonl 之间无异步间隙，单进程内原子
    existing = memory_get(fact_id)
    if existing.get("status") == "ok":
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
    _write_jsonl(MEMORY_DIR / "facts.jsonl", rec)
    return {"status": "ok", "fact_id": fact_id}


def memory_update(fact_id: str, new_value: Any, new_status: str = "") -> dict:
    """更新事实值与状态（追加历史）"""
    for f in MEMORY_DIR.rglob("*.jsonl"):
        records = _read_jsonl(f)
        for rec in records:
            if rec.get("fact_id") == fact_id:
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
                return {"status": "ok", "fact_id": fact_id}
    return {"status": "not_found"}


def memory_history(fact_id: str) -> dict:
    """查询事实变更历史"""
    for f in MEMORY_DIR.rglob("*.jsonl"):
        for rec in _read_jsonl(f):
            if rec.get("fact_id") == fact_id:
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
    """读取模型档案"""
    assets = _read_jsonl(MODELS_DIR / "assets.jsonl")
    for a in assets:
        if a.get("model_key") == model_key:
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
    """处理 MCP 请求"""
    method = req.get("method")
    params = req.get("params", {})
    if method not in TOOLS:
        return {"error": f"unknown method: {method}"}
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


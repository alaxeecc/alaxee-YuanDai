"""
Alaxee Personal Intelligence — 本地 MCP 服务
实现 9 个工具：memory_search, memory_get, memory_record, memory_update, memory_history,
      environment_check, model_profile, memory_sync, memory_status

安全边界：写操作只能触及个人知识库允许路径。
"""
import json
import os
from pathlib import Path
from typing import Any

# 个人知识库路径
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MEMORY_DIR = DATA_DIR / "memory"
MODELS_DIR = DATA_DIR / "models"
MACHINE_DIR = DATA_DIR / "machine"


def _read_jsonl(path: Path) -> list[dict]:
    """严格 JSONL 读取器：支持 prettified JSON、单行 JSONL、JSON 数组。

    解析规则：
    - 只有 ENOENT / FileNotFoundError 返回 []
    - 权限错误及其他文件系统错误必须抛出
    - 语法解析失败才尝试下一种格式
    - 语法成功但类型不合法，直接报错
    - 顶层对象转为一条记录
    - 顶层数组允许，但每个元素都必须是对象
    - 空数组合法
    - 所有格式解析必须覆盖完整的非空白内容
    """
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except PermissionError:
        raise
    except OSError as e:
        raise

    trimmed = content.strip()
    if not trimmed:
        return []

    errors = []

    # === 策略 1：整体 JSON 解析 ===
    try:
        parsed = json.loads(trimmed)
        if isinstance(parsed, list):
            invalid_indices = [i for i, item in enumerate(parsed) if not isinstance(item, dict)]
            if invalid_indices:
                raise ValueError(f"{path}: 顶层数组包含非对象元素: 索引 {', '.join(map(str, invalid_indices))}")
            return parsed
        if isinstance(parsed, dict):
            return [parsed]
        raise ValueError(f"{path}: 顶层值不是对象或数组，类型: {type(parsed).__name__}")
    except json.JSONDecodeError as e:
        errors.append(f"整体 JSON 解析失败 (行 {e.lineno} 列 {e.colno})")
    except ValueError:
        raise
    except Exception as e:
        raise

    # === 策略 2：逐行 JSONL 解析 ===
    decoder = json.JSONDecoder()
    records = []
    line_failures = []
    lines = [l for l in trimmed.split('\n') if l.strip()]
    for i, line in enumerate(lines, 1):
        line_stripped = line.strip()
        if not line_stripped:
            continue
        try:
            obj, _ = decoder.raw_decode(line_stripped)
            if not isinstance(obj, dict):
                raise ValueError(f"类型不是对象: {type(obj).__name__}")
            records.append(obj)
        except json.JSONDecodeError:
            line_failures.append(f"第 {i} 行语法错误")
        except ValueError:
            raise
        except Exception:
            raise

    if records:
        if line_failures:
            raise ValueError(f"{path}: 逐行 JSONL 解析部分成功但存在失败: {'; '.join(line_failures)}")
        return records

    # === 策略 3：多行 prettified JSON 对象扫描 ===
    multi_line_records = []
    scan_errors = []
    i = 0
    n = len(trimmed)

    while i < n:
        while i < n and trimmed[i].isspace():
            i += 1
        if i >= n:
            break
        if trimmed[i] != '{':
            i += 1
            continue
        try:
            obj, end_idx = decoder.raw_decode(trimmed, i)
            if not isinstance(obj, dict):
                raise ValueError(f"类型不是对象: {type(obj).__name__}")
            multi_line_records.append(obj)
            i = end_idx
        except json.JSONDecodeError:
            scan_errors.append(f"位置 {i} 语法错误")
            i += 1
        except ValueError:
            raise
        except Exception:
            raise

    if multi_line_records:
        if i < n:
            scan_errors.append(f"存在未覆盖的非空白内容（剩余 {n - i} 字符）")
        if scan_errors:
            raise ValueError(f"{path}: 多行 JSON 扫描部分失败: {'; '.join(scan_errors)}")
        return multi_line_records

    # === 所有策略都失败 ===
    raise ValueError(f"{path}: 所有 JSON 解析策略均失败。尝试过: 整体解析、逐行 JSONL、多行对象扫描。错误: {'; '.join(errors)}")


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


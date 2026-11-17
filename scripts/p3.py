import sys
path = r"c:\AData\Projects\Alaxee-Personal-Intelligence\mcp\server.py"
with open(path, "r", encoding="utf-8") as f:
    data = f.read()

old = '''        try:
            records = _read_jsonl(f)
        except (FileNotFoundError, PermissionError, OSError) as e:
            scan_error = f"{FILE_READ_ERROR}: {e}"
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


def memory_update'''

new = '''        try:
            records = _read_jsonl(f)
        except FileReadError as e:
            scan_error = f"FILE_READ_ERROR: {e}"
            continue
        except FileDecodeError as e:
            if scan_error is None:
                scan_error = f"FILE_DECODE_ERROR: {e}"
            continue
        except NumericContractError as e:
            if scan_error is None:
                scan_error = f"NUMERIC_CONTRACT: {e}"
            continue
        except (FileNotFoundError, PermissionError, OSError) as e:
            scan_error = f"FILE_READ_ERROR: {e}"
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


def memory_update'''

if old in data:
    data = data.replace(old, new)
    print("Step 3a: OK - updated memory_record error handling")
else:
    print("Step 3a: FAIL")

with open(path, "w", encoding="utf-8") as f:
    f.write(data)

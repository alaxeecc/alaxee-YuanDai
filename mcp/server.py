"""Local memory tools / CLI, not a complete MCP transport.

Storage roots are trusted initialization, never request parameters. PI-0.1 retains
legacy append files and first-match reads; PI-0.2 owns version resolution and
transaction/concurrency design. See docs/verification/PI_0_1_STABILIZATION.md.
"""
import json
import math
import os
import stat
from datetime import datetime, timezone
from json import JSONDecodeError
from pathlib import Path
from typing import Any

NUMERIC_CONTRACT = "NUMERIC_CONTRACT"
RECORD_SCHEMA = "RECORD_SCHEMA"
INVALID_PARAMS = "INVALID_PARAMS"
FILE_READ_ERROR = "FILE_READ_ERROR"
FILE_DECODE_ERROR = "FILE_DECODE_ERROR"
FILE_WRITE_ERROR = "FILE_WRITE_ERROR"


class NumericContractError(Exception):
    code = NUMERIC_CONTRACT


class FileReadError(Exception):
    code = FILE_READ_ERROR


class FileDecodeError(Exception):
    code = FILE_DECODE_ERROR


class FileWriteError(Exception):
    code = FILE_WRITE_ERROR


class RecordSchemaError(Exception):
    code = RECORD_SCHEMA


class InvalidParamsError(Exception):
    code = INVALID_PARAMS


TRIM_CHARS = (
    "\u0009\u000A\u000B\u000C\u000D\u0020\u00A0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200A"
    "\u2028\u2029\u202F\u205F\u3000\uFEFF"
)
MAX_SAFE_INTEGER = 9007199254740991
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
# Compatibility constants; changing these is not a runtime configuration API.
MEMORY_DIR = DATA_DIR / "memory"
MODELS_DIR = DATA_DIR / "models"
MACHINE_DIR = DATA_DIR / "machine"
_NOT_FOUND = object()
_INVALID_PARAMS = object()


def trim_string(s: str) -> str:
    return s.strip(TRIM_CHARS)


def _is_plain_dict(obj: Any) -> bool:
    return type(obj) is dict


def _checked_number(value):
    if type(value) is int:
        valid = abs(value) <= MAX_SAFE_INTEGER
    else:
        valid = math.isfinite(value) and not (
            value.is_integer() and abs(value) > MAX_SAFE_INTEGER
        )
    if not valid:
        raise NumericContractError(
            "Expected a finite binary64 number; use strings for integers outside the safe range"
        )
    if value == 0:
        return 0
    return int(value) if type(value) is float and value.is_integer() else value


def _raise_nonstandard(token):
    raise NumericContractError(f"Non-standard JSON constant: {token}")


def _parse_integer(token):
    digits = token.lstrip("-")
    limit = str(MAX_SAFE_INTEGER)
    # Check before int(): Python 3.11's integer digit limit must not leak a
    # different ValueError for a very long, already out-of-contract JSON number.
    if len(digits) > len(limit) or (len(digits) == len(limit) and digits > limit):
        raise NumericContractError("Integer outside the safe range; use a string")
    return int(token)


def _strict_decode(text: str) -> Any:
    decoder = json.JSONDecoder(
        parse_constant=_raise_nonstandard,
        parse_int=_parse_integer,
        parse_float=lambda token: _checked_number(float(token)),
    )
    return decoder.decode(text)


def _read_text(path: Path) -> str:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise FileReadError(f"Cannot read {path}: {error}") from error
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise FileDecodeError(f"UTF-8 decode failed ({path}): {error}") from error


def _read_jsonl(path: Path, missing_ok: bool = False) -> list[Any]:
    path = Path(path)
    try:
        content = trim_string(_read_text(path))
    except FileReadError as error:
        if missing_ok and isinstance(error.__cause__, FileNotFoundError):
            return []
        raise
    if not content:
        return []
    try:
        parsed = _strict_decode(content)
        return parsed if type(parsed) is list else [parsed]
    except JSONDecodeError:
        pass
    try:
        return [_strict_decode(line) for raw in content.split("\n") if (line := trim_string(raw))]
    except JSONDecodeError:
        pass

    # Legacy recovery, not repair: an unclosed outer object consumes its suffix.
    records = []
    depth = 0
    in_string = escaped = False
    start = -1
    for i, char in enumerate(content):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "{":
            if depth == 0:
                start = i
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    obj = _strict_decode(content[start:i + 1])
                    if _is_plain_dict(obj):
                        records.append(obj)
                except JSONDecodeError:
                    pass
                start = -1
    return records


def _is_link(info):
    # On Windows also reject junctions/reparse points, including Python < 3.12.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _assert_directory(path: Path):
    try:
        info = path.lstat()
    except OSError as error:
        raise FileReadError(f"Cannot inspect directory {path}: {error}") from error
    if _is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise FileReadError(f"Expected a non-symlink directory: {path}")


def scan_jsonl_files(directory: Path) -> list[str]:
    """Explicit fail-closed traversal: pathlib.rglob may suppress access errors."""
    directory = Path(directory)
    _assert_directory(directory)
    try:
        with os.scandir(directory) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
        files = []
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            if _is_link(info):
                continue
            if stat.S_ISDIR(info.st_mode):
                files.extend(f"{entry.name}/{name}" for name in scan_jsonl_files(Path(entry.path)))
            elif stat.S_ISREG(info.st_mode) and entry.name.endswith(".jsonl"):
                files.append(entry.name)
        return sorted(files)
    except OSError as error:
        raise FileReadError(f"Cannot scan {directory}: {error}") from error


def _candidate(obj, key):
    if not _is_plain_dict(obj) or key not in obj:
        return _NOT_FOUND
    return obj[key] if _is_plain_dict(obj[key]) else _INVALID_PARAMS


def _resolve_request_params(req):
    """First existing candidate wins; invalid candidates never fall through.

    params.arguments > params.tool_call.arguments > req.tool_call.arguments >
    req.arguments > params itself > {}. An invalid params container does not
    invent a missing nested candidate; it is rejected if selected at level 5.
    """
    if not _is_plain_dict(req):
        return "", {}
    method = req.get("method")
    if method is None:
        method = ""
    params = req.get("params", _NOT_FOUND)
    candidates = (
        _candidate(params, "arguments"),
        _candidate(params.get("tool_call") if _is_plain_dict(params) else None, "arguments"),
        _candidate(req.get("tool_call"), "arguments"),
        _candidate(req, "arguments"),
    )
    for args in candidates:
        if args is not _NOT_FOUND:
            return method, args
    return method, {} if params is _NOT_FOUND else (params if _is_plain_dict(params) else _INVALID_PARAMS)


def _json_value(value, seen=None):
    if value is None or type(value) in (str, bool):
        return
    if type(value) in (int, float):
        _checked_number(value)
        return
    if type(value) not in (dict, list):
        raise InvalidParamsError("Expected a JSON value")
    seen = set() if seen is None else seen
    if id(value) in seen:
        raise InvalidParamsError("Expected an acyclic JSON value")
    seen.add(id(value))
    if type(value) is dict and any(type(key) is not str for key in value):
        raise InvalidParamsError("JSON object keys must be strings")
    for item in value.values() if type(value) is dict else value:
        _json_value(item, seen)
    seen.remove(id(value))


def _text_field(value, name, nonempty=False):
    if type(value) is not str or (nonempty and not trim_string(value)):
        raise InvalidParamsError(f"Invalid {name}")
    return value


def _now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _MemoryStore:
    def __init__(self, data_dir):
        # No reads, writes or directory creation at import/initialization time.
        self.data_dir = Path(os.path.abspath(data_dir))
        self.memory_dir = self.data_dir / "memory"

    def _files(self):
        _assert_directory(self.data_dir)
        return scan_jsonl_files(self.memory_dir)

    def _checked_file(self, path, root, allow_missing=False):
        try:
            rel = path.relative_to(root)
        except ValueError as error:
            raise FileReadError("Path outside configured storage") from error
        if ".." in rel.parts:
            raise FileReadError("Path outside configured storage")
        _assert_directory(self.data_dir)
        _assert_directory(root)
        for length in range(1, len(rel.parts)):
            _assert_directory(root.joinpath(*rel.parts[:length]))
        try:
            info = path.lstat()
        except FileNotFoundError as error:
            if allow_missing:
                return
            raise FileReadError(f"Cannot inspect {path}: {error}") from error
        except OSError as error:
            raise FileReadError(f"Cannot inspect {path}: {error}") from error
        if _is_link(info) or not stat.S_ISREG(info.st_mode):
            raise FileReadError(f"Expected a regular non-symlink file: {path}")

    def _read_memory(self, path):
        self._checked_file(path, self.memory_dir)
        return _read_jsonl(path)

    def _append(self, path, record):
        _json_value(record)
        payload = json.dumps(record, ensure_ascii=True, allow_nan=False) + "\n"
        _strict_decode(payload)
        # ASCII escapes also preserve JSON strings containing escaped lone surrogates.
        encoded = payload.encode("utf-8")
        self._checked_file(path, self.memory_dir, allow_missing=True)
        descriptor = None
        try:
            flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(path, flags | getattr(os, "O_BINARY", 0), 0o600)
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise OSError("Refusing a special file or multiply linked file")
            # A write error may have partial OS side effects. This unit guarantees
            # no write on preflight failure, not crash-safe or concurrent transactions.
            with os.fdopen(descriptor, "ab") as stream:
                descriptor = None
                stream.write(encoded)
        except OSError as error:
            raise FileWriteError(f"Cannot append {path}: {error}") from error
        finally:
            if descriptor is not None:
                os.close(descriptor)

    def _machine_id(self):
        root = self.data_dir / "machine"
        path = root / "machine_id.txt"
        try:
            path.lstat()
        except FileNotFoundError:
            return "unknown"
        except OSError as error:
            raise FileReadError(str(error)) from error
        self._checked_file(path, root)
        return trim_string(_read_text(path))

    def _model_file(self, name):
        root = self.data_dir / "models"
        path = root / name
        self._checked_file(path, root)
        return _read_jsonl(path)

    def _scan(self, fact_id, stage=False):
        duplicate = False
        selected = first_error = None
        for filename in self._files():
            path = self.memory_dir / filename
            try:
                for record in self._read_memory(path):
                    if _is_plain_dict(record) and record.get("fact_id") == fact_id:
                        duplicate = True
                        # Keep the first-match policy for PI-0.2; stage only one
                        # append, and finish ALL reads before initiating it.
                        if stage and selected is None:
                            if type(record.get("history")) is not list:
                                raise RecordSchemaError("Matched record history must be an array")
                            selected = (path, record)
            except (FileReadError, FileDecodeError, NumericContractError, RecordSchemaError, OSError) as error:
                if first_error is None:
                    first_error = (path, error)
        if first_error:
            path, error = first_error
            code = getattr(error, "code", FILE_READ_ERROR)
            wrapped = RuntimeError(f"{code}: {path}: {error}")
            wrapped.code = code
            raise wrapped from error
        return duplicate, selected

    def memory_search(self, query=_NOT_FOUND, *, q=_NOT_FOUND):
        arg = query if query is not _NOT_FOUND else q
        if type(arg) is not str:
            return {"status": "error", "message": "invalid query: expected string or { query }"}
        if not trim_string(arg):
            return {"status": "ok", "count": 0, "results": []}
        results = []
        for filename in self._files():
            for record in self._read_memory(self.memory_dir / filename):
                if arg.lower() in json.dumps(record, ensure_ascii=False, separators=(",", ":")).lower():
                    results.append(record)
        return {"status": "ok", "count": len(results), "results": results}

    def memory_get(self, fact_id):
        _text_field(fact_id, "fact_id", True)
        for filename in self._files():
            for record in self._read_memory(self.memory_dir / filename):
                if _is_plain_dict(record) and record.get("fact_id") == fact_id:
                    return {"status": "ok", "fact": record}
        return {"status": "not_found", "fact_id": fact_id}

    def memory_record(self, fact_id, entity_id, name, value, applies_to="", source="inference", unit="", current_status="pending"):
        for key, val in {"fact_id": fact_id, "entity_id": entity_id, "name": name}.items():
            _text_field(val, key, True)
        for key, val in {"applies_to": applies_to, "source": source, "unit": unit, "current_status": current_status}.items():
            _text_field(val, key)
        _json_value(value)
        duplicate, _ = self._scan(fact_id)
        if duplicate:
            return {"status": "duplicate", "fact_id": fact_id}
        self._append(self.memory_dir / "facts.jsonl", {
            "fact_id": fact_id, "entity_id": entity_id, "machine_id": self._machine_id(),
            "name": name, "value": value, "unit": unit, "applies_to": applies_to,
            "current_status": current_status, "source": source, "first_recorded": _now_utc(),
            "last_verified": _now_utc(), "verification_result": None, "history": [],
        })
        return {"status": "ok", "fact_id": fact_id}

    def memory_update(self, fact_id, new_value, new_status=""):
        _text_field(fact_id, "fact_id", True)
        _text_field(new_status, "new_status")
        _json_value(new_value)
        _, selected = self._scan(fact_id, stage=True)
        if selected is None:
            return {"status": "not_found", "fact_id": fact_id}
        path, record = selected
        updated = {**record, "value": new_value, "history": [*record["history"], {
            "old_value": record.get("value"), "new_value": new_value,
            "timestamp": _now_utc(), "source": "memory_update",
        }]}
        if new_status:
            updated["current_status"] = new_status
            updated["last_verified"] = _now_utc()
        self._append(path, updated)
        return {"status": "ok", "fact_id": fact_id}

    def memory_history(self, fact_id):
        found = self.memory_get(fact_id)
        if found["status"] == "ok":
            return {"status": "ok", "fact_id": fact_id, "history": found["fact"].get("history", [])}
        return {"status": "not_found"}

    def environment_check(self):
        from platform import node, system, machine
        return {"status": "ok", "machine_id": self._machine_id(), "hostname": node(), "os": system(), "arch": machine()}

    def model_profile(self, model_key):
        _text_field(model_key, "model_key", True)
        for record in self._model_file("assets.jsonl"):
            if _is_plain_dict(record) and record.get("model_key") == model_key:
                return {"status": "ok", "model": record}
        return {"status": "not_found", "model_key": model_key}

    def memory_sync(self):
        # Inert compatibility response. Never execute the historical script.
        return {"status": "ok", "command": "scripts\\sync.ps1"}

    def memory_status(self):
        return {"status": "ok", "machine_id": self._machine_id(),
                "facts_count": len(self._read_memory(self.memory_dir / "facts.jsonl")),
                "models_count": len(self._model_file("assets.jsonl")), "data_dir": str(self.data_dir)}


def create_tools(data_dir=DATA_DIR):
    """Trusted application/test initialization, deliberately outside tool arguments."""
    store = _MemoryStore(data_dir)
    names = ("memory_search", "memory_get", "memory_record", "memory_update", "memory_history",
             "environment_check", "model_profile", "memory_sync", "memory_status")
    return {name: getattr(store, name) for name in names}


def binary64_compare(a, b):
    """Standalone comparison utility, not a substitute for storage validation."""
    if a != a or b != b:
        return {"status": "ERROR_NAN", "message": "NaN comparison not supported"}
    if abs(a) > 1.7976931348623157e308 or abs(b) > 1.7976931348623157e308:
        return {"status": "ERROR_OVERFLOW", "message": "Value exceeds binary64 range"}
    return {"status": "LESS" if a < b else "GREATER" if a > b else "EQUAL"}


TOOLS = create_tools()
memory_search = TOOLS["memory_search"]
memory_get = TOOLS["memory_get"]
memory_record = TOOLS["memory_record"]
memory_update = TOOLS["memory_update"]
memory_history = TOOLS["memory_history"]
environment_check = TOOLS["environment_check"]
model_profile = TOOLS["model_profile"]
memory_sync = TOOLS["memory_sync"]
memory_status = TOOLS["memory_status"]


def handle_request(req, tools=None):
    tools = TOOLS if tools is None else tools
    method, params = _resolve_request_params(req)
    if params is _INVALID_PARAMS or type(method) is not str:
        return {"error": INVALID_PARAMS}
    if method not in tools:
        return {"error": f"unknown method: {method}"}
    try:
        return {"result": tools[method](**params)}
    except (InvalidParamsError, TypeError):
        return {"error": INVALID_PARAMS}


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        response = handle_request({"method": sys.argv[1], "arguments": _strict_decode(sys.argv[2] if len(sys.argv) > 2 else "{}")})
        # ASCII escapes keep every supported JSON string printable, including
        # an escaped lone surrogate and consoles with non-UTF-8 encodings.
        print(json.dumps(response.get("result", response), ensure_ascii=True, allow_nan=False, indent=2))
        if "error" in response:
            sys.exit(1)

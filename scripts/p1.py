import sys
path = r"c:\AData\Projects\Alaxee-Personal-Intelligence\mcp\server.py"
with open(path, "r", encoding="utf-8") as f:
    data = f.read()

old1 = """# ============ ERROR CODES (A7) ============

# 错误码常量
NUMERIC_CONTRACT = "NUMERIC_CONTRACT"
RECORD_SCHEMA = "RECORD_SCHEMA"
INVALID_PARAMS = "INVALID_PARAMS"
FILE_READ_ERROR = "FILE_READ_ERROR"
FILE_DECODE_ERROR = "FILE_DECODE_ERROR"

"""

new1 = """# ============ ERROR CLASSES (A7) ============


class NumericContractError(Exception):
    \"\"\"Non-standard numeric constants in JSON value position\"\"\"
    code = "NUMERIC_CONTRACT"


class FileDecodeError(Exception):
    \"\"\"UTF-8 decode failure\"\"\"
    code = "FILE_DECODE_ERROR"


class FileReadError(Exception):
    \"\"\"File read failure\"\"\"
    code = "FILE_READ_ERROR"


# Error code constants (kept for export)
NUMERIC_CONTRACT = "NUMERIC_CONTRACT"
RECORD_SCHEMA = "RECORD_SCHEMA"
INVALID_PARAMS = "INVALID_PARAMS"

"""

if old1 in data:
    data = data.replace(old1, new1)
    print("Step 1: OK")
else:
    print("Step 1: FAIL")

with open(path, "w", encoding="utf-8") as f:
    f.write(data)

import sys
path = r"c:\AData\Projects\Alaxee-Personal-Intelligence\mcp\server.py"
with open(path, "r", encoding="utf-8") as f: data = f.read()

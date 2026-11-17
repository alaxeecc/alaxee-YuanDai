#!/usr/bin/env python3
path = "mcp/server.py"
with open(path, "r", encoding="utf-8") as f:
    data = f.read()
old1 = """# ============ ERROR CODES (A7) ============

# 错误码常量
NUMERIC_CONTRACT = \"NUMERIC_CONTRACT\"
RECORD_SCHEMA = \"RECORD_SCHEMA\"
INVALID_PARAMS = \"INVALID_PARAMS\"
FILE_READ_ERROR = \"FILE_READ_ERROR\"
FILE_DECODE_ERROR = \"FILE_DECODE_ERROR\"

"""
new1 = """# ============ ERROR CLASSES (A7) ============


class NumericContractError(Exception):
    \"\"\"\u975e\u6807\u51c6\u6570\u503c\u5e38\u91cf\uFF08NaN/Infinity\uFF09\u5728 JSON \u503c\u4f4d\u7f6e\u89e6\u53d1\"\"\"
    code = \"NUMERIC_CONTRACT\"


class FileDecodeError(Exception):
    \"\"\"UTF-8 \u89e3\u7801\u5931\u8d25\"\"\"
    code = \"FILE_DECODE_ERROR\"


class FileReadError(Exception):
    \"\"\"文\u4ef6\u8bfb\u53d6\u5931\u8d25\"\"\"
    code = \"FILE_READ_ERROR\"


# \u9519\u8bef\u7801\u5e38\u91cf\uFF08\u4fdd\u7559\u5bfc\u51fa\uFF09
NUMERIC_CONTRACT = \"NUMERIC_CONTRACT\"
RECORD_SCHEMA = \"RECORD_SCHEMA\"
INVALID_PARAMS = \"INVALID_PARAMS\"

"""
if old1 in data:
    data = data.replace(old1, new1)
    print("Step 1: OK")
else:
    print("Step 1: FAIL")
open(path, "w", encoding="utf-8").write(data)

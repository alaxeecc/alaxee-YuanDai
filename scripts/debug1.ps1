import sys
path = r"c:\AData\Projects\Alaxee-Personal-Intelligence\mcp\server.py"
with open(path, "r", encoding="utf-8") as f:
    data = f.read()
old1 = \"\"\"# ============ ERROR CODES (A7) ============

# 错误码常量
NUMERIC_CONTRACT = \"NUMERIC_CONTRACT\"
RECORD_SCHEMA = \"RECORD_SCHEMA\"
INVALID_PARAMS = \"INVALID_PARAMS\"
FILE_READ_ERROR = \"FILE_READ_ERROR\"
FILE_DECODE_ERROR = \"FILE_DECODE_ERROR\"

\"\"\"
print(\"old1 length:\", len(old1))
print(\"Has old1:\", old1 in data)

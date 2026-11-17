import sys
path = r"c:\\AData\\Projects\\Alaxee-Personal-Intelligence\\mcp\\server.py"
with open(path, "r", encoding="utf-8") as f:
    data = f.read()
print("File length:", len(data))
print("Has error codes section:", "# ============ ERROR CODES (A7) ============" in data)

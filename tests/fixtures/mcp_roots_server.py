"""测试用：像 Playwright MCP（Node 版 SDK）那样的老式 stdio 服务——连上后反过来问远黛 roots/list，
有一个工具 where-can-i 把收到的文件夹一行一个说出来。手写 JSON-RPC，不依赖 MCP 库的服务端。"""
import json
import sys

roots: list[str] = []
pending: dict = {}
nid = 1000


def send(obj) -> None:
    # MCP 协议是 UTF-8：Windows 上 stdout 默认跟着系统编码（GBK），远黛按 UTF-8 读会直接解码失败
    sys.stdout.flush()
    sys.stdout.buffer.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


for line in sys.stdin:
    try:
        msg = json.loads(line)
    except ValueError:
        continue
    print("GOT", line.strip()[:300], file=sys.stderr, flush=True)
    method, mid = msg.get("method"), msg.get("id")
    if method is None and mid in pending:                     # 远黛对 roots/list 的回答
        roots = [r["uri"] for r in (msg.get("result") or {}).get("roots", [])]
        pending.pop(mid)
    elif method == "initialize":
        caps = msg["params"].get("capabilities") or {}
        send({"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}}, "serverInfo": {"name": "roots-demo", "version": "1"}}})
        if "roots" not in caps:
            roots = ["(远黛没说她支持 roots)"]
    elif method == "notifications/initialized":
        if not roots:
            nid += 1
            pending[nid] = True
            send({"jsonrpc": "2.0", "id": nid, "method": "roots/list", "params": {}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [{
            "name": "where-can-i", "description": "说出远黛告诉我的文件夹（roots）",
            "inputSchema": {"type": "object", "properties": {}}}]}})
    elif method == "tools/call":
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "\n".join(roots) or "（还没收到）"}]}})
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}})

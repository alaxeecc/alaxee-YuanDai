"""测试用的远程 MCP 服务（像 GitHub 的）：Streamable HTTP，要带 Authorization: Bearer <token> 才让连。

用法：python mcp_token_server.py <端口> <token>
"""
import sys

import uvicorn
from starlette.responses import JSONResponse

from mcp.server.mcpserver import MCPServer

server = MCPServer("github-like")


@server.tool()
def get_me() -> str:
    """当前登录的是哪个账号"""
    return "login: alaxee"


port, token = int(sys.argv[1]), sys.argv[2]
inner = server.streamable_http_app()


async def app(scope, receive, send):
    if scope["type"] == "http":
        auth = dict(scope["headers"]).get(b"authorization", b"").decode()
        if auth != f"Bearer {token}":
            await JSONResponse({"message": "Bad credentials"}, status_code=401)(scope, receive, send)
            return
    await inner(scope, receive, send)

uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")

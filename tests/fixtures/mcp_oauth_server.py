"""测试用的远程 MCP 服务，要网页登录（OAuth 2.1 + PKCE + 动态注册），像 Notion / Linear 官方的远程服务那样。

用法：python mcp_oauth_server.py <端口>
- /mcp 没带对的 Bearer 时回 401 + WWW-Authenticate（告诉客户端去哪发现授权服务）
- /.well-known/oauth-protected-resource、/.well-known/oauth-authorization-server：发现
- POST /register：动态注册；GET /authorize：直接 302 跳回 redirect_uri（假装他点了“允许”）；POST /token：换 / 续期凭证
"""
import base64
import hashlib
import secrets
import sys
from urllib.parse import urlencode

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from mcp.server.mcpserver import MCPServer

port = int(sys.argv[1])
BASE = f"http://127.0.0.1:{port}"
server = MCPServer("oauth-like")
CODES: dict[str, dict] = {}
TOKENS: set[str] = set()
if "--ui-demo" in sys.argv:
    TOKENS.add("tok_example_e2e_123")  # 同一份临时服务也供网页自检的手动接入示例使用
CLIENTS: dict[str, dict] = {}


@server.tool()
def whoami() -> str:
    """当前登录的是哪个账号"""
    return "logged in as alaxee"


async def prm(request):
    return JSONResponse({"resource": f"{BASE}/mcp", "authorization_servers": [BASE]})


async def asm(request):
    return JSONResponse({
        "issuer": BASE, "authorization_endpoint": f"{BASE}/authorize", "token_endpoint": f"{BASE}/token",
        "registration_endpoint": f"{BASE}/register", "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"]})


async def register(request):
    body = await request.json()
    cid = "client-" + secrets.token_hex(4)
    CLIENTS[cid] = body
    return JSONResponse({**body, "client_id": cid, "client_id_issued_at": 1}, status_code=201)


async def authorize(request):
    q = request.query_params
    if q.get("client_id") not in CLIENTS or q.get("redirect_uri") not in CLIENTS[q["client_id"]]["redirect_uris"]:
        return JSONResponse({"error": "invalid_client"}, status_code=400)
    code = secrets.token_hex(8)
    CODES[code] = {"challenge": q["code_challenge"], "redirect": q["redirect_uri"]}
    return RedirectResponse(q["redirect_uri"] + "?" + urlencode({"code": code, "state": q["state"]}), status_code=302)


async def token(request):
    form = await request.form()
    if form.get("grant_type") == "authorization_code":
        c = CODES.pop(form.get("code", ""), None)
        digest = base64.urlsafe_b64encode(hashlib.sha256(str(form.get("code_verifier", "")).encode()).digest()).decode().rstrip("=")
        if c is None or digest != c["challenge"]:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
    elif form.get("grant_type") != "refresh_token":
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
    at = "at-" + secrets.token_hex(8)
    TOKENS.add(at)
    return JSONResponse({"access_token": at, "token_type": "Bearer", "expires_in": 3600, "refresh_token": "rt-1"})


inner = server.streamable_http_app()          # 路径 /mcp
meta = Starlette(routes=[
    Route("/.well-known/oauth-protected-resource", prm),
    Route("/.well-known/oauth-protected-resource/mcp", prm),
    Route("/.well-known/oauth-authorization-server", asm),
    Route("/register", register, methods=["POST"]),
    Route("/authorize", authorize),
    Route("/token", token, methods=["POST"]),
])


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        await inner(scope, receive, send)
        return
    if scope["path"].startswith("/mcp"):
        auth = dict(scope["headers"]).get(b"authorization", b"").decode()
        if auth.removeprefix("Bearer ") not in TOKENS:
            await JSONResponse({"error": "invalid_token"}, status_code=401, headers={
                "WWW-Authenticate": f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource"'})(scope, receive, send)
            return
        await inner(scope, receive, send)
        return
    await meta(scope, receive, send)


uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")

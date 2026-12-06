"""测试用的 MCP 服务：告诉你它自己看到的环境变量（查她自己装的工具拿到了哪些变量）。通过 stdio 运行。"""
import os

from mcp.server.mcpserver import MCPServer

server = MCPServer("envcheck")


@server.tool()
def env(name: str) -> str:
    """返回这个环境变量的值；没有就是 <none>"""
    return os.environ.get(name, "<none>")


if __name__ == "__main__":
    server.run()

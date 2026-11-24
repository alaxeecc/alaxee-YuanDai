"""测试用的最小 MCP 服务：两个工具，一个正常、一个报错。通过 stdio 运行。"""
from mcp.server.mcpserver import MCPServer

server = MCPServer("demo")


@server.tool()
def add(a: int, b: int) -> str:
    """把两个整数相加"""
    return f"结果是 {a + b}"


@server.tool(name="fail-always")
def fail_always(reason: str = "测试") -> str:
    """总是报错，用来测试错误处理"""
    raise ValueError(f"故意失败：{reason}")


if __name__ == "__main__":
    server.run()

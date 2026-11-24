"""测试用的最小 MCP 服务：三个工具——加法、总是报错、像 UE 那样把视口截图当 base64 文字返回。通过 stdio 运行。"""
import base64
import json
import struct
import zlib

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


def _png(w: int = 64, h: int = 40) -> bytes:
    """一张小渐变图（不压缩，base64 有一万多个字符，像真的截图一样长）。"""
    raw = b"".join(b"\x00" + bytes(v for x in range(w) for v in (x * 4 % 256, y * 6 % 256, 160)) for y in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 0)) + chunk(b"IEND", b""))


@server.tool(name="viewport-shot")
def viewport_shot() -> str:
    """截一张视口图（像 UE 的 MCP 那样，图片以 base64 夹在 JSON 文字里返回）"""
    return json.dumps({"success": True, "width": 64, "height": 40,
                       "image_base64": base64.b64encode(_png()).decode()})


if __name__ == "__main__":
    server.run()

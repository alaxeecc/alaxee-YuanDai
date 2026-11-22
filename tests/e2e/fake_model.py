"""界面自检用的假模型服务（OpenAI 兼容接口），不联网、不需要 Key。

python tests/e2e/fake_model.py <端口>

- GET  /v1/models：返回一批聊天模型 + 画图/向量等其他类型
- POST /v1/chat/completions：
  - “连接测试” → 回复“你好”
  - 消息里有“读文件” → 调用 read_file 读 hello.txt
  - 消息里有“加法” → 调用 MCP 工具 demo__add(2, 3)
  - 刚收到工具结果 → 回复“工具结果：…”
  - 其他 → 回复“收到：<原话>”
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["deepseek-chat", "deepseek-reasoner", "gpt-4o", "gpt-4o-mini", "claude-sonnet-4-5",
          "gemini-2.5-pro", "gemini-2.5-flash", "qwen3-max", "kimi-k2", "glm-4.6",
          "text-embedding-3-small", "dall-e-3", "whisper-1", "flux-1-schnell"]


class Handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        out = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send({"object": "list", "data": [{"id": m} for m in MODELS]})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msgs = body["messages"]
        last = msgs[-1]
        text = last.get("content") or ""
        if last["role"] == "tool":
            msg = {"role": "assistant", "content": "工具结果：" + text[:200]}
        elif "连接测试" in text:
            msg = {"role": "assistant", "content": "你好"}
        elif "读文件" in text:
            msg = self._call("read_file", {"path": "hello.txt"})
        elif "加法" in text:
            msg = self._call("demo__add", {"a": 2, "b": 3})
        else:
            msg = {"role": "assistant", "content": "收到：" + text.split("\n")[0][:100]}
        self._send({"choices": [{"message": msg}]})

    @staticmethod
    def _call(name, args):
        return {"role": "assistant", "content": "", "tool_calls": [{
            "id": "call_1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()

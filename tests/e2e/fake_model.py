"""界面自检用的假模型服务（OpenAI 兼容接口），不联网、不需要 Key。

python tests/e2e/fake_model.py <端口>

- GET  /v1/models：返回一批聊天模型 + 画图/向量等其他类型
- POST /v1/chat/completions：
  - “连接测试” → 回复“你好”
  - 消息里有“读文件” → 调用 read_file 读 hello.txt
  - 消息里有“加法” → 调用 MCP 工具 demo__add(2, 3)
  - 消息里有“慢任务” → 等 2 秒再调用 read_file（用来测试“停止”和“继续”）
  - 刚收到工具结果 → 回复“工具结果：…”（任务里有“要修正”时先回复一份“初稿”）
  - 检查员（完成检查）→ 回答里有“初稿”判为发现问题，否则通过
  - “【独立检查发现问题】” → 回复修正后的回答
  - 其他 → 回复“收到：<原话>”
  - 模型名为 bad-key-model 时一律返回 401（模拟 Key 不对）
"""
import json
import sys
import time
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
        if body.get("model") == "bad-key-model":  # 模拟 Key 不对
            out = b'{"error": {"message": "Incorrect API key provided"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        msgs = body["messages"]
        last = msgs[-1]
        text = last.get("content") or ""
        goal = next((m.get("content") or "" for m in reversed(msgs)
                     if m["role"] == "user" and not (m.get("content") or "").startswith("【")), "")
        if msgs[0]["role"] == "system" and msgs[0]["content"].startswith("你是远黛的独立检查员"):
            final = text.split("## 远黛的最终回答")[-1]
            if "初稿" in final:
                verdict = {"verdict": "fail", "reason": "回答不完整", "problems": ["初稿不完整"]}
            else:
                verdict = {"verdict": "pass", "reason": "回答和工具结果一致", "problems": []}
            msg = {"role": "assistant", "content": json.dumps(verdict, ensure_ascii=False)}
        elif last["role"] == "user" and text.startswith("【独立检查发现问题】"):
            msg = {"role": "assistant", "content": "修正后的完整回答"}
        elif last["role"] == "tool":
            msg = {"role": "assistant", "content": ("初稿：只写了一半" if "要修正" in goal else "工具结果：" + text[:200])}
        elif "连接测试" in text:
            msg = {"role": "assistant", "content": "你好"}
        elif "慢任务" in text:
            time.sleep(2)
            msg = self._call("read_file", {"path": "hello.txt"})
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

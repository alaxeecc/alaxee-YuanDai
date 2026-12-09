"""引擎×模型搭配实测（engine_bench.py）：用假的流式端点验证测量 / 渲染逻辑"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from yuandai import engine_bench as eb


class _Fake(BaseHTTPRequestHandler):
    lines: list[bytes] = []
    fail_status: int = 0
    respond_usage = True

    def log_message(self, *_a):
        return

    def do_POST(self):
        if self.path.endswith("/chat/completions"):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if _Fake.fail_status:
                body = json.dumps({"error": {"message": "爆了"}}).encode()
                self.send_response(_Fake.fail_status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            out = []
            for i, tok in enumerate(_Fake.lines):
                delta = json.dumps({"choices": [{"delta": {"content": tok.decode()}}]}, ensure_ascii=False).encode()
                out.append(b"data: " + delta + b"\n\n")
            if _Fake.respond_usage:
                u = json.dumps({"choices": [{}], "usage": {"completion_tokens": len(_Fake.lines)}}).encode()
                out.append(b"data: " + u + b"\n\n")
            out.append(b"data: [DONE]\n\n")
            body = b"".join(out)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)


@pytest.fixture()
def fake_server():
    _Fake.lines = ["你".encode(), "好".encode(), "，".encode(), "世".encode(), "界".encode()]
    _Fake.fail_status = 0
    _Fake.respond_usage = True
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_run_one_counts_usage_and_writes_time(fake_server):
    combo = eb.Combo(name="x", base_url=fake_server + "/v1", model="fake")
    s = eb.run_one(combo, "你好", max_tokens=16)
    assert s.ok
    assert s.out_tokens == 5
    assert s.estimated is False
    assert s.write_tok_s > 0


def test_run_one_estimates_when_no_usage(fake_server):
    _Fake.respond_usage = False
    combo = eb.Combo(name="x", base_url=fake_server + "/v1", model="fake")
    s = eb.run_one(combo, "你好", max_tokens=16)
    assert s.ok
    assert s.estimated is True
    assert s.out_tokens >= 4  # 4 个汉字按 1 token；全角逗号 < 1 按 0


def test_run_one_reports_http_error(fake_server):
    _Fake.fail_status = 500
    combo = eb.Combo(name="x", base_url=fake_server + "/v1", model="fake")
    s = eb.run_one(combo, "你好", max_tokens=16)
    assert not s.ok
    assert "500" in s.err


def test_score_and_table(fake_server):
    combo = eb.Combo(name="x", base_url=fake_server + "/v1", model="fake")
    samples = [eb.run_one(combo, "你好", max_tokens=16) for _ in range(2)]
    r = eb.score(samples)
    assert r["ok"] and r["runs"] == 2
    table = eb.render_table([("x", "fake", r)], use_est=False)
    assert "写速度" in table and "x" in table


def test_load_combos_filters_and_defaults(tmp_path):
    f = tmp_path / "combos.yaml"
    f.write_text(
        "combos:\n"
        "  - name: a-对\n    base_url: http://127.0.0.1:1234/v1\n    model: m1\n"
        "  - name: b-缺模型\n    base_url: http://127.0.0.1:11434/v1\n"
        "  - name: c-选项\n    base_url: http://127.0.0.1:10100/inference/v1\n    model: m2\n"
        "    extra_body: {chat_template_kwargs: {enable_thinking: false}}\n",
        encoding="utf-8",
    )
    combos = eb.load_combos(f)
    assert [c.name for c in combos] == ["a-对", "c-选项"]
    only = eb.load_combos(f, only="选项")
    assert [c.name for c in only] == ["c-选项"]
    assert only[0].extra_body["chat_template_kwargs"]["enable_thinking"] is False


def test_list_models_reads_data_field(fake_server, monkeypatch):
    class R:
        status_code = 200

        def json(self):
            return {"data": [{"id": "alpha"}, {"id": "beta"}]}

    monkeypatch.setattr("yuandai.engine_bench.httpx.get", lambda url, timeout: R())
    assert eb.list_models("http://x/v1") == ["alpha", "beta"]

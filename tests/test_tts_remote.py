"""朗读放在服务器上（tts_remote.py）：真的 HTTPS（自签证书钉死在远黛这边）+ 密码；假的 llama-server。不联网。"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from yuandai import tts_remote  # noqa: E402
from yuandai.local_tts import LocalTTS  # noqa: E402


def _server(secret: dict, tmp: Path, slow: float = 0.0, loading: bool = False):
    """假的 llama-server：/health 公开，/tts 要密码，回 1 秒 24 kHz 的 PCM。"""
    seen: list[dict] = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self._send(503 if loading else 200, b'{"status":"ok"}')
            else:
                self._send(404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.headers.get("Authorization") != f"Bearer {secret['key']}":
                return self._send(401, b'{"error":"Invalid API Key"}')
            seen.append(body)
            if slow:
                import time
                time.sleep(slow)
            self._send(200, b"\x01\x00" * 24000, "audio/pcm;rate=24000")

    (tmp / "cert.pem").write_text(secret["cert"], encoding="utf-8")
    (tmp / "key.pem").write_text(secret["privkey"], encoding="utf-8")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp / "cert.pem", tmp / "key.pem")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def test_secret_script_and_host_cleaning():
    sec = tts_remote.new_secret()
    script = tts_remote.setup_script(sec)
    assert sec["key"] in script and sec["cert"].strip() in script and sec["privkey"].strip() in script
    assert "@" + "KEY@" not in script and "@TAG@" not in script and "@FILES@" not in script
    assert f"get VoxCPM2-Q8_0.gguf {tts_remote.FILES[0][1]}" in script
    from yuandai import local_tts as lt                          # 和本机朗读用同一套模型
    m = lt.MODELS["voxcpm2"]
    assert tts_remote.FILES == ((m["model"][0], m["model"][1]), (m["mmproj"][0], m["mmproj"][1]))
    assert m["repo"] == tts_remote.REPO
    assert "--api-key-file" in script and "--ssl-cert-file" in script and "llama-b12894" not in script.split("TAG=")[0]
    assert re.search(r"releases/download/\$TAG/llama-\$TAG-bin-ubuntu-\$ARCH\.tar\.gz", script)
    bash = shutil.which("bash")
    if bash and "system32" in bash.lower():                      # Windows 的 bash.exe 是 WSL 的入口，没装 Linux 时跑不了
        git = shutil.which("git")
        bash = next((str(b) for b in ([Path(git).resolve().parent.parent / "bin" / "bash.exe"] if git else []) if b.exists()), None)
    if bash:                                                     # 有能用的 bash（Linux / Git 自带的）才查语法
        assert subprocess.run([bash, "-n"], input=script, text=True, capture_output=True, encoding="utf-8").returncode == 0
    assert tts_remote.clean_host(" https://140.238.1.2:8443/ ") == "140.238.1.2"
    assert tts_remote.clean_host("ubuntu@140.238.1.2") == "140.238.1.2"
    assert tts_remote.clean_host("我的服务器") == ""
    assert tts_remote.call_ok({})[0] is False and tts_remote.call_ok({"rtf": 0.5})[0] is True
    assert "太慢" in tts_remote.call_ok({"rtf": 6.2})[1]


def test_pinned_https_probe_and_speed(tmp_path):
    sec = tts_remote.new_secret()
    srv, seen = _server(sec, tmp_path)
    d = {**sec, "host": "127.0.0.1", "port": srv.server_address[1]}
    try:
        assert tts_remote.probe(d) == (True, "")
        got = tts_remote.speed(d)
        assert got["audio"] == 1.0 and got["rtf"] >= 0 and seen[-1]["flow_steps"] == tts_remote.CALL_STEPS
        assert "密码不对" in tts_remote.speed({**d, "key": "wrong"})["error"]
        other = tts_remote.new_secret()                          # 别人的证书（冒充的服务器）：不认
        ok, why = tts_remote.probe({**other, "host": "127.0.0.1", "port": srv.server_address[1]})
        assert not ok and "证书对不上" in why
    finally:
        srv.shutdown()
    ok, why = tts_remote.probe(d)                                # 服务器关了
    assert not ok and "连不上" in why


def test_local_tts_uses_the_server_and_frees_the_gpu(tmp_path):
    sec = tts_remote.new_secret()
    srv, seen = _server(sec, tmp_path)
    started = []
    t = LocalTTS(tmp_path / "data", engine=lambda: None, popen=lambda *a, **k: started.append(a), background=False)
    assert not t.remote_on() and not t.downloaded("voxcpm2")
    tts_remote.save(t.root, {**sec, "host": "127.0.0.1", "port": srv.server_address[1]})
    try:
        assert t.remote_on() and t.downloaded("voxcpm2") and t.engine_ok() == (True, "") and t.reserve_mib() == 0
        t.tick("voxcpm2")
        assert started == [] and t.ready("voxcpm2")              # 不在本机开引擎；服务器在就能说
        (t.root / "voices").mkdir(parents=True, exist_ok=True)
        t.ref_path("su").write_bytes(b"RIFF" + b"\x00" * 2000)
        info = t.info("voxcpm2:su")
        assert info["ready"] and info["remote"] and info["url"].startswith("https://127.0.0.1:")
        assert info["headers"] == {"Authorization": f"Bearer {sec['key']}"}
        pcm, rate = t.speak_pcm("你好", {"seed": 1})
        assert rate == 24000 and len(pcm) == 48000

        pytest.importorskip("pipecat")
        from yuandai import voice as vc
        from yuandai.voice_pipeline import make_tts
        s = vc.VoiceSettings(tts="local", tts_voice="voxcpm2:whisper")
        r = vc.resolve(s, {}, None, t)
        assert r["tts"]["id"] == "local" and r["tts"]["remote"]
        assert vc.for_call(r, s, {}, t)["tts"]["id"] == "edge"     # 没测过速度：打电话先用 Edge
        d = tts_remote.load(t.root)
        tts_remote.save(t.root, {**d, "rtf": 0.4})
        assert vc.for_call(r, s, {}, t)["tts"]["id"] == "local"

        async def speak():
            svc = make_tts(r["tts"], lambda ev: None, call=True)  # 真的 HTTPS、只认这张证书、带密码
            out = b"".join([c async for c in svc.synthesize("我在呢。")])
            await svc.cleanup()
            return out
        assert len(asyncio.run(speak())) > 0
        assert seen[-1]["flow_steps"] <= tts_remote.CALL_STEPS and "speaker_ref_b64" in seen[-1]
    finally:
        srv.shutdown()
    t.check_remote()
    ok, why = t.voice_ready("voxcpm2:whisper")
    assert not ok and "连不上朗读服务器" in why


def test_remote_api(tmp_path):
    pytest.importorskip("pipecat")
    import httpx
    from fastapi.testclient import TestClient

    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                  environ={})
    c = TestClient(create_app(st, voice_transport=httpx.MockTransport(lambda r: httpx.Response(404))),
                   base_url="http://127.0.0.1:8765")
    if st.tts is None:
        pytest.skip("没有本机朗读")
    assert c.get("/api/voice/remote").json()["made"] is False
    assert c.post("/api/voice/remote/connect", json={"host": "1.2.3.4"}).status_code == 400   # 先生成脚本
    first = c.post("/api/voice/remote/script", json={}).json()
    again = c.post("/api/voice/remote/script", json={}).json()
    assert first["script"] == again["script"] and first["remote"]["made"]                     # 不会每次换密码
    assert c.post("/api/voice/remote/script", json={"new": True}).json()["script"] != first["script"]
    assert c.post("/api/voice/remote/connect", json={"host": "不是地址"}).status_code == 400
    sec = tts_remote.load(st.tts.root)
    srv, seen = _server(sec, tmp_path)
    try:
        d = tts_remote.load(st.tts.root)
        tts_remote.save(st.tts.root, {**d, "port": srv.server_address[1]})
        r = c.post("/api/voice/remote/connect", json={"host": "127.0.0.1"}).json()
        assert r["on"] and r["ok"] and isinstance(r["rtf"], float) and r["speed_error"] == ""
        assert "privkey" not in json.dumps(r) and sec["key"] not in json.dumps(r)
    finally:
        srv.shutdown()
    r = c.post("/api/voice/remote/off").json()
    assert not r["on"] and r["made"]


def test_remote_slow_measurement_cannot_restore_after_off(tmp_path, monkeypatch):
    import threading
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app

    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    client = TestClient(create_app(st), base_url="http://127.0.0.1:8765")
    if st.tts is None:
        pytest.skip("没有本机朗读")
    tts_remote.save(st.tts.root, {"host": "1.2.3.4", "key": "test-key", "cert": "test-cert"})
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(tts_remote, "probe", lambda *a, **kw: (True, ""))
    def slow(*a, **kw):
        entered.set()
        assert release.wait(5)
        return {"rtf": 0.5}
    monkeypatch.setattr(tts_remote, "speed", slow)
    results = []
    thread = threading.Thread(target=lambda: results.append(client.post("/api/voice/remote/speed")))
    thread.start()
    try:
        assert entered.wait(5)
        assert client.post("/api/voice/remote/off").status_code == 200
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert results[0].status_code == 409
    assert "host" not in tts_remote.load(st.tts.root)
    assert "rtf" not in tts_remote.load(st.tts.root)

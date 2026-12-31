"""Magnitude 引擎（magnitude_engine.py）：自己装（校验和、只收该有的文件、版本对得上、不开自动更新）、
模型在它那里的 ID（local:…:<12 位>）、MagProc（等它评估 / 加载、转发、记速度、卸载）。"""
from __future__ import annotations

import hashlib
import io
import json
import socket
import struct
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from yuandai import magnitude_engine as mag


@pytest.fixture(autouse=True)
def mag_home(tmp_path, monkeypatch):
    home = tmp_path / "maghome"
    monkeypatch.setenv("YUANDAI_MAGNITUDE_HOME", str(home))
    return home


def _rel(ver, assets, prerelease=False, draft=False):
    return {"tag_name": f"@magnitudedev/cli@{ver}", "prerelease": prerelease, "draft": draft, "assets": assets}


def _asset(name, data=b"x", url=None):
    return {"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
            "browser_download_url": url or f"https://github.com/magnitudedev/magnitude/releases/download/x/{name}"}


PLAT = "linux-x64-gnu"
NAME = f"magnitude-cli-only-{PLAT}.tar.gz"


def test_pick_release_takes_the_newest_stable_cli_with_this_computers_package():
    rels = [_rel("0.3.21-beta.1", [_asset(NAME)], prerelease=True),
            _rel("0.3.20", [_asset("magnitude-cli-only-windows-x64-msvc.tar.gz")]),       # 没有这台电脑的
            _rel("0.3.19", [_asset(NAME, b"abc")]),
            _rel("0.3.9", [_asset(NAME)]),
            {"tag_name": "@magnitudedev/desktop@9.9.9", "assets": [_asset(NAME)]}]
    got = mag.pick_release(rels, PLAT)
    assert got["version"] == "0.3.19" and got["size"] == 3 and got["sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert mag.pick_release([], PLAT) is None


def _tar(files: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


GOOD = {"magnitude": b"#!/bin/sh\n", "magnitude-service": b"svc", "desktop-host.node": b"n",
        "update-configuration.json": b"{}", "update-trust.json": b"{}", "LICENSE": b"Apache-2.0"}


def _install(data, ver="0.3.20", version_out=None, gpu="RTX 4070", pre=None):
    calls = {"dl": [], "run": []}

    def download(sources, target, size, sha):
        calls["dl"].append((sources, size, sha))
        assert hashlib.sha256(data).hexdigest() == sha and size == len(data)
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_bytes(data)
        return "GitHub"

    def run(cmd, timeout=60):
        calls["run"].append(cmd)
        return 0, (version_out if version_out is not None else ver) + "\n"
    rels = [_rel(ver, [_asset(NAME, data)])]
    return mag.install(rels, download, run, gpu, sources=lambda u: [u]), calls


def test_install_checks_the_package_keeps_two_versions_and_turns_off_auto_update(mag_home, monkeypatch):
    monkeypatch.setattr(mag, "platform_key", lambda: PLAT)
    monkeypatch.setattr(mag.sys, "platform", "linux")
    root = mag_home / "cli"
    for v in ("0.3.18", "0.3.19"):
        (root / v).mkdir(parents=True)
        (root / v / "magnitude").write_text("old")
    (root / "current").write_text("0.3.19\n")
    mag_home.joinpath("config.json").write_text(json.dumps({"theme": "dark", "autoDownloadUpdates": True}))
    assert mag.find_cli() == root / "0.3.19" / "magnitude"
    cli, calls = _install(_tar(GOOD))
    assert cli == root / "0.3.20" / "magnitude" and cli.is_file()
    assert sorted(p.name for p in (root / "0.3.20").iterdir()) == sorted(GOOD)
    assert (root / "current").read_text().strip() == "0.3.20" and mag.find_cli() == cli
    assert (root / "0.3.19").is_dir() and not (root / "0.3.18").exists()          # 上一版留着，更老的删了
    assert json.loads(mag_home.joinpath("config.json").read_text()) == {"theme": "dark", "autoDownloadUpdates": False}
    assert calls["run"] == [[str(root / ".staging-0.3.20" / "magnitude"), "--version"]]
    assert not list(root.glob(".staging-*")) and not list((root / ".downloads").glob("*"))
    assert mag.version_of(cli) == "0.3.20" and mag.label(cli) == "Magnitude 0.3.20"
    again, calls2 = _install(_tar(GOOD))                                            # 已经是最新：不再下
    assert again == cli and not calls2["dl"]


@pytest.mark.parametrize("files,why", [
    ({**GOOD, "evil.dll": b"x"}, "多出来的文件"),
    ({**GOOD, "sub/magnitude": b"x"}, "不对劲的路径"),
    ({k: v for k, v in GOOD.items() if k != "magnitude-service"}, "缺 magnitude-service"),
])
def test_install_refuses_unexpected_packages(mag_home, monkeypatch, files, why):
    monkeypatch.setattr(mag, "platform_key", lambda: PLAT)
    monkeypatch.setattr(mag.sys, "platform", "linux")
    with pytest.raises(RuntimeError, match=why):
        _install(_tar(files))
    assert mag.find_cli() is None and not list((mag_home / "cli").glob(".staging-*"))


def test_install_refuses_a_binary_that_reports_another_version(mag_home, monkeypatch):
    monkeypatch.setattr(mag, "platform_key", lambda: PLAT)
    monkeypatch.setattr(mag.sys, "platform", "linux")
    with pytest.raises(RuntimeError, match="不是 0.3.20"):
        _install(_tar(GOOD), version_out="0.3.18")
    assert mag.find_cli() is None


def test_install_waits_for_the_fixed_version_on_windows_amd(mag_home, monkeypatch):
    monkeypatch.setattr(mag, "platform_key", lambda: PLAT)
    monkeypatch.setattr(mag, "amd_windows", lambda gpu: "Radeon" in gpu)
    with pytest.raises(mag.NotYet, match="0.3.20"):
        _install(_tar(GOOD), ver="0.3.19", gpu="AMD Radeon RX 9060 XT")
    monkeypatch.setattr(mag.sys, "platform", "linux")
    cli, _ = _install(_tar(GOOD), ver="0.3.20", gpu="AMD Radeon RX 9060 XT")
    assert cli.is_file()


def test_windows_signature_check():
    ok = lambda cmd, timeout=60: (0, "Valid|CN=Magnitude Inc., O=Magnitude Inc.\n")   # noqa: E731
    bad = lambda cmd, timeout=60: (0, "NotSigned|\n")                                  # noqa: E731
    other = lambda cmd, timeout=60: (0, "Valid|CN=Someone Else\n")                     # noqa: E731
    assert mag._signed(ok, [Path("a.exe")]) == ""
    assert "签名不对" in mag._signed(bad, [Path("a.exe")]) and "签名不对" in mag._signed(other, [Path("a.exe")])


def test_hardware_and_family_checks():
    assert mag.gpu_ok("AMD Radeon RX 9060 XT") and mag.gpu_ok("NVIDIA GeForce RTX 3060")
    assert not mag.gpu_ok("NVIDIA GeForce GTX 1080") and not mag.gpu_ok("RTX 2080") and not mag.gpu_ok("")
    assert mag.supports("qwen4exp") and mag.supports("QWEN35MOE") and not mag.supports("llama")
    assert mag.is_magnitude("C:/x/0.3.20/magnitude.exe") and not mag.is_magnitude("C:/x/llama-server.exe")


# ---------------------------------------------------------------- 模型 ID
def _s(x: str) -> bytes:
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def _gguf(path: Path, align=None, tensors=2, data=b"", name="Qwen4-35B-A3B") -> int:
    kv = [(_s("general.name") + struct.pack("<I", 8) + _s(name)),
          (_s("tokenizer.ggml.tokens") + struct.pack("<I", 9) + struct.pack("<IQ", 8, 3) + _s("a") + _s("bb") + _s("ccc")),
          (_s("x.scores") + struct.pack("<I", 9) + struct.pack("<IQ", 6, 4) + b"\0" * 16)]
    if align:
        kv.append(_s("general.alignment") + struct.pack("<I", 4) + struct.pack("<I", align))
    out = b"GGUF" + struct.pack("<IQQ", 3, tensors, len(kv)) + b"".join(kv)
    for i in range(tensors):
        out += _s(f"blk.{i}.w") + struct.pack("<I", 2) + struct.pack("<QQ", 4, 4) + struct.pack("<IQ", 0, 0)
    a = align or 32
    end = (len(out) + a - 1) // a * a
    path.write_bytes(out + b"\0" * (end - len(out)) + data)
    return end


def _reference(path: Path, header: int) -> str:
    raw = path.read_bytes()
    n = len(raw)
    first = min(n - header, mag.CONTENT_SAMPLE)
    last = max(n - mag.CONTENT_SAMPLE, header + first)
    return hashlib.sha256(raw[:header] + raw[header:header + first] + raw[last:] + n.to_bytes(8, "little")).hexdigest()


@pytest.mark.parametrize("align,size", [(None, 100), (64, 3 * 1024 * 1024 + 7), (None, 1024 * 1024 + 3)])
def test_local_hash_follows_magnitudes_content_sample(tmp_path, align, size):
    data = bytes((i * 7) % 251 for i in range(size))
    a, b = tmp_path / "m-00001-of-00002.gguf", tmp_path / "m-00002-of-00002.gguf"
    ha, hb = _gguf(a, align, data=data), _gguf(b, align, tensors=1, data=data[::-1])
    with open(a, "rb") as f:
        assert mag._data_offset(f) == ha and ha % (align or 32) == 0
    sa, sb = mag.content_sample(a), mag.content_sample(b)
    assert sa == _reference(a, ha) and sb == _reference(b, hb)
    want = hashlib.sha256(f"{sa}\n{sb}\n".encode()).hexdigest()[:12]
    assert mag.local_hash([a, b]) == want and mag.local_hash([b, a]) != want


def test_ctx_rungs():
    assert mag.ctx_rung(0) == "32k" and mag.ctx_rung(20000) == "32k" and mag.ctx_rung(32768) == "32k"
    assert mag.ctx_rung(32769) == "48k" and mag.ctx_rung(131072) == "128k" and mag.ctx_rung(10 ** 7) == "1m"


def test_find_entry_and_problems():
    listing = {"models": [{"modelId": "local:qwen4-q4_k_m:abcdef012345", "storageBytes": 10},
                          {"modelId": "local:other:999999999999", "storageBytes": 20}],
               "hidden": [{"modelId": "local:flash:111111111111"}],
               "unsupported": [{"path": "/m/old.gguf", "reasons": [{"message": "llama is not a supported family"}]}]}
    assert mag.find_entry(listing, "abcdef012345")[0] == "ok"
    assert mag.find_entry(listing, mid="local:other:999999999999")[1]["storageBytes"] == 20
    assert mag.find_entry(listing, "111111111111")[0] == "hidden"
    kind, e = mag.find_entry(listing, "nope", path="/m/old.gguf")
    assert kind == "unsupported" and "not a supported family" in mag.unsupported_text(e)
    assert mag.find_entry(listing, "nope", size=20)[1]["modelId"].endswith("999999999999")
    assert mag.find_entry(listing, "nope", size=30) == ("", {})
    assert "放不下" in mag.serving_problem({"servingState": {"_tag": "Assessed", "assessment": {"_tag": "DoesNotFit",
                                                                                              "deficitBytes": 2 << 30}}})
    assert mag.serving_problem({"servingState": {"_tag": "Assessed", "assessment": {"_tag": "Fits"}}}) == ""
    assert mag.parse_json('warning: x\n{"models": []}\n') == {"models": []}


# ---------------------------------------------------------------- MagProc：假的 Magnitude 服务 + 假的 CLI
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeMagnitude:
    """假的 magnitude serve（/health、/inference/v1/chat/completions）和 CLI（models list / load / stop……）。"""

    def __init__(self, mid: str, assess_after=1, load_after=1, fail_load="", list_gate=None):
        self.mid, self.assess_after, self.load_after, self.fail_load = mid, assess_after, load_after, fail_load
        self.list_gate = list_gate
        self.cli_calls: list[list[str]] = []
        self.bodies: list[dict] = []
        self.lists = 0
        self.loaded_at = None
        self.port = _free_port()
        self.server = None

    def start(self):
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                return

            def do_GET(self):
                code = 200 if self.path == "/health" else 404
                self.send_response(code)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.bodies.append(body)
                t = {"prompt_n": 900, "prompt_ms": 2000.0, "prompt_per_second": 450.0, "predicted_n": 64, "predicted_ms": 2976.7,
                     "predicted_per_second": 21.5}
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for d in ({"choices": [{"delta": {"content": "你"}}]},
                              {"choices": [{"delta": {"content": "好"}}], "timings": t}):
                        self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                    return
                out = json.dumps({"model": body.get("model"), "choices": [{"message": {"content": "好"}}],
                                  "timings": t}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def run(self, cmd, timeout=120):
        args = cmd[1:]
        self.cli_calls.append(args)
        if args[:2] == ["models", "list"]:
            if self.list_gate is not None:
                self.list_gate.wait()
            self.lists += 1
            entry = {"modelId": self.mid, "storageBytes": 1, "drafterPending": False,
                     "servingState": {"_tag": "Assessed", "assessment": {"_tag": "Fits"}} if self.lists > self.assess_after
                     else {"_tag": "Assessing"},
                     "acquisitionState": {"residencyState": {"_tag": "Unloaded"}}}
            if self.loaded_at is not None:
                n = self.lists - self.loaded_at
                if self.fail_load:
                    entry["acquisitionState"]["residencyState"] = {"_tag": "Failed", "failure": {"message": self.fail_load}}
                elif n >= self.load_after:
                    entry["acquisitionState"]["residencyState"] = {
                        "_tag": "Ready", "allocation": {"contextWindowTokens": 49152, "memoryDomains": []}}
                else:
                    entry["acquisitionState"]["residencyState"] = {"_tag": "Loading", "stage": "x", "fraction": 0.4}
            return 0, json.dumps({"initializing": False, "models": [entry], "unsupported": [], "hidden": []})
        if args[:2] == ["models", "load"]:
            self.loaded_at = self.lists
            return 0, "{}"
        return 0, "{}"


class _Popen:
    def __init__(self, fake: FakeMagnitude):
        self.fake, self.calls = fake, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        self.fake.start()                          # “magnitude serve” 开起来了
        fake = self.fake

        class P:
            pid, returncode = 777, None

            def poll(self):
                return self.returncode

            def terminate(self):
                self.returncode = 0
                fake.stop()
        return P()


def _wait(cond, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(mag.MagProc, "_sleep", lambda self, s: self._stop.wait(min(s, 0.05)))


def _model(tmp_path) -> Path:
    p = tmp_path / "models" / "Flash.gguf"
    p.parent.mkdir(parents=True, exist_ok=True)
    _gguf(p, data=b"w" * 4096)
    return p


def test_magproc_starts_serve_loads_the_model_and_forwards(tmp_path, fast):
    model = _model(tmp_path)
    mid = "local:qwen4-q4_k_m:" + mag.local_hash([model])
    list_gate = threading.Event()
    fake = FakeMagnitude(mid, assess_after=2, load_after=2, list_gate=list_gate)
    popen = _Popen(fake)
    log = open(tmp_path / "brain.log", "w", encoding="utf-8")
    port, killed = _free_port(), []
    p = mag.MagProc("/x/0.3.20/magnitude", str(model), port, 40000, True, log, popen, fake.run,
                    upstream=f"http://127.0.0.1:{fake.port}", killer=killed.append)
    try:
        assert popen.calls == [["/x/0.3.20/magnitude", "serve"]] and p.pid == 777
        assert httpx.get(f"http://127.0.0.1:{port}/health").status_code == 503     # 还在评估 / 加载
        list_gate.set()
        assert _wait(lambda: p.ready), p.why
        assert p.poll() is None and p.mid == mid and p.ctx_used == 49152 and p.mtp_used
        calls = fake.cli_calls
        assert ["models", "folders", "add", str(model.parent)] in calls
        assert ["models", "drafter", mid, "auto"] in calls and ["models", "context", mid, "48k"] in calls
        assert ["models", "load", mid] in calls
        assert httpx.get(f"http://127.0.0.1:{port}/health").status_code == 200
        r = httpx.post(f"http://127.0.0.1:{port}/v1/chat/completions",
                       json={"model": "yuandai-brain", "messages": [{"role": "user", "content": "hi"}]})
        assert r.status_code == 200 and r.json()["model"] == mid and fake.bodies[-1]["model"] == mid
        with httpx.stream("POST", f"http://127.0.0.1:{port}/v1/chat/completions",
                          json={"model": "yuandai-brain", "stream": True, "messages": []}) as s:
            text = "".join(s.iter_text())
        assert "\\u4f60" in text and "[DONE]" in text
        log.flush()
        got = (tmp_path / "brain.log").read_text(encoding="utf-8")
        assert got.count("       eval time = 2976.70 ms / 64 tokens") == 2, got      # 不流式、流式各记一次（_note_live 认）
    finally:
        list_gate.set()
        p.terminate()
        log.close()
    assert ["models", "stop", mid] in fake.cli_calls and killed == [777]
    assert p.poll() is not None


def test_magproc_reuses_a_running_service_and_reports_failures(tmp_path, fast):
    model = _model(tmp_path)
    mid = "local:x:" + mag.local_hash([model])
    fake = FakeMagnitude(mid, fail_load="Blocked: not enough memory").start()
    popen = _Popen(fake)
    log = open(tmp_path / "brain.log", "w", encoding="utf-8")
    p = mag.MagProc("/x/magnitude", str(model), _free_port(), 0, False, log, popen, fake.run,
                    upstream=f"http://127.0.0.1:{fake.port}")
    try:
        assert not popen.calls and p.launcher is None                              # 已经开着（桌面版）：不再开一个
        assert _wait(lambda: p.poll() is not None)
        assert "not enough memory" in p.why and not p.served
        assert ["models", "drafter", mid, "none"] in fake.cli_calls
    finally:
        p.terminate()
        fake.stop()
        log.close()


def test_magproc_says_why_when_the_file_is_unsupported(tmp_path, fast):
    model = _model(tmp_path)
    fake = FakeMagnitude("local:x:000000000000").start()

    def run(cmd, timeout=120):
        if cmd[1:3] == ["models", "list"]:
            return 0, json.dumps({"models": [], "hidden": [], "unsupported": [
                {"path": str(model), "reasons": [{"message": "unsupported quantization IQ1_S"}]}]})
        return 0, "{}"
    log = open(tmp_path / "brain.log", "w", encoding="utf-8")
    p = mag.MagProc("/x/magnitude", str(model), _free_port(), 0, False, log, _Popen(fake), run,
                    upstream=f"http://127.0.0.1:{fake.port}")
    try:
        assert _wait(lambda: p.poll() is not None)
        assert "IQ1_S" in p.why
    finally:
        p.terminate()
        fake.stop()
        log.close()

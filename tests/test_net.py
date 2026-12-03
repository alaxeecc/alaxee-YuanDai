"""上网（net.py）：自己找代理、国内直连国外走代理、连不上换路，下载比速度 / 分块 / 接着下 / 核对。"""
import hashlib
import threading

import httpx
import pytest

from yuandai import net


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(net, "RETRY_PAUSE", 0)


def make(env=None, ports=(), reg=""):
    n = net.Net(environ=env or {}, probe=lambda p: p in ports, registry=lambda: reg)
    return n


# ---------------------------------------------------------------- 找代理
def test_finds_clash_on_its_port_without_system_proxy():
    n = make(ports=(7890,))
    f = n.detect()
    assert f.url == "http://127.0.0.1:7890" and "Clash" in f.source


def test_env_then_windows_system_proxy_win_over_port_scan():
    assert make({"HTTPS_PROXY": "127.0.0.1:1234"}, ports=(1234, 7890)).detect().url == "http://127.0.0.1:1234"
    assert make(reg="http://127.0.0.1:7897", ports=(7890,)).detect().source == "Windows 系统代理"


def test_env_proxy_on_a_dead_local_port_is_ignored_and_not_passed_down():
    """他把终端代理写成了用户环境变量（127.0.0.1:7890）。哪天 Clash 没开：她不该照着死端口连，
    她开的子程序、跑的命令也不该继承它（12-03）。"""
    env = {k: "http://127.0.0.1:7890" for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
    n = make(env)                                                   # 7890 没开
    assert n.proxy() == "" and n.route("https://huggingface.co") is None
    n.mode = "off"                                                  # 别去试国外源（这里没网）
    sub = n.subprocess_env()
    assert all(sub[k] == "" for k in env)
    n2 = make(env, ports=(7897,))                                   # 换了个端口开着的：用开着的
    assert n2.proxy() == "http://127.0.0.1:7897"
    assert n2.subprocess_env()["HTTPS_PROXY"] == "http://127.0.0.1:7897"
    n3 = make(env, ports=(7890,))                                   # Clash 开着：照旧用环境变量
    assert n3.detect().source == "环境变量 HTTPS_PROXY" and n3.dead_env == []
    assert make({"HTTPS_PROXY": "http://proxy.corp.example:8080"}).proxy() == "http://proxy.corp.example:8080"


def test_commands_she_runs_drop_the_dead_env_proxy(monkeypatch):
    from yuandai import tools
    monkeypatch.setattr(net.NET, "dead_env", ["HTTPS_PROXY"])
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    assert "HTTPS_PROXY" not in tools.command_env()
    monkeypatch.setattr(net.NET, "dead_env", [])
    assert tools.command_env()["HTTPS_PROXY"] == "http://127.0.0.1:7890"


def test_nothing_found_means_direct_and_off_means_off():
    assert make().proxy() == ""
    n = make(ports=(7890,))
    n.configure("off")
    assert n.proxy() == "" and n.route("https://huggingface.co") is None
    n.configure("manual", "127.0.0.1:8080")
    assert n.proxy() == "http://127.0.0.1:8080" and n.status()["source"] == "你填的"


def test_socks_env_is_skipped():
    assert make({"ALL_PROXY": "socks5://127.0.0.1:7891"}, ports=(7890,)).proxy() == "http://127.0.0.1:7890"


# ---------------------------------------------------------------- 走哪条路
def test_domestic_and_local_go_direct_foreign_goes_through_proxy():
    n = make(ports=(7890,))
    p = "http://127.0.0.1:7890"
    assert n.route("https://api.deepseek.com/v1") is None
    assert n.route("https://open.bigmodel.cn/api/paas/v4") is None
    assert n.route("https://modelscope.cn/models/x") is None
    assert n.route("http://127.0.0.1:8091/v1") is None
    assert n.route("http://192.168.1.5:1234/v1") is None
    assert n.route("http://localhost:11434") is None
    assert n.route("https://huggingface.co/x") == p
    assert n.route("https://api.github.com/repos") == p
    assert n.route("https://api.openai.com/v1") == p


def test_failed_route_flips_and_is_remembered():
    n = make(ports=(7890,))
    url = "https://api.deepseek.com/v1"
    assert n.failed(url, None) == "http://127.0.0.1:7890"
    assert n.route(url) == "http://127.0.0.1:7890"                      # 记住了：这个网站改走代理
    assert n.failed("https://huggingface.co", "http://127.0.0.1:7890") is None
    assert n.route("https://huggingface.co/x") is None


def test_request_retries_the_other_way():
    n = make(ports=(7890,))
    calls = []
    real = n.client

    def client(url="", via=True, **kw):
        calls.append(via)
        if via:          # 代理这条不通
            kw["transport"] = httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("x")))
        else:
            kw["transport"] = httpx.MockTransport(lambda r: httpx.Response(200, text="ok"))
        return real(url, via=via, **kw)
    n.client = client
    assert n.get("https://huggingface.co/api").text == "ok"
    assert calls == ["http://127.0.0.1:7890", None]


def test_subprocess_env_tells_npx_about_the_proxy():
    env = make(ports=(7890,)).subprocess_env()
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:7890" and "deepseek.com" in env["NO_PROXY"]
    n = make()
    n.reachable = lambda url, timeout=4: False                            # 没代理、国外源连不上：换国内源
    env = n.subprocess_env()
    assert env["npm_config_registry"] == "https://registry.npmmirror.com" and "tsinghua" in env["UV_DEFAULT_INDEX"]


def test_real_proxy_probe_talks_connect(tmp_path):
    import socket
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        c, _ = srv.accept()
        c.recv(256)
        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        c.close()
    threading.Thread(target=serve, daemon=True).start()
    assert net.probe_port(port)
    srv.close()
    assert not net.probe_port(port)


# ---------------------------------------------------------------- 下载
def ranged(body, req, slow=False):
    rng = req.headers.get("range")
    if not rng:
        return httpx.Response(200, content=body)
    a, _, b = rng.removeprefix("bytes=").partition("-")
    a, b = int(a), min(int(b) if b else len(body) - 1, len(body) - 1)
    return httpx.Response(206, content=body[a:b + 1], headers={"content-range": f"bytes {a}-{b}/{len(body)}"})


BODY = bytes(range(256)) * 400            # 100KB


def test_download_picks_a_working_source_and_checks_sha(tmp_path):
    seen = []

    def handler(req):
        seen.append((req.url.host, req.headers.get("range")))
        if req.url.host == "dead.example":
            raise httpx.ConnectError("blocked")
        if req.url.host == "bad.example":
            return httpx.Response(200, content=b"<html>rate limited</html>")
        return ranged(BODY, req)
    srcs = [net.Source("死的", "https://dead.example/f"), net.Source("坏的", "https://bad.example/f"),
            net.Source("好的", "https://good.example/f")]
    target = tmp_path / "f.bin"
    used = net.download(srcs, target, size=len(BODY), sha256=hashlib.sha256(BODY).hexdigest(),
                        transport=httpx.MockTransport(handler), piece=16 * 1024, workers=3)
    assert used == "好的" and target.read_bytes() == BODY
    assert not (tmp_path / "f.bin.part").exists() and not (tmp_path / "f.bin.part.json").exists()
    ranges = [r for h, r in seen if h == "good.example"]
    assert len(ranges) >= 7                                              # 分块几路下


def test_download_switches_source_when_one_breaks_midway(tmp_path):
    count = {"a": 0}

    def handler(req):
        if req.url.host == "a.example":
            count["a"] += 1
            if count["a"] > 2:                                           # 试速度那次之后开始出错
                return httpx.Response(503)
        return ranged(BODY, req)
    srcs = [net.Source("A", "https://a.example/f"), net.Source("B", "https://b.example/f")]
    target = tmp_path / "f.bin"
    net.download(srcs, target, size=len(BODY), transport=httpx.MockTransport(handler), piece=8 * 1024, workers=2)
    assert target.read_bytes() == BODY


def test_download_resumes_from_saved_pieces(tmp_path):
    target = tmp_path / "f.bin"
    piece = 16 * 1024
    fail = {"on": True}
    asked = []

    def handler(req):
        rng = req.headers.get("range", "")
        asked.append(rng)
        start = int(rng.removeprefix("bytes=").split("-")[0] or 0)
        if fail["on"] and start >= 3 * piece:
            raise httpx.ReadError("net down")
        return ranged(BODY, req)
    with pytest.raises(net.DownloadError, match="下次会接着下"):
        net.download([net.Source("S", "https://s.example/f")], target, size=len(BODY),
                     transport=httpx.MockTransport(handler), piece=piece, workers=1)
    assert (tmp_path / "f.bin.part.json").exists()
    fail["on"] = False
    asked.clear()
    net.download([net.Source("S", "https://s.example/f")], target, size=len(BODY),
                 transport=httpx.MockTransport(handler), piece=piece, workers=1)
    assert target.read_bytes() == BODY
    assert f"bytes=0-{piece - 1}" not in asked                         # 前面下好的块没再下


def test_download_resumes_an_old_single_stream_part(tmp_path):
    target = tmp_path / "f.bin"
    (tmp_path / "f.bin.part").write_bytes(BODY[:40 * 1024])            # 以前的版本一个连接下了 40KB
    asked = []

    def handler(req):
        asked.append(req.headers.get("range"))
        return ranged(BODY, req)
    net.download([net.Source("S", "https://s.example/f")], target, size=len(BODY),
                 transport=httpx.MockTransport(handler), piece=16 * 1024, workers=1)
    assert target.read_bytes() == BODY and "bytes=0-16383" not in asked[1:]


def test_bad_checksum_deletes_and_says_so(tmp_path):
    target = tmp_path / "f.bin"
    with pytest.raises(net.DownloadError, match="下坏了"):
        net.download([net.Source("S", "https://s.example/f")], target, size=len(BODY), sha256="0" * 64,
                     transport=httpx.MockTransport(lambda r: ranged(BODY, r)), piece=32 * 1024)
    assert not target.exists() and not (tmp_path / "f.bin.part").exists()


def test_all_sources_dead_explains_in_plain_words(tmp_path):
    def handler(req):
        raise httpx.ConnectError("x")
    with pytest.raises(net.DownloadError) as e:
        net.download(net.github_sources("https://github.com/a/b/releases/download/x/f.zip", make()),
                     tmp_path / "f.zip", size=10, transport=httpx.MockTransport(handler))
    assert "Clash" in str(e.value) and "TUN" in str(e.value) and "gh-proxy.com" in str(e.value)


def test_no_range_support_falls_back_to_one_stream(tmp_path):
    target = tmp_path / "f.bin"
    net.download([net.Source("S", "https://s.example/f")], target, size=len(BODY),
                 transport=httpx.MockTransport(lambda r: httpx.Response(200, content=BODY)))
    assert target.read_bytes() == BODY


def test_github_sources_include_proxy_and_accelerators():
    srcs = net.github_sources("https://github.com/x.zip", make(ports=(7890,)))
    labels = [s.label for s in srcs]
    assert labels[0] == "GitHub" and srcs[1].proxy == "http://127.0.0.1:7890"
    assert any(s.url == "https://gh-proxy.com/https://github.com/x.zip" for s in srcs)


def test_check_times_direct_and_proxy():
    n = make()
    rows = n.check(sites=[("DeepSeek", "https://api.deepseek.com"), ("GitHub", "https://github.com")],
                   transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    assert rows[0]["domestic"] and rows[0]["direct"] is not None and rows[1]["proxy"] is None


def test_stale_detection_refreshes_in_background():
    import time
    ports = set()
    n = net.Net(environ={}, probe=lambda p: p in ports, registry=lambda: "")
    assert n.proxy() == ""
    ports.add(7890)                                                     # 他后来开了 Clash
    n._found_at = time.time() - net.DETECT_EVERY - 1
    assert n.proxy() == ""                                              # 这一次不干等，先用上次的
    deadline = time.time() + 3
    while n._found.url == "" and time.time() < deadline:
        time.sleep(0.02)
    assert n.proxy() == "http://127.0.0.1:7890"

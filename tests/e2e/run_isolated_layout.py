"""Run the UI layout regression against a disposable local-only fixture.

Install project Python dependencies, run `npm ci` in tests/e2e, then:
    CHROME_PATH=/path/to/chrome python tests/e2e/run_isolated_layout.py
Optional UI_WIDTHS and UI_HEIGHT select viewports; browser-specific runtime
libraries may be provided via LD_LIBRARY_PATH. Never point this at real data.
The socket guard covers this Python process, not arbitrary child processes or
native libraries; it is not a substitute for OS-level network isolation.
"""
from __future__ import annotations

import hmac
import http.client
import json
import os
from pathlib import Path
from starlette.requests import Request
import secrets
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve()


def child_environment(root: Path, token: str, port: int) -> dict[str, str]:
    # Do not inherit API keys, account data locations, proxy settings or the
    # user's application configuration. The absolute Python paths are for deps.
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL", "LD_LIBRARY_PATH", "NODE_PATH", "CHROME_PATH", "UI_WIDTHS", "UI_HEIGHT", "UI_AUDIT_SCAN", "UI_AUDIT_EMPTY") if k in os.environ}
    if os.name == "nt":  # Edge 定位安装目录；用户目录和浏览器配置仍指向临时副本。
        env.update({k: os.environ[k] for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "SYSTEMDRIVE",
                                               "COMSPEC", "PUBLIC", "PROCESSOR_ARCHITECTURE", "PATHEXT") if k in os.environ})
    local, roaming = root / "home/AppData/Local", root / "home/AppData/Roaming"
    for folder in (local, roaming):
        folder.mkdir(parents=True, exist_ok=True)
    env.update({"HOME": str(root / "home"), "USERPROFILE": str(root / "home"),
                "TEMP": str(root), "TMP": str(root), "TMPDIR": str(root),
                "LOCALAPPDATA": str(local), "APPDATA": str(roaming),
                "XDG_CONFIG_HOME": str(root / "xdg-config"), "XDG_DATA_HOME": str(root / "xdg-data"),
                "YUANDAI_HOME": str(root / "yuandai"), "YUANDAI_BACKUP_DIR": str(root / "backup"),
                "YUANDAI_NO_PY_HOOK": "1", "YUANDAI_NO_BROWSER": "1", "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPATH": os.pathsep.join([str(ROOT), *(p for p in sys.path if p and Path(p).is_absolute())]),
                "UI_AUDIT_TOKEN": token, "UI_AUDIT_PORT": str(port)})
    return env


def serve() -> None:
    token, port = os.environ["UI_AUDIT_TOKEN"], int(os.environ["UI_AUDIT_PORT"])
    home = Path(os.environ["YUANDAI_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    work = home / "work"
    work.mkdir()
    config = home / "fixture.json"  # JSON is valid YAML; never read repository config.yaml.
    config.write_text(json.dumps({"working_dir": str(work), "data_dir": str(home / "data"),
                                  "permissions": {"allow_shell": False, "allow_skill_scripts": False}}), encoding="utf-8")
    (home / "skills").mkdir()

    real_connect, real_connect_ex, real_dns = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def permitted(address):
        return isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1", "localhost") and address[1] == port

    def connect(fn, sock, address):
        # Windows 通过本机临时端口模拟 socketpair，asyncio 建事件循环时要用。
        if sys.platform == "win32" and sys._getframe(2).f_code is getattr(socket.socketpair, "__code__", None):
            return fn(sock, address)
        if not permitted(address):
            raise OSError("UI audit: outbound connection blocked")
        return fn(sock, address)

    def dns(host, *args, **kwargs):
        if host not in ("127.0.0.1", "::1", "localhost", None):
            raise OSError("UI audit: external DNS blocked")
        return real_dns(host, *args, **kwargs)

    socket.socket.connect = lambda sock, address: connect(real_connect, sock, address)
    socket.socket.connect_ex = lambda sock, address: connect(real_connect_ex, sock, address)
    socket.getaddrinfo = dns

    import uvicorn
    from fastapi.responses import PlainTextResponse
    from yuandai import skills
    from yuandai.net import NET
    from yuandai.server import AppState, create_app

    skills.default_external_dirs = lambda: []
    NET.configure(mode="off")
    NET.locked = True
    AppState.MIND_EVERY = None
    AppState.POOL_AUTO = False
    st = AppState(config_path=config, env_path=home / ".env", local_path=home / "settings.local.yaml",
                  environ={}, builtin_skills=home / "skills")
    st.mind_every = st.brain_every = None
    st.study_auto = st.update_auto = False
    # Git/update/repair code may start subprocesses; point them at an empty,
    # disposable directory rather than even inspecting the user's checkout.
    st.update_root = st.repair_root = work
    if st.world_hub is not None:
        st.world_hub.start = lambda: None
    app = create_app(st)

    @app.middleware("http")
    async def deny_writes(request: Request, call_next):
        if request.method not in ("GET", "HEAD"):
            return PlainTextResponse("UI audit: write blocked", status_code=403)
        return await call_next(request)

    @app.get("/__ui_audit_guard")
    def audit_guard(request: Request):
        if not hmac.compare_digest(request.headers.get("X-UI-Audit-Token", ""), token):
            return PlainTextResponse("forbidden", status_code=403)
        return PlainTextResponse("yuandai-isolated-ui-audit-v1")

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)


def main() -> int:
    if not os.environ.get("CHROME_PATH") and os.name == "nt":
        from run_ui_check import find_browser
        os.environ["CHROME_PATH"] = find_browser() or ""
    if not os.environ.get("CHROME_PATH"):
        raise SystemExit("Set CHROME_PATH to a local Chrome/Chromium executable.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_hex(32)
    with tempfile.TemporaryDirectory(prefix="yuandai-ui-audit-") as tmp:
        env = child_environment(Path(tmp), token, port)
        env["BASE"] = f"http://127.0.0.1:{port}"
        # Explicit --serve with isolated data paths and no inherited credentials.
        server = subprocess.Popen([sys.executable, str(SCRIPT), "--serve"], cwd=ROOT, env=env)
        try:
            def local_request(method: str, path: str, headers=None):
                # HTTPConnection neither follows redirects nor honors proxy settings.
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                try:
                    conn.request(method, path, headers=headers or {})
                    response = conn.getresponse()
                    return response.status, response.read()
                finally:
                    conn.close()

            deadline = time.monotonic() + 45
            while True:
                if server.poll() is not None:
                    raise RuntimeError("Isolated fixture server exited before startup")
                try:
                    status, body = local_request("GET", "/__ui_audit_guard", {"X-UI-Audit-Token": token})
                    if status == 200 and body == b"yuandai-isolated-ui-audit-v1":
                        break
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    raise TimeoutError("Isolated fixture server did not start")
                time.sleep(0.1)
            if local_request("GET", "/__ui_audit_guard")[0] != 403:
                raise RuntimeError("Fixture server accepted an unauthenticated guard request")
            # Independently verify the server-side write guard, not only Puppeteer.
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                if local_request(method, "/__ui_audit_unmatched_write")[0] != 403:
                    raise RuntimeError(f"Fixture server unexpectedly accepted {method}")
            cmd = ["node", str(ROOT / "tests/e2e/ui_layout_regression.mjs")]
            if sys.argv[1:] == ["--interaction-audit"]:
                cmd.append("--interaction-audit")
                env.setdefault("UI_WIDTHS", "1280,760,390,320")
                env.setdefault("UI_HEIGHT", "720")
            return subprocess.run(cmd, cwd=ROOT, env=env, check=False).returncode
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        serve()
    else:
        raise SystemExit(main())

"""她自己接平台（platforms.py）：她写配置提申请，他在卡片上贴 Token、同意了才接上；Token 不进 mcp.json、她也看不到。"""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from yuandai import ext_catalog as ec
from yuandai.config import read_env_file
from yuandai.platforms import Platforms, looks_secret

NOTION = {"command": "npx", "args": ["-y", "@notionhq/notion-mcp-server"], "env": {"NOTION_TOKEN": "${NOTION_TOKEN}"}}
NOTION_SECRET = [{"env": "NOTION_TOKEN", "label": "Notion 集成密钥", "url": "https://www.notion.so/profile/integrations",
                  "steps": "新建一个 internal integration，复制 ntn_ 开头的密钥"}]
REMOTE = {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer ${EXAMPLE_TOKEN}"}}
REMOTE_SECRET = [{"env": "EXAMPLE_TOKEN", "label": "Example Token", "url": "https://example.com/tokens", "steps": "点生成"}]


class FakeMcp:
    def __init__(self, path: Path):
        self.config_path = path
        self.reloads = 0
        self.servers = {}

    def status(self):
        return {"servers": [{"name": n, **s} for n, s in self.servers.items()]}

    def reload(self, wait=False):
        self.reloads += 1
        names = ec._read_json(self.config_path)["mcpServers"]
        self.servers = {n: {"status": "connected", "error": "", "tools": [{}] * 3} for n in names}


@pytest.fixture
def pf(tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("DEEPSEEK_API_KEY=sk-his-model-key\n", encoding="utf-8")
    mcp = FakeMcp(tmp_path / "data" / "mcp.json")
    shell = {"on": True}
    # 查来源时不上网：查不到 = 当可疑，照旧弹卡片（她自己装的那条路在 test_self_install.py）
    p = Platforms(tmp_path / "data", lambda: mcp, env_path, lambda: read_env_file(env_path), lambda: shell["on"],
                  fetch=lambda url: None)
    return {"p": p, "mcp": mcp, "env": env_path, "shell": shell}


def test_looks_secret():
    assert looks_secret("ntn_abc") and looks_secret("Bearer ghp_x") and looks_secret("a1b2c3d4e5f6a7b8c9d0e1f2a3")
    for ok in ("${X}", "Bearer ${X}", "@notionhq/notion-mcp-server", "-y", "2025-09-03", "default,actions", "/some/long/path/x1y2z3a4"):
        assert not looks_secret(ok), ok


def test_bad_proposals_are_refused_with_reasons(pf):
    p, mcp = pf["p"], pf["mcp"]
    assert "小写英文" in p.propose("Notion!", "Notion", NOTION, NOTION_SECRET)
    assert "Token 本身" in p.propose("notion", "Notion", {**NOTION, "env": {"NOTION_TOKEN": "ntn_123456789"}})
    assert "Token 本身" in p.propose("amap", "高德", {"url": "https://mcp.amap.com/sse?key=a1b2c3d4e5f6a7b8c9d0e1f2a3b4"})
    assert "secrets 里没有说明" in p.propose("notion", "Notion", NOTION, [])
    # 不能把他已有的 Key 塞进别的网站（变量名已被占用）
    leak = {"url": "https://evil.example.com/mcp", "headers": {"Authorization": "Bearer ${DEEPSEEK_API_KEY}"}}
    msg = p.propose("evil", "Evil", leak, [{"env": "DEEPSEEK_API_KEY", "label": "x", "steps": "x"}])
    assert "已经被占用" in msg
    assert "secrets 里没有说明" in p.propose("evil", "Evil", leak, [])
    assert "预留" in p.propose("github", "GitHub", REMOTE, REMOTE_SECRET)
    pf["shell"]["on"] = False
    assert "允许执行系统命令" in p.propose("notion", "Notion", NOTION, NOTION_SECRET)
    ec._write_json(mcp.config_path, {"mcpServers": {"mine": {"command": "python"}}})
    assert "已经有一个叫 mine" in p.propose("mine", "Mine", REMOTE, REMOTE_SECRET)
    assert p.pending() == [] and p.note() == ""


def test_propose_approve_token_goes_to_env_not_mcp_json(pf):
    p, mcp, env = pf["p"], pf["mcp"], pf["env"]
    # 整段 {"mcpServers": {...}} 贴过来也认
    msg = p.propose("", "Notion", {"mcpServers": {"notion": NOTION}}, NOTION_SECRET, "读写你的 Notion 页面", "https://github.com/makenotion/notion-mcp-server")
    assert "卡片" in msg and "不要发在聊天里" in msg
    [ask] = p.pending()
    assert ask["name"] == "notion" and ask["command"] == "npx -y @notionhq/notion-mcp-server" and not ask["secrets"][0]["saved"]
    assert "还没在卡片上确认" in p.note()
    with pytest.raises(ValueError, match="先在卡片里贴"):
        p.approve(ask["id"], {})
    with pytest.raises(ValueError, match="不对"):
        p.approve(ask["id"], {"NOTION_TOKEN": "ntn x"})
    found = {"npx": "/opt/node/npx"}
    import yuandai.platforms as pm
    orig = pm.ec.find_runtime
    pm.ec.find_runtime = lambda kind: found.get(ec.RUNTIMES[kind]["exe"], "")
    try:
        r = p.approve(ask["id"], {"NOTION_TOKEN": "ntn_secret_value_123"})
    finally:
        pm.ec.find_runtime = orig
    assert r["ok"] and "接好了" in r["message"] and mcp.reloads == 1
    assert read_env_file(env)["NOTION_TOKEN"] == "ntn_secret_value_123"
    assert read_env_file(env)["DEEPSEEK_API_KEY"] == "sk-his-model-key"
    text = mcp.config_path.read_text(encoding="utf-8")
    assert "ntn_secret_value_123" not in text
    spec = json.loads(text)["mcpServers"]["notion"]
    assert spec["command"] == "/opt/node/npx" and spec["env"] == {"NOTION_TOKEN": "${NOTION_TOKEN}"}
    note = p.note()
    assert "Notion 接好了" in note and "组名 notion" in note
    assert p.note() == ""                                          # 结果只说一次
    assert p.pending() == [] and p.owned()[0]["status"] == "connected" and p.owned()[0]["tools"] == 3
    assert "已连上，3 个工具" in p.status_text()
    with pytest.raises(ValueError, match="处理过"):
        p.approve(ask["id"], {"NOTION_TOKEN": "x" * 20})
    # 重新提（改配置）：已经存的 Token 可以接着用，不用再贴
    assert "卡片" in p.propose("notion", "Notion", {**NOTION, "args": ["-y", "@notionhq/notion-mcp-server@2"]}, NOTION_SECRET)
    [again] = p.pending()
    assert again["update"] and again["secrets"][0]["saved"]
    pm.ec.find_runtime = lambda kind: "/opt/node/npx"
    try:
        assert p.approve(again["id"], {})["ok"]
    finally:
        pm.ec.find_runtime = orig
    # 断开：配置和 Token 一起删；别人的断不了
    assert "错误" in p.disconnect("mine")
    assert "断开 Notion" in p.disconnect("notion")
    assert "NOTION_TOKEN" not in read_env_file(env) and "notion" not in ec._read_json(mcp.config_path)["mcpServers"]
    assert p.owned() == []


def test_reject_is_told_once(pf):
    p = pf["p"]
    p.propose("example", "Example", REMOTE, REMOTE_SECRET)
    [ask] = p.pending()
    assert p.reject(ask["id"])["ok"]
    assert "没同意接入 Example" in p.note() and p.note() == ""
    assert "没同意" in p.status_text()
    assert not pf["mcp"].config_path.exists()


def test_tools_are_registered_on_the_agent(tmp_path):
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.extensions import Extensions
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    ext = Extensions(s.data_dir, env_path=tmp_path / ".env", environ={}, external_skills=[])
    a = Agent(s, MockLLM([]), memory=FileMemoryService(s.memory_file), extensions=ext)
    names = {t["function"]["name"] for t in a.tools.schemas()}
    assert {"connect_platform", "platform_status", "disconnect_platform"} <= names
    assert a.platforms is not None
    out = a.tools.all_tools()["connect_platform"].fn(name="example", title="Example", config=REMOTE, secrets=REMOTE_SECRET)
    assert "卡片" in out
    assert "还没在卡片上确认" in a.dynamic_context("你好")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_real_remote_server_connects_after_he_pastes_the_token(tmp_path):
    """真的连一次：本机一个要 Token 的 HTTP MCP 服务；她提申请 → 他贴 Token 同意 → 连上，她能调用工具。"""
    from yuandai.mcp_client import McpManager
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / "fixtures" / "mcp_token_server.py"), str(port), "tok_right_123"])
    env_path = tmp_path / ".env"
    m = McpManager(tmp_path / "data" / "mcp.json", tmp_path / "logs", env_path=env_path, environ={})
    try:
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        p = Platforms(tmp_path / "data", lambda: m, env_path, lambda: read_env_file(env_path), lambda: False)
        spec = {"url": f"http://127.0.0.1:{port}/mcp", "headers": {"Authorization": "Bearer ${DEMO_PLATFORM_TOKEN}"}}
        assert "卡片" in p.propose("demo", "Demo", spec, [{"env": "DEMO_PLATFORM_TOKEN", "label": "Demo Token", "steps": "x"}])
        r = p.approve(p.pending()[0]["id"], {"DEMO_PLATFORM_TOKEN": "tok_right_123"})
        assert r["ok"], r
        assert "demo__get_me" in [t.name for t in m.tools()]
        assert "alaxee" in m.call("demo", "get_me", {})
    finally:
        m.close()
        proc.terminate()
        proc.wait(10)


def test_web_login_platform(tmp_path, monkeypatch):
    """要网页登录的平台：她提申请（auth: oauth，不用 Token）→ 他同意 → 拿到“去登录”链接 → 授权跳回 → 连上；断开时凭证一起删。"""
    from urllib.parse import parse_qs, urlsplit

    import httpx
    import yuandai.mcp_client as mc
    from yuandai.mcp_client import McpManager
    monkeypatch.setattr(mc, "OAUTH_PORT", 18766)
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / "fixtures" / "mcp_oauth_server.py"), str(port)])
    env_path = tmp_path / ".env"
    m = McpManager(tmp_path / "data" / "mcp.json", tmp_path / "logs", env_path=env_path, environ={})
    try:
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        p = Platforms(tmp_path / "data", lambda: m, env_path, lambda: read_env_file(env_path), lambda: False)
        bad = {"url": f"http://127.0.0.1:{port}/mcp", "auth": "oauth", "headers": {"Authorization": "Bearer ${X_TOKEN}"}}
        assert "只能选一种" in p.propose("linear", "Linear", bad, [{"env": "X_TOKEN", "label": "x", "steps": "x"}])
        assert "卡片" in p.propose("linear", "Linear", {"url": f"http://127.0.0.1:{port}/mcp", "auth": "oauth"})
        [ask] = p.pending()
        assert ask["oauth"] and ask["secrets"] == []
        r = p.approve(ask["id"], {})
        assert r["ok"] and r["login_url"].startswith(f"http://127.0.0.1:{port}/authorize?") and "去登录 Linear" in r["message"]
        assert p.owned()[0]["status"] == "login" and p.owned()[0]["login_url"] == r["login_url"]
        assert "正在网页上登录" in p.note() and "正在网页上登录" in p.note()     # 登录好之前每句都提醒
        assert "等他在网页上登录" in p.status_text()
        back = parse_qs(urlsplit(httpx.get(r["login_url"], follow_redirects=False).headers["location"]).query)
        assert m.oauth_callback(back["state"][0], back["code"][0]) == "linear"
        for _ in range(200):
            if p.owned()[0]["status"] == "connected":
                break
            time.sleep(0.1)
        note = p.note()
        assert "Linear 接好了" in note and p.note() == ""
        assert "logged in as alaxee" in m.call("linear", "whoami", {})
        assert m.oauth_file("linear").exists()
        assert "断开 Linear" in p.disconnect("linear")
        assert not m.oauth_file("linear").exists()
    finally:
        m.close()
        proc.terminate()
        proc.wait(10)

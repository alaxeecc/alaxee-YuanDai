"""给她加本事：MCP 配置只动自己那一段；找运行环境；状态给界面看。不联网。"""
import json
from pathlib import Path

import pytest

from yuandai import ext_catalog as ec


@pytest.fixture
def scripts(tmp_path, monkeypatch):
    d = tmp_path / "bin"
    d.mkdir()
    monkeypatch.setattr(ec, "_scripts_dir", lambda: d)
    monkeypatch.setattr(ec.shutil, "which", lambda name: None)
    return d


def _touch(d: Path, name: str) -> Path:
    import os
    p = d / (name + (".exe" if os.name == "nt" else ""))
    p.write_text("")
    return p


def test_catalog_is_well_formed():
    ids = [x["id"] for x in ec.CATALOG]
    assert len(ids) == len(set(ids))
    for x in ec.CATALOG:
        assert x["name"] and x["gives"] and x["try"]
        if x["type"] == "skill":
            assert x["url"].startswith("https://github.com/anthropics/skills/tree/main/skills/")
        elif x.get("secret") and x["runtime"]:     # 本机服务 + 连接码（用你自己的 Edge）：码只以 ${变量} 出现
            assert x["spec"]["command"] == ec.RUNTIMES[x["runtime"]]["exe"]
            assert "${" + x["secret"]["env"] + "}" in json.dumps(x["spec"]) and x["secret"]["url"].startswith("https://")
        elif x.get("secret"):          # 平台账号：远程服务，不用运行环境；Token 只以 ${变量} 出现
            assert x["runtime"] == "" and x["spec"]["url"].startswith("https://")
            assert "${" + x["secret"]["env"] + "}" in json.dumps(x["spec"])
            assert x["secret"]["url"].startswith("https://") and x["secret"]["check"].startswith("https://")
        else:
            assert x["runtime"] in ec.RUNTIMES and x["spec"]["command"] == ec.RUNTIMES[x["runtime"]]["exe"]


def test_add_keeps_other_servers_and_uses_found_runtime(tmp_path, scripts):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"mine": {"command": "python", "args": ["x.py"]}}, "other": 1}))
    with pytest.raises(ValueError, match="准备运行环境"):
        ec.add_mcp(cfg, ec.get("browser"))                 # 还没有 npx
    npx = _touch(scripts, "npx")
    ec.add_mcp(cfg, ec.get("browser"))
    data = json.loads(cfg.read_text())
    assert data["other"] == 1 and data["mcpServers"]["mine"] == {"command": "python", "args": ["x.py"]}
    assert data["mcpServers"]["browser"]["command"] == str(npx)
    ec.add_mcp(cfg, ec.get("browser"))                     # 再加一次：原地更新，不报错
    assert ec.remove_mcp(cfg, ec.get("browser")) is True
    assert "browser" not in json.loads(cfg.read_text())["mcpServers"]
    assert ec.remove_mcp(cfg, ec.get("browser")) is False


def test_never_overwrites_users_own_server(tmp_path, scripts):
    _touch(scripts, "npx")
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"browser": {"url": "https://example.com/mcp"}}}))
    with pytest.raises(ValueError, match="不是这里加的"):
        ec.add_mcp(cfg, ec.get("browser"))
    with pytest.raises(ValueError, match="不是这里加的"):
        ec.remove_mcp(cfg, ec.get("browser"))
    assert json.loads(cfg.read_text())["mcpServers"]["browser"] == {"url": "https://example.com/mcp"}
    ov = ec.overview({"skills": [], "mcp": {"servers": []}}, cfg, True)
    item = next(x for x in ov["items"] if x["id"] == "browser")
    assert item["conflict"] and not item["added"]


def test_bad_config_is_not_touched(tmp_path, scripts):
    _touch(scripts, "npx")
    cfg = tmp_path / "mcp.json"
    cfg.write_text("{ 不是 json")
    with pytest.raises(ValueError):
        ec.add_mcp(cfg, ec.get("docs"))
    assert cfg.read_text() == "{ 不是 json"


def test_overview_states(tmp_path, scripts):
    _touch(scripts, "uvx")
    cfg = tmp_path / "mcp.json"
    ec.add_mcp(cfg, ec.get("windows"))
    status = {"skills": [{"name": "pdf", "status": "enabled"}, {"name": "docx", "status": "disabled"}],
              "mcp": {"servers": [{"name": "windows", "status": "error", "error": "启动失败", "tools": []}]}}
    ov = ec.overview(status, cfg, allow_shell=False)
    by = {x["id"]: x for x in ov["items"]}
    assert by["pdf"]["added"] and by["pdf"]["state"] == "on" and "允许执行系统命令" in by["pdf"]["blocked"]
    assert by["docx"]["state"] == "off" and by["xlsx"]["state"] == "none"
    assert by["windows"]["added"] and by["windows"]["state"] == "error" and by["windows"]["error"] == "启动失败"
    assert by["windows"]["advanced"] and by["windows"]["warn"]
    assert by["browser"]["blocked"].startswith("需要") and ov["runtimes"]["node"]["path"] == ""
    assert ov["runtimes"]["uv"]["path"].startswith(str(scripts))


def test_install_runtime_skips_when_present(scripts, monkeypatch):
    _touch(scripts, "uvx")
    monkeypatch.setattr(ec.subprocess, "run", lambda *a, **k: pytest.fail("不该再装"))
    ok, msg = ec.install_runtime("uv")
    assert ok and "已经可以用" in msg
    assert ec.install_runtime("java")[0] is False


def test_install_runtime_reports_pip_failure(scripts, monkeypatch):
    class R:
        returncode, stdout, stderr = 1, "", "ERROR: No matching distribution found for nodejs-wheel"
    monkeypatch.setattr(ec.subprocess, "run", lambda *a, **k: R())
    ok, msg = ec.install_runtime("node")
    assert not ok and "No matching distribution" in msg


def test_windows_mcp_uses_serve_and_old_config_is_upgraded(tmp_path, scripts):
    """windows-mcp 0.9 起必须写 serve，不然一启动就退出（“Connection closed”）。以前加的老写法自动换新，路径、停用状态保留。"""
    item = ec.get("windows")
    assert "serve" in item["spec"]["args"] and item["spec"]["env"]["ANONYMIZED_TELEMETRY"] == "false"
    uvx = r"C:\\yd\\.venv\\Scripts\\uvx.exe"
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {
        "windows": {"command": uvx, "args": ["windows-mcp"], "disabled": True},
        "mine": {"command": "uvx", "args": ["windows-mcp"]},           # 用户自己起的名字：不动
    }}), encoding="utf-8")
    assert ec.upgrade_config(cfg) == ["windows"]
    data = json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]
    assert data["windows"] == {"command": uvx, "args": item["spec"]["args"], "disabled": True,
                               "env": {"ANONYMIZED_TELEMETRY": "false"}}
    assert data["mine"] == {"command": "uvx", "args": ["windows-mcp"]}
    assert ec.upgrade_config(cfg) == []                                 # 已经是新的：不再写文件
    ov = ec.overview({"skills": [], "mcp": {"servers": []}}, cfg, True)
    w = next(x for x in ov["items"] if x["id"] == "windows")
    assert w["added"] and not w["conflict"]
    # 老写法也认得是“这里加的”，可以直接拿掉
    cfg.write_text(json.dumps({"mcpServers": {"windows": {"command": uvx, "args": ["windows-mcp"]}}}), encoding="utf-8")
    assert ec.remove_mcp(cfg, item) and json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"] == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{ 不是 json", encoding="utf-8")
    assert ec.upgrade_config(bad) == [] and bad.read_text(encoding="utf-8") == "{ 不是 json"


def test_platform_account_is_a_remote_server_and_token_stays_out_of_mcp_json(tmp_path, scripts):
    """GitHub：不用装运行环境；mcp.json 里只有 ${GITHUB_PERSONAL_ACCESS_TOKEN}，Token 本身不写进去。"""
    cfg = tmp_path / "mcp.json"
    gh = ec.get("github")
    ec.add_mcp(cfg, gh)                                    # 没有 npx / uvx 也能加
    spec = json.loads(cfg.read_text())["mcpServers"]["github"]
    assert spec["url"] == "https://api.githubcopilot.com/mcp/"
    assert spec["headers"]["Authorization"] == "Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}"
    assert spec["headers"]["X-MCP-Toolsets"].startswith("default,") and "actions" in spec["headers"]["X-MCP-Toolsets"]
    from yuandai.mcp_client import validate_config_text
    validate_config_text(cfg.read_text())
    ov = ec.overview({"skills": [], "mcp": {"servers": [{"name": "github", "status": "connected", "tools": [{}] * 40}]}},
                     cfg, False, {})
    it = next(x for x in ov["items"] if x["id"] == "github")
    assert it["added"] and it["state"] == "connected" and it["tools"] == 40 and not it["blocked"]
    assert it["secret"]["saved"] is False and "check" not in it["secret"] and "env" not in it["secret"]
    ov = ec.overview({"skills": [], "mcp": {"servers": []}}, cfg, False, {"GITHUB_PERSONAL_ACCESS_TOKEN": "ghp_x"})
    assert next(x for x in ov["items"] if x["id"] == "github")["secret"]["saved"] is True
    ec.upgrade_config(cfg)                                 # 升级旧写法不会碰远程服务
    assert json.loads(cfg.read_text())["mcpServers"]["github"] == spec
    assert ec.remove_mcp(cfg, gh) is True


def test_users_own_github_server_is_left_alone(tmp_path, scripts):
    cfg = tmp_path / "mcp.json"
    mine = {"command": "docker", "args": ["run", "-i", "ghcr.io/github/github-mcp-server"]}
    cfg.write_text(json.dumps({"mcpServers": {"github": mine}}))
    with pytest.raises(ValueError, match="不是这里加的"):
        ec.add_mcp(cfg, ec.get("github"))
    with pytest.raises(ValueError, match="不是这里加的"):
        ec.remove_mcp(cfg, ec.get("github"))
    assert json.loads(cfg.read_text())["mcpServers"]["github"] == mine


def test_check_secret_asks_the_platform_who_it_is():
    import httpx
    seen = []

    def fake(req):
        seen.append(req)
        if req.headers["Authorization"] == "Bearer ghp_" + "a" * 36:
            return httpx.Response(200, json={"login": "alaxee", "id": 1})
        return httpx.Response(401, json={"message": "Bad credentials"})
    gh, t = ec.get("github"), httpx.MockTransport(fake)
    assert ec.check_secret(gh, "  ghp_" + "a" * 36 + "\n", transport=t) == "alaxee"
    assert str(seen[0].url) == "https://api.github.com/user"
    with pytest.raises(ValueError, match="不对或者已经过期"):
        ec.check_secret(gh, "ghp_" + "b" * 36, transport=t)
    with pytest.raises(ValueError, match="先粘贴"):
        ec.check_secret(gh, "   ", transport=t)
    with pytest.raises(ValueError, match="不像"):
        ec.check_secret(gh, "ghp_ abc def", transport=t)
    with pytest.raises(ValueError, match="没能核对"):
        ec.check_secret(gh, "ghp_" + "c" * 36, transport=httpx.MockTransport(lambda r: httpx.Response(502)))
    assert len(seen) == 2                                 # 明显不对的不发出去


def test_remove_env_value_keeps_other_lines(tmp_path):
    from yuandai.config import read_env_file, remove_env_value, write_env_value
    p = tmp_path / ".env"
    assert remove_env_value(p, "X") is False
    p.write_text("# 注释 GITHUB_PERSONAL_ACCESS_TOKEN=\nA=1\nexport GITHUB_PERSONAL_ACCESS_TOKEN=ghp_x\nB=2\n")
    assert remove_env_value(p, "GITHUB_PERSONAL_ACCESS_TOKEN") is True
    assert read_env_file(p) == {"A": "1", "B": "2"} and p.read_text().startswith("# 注释")
    write_env_value(p, "C", "3")
    assert read_env_file(p)["C"] == "3"


def test_his_edge_swaps_with_her_own_browser(tmp_path, scripts):
    """用你自己的 Edge 和自己用浏览器是同一个服务名，二选一：加上一个就换掉另一个；用户自己写的照样不碰。"""
    _touch(scripts, "npx")
    cfg = tmp_path / "mcp.json"
    ec.add_mcp(cfg, ec.get("browser"))
    ec.add_mcp(cfg, ec.get("browser_mine"))
    spec = json.loads(cfg.read_text())["mcpServers"]["browser"]
    assert "--extension" in spec["args"] and "--background" in spec["args"] and "msedge" in spec["args"]
    assert spec["env"] == {"PLAYWRIGHT_MCP_EXTENSION_TOKEN": "${PLAYWRIGHT_MCP_EXTENSION_TOKEN}"}
    view = {x["id"]: x for x in ec.overview({}, cfg, True)["items"]}
    assert view["browser_mine"]["added"] and not view["browser"]["added"] and not view["browser"]["conflict"]
    assert "换掉" in view["browser"]["swap_note"]
    assert ec.upgrade_config(cfg) == [] and "--extension" in json.loads(cfg.read_text())["mcpServers"]["browser"]["args"]
    ec.add_mcp(cfg, ec.get("browser"))                                        # 换回来
    assert "--extension" not in json.loads(cfg.read_text())["mcpServers"]["browser"]["args"]
    cfg.write_text(json.dumps({"mcpServers": {"browser": {"command": "npx", "args": ["mine.js"]}}}))
    with pytest.raises(ValueError, match="不是这里加的"):
        ec.add_mcp(cfg, ec.get("browser_mine"))


def test_connection_code_is_cleaned_and_not_checked_online():
    item = ec.get("browser_mine")
    assert ec.clean_secret(item, " PLAYWRIGHT_MCP_EXTENSION_TOKEN=abcDEF123456789xyz ") == "abcDEF123456789xyz"
    assert ec.check_secret(item, "PLAYWRIGHT_MCP_EXTENSION_TOKEN=abcDEF123456789xyz") == ""
    with pytest.raises(ValueError, match="不像"):
        ec.check_secret(item, "ab c")


def test_finds_playwright_extension_in_edge_profiles(tmp_path):
    ud = tmp_path / "Microsoft" / "Edge" / "User Data"
    (ud / "Default").mkdir(parents=True)
    (ud / "Profile 2").mkdir()
    env = {"LOCALAPPDATA": str(tmp_path)}
    assert ec.edge_user_data(env) == ud
    assert ec.extension_profile(ud) == "" and "还没找到" in ec.extension_hint(env)
    (ud / "Profile 2" / "Secure Preferences").write_text(json.dumps(
        {"extensions": {"settings": {ec.PLAYWRIGHT_EXTENSION_ID: {"state": 1}}}}), encoding="utf-8")
    assert ec.extension_profile(ud) == "Profile 2" and "已经装好" in ec.extension_hint(env)
    (ud / "Default" / "Extensions" / ec.PLAYWRIGHT_EXTENSION_ID).mkdir(parents=True)
    (ud / "Local State").write_text(json.dumps({"profile": {"last_used": "Default"}}), encoding="utf-8")
    assert ec.extension_profile(ud) == "Default"
    assert ec.extension_hint({}) == ""                                      # 不是 Windows：不说


def test_her_own_extra_args_still_count_and_come_back_after_swap(tmp_path, scripts):
    """12-01 她自己给 browser 加了 --user-data-dir：卡片照样认得（不是“你自己加的”），升级不冲掉；
    换成用他的 Edge 时存起来，换回来原样恢复。"""
    _touch(scripts, "npx")
    cfg = tmp_path / "mcp.json"
    hers = {"command": "C:\\Program Files\\nodejs\\npx.CMD",
            "args": ["-y", "@playwright/mcp@latest", "--browser", "msedge", "--user-data-dir", "C:\\x\\edge-profile"]}
    cfg.write_text(json.dumps({"mcpServers": {"browser": hers}}), encoding="utf-8")
    view = {x["id"]: x for x in ec.overview({}, cfg, True)["items"]}
    assert view["browser"]["added"] and not view["browser"]["conflict"]
    assert not view["browser_mine"]["conflict"] and "换掉" in view["browser_mine"]["swap_note"]
    assert ec.upgrade_config(cfg) == [] and json.loads(cfg.read_text())["mcpServers"]["browser"] == hers
    ec.add_mcp(cfg, ec.get("browser"))                                        # 再点一次加上：她的参数不丢
    assert json.loads(cfg.read_text())["mcpServers"]["browser"] == hers
    ec.add_mcp(cfg, ec.get("browser_mine"))
    assert "--extension" in json.loads(cfg.read_text())["mcpServers"]["browser"]["args"]
    assert ec.remove_mcp(cfg, ec.get("browser_mine"))
    ec.add_mcp(cfg, ec.get("browser"))                                        # 换回来（服务器拿掉时就是这么做的）
    assert json.loads(cfg.read_text())["mcpServers"]["browser"] == hers

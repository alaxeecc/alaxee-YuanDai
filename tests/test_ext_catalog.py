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
    with pytest.raises(ValueError, match="你自己加的"):
        ec.add_mcp(cfg, ec.get("browser"))
    with pytest.raises(ValueError, match="你自己加的"):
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

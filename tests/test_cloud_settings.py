"""他的设置跟着账号走（cloud_settings.py，2026-12-04）。

他说：“账本、API 配置、我设置过的所有设置都同步到我账号，在任何地方登录账号就能恢复我上次使用的状态，理所当然。”
对着 memory/supabase/shim.mjs（真实迁移 SQL + 模仿的 Supabase）测两台“电脑”（两个数据目录）用同一个账号。
"""
from __future__ import annotations

import json
import os
import time

import pytest

from yuandai import cloud_settings as cs
from yuandai import pi_cloud as pc

from test_pi_cloud import _start_shim, _stop_shim   # noqa: E402  同一套假 Supabase


@pytest.fixture
def shim():
    p, info = _start_shim()
    yield info
    _stop_shim(p)


def machine(shim, root, email="me@example.com", first=False):
    """一台电脑：数据目录 + .env，登录同一个账号。"""
    root.mkdir(parents=True, exist_ok=True)
    mgr = pc.PIManager(root, shim["url"], shim["key"])
    if first:
        mgr.sign_up(email, "secret123")
        shim["test"]("/_test/confirm", {"email": email})
    mgr.sign_in(email, "secret123")
    applied = []
    sync = cs.SettingsSync(root, root / ".env", on_applied=applied.extend, device=root.name)
    mgr.settings = sync
    return mgr, sync, applied


def write(path, text, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime:
        os.utime(path, (mtime, mtime))


def test_new_computer_gets_everything_back(shim, tmp_path):
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(tmp_path / "A" / "settings.local.yaml", "model:\n  model: deepseek-flash\nvoice:\n  name: 晚晴\ndata_dir: D:/A\n")
    write(tmp_path / "A" / ".env", "YUANDAI_API_KEY=sk-real\nTAVILY_API_KEY=tv-1\n")
    write(tmp_path / "A" / "ventures" / "ventures.json", json.dumps({"v1": {"ledger": [{"kind": "income", "amount": 12}]}}))
    write(tmp_path / "A" / "mcp.json", '{"servers": {}}')
    r = sa.sync(a.client)
    assert set(r["pushed"]) == {"settings", "env", "ventures", "mcp"} and r["pulled"] == []
    cloud = {x["name"]: x for x in a.client.rpc("pi_settings_list")["settings"]}
    assert "data_dir" not in a.client.rpc("pi_settings_get", names=["settings"], prev=False)["settings"][0]["body"]   # 跟着电脑的不上云
    assert cloud["env"]["device"] == "A"

    # 新电脑：装好后自己有一份默认设置（比云端的“新”），也必须用云端的——不能让默认值盖掉他的
    write(tmp_path / "B" / "settings.local.yaml", "model:\n  model: default\ndata_dir: E:/B\n", mtime=time.time() + 100)
    b, sb, applied = machine(shim, tmp_path / "B")
    r = sb.sync(b.client)
    assert set(r["pulled"]) == {"settings", "env", "ventures", "mcp"} and applied == r["pulled"]
    got = (tmp_path / "B" / "settings.local.yaml").read_text(encoding="utf-8")
    assert "deepseek-flash" in got and "晚晴" in got and "E:/B" in got and "D:/A" not in got   # 数据放哪保留这台的
    assert (tmp_path / "B" / ".env").read_text(encoding="utf-8") == "YUANDAI_API_KEY=sk-real\nTAVILY_API_KEY=tv-1\n"
    assert oct((tmp_path / "B" / ".env").stat().st_mode & 0o777) == "0o600"
    assert json.loads((tmp_path / "B" / "ventures" / "ventures.json").read_text(encoding="utf-8"))["v1"]["ledger"][0]["amount"] == 12
    backups = list((tmp_path / "B" / "pi" / "settings_backup").glob("settings-*.bak"))
    assert len(backups) == 1 and "default" in backups[0].read_text(encoding="utf-8")       # 被盖掉的先留了一份
    # 再同步一次：什么都不动（保留本机 data_dir 不会被当成本机改了、来回推）
    assert sb.sync(b.client) == {"pulled": [], "pushed": []}
    assert sa.sync(a.client) == {"pulled": [], "pushed": []}


def test_changes_flow_both_ways_and_newer_wins(shim, tmp_path):
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(tmp_path / "A" / ".env", "YUANDAI_API_KEY=sk-1\n")
    sa.sync(a.client)
    b, sb, _ = machine(shim, tmp_path / "B")
    sb.sync(b.client)

    write(tmp_path / "B" / ".env", "YUANDAI_API_KEY=sk-2\n")                 # 在 B 上换了 Key
    assert sb.sync(b.client)["pushed"] == ["env"]
    assert sa.sync(a.client)["pulled"] == ["env"]
    assert (tmp_path / "A" / ".env").read_text(encoding="utf-8") == "YUANDAI_API_KEY=sk-2\n"

    # 两边都改了（不是要问他的那几样）：B 后改 → 用 B 的；A 再同步时拿到 B 的
    write(tmp_path / "A" / "address.json", '{"call": "主人"}')
    sa.sync(a.client)
    sb.sync(b.client)
    write(tmp_path / "A" / "address.json", '{"call": "A"}', mtime=time.time() - 50)
    write(tmp_path / "B" / "address.json", '{"call": "B"}')
    assert sb.sync(b.client)["pushed"] == ["address"]
    r = sa.sync(a.client)
    assert r["pulled"] == ["address"] and (tmp_path / "A" / "address.json").read_text(encoding="utf-8") == '{"call": "B"}'
    assert any(p.read_text(encoding="utf-8") == '{"call": "A"}' for p in (tmp_path / "A" / "pi" / "settings_backup").glob("address-*.bak"))
    assert sa.summary()["asks"] == []

    # 云端也留着上一份（覆盖错了能找回）
    prev = a.client.rpc("pi_settings_get", names=["env"], prev=True)["settings"]
    assert prev[0]["body"] == "YUANDAI_API_KEY=sk-1\n"


def test_key_and_mcp_conflicts_wait_for_his_pick(shim, tmp_path):
    """12-05 他定的：MCP 等配置两边都改了（冲突），本机确认后才生效；不冲突照常自动同步。"""
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(tmp_path / "A" / ".env", "YUANDAI_API_KEY=sk-1\n")
    write(tmp_path / "A" / "mcp.json", '{"mcpServers": {}}')
    sa.sync(a.client)
    b, sb, applied = machine(shim, tmp_path / "B")
    sb.sync(b.client)
    applied.clear()

    # 两台都改了 Key 和 MCP：A 先发上去；B 后改（更新）也不自动盖，也不自动拉
    write(tmp_path / "A" / ".env", "YUANDAI_API_KEY=sk-A\n")
    write(tmp_path / "A" / "mcp.json", '{"mcpServers": {"a": {"command": "a"}}}')
    assert set(sa.sync(a.client)["pushed"]) == {"env", "mcp"}
    write(tmp_path / "B" / ".env", "YUANDAI_API_KEY=sk-B\n", mtime=time.time() + 100)
    write(tmp_path / "B" / "mcp.json", '{"mcpServers": {"b": {"command": "b"}}}', mtime=time.time() - 100)
    assert sb.sync(b.client) == {"pulled": [], "pushed": []}
    assert applied == []
    assert (tmp_path / "B" / ".env").read_text(encoding="utf-8") == "YUANDAI_API_KEY=sk-B\n"
    asks = {x["name"]: x for x in sb.summary()["asks"]}
    assert set(asks) == {"env", "mcp"} and asks["env"]["device"] == "A" and asks["mcp"]["label"] == "外部服务（MCP）"
    assert sb.sync(b.client) == {"pulled": [], "pushed": []} and len(sb.summary()["asks"]) == 2   # 还没选：一直等着

    # 他点“用云端的”（MCP）：拉下来，B 原来的先备份，马上生效
    sb.resolve(b.client, "mcp", "cloud")
    assert "\"a\"" in (tmp_path / "B" / "mcp.json").read_text(encoding="utf-8") and applied == ["mcp"]
    assert any('"b"' in p.read_text(encoding="utf-8") for p in (tmp_path / "B" / "pi" / "settings_backup").glob("mcp-*.bak"))
    # 他点“用这台电脑的”（Key）：发上去，A 下次同步拿到
    sb.resolve(b.client, "env", "local")
    assert sb.summary()["asks"] == []
    assert sb.sync(b.client) == {"pulled": [], "pushed": []}
    assert sa.sync(a.client)["pulled"] == ["env"]
    assert (tmp_path / "A" / ".env").read_text(encoding="utf-8") == "YUANDAI_API_KEY=sk-B\n"
    with pytest.raises(ValueError):
        sb.resolve(b.client, "env", "local")                 # 已经没有冲突了


def test_ledger_is_sent_at_most_every_ten_minutes_unless_forced(shim, tmp_path):
    now = [1_800_000_000.0]
    a, _, _ = machine(shim, tmp_path / "A", first=True)
    sa = cs.SettingsSync(tmp_path / "A", tmp_path / "A" / ".env", clock=lambda: now[0], device="A")
    v = tmp_path / "A" / "ventures" / "ventures.json"
    write(v, '{"n": 1}')
    assert sa.sync(a.client)["pushed"] == ["ventures"]
    write(v, '{"n": 2}')
    now[0] += 60
    assert sa.sync(a.client)["pushed"] == []                   # 一分钟后：先不发
    assert sa.sync(a.client, force=True)["pushed"] == ["ventures"]   # 点“立即同步”：马上发
    write(v, '{"n": 3}')
    now[0] += 601
    assert sa.sync(a.client)["pushed"] == ["ventures"]


def test_missing_cloud_table_does_not_break_memory_sync(shim, tmp_path):
    """云端还没上 pi_settings 迁移时：记忆照常同步，设置同步那里写明原因。"""
    a, sa, _ = machine(shim, tmp_path / "A", first=True)

    class Broken:
        def rpc(self, fn, **kw):
            raise pc.PIError("rpc_error", "Could not find the function public.pi_settings_list")
    assert pc.sync_settings(sa, Broken()) is None
    assert "迁移 pi_settings 还没上" in sa.summary()["problems"][0]["text"]


def test_builtin_key_means_a_new_install_only_needs_email_and_password(tmp_path):
    mgr = pc.PIManager(tmp_path, "", "")
    assert mgr.builtin_key and mgr.client is not None and mgr.client.key == pc.DEFAULT_KEY
    assert pc.check_key(pc.DEFAULT_KEY) == pc.DEFAULT_KEY                        # 是 Publishable key，不是 Secret
    s = mgr.status(lambda k: "***")
    assert s["key_saved"] and s["key_builtin"]
    other = pc.PIManager(tmp_path, "https://other.supabase.co", "")
    assert not other.builtin_key and other.client is None                       # 别的项目：照旧要填那个项目的 Key


def test_ui_prefs_endpoint_keeps_only_interface_prefs(tmp_path):
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                     environ={})
    c = TestClient(create_app(state), base_url="http://127.0.0.1:8765")
    assert c.get("/api/ui-prefs").json() == {"prefs": {}, "at": 0}
    r = c.post("/api/ui-prefs", json={"prefs": {"yuandai-theme": "night", "yd-switch-chip": "x", "token": "nope"}}).json()
    assert r["prefs"] == {"yuandai-theme": "night", "yd-switch-chip": "x"} and r["at"] > 0
    again = c.post("/api/ui-prefs", json={"prefs": {"yuandai-theme": "night", "yd-switch-chip": "x"}}).json()
    assert again["at"] == r["at"]                                               # 没变不重写（云端不会当成新改动）
    assert json.loads((tmp_path / "data" / "ui_prefs.json").read_text(encoding="utf-8"))["prefs"]["yuandai-theme"] == "night"
    assert state.pi.settings is not None and state.pi.settings.path("ui") == tmp_path / "data" / "ui_prefs.json"
    state.pi.stop()


def test_logging_in_on_a_fresh_install_restores_his_setup(shim, tmp_path):
    """网页上登录（/api/pi/login）：新装的远黛马上换成他的模型、Key，不用重启。"""
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app

    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(tmp_path / "A" / "settings.local.yaml", "model:\n  base_url: https://api.example.com/v1\n  model: his-model\n")
    write(tmp_path / "A" / ".env", f"YUANDAI_API_KEY=sk-his\n{pc.KEY_ENV}={shim['key']}\n")
    sa.sync(a.client)

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'B'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / "B.env", local_path=tmp_path / "B" / "settings.local.yaml",
                     environ={})
    c = TestClient(create_app(state), base_url="http://127.0.0.1:8765")
    assert state.settings.model != "his-model"
    assert c.post("/api/pi/config", json={"url": shim["url"], "key": shim["key"]}).status_code == 200
    r = c.post("/api/pi/login", json={"email": "me@example.com", "password": "secret123"})
    assert r.status_code == 200, r.text
    assert {"settings", "env"} <= set(r.json()["settings_restored"]), r.json()["settings_sync"]
    for _ in range(100):                                    # 套用在后台线程里（等她空下来）
        if state.settings.model == "his-model":
            break
        time.sleep(0.05)
    assert state.settings.model == "his-model" and state.settings.api_key == "sk-his"
    s = c.get("/api/pi").json()["settings_sync"]
    assert "API Key 和各种 Token" in s["restored"] and any(i["synced"] for i in s["items"])
    state.pi.stop()

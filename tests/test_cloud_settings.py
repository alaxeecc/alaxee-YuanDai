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
    path.write_text(text, encoding="utf-8", newline="\n")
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
    if os.name != "nt":  # Windows 的 st_mode 不代表 ACL，文件私密性由 ACL 决定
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


def test_her_skills_methods_and_reminders_follow_the_account(shim, tmp_path):
    """12-05 他：“不是只有我指定过的那些才同步……属于个人的私有的设置都应该能同步”。
    新电脑登录：技能（整个文件夹，连脚本、非文字文件）、她做事的心得、提醒都回来。"""
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(tmp_path / "A" / "skills" / "填表" / "SKILL.md", "---\nname: 填表\n---\n先问清楚再填\n")
    write(tmp_path / "A" / "skills" / "填表" / "scripts" / "fill.py", "print('ok')\n")
    (tmp_path / "A" / "skills" / "填表" / "icon.bin").write_bytes(b"\x00\xff\x10")
    write(tmp_path / "A" / "skills" / "填表" / "evals" / "big.json", "{}")          # 自测的不带
    write(tmp_path / "A" / "improve" / "active.json", '{"version": 2, "rules": ["先给结论"]}')
    write(tmp_path / "A" / "reminders.json", '{"items": [{"id": "r1", "what": "交报告", "status": "pending"}]}')
    assert {"skills_files", "guidance", "reminders"} <= set(sa.sync(a.client)["pushed"])

    b, sb, applied = machine(shim, tmp_path / "B")
    assert {"skills_files", "guidance", "reminders"} <= set(sb.sync(b.client)["pulled"])
    sk = tmp_path / "B" / "skills" / "填表"
    assert (sk / "SKILL.md").read_text(encoding="utf-8").endswith("先问清楚再填\n")
    assert (sk / "scripts" / "fill.py").read_text(encoding="utf-8") == "print('ok')\n"
    assert (sk / "icon.bin").read_bytes() == b"\x00\xff\x10"
    assert not (sk / "evals").exists()
    assert "先给结论" in (tmp_path / "B" / "improve" / "active.json").read_text(encoding="utf-8")
    assert "交报告" in (tmp_path / "B" / "reminders.json").read_text(encoding="utf-8")
    assert sb.sync(b.client) == {"pulled": [], "pushed": []}                         # 再同步：不来回推

    # B 上删了一个脚本、加了一个技能 → A 拉下来也一样
    (sk / "scripts" / "fill.py").unlink()
    write(tmp_path / "B" / "skills" / "记账" / "SKILL.md", "---\nname: 记账\n---\n")
    assert sb.sync(b.client)["pushed"] == ["skills_files"]
    assert sa.sync(a.client)["pulled"] == ["skills_files"]
    assert not (tmp_path / "A" / "skills" / "填表" / "scripts" / "fill.py").exists()
    assert (tmp_path / "A" / "skills" / "记账" / "SKILL.md").is_file()
    assert (tmp_path / "A" / "skills" / "填表" / "evals" / "big.json").is_file()        # 本机自测的不动


def test_pulled_reminders_are_not_overwritten_by_the_old_copy_in_memory(tmp_path):
    from yuandai.reminders import Reminders
    r = Reminders(tmp_path / "reminders.json")
    r.add("交报告", in_minutes=60)
    time.sleep(0.01)
    write(tmp_path / "reminders.json", '{"items": [{"id": "x1", "what": "另一台电脑加的", "status": "pending", "due": 4102444800}]}',
          mtime=time.time() + 5)
    assert [x["what"] for x in r.pending()] == ["另一台电脑加的"]
    r.add("再加一条", in_minutes=30)
    assert "另一台电脑加的" in (tmp_path / "reminders.json").read_text(encoding="utf-8")


def test_every_thing_in_the_data_folder_is_decided_sync_or_not():
    """防漏：程序往数据目录里放的每一样（data_dir / "名字"），要么在 SYNCED，要么在 NOT_SYNCED 写明为什么。
    以后谁加了新的设置文件忘了想同不同步，这里会红。"""
    import re
    from pathlib import Path
    root = Path(cs.__file__).resolve().parent
    found = set()
    pat = re.compile(r"data_dir\)?\s*/\s*\"([A-Za-z0-9_.\-]+)\"")
    # 绕一下才到数据目录的（logs 的上一层、技能开关文件的上一层……）：12-05 复查时 sites.json、skills-sources.json 就是这样漏的
    side = re.compile(r"(?:log_dir|state_file|logs_dir)\.parent\s*/\s*\"([A-Za-z0-9_.\-]+)\"")
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        found |= set(pat.findall(text)) | set(side.findall(text))
    assert {"sites.json", "skills-sources.json"} <= found          # 绕路的也认得出来
    synced = {(r or ".env").split("/")[0] for _, r, _ in cs.SYNCED}
    missing = sorted(found - synced - set(cs.NOT_SYNCED))
    assert not missing, f"这些没决定同不同步：{missing}（加到 cloud_settings.SYNCED 或 NOT_SYNCED）"
    assert {"skills", "improve", "reminders.json", "mcp.json", "platforms.json", "sites.json", "skills-sources.json"} <= synced
    assert "memory/core.json" in {r for _, r, _ in cs.SYNCED}


def test_first_skill_sync_on_a_used_computer_merges_instead_of_deleting(shim, tmp_path):
    """两台电脑各自已经装了技能，第一次同步技能：合起来，不能把后同步那台独有的技能删掉。"""
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(tmp_path / "A" / "skills" / "甲" / "SKILL.md", "甲\n")
    sa.sync(a.client)
    write(tmp_path / "B" / "skills" / "乙" / "SKILL.md", "乙\n")
    b, sb, _ = machine(shim, tmp_path / "B")
    sb.sync(b.client)
    assert (tmp_path / "B" / "skills" / "甲" / "SKILL.md").is_file() and (tmp_path / "B" / "skills" / "乙" / "SKILL.md").is_file()
    assert "skills_files" in sb.sync(b.client)["pushed"]                          # 合好的发上去
    sa.sync(a.client)
    assert (tmp_path / "A" / "skills" / "乙" / "SKILL.md").is_file()


def test_her_site_experience_and_what_she_always_remembers_follow_the_account(shim, tmp_path):
    """他 12-05 问：重装 / 换电脑后她的本事会不会退化。网站经验、“一直记着”（包括他提醒过一次的）都是她用出来的，要跟着账号回来。"""
    import json
    from yuandai.memory_core import CoreIndex
    from yuandai.site_notes import SiteNotes
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    SiteNotes(tmp_path / "A" / "sites.json").note("weidian.com", "上传商品图要先点“添加图片”再选文件")
    core_a = CoreIndex(tmp_path / "A" / "memory" / "core.json")
    core_a._load()["items"]["k1"] = {"core": True, "by": "reminded", "reminded": 1}
    core_a._save()
    sa.sync(a.client)
    b, sb, _ = machine(shim, tmp_path / "B")
    core_b = CoreIndex(tmp_path / "B" / "memory" / "core.json")
    assert not core_b.is_core("k1")                                   # 新电脑：还没同步
    sb.sync(b.client)
    assert "添加图片" in (tmp_path / "B" / "sites.json").read_text(encoding="utf-8")
    assert core_b.is_core("k1"), "拉下来以后，已经在跑的那份也要认（不能拿内存里的旧的盖回去）"
    assert json.loads((tmp_path / "B" / "memory" / "core.json").read_text(encoding="utf-8"))["items"]["k1"]["by"] == "reminded"


def test_conflict_resolution_requires_current_snapshot_and_cloud_revision(shim, tmp_path):
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    path_a, path_b = tmp_path / "A" / "mcp.json", tmp_path / "B" / "mcp.json"
    write(path_a, '{"version":"initial"}')
    sa.sync(a.client)
    b, sb, _ = machine(shim, tmp_path / "B")
    sb.sync(b.client)
    write(path_a, '{"version":"cloud-one"}')
    sa.sync(a.client)
    write(path_b, '{"version":"local-one"}')
    sb.sync(b.client)
    ask = sb.summary()["asks"][0]
    token = ask["token"]
    assert "_local_sha" not in ask and "_rev" not in ask
    sb.sync(b.client)
    assert sb.summary()["asks"][0]["token"] == token

    write(path_b, '{"version":"local-two"}')
    with pytest.raises(ValueError, match="本机设置已变化"):
        sb.resolve(b.client, "mcp", "cloud", token=token)
    assert path_b.read_text(encoding="utf-8") == '{"version":"local-two"}'
    sb.sync(b.client)
    fresh = sb.summary()["asks"][0]["token"]
    assert fresh != token
    with pytest.raises(ValueError, match="冲突已变化"):
        sb.resolve(b.client, "mcp", "local", token=token)

    # 云端在用户确认后、提交前变更：数据库按基准版本拒绝覆盖。
    original_rpc = b.client.rpc
    def racing_rpc(rpc_name, **kwargs):
        if rpc_name == "pi_settings_put":
            cur = next(x for x in a.client.rpc("pi_settings_list")["settings"] if x["name"] == "mcp")
            result = a.client.rpc("pi_settings_put", name="mcp", body='{"version":"cloud-two"}',
                                  base_rev=cur["rev"], device="A", force=False)
            assert result["status"] == "applied"
        return original_rpc(rpc_name, **kwargs)
    b.client.rpc = racing_rpc
    try:
        with pytest.raises(ValueError, match="云端没收下"):
            sb.resolve(b.client, "mcp", "local", token=fresh)
    finally:
        b.client.rpc = original_rpc
    remote = a.client.rpc("pi_settings_get", names=["mcp"], prev=False)["settings"][0]
    assert remote["body"] == '{"version":"cloud-two"}'
    assert path_b.read_text(encoding="utf-8") == '{"version":"local-two"}'
    assert sb.summary()["asks"]  # 冲突未被错误清除


def test_conflict_cloud_choice_rechecks_local_after_network_read(shim, tmp_path):
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    path_a, path_b = tmp_path / "A" / "mcp.json", tmp_path / "B" / "mcp.json"
    write(path_a, '{"version":"initial"}')
    sa.sync(a.client)
    b, sb, _ = machine(shim, tmp_path / "B")
    sb.sync(b.client)
    write(path_a, '{"version":"cloud"}')
    sa.sync(a.client)
    write(path_b, '{"version":"local"}')
    sb.sync(b.client)
    token = sb.summary()["asks"][0]["token"]
    original_rpc = b.client.rpc
    def racing_rpc(name, **kwargs):
        result = original_rpc(name, **kwargs)
        if name == "pi_settings_get":
            write(path_b, '{"version":"new-local"}')
        return result
    b.client.rpc = racing_rpc
    try:
        with pytest.raises(ValueError, match="本机设置已变化"):
            sb.resolve(b.client, "mcp", "cloud", token=token)
    finally:
        b.client.rpc = original_rpc
    assert path_b.read_text(encoding="utf-8") == '{"version":"new-local"}'
    assert sb.summary()["asks"]


@pytest.mark.parametrize("name,initial,cloud,updated", [
    ("settings", "model: initial\n", "model: cloud\n", "model: edited\n"),
    ("env", "KEY=initial\n", "KEY=cloud\n", "KEY=edited\n"),
    ("mcp", '{"initial":true}', '{"cloud":true}', '{"edited":true}'),
])
@pytest.mark.parametrize("first_sync", [False, True])
def test_automatic_pull_keeps_edits_during_network_read(shim, tmp_path, name, initial, cloud, updated, first_sync):
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    path_a = sa.path(name)
    write(path_a, initial)
    sa.sync(a.client)
    b, sb, applied = machine(shim, tmp_path / "B")
    path_b = sb.path(name)
    if not first_sync:
        sb.sync(b.client)
        applied.clear()
        write(path_a, cloud)
        sa.sync(a.client)
    else:
        write(path_b, initial)
        write(path_a, cloud)
        sa.sync(a.client)
    original = b.client.rpc

    def racing_rpc(rpc_name, **kwargs):
        result = original(rpc_name, **kwargs)
        if rpc_name == "pi_settings_get" and name in kwargs.get("names", []):
            write(path_b, updated)
        return result

    b.client.rpc = racing_rpc
    try:
        assert name not in sb.sync(b.client)["pulled"]
    finally:
        b.client.rpc = original
    assert path_b.read_text(encoding="utf-8") == updated
    assert name not in applied
    assert any(a["name"] == name for a in sb.summary()["asks"])
    # 重启同步器也不能把用户的新改动当作新机默认覆盖。
    sb = cs.SettingsSync(tmp_path / "B", tmp_path / "B" / ".env")
    assert name not in sb.sync(b.client)["pulled"]
    ask = next(a for a in sb.summary()["asks"] if a["name"] == name)
    assert path_b.read_text(encoding="utf-8") == updated
    sb.resolve(b.client, name, "local", token=ask["token"])
    assert path_b.read_text(encoding="utf-8") == updated
    remote = a.client.rpc("pi_settings_get", names=[name], prev=False)["settings"][0]
    assert remote["body"] == updated


def test_automatic_pull_detects_file_deleted_during_fetch(shim, tmp_path):
    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    write(sa.path("mcp"), '{"cloud":true}')
    sa.sync(a.client)
    b, sb, _ = machine(shim, tmp_path / "B")
    target = sb.path("mcp")
    write(target, '{"local":true}')
    original = b.client.rpc

    def racing_rpc(name, **kwargs):
        result = original(name, **kwargs)
        if name == "pi_settings_get" and "mcp" in kwargs.get("names", []):
            target.unlink()
        return result

    b.client.rpc = racing_rpc
    try:
        assert "mcp" not in sb.sync(b.client)["pulled"]
    finally:
        b.client.rpc = original
    assert not target.exists()
    ask = next(a for a in sb.summary()["asks"] if a["name"] == "mcp")
    assert ask["local_exists"] is False
    with pytest.raises(ValueError, match="本机文件已不存在"):
        sb.resolve(b.client, "mcp", "local", token=ask["token"])
    sb.resolve(b.client, "mcp", "cloud", token=ask["token"])
    assert target.read_text(encoding="utf-8") == '{"cloud":true}'


@pytest.mark.parametrize("name", ["settings", "env"])
@pytest.mark.parametrize("operation", ["pull", "resolve"])
def test_cloud_replace_serializes_with_same_process_edits(shim, tmp_path, monkeypatch, name, operation):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock
    from yuandai import config as cfg

    a, sa, _ = machine(shim, tmp_path / "A", first=True)
    initial = "model: initial\n" if name == "settings" else "KEY=initial\n"
    cloud = "model: cloud\n" if name == "settings" else "KEY=cloud\n"
    write(sa.path(name), initial)
    sa.sync(a.client)
    b, sb, _ = machine(shim, tmp_path / "B")
    sb.local_settings_lock = Lock()
    sb.sync(b.client)
    write(sa.path(name), cloud)
    sa.sync(a.client)
    if operation == "resolve":
        meta = next(x for x in b.client.rpc("pi_settings_list")["settings"] if x["name"] == name)
        sb.asks[name] = sb._ask(name, meta, 0)
        token = sb.asks[name]["token"]

    entered, release, started, finished = (Event() for _ in range(4))
    put = sb._put_local

    def delayed_put(which, body, merge=False):
        if which == name:
            entered.set()
            assert release.wait(5)
        return put(which, body, merge=merge)

    monkeypatch.setattr(sb, "_put_local", delayed_put)

    def local_edit():
        started.set()
        if name == "settings":
            with sb.local_settings_lock:
                local = cfg.read_local_settings(sb.path(name))
                local["local_edit"] = True
                cfg.write_local_settings(local, sb.path(name))
        else:
            cfg.write_env_value(sb.path(name), "NEW", "retained")
        finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        if operation == "pull":
            cloud_task = pool.submit(sb.sync, b.client)
        else:
            cloud_task = pool.submit(sb.resolve, b.client, name, "cloud", token)
        try:
            assert entered.wait(5)
            edit = pool.submit(local_edit)
            assert started.wait(5)
            assert not finished.wait(0.3), "edit crossed the cloud check/write boundary"
        finally:
            release.set()
        cloud_task.result(timeout=10)
        edit.result(timeout=10)
    if name == "settings":
        local = cfg.read_local_settings(sb.path(name))
        assert local["model"] == "cloud" and local["local_edit"] is True
    else:
        assert cfg.read_env_file(sb.path(name)) == {"KEY": "cloud", "NEW": "retained"}


@pytest.mark.skipif(os.name == "nt", reason="POSIX 权限位不能代表 Windows ACL")
def test_private_sync_temp_is_private_before_replacement_and_on_failure(tmp_path, monkeypatch):
    """临时文件写密钥时就不可被其他用户读取；替换失败不破坏旧文件或留下密钥。"""
    import stat

    dest = tmp_path / ".env"
    dest.write_text("SYNTHETIC=old\n", encoding="utf-8")
    seen = []

    def fail(source, target):
        seen.append(source)
        assert stat.S_IMODE(source.stat().st_mode) == 0o600
        assert source.read_text(encoding="utf-8") == "SYNTHETIC=new\n"
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(cs.os, "replace", fail)
    with pytest.raises(OSError, match="synthetic replace failure"):
        cs._write(dest, "SYNTHETIC=new\n", private=True)
    assert dest.read_text(encoding="utf-8") == "SYNTHETIC=old\n"
    assert len(seen) == 1 and not seen[0].exists()


def test_nonprivate_sync_does_not_follow_stale_temp_symlink(tmp_path):
    dest = tmp_path / "settings.yaml"
    victim = tmp_path / "unrelated.txt"
    dest.write_text("old", encoding="utf-8")
    victim.write_text("untouched", encoding="utf-8")
    stale = tmp_path / "settings.yaml.sync-tmp"
    try:
        stale.symlink_to(victim)
    except (OSError, NotImplementedError):
        pytest.skip("无法创建符号链接")
    cs._write(dest, "new", private=False)
    assert victim.read_text(encoding="utf-8") == "untouched"
    assert dest.read_text(encoding="utf-8") == "new"


def test_nonprivate_sync_replace_failure_preserves_original(tmp_path, monkeypatch):
    dest = tmp_path / "settings.yaml"
    dest.write_text("old", encoding="utf-8")
    def fail(source, target):
        raise OSError("synthetic replace failure")
    monkeypatch.setattr(cs.os, "replace", fail)
    with pytest.raises(OSError, match="synthetic replace failure"):
        cs._write(dest, "new", private=False)
    assert dest.read_text(encoding="utf-8") == "old"
    assert not list(tmp_path.glob("*.sync-tmp"))


def test_nonprivate_sync_concurrent_writes_use_distinct_temps(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    dest = tmp_path / "settings.yaml"
    barrier = Barrier(2)
    replace = cs.os.replace
    sources = []

    def synchronized_replace(source, target):
        if source not in sources:  # 同一临时文件的 Windows 短暂占用重试不再等另一个已结束的线程
            sources.append(source)
            barrier.wait(timeout=5)
        replace(source, target)

    monkeypatch.setattr(cs.os, "replace", synchronized_replace)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(cs._write, dest, value, False) for value in ("first", "second")]
        for future in futures:
            future.result(timeout=10)
    assert len(set(sources)) == 2
    assert dest.read_text(encoding="utf-8") in {"first", "second"}
    assert not list(tmp_path.glob("*.sync-tmp"))

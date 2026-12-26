"""云端记忆（pi_cloud.py）。

联网部分对着 memory/supabase/shim.mjs 测：真实的迁移 SQL 跑在临时 PostgreSQL 里，前面是模仿
Supabase Auth / Data API 的接口。没装 memory/supabase 的依赖（npm ci）时这部分跳过。
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from yuandai import pi_cloud as pc
from yuandai.memory import ACTIVE, NEGATED, DeniedGuess, FileMemoryService, Memory
from yuandai.tasks import TaskStore

ROOT = Path(__file__).resolve().parent.parent
SHIM_DIR = ROOT / "memory" / "supabase"
HAVE_SHIM = (SHIM_DIR / "node_modules" / "pg").exists() and shutil.which("node") and os.geteuid() != 0


# ---------------------------------------------------------------- 不联网的部分

def test_only_publishable_keys_are_accepted():
    assert pc.check_key(" sb_publishable_abc ") == "sb_publishable_abc"
    with pytest.raises(pc.PIError, match="Secret key"):
        pc.check_key("sb_secret_abc")
    import base64
    def jwt(role):
        part = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
        return f"eyJhbGciOiJIUzI1NiJ9.{part}.sig"
    assert pc.check_key(jwt("anon"))
    with pytest.raises(pc.PIError, match="service_role"):
        pc.check_key(jwt("service_role"))
    with pytest.raises(pc.PIError):
        pc.check_key("hello")
    with pytest.raises(pc.PIError):
        pc.check_key("")


def test_migration_replays_history_in_time_order():
    a = Memory(content="用户不爱早起", source="agent_inferred", created_at=100, id="m1",
               events=[{"at": 200, "action": "negated", "reason": "猜错了"}, {"at": 300, "action": "restored"}])
    b = Memory(content="用户养了一只猫", created_at=150, id="bad id!", kind="weird", tags=["宠物"])
    ops = pc.migration_ops([a, b])
    assert [(o["type"], o["key"]) for o in ops] == [
        ("memory.add", "m1"), ("memory.add", ops[1]["key"]), ("memory.negate", "m1"), ("memory.restore", "m1")]
    assert ops[1]["key"].startswith("bad-id-") and ops[1]["kind"] == "other"
    assert ops[2]["reason"] == "猜错了" and ops[2]["at"] == 200
    assert [o["op_id"] for o in ops] == [o["op_id"] for o in pc.migration_ops([a, b])]   # 重来不会多出记录


def test_overlay_applies_unsent_changes():
    cloud = [Memory(content="甲", id="k1", created_at=1)]
    ops = [pc.add_op(Memory(content="乙", id="k2", created_at=2)), pc.status_op("k1", "negated", "不对", 3),
           pc.status_op("missing", "negated")]
    out = pc.overlay(cloud, ops)
    assert [(m.id, m.status) for m in out] == [("k1", NEGATED), ("k2", ACTIVE)]
    assert out[0].events == [{"at": 3.0, "action": "negated", "reason": "不对"}]


def test_huge_events_are_sent_as_summary_and_fingerprint():
    ev = {"seq": 1, "type": "tool.finished", "data": {"result_preview": "x" * 100000}}
    out = pc._clamp_event(ev)
    assert out["data"]["truncated"] is True and len(out["data"]["sha256"]) == 64
    assert out["data"]["bytes"] > 100000 and len(out["data"]["preview"]) == 4000
    small = {"seq": 2, "data": {"a": 1}}
    assert pc._clamp_event(small) is small
    meta = pc._clamp_meta({"task_id": "t", "answer": "y" * 30000, "api_key": "sk-secret"})
    assert len(meta["answer"]) == 20000 and meta["answer_chars"] == 30000 and meta["api_key"] == "***"


def test_writes_go_to_outbox_and_show_up_locally(tmp_path):
    svc = pc.CloudMemoryService(tmp_path / "pi")
    m = Memory(content="用户喜欢喝美式")
    svc.add(m)
    assert m.id.startswith("m") and svc.get(m.id).content == "用户喜欢喝美式"
    assert svc.add_checked(Memory(content="用户喜欢喝美式！")) is None        # 一字不差，不重复
    assert svc.negate(m.id, "换口味了") and svc.get(m.id).status == NEGATED
    now = Memory(content="用户现在喜欢喝拿铁", replaces=m.id)                 # 他说了现在喜欢什么
    svc.add(now)
    with pytest.raises(DeniedGuess):                                            # 她猜不回去
        svc.add_checked(Memory(content="用户喜欢喝美式", source="agent_inferred"))
    assert not svc.negate("nope")
    assert [o["type"] for o in svc.pending()] == ["memory.add", "memory.negate", "memory.add"]
    assert now.status == ACTIVE


# ---------------------------------------------------------------- 对着假 Supabase（真实 SQL）

def _start_shim(**extra_env):
    if not HAVE_SHIM:
        pytest.skip("没装 memory/supabase 的依赖（cd memory/supabase && npm ci --ignore-scripts）")
    p = subprocess.Popen(["node", str(SHIM_DIR / "shim.mjs")], cwd=SHIM_DIR, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env={"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "/tmp"),
                              "SHIM_TOKEN_TTL": "3600", **extra_env}, encoding="utf-8")
    line = p.stdout.readline()
    if not line:
        p.kill()
        pytest.fail("假 Supabase 没有启动：" + p.stderr.read()[-2000:])
    info = json.loads(line)
    url = f"http://127.0.0.1:{info['port']}"
    return p, {"url": url, "key": info["key"], "test": lambda path, body: httpx.post(url + path, json=body).json()}


def _stop_shim(p):
    p.stdin.close()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()


@pytest.fixture
def shim():   # 每个测试一个全新的云端（只能有一个主人）
    p, info = _start_shim()
    yield info
    _stop_shim(p)


def test_data_api_off_is_explained(tmp_path):
    """真实遇到过（2026-11-23）：Supabase 项目的 Data API 没打开，接口返回 PGRST002 “schema cache”。"""
    p, shim = _start_shim(SHIM_DATA_API_OFF="1")
    try:
        mgr = _signed_up(shim, tmp_path, "me@example.com")
        shim["test"]("/_test/confirm", {"email": "me@example.com"})
        with pytest.raises(pc.PIError) as e:
            mgr.sign_in("me@example.com", "secret123")
        assert e.value.code == "data_api_off"
        assert "Data API" in str(e.value) and "Exposed schemas" in str(e.value) and "public" in str(e.value)
        assert "schema cache" not in str(e.value)
    finally:
        _stop_shim(p)


def _signed_up(shim, tmp_path, email, name="pi"):
    mgr = pc.PIManager(tmp_path / name, shim["url"], shim["key"])
    assert mgr.sign_up(email, "secret123") == {"confirm": True}
    return mgr


def test_first_migration_withdraw_and_restore_on_second_device(shim, tmp_path):
    email = "owner@example.com"
    first = _signed_up(shim, tmp_path, email)
    shim["test"]("/_test/confirm", {"email": email})
    first.sign_in(email, "secret123")
    second = pc.PIManager(tmp_path / "dev2", shim["url"], shim["key"])
    second.sign_in(email, "secret123")

    original = FileMemoryService(tmp_path / "old.jsonl")
    original.add(Memory(id="a", content="先写结论", created_at=1000))
    assert original.negate("a", "不对")  # 旧版更正没有 intent，否定时间晚于后继的原话时间
    original.add(Memory(id="b", content="先写风险", created_at=1100, replaces="a"))
    writer = pc.CloudMemoryService(tmp_path / "pi" / "pi")
    writer.migrate_from(original.path)

    def sync_to_fresh_mirror(name, expected):
        assert writer.flush(first.client)["rejected"] == 0 and not writer.pending()
        reader = pc.CloudMemoryService(tmp_path / name)
        assert reader.refresh(second.client) == 2
        assert [m.id for m in reader.list_all() if m.status == ACTIVE] == expected
        return reader

    sync_to_fresh_mirror("imported", ["b"])
    assert writer.withdraw("b", "取消要求")
    assert sync_to_fresh_mirror("withdrawn", []).get("b").events[-1]["intent"] == "withdraw"
    assert writer.restore("a")
    assert sync_to_fresh_mirror("restored", ["a"]).get("a").events[-1]["intent"] == "restore"


def test_login_claim_sync_and_second_device(shim, tmp_path):
    mgr = _signed_up(shim, tmp_path, "owner@example.com")
    with pytest.raises(pc.PIError, match="还没确认"):
        mgr.sign_in("owner@example.com", "secret123")
    shim["test"]("/_test/confirm", {"email": "owner@example.com"})
    with pytest.raises(pc.PIError, match="邮箱或密码不对"):
        mgr.sign_in("owner@example.com", "wrong-pw")
    with pytest.raises(pc.PIError, match="已经注册过"):
        mgr.sign_up("owner@example.com", "secret123")
    mgr.sign_in("owner@example.com", "secret123")
    assert mgr.client.signed_in and mgr.client.email == "owner@example.com"
    assert oct(stat.S_IMODE((tmp_path / "pi" / "pi" / "session.json").stat().st_mode)) == "0o600"
    assert "secret123" not in (tmp_path / "pi" / "pi" / "session.json").read_text(encoding="utf-8")

    # 本机原有的记忆：一条有效、一条被否定后又撤回、一条学到的做事方法
    old = FileMemoryService(tmp_path / "facts.jsonl")
    old.add(Memory(content="用户家的狗叫旺财", created_at=1000, id="m1", kind="fact"))
    old.add(Memory(content="用户不爱早起", source="agent_inferred", created_at=1001, id="m2"))
    old.negate("m2", "猜错了")
    old.add(Memory(content="说到天气先问城市", source="agent_inferred", kind="lesson", created_at=1002, id="m3"))
    before = (tmp_path / "facts.jsonl").read_text(encoding="utf-8")

    svc = pc.CloudMemoryService(tmp_path / "pi" / "pi")
    info = svc.migrate_from(tmp_path / "facts.jsonl")
    assert info["memories"] == 3 and info["ops"] == 4
    backup = Path(info["backup"])
    assert backup.read_text(encoding="utf-8") == before and not os.access(backup, os.W_OK) or os.geteuid() == 0
    assert svc.migrate_from(tmp_path / "facts.jsonl")["at"] == info["at"]   # 只搬一次
    assert len(svc.list_all()) == 3                                        # 还没发出去也看得到

    tasks = TaskStore(tmp_path / "tasks")
    run = tasks.start("帮我读 a.txt", session_id="s1", model="m")
    run.event("tool.called", name="read_file", args={"path": "a.txt", "api_key": "sk-abcdefghijklmnop"})
    run.event("tool.finished", ok=False, result_preview="错误：没有这个文件")
    run.update(status="failed")
    mgr.attach(svc, lambda: tasks)
    mgr.sync.stop()   # 测试里手动同步
    assert mgr.sync.cycle(mgr.client, force_refresh=True), mgr.sync.status
    assert svc.pending() == [] and mgr.sync.shipper.unsent() == 0
    stats = mgr.client.rpc("pi_stats")
    assert stats["memories"] == 3 and stats["active"] == 2 and stats["tasks"] == 1 and stats["events"] == len(tasks.events(run.task_id))
    tl = mgr.client.rpc("pi_task_timeline", task_id=run.task_id)
    assert tl["missing"] == [] and tl["task"]["status"] == "failed"
    called = next(e for e in tl["events"] if e["type"] == "tool.called")
    assert called["data"]["args"]["api_key"] == "***"            # 密钥没有上云
    assert any(e["data"].get("result_preview") == "错误：没有这个文件" for e in tl["events"])
    m2 = next(m for m in svc.list_all() if m.id == "m2")
    assert m2.status == NEGATED and m2.events[0]["reason"] == "猜错了"

    # 重发：回执丢了（例如断网）→ 同样的改动再发一遍，云端不会多出记录
    svc.add(Memory(content="用户周末去爬山", created_at=2000))
    op = svc.pending()[0]
    first = mgr.client.rpc("pi_apply", ops=[op])["receipts"][0]
    assert first["status"] == "applied"
    svc.flush(mgr.client)
    assert json.loads(svc.receipts_path.read_text(encoding="utf-8").splitlines()[-1])["receipt"]["replayed"] is True
    assert mgr.client.rpc("pi_stats")["memories"] == 4

    # 任务继续进行：只发新的事件；不会重复
    run2 = tasks.reopen(run.task_id)
    run2.event("task.completed", answer="文件不存在")
    run2.update(status="completed", answer="文件不存在")
    assert mgr.sync.cycle(mgr.client)
    tl = mgr.client.rpc("pi_task_timeline", task_id=run.task_id)
    assert tl["task"]["status"] == "completed" and tl["missing"] == []
    assert [e["seq"] for e in tl["events"]] == sorted({e["seq"] for e in tl["events"]})

    # 第二台设备：同一个账号登录，看到同一份记忆
    mgr2 = pc.PIManager(tmp_path / "dev2", shim["url"], shim["key"])
    mgr2.sign_in("owner@example.com", "secret123")
    svc2 = pc.CloudMemoryService(tmp_path / "dev2" / "pi")
    svc2.refresh(mgr2.client)
    assert {m.content for m in svc2.list_all()} == {m.content for m in svc.list_all()}
    # 12-05 以新的为准：m2 他只否定、没说正确的 → 那边可以再猜，云端也收
    again = svc2.add_checked(Memory(content="用户不爱早起", source="agent_inferred", created_at=2000))
    assert again is not None
    svc2.flush(mgr2.client)
    assert svc2.pending() == [] and not svc2.rejected
    # 他又否定、这次说了正确的
    svc2.negate(again.id, "不对")
    svc2.add(Memory(content="用户每天六点起", replaces=again.id, created_at=2100))
    svc2.flush(mgr2.client)
    with pytest.raises(DeniedGuess):
        svc2.add_checked(Memory(content="用户不爱早起", source="agent_inferred"))
    # 另一台没刷新（镜像旧）没拦住、照样发上去：云端顺着更正找到他说的，拒绝，原因记下来
    guess = Memory(content="用户不爱早起。", source="agent_inferred", id="dup", created_at=3000)
    svc.cache.add(guess)
    svc.enqueue([pc.add_op(guess)])
    svc.flush(mgr.client)
    assert svc.rejected[-1]["error"] == "overrides_user" and svc.rejected[-1]["text"] == "你说过正确的是什么，她不能猜着推翻"
    svc.refresh(mgr.client)
    assert "dup" not in {m.id for m in svc.list_all()}
    assert "用户每天六点起" in {m.content for m in svc.list_all() if m.status == ACTIVE}

    # 别的账号：登录后不是主人 → 拒绝并自动退出
    other = _signed_up(shim, tmp_path, "other@example.com", "dev3")
    shim["test"]("/_test/confirm", {"email": "other@example.com"})
    with pytest.raises(pc.PIError, match="不是这份云端记忆的主人"):
        other.sign_in("other@example.com", "secret123")
    assert not other.client.signed_in

    # 凭证过期：自动续期（续期凭证用一次就换新的）
    old_refresh = mgr.client.session["refresh_token"]
    shim["test"]("/_test/expire", {})
    assert mgr.client.rpc("pi_whoami")["owner"] is True
    assert mgr.client.session["refresh_token"] != old_refresh
    mgr.client.session["expires_at"] = 0       # 本机也认为过期了：先续期再调用
    assert mgr.client.rpc("pi_whoami")["owner"] is True

    # 续期凭证失效（例如在别处被注销）：提示重新登录，不会一直报看不懂的错
    mgr.client.session["refresh_token"] = "rt_gone"
    mgr.client.session["expires_at"] = 0
    with pytest.raises(pc.PIError, match="重新登录"):
        mgr.client.rpc("pi_whoami")
    assert not mgr.client.signed_in
    assert mgr.sync.cycle(mgr.client) is False and "登录" in mgr.sync.status["last_error"]


def test_wrong_key_and_unreachable_cloud(shim, tmp_path):
    bad = pc.PIManager(tmp_path / "x", shim["url"], "sb_publishable_wrong")
    with pytest.raises(pc.PIError, match="Publishable key 不对"):
        bad.sign_in("a@example.com", "secret123")
    down = pc.PIManager(tmp_path / "y", "http://127.0.0.1:9", shim["key"])
    with pytest.raises(pc.PIError, match="连不上云端"):
        down.sign_in("a@example.com", "secret123")


def test_web_api_login_migrates_and_switches_to_cloud(shim, tmp_path):
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                     environ={})
    c = TestClient(create_app(state), base_url="http://127.0.0.1:8765")
    c.post("/api/memories", json={"content": "我喜欢简洁的回答", "tags": []})
    mid = c.get("/api/memories").json()["memories"][0]["id"]
    c.post(f"/api/memories/{mid}/forget", json={"reason": "现在想要详细点"})

    s = c.get("/api/pi").json()
    assert s["key_saved"] and s["key_builtin"] and s["active"] is False and s["url"] == pc.DEFAULT_URL   # 12-04 起 Key 写在程序里
    r = c.post("/api/pi/config", json={"url": shim["url"], "key": "sb_secret_nope"})
    assert r.status_code == 400 and "Secret key" in r.json()["detail"]
    r = c.post("/api/pi/config", json={"url": shim["url"], "key": shim["key"]})
    assert r.status_code == 200 and r.json()["key_saved"] and shim["key"] not in r.text
    assert f"{pc.KEY_ENV}={shim['key']}" in (tmp_path / ".env").read_text(encoding="utf-8")

    r = c.post("/api/pi/login", json={"email": "me@example.com", "password": "secret123"})
    assert r.status_code == 400 and "邮箱或密码不对" in r.json()["detail"]
    r = c.post("/api/pi/signup", json={"email": "me@example.com", "password": "secret123"})
    assert r.status_code == 200 and r.json()["confirm"] is True
    r = c.post("/api/pi/login", json={"email": "me@example.com", "password": "secret123"})
    assert r.status_code == 400 and "还没确认" in r.json()["detail"]
    shim["test"]("/_test/confirm", {"email": "me@example.com"})
    r = c.post("/api/pi/login", json={"email": "me@example.com", "password": "secret123"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["signed_in"] and d["active"] and d["email"] == "me@example.com"
    assert d["migrated_now"]["memories"] == 1 and d["migration"]["backup"].startswith("facts-before-cloud-")
    assert isinstance(state.memory, pc.CloudMemoryService) and state.agent.memory is state.memory
    assert state.keeper.memory is state.memory

    state.pi.sync.stop()
    d = c.post("/api/pi/sync").json()
    assert d["last_error"] == "" and d["pending"] == 0, d
    mems = c.get("/api/memories").json()
    assert mems["cloud"] is True and mems["memories"][0]["status"] == "negated"
    # 网页上的增删改都走云端
    c.post("/api/memories", json={"content": "我在仁川", "tags": ["地点"]})
    new_id = next(m["id"] for m in c.get("/api/memories").json()["memories"] if m["content"] == "我在仁川")
    c.post(f"/api/memories/{mid}/restore")
    assert c.get("/api/pi").json()["pending"] == 2
    d = c.post("/api/pi/sync").json()
    assert d["pending"] == 0 and d["last_error"] == ""
    cloud = {m["key"]: m for m in state.pi.client.rpc("pi_memory_list")["memories"]}
    assert cloud[new_id]["tags"] == ["地点"] and cloud[mid]["status"] == "active"
    assert [e["action"] for e in cloud[mid]["events"]] == ["negated", "restored"]

    # 重启：直接用云端记忆，不会再搬一次
    st2 = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                   environ={pc.KEY_ENV: shim["key"]})
    assert isinstance(st2.memory, pc.CloudMemoryService) and st2.pi.client.signed_in
    assert {m.id for m in st2.memory.list_all()} == {mid, new_id}
    st2.pi.stop()

    # 退出登录：改动先存在本机，状态里说清楚
    d = c.post("/api/pi/logout").json()
    assert d["signed_in"] is False and d["active"] is True
    c.post("/api/memories", json={"content": "离线时记下的", "tags": []})
    d = c.post("/api/pi/sync").json()
    assert d["pending"] == 1 and "还没有登录" in d["last_error"]
    r = c.post("/api/pi/login", json={"email": "me@example.com", "password": "secret123"})
    assert r.status_code == 200 and r.json()["migrated_now"] is None
    assert c.post("/api/pi/sync").json()["pending"] == 0

    # 确认邮件链接带回来的凭证：页面能打开，凭证交给后台后能登录
    assert "邮箱已确认" in c.get("/pi/confirmed").text
    c.post("/api/pi/logout")
    tok = httpx.post(shim["url"] + "/auth/v1/token", params={"grant_type": "password"}, headers={"apikey": shim["key"]},
                     json={"email": "me@example.com", "password": "secret123"}).json()
    r = c.post("/api/pi/session", json={"access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
                                        "expires_in": 3600})
    assert r.status_code == 200 and r.json()["signed_in"], r.text
    # 另一个账号的凭证：不是主人，拒绝并退出
    c.post("/api/pi/signup", json={"email": "other@example.com", "password": "secret123"})
    shim["test"]("/_test/confirm", {"email": "other@example.com"})
    r = c.post("/api/pi/login", json={"email": "other@example.com", "password": "secret123"})
    assert r.status_code == 400 and "不是这份云端记忆的主人" in r.json()["detail"]
    assert c.get("/api/pi").json()["signed_in"] is False
    state.pi.stop()


def test_null_characters_do_not_block_sync(shim, tmp_path):
    """真实遇到过（2026-11-27）：工具结果里夹着空字符（\\x00），云端报 “unsupported Unicode escape sequence”，
    整次同步一直失败。现在发之前清掉；万一某个任务的内容云端还是不收，也只影响那一个任务。"""
    mgr = _signed_up(shim, tmp_path, "nul@example.com")
    shim["test"]("/_test/confirm", {"email": "nul@example.com"})
    mgr.sign_in("nul@example.com", "secret123")
    with pytest.raises(pc.PIError, match="Unicode"):                 # 先确认云端确实不收空字符
        _raise(mgr.client.http.post(
            f"{mgr.client.url}/rest/v1/rpc/pi_task_append",
            content=json.dumps({"task_id": "t-raw", "meta": {"goal": "a\x00b"}, "events": []}),
            headers={"apikey": mgr.client.key, "Authorization": f"Bearer {mgr.client._token()}",
                     "Content-Type": "application/json"}))

    svc = pc.CloudMemoryService(tmp_path / "pi" / "pi")
    svc.add(Memory(content="用户的日志里有\x00空字符", created_at=3000, id="mz"))
    tasks = TaskStore(tmp_path / "tasks")
    bad = tasks.start("读一个二进制文件", session_id="s1", model="m")
    bad.event("tool.finished", ok=True, result_preview="PK\x03\x04\x00\x00 二进制\udcff")
    bad.update(status="completed")
    good = tasks.start("说你好", session_id="s1", model="m")
    good.event("model.answer", text="你好")
    good.update(status="completed")
    mgr.attach(svc, lambda: tasks)
    mgr.sync.stop()
    assert mgr.sync.cycle(mgr.client, force_refresh=True), mgr.sync.status
    assert svc.pending() == [] and mgr.sync.shipper.unsent() == 0
    tl = mgr.client.rpc("pi_task_timeline", task_id=bad.task_id)
    assert tl["missing"] == []
    preview = next(e for e in tl["events"] if e["type"] == "tool.finished")["data"]["result_preview"]
    assert "\x00" not in preview and "二进制" in preview
    assert any(m.content == "用户的日志里有空字符" for m in svc.list_all())


def _raise(r: httpx.Response) -> None:
    if r.status_code >= 400:
        raise pc._rpc_error(r)


def test_one_task_the_cloud_refuses_does_not_block_the_others(tmp_path):
    """某个任务的内容云端怎么都不收：逐条发，发不了的那条换成说明；别的任务照常发。"""
    tasks = TaskStore(tmp_path / "tasks")
    a = tasks.start("任务 A", session_id="s", model="m")
    a.event("tool.finished", result_preview="云端不收的内容")
    a.event("model.answer", text="好了")
    a.update(status="completed")
    b = tasks.start("任务 B", session_id="s", model="m")
    b.event("model.answer", text="B 好了")
    b.update(status="completed")
    sent = []

    class Client:
        def rpc(self, fn, **args):
            if any("云端不收" in json.dumps(e, ensure_ascii=False) for e in args["events"]):
                raise pc.PIError("pi_bad_request", "发给云端的内容格式不对")
            sent.append((args["task_id"], [e["seq"] for e in args["events"]], [e.get("data", {}).get("unsendable") for e in args["events"]]))
            return {"stored": len(args["events"])}

    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    sh.ship(Client())
    by = {}
    for tid, seqs, flags in sent:
        for s, f in zip(seqs, flags):
            by.setdefault(tid, []).append((s, bool(f)))
    assert [s for s, _ in by[a.task_id]] == sorted(s for s, _ in by[a.task_id])     # 序号不断
    assert any(f for _, f in by[a.task_id]) and b.task_id in by
    assert sh.unsent() == 0 and any(p["task_id"] == a.task_id and p["substituted"] for p in sh.problems)
    assert pc.TaskShipper(tmp_path, lambda: tasks).problems == sh.problems

    class Down:
        def rpc(self, fn, **args):
            raise pc.PIError("network", "连不上云端")
    c = tasks.start("任务 C", session_id="s", model="m")
    c.update(status="completed")
    with pytest.raises(pc.PIError):                     # 连不上：整次停下，过会儿再来（不当成“这个任务坏了”）
        pc.TaskShipper(tmp_path, lambda: tasks).ship(Down())
    assert pc.clean_json({"a\x00": ["x\x00y", 1, {"z": "\udcff"}]}) == {"a": ["xy", 1, {"z": "?"}]}


def test_project_tasks_are_shipped_too_with_their_source(tmp_path):
    """12-04：她做赚钱项目的任务以前不发云端，项目卡在哪一条都看不到。现在和聊天的一起发，meta.source 标出是哪个项目。"""
    chat = TaskStore(tmp_path / "tasks")
    proj = TaskStore(tmp_path / "ventures" / "v1" / "data" / "tasks")
    a = chat.start("聊天", session_id="s", model="m")
    a.update(status="completed")
    b = proj.start("做项目：千图网", session_id="s", model="m")
    b.event("model.answer", text="卡在登录")
    b.update(status="partial")
    sent = {}

    class Client:
        def rpc(self, fn, **args):
            sent.setdefault(args["task_id"], []).append(args["meta"])
            return {"stored": len(args["events"])}
    sh = pc.TaskShipper(tmp_path, lambda: [(chat, ""), (proj, "venture:v1")])
    assert sh.unsent() == 2
    sh.ship(Client())
    assert "source" not in sent[a.task_id][-1] and sent[b.task_id][-1]["source"] == "venture:v1"
    assert sh.unsent() == 0 and pc.TaskShipper(tmp_path, lambda: None).unsent() == 0


def test_server_lists_each_projects_task_store(tmp_path):
    from types import SimpleNamespace
    from yuandai.server import AppState
    (tmp_path / "v1" / "data" / "tasks").mkdir(parents=True)
    (tmp_path / "v2" / "files").mkdir(parents=True)                     # 还没做过：没有任务库
    st = SimpleNamespace(tasks="chat", agent=SimpleNamespace(ventures=SimpleNamespace(root=tmp_path)))
    got = AppState._cloud_task_stores(st)
    assert got[0] == ("chat", "") and [t for _, t in got[1:]] == ["venture:v1"]
    assert AppState._cloud_task_stores(SimpleNamespace(tasks="chat", agent=None)) == [("chat", "")]


def test_login_book_round_trip_through_the_real_migration(shim, tmp_path):
    """账号密码本（logins.py → pi_login_save / pi_login_list）对着真实迁移 SQL 跑一遍。"""
    from yuandai import logins
    mgr = _signed_up(shim, tmp_path, "owner@example.com")
    shim["test"]("/_test/confirm", {"email": "owner@example.com"})
    mgr.sign_in("owner@example.com", "secret123")
    t = {x.name: x for x in logins.tools(logins.LoginBook(lambda: mgr.client))}
    assert "存好了" in t["save_login"].fn(site="node.example/admin", password="dawn2867.", note="代理后台")
    t["save_login"].fn(site="node.example/admin", password="dawn2867.new")
    out = t["find_login"].fn(site="https://node.example/admin")
    assert "dawn2867.new" in out and out.count("\n") == 0     # 新密码为准，只剩一条


def test_her_own_lessons_keep_who_wrote_them_through_the_cloud():
    """云端只认 manual/agent/auto：她自己练出来的、出门学的以前被说成“他亲手写的”（manual），清垃圾时也就不敢动。"""
    for via in ("evolve", "outing"):
        op = pc.add_op(Memory(content="做事方法", id="k" + via, kind="lesson", via=via, tags=["tool:search"]))
        assert op["via"] == "agent" and op["tags"] == [f"via:{via}", "tool:search"]
        back = pc.memory_from_op(op)
        assert back.via == via and back.tags == ["tool:search"]
        row = {**op, "status": "active"}
        assert pc.memory_from_cloud(row).via == via and pc.memory_from_cloud(row).tags == ["tool:search"]
    for via in ("manual", "agent", "auto"):
        op = pc.add_op(Memory(content="x", id="k", via=via))
        assert op["via"] == via and not any(t.startswith("via:") for t in op["tags"])
    # 改之前传上去的：manual + 她推断的做事方法 = 她自己学的；他手写的照旧是 manual
    old = {"key": "m1", "content": "先看清条件", "kind": "lesson", "via": "manual", "source": "agent_inferred", "tags": []}
    assert pc.memory_from_cloud(old).via == "evolve"
    assert pc.memory_from_cloud({**old, "source": "user_stated"}).via == "manual"

"""清掉记忆里的垃圾（2026-12-05）。

他说：“不删除的只是记忆，而不是其他设置，记忆中如果有些无用的垃圾数据也可以清除，比如语音输入转错的，
一些误输入的，并非是真的记忆，不要死板。”——真的记忆照旧只能否定；语音转错、误输入、不是记忆的可以清掉。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from yuandai import pi_cloud as pc
from yuandai.memory import FileMemoryService, Memory
from yuandai.memory_core import CoreIndex
from yuandai.server import AppState

from test_pi_cloud import _signed_up, _start_shim, _stop_shim   # noqa: E402  同一套假 Supabase


@pytest.fixture
def shim():
    p, info = _start_shim()
    yield info
    _stop_shim(p)


def test_file_purge_removes_and_keeps_text_locally(tmp_path):
    mem = FileMemoryService(tmp_path / "facts.jsonl")
    mem.add(Memory(content="用户家的狗叫旺财", id="m1", kind="fact"))
    mem.add(Memory(content="而而而起来吧那个", id="m2", via="auto", source="agent_inferred"))
    with pytest.raises(ValueError):
        mem.purge("m1", "不想要了")                         # 真的记忆不能随便清，只能否定
    assert mem.purge("m2", "junk:asr") is True
    assert [m.id for m in mem.list_all()] == ["m1"]
    assert mem.purge("m2", "junk:asr") is False             # 已经没了
    kept = [json.loads(x) for x in (tmp_path / "purged.jsonl").read_text(encoding="utf-8").splitlines()]
    assert kept[0]["reason"] == "junk:asr" and kept[0]["memory"]["content"] == "而而而起来吧那个"   # 判断错了还找得回


def test_cloud_purge_reaches_cloud_and_other_machines(shim, tmp_path):
    mgr = _signed_up(shim, tmp_path, "me@example.com")
    shim["test"]("/_test/confirm", {"email": "me@example.com"})
    mgr.sign_in("me@example.com", "secret123")
    svc = pc.CloudMemoryService(tmp_path / "pi" / "pi")
    mgr.attach(svc, lambda: None)
    mgr.sync.stop()
    svc.add(Memory(content="用户家的狗叫旺财", id="m1", kind="fact"))
    svc.add(Memory(content="嗯嗯那个测试测试", id="m2", via="agent", source="agent_inferred"))
    assert mgr.sync.cycle(mgr.client, force_refresh=True), mgr.sync.status
    assert {x["key"] for x in mgr.client.rpc("pi_memory_list")["memories"]} == {"m1", "m2"}

    assert svc.purge("m2", "junk:typo")
    assert [m.id for m in svc.list_all()] == ["m1"]          # 本机马上没了
    assert mgr.sync.cycle(mgr.client, force_refresh=True), mgr.sync.status
    assert svc.pending() == [] and not svc.rejected
    assert [x["key"] for x in mgr.client.rpc("pi_memory_list")["memories"]] == ["m1"]   # 云端也没了

    # 另一台电脑：拉下来就没有这条（不用墓碑，云端那份就是准的）
    other = pc.CloudMemoryService(tmp_path / "pc2")
    other.refresh(mgr.client)
    assert [m.id for m in other.list_all()] == ["m1"]


def test_pending_purge_not_brought_back_by_refresh(shim, tmp_path):
    """清了但还没发出去时拉了一次云端：不能又冒出来。"""
    mgr = _signed_up(shim, tmp_path, "me@example.com")
    shim["test"]("/_test/confirm", {"email": "me@example.com"})
    mgr.sign_in("me@example.com", "secret123")
    svc = pc.CloudMemoryService(tmp_path / "pi" / "pi")
    mgr.attach(svc, lambda: None)
    mgr.sync.stop()
    svc.add(Memory(content="啊啊啊啊", id="m2", via="auto", source="agent_inferred"))
    assert mgr.sync.cycle(mgr.client)
    svc.purge("m2", "junk:asr")
    svc.refresh(mgr.client)                                   # 云端还有，待发送里有清理
    assert svc.list_all() == []


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply

    def chat(self, messages, tools):
        return {"content": json.dumps(self.reply, ensure_ascii=False)}


def test_classify_reports_junk_but_never_core_or_used(tmp_path):
    core = CoreIndex(tmp_path / "core.json")
    ms = [Memory(content="用户叫小林", id="a", kind="fact"), Memory(content="而而而起来吧", id="b", kind="fact"),
          Memory(content="asdfgh", id="c", kind="fact"), Memory(content="用户对花生过敏", id="d", kind="fact")]
    (tmp_path / "core.json").write_text(json.dumps({"items": {"d": {"core": True, "by": "use", "ask": False, "limit": 0}}}), encoding="utf-8")
    found = []
    reply = {"core": ["a"], "asks": [], "limits": {}, "junk": {"a": "asr", "b": "asr", "c": "typo", "zz": "asr", "d": "asr"}}
    core.classify(ms, lambda: FakeLLM(reply), on_junk=found.extend)
    assert found == [("b", "junk:asr"), ("c", "junk:typo")]   # 常记着的、用过的、不认识的编号都不算
    assert core.pending(ms) == []


def test_old_classified_memories_get_one_junk_check(tmp_path):
    core = CoreIndex(tmp_path / "core.json")
    (tmp_path / "core.json").write_text(json.dumps({"items": {"a": {"core": False, "by": "model", "at": 1}}}), encoding="utf-8")
    assert [m.id for m in core.pending([Memory(content="x", id="a")])] == ["a"]


def test_auto_purge_only_what_she_recorded(tmp_path):
    """自动清只清她自己记下的；他在记忆页亲手写的，要删他自己点“删除”。"""
    mem = FileMemoryService(tmp_path / "facts.jsonl")
    mem.add(Memory(content="嗯那个而而", id="auto1", via="auto", source="agent_inferred"))
    mem.add(Memory(content="说的是那个那个", id="agent1", via="agent", source="user_stated"))
    mem.add(Memory(content="asdf", id="manual1", via="manual", source="user_stated"))
    fake = SimpleNamespace(memory=mem)
    n = AppState._purge_junk(fake, [("auto1", "junk:asr"), ("agent1", "junk:asr"), ("manual1", "junk:typo"), ("nope", "junk:asr")])
    assert n == 1 and {m.id for m in mem.list_all()} == {"agent1", "manual1"}


def test_purge_endpoint(tmp_path):
    import httpx
    from fastapi.testclient import TestClient
    from yuandai.server import create_app
    cfg = tmp_path / "config.yaml"
    (tmp_path / "work").mkdir()
    cfg.write_text(f"working_dir: {tmp_path / 'work'}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    c = TestClient(create_app(state, transport=httpx.MockTransport(lambda r: httpx.Response(404))), base_url="http://127.0.0.1:8765")
    mid = c.post("/api/memories", json={"content": "asdfgh 测试", "tags": [], "kind": "fact"}).json()["memory"]["id"]
    assert c.post(f"/api/memories/{mid}/purge").json() == {"ok": True}
    assert all(m["id"] != mid for m in c.get("/api/memories").json()["memories"])
    assert c.post(f"/api/memories/{mid}/purge").status_code == 404
    # 删掉的进“最近删除”，30 天内能找回（12-05 他定的：本地删的保留 30 天后彻底删除，不要云端回收站）
    gone = c.get("/api/memories/recently-deleted").json()
    assert gone["days"] == 30 and gone["items"][0]["id"] == mid and gone["items"][0]["days_left"] == 30
    assert gone["items"][0]["content"] == "asdfgh 测试" and gone["items"][0]["why"] == "你删的"
    back = c.post(f"/api/memories/recently-deleted/{mid}/take-back").json()
    assert back["ok"] and back["memory"]["content"] == "asdfgh 测试" and back["memory"]["id"] != mid
    assert any(m["content"] == "asdfgh 测试" and m["status"] == "active" for m in c.get("/api/memories").json()["memories"])
    assert c.get("/api/memories/recently-deleted").json()["items"] == []                 # 找回了就不在“最近删除”里
    assert c.post(f"/api/memories/recently-deleted/{mid}/take-back").status_code == 404


def test_recently_deleted_is_purged_after_30_days(tmp_path):
    """过了 30 天，“最近删除”里的原文彻底删掉（文件里也不留）。"""
    import time as _t
    from yuandai.memory import PURGED_DAYS, prune_purged, recently_deleted, take_back
    mem = FileMemoryService(tmp_path / "facts.jsonl")
    for i in range(3):
        mem.add(Memory(content=f"啊啊啊{i}", id=f"j{i}", via="auto", source="agent_inferred"))
        mem.purge(f"j{i}", "junk:asr")
    path = tmp_path / "purged.jsonl"
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    rows[0]["at"] = _t.time() - (PURGED_DAYS + 1) * 86400                        # 31 天前删的
    rows[1]["at"] = _t.time() - (PURGED_DAYS - 1) * 86400                        # 29 天前删的：还剩 1 天
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    assert [(d["id"], d["days_left"]) for d in recently_deleted(tmp_path)] == [("j2", 30), ("j1", 1)]
    assert "啊啊啊0" not in path.read_text(encoding="utf-8")                      # 彻底删了
    assert take_back(tmp_path, "j0") is None
    m = take_back(tmp_path, "j1")
    assert m.content == "啊啊啊1" and m.status == "active" and m.id == "" and m.events[-1]["reason"] == "从最近删除找回"
    assert [r["memory"]["id"] for r in prune_purged(tmp_path)] == ["j2"]

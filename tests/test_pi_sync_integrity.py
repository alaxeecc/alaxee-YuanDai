"""PI 客户端收发边界：临时目录、合成数据和假 RPC，不启动服务或后台线程。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from yuandai import checkup, diagnostics, pi_cloud as pc
from yuandai.memory import ACTIVE, NEGATED, FileMemoryService, Memory, recently_deleted


@pytest.fixture(autouse=True)
def ledger(monkeypatch):
    calls = []
    monkeypatch.setattr(checkup, "mark", lambda *a, **kw: None)
    monkeypatch.setattr(checkup, "fell_back", lambda cap, why: calls.append((cap, str(why))))
    monkeypatch.setattr(diagnostics, "report_exc", lambda *a, **kw: None)
    return calls


class Tasks:
    def __init__(self, **counts):
        self.rows = {tid: [{"seq": i, "event_id": f"{tid}:{i}", "task_id": tid, "ts": i,
                            "type": "test", "data": {"number": i}} for i in range(1, n + 1)]
                     for tid, n in counts.items()}
        self.meta = [{"task_id": tid, "created": i, "updated": 10, "last_seq": n}
                     for i, (tid, n) in enumerate(counts.items())]

    def list(self, **kwargs):
        return self.meta

    def events(self, tid):
        return self.rows[tid]

    def _last_seq(self, tid):
        return max((e["seq"] for e in self.rows[tid]), default=0)


class Append:
    signed_in = True

    def __init__(self, errors=None):
        self.errors = errors or {}
        self.calls, self.saved = [], {}

    def rpc(self, fn, *, task_id, events, meta):
        assert fn == "pi_task_append" and len(events) <= 100
        self.calls.append((task_id, events))
        stored = duplicate = 0
        problems = []
        for event in events:
            eid = event["event_id"]
            if eid in self.errors:
                problems.append({"event_id": eid, "error": self.errors[eid]})
            elif eid in self.saved:
                assert self.saved[eid] == event
                duplicate += 1
            else:
                self.saved[eid] = event
                stored += 1
        return {"stored": stored, "duplicate": duplicate, "problems": problems[::-1],
                "last_seq": max((e["seq"] for e in self.saved.values() if e["task_id"] == task_id), default=0)}


@pytest.mark.parametrize("bad", [1, 2, 3, 100, 101, 202])
def test_partial_or_last_rejection_survives_batches_and_restart(tmp_path, bad):
    tasks = Tasks(a=202, b=1)
    cloud = Append({f"a:{bad}": "bad_event"})
    cloud.saved["a:4"] = tasks.rows["a"][3]  # 丢过回执：原文相同的 duplicate 算确认
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    assert sh.ship(cloud) == 201 and "b:1" in cloud.saved
    assert sh.unsent() == 1
    cur = json.loads(sh.path.read_text(encoding="utf-8"))["a"]
    assert cur["seq"] == bad - 1 and cur.get("updated") != 10
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    assert sh.unsent() == 1
    assert any(p["task_id"] == "a" and p["seq"] == bad and p["permanent"] for p in sh.problems)
    cloud.calls.clear()
    sh.ship(cloud)
    assert not cloud.calls  # 确定拒收不反复空转；后来的新事件仍能发送
    tasks = Tasks(a=203, b=1)
    sh.ship(cloud)
    assert [e["seq"] for _, batch in cloud.calls for e in batch] == [203]
    assert sh.unsent() == 1


def test_duplicate_replay_is_ok_but_conflict_is_unresolved(tmp_path):
    tasks = Tasks(a=4, b=1)
    cloud = Append({"a:2": "conflict", "a:3": "bad_event"})
    cloud.saved["b:1"] = tasks.rows["b"][0]
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    assert sh.ship(cloud) == 2 and sh.unsent() == 1
    assert {(p["seq"], p["error"]) for p in sh.problems} == {(2, "conflict"), (3, "bad_event")}
    assert json.loads(sh.path.read_text(encoding="utf-8"))["b"]["seq"] == 1


def test_retryable_rpc_error_never_substitutes_and_does_not_starve_next_task(tmp_path):
    tasks = Tasks(a=102, b=1)
    cloud, attempts = Append(), []

    def send(fn, **kw):
        events = kw["events"]
        attempts.extend(events)
        if any(e["task_id"] == "a" and e["seq"] == 101 and not e["data"].get("unsendable") for e in events):
            raise pc.PIError("rpc_error", "合成：暂时无法保存")
        return cloud.rpc(fn, **kw)

    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    sh.ship(SimpleNamespace(rpc=send))
    assert "b:1" in cloud.saved and not any(e["data"].get("unsendable") for e in attempts)
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    assert sh.unsent() == 1 and sh.problems[-1]["retryable"]
    cloud.calls.clear()
    assert sh.ship(cloud) == 2 and sh.unsent() == 0 and not sh.problems
    assert cloud.calls == [("a", tasks.rows["a"][100:])]


@pytest.mark.parametrize("reply", [
    {"stored": 1}, {"stored": 0, "duplicate": True}, {"stored": 2, "last_seq": 1},
    {"stored": 1, "problems": [{"event_id": "x", "error": "conflict"}]},
    {"stored": 0, "problems": [{"event_id": "a:1", "error": "conflict"}] * 2},
    {"stored": 1, "problems": [{"event_id": "a:1", "error": "retry_later"}]}, None,
])
def test_unaccounted_task_batch_is_retryable(tmp_path, reply):
    tasks, cloud = Tasks(a=2, b=1), Append()
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    sh.ship(SimpleNamespace(rpc=lambda fn, **kw: reply if kw["task_id"] == "a" else cloud.rpc(fn, **kw)))
    assert "b:1" in cloud.saved and sh.unsent() == 1 and sh.problems[-1]["retryable"]
    assert sh.ship(cloud) == 2 and sh.unsent() == 0


@pytest.mark.parametrize("gap", [1, 2, 3])
def test_local_gap_including_meta_tail_is_not_completion(tmp_path, gap):
    tasks, cloud = Tasks(a=3), Append()
    missing = tasks.rows["a"].pop(gap - 1)
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    sh.ship(cloud)
    assert sh.unsent() == 1
    tasks.rows["a"].append(missing)
    sh.ship(cloud)
    assert sh.unsent() == 0 and len(cloud.saved) == 3


def test_old_success_cursor_is_still_readable(tmp_path):
    tasks = Tasks(a=1)
    (tmp_path / "tasks_sent.json").write_text(json.dumps({"a": {"seq": 1, "updated": 10}}), encoding="utf-8")
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    assert sh.unsent() == 0 and sh.ship(Append()) == 0


def test_task_gap_reuses_sync_status_and_fallback(tmp_path, ledger):
    cloud = Append({"a:1": "conflict"})
    sh = pc.TaskShipper(tmp_path, lambda: Tasks(a=2))
    sync = pc.PISync(SimpleNamespace(flush=lambda c: {"applied": 0}, refresh=lambda c: None), sh, lambda: cloud)
    assert not sync.cycle(cloud)
    assert sync.status["last_error"] and not sync.status["last_sync"] and ledger[-1][0] == "cloud_sync"


class Apply:
    signed_in = True

    def __init__(self, reply=None, cloud=()):
        self.cloud = list(cloud)
        self.reply = reply
        self.calls = []

    def rpc(self, fn, **kw):
        if fn == "pi_memory_list":
            return {"memories": self.cloud}
        assert fn == "pi_apply"
        ops = kw["ops"]
        self.calls.append([o["op_id"] for o in ops])
        rows = [{"op_id": o["op_id"], "status": "applied"} for o in ops]
        return {"receipts": self.reply(rows) if self.reply else rows}


def _two(root):
    svc = pc.CloudMemoryService(root)
    svc.add(Memory(id="one", content="合成甲"))
    svc.add(Memory(id="two", content="合成乙"))
    return svc


def _receipts(svc):
    return [json.loads(line) for line in svc.receipts_path.read_text(encoding="utf-8").splitlines()]


def test_out_of_order_receipts_link_rejection_to_its_own_operation(tmp_path):
    svc = _two(tmp_path)
    one, two = svc.pending()
    client = Apply(lambda rows: [{**rows[1], "replayed": True},
                                 {**rows[0], "status": "rejected", "error": "bad_content"}], cloud=[two])
    result = svc.flush(client)
    assert result["sent"] == 2 and result["applied"] == 1 and not svc.pending()
    assert all(r["op"]["op_id"] == r["receipt"]["op_id"] for r in _receipts(svc))
    row = svc.rejected[-1]
    assert (row["key"], row["content"], row["op_id"], row["status"]) == ("one", "合成甲", one["op_id"], "rejected")


@pytest.mark.parametrize("bad", [
    lambda r: r[:1], lambda r: [r[0], r[0]], lambda r: [r[0], {**r[1], "op_id": "unexpected"}],
    lambda r: [r[0], {"status": "applied"}], lambda r: [r[0], {**r[1], "status": "queued"}],
    lambda r: [r[0], {**r[1], "status": []}], lambda r: [r[0], "oops"], lambda r: "xx", lambda r: None,
])
def test_malformed_receipts_never_commit_a_partial_batch(tmp_path, bad):
    svc = _two(tmp_path)
    original = svc.outbox_path.read_bytes()
    with pytest.raises(pc.PIError):
        svc.flush(Apply(bad))
    assert svc.outbox_path.read_bytes() == original and not svc.receipts_path.exists() and not svc.rejected


@pytest.mark.parametrize("status", ["rejected", "conflict", "stale", "exists", "unchanged"])
def test_non_applied_receipt_corrects_mirror_even_just_after_refresh(tmp_path, status):
    svc = pc.CloudMemoryService(tmp_path)
    svc.add(Memory(id="one", content="合成乐观显示"))
    client = Apply(lambda rows: [{**rows[0], "status": status}],
                   cloud=[{"key": "one", "content": "合成云端已有", "status": ACTIVE, "said_at": 1}]
                   if status == "exists" else [])
    sync = pc.PISync(svc, pc.TaskShipper(tmp_path, lambda: None), lambda: client)
    sync._last_refresh = time.time()
    assert sync.cycle(client) and svc.pending() == []
    # 合成云端只留一条同编号的记忆：exists 也刷新（拿云端内容），其余非 applied 不能留着乐观镜像。
    assert [m.content for m in svc.list_all()] == (["合成云端已有"] if status == "exists" else [])
    assert bool(svc.rejected) == (status in ("rejected", "conflict"))


@pytest.mark.parametrize("damage", [b'{"op_id":"partial', b'[]\n', b'{}\n', b'{"op_id":"x"}\n', b'\xff', b'duplicate'])
def test_damaged_queue_blocks_send_append_and_refresh(tmp_path, damage):
    svc = _two(tmp_path)
    orig = svc.outbox_path.read_bytes()
    svc.outbox_path.write_bytes(orig + (orig if damage == b'duplicate' else damage))
    damaged, mirror = svc.outbox_path.read_bytes(), svc.path.read_bytes()
    client = Apply()
    for act in (lambda: svc.flush(client), lambda: svc.add(Memory(content="新写入")), lambda: svc.refresh(client)):
        with pytest.raises((pc.PIError, OSError)):
            act()
        assert not client.calls and svc.outbox_path.read_bytes() == damaged and svc.path.read_bytes() == mirror


def test_read_failure_during_dequeue_preserves_concurrent_append(tmp_path, monkeypatch):
    svc = _two(tmp_path)
    old_open = Path.open
    old_builtin = open

    def fail_open(real):
        def read(path, mode="r", *a, **kw):
            if Path(path) == svc.outbox_path and "r" in mode:
                raise PermissionError("合成：暂时读不到")
            return real(path, mode, *a, **kw)
        return read

    def answer(rows):
        svc.add(Memory(id="three", content="合成丙"))
        monkeypatch.setattr(Path, "open", fail_open(old_open))
        monkeypatch.setattr("builtins.open", fail_open(old_builtin))
        return rows

    with pytest.raises((pc.PIError, OSError)):
        svc.flush(Apply(answer))
    monkeypatch.undo()
    assert [o["key"] for o in svc.pending()] == ["one", "two", "three"]


def _seed(root, action):
    svc = pc.CloudMemoryService(root)
    if action in ("negate", "restore", "purge"):
        svc.cache.add(Memory(id="one", content="合成甲", created_at=1, status=NEGATED if action == "restore" else ACTIVE))
    if action == "restore":
        svc.cache.add(Memory(id="two", content="合成乙", created_at=2, replaces="one"))
    return svc


def _change(svc, action):
    if action in ("add", "add_checked"):
        return getattr(svc, action)(Memory(id="one", content="合成甲", created_at=1))
    if action == "restore":
        return svc.restore("one")
    if action == "negate":
        return svc.negate("one", "合成否定")
    return svc.purge("one", "junk:asr")


def _disk_full(*a, **kw):
    raise OSError("合成：磁盘已满")


@pytest.mark.parametrize("action", ["add", "add_checked", "negate", "restore", "purge"])
def test_outbox_failure_never_changes_mirror(tmp_path, action, monkeypatch):
    svc = _seed(tmp_path, action)
    original = svc.path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(svc, "enqueue", _disk_full)
        with pytest.raises(OSError):
            _change(svc, action)
    assert svc.path.read_bytes() == original and not svc.pending() and not recently_deleted(tmp_path)
    _change(svc, action)
    assert len(svc.pending()) == (2 if action == "restore" else 1)


@pytest.mark.parametrize("action", ["add", "add_checked", "negate", "restore", "purge"])
@pytest.mark.parametrize("restart", [True, False])
def test_mirror_failure_replays_durable_intent_exactly_once(tmp_path, action, restart, monkeypatch):
    svc = _seed(tmp_path, action)
    with monkeypatch.context() as patch:
        patch.setattr(svc.cache, "_save", _disk_full)
        with pytest.raises(OSError):
            _change(svc, action)
    ops = svc.pending()
    assert len(ops) == (2 if action == "restore" else 1)
    if restart:
        svc = pc.CloudMemoryService(tmp_path)
    else:
        _change(svc, action)
    state = [(m.id, m.status, len(m.events)) for m in svc.list_all()]
    assert state == {"add": [("one", ACTIVE, 0)], "add_checked": [("one", ACTIVE, 0)],
                     "negate": [("one", NEGATED, 1)], "restore": [("one", ACTIVE, 1), ("two", NEGATED, 1)],
                     "purge": []}[action]
    _change(svc, action)
    assert svc.pending() == ops and pc.CloudMemoryService(tmp_path).list_all() == svc.list_all()
    if action == "purge":
        assert [r["id"] for r in recently_deleted(tmp_path)] == ["one"]


def test_reopening_alternating_changes_does_not_duplicate_history(tmp_path):
    svc = _two(tmp_path)
    for _ in range(2):
        assert svc.negate("one") and svc.restore("one")
    before = svc.list_all()
    assert len(before[0].events) == 4
    assert pc.CloudMemoryService(tmp_path).list_all() == before


@pytest.mark.parametrize("target", ["receipts.jsonl", "rejected.json", "outbox.jsonl"])
def test_commit_failure_replays_same_ids_without_duplicate_receipts(tmp_path, target, monkeypatch):
    svc = pc.CloudMemoryService(tmp_path)
    svc.add(Memory(id="one", content="合成甲"))
    svc.add(Memory(id="two", content="合成乙"))
    ops = svc.pending()
    client = Apply(lambda rows: [rows[0], {**rows[1], "status": "conflict", "error": "op_id_reused"}], cloud=[ops[0]])
    replace = os.replace
    failed = []

    def failing_replace(src, dst):
        if Path(dst).name == target and not failed:
            failed.append(dst)
            _disk_full()
        return replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", failing_replace)
        with pytest.raises(OSError):
            svc.flush(client)
    svc = pc.CloudMemoryService(tmp_path)
    assert svc.pending() == ops
    svc.flush(client)
    assert not svc.pending() and client.calls == [[o["op_id"] for o in ops]] * 2
    assert len(_receipts(svc)) == 2 and len(svc.rejected) == 1
    assert {r["receipt"]["status"] for r in _receipts(svc)} == {"applied", "conflict"}


def test_status_keeps_unresolved_gaps_visible_when_local_records_are_unreadable(tmp_path, monkeypatch):
    tasks = Tasks(a=1)
    sh = pc.TaskShipper(tmp_path, lambda: tasks)
    assert sh.ship(Append()) == 1 and sh.unsent() == 0
    tasks.meta[0]["last_seq"] = 2
    assert sh.unsent() == 1 and not sh.ship(Append()) and sh.incomplete == 1 and sh.unsent() == 1
    svc = _two(tmp_path)
    mgr = pc.PIManager(tmp_path, "http://127.0.0.1:9", "合成key", http=object())
    mgr.sync = pc.PISync(svc, sh, lambda: None)
    assert mgr.status(lambda s: s)["pending"] == 2
    monkeypatch.setattr(svc, "pending", _disk_full)
    assert mgr.status(lambda s: s)["pending"] == -1


def test_same_id_reenqueue_is_idempotent_but_changed_payload_is_not(tmp_path):
    svc = _two(tmp_path)
    ops = svc.pending()
    svc.enqueue(ops)
    assert svc.pending() == ops
    with pytest.raises(pc.PIError):
        svc.enqueue([{**ops[0], "content": "合成冲突"}])
    assert svc.pending() == ops


@pytest.fixture(params=["local", "cloud"])
def readonly_store(request, tmp_path):
    if request.param == "local":
        return FileMemoryService(tmp_path / "facts.jsonl")
    return pc.CloudMemoryService(tmp_path)


def _snapshot(root):
    return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.iterdir()}


def test_readonly_empty_and_complete_history_without_side_effects(readonly_store, tmp_path, monkeypatch):
    svc = readonly_store
    assert svc.list_all_readonly() == []
    svc.add(Memory(id="one", content="合成原文", tags=["例"], kind="fact"))
    svc.negate("one", "合成更正")
    svc.add(Memory(id="two", content="合成新说法", replaces="one", via="auto", evidence="合成依据"))
    expected = svc.list_all()
    before = _snapshot(tmp_path)
    if isinstance(svc, pc.CloudMemoryService):
        monkeypatch.setattr(svc, "_recover", lambda: pytest.fail("只读不能恢复镜像"))
        monkeypatch.setattr(svc, "pending", lambda: pytest.fail("只读不能重放队列"))
    assert svc.list_all_readonly() == expected
    assert _snapshot(tmp_path) == before


def test_readonly_accepts_legacy_file_without_rewriting(tmp_path):
    svc = FileMemoryService(tmp_path / "facts.jsonl")
    old = {"id": "old", "content": "合成旧记忆", "source": "user_confirmed", "tags": [], "created_at": 1}
    svc.path.write_text(json.dumps(old) + "\n", encoding="utf-8")
    before = _snapshot(tmp_path)
    assert svc.list_all_readonly() == [Memory(id="old", content="合成旧记忆", created_at=1)]
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("bad", [
    b'{"id":"half"', b'{bad json}\n', b'\xff\n', b'\n', b'[]\n', b'{}\n',
    b'{"id":"a","id":"b","content":"ambiguous"}\n',
    {"id": "first"}, {"id": " "}, {"id": 9}, {"content": " "}, {"content": None},
    {"status": "unknown"}, {"source": "unknown"}, {"created_at": True}, {"created_at": float("nan")},
    {"tags": "tag"}, {"tags": [None]}, {"kind": []}, {"via": None}, {"evidence": 3}, {"replaces": []},
    {"events": {}}, {"events": [None]}, {"events": [{"action": "negated"}]},
    {"events": [{"at": 1, "action": "bogus"}]}, {"events": [{"at": 1, "action": "restored", "reason": 5}]},
])
def test_readonly_never_returns_partial_or_ambiguous_history(readonly_store, tmp_path, bad):
    svc = readonly_store
    first = Memory(id="first", content="合成原文").to_json().encode() + b"\n"
    if isinstance(bad, dict):
        row = json.loads(Memory(id="second", content="合成更正").to_json())
        bad = json.dumps({**row, **bad}).encode() + b"\n"
    svc.path.write_bytes(first + bad)
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError):
        svc.list_all_readonly()
    assert _snapshot(tmp_path) == before


def test_readonly_read_error_is_not_an_empty_mirror(readonly_store, tmp_path, monkeypatch):
    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr("yuandai.memory._open_retrying", _disk_full)
        with pytest.raises(OSError):
            readonly_store.list_all_readonly()
    assert _snapshot(tmp_path) == before


def test_readonly_leaves_real_recovery_to_normal_read(tmp_path, monkeypatch):
    svc = _seed(tmp_path, "negate")
    with monkeypatch.context() as patch:
        patch.setattr(svc.cache, "_save", _disk_full)
        with pytest.raises(OSError):
            svc.negate("one", "合成否定")
    svc = pc.CloudMemoryService(tmp_path)
    before = _snapshot(tmp_path)
    for _ in range(2):
        with pytest.raises(pc.PIError):
            svc.list_all_readonly()
        assert _snapshot(tmp_path) == before and svc.pending_count() == 1
    recovered = svc.list_all()
    assert [(m.id, m.status, len(m.events)) for m in recovered] == [("one", NEGATED, 1)]
    assert not svc._mirror_pending.exists() and svc.list_all_readonly() == recovered
    assert svc.pending_count() == 1


@pytest.mark.parametrize("marker", [b"", b"{", b"\xff", b"[]", b'["not-queued"]'])
def test_readonly_never_consumes_damaged_or_unmatched_marker(tmp_path, marker):
    svc = _two(tmp_path)
    svc._mirror_pending.write_bytes(marker)
    before = _snapshot(tmp_path)
    with pytest.raises(pc.PIError):
        svc.list_all_readonly()
    assert _snapshot(tmp_path) == before


def test_chain_settles_to_one_active_version_after_overlay(tmp_path):
    """一条更正链跨越多代、或另一台设备改自旧祖先时，只留下最新的有效说法。"""
    a = Memory(id="a", content="周报先写结论", created_at=10, status=NEGATED, kind="preference")
    b = Memory(id="b", content="周报先写风险", created_at=20, status=NEGATED, replaces="a", kind="preference")
    c = Memory(id="c", content="周报先写进度", created_at=30, status=ACTIVE, replaces="b", kind="preference")
    d = Memory(id="d", content="周报先写预算", created_at=40, status=ACTIVE, replaces="a", kind="preference")
    out = pc.overlay([a, b, c, d], [])
    assert [m.id for m in out if m.status == ACTIVE] == ["d"]
    assert [m.id for m in out if m.status == ACTIVE and m.replaces == "a"] == ["d"]
    # 撤回最新的一条之后，不能把更早的有效说法重新带回来。
    withdrawn = pc.overlay(out, [pc.status_op("d", "negated", "撤回", at=50)])
    assert [m.id for m in withdrawn if m.status == ACTIVE] == []


def test_new_version_replaces_old_without_recording_user_withdrawal(tmp_path):
    svc = FileMemoryService(tmp_path / "replace.jsonl")
    svc.add(Memory(id="old", content="合成旧要求", created_at=10, kind="preference"))
    assert svc.negate_for_replacement("old", "系统保存更正")
    assert svc.get("old").events[-1]["intent"] == "replace"
    svc.add(Memory(id="new", content="合成新要求", created_at=20, replaces="old", kind="preference"))
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == ["new"]


def test_user_withdraw_restore_and_system_supersede_have_distinct_intents(tmp_path):
    from yuandai.memory import event_intent

    svc = pc.CloudMemoryService(tmp_path)
    svc.add(Memory(id="a", content="周报先写结论", created_at=10, kind="preference"))
    assert svc.negate_for_replacement("a", "改成风险")
    svc.add(Memory(id="b", content="周报先写风险", created_at=20, replaces="a", kind="preference"))
    old = svc.get("a")
    assert event_intent(old.events[-1]) == "replace"
    assert "intent" not in old.events[-1] or old.events[-1]["intent"] == "replace"
    assert svc.withdraw("b", "以后不固定顺序")
    withdrawn = svc.get("b").events[-1]
    assert event_intent(withdrawn) == "withdraw"
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == []
    assert svc.restore("a")
    restored = svc.get("a").events[-1]
    assert event_intent(restored) == "restore"
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == ["a"]

    ops = svc.pending()
    assert [o["intent"] for o in ops if o.get("intent")] == ["replace", "withdraw", "restore"]


def test_conversation_correction_without_replacement_records_withdrawal(tmp_path):
    from yuandai.memory_tools import correct

    svc = FileMemoryService(tmp_path / "facts.jsonl")
    svc.add(Memory(id="b", content="周报先写风险", created_at=20, kind="preference"))
    msg, new = correct(svc, "b", "这条不对")
    assert new is None and "已否定" in msg
    event = svc.get("b").events[-1]
    assert event["intent"] == "withdraw"
    assert [m for m in svc.list_all() if m.status == ACTIVE] == []


def test_plain_negate_then_replacement_is_not_a_chain_withdrawal(tmp_path):
    """旧写法“先否定、再补上正确的说法”不带 intent，不能把整条更正链撤掉，也不能让旧猜测回来。"""
    from yuandai.memory import DeniedGuess

    svc = pc.CloudMemoryService(tmp_path)
    svc.add(Memory(id="a", content="用户周末爱睡懒觉", created_at=2000, kind="preference"))
    assert svc.negate("a", "不对")
    assert "intent" not in svc.pending()[-1]
    svc.add(Memory(id="b", content="用户周末八点起来跑步", created_at=2100, replaces="a", kind="preference"))
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == ["b"]
    with pytest.raises(DeniedGuess):
        svc.add_checked(Memory(content="用户周末爱睡懒觉", source="agent_inferred", created_at=2200))


@pytest.mark.parametrize("intent,active", [(None, ["b"]), ("replace", ["b"]), ("withdraw", [])])
def test_first_migration_preserves_legacy_correction_and_explicit_intent(tmp_path, intent, active):
    # 旧设备上否定旧句的时间可能晚于新句的原话时间；不能单凭 reason 补写整链撤回。
    event = {"at": 1000, "action": "negated", "reason": "不对"}
    if intent:
        event["intent"] = intent
    rows = [Memory(id="a", content="旧说法", created_at=1, status=NEGATED, events=[event]),
            Memory(id="b", content="正确说法", created_at=2, replaces="a")]
    original = tmp_path / "old.jsonl"
    original.write_text("".join(m.to_json() + "\n" for m in rows), encoding="utf-8")
    assert [m.id for m in FileMemoryService(original).list_all() if m.status == ACTIVE] == active
    svc = pc.CloudMemoryService(tmp_path / "mirror")
    svc.migrate_from(original)
    ops = svc.pending()
    assert ops[-1] == pc.status_op("a", "negated", "不对", 1000, "mig-a-e0", intent=intent or "")
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == active
    assert [m.id for m in pc.overlay([], ops) if m.status == ACTIVE] == active


def test_withdraw_and_system_replace_intents_survive_flush_and_refresh(tmp_path):
    svc = pc.CloudMemoryService(tmp_path)
    svc.add(Memory(id="a", content="周报先写结论", created_at=10, kind="preference"))
    assert svc.negate_for_replacement("a", "改成风险")
    svc.add(Memory(id="b", content="周报先写风险", created_at=20, replaces="a", kind="preference"))
    assert svc.withdraw("b", "不再固定顺序")
    local = svc.get("a").events[-1]
    assert local["intent"] == "replace"
    assert svc.get("b").events[-1]["intent"] == "withdraw"

    cloud = [dict(key=m.id, content=m.content, kind=m.kind, source=m.source, via=m.via, evidence=m.evidence,
                  tags=m.tags, replaces=m.replaces, said_at=m.created_at, status=m.status, events=m.events)
             for m in svc.list_all()]
    result = svc.refresh(Apply(cloud=cloud))
    assert result == 2
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == []
    ops = svc.pending()
    assert [o["intent"] for o in ops if o.get("intent")] == ["replace", "withdraw"]


@pytest.mark.parametrize("intent,reason", [
    ("merge", "合并成了 c：合成内容"), ("retire", "做到了或不用了：已完成"),
    ("retire", "她自己换掉的：保留新方法"), ("superseded", "被更新的改动替代：c"),
])
def test_system_supersede_is_not_user_withdrawal(intent, reason, tmp_path):
    from yuandai.memory import event_intent

    svc = FileMemoryService(tmp_path / f"{intent}.jsonl")
    svc.add(Memory(id="a", content="旧说法", created_at=10, kind="preference"))
    if intent == "superseded":
        svc.add(Memory(id="b", content="新说法", created_at=20, replaces="a", kind="preference"))
    if intent == "merge":
        assert svc.negate_for_merge("a", reason)
    elif intent == "retire":
        assert svc.retire("a", reason)
    else:
        assert svc.negate("a", reason, intent="superseded")
    event = svc.get("a").events[-1]
    assert event_intent(event) == intent and event["intent"] == intent
    expected = ["b"] if intent == "superseded" else []
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == expected


def test_sql_intent_constraint_matches_python_intent_contract():
    import re
    from pathlib import Path

    from yuandai.memory import MEMORY_INTENTS

    sql = (Path(__file__).resolve().parents[1] / "memory/supabase/migrations/20261226120000_pi_memory_intent.sql").read_text(
        encoding="utf-8")
    match = re.search(r"CHECK\s*\(intent\s+IN\s*\(([^)]*)\)\)", sql, re.I)
    assert match, "missing SQL intent constraint"
    values = set(re.findall(r"'([^']*)'", match.group(1)))
    assert values == MEMORY_INTENTS | {""}


def test_overlay_settles_chain_after_reopen_from_old_mirror(tmp_path):
    """旧镜像里已有两条有效版本时，读取视图只保留最新的一条，不改写磁盘。"""
    svc = pc.CloudMemoryService(tmp_path)
    rows = [
        Memory(id="a", content="周报先写结论", created_at=10, status=NEGATED, kind="preference"),
        Memory(id="b", content="周报先写风险", created_at=20, status=NEGATED, replaces="a", kind="preference"),
        Memory(id="c", content="周报先写进度", created_at=30, status=ACTIVE, replaces="b", kind="preference"),
        Memory(id="d", content="周报先写预算", created_at=40, status=ACTIVE, replaces="a", kind="preference"),
    ]
    svc.path.write_text("".join(m.to_json() + "\n" for m in rows), encoding="utf-8")
    before = svc.path.read_bytes()
    assert [m.id for m in svc.list_all() if m.status == ACTIVE] == ["d"]
    assert [m.id for m in svc.list_all_readonly() if m.status == ACTIVE] == ["d"]
    assert [m.id for m in svc.search("周报")] == ["d"]
    assert svc.path.read_bytes() == before


@pytest.mark.parametrize("reply", [
    {}, {"memories": None}, {"memories": [{}]},
    {"memories": [{"key": "a", "content": "合成", "said_at": 1}]},
    {"memories": [{"key": "a", "content": "合成", "said_at": 1, "status": ACTIVE},
                  {"key": "a", "content": "重复", "said_at": 2, "status": ACTIVE}]},
])
def test_malformed_cloud_snapshot_keeps_existing_mirror(tmp_path, reply):
    svc = pc.CloudMemoryService(tmp_path)
    svc.cache.add(Memory(id="keep", content="保留本机镜像", created_at=1, status=ACTIVE))
    before = _snapshot(tmp_path)
    with pytest.raises(pc.PIError):
        svc.refresh(SimpleNamespace(rpc=lambda _name: reply))
    assert _snapshot(tmp_path) == before
    assert [m.id for m in svc.list_all_readonly()] == ["keep"]

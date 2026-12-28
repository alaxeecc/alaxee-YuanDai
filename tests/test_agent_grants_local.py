"""Phase C local grant lifecycle. Synthetic identities and a non-network resolver only."""
from copy import deepcopy
from pathlib import Path
import os
import subprocess
import sys
import threading
import time
from uuid import uuid4

import pytest

from yuandai.agent_grants import (MAX_TASK_GRANT_SECONDS, PROFILE, OPERATION,
                                  AUDIT_RETENTION_SECONDS, FileAuditSink,
                                  ReferenceAdapter, Request, audit_context, task_context)
from yuandai.tasks import COMPLETED, FAILED, RUNNING, STOPPED, TaskStore


def ident():
    return str(uuid4())


def request(**changes):
    value = {
        "profile": PROFILE, "operation": OPERATION, "request_id": ident(),
        "context": {"purpose": "development", "destination_id": ident(), "scope": {
            "kind": "restricted", "project_id": ident(), "task_id": ident(), "agent_id": ident()}},
        "ref": {"id": ident(), "version": 1},
    }
    value.update(changes)
    return value


class SyntheticResolver:
    """Test-only authority with current snapshots and fail-closed answers."""

    def __init__(self):
        self.allowed = set()
        self.policy_version = 1
        self.available = True
        self.entered = threading.Event()
        self.release = threading.Event()
        self.block = False

    def allow(self, packet):
        parsed = Request.parse(packet)
        self.allowed.add(parsed)

    def revoke(self, packet):
        self.allowed.discard(Request.parse(packet))
        self.policy_version += 1

    def resolve(self, parsed):
        if self.block:
            self.entered.set()
            assert self.release.wait(2)
        if not self.available:
            return parsed.response("unavailable")
        if parsed not in self.allowed:
            return parsed.response("denied")
        return parsed.response("ok", self.policy_version)


def test_disabled_adapter_fails_closed_without_dispatch_or_persistence(tmp_path):
    packet = request()
    adapter = ReferenceAdapter()
    result = adapter.confirm(packet)
    assert result == Request.parse(packet).response("unavailable")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("mutate", [
    lambda x: x.update(actor_id=ident()),
    lambda x: x["context"].update(grant_id=ident()),
    lambda x: x["context"]["scope"].update(agent_id="/"),
    lambda x: x["ref"].update(version=True),
    lambda x: x.update(operation="knowledge.get"),
])
def test_invalid_or_self_asserted_authority_is_rejected_before_resolver(mutate):
    resolver = SyntheticResolver()
    packet = request()
    mutate(packet)
    with pytest.raises(ValueError):
        ReferenceAdapter(resolver).confirm(packet)
    assert resolver.allowed == set()


def test_current_resolution_does_not_cache_a_success_or_payload():
    resolver = SyntheticResolver()
    packet = request()
    resolver.allow(packet)
    adapter = ReferenceAdapter(resolver)
    first = adapter.confirm(packet)
    assert first["status"] == "ok" and "body" not in first
    resolver.revoke(packet)
    assert adapter.confirm(packet) == Request.parse(packet).response("denied")
    assert adapter.confirm(packet) == Request.parse(packet).response("denied")


def test_policy_change_is_seen_on_next_use():
    resolver = SyntheticResolver()
    packet = request()
    resolver.allow(packet)
    adapter = ReferenceAdapter(resolver)
    assert adapter.confirm(packet)["policy_version"] == 1
    resolver.policy_version = 2
    assert adapter.confirm(packet)["policy_version"] == 2


def test_unavailable_does_not_fallback_to_another_resolver():
    resolver = SyntheticResolver()
    packet = request()
    resolver.allow(packet)
    adapter = ReferenceAdapter(resolver)
    resolver.available = False
    assert adapter.confirm(packet) == Request.parse(packet).response("unavailable")
    assert adapter.resolver is resolver


def test_exception_and_mismatched_projection_become_payload_free_unavailable():
    class Broken:
        def resolve(self, _):
            raise RuntimeError("synthetic secret should not be surfaced")

    class Mismatch:
        def resolve(self, parsed):
            result = parsed.response("ok", 1)
            result["ref"]["id"] = ident()
            return result

    for resolver in (Broken(), Mismatch()):
        packet = request()
        result = ReferenceAdapter(resolver).confirm(packet)
        assert result == Request.parse(packet).response("unavailable")
        assert "synthetic secret" not in str(result)


@pytest.mark.parametrize("status", [COMPLETED, STOPPED, FAILED, "dismissed"])
def test_terminal_parent_or_child_never_creates_a_task_scoped_request(tmp_path, status):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    store.reopen(parent.task_id).update(status=status)
    with pytest.raises(ValueError):
        task_context(store, parent.task_id, child.task_id, **selectors())
    store2 = TaskStore(tmp_path / "other")
    parent2 = store2.start("synthetic parent")
    child2 = store2.start_child(parent2.task_id, "synthetic child")
    store2.reopen(child2.task_id).update(status=status)
    with pytest.raises(ValueError):
        task_context(store2, parent2.task_id, child2.task_id, **selectors())


def selectors():
    return {"project_id": ident(), "agent_id": ident(), "destination_id": ident(),
            "purpose": "development", "request_id": ident(), "record_id": ident(), "version": 1}


def test_pair_validation_requires_parent_binding_and_running_status(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    child_created = max(child.meta["created"], parent.meta["created"])
    store.reopen(child.task_id).update(created=child_created)
    packet = task_context(store, parent.task_id, child.task_id, **selectors())
    assert packet["context"]["scope"]["task_id"] != child.task_id
    other = store.start("other task")
    with pytest.raises(ValueError):
        task_context(store, other.task_id, child.task_id, **selectors())
    offset = MAX_TASK_GRANT_SECONDS + 5
    with pytest.raises(ValueError):
        task_context(store, parent.task_id, child.task_id,
                     clock=lambda: parent.meta["created"] + offset, **selectors())


@pytest.mark.parametrize("offset,allowed", [
    (0, True), (MAX_TASK_GRANT_SECONDS - 1, True),
    (MAX_TASK_GRANT_SECONDS, False), (MAX_TASK_GRANT_SECONDS + 1, False),
])
def test_task_grant_window_is_half_open_and_capped_at_24h(tmp_path, offset, allowed):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    created = child.meta["created"]
    try:
        packet = task_context(store, parent.task_id, child.task_id,
                              clock=lambda: created + offset, **selectors())
    except ValueError:
        assert not allowed
    else:
        assert allowed
        assert packet["context"]["scope"]["task_id"]


@pytest.mark.parametrize("offset,allowed", [(MAX_TASK_GRANT_SECONDS - 1, True),
                                             (MAX_TASK_GRANT_SECONDS, False)])
def test_child_cannot_outlive_parent_task_cap(tmp_path, offset, allowed):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    created = parent.meta["created"]
    # Child starts after the parent; the parent's earlier endpoint bounds it.
    child.meta["created"] = created + 10
    store.reopen(child.task_id).update(created=created + 10)
    clock = lambda: created + offset
    try:
        task_context(store, parent.task_id, child.task_id, clock=clock, **selectors())
    except ValueError:
        assert not allowed
    else:
        assert allowed


def test_task_confirmation_audits_minimal_metadata_without_storing_permit(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    result = ReferenceAdapter(resolver).confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)
    assert result["status"] == "ok"
    assert store.events(parent.task_id) == []
    assert store.events(child.task_id) == []
    assert result["ref"]["id"] == args["record_id"]  # response contains only the selected ref, never its body
    audit = []
    logged = ReferenceAdapter(resolver, ledger=lambda event: audit.append(event))
    logged.confirm(packet)
    assert audit == [{"capability": "agent_reference", "outcome": "ok",
                      "request_id": args["request_id"]}]
    assert args["record_id"] not in str(audit)
    for task in (parent.task_id, child.task_id):
        store.reopen(task).checkpoint([], agent_grants=[result])
        saved = store.checkpoint(task)
        assert "agent_grants" not in saved
        assert result["ref"]["id"] not in str(saved)


def test_task_end_racing_the_resolver_discards_a_new_success(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    resolver.block = True
    out = []
    thread = threading.Thread(target=lambda: out.append(ReferenceAdapter(resolver).confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)))
    thread.start()
    assert resolver.entered.wait(1)
    store.reopen(child.task_id).update(status=COMPLETED)
    resolver.release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert out == [Request.parse(packet).response("denied")]
    assert store.events(parent.task_id) == [] and store.events(child.task_id) == []


def test_task_completing_during_minimal_audit_discards_result(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)

    def audit(_event):
        store.reopen(child.task_id).update(status=COMPLETED)

    result = ReferenceAdapter(resolver, ledger=audit).confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)
    assert result == Request.parse(packet).response("denied")
    assert store.events(parent.task_id) == [] and store.events(child.task_id) == []


def test_parent_end_racing_the_resolver_discards_a_new_success(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    resolver.block = True
    out = []
    thread = threading.Thread(target=lambda: out.append(ReferenceAdapter(resolver).confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)))
    thread.start()
    assert resolver.entered.wait(1)
    store.reopen(parent.task_id).update(status=COMPLETED)
    resolver.release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert out == [Request.parse(packet).response("denied")]
    assert store.events(parent.task_id) == [] and store.events(child.task_id) == []


def test_checkpoint_filters_legacy_or_external_grant_data(tmp_path):
    store = TaskStore(tmp_path)
    run = store.start("synthetic")
    run.checkpoint([], **{"agent_grants": [ident()], "reference": {"id": ident()},
                         "resolved_refs": [ident()], "reference_results": [ident()],
                         "grant_decisions": [ident()]})
    saved = store.checkpoint(run.task_id)
    assert not set(saved) & {"agent_grants", "reference", "resolved_refs", "reference_results", "grant_decisions"}


def test_checkup_reports_reference_denials_without_sensitive_fields(tmp_path, monkeypatch):
    calls = []
    ledger = lambda event: calls.append(event)
    adapter = ReferenceAdapter(ledger=ledger)
    packet = request()
    result = adapter.confirm(packet)
    assert result["status"] == "unavailable"
    assert calls == [{"capability": "agent_reference", "outcome": "skipped",
                      "request_id": ""}]
    assert packet["ref"]["id"] not in str(calls)


def test_explicit_audit_sink_is_minimal_and_expires_entries(tmp_path):
    now = 1_800_000_000.0
    path = tmp_path / "audit" / "references.jsonl"
    sink = FileAuditSink(path, clock=lambda: now)
    packet = request()
    resolver = SyntheticResolver()
    resolver.allow(packet)
    result = ReferenceAdapter(resolver, ledger=sink).confirm(packet)
    assert result["status"] == "ok"
    lines = [__import__("json").loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    assert lines == [{"ts": now, "event": {"capability": "agent_reference", "outcome": "ok",
                                            "request_id": packet["request_id"]}}]
    old = {"ts": now - AUDIT_RETENTION_SECONDS - 1,
           "event": {"capability": "agent_reference", "outcome": "ok", "request_id": ident()}}
    live = {"ts": now - AUDIT_RETENTION_SECONDS + 1,
            "event": {"capability": "agent_reference", "outcome": "denied", "request_id": ident()}}
    path.write_text("\n".join(__import__("json").dumps(x) for x in (old, live)) + "\n", encoding="utf8")
    sink({"capability": "agent_reference", "outcome": "unavailable", "request_id": ""})
    kept = [__import__("json").loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    assert old not in kept and live in kept and len(kept) == 2
    with pytest.raises(ValueError):
        sink({"capability": "agent_reference", "outcome": "ok", "request_id": "", "body": "private"})


def test_explicit_audit_sink_rejects_symlink_and_oversize_file(tmp_path):
    target = tmp_path / "target.jsonl"
    sink_path = tmp_path / "audit.jsonl"
    target.write_text("unchanged", encoding="utf8")
    if "AUDIT_HARNESS_ACTIVE" in os.environ:
        sink_path.write_bytes(b" " * (4 * 1024 * 1024 + 1))
        with pytest.raises(OSError):
            FileAuditSink(sink_path, clock=lambda: 10)(
                {"capability": "agent_reference", "outcome": "ok", "request_id": ident()})
        pytest.skip("audit hook forbids link creation; link target protection runs in isolated pytest")
    try:
        sink_path.symlink_to(target)
    except OSError as exc:
        if os.name == "nt" and (getattr(exc, "winerror", None) in {1314, 5}
                                 or getattr(exc, "winerror", None) is None):
            pytest.skip("fixture cannot create symbolic links; unprivileged audit test still covered")
        raise
    else:
        with pytest.raises(OSError):
            FileAuditSink(sink_path, clock=lambda: 10)(
                {"capability": "agent_reference", "outcome": "ok", "request_id": ident()})
        assert target.read_text(encoding="utf8") == "unchanged"
    sink_path.unlink()
    sink_path.write_bytes(b" " * (4 * 1024 * 1024 + 1))
    with pytest.raises(OSError):
        FileAuditSink(sink_path, clock=lambda: 10)(
            {"capability": "agent_reference", "outcome": "ok", "request_id": ident()})


def test_audit_sink_failure_is_fail_closed_and_does_not_leak_details():
    class BrokenSink:
        def __call__(self, _event):
            raise OSError("synthetic secret")

    resolver = SyntheticResolver()
    packet = request()
    resolver.allow(packet)
    result = ReferenceAdapter(resolver, ledger=BrokenSink()).confirm(packet)
    assert result == Request.parse(packet).response("unavailable")
    assert "synthetic secret" not in str(result)


def test_task_expires_while_resolver_is_running(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    resolver.block = True
    out = []
    thread = threading.Thread(target=lambda: out.append(ReferenceAdapter(resolver).confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)))
    thread.start()
    assert resolver.entered.wait(1)
    store.reopen(child.task_id).update(created=time.time() - MAX_TASK_GRANT_SECONDS)
    resolver.release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert out == [Request.parse(packet).response("denied")]


def test_task_confirmation_audit_failure_discards_success(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    result = ReferenceAdapter(resolver, ledger=lambda _event: (_ for _ in ()).throw(OSError("fixture")))\
        .confirm_for_tasks(store, parent.task_id, child.task_id, **args)
    assert result == Request.parse(packet).response("unavailable")
    assert store.events(parent.task_id) == [] and store.events(child.task_id) == []

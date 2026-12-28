"""Phase C local grant lifecycle. Synthetic identities and a non-network resolver only."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import threading
from uuid import uuid4

import pytest

from yuandai.agent_grants import (MAX_TASK_GRANT_SECONDS, PROFILE, OPERATION,
                                  AUDIT_RETENTION_SECONDS, FileAuditSink,
                                  ReferenceAdapter, Request, task_context)
from yuandai.tasks import COMPLETED, FAILED, STOPPED, TaskStore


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

    @staticmethod
    def key(parsed):
        return replace(parsed, request_id='')  # Correlation is not authority.

    def allow(self, packet):
        self.allowed.add(self.key(Request.parse(packet)))

    def revoke(self, packet):
        self.allowed.discard(self.key(Request.parse(packet)))
        self.policy_version += 1

    def resolve(self, parsed):
        if self.block:
            self.entered.set()
            assert self.release.wait(2)
        if not self.available:
            return parsed.response("unavailable")
        if self.key(parsed) not in self.allowed:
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
    retry = dict(packet, request_id=ident())
    assert adapter.confirm(retry) == Request.parse(retry).response('ok', 1)
    resolver.revoke(packet)
    assert adapter.confirm(packet) == Request.parse(packet).response("denied")
    assert adapter.confirm(retry) == Request.parse(retry).response('denied')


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
    created = parent.meta["created"]
    child.update(created=created)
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
    child.update(created=created + 10)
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
    logged.confirm_for_tasks(store, parent.task_id, child.task_id, **args)
    assert audit == [{"capability": "agent_reference", "outcome": "ok",
                      "request_id": args["request_id"]}]
    assert args["record_id"] not in str(audit)
    for task in (parent.task_id, child.task_id):
        store.reopen(task).checkpoint([], agent_grants=[result])
        saved = store.checkpoint(task)
        assert "agent_grants" not in saved
        assert result["ref"]["id"] not in str(saved)


@pytest.mark.parametrize('action', ['end', 'reopen', 'revoke'])
def test_task_end_racing_the_resolver_discards_a_new_success(tmp_path, action):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    resolver.block = True
    out, audit = [], []
    adapter = ReferenceAdapter(resolver, ledger=audit.append)
    thread = threading.Thread(target=lambda: out.append(adapter.confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)))
    thread.start()
    assert resolver.entered.wait(1)
    if action == 'revoke':
        resolver.revoke(packet)
    else:
        child.update(status=COMPLETED)
        if action == 'reopen':
            store.reopen(child.task_id)
    resolver.release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert out == [Request.parse(packet).response("denied")]
    assert audit == [{'capability': 'agent_reference', 'outcome': 'denied',
                      'request_id': args['request_id']}]
    assert store.events(parent.task_id) == [] and store.events(child.task_id) == []


def test_task_completing_during_minimal_audit_discards_result(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)

    events = []

    def audit(event):
        events.append(event)
        child.update(status=COMPLETED)

    result = ReferenceAdapter(resolver, ledger=audit).confirm_for_tasks(
        store, parent.task_id, child.task_id, **args)
    assert result == Request.parse(packet).response("denied")
    assert [e["outcome"] for e in events] == ["ok", "denied"]
    assert all(e["request_id"] == args["request_id"] for e in events)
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
    run.checkpoint([], reference_only=True, background_spans=[],
                   **{"agent_grants": [ident()], "reference": {"id": ident()},
                         "resolved_refs": [ident()], "reference_results": [ident()],
                         "grant_decisions": [ident()]})
    saved = store.checkpoint(run.task_id)
    assert saved['reference_only'] is True and saved['background_spans'] == []
    assert not set(saved) & {"agent_grants", "reference", "resolved_refs", "reference_results", "grant_decisions"}


def test_checkup_reports_disabled_without_sensitive_fields():
    calls = []
    adapter = ReferenceAdapter(ledger=calls.append)
    assert adapter.checkup()["status"] == "idle"
    packet = request()
    result = adapter.confirm(packet)
    assert result["status"] == "unavailable"
    assert calls == [{"capability": "agent_reference", "outcome": "skipped",
                      "request_id": packet["request_id"]}]
    assert packet["request_id"] not in str(adapter.checkup())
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
    lines = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    assert lines == [{"ts": now, "event": {"capability": "agent_reference", "outcome": "ok",
                                            "request_id": packet["request_id"]}}]
    old = {"ts": now - AUDIT_RETENTION_SECONDS,
           "event": {"capability": "agent_reference", "outcome": "ok", "request_id": ident()}}
    live = {"ts": now - AUDIT_RETENTION_SECONDS + 1,
            "event": {"capability": "agent_reference", "outcome": "denied", "request_id": ident()}}
    path.write_text("\n".join(json.dumps(x) for x in (old, live)) + "\n", encoding="utf8")
    sink({"capability": "agent_reference", "outcome": "unavailable", "request_id": ident()})
    kept = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    assert old not in kept and live in kept and len(kept) == 2
    with pytest.raises(ValueError):
        sink({"capability": "agent_reference", "outcome": "ok", "request_id": "", "body": "private"})


def test_explicit_audit_sink_rejects_symlink(tmp_path, monkeypatch):
    # Exercise the path classification without link privileges or os.symlink.
    path = tmp_path / 'audit.jsonl'
    path.write_text('unchanged', encoding='utf8')
    original = Path.is_symlink
    monkeypatch.setattr(Path, 'is_symlink', lambda p: p == path or original(p))
    with pytest.raises(OSError, match='symlink'):
        FileAuditSink(path)({'capability': 'agent_reference', 'outcome': 'ok', 'request_id': ident()})
    assert path.read_text(encoding='utf8') == 'unchanged'


def test_explicit_audit_sink_rejects_oversize_file(tmp_path):
    sink_path = tmp_path / 'audit.jsonl'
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
    now = child.meta['created']

    class AdvanceClock:
        def resolve(self, parsed):
            nonlocal now
            now = parent.meta['created'] + MAX_TASK_GRANT_SECONDS
            return resolver.resolve(parsed)

    adapter = ReferenceAdapter(AdvanceClock(), clock=lambda: now)
    assert adapter.confirm_for_tasks(store, parent.task_id, child.task_id, **args) == (
        Request.parse(packet).response('denied'))


def test_task_confirmation_audit_failure_discards_success(tmp_path):
    store = TaskStore(tmp_path)
    parent = store.start("synthetic parent")
    child = store.start_child(parent.task_id, "synthetic child")
    args = selectors()
    packet = task_context(store, parent.task_id, child.task_id, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    def broken(_event):
        raise OSError('fixture')

    adapter = ReferenceAdapter(resolver, ledger=broken)
    result = adapter.confirm_for_tasks(store, parent.task_id, child.task_id, **args)
    assert adapter.checkup()['status'] == 'bad'
    assert args['request_id'] not in str(adapter.checkup())
    assert result == Request.parse(packet).response("unavailable")
    assert store.events(parent.task_id) == [] and store.events(child.task_id) == []


@pytest.mark.parametrize('who', ['parent', 'child'])
def test_reopen_cannot_inherit_a_previous_confirmation(tmp_path, who):
    store = TaskStore(tmp_path)
    parent = store.start('parent')
    child = store.start_child(parent.task_id, 'child')
    pair = store, parent.task_id, child.task_id
    args = selectors()
    packet = task_context(*pair, **args)
    resolver = SyntheticResolver()
    resolver.allow(packet)
    audit = []
    adapter = ReferenceAdapter(resolver, ledger=audit.append)
    assert adapter.confirm_for_tasks(*pair, **args)['status'] == 'ok'
    task = parent if who == 'parent' else child
    task.update(status=STOPPED)
    resumed = TaskStore(tmp_path).reopen(task.task_id)
    task.update(status='running', answer='late writer')
    assert store.meta(task.task_id) == resumed.meta
    assert resumed.meta['runs'] == 2
    assert adapter.confirm_for_tasks(*pair, **args)['status'] == 'denied'
    resolver.allow(task_context(*pair, **args))
    assert adapter.confirm_for_tasks(*pair, **args)['status'] == 'ok'
    assert [e['outcome'] for e in audit] == ['ok', 'denied', 'ok']


@pytest.mark.parametrize('field', ['project_id', 'agent_id', 'task_id', 'purpose', 'destination_id',
                                  'record_id', 'version'])
def test_new_selectors_do_not_inherit_a_confirmation(field):
    resolver = SyntheticResolver()
    packet = request()
    resolver.allow(packet)
    changed = deepcopy(packet)
    if field in ('purpose', 'destination_id'):
        changed['context'][field] = 'research' if field == 'purpose' else ident()
    elif field in ('record_id', 'version'):
        changed['ref']['id' if field == 'record_id' else 'version'] = ident() if field == 'record_id' else 2
    else:
        changed['context']['scope'][field] = ident()
    assert ReferenceAdapter(resolver).confirm(changed)['status'] == 'denied'


@pytest.mark.parametrize('version', [True, 1.0])
def test_projection_rejects_non_integer_nested_version(version):
    class WrongVersion:
        def resolve(self, parsed):
            reply = parsed.response('ok', 1)
            reply['ref']['version'] = version
            return reply

    assert ReferenceAdapter(WrongVersion()).confirm(request())['status'] == 'unavailable'


def test_failed_resolution_is_audited_and_corrupt_audit_stops_delivery(tmp_path):
    class Offline:
        def resolve(self, parsed):
            raise TimeoutError('synthetic secret')

    path = tmp_path / 'audit.jsonl'
    packet = request()
    sink = FileAuditSink(path)
    offline = ReferenceAdapter(Offline(), ledger=sink)
    assert offline.confirm(packet)['status'] == 'unavailable'
    assert json.loads(path.read_text(encoding='utf8'))['event'] == {
        'capability': 'agent_reference', 'outcome': 'unavailable', 'request_id': packet['request_id']}
    resolver = SyntheticResolver()
    resolver.allow(packet)
    path.write_text('invalid', encoding='utf8')
    assert ReferenceAdapter(resolver, ledger=sink).confirm(packet)['status'] == 'unavailable'
    assert path.read_text(encoding='utf8') == 'invalid'


def test_unverified_grandparent_and_mismatched_metadata_are_not_dispatched(tmp_path):
    store = TaskStore(tmp_path)
    root = store.start('root')
    parent = store.start_child(root.task_id, 'parent')
    child = store.start_child(parent.task_id, 'child')
    audit = []
    adapter = ReferenceAdapter(SyntheticResolver(), ledger=audit.append)
    with pytest.raises(ValueError):
        adapter.confirm_for_tasks(store, parent.task_id, child.task_id, **selectors())
    parent.update(task_id='different')
    with pytest.raises(ValueError):
        adapter.confirm_for_tasks(store, root.task_id, parent.task_id, **selectors())
    assert audit == [{'capability': 'agent_reference', 'outcome': 'skipped', 'request_id': ''}] * 2

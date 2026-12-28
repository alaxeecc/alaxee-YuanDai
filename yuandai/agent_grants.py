"""Phase C: task-bound reference confirmation, not a memory reader.

No live PI binding, config switch, tool registration or persistent permit. Only
the isolated harness supplies a resolver. A pending call holds selectors, never
a decision; resume, forwarding and reuse all require a fresh resolution.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

PROFILE = "yd.agent-reference/0.1-draft"
OPERATION = "reference.resolve"
MAX_VERSION = 2**53 - 1
MAX_TASK_GRANT_SECONDS = 24 * 60 * 60
AUDIT_RETENTION_SECONDS = 90 * 24 * 60 * 60
MAX_AUDIT_BYTES = 4 * 1024 * 1024


def _fields(obj, *keys):
    if type(obj) is not dict or obj.keys() != set(keys):
        raise ValueError("invalid reference fields")


def _id(value: str) -> str:
    if type(value) is not str or len(value) != 36 or str(UUID(value)) != value:
        raise ValueError("expected canonical UUID")
    return value


def _audit_event(event: dict) -> None:
    _fields(event, 'capability', 'outcome', 'request_id')
    if event['capability'] != 'agent_reference' or event['outcome'] not in (
            'ok', 'denied', 'unavailable', 'skipped', 'failed'):
        raise ValueError('invalid audit fields')
    if event['request_id'] != '':
        _id(event['request_id'])
    elif event['outcome'] != 'skipped':
        raise ValueError('missing audit request id')


@dataclass(frozen=True)
class FileAuditSink:
    """Single-writer fixture in a trusted disposable directory. Prune on write."""

    path: Path
    clock: Callable[[], float] = time.time

    def __call__(self, event: dict) -> None:
        _audit_event(event)
        now = self.clock()
        if type(now) not in (int, float) or not math.isfinite(now) or now < 0:
            raise ValueError('invalid audit time')
        if self.path.is_symlink():
            raise OSError('audit path must not be a symlink')
        try:
            with self.path.open('rb') as source:
                raw = source.read(MAX_AUDIT_BYTES + 1)
        except FileNotFoundError:
            raw = b''
        if len(raw) > MAX_AUDIT_BYTES:
            raise OSError('audit file exceeds local fixture limit')
        kept = []
        for line in raw.decode('utf-8').splitlines():
            row = json.loads(line)
            _fields(row, 'ts', 'event')
            _audit_event(row['event'])
            ts = row['ts']
            if type(ts) not in (int, float) or not 0 <= ts <= now:
                raise ValueError('invalid audit timestamp')
            if now - ts < AUDIT_RETENTION_SECONDS:
                kept.append(row)
        kept.append({'ts': now, 'event': event})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False,
                                             encoding='utf-8', newline='\n')
        temp = Path(stream.name)
        try:
            with stream:
                stream.writelines(json.dumps(row, separators=(',', ':')) + '\n' for row in kept)
                stream.flush()
                os.fsync(stream.fileno())
            if temp.stat().st_size > MAX_AUDIT_BYTES:
                raise OSError('retained audit exceeds local fixture limit')
            temp.replace(self.path)
        finally:
            temp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Request:
    request_id: str
    project_id: str
    task_id: str
    agent_id: str
    destination_id: str
    purpose: str
    record_id: str
    version: int

    @classmethod
    def parse(cls, packet: dict) -> Request:
        _fields(packet, "profile", "operation", "request_id", "context", "ref")
        if packet["profile"] != PROFILE or packet["operation"] != OPERATION:
            raise ValueError("unsupported reference operation")
        ctx, ref = packet["context"], packet["ref"]
        _fields(ctx, "scope", "purpose", "destination_id")
        scope = ctx["scope"]
        _fields(scope, "kind", "project_id", "task_id", "agent_id")
        _fields(ref, "id", "version")
        if scope["kind"] != "restricted" or ctx["purpose"] not in (
                "development", "research", "personal", "maintenance"):
            raise ValueError("unsupported scope")
        if type(ref["version"]) is not int or not 1 <= ref["version"] <= MAX_VERSION:
            raise ValueError("invalid version")
        return cls(_id(packet["request_id"]), _id(scope["project_id"]), _id(scope["task_id"]),
                   _id(scope["agent_id"]), _id(ctx["destination_id"]), ctx["purpose"],
                   _id(ref["id"]), ref["version"])

    def response(self, status: str, policy_version: int | None = None) -> dict:
        result = dict(profile=PROFILE, operation=OPERATION, request_id=self.request_id, status=status)
        if status == "ok":
            if type(policy_version) is not int or not 1 <= policy_version <= MAX_VERSION:
                raise ValueError("invalid policy version")
            result.update(policy_version=policy_version, ref={"id": self.record_id, "version": self.version})
        elif status not in ("denied", "unavailable"):
            raise ValueError("unexpected result")
        return result


class BoundResolver(Protocol):
    """Trusted local binding, never selected by request fields."""

    def resolve(self, request: Request) -> dict: ...


def _task_selector(store, parent_task: str, child_task: str, clock) -> str:
    """Only a direct pair; a new run must not reuse an earlier selector."""
    try:
        parent, child = store.meta(parent_task), store.meta(child_task)
        now = clock()
        for task, key in ((parent, parent_task), (child, child_task)):
            if (task['task_id'] != key or task['status'] != 'running'
                    or type(task['runs']) is not int or task['runs'] < 1
                    or type(task['created']) not in (int, float)):
                raise ValueError
        if (parent_task == child_task or 'parent' in parent or child['parent'] != parent_task
                or type(now) not in (int, float)
                or not 0 <= parent['created'] <= child['created'] <= now
                or now >= parent['created'] + MAX_TASK_GRANT_SECONDS):
            raise ValueError
        pair = [(t['task_id'], t['created'], t['runs']) for t in (parent, child)]
        return str(uuid5(NAMESPACE_URL, 'yd-local-task:' + json.dumps(pair)))
    except Exception:
        raise ValueError('task grant scope unavailable') from None


def task_context(store, parent_task: str, child_task: str, *, project_id: str, agent_id: str,
                 destination_id: str, purpose: str, request_id: str, record_id: str,
                 version: int, clock=time.time) -> dict:
    """Build selectors only for the exact live parent/child pair.

    This is a local lifecycle guard, not PI authorization. It issues no permit
    and makes no persistence claim. Callers must still resolve every use.
    """
    task_id = _task_selector(store, parent_task, child_task, clock)
    packet = {
        "profile": PROFILE, "operation": OPERATION, "request_id": request_id,
        # Local task IDs are prefixed strings, while the v0.1 wire Id is UUID.
        # This deterministic opaque selector is only a fixture bridge; a
        # production mapping requires PI approval and a registered identity.
        "context": {"purpose": purpose, "destination_id": destination_id,
                    "scope": {"kind": "restricted", "project_id": project_id,
                              "task_id": task_id,
                              "agent_id": agent_id}},
        "ref": {"id": record_id, "version": version},
    }
    Request.parse(packet)
    return packet


@dataclass(frozen=True)
class ReferenceAdapter:
    resolver: BoundResolver | None = None
    ledger: Callable[[dict], None] | None = None
    clock: Callable[[], float] = time.time
    _counts: Counter = field(default_factory=Counter, init=False, compare=False, repr=False)

    def checkup(self) -> dict:
        """Explicit local health summary only. No global diagnostics or task events."""
        from . import checkup
        failures = self._counts['unavailable']
        total = self._counts.total()
        status = checkup.BAD if failures else checkup.OK if total else checkup.IDLE
        return checkup.item('agent_reference', '本地引用确认', status, f'{failures}/{total} 不可用',
                            f'拒绝 {self._counts["denied"]}，跳过 {self._counts["skipped"]}')

    def _mark(self, outcome: str, request_id: str = '') -> bool:
        if self.ledger is not None:
            try:
                self.ledger({'capability': 'agent_reference', 'outcome': outcome,
                             'request_id': request_id})
            except Exception:
                self._counts['unavailable'] += 1
                return False
        self._counts[outcome] += 1
        return True

    def _resolve(self, request: Request) -> dict:
        if self.resolver is None:
            return request.response('unavailable')
        try:
            reply = self.resolver.resolve(request)
            if type(reply) is not dict or type(reply['status']) is not str:
                raise ValueError
            expected = request.response(reply['status'], reply.get('policy_version'))
            if reply != expected or ('ref' in expected and (
                    type(reply['ref']) is not dict or type(reply['ref']['version']) is not int)):
                raise ValueError
            return expected
        except Exception:
            return request.response('unavailable')

    def confirm(self, packet: dict) -> dict:
        """Synthetic wire contract only; does not assert a local task binding."""
        try:
            request = Request.parse(packet)
        except ValueError:
            self._mark('skipped')
            raise ValueError('invalid reference request') from None
        return self._confirm(request)

    def confirm_for_tasks(self, store, parent_task: str, child_task: str, **selectors) -> dict:
        try:
            packet = task_context(store, parent_task, child_task, clock=self.clock, **selectors)
        except (TypeError, ValueError):
            self._mark('skipped')
            raise ValueError('invalid task reference request') from None
        request = Request.parse(packet)

        def current() -> bool:
            try:
                return _task_selector(store, parent_task, child_task, self.clock) == request.task_id
            except ValueError:
                return False

        return self._confirm(request, current)

    def _confirm(self, request: Request, current: Callable[[], bool] | None = None) -> dict:
        if self.resolver is None:
            self._mark('skipped', request.request_id)
            return request.response('unavailable')
        result = self._resolve(request)
        if current and not current():
            result = request.response('denied')
        if not self._mark(result['status'], request.request_id):
            return request.response('unavailable')
        # The sink may take time. Record a compensating denial if the local
        # decision became stale during audit. This is not an atomic PI barrier.
        if current and result['status'] == 'ok' and not current():
            if not self._mark('denied', request.request_id):
                return request.response('unavailable')
            return request.response('denied')
        return result

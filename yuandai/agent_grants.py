"""Phase C: task-bound reference confirmation, not a memory reader.

No live PI binding, config switch, tool registration or persistent permit. Only
the isolated harness supplies a resolver. A pending call holds selectors, never
a decision; resume, forwarding and reuse all require a fresh resolution.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5
import time

PROFILE = "yd.agent-reference/0.1-draft"
OPERATION = "reference.resolve"
MAX_VERSION = 2**53 - 1
MAX_TASK_GRANT_SECONDS = 24 * 60 * 60
AUDIT_RETENTION_SECONDS = 90 * 24 * 60 * 60
MAX_AUDIT_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class FileAuditSink:
    """Explicit local fixture sink. Never wired to the default adapter/runtime."""

    path: Path
    clock: object = time.time

    def __call__(self, event: dict) -> None:
        if set(event) != {"capability", "outcome", "request_id"}:
            raise ValueError("invalid audit envelope")
        if event["capability"] != "agent_reference" or event["outcome"] not in {
                "ok", "denied", "unavailable", "skipped", "failed"}:
            raise ValueError("invalid audit fields")
        if event["request_id"] and _id(event["request_id"]) != event["request_id"]:
            raise ValueError("invalid audit request id")
        now = float(self.clock())
        kept = []
        try:
            if self.path.is_symlink():
                raise OSError("audit path must not be a symlink")
            if self.path.exists() and self.path.stat().st_size > MAX_AUDIT_BYTES:
                raise OSError("audit file exceeds local fixture limit")
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    item = json.loads(line)
                    ts = item.get("ts")
                    body = item.get("event")
                    if (type(ts) in (int, float) and now - AUDIT_RETENTION_SECONDS <= ts <= now
                            and type(body) is dict
                            and set(body) == {"capability", "outcome", "request_id"}
                            and body.get("capability") == "agent_reference"
                            and body.get("outcome") in {
                                "ok", "denied", "unavailable", "skipped", "failed"}
                            and (body.get("request_id") == "" or
                                 (type(body.get("request_id")) is str
                                  and _id(body["request_id"]) == body["request_id"]))):
                        kept.append({"ts": ts, "event": body})
                except (ValueError, TypeError, AttributeError, KeyError):
                    continue
        except FileNotFoundError:
            pass
        kept.append({"ts": now, "event": dict(event)})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + ".tmp")
        try:
            if temp.is_symlink():
                raise OSError("audit temp path must not be a symlink")
            with temp.open("w", encoding="utf-8", newline="\n") as stream:
                stream.writelines(json.dumps(row, separators=(",", ":")) + "\n" for row in kept)
                stream.flush()
                os.fsync(stream.fileno())
            if temp.stat().st_size > MAX_AUDIT_BYTES:
                raise OSError("retained audit exceeds local fixture limit")
            temp.replace(self.path)
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def _fields(obj, *keys):
    if type(obj) is not dict or obj.keys() != set(keys):
        raise ValueError("invalid reference fields")


def _id(value: str) -> str:
    if type(value) is not str or len(value) != 36 or str(UUID(value)) != value:
        raise ValueError("expected canonical UUID")
    return value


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


def task_context(store, parent_task: str, child_task: str, *, project_id: str, agent_id: str,
                 destination_id: str, purpose: str, request_id: str, record_id: str,
                 version: int, clock=time.time) -> dict:
    """Build selectors only for the exact live parent/child pair.

    This is a local lifecycle guard, not PI authorization. It issues no permit
    and makes no persistence claim. Callers must still resolve every use.
    """
    try:
        parent = store.meta(parent_task)
        child = store.meta(child_task)
    except Exception:
        parent = child = None
    if (not parent or not child or child.get("parent") != parent_task
            or parent.get("status") != "running" or child.get("status") != "running"):
        raise ValueError("task grant scope unavailable")
    created = child.get("created")
    parent_created = parent.get("created")
    now = clock()
    if (type(created) not in (int, float) or type(parent_created) not in (int, float)
            or parent_created > created or created > now
            or not parent_created <= now < parent_created + MAX_TASK_GRANT_SECONDS
            or not created <= now < created + MAX_TASK_GRANT_SECONDS):
        raise ValueError("task grant lifetime expired or invalid")
    packet = {
        "profile": PROFILE, "operation": OPERATION, "request_id": request_id,
        # Local task IDs are prefixed strings, while the v0.1 wire Id is UUID.
        # This deterministic opaque selector is only a fixture bridge; a
        # production mapping requires PI approval and a registered identity.
        "context": {"purpose": purpose, "destination_id": destination_id,
                    "scope": {"kind": "restricted", "project_id": project_id,
                              "task_id": str(uuid5(NAMESPACE_URL, "yd-local-task:" + child_task)),
                              "agent_id": agent_id}},
        "ref": {"id": record_id, "version": version},
    }
    # Complete closed-schema/type checks before emitting task-visible events.
    Request.parse(packet)
    return packet


def audit_context(store, parent_task: str, child_task: str, packet: dict) -> bool:
    """Recheck task pair after external work; never writes or persists a permit."""
    try:
        parent, child = store.meta(parent_task), store.meta(child_task)
        parsed = Request.parse(packet)
    except Exception:
        return False
    if (not parent or not child or parent.get("status") != "running"
            or child.get("status") != "running" or child.get("parent") != parent_task):
        return False
    created = child.get("created")
    parent_created = parent.get("created")
    now = time.time()
    return (type(created) in (int, float) and type(parent_created) in (int, float)
            and parent_created <= created <= now
            and now < min(parent_created, created) + MAX_TASK_GRANT_SECONDS
            and parsed.task_id == str(uuid5(NAMESPACE_URL, "yd-local-task:" + child_task)))


@dataclass(frozen=True)
class ReferenceAdapter:
    resolver: BoundResolver | None = None
    ledger: object | None = None

    def confirm(self, packet: dict) -> dict:
        """Reject malformed packets before dispatch. Never return a foreign projection."""
        try:
            request = Request.parse(packet)
        except ValueError:
            try:
                self._mark("skipped", "invalid_request")
            except Exception:
                pass
            raise ValueError("invalid reference request") from None
        if self.resolver is None:
            self._safe_mark("skipped", "disabled")
            return request.response("unavailable")
        try:
            reply = self.resolver.resolve(request)
            status = reply["status"]
            expected = request.response(status, reply.get("policy_version"))
            if (set(reply) != set(expected)
                    or any(reply[k] != expected[k] or type(reply[k]) is not type(expected[k])
                           for k in expected)):
                raise ValueError("mismatched projection")
        except Exception:
            # Do not log the exception, request or receiver data. No fallback to
            # a wider tool, mirror, previous response or the production client.
            self._safe_mark("failed", "resolution_failed")
            return request.response("unavailable")
        try:
            logged = self._mark(status, request.request_id)
        except Exception:
            logged = False
        if not logged:
            return request.response("unavailable")
        return expected

    def confirm_for_tasks(self, store, parent_task: str, child_task: str, **selectors) -> dict:
        packet = task_context(store, parent_task, child_task, **selectors)
        result = self.confirm(packet)
        if not audit_context(store, parent_task, child_task, packet):
            # The fresh confirmation is already stale if a task ended while the
            # resolver ran. Do not hand it to the caller.
            result = packet_response(packet, "denied")
            self._safe_mark("skipped", "task_ended")
            return packet_response(packet, "denied")
        # Existing task logs have no 90-day retention contract. Never put a
        # reference/audit record there. Only an explicit isolated audit sink
        # may receive the minimum envelope; the default persists nothing.
        # If even the isolated sink takes long enough for the task to end,
        # discard the fresh success. No atomic commit is claimed here.
        if not audit_context(store, parent_task, child_task, packet):
            self._safe_mark("skipped", "task_ended")
            return packet_response(packet, "denied")
        try:
            logged = self._mark(result["status"], result["request_id"])
        except Exception:
            logged = False
        if not logged:
            return packet_response(packet, "unavailable")
        return result

    def _mark(self, outcome: str, reason: str) -> None:
        # Do not call global diagnostics; no hidden persistence side effect.
        if self.ledger is not None:
            self.ledger({"capability": "agent_reference", "outcome": outcome,
                         "request_id": reason if reason != "disabled" else ""})
        return True

    def _safe_mark(self, outcome: str, reason: str) -> None:
        try:
            self._mark(outcome, reason)
        except Exception:
            pass


def packet_response(packet: dict, status: str) -> dict:
    return Request.parse(packet).response(status)

"""#5 B: offline examples and decision table, not a PI client or an authorizer."""
from copy import deepcopy
from dataclasses import dataclass, replace
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest
from referencing import Registry, Resource


ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / "docs/architecture/agent-grants-b"
BASE = json.loads((ROOT / "memory/contracts/memory-api/v0.1/schema.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((DRAFT / "schema.json").read_text(encoding="utf-8"))
EXAMPLE = json.loads((DRAFT / "example.json").read_text(encoding="utf-8"))
# No HTTP resolver: only vendored definitions can be used.
REGISTRY = Registry().with_resource(BASE["$id"], Resource.from_contents(BASE))
VALIDATOR = Draft202012Validator(SCHEMA, registry=REGISTRY, format_checker=FormatChecker())
OTHER_ID = "00000000-0000-4000-8000-000000000099"


def test_draft_uses_base_types_but_is_not_a_dispatch_request():
    Draft202012Validator.check_schema(SCHEMA)
    VALIDATOR.validate(EXAMPLE)
    assert not Draft202012Validator(BASE).is_valid(EXAMPLE)


@pytest.mark.parametrize("path,value", [
    ("profile", "0.1"), ("operation", "knowledge.revise"), ("request_id", "-" * 36),
    ("actor_id", OTHER_ID), ("owner_id", OTHER_ID), ("context.grant_id", OTHER_ID),
    ("context.purpose", ""), ("context.destination_id", None),
    ("context.scope", {"kind": "user"}), ("context.scope.device_id", OTHER_ID),
    ("context.scope.project_id", None), ("context.scope.task_id", None),
    ("context.scope.agent_id", None), ("ref.version", 0), ("ref.body", "synthetic"),
])
def test_closed_request(path, value):
    request = deepcopy(EXAMPLE)
    node = request
    *parents, key = path.split(".")
    for name in parents:
        node = node[name]
    if value is None:
        del node[key]
    else:
        node[key] = value
    assert not VALIDATOR.is_valid(request)


def response(status):
    envelope = {k: EXAMPLE[k] for k in ("profile", "operation", "request_id")}
    return dict(envelope, status=status)


def test_documented_success_matches_example_request():
    text = (DRAFT / "README.md").read_text(encoding="utf-8")
    success = json.loads(text.split("```json\n", 1)[1].split("```", 1)[0])
    VALIDATOR.validate(success)
    assert success == dict(response("ok"), ref=EXAMPLE["ref"], policy_version=1)


@pytest.mark.parametrize("status", ["ok", "denied", "unavailable"])
def test_projection_has_no_payload_or_failure_metadata(status):
    bare = response(status)
    released = dict(bare, policy_version=1, ref=EXAMPLE["ref"])
    assert VALIDATOR.is_valid(bare) == (status != "ok")
    assert VALIDATOR.is_valid(released) == (status == "ok")
    for field in ("ref", "policy_version"):
        assert not VALIDATOR.is_valid(dict(bare, **{field: released[field]}))
    for field in ("text", "source_id", "reason", "actor_id"):
        assert not VALIDATOR.is_valid(dict(released if status == "ok" else bare, **{field: OTHER_ID}))


# Fixed selectors in a synthetic assignment, independent of the request file.
ASSIGNED_CONTEXT = {
    "purpose": "development",
    "scope": {
        "kind": "restricted",
        "project_id": "00000000-0000-4000-8000-000000000002",
        "task_id": "00000000-0000-4000-8000-000000000003",
        "agent_id": "00000000-0000-4000-8000-000000000004",
    },
    "destination_id": "00000000-0000-4000-8000-000000000005",
}
ASSIGNED_REF = {"id": "00000000-0000-4000-8000-000000000006", "version": 2}


# Synthetic facts on the *server* side, never part of the request.
@dataclass(frozen=True)
class Facts:
    owner: str = "one"
    actor: str = "child-A"
    session_active: bool = True
    agent_binding: str = "00000000-0000-4000-8000-000000000004"
    task_parent: str = "parent-task"
    parent_active: bool = True
    task_active: bool = True
    parent_grant: bool = True
    child_grant: bool = True
    parent_sources: tuple = ("blue", "green")
    child_sources: tuple = ("blue",)
    source: str = "blue"
    source_active: bool = True
    record_eligible: bool = True
    metadata_allowed: bool = True
    sensitivity_allowed: bool = True
    explicit_deny: bool = False
    current_version: int = 2
    now: int = 10
    parent_window: tuple[int, int] = (4, 15)
    child_window: tuple[int, int] = (8, 12)
    policy_available: bool = True


def example_outcome(request, facts):
    """One fixed fixture; no identity construction, persistence or I/O."""
    VALIDATOR.validate(request)
    if not facts.policy_available:
        return "unavailable"
    parent_start, parent_end = facts.parent_window
    child_start, child_end = facts.child_window
    permitted = (
        facts.owner == "one" and facts.actor == "child-A" and facts.session_active
        and facts.agent_binding == request["context"]["scope"]["agent_id"]
        and request["context"] == ASSIGNED_CONTEXT and request["ref"] == ASSIGNED_REF
        and facts.task_parent == "parent-task" and facts.parent_active and facts.task_active
        and facts.parent_grant and facts.child_grant
        and max(parent_start, child_start) <= facts.now < min(parent_end, child_end)
        and facts.source in facts.parent_sources and facts.source in facts.child_sources
        and facts.source_active and facts.record_eligible and facts.metadata_allowed
        and facts.sensitivity_allowed
        and facts.current_version == request["ref"]["version"] and not facts.explicit_deny
    )
    return "ok" if permitted else "denied"


@pytest.mark.parametrize("field,value", [
    ("project_id", OTHER_ID), ("task_id", OTHER_ID), ("agent_id", OTHER_ID),
    ("purpose", "research"), ("destination_id", OTHER_ID), ("id", OTHER_ID), ("version", 3),
])
def test_valid_shape_does_not_grant_another_scope_or_ref(field, value):
    request = deepcopy(EXAMPLE)
    context = request["context"]
    node = next(obj for obj in (context, context["scope"], request["ref"]) if field in obj)
    node[field] = value
    assert example_outcome(request, Facts()) == "denied"


@pytest.mark.parametrize("change", [
    {"owner": "two"}, {"actor": "child-B"}, {"agent_binding": OTHER_ID},
    {"task_parent": "different"}, {"source": "green"}, {"parent_sources": ("green",)},
    {"session_active": False}, {"parent_active": False}, {"task_active": False},
    {"parent_grant": False}, {"child_grant": False}, {"now": 12}, {"now": 13},
    {"source_active": False}, {"current_version": 3}, {"explicit_deny": True},
    {"sensitivity_allowed": False}, {"record_eligible": False}, {"metadata_allowed": False},
], ids=lambda change: str(change))
def test_previous_ok_never_substitutes_for_current_facts(change):
    initial = Facts()
    assert example_outcome(EXAMPLE, initial) == "ok"
    assert example_outcome(EXAMPLE, replace(initial, **change)) == "denied"


@pytest.mark.parametrize("parent,child,now,expected", [
    ((4, 15), (8, 12), 7, "denied"),
    ((4, 15), (8, 12), 8, "ok"),
    ((8, 12), (4, 15), 7, "denied"),
    ((8, 12), (4, 15), 8, "ok"),
    ((8, 12), (4, 15), 11, "ok"),
    ((8, 12), (4, 15), 12, "denied"),
    ((4, 8), (8, 12), 8, "denied"),
])
def test_only_the_intersection_of_both_half_open_windows(parent, child, now, expected):
    facts = Facts(parent_window=parent, child_window=child, now=now)
    assert example_outcome(EXAMPLE, facts) == expected


def test_unavailable_is_not_permission_or_empty_success():
    initial = Facts()
    assert example_outcome(EXAMPLE, initial) == "ok"
    assert example_outcome(EXAMPLE, replace(initial, policy_available=False)) == "unavailable"

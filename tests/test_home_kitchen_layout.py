"""Plan-level tests only; these do not certify Blender or product clearances."""
import sys
from pathlib import Path
import copy
import pytest
import yaml

HOME = Path(__file__).resolve().parents[1] / 'design/home'
sys.path.insert(0, str(HOME))
import kitchen_layout_audit as layout


def plan():
    return yaml.safe_load((HOME / 'floorplan.yaml').read_text(encoding='utf-8'))


def test_candidate_approximate_audit_does_not_mutate_source():
    original = plan()
    before = copy.deepcopy(original)
    assert layout.audit_candidate(original) == ([], [], [])
    assert original == before


def test_assumed_door_sector_detects_and_avoids_obstacles():
    assert layout.sweep_hits((2.70, 9.90, 2.80, 10.00))
    assert not layout.sweep_hits(layout.COUNTERTOP)
    assert all(not layout.sweep_hits(stool) for stool in layout.STOOLS)


def test_changed_base_plan_is_not_silently_reused():
    data = plan()
    next(i for i in data['furniture']['kitchen'] if i['id'] == 'fridge')['rect'][0] = .1
    with pytest.raises(ValueError, match='baseline plan changed'):
        layout.audit_candidate(data)


def test_fridge_no_longer_exempt_from_west_counter(monkeypatch):
    monkeypatch.setattr(layout, 'FRIDGE', (.1, 8.0, .6, 8.6))
    pairs, _, _ = layout.audit_candidate(plan())
    assert any(a == 'fridge' and b == 'counter_w' for _, a, b, _ in pairs)

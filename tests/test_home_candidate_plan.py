"""Tests for the isolated plan overlay, not the production layout."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest
import yaml

from yuandai.home_nav import NavGrid

ROOT = Path(__file__).resolve().parents[1]
module_path = ROOT / 'design/home/candidate_plan.py'
spec = importlib.util.spec_from_file_location('candidate_plan', module_path)
candidate_plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate_plan)


@pytest.fixture
def plan():
    return yaml.safe_load((ROOT / 'design/home/floorplan.yaml').read_text(encoding='utf-8'))


def item(plan, room, name):
    return next(obj for obj in plan['furniture'][room] if obj['id'] == name)


def test_overlay_is_isolated_and_updates_selected_features(plan):
    original = deepcopy(plan)
    candidate = candidate_plan.derive(plan)
    assert plan == original
    assert candidate['candidate_metadata']['status'] == 'isolated_partial_overlay_not_production'
    assert item(candidate, 'kitchen', 'fridge')['rect'] == [2.48, 10.14, 3.04, 10.8]
    assert item(candidate, 'closet', 'closet_ottoman')['circle'] == [2.2, 1.75, .23]
    assert item(candidate, 'kitchen', 'bar_stool_1')['circle'] == [2.78, 8.70, .19]
    doors = {d['id']: d for d in candidate['doors']}
    assert doors['closet_door']['swing'] == 'north'
    assert doors['bath_door']['at'] == [5.2, 2.6, 4.4, 2.6]
    assert doors['bath_door']['swing'] == 'south'


def test_changed_baseline_is_rejected_without_mutation(plan):
    item(plan, 'kitchen', 'fridge')['rect'][0] += .01
    with pytest.raises(ValueError, match='Unexpected baseline'):
        candidate_plan.derive(plan)


def test_new_stool_changes_grid_and_old_route_needs_recheck(plan):
    original = NavGrid(plan)
    candidate = NavGrid(candidate_plan.derive(plan))
    bar_spot = (2.75, 8.6)  # this is a seated destination, not proof of an error
    assert original.is_free(bar_spot)
    assert not candidate.is_free(bar_spot)
    start, end = (4.85, 4.35), (2.45, 1.2)
    assert all(grid.is_free(point) for grid in (original, candidate) for point in (start, end))
    old_path = original.route(start, end)
    assert old_path
    assert any(not candidate.clear(a, b) for a, b in zip(old_path, old_path[1:]))
    new_path = candidate.route(start, end)
    assert new_path and all(candidate.clear(a, b) for a, b in zip(new_path, new_path[1:]))

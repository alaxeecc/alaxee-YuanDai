from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'design/home'))
from space_audit import HOME, audit, bounds, door_hits, door_sector, load_cameras, overlap, svg


def test_footprints_and_positive_area_overlap():
    assert bounds({'circle': [2, 3, 0.5]}) == (1.5, 2.5, 2.5, 3.5)
    assert overlap({'rect': [0, 0, 1, 1]}, {'rect': [1, 0, 2, 1]}) == 0
    assert overlap({'rect': [0, 0, 1, 1]}, {'rect': [.5, .5, 2, 2]}) == pytest.approx(.25)


def test_door_quadrant_uses_hinge_closed_leaf_and_swing():
    door = {'at': [0, 0, 0, -1], 'swing': 'east'}
    assert door_sector(door, .3, -.3)
    assert not door_sector(door, -.3, -.3)
    assert not door_sector(door, .8, -.8)
    assert door_hits(door, {'rect': [.2, -.4, .3, -.3]})
    assert not door_hits(door, {'rect': [-.5, -.4, -.3, -.3]})


def test_overlaps_are_reported_but_rugs_and_assemblies_are_excluded():
    plan = {'rooms': [{'id': 'r', 'rect': [0, 0, 5, 5]}], 'doors': [],
            'furniture': {'r': [{'id': 'bed', 'rect': [0,0,1,1]},
                                {'id': 'chair', 'rect': [.5,.5,1.5,1.5]},
                                {'id': 'rug_bed', 'rect': [0,0,2,2]}]}}
    pairs, doors, outside = audit(plan)
    assert pairs == [('r', 'bed', 'chair', .25)]
    assert not doors and not outside


def test_floorplan_contract_and_map():
    plan = yaml.safe_load((HOME / 'floorplan.yaml').read_text(encoding='utf-8'))
    pairs, doors, outside = audit(plan)
    assert not pairs and not doors and not outside
    rooms = {k: {i['id']: i for i in v} for k, v in plan['furniture'].items()}
    assert plan['outline'][0] - rooms['bedroom']['bed']['rect'][2] == pytest.approx(.7)
    assert rooms['living']['sofa']['front'] == 'south'
    assert rooms['bath']['tub']['rect'][2] == pytest.approx(7.5)
    assert len(load_cameras()) >= 6
    image = svg(plan, load_cameras())
    assert image.startswith('<svg') and image.endswith('</g></svg>')

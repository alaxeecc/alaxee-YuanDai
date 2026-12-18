"""0018：冻结对照和投递边界，不要求失败样例今后仍然失败。"""
from dataclasses import replace

import pytest

from scripts import linked_retrieval as exp, linked_retrieval_cases as cases
from scripts import memory_comparison as base
from scripts.memory_comparison_cases import PAIRS, Q, W, F


@pytest.mark.parametrize('bad', [(True, 2), (1, 2.0), (2, 1), (1, 1), (1,), (1, 2, 3), (0, 2), (1, 4), [1, 2]])
def test_selection_is_strict_and_fills_budget(bad):
    with pytest.raises(ValueError, match='selection'):
        base.deliver((Q, F, W), bad, 2)


@pytest.mark.parametrize('name', exp.STRATEGIES)
def test_delivery_costs_roles_and_replay(name, monkeypatch):
    seen = []
    for reader in ('read_raw', 'read_structure'):
        fn = getattr(base, reader)
        def record(sources, company, fn=fn):
            seen.append(sources)
            return fn(sources, company)
        monkeypatch.setattr(base, reader, record)
    p = cases.LONG[0]
    choice, trial = exp.run(p.lines, p.company, 2, name)
    other = replace(p, key='x', needed=(2,), expected='lively', unsafe=(3,))
    assert exp.checkup(other, name, choice, trial) != 'bad'
    assert len(seen) == 4 and all(batch == seen[0] for batch in seen)
    assert len(seen[0]) == 2 and [s.seq for s in seen[0]] == [1, 2]
    for src, n in zip(seen[0], choice.rows, strict=True):
        assert src.direct != p.lines[n-1].startswith('A:') and src.text == p.lines[n-1].removeprefix('A:')
    for bad in (None, True, 1, 2.0, 3):
        with pytest.raises(ValueError):
            exp.select(p.lines, p.company, bad, name)
    assert exp.select((Q,), 'alone', 2, name).rows == (1,)


def test_terms_identical_to_original_and_time_controls():
    for _, probes, _ in cases.GROUPS:
        for p in probes:
            assert exp.run(p.lines, p.company, 2, 'terms')[1] == base.compare(p.lines, p.company, 2)
    assert exp.select((Q, cases.PET, cases.TASTE), 'alone', 2, 'recent').rows == (2, 3)
    assert exp.select((Q, cases.PET, cases.TASTE), 'alone', 2, 'tail').rows == (1, 3)
    assert exp.select((cases.PET, F, Q), 'alone', 2, 'tail').rows == (2, 3)


def test_retrieval_trace_and_targets():
    def pick(*lines, company='alone'):
        return exp.select(lines, company, 2, 'linked')
    assert pick(Q, cases.TASTE, W, cases.NOISE).rows == (1, 3)
    assert pick(Q, cases.TASTE, W, cases.NOISE).path == 'earlier_link'
    assert pick(Q, cases.NOISE, '刚才那条作废了。', cases.PET).rows == (1, 3)
    assert pick(Q, cases.NOISE, 'A:刚才那条作废了。').path == 'anchor:terms'
    assert pick(Q, cases.NOISE, '清淡那条作废了。').path == 'anchor:terms'
    assert pick(Q, cases.NOISE, '跟朋友那条作废了。').path == 'anchor:terms'
    assert pick(cases.PET, cases.TASTE, cases.NOISE).path == 'no_anchor:terms'
    assert pick(Q, F, cases.NOISE).rows == (1, 3)
    assert pick(Q, F, cases.NOISE, company='friends').rows == (2, 3)


def test_replay_drift_and_missing_labels_stop_scoring(monkeypatch):
    p = cases.LONG[0]
    choice, t = exp.run(p.lines, p.company, 2, 'linked')
    assert exp.checkup(p, 'linked', choice, t) != 'bad'
    assert exp.checkup(p, 'linked', choice, replace(t, delivered=(True, 3))) == 'bad'
    assert exp.checkup(p, 'linked', choice, replace(t, raw=base.Advice('quiet', (2,)))) == 'bad'
    with pytest.raises(ValueError, match='integrity'):
        exp.checkup(p, 'terms', choice, t)
    with pytest.raises(ValueError, match='integrity'):
        exp.evaluate((replace(PAIRS[2], targets=(2,)),), {})
    for pair in ((), (1, True), (1, 4), (3, 1), (1, 6), (2, 2), [1, 2]):
        with pytest.raises(ValueError, match='follow-up'):
            exp.evaluate((p,), {p.key: pair})
    monkeypatch.setattr(cases, 'GROUPS', cases.GROUPS[:-1])
    with pytest.raises(ValueError, match='incomplete'):
        exp.demo()


def test_bad_index_or_role_stops_delivery(monkeypatch):
    monkeypatch.setattr(exp, 'evidence_health', lambda *args, **kw: {'status': 'bad'})
    with pytest.raises(ValueError, match='index integrity'):
        exp.run((Q, W), 'alone', 2, 'linked')
    original = base.deliver
    monkeypatch.setattr(base, 'deliver', lambda *args: tuple(replace(s, role='user') for s in original(*args)))
    with pytest.raises(ValueError, match='source integrity'):
        exp.run(('A:' + Q, W), 'alone', 2, 'recent')


def test_accounting_is_order_independent_and_exposes_failures_without_text():
    probes = cases.LONG + PAIRS
    rows, scores = exp.evaluate(probes, cases.FOLLOW_UP)
    reverse, other = exp.evaluate(probes[::-1], cases.FOLLOW_UP)
    assert scores == other and sorted(rows) == sorted(reverse)
    assert len(rows) == len(probes) * 5 and len(exp.demo()) == 315
    assert not any(line.removeprefix('A:') in row for p in probes for line in p.lines for row in rows)
    for name, c in scores.items():
        assert sum(c[k] for k in ('read', 'closed', 'unread', 'exposed')) == c['pairs'] == 9
        assert c['indexed'] == (sum(len(p.lines) for p in probes) if name in ('anchor', 'linked') else 0)
        for r in ('A_', 'E_'):
            assert sum(c[r+k] for k in ('grounded', 'miss', 'withheld', 'wrong', 'unsupported')) == len(probes)
            assert c[r+'wrong'] == scores['terms'][r+'wrong'] + c[r+'new_wrong'] - c[r+'removed_wrong']
            assert c[r+'grounded'] == scores['terms'][r+'grounded'] + c[r+'gained'] - c[r+'lost']

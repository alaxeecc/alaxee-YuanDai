"""0019 合成经历；逐时点判据与不应跨越的边界。"""
from dataclasses import replace
from itertools import product

import pytest

from scripts import lifecycle_comparison as comparison
from scripts.lifecycle_cases import CHANGE, CONTROL, F, FOOD, L, OPEN, P, PF, Q, W, WF
from yuandai.cognitive_candidates import Ref, Source
from yuandai.cognitive_context import Situation, decide
from yuandai.cognitive_evidence import Evidence, associate
from yuandai.cognitive_lifecycle import checkup, preview

BASE = Situation('setting', ('quiet', 'lively'), company='alone')
FRIENDS = replace(BASE, company='friends')


def history(*lines):
    return tuple(Evidence(Source(i, 1, line.removeprefix('A:'),
                                 role='assistant' if line.startswith('A:') else 'user'), i)
                 for i, line in enumerate(lines, 1))


def run(batch, scene=BASE, day=1):
    p = preview(batch, scene, day=day)
    assert checkup(batch, scene, p, day=day)['status'] != 'bad'
    return p


@pytest.mark.parametrize('story', CONTROL, ids=lambda s: s.key)
def test_control_endpoint(story):
    _, stats = comparison.evaluate((story,), None)
    assert stats['prefixes'] == len(story.lines) and not stats['mismatch']
    assert stats['grounded' if story.value else 'withheld'] == 1


def test_separate_advice_and_disposition_including_failures(monkeypatch):
    rows, stats = comparison.evaluate(CONTROL, 2)
    assert stats['incomplete'] == 16 and stats['mismatch'] == 13
    assert [r[:3] for r in rows if 'wrong=' in r] == ['L07', 'L10']
    assert stats['bad_refs'] == 3
    _, stats = comparison.evaluate(OPEN, None)
    assert stats['mismatch'] == 5 and stats['miss'] == 2
    assert len(comparison.demo()) == 60
    monkeypatch.setattr(comparison, 'OPEN', OPEN[1:])
    with pytest.raises(ValueError, match='incomplete'):
        comparison.demo()


@pytest.mark.parametrize('stop', [PF, WF])
def test_local_barrier_and_unchanged_baseline(stop):
    b = history(Q, F, stop)
    p = run(b, FRIENDS)
    assert p.decision.action == 'options'
    assert run(b).decision.value == 'quiet'
    assert run(b, replace(BASE, company='unknown')).decision.action == 'options'
    assert run(b, replace(FRIENDS, current='lively')).decision.action == 'current'
    assert run(b, replace(FRIENDS, goal='choose', reversible=False)).decision.action == 'ask'
    if stop == PF:
        assert associate(b, day=1).links[-1].reason == 'abstained'
    else:
        assert decide(b, FRIENDS, day=1).value == 'quiet'
    assert run(history(Q, F, stop, FOOD, Q), FRIENDS).decision.action == 'options'
    assert run(history(Q, F, stop, F), FRIENDS).decision.value == 'lively'


def test_multiple_pending_events_and_versions():
    b = history(Q, P, P, FOOD, Q)
    b = (replace(b[0], source=replace(b[0].source, version=3)),) + b[1:]
    p = run(b)
    assert p.events[1].targets == (Ref(1, 3, 1),)
    assert p.events[-1].targets == (Ref(2, 1, 1), Ref(3, 1, 1))
    assert p.cases[0].support == (Ref(1, 3, 1), Ref(5, 1, 1))
    assert not p.cases[0].paused_by
    earlier = run(b[:3])
    assert earlier.events == p.events[:3] and earlier.cases[0].paused_by == p.events[-1].targets


@pytest.mark.parametrize('stop', [P, W])
def test_same_episode_as_disposition_cannot_confirm(stop):
    b = history(Q, stop, Q)
    p = run(b[:2] + (replace(b[2], episode=2),))
    assert p.events[-1].kind == 'dependent' and not p.decision.value


@pytest.mark.parametrize('earlier', ['我选择了安静。', FOOD])
def test_late_old_episode_is_blocked_even_when_endpoint_looks_right(earlier):
    b = history(Q, earlier, W, Q, F)
    b = b[:3] + (replace(b[3], episode=2), b[4])
    before = run(b[:4], FRIENDS)
    assert before.events[-1].kind == 'dependent'
    assert before.events[-1].targets == (Ref(3, 1, 1),)
    assert not before.decision.value
    assert run(b, FRIENDS).decision.value == 'lively'
    assert not run(b).decision.value


@pytest.mark.parametrize('stop, refs', [(W, (4,)), (P, (1, 4))])
def test_dependent_row_never_becomes_support_or_target(stop, refs):
    b = history(Q, stop, Q, Q, W)
    b = b[:2] + (replace(b[2], episode=2),) + b[3:]
    p = run(b[:4])
    assert [e.kind for e in p.events[-2:]] == ['dependent', 'restored']
    assert p.decision.value == 'quiet'
    expected = tuple(Ref(n, 1, 1) for n in refs)
    assert p.cases[0].support == p.decision.assessments[0].refs == expected
    assert run(b).events[-1].targets == expected


@pytest.mark.parametrize('stop', [PF, WF])
def test_local_barrier_also_protects_the_wish_at_its_own_time(stop):
    b = history(Q, F, stop, '我和朋友在一起时这次想去热闹的地方。', F)
    event = run(b, FRIENDS).events[3]
    assert event.kind == 'occasion' and not event.targets
    assert run(b[:4], FRIENDS).events[-1] == event


def test_echo_neighbors_and_new_pause_form():
    p = run(history(Q, 'A:' + L, FOOD, 'A:' + L, L))
    assert p.events[-1].prompts == (Ref(4, 1, 0),)
    b = history(Q, 'A:' + P, P)
    assert run(b[:2]).decision.value == 'quiet'
    p = run(b)
    assert p.events[-1].prompts == (Ref(2, 1, 0),)
    assert p.events[-1].link.reason == 'possible_echo_conflict' and not p.decision.value


def test_restoration_after_change_of_predicate():
    p = run(history(Q, '我从今天起不喜欢安静。', '我从今天起喜欢安静。', Q))
    assert p.events[-1].kind == 'restored' and p.events[-1].targets == (Ref(2, 1, 1),)
    assert p.decision.assessments[0].refs == (Ref(4, 1, 1),)


def test_failed_derivative_still_points_to_whole_parent():
    a, b = history(Q, Q)
    p = run((a, replace(b, source=replace(b.source, origin='failed'), derived_from=Ref(1, 1, 0))))
    assert p.events[-1].kind == 'unread' and not p.cases and not p.decision.value


def test_replayed_source_and_derived_confirmation():
    b = history(Q, P, Q)
    derived = replace(b[2], derived_from=Ref(1, 1, 0))
    p = run(b[:2] * 2 + (derived,))
    assert len(p.events) == 3 and p.events[-1].kind == 'derived' and not p.decision.value
    bad = b[:2] + (replace(derived, derived_from=Ref(1, 2, 0)),)
    assert preview(bad, BASE, day=1).fault == 'invalid_parent'
    assert checkup(bad, BASE, p, day=1)['status'] == 'bad'


def test_echo_lineage_survives_intervening_episodes():
    b = history(Q, 'A:' + L, L, FOOD, L)
    p = run(b[:-1] + (replace(b[-1], episode=3),))
    assert p.events[2].prompts == p.events[4].prompts == (Ref(2, 1, 0),)
    assert p.events[-1].link.reason == 'possible_echo_conflict'
    assert not p.decision.value and p.cases[0].support == (Ref(1, 1, 1),)


def test_multiple_clauses_and_changed_value_then_withdrawn():
    p = run(history(FOOD + Q, CHANGE, '我收回偏好热闹的说法。'))
    assert p.events[2].targets == (Ref(1, 1, 2),)
    assert p.events[3].targets == (Ref(2, 1, 1),)
    assert not p.decision.value and [c.claim.facet for c in p.cases] == ['taste']


def test_independent_confirmation_does_not_outvote_conflict():
    p = run(history(Q, P, L, Q))
    assert p.events[-1].kind == 'contested' and not p.decision.value
    assert all(c.counter for c in p.cases)


@pytest.mark.parametrize('line', ['我朋友暂不确定是否偏好安静。', '我今天暂不确定是否偏好安静。',
                                 '我暂不确定是否偏好安静。' + Q, '朋友说' + P, '照旧吧。'])
def test_no_partial_matches_or_unbound_restore(line):
    p = run(history(Q, line))
    assert p.events[-1].kind == 'unread' and not p.cases and not p.decision.value


@pytest.mark.parametrize('stop', [PF, WF])
def test_unread_breaks_restoration_chain_without_opening_fallback(stop):
    b = history(Q, F, stop, '照旧吧。', Q, F)
    assert not run(b[:-1], FRIENDS).decision.value
    p = run(b, FRIENDS)
    assert p.events[-1].kind == 'formed' and not p.events[-1].targets
    assert p.decision.assessments[0].refs == (Ref(6, 1, 1),)


def test_three_step_dependency_invariant():
    lines = (Q, P, W, L, CHANGE, F, '我今天偏好安静。', '照旧吧。', '我不喜欢安静。')
    groups = ((1, 2, 3), (1, 1, 2), (1, 2, 2), (1, 2, 1))
    affected = 0
    for sequence, episodes in product(product(lines, repeat=3), groups):
        b = tuple(replace(e, episode=n) for e, n in zip(history(*sequence), episodes, strict=True))
        p = run(b)
        excluded = {e.link.source for e in p.events if e.kind == 'dependent'}
        if not excluded:
            continue
        affected += 1
        assert all(excluded.isdisjoint(c.support + c.counter) for c in p.cases)
        assert all(excluded.isdisjoint(e.targets) for e in p.events if e.kind != 'repeated')
        assert all(excluded.isdisjoint(a.refs) for a in p.decision.assessments)
    assert affected > 0


def test_time_and_occasions_are_not_confirmation():
    for end in ('我今天偏好热闹。', '我这次想去热闹的地方。', '我从明天起偏好安静。', '我选择了安静。'):
        b = history(Q, P, end)
        assert not run(b, day=20).decision.value
    b = history(Q, '我今天偏好热闹。')
    assert not run(b).decision.value and run(b, day=2).decision.value == 'quiet'
    assert run(history(Q, '我这次偏好热闹。')).decision.value == 'quiet'


def test_replay_detects_forged_dependencies_and_advice_without_disclosure():
    b = history(Q, 'A:' + W, W, Q)
    p = run(b)
    for fake in (replace(p, events=p.events[:2] + (replace(p.events[2], prompts=()),) + p.events[3:]),
                 replace(p, events=p.events[:-1] + (replace(p.events[-1], targets=(Ref(True, 1, 1),)),)),
                 replace(p, cases=()), replace(p, decision=replace(p.decision, value='lively'))):
        status = checkup(b, BASE, fake, day=1)
        assert status['status'] == 'bad' and '安静' not in str(status) and 'quiet' not in str(status)

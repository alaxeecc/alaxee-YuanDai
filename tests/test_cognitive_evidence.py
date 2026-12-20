"""M2.2 只读证据关联：只用合成材料。"""
from dataclasses import FrozenInstanceError, replace
import json

import pytest

from yuandai.candidate_reading import local_reader
from yuandai.cognitive_candidates import MAX_SOURCES, Ref, Source
from yuandai.cognitive_evidence import Evidence, Report, associate, checkup

Q = '我偏好安静。'
L = '我偏好热闹。'
NO = '我不喜欢安静。'
LIKE = '我平时喜欢安静。'
OUT = '我这次想去热闹的地方。'
CHANGE = '我从今天起偏好热闹。'
REPAIR = '之前你记反了，我偏好热闹。'
DROP = '我收回偏好安静的说法。'
ACT = '我选择了安静的地方。'


def ev(n, text, group, parent=None, **kw):
    return Evidence(Source(n, n, text, **kw), group, parent)


def story(*texts):
    return tuple(ev(i, t, i) for i, t in enumerate(texts, 1))


def refs(*nums):
    return tuple(Ref(n, 1, 1) for n in nums)


def run(batch, **kw):
    result = associate(batch, day=len(batch), **kw)
    assert not result.fault
    assert checkup(batch, result, day=len(batch))['status'] != 'bad'
    return result


@pytest.mark.parametrize('missing', ['我工作时收回偏好安静的说法。', '之前你记反了，我工作时偏好热闹。'])
def test_missing_local_target_blocks_fallback_only_until_a_new_local_preference(missing):
    work = '我工作时这次想去热闹的地方。'
    result = run(story(Q, missing, work, OUT, '我工作时偏好安静。', work))
    assert result.links[1].reason == 'missing_target'
    assert result.links[2].reason == 'occasion' and not result.links[2].targets
    assert result.links[3].targets == refs(1)
    assert result.links[5].targets == refs(5)


def test_episode_not_position_day_wording_or_replay():
    one = ev(1, Q + Q, 8, version=3)
    batch = (one, ev(2, '我更喜欢安静。', 8), ev(3, Q, 9), one)
    r = run(batch)
    assert r.replays == 1 and replace(r, replays=0) == run(batch[:-1])
    assert [x.reason for x in r.links] == ['statement', 'same_episode', 'same_episode', 'statement']
    assert r.cases[0].support == (Ref(1, 3, 1), Ref(3, 1, 1))
    assert r.cases[0].state == 'corroborated'
    with pytest.raises(FrozenInstanceError):
        r.links = ()


def test_same_day_can_hold_distinct_experiences():
    r = run((ev(1, Q, 2), Evidence(Source(2, 1, Q), 3)))
    assert r.cases[0].support == refs(1, 2)


def test_derivations_and_transitive_copies_do_not_survive_as_support():
    b = (ev(1, Q, 1), ev(2, Q, 2, Ref(1, 1, 0), origin='summary'),
         ev(3, Q, 3, Ref(2, 1, 0)), ev(4, DROP, 4), ev(5, Q, 5, Ref(3, 1, 0)))
    assert run(b[:3]).cases[0].support == refs(1)
    assert not run(b).cases
    assert run(b).links[-1].targets == (Ref(3, 1, 0),)


@pytest.mark.parametrize('meta', [dict(role='assistant'), dict(role='tool'), dict(role='system'),
                                  dict(origin='summary'), dict(origin='reported'), dict(origin='external')])
def test_echo_has_no_independent_authority(meta):
    seen = []
    r = run((ev(1, Q, 1, **meta), ev(2, '我更喜欢安静。', 2)),
            reader=lambda clause: seen.append(clause) or local_reader(clause))
    assert seen == ['我更喜欢安静']
    assert not r.cases and r.links[-1].reason == 'possible_echo'


@pytest.mark.parametrize('text,reason', [('我朋友偏好安静。', 'other_subject'), ('我可能偏好安静。', 'uncertain'),
                                         ('我感到疲惫。', 'state'), ('我最近越来越喜欢热闹。', 'trend'),
                                         ('我最近偏好安静。', 'recent'), ('我从明天起偏好安静。', 'future'),
                                         (OUT, 'occasion'), ('我今天喜欢安静。', 'occasion')])
def test_non_durable_signals_stay_out_even_when_repeated(text, reason):
    r = run(story(*([text] * 12)))
    assert not r.cases and {x.reason for x in r.links} == {reason}


def test_observation_is_not_a_vote_or_confirmation():
    r = run((ev(1, ACT, 8), ev(2, ACT, 8), ev(3, ACT, 9), ev(4, Q, 10), ev(5, L, 11)))
    behavior, quiet, lively = r.cases
    assert behavior.state == 'hypothesis' and behavior.support == refs(1, 3)
    assert r.links[0].signal.basis == 'inferred'
    assert quiet.observations == refs(1, 3) and quiet.support == refs(4)
    assert not lively.observations and lively.counter == refs(4)


@pytest.mark.parametrize('rival', [L, NO])
@pytest.mark.parametrize('first', [True, False])
def test_one_counterexample_blocks_majority_and_default_in_both_orders(rival, first):
    many = [Q] * 10
    b = story(*([rival] + many if first else many + [rival]), OUT)
    r = run(b)
    assert [c.state for c in r.cases] == ['contested', 'contested']
    assert r.cases[0].counter == r.cases[1].support and r.cases[1].counter == r.cases[0].support
    assert r.links[-1].reason == 'occasion' and not r.links[-1].targets
    assert checkup(b, r, day=len(b))['status'] == 'warn'


def test_multi_clause_same_episode_does_not_hide_contradiction():
    r = run(story(Q + NO))
    assert r.cases[0].counter == (Ref(1, 1, 2),)
    assert r.cases[1].counter == refs(1)


def test_no_cross_condition_boost_and_specific_context_comes_first():
    r = run(story(Q, '我独处时偏好热闹。', '我和朋友在一起时偏好安静。', '我独处时这次想去安静的地方。'))
    assert [c.state for c in r.cases] == ['single'] * 3
    assert r.links[-1].targets == refs(2) and r.links[-1].reason == 'exception'
    r = run(story(Q, '我独处时不喜欢安静。', '我独处时这次想去热闹的地方。'))
    assert not r.links[-1].targets


def test_compatible_values_and_different_facets():
    r = run(story('我养了一只猫。', '我养了一只狗。', LIKE, '我喜欢热闹。', Q, '我偏好清淡。'))
    assert len(r.cases) == 6 and not any(c.counter for c in r.cases)


def test_withdrawal_closes_the_claim_not_just_one_mention():
    r = run(story(Q, Q, L, '我独处时偏好安静。', DROP))
    assert r.links[-1].reason == 'withdrawn' and r.links[-1].targets == refs(1, 2)
    assert [c.support for c in r.cases] == [refs(3), refs(4)]
    assert not any(c.counter for c in r.cases)
    assert r.links[2].targets == refs(1, 2)


@pytest.mark.parametrize('new,why', [(CHANGE, 'change'), (REPAIR, 'correction')])
def test_explicit_replacement_and_no_resurrection(new, why):
    r = run(story(Q, Q, new, '我收回偏好热闹的说法。', OUT))
    assert r.links[2].reason == why and r.links[2].targets == refs(1, 2)
    assert r.links[3].targets == refs(3)
    assert not r.cases and r.links[-1].reason == 'occasion' and not r.links[-1].targets
    assert r.links[2].signal.horizon == ('since' if why == 'change' else 'unspecified')


@pytest.mark.parametrize('a,b,action', [(Q, L, REPAIR), (L, Q, CHANGE), (Q, LIKE, DROP), (Q, LIKE, '之前你记反了，我不喜欢安静。')])
def test_ambiguous_target_is_suspended_not_resolved_by_recency(a, b, action):
    r = run(story(a, b, action, OUT))
    assert r.links[2].reason == 'ambiguous_target' and set(r.links[2].targets) == set(refs(1, 2))
    assert not r.cases and not r.links[3].targets


@pytest.mark.parametrize('gap,why', [(ev(2, Q, None), 'unknown_episode'), (ev(2, Q, 2, origin='failed'), 'failed_source'),
                                     (ev(2, Q + '后半句看不懂', 2), 'abstained'), (ev(2, '秘密abc', 2), 'sensitive')])
def test_gap_preserves_old_link_but_blocks_old_target(gap, why):
    r = run((ev(1, Q, 1), gap, ev(3, DROP, 3)))
    assert [x.reason for x in r.links] == ['statement', why, 'missing_target']
    assert not r.cases and not r.links[-1].targets


@pytest.mark.parametrize('parent', [Ref(2, 1, 0), Ref(3, 1, 0), Ref(0, 1, 0), Ref(1, 2, 0), Ref(1, 1, 1),
                                    Ref(True, 1, 0), Ref(1, True, 0), Ref(1, 1, False), (1, 1, 0)])
def test_invalid_lineage_fails_before_reading(parent):
    b = (ev(1, Q, 1), ev(2, L, 2, parent))
    assert associate(b, day=2, reader=lambda _: pytest.fail('不应读取')).fault == 'invalid_parent'


@pytest.mark.parametrize('bad', [True, 0, -1, 2**31, '1', 1.0, []])
def test_invalid_episode(bad):
    assert associate((ev(1, Q, bad),), day=1).fault == 'invalid_episode'


@pytest.mark.parametrize('batch', [list(story(Q)), (Source(1, 1, Q),), story(Q) * (MAX_SOURCES+1),
                                    (ev(1, Q, 1), ev(1, Q, 2)), (ev(1, Q, 1), ev(1, Q, 1, version=2)),
                                    (ev(1, Q, 1), ev(1, L, 1)), (ev(2, Q, 1),), (ev(1, Q, 1, role='owner'),),
                                    (ev(1, Q, 1, version=True),), (Evidence(Source(1, 2, Q), 3),)])
def test_whole_batch_rejected(batch):
    r = associate(batch, day=1)
    assert r.fault and not r.links and not r.cases
    assert checkup(batch, r, day=1)['status'] == 'bad'


def test_reader_rejection_failure_and_privacy():
    def fail(_):
        raise RuntimeError('异常正文')
    b = story(Q, L, DROP)
    for reader, why in [(fail, 'reader_error'), (lambda _: None, 'abstained'),
                        (lambda _: {'target': 1, 'confidence': 1}, 'invalid_reading')]:
        r = run(b, reader=lambda t: reader(t) if t == L[:-1] else local_reader(t))
        assert [x.reason for x in r.links] == ['statement', why, 'missing_target']
        health = checkup(b, r, day=3)
        assert not r.cases and health['status'] == 'warn'
        data = json.dumps([health, r.audit()], ensure_ascii=False)
        assert not any(x in data for x in ('安静', 'quiet', '热闹', '异常正文', 'seq', 'episode'))


def test_disabled_and_empty_are_idle():
    assert checkup((), Report(), day=1)['status'] == 'idle'
    b = story(Q)
    assert checkup(b, run(b, reader=None), day=1)['status'] == 'idle'


def test_tampering_with_links_and_support_cannot_pass_checkup():
    b = story(Q, Q, L)
    r = run(b)
    x, *others = r.links
    a, c = r.cases
    for fake in (replace(r, replays=False), replace(r, links=[]), replace(r, links=(None,)),
                 replace(r, cases=(replace(a, counter=()), c)), replace(r, cases=(replace(a, support=refs(1, 1)), c)),
                 replace(r, cases=(replace(a, support=(Ref(1, True, 1), *refs(2))), c)),
                 replace(r, links=(replace(x, episode=True), *others)), replace(r, links=(replace(x, targets=refs(3)), *others)),
                 replace(r, links=(replace(x, signal=replace(x.signal, repair=0)), *others))):
        assert checkup(b, fake, day=3)['status'] == 'bad'


def test_deterministic_bug_cannot_erase_counterevidence(monkeypatch):
    b = story(Q, L)
    r = run(b)
    fake = replace(r, cases=tuple(replace(c, counter=()) for c in r.cases))
    monkeypatch.setattr('yuandai.cognitive_evidence._build', lambda *args: fake)
    assert checkup(b, fake, day=2)['status'] == 'bad'


@pytest.mark.parametrize('last', ['我平时偏好安静。', '我从今天起偏好安静。', '我更喜欢安静。'])
def test_same_experience_cannot_revive_by_changing_time_words(last):
    r = run((ev(1, Q, 1), ev(2, DROP, 2), ev(3, last, 1)))
    assert not r.cases and r.links[-1].reason == 'same_episode'


@pytest.mark.parametrize('first,second', [('我喜欢安静。', LIKE), (LIKE, '我喜欢安静。')])
def test_explicit_habit_in_same_episode_is_not_lost_or_counted_twice(first, second):
    b = (ev(1, first + second + OUT + DROP, 1),)
    r = run(b)
    assert r.links[2].reason == 'exception' and r.links[2].targets == refs(1)
    assert r.links[-1].reason == 'withdrawn' and not r.cases


def test_repeated_echo_cannot_become_support_or_let_disputed_default_stand():
    b = (ev(1, Q, 1), ev(2, NO, 2, role='assistant'), ev(3, NO, 3), ev(4, '我平时不喜欢安静。', 3), ev(5, OUT, 5))
    r = run(b)
    assert r.cases[0].state == 'suspended' and r.cases[0].support == refs(1)
    assert r.cases[0].paused_by == refs(3, 4) and not r.links[-1].targets
    assert all(x.reason.startswith('possible_echo') for x in r.links[2:4])


@pytest.mark.parametrize('echo', [Q, L, DROP])
def test_echo_cannot_resolve_an_existing_dispute(echo):
    b = (*story(Q, L), ev(3, echo, 3, role='assistant'), ev(4, echo, 4), ev(5, OUT, 5))
    r = run(b)
    assert [c.state for c in r.cases] == ['contested', 'contested']
    assert r.cases[0].counter == refs(2) and r.cases[1].counter == refs(1)
    assert not r.links[-1].targets


def test_unresolved_specific_context_cannot_fall_through_to_general():
    neg = '我独处时不喜欢热闹。'
    outing = '我独处时这次想去热闹的地方。'
    b = (*story(Q, '我独处时偏好热闹。'), ev(3, neg, 3, role='assistant'), ev(4, neg, 4))
    r = run((*b, ev(5, outing, 5), ev(6, OUT, 6)))
    assert not r.links[4].targets and r.links[5].targets == refs(1)
    assert [c.state for c in r.cases] == ['single', 'suspended']
    r = run(story(Q, '我独处时偏好安静。', '我独处时平时喜欢安静。', '我独处时收回偏好安静的说法。', outing))
    assert r.links[3].reason == 'ambiguous_target' and not r.links[-1].targets


def test_echo_pause_is_local_to_the_continuous_segment():
    b = (ev(1, Q, 1), ev(2, NO, 2, role='assistant'), ev(3, NO, 3), ev(4, L, None), ev(5, Q, 5), ev(6, OUT, 6))
    r = run(b)
    assert r.cases[0].state == 'single' and r.links[-1].targets == refs(5)


def test_deterministic_bug_cannot_invent_observations(monkeypatch):
    b = story(Q, ACT)
    r = run(b)
    fake = replace(r, cases=(replace(r.cases[0], observations=refs(1)), r.cases[1]))
    monkeypatch.setattr('yuandai.cognitive_evidence._build', lambda *args: fake)
    assert checkup(b, fake, day=2)['status'] == 'bad'


@pytest.mark.parametrize('text', ['我今天偏好热闹。', '我从明天起偏好热闹。', '我最近偏好热闹。'])
def test_temporary_echo_cannot_dispute_default(text):
    r = run((ev(1, Q, 1), ev(2, text, 2, role='assistant'), ev(3, text, 3)))
    assert r.links[-1].reason == 'possible_echo' and r.cases[0].support == refs(1)


def test_new_experience_after_withdrawal_is_not_a_revival():
    r = run(story(Q, DROP, Q))
    assert r.cases[0].support == refs(3) and r.cases[0].state == 'single'


def test_derivation_or_episode_cannot_change_during_replay():
    b = story(Q, L)
    assert associate((*b, replace(b[1], derived_from=Ref(1, 1, 0))), day=2).fault == 'lineage_collision'


def test_demo_reports_expected_warning_before_withdrawal():
    from scripts.m22_preview import demo
    lines, passed = demo()
    assert passed and any('来源 1、5；反证 7' in line for line in lines)

"""M2.3 只预演合成任务：偏好不是本次指令，更不是执行权限。"""
from dataclasses import FrozenInstanceError, replace
from itertools import product
import json

import pytest

from yuandai import cognitive_context as ctx
from yuandai.cognitive_candidates import Ref, Source
from yuandai.cognitive_context import Decision, Situation, checkup, decide
from yuandai.cognitive_evidence import Evidence, associate

Q = '我偏好安静。'
L = '我偏好热闹。'
F = '我和朋友在一起时偏好热闹。'
W = '我工作时偏好安静。'
PAIR = ('quiet', 'lively')
BASE = Situation('setting', PAIR)
COSTLY = replace(BASE, goal='choose', reversible=False)


def story(*texts):
    return tuple(Evidence(Source(i, i, t), i) for i, t in enumerate(texts, 1))


def run(batch, situation=BASE):
    decision = decide(batch, situation, day=10)
    assert decision.action != 'invalid'
    assert checkup(batch, situation, decision, day=10)['status'] != 'bad'
    return decision


def test_missing_target_is_already_blocked_in_matching_context_only():
    batch = story(Q, '我独处时收回偏好安静的说法。')
    alone = run(batch, replace(BASE, company='alone'))
    assert alone.action == 'options' and not alone.value
    assert alone.assessments[0].state == 'ambiguous' and alone.assessments[0].refs == (Ref(2, 1, 1),)
    assert run(batch, replace(BASE, company='friends')).value == 'quiet'


def test_same_evidence_different_tasks_no_learning_from_answer():
    b = story(Q, F)
    before = associate(b, day=10)
    assert run(b, replace(BASE, company='alone')).value == 'quiet'
    assert run(b, replace(BASE, company='friends')).value == 'lively'
    assert run(b).action == 'options'
    question = run(b, COSTLY)
    assert question.action == 'ask' and '朋友' not in question.question
    assert question.question.count('？') == 1 and not question.value
    asked = replace(COSTLY, attention='asked')
    assert run(b, asked).action == 'hold'
    assert run(b, replace(asked, current='lively')) == Decision('current', 'explicit', 'lively')
    assert run(b, replace(BASE, company='alone')).value == 'quiet'
    assert before == associate(b, day=10)
    with pytest.raises(FrozenInstanceError):
        question.value = 'quiet'


@pytest.mark.parametrize('batch', [(), story(Q, Q, Q), story(Q, Q, L), story(F, W), story('我这次想去安静的地方。')])
@pytest.mark.parametrize('attention', ['free', 'busy', 'asked', 'declined'])
def test_current_wins_even_if_history_or_context_is_uncertain(batch, attention):
    d = run(batch, replace(COSTLY, current='lively', attention=attention))
    assert d == Decision('current', 'explicit', 'lively')


@pytest.mark.parametrize('available,current,action,reason', [
    ((), '', 'blocked', 'no_options'), ((), 'quiet', 'blocked', 'no_options'),
    (('quiet',), 'lively', 'blocked', 'request_unavailable'),
    (('lively',), 'lively', 'current', 'explicit'),
    (('quiet',), '', 'options', 'only_option'), (('lively',), '', 'options', 'only_option'),
])
def test_no_preference_question_without_two_feasible_results(available, current, action, reason):
    d = run(story(Q), replace(COSTLY, available=available, current=current))
    assert (d.action, d.reason) == (action, reason) and not d.question and not d.assessments
    assert d.value == (current if action == 'current' else '')


def test_unknown_not_false_and_unrelated_conditions_do_not_multiply_worlds():
    b = story(Q, F, '我写周报时偏好简短的回答。')
    d = run(b)
    assert d.reason == 'context_dependent' and not d.value
    assert {(a.conditions, a.state, a.value) for a in d.assessments} == {
        ((), 'general', 'quiet'), (('friends',), 'specific', 'lively')}
    assert run(b, replace(BASE, company='other')).value == 'quiet'
    assert run(story(F)).action == 'options'
    assert run(story(F), replace(BASE, company='other')).assessments[0].state == 'unknown'


def test_unmentioned_other_remains_possible_no_extrapolation():
    d = run(story('我独处时偏好安静。', '我和朋友在一起时偏好安静。'))
    assert d.action == 'options' and not d.question
    assert {a.value for a in d.assessments} == {'', 'quiet'}


def test_irrelevant_uncertainty_does_not_block_shared_result():
    d = run(story(Q, '我和朋友在一起时偏好安静。', W))
    assert d.action == 'suggest' and d.value == 'quiet' and len(d.assessments) == 4
    assert {a.value for a in d.assessments} == {'quiet'} and not d.question
    assert run(story(Q, '我朋友偏好热闹。', '我今天感到疲惫。')).value == 'quiet'


@pytest.mark.parametrize('texts', [(F, W), (W, F), (W, F, F), (F, '我工作时不喜欢热闹。')])
def test_simultaneous_conditions_neither_order_nor_votes(texts):
    d = run(story(Q, *texts), replace(BASE, company='friends', activity='work'))
    assert d.action == 'options' and not d.value
    assert d.assessments[0].state == 'overlap'
    assert {r.seq for r in d.assessments[0].refs} == set(range(2, len(texts)+2))


@pytest.mark.parametrize('texts,state', [
    ((Q, Q, L), 'contested'), ((L, Q, Q), 'contested'), ((Q, '我不喜欢安静。'), 'contested'),
    (('我平时喜欢安静。',), 'unranked'), (('我不喜欢安静。',), 'unranked'),
    (('我选择了安静的地方。',) * 3, 'indirect'), (('我朋友偏好热闹。',), 'unknown'),
    (('我从明天起偏好热闹。',), 'unknown'), (('我今天喜欢安静。',), 'unknown'),
    (('我这次想去热闹的地方。',), 'unknown'), (('我最近越来越喜欢安静。',), 'unknown'),
    (('我感到疲惫。',), 'unknown'), (('我养了一只猫。',), 'unknown'),
    ((Q, '我收回偏好安静的说法。'), 'unknown'),
])
def test_neither_conflict_nor_non_preference_selects_a_value(texts, state):
    b = story(*texts)
    d = run(b)
    assert d.action == 'options' and not d.value and not d.question
    assert d.assessments[0].state == state
    assert run(b, COSTLY).action == 'ask'


def test_specific_negative_cannot_invert_or_fall_back():
    b = story(Q, '我工作时不喜欢安静。')
    assert run(b, replace(BASE, activity='work')).action == 'options'
    assert run(b, replace(BASE, activity='other')).value == 'quiet'
    assert run(b).action == 'options'


def test_pause_and_ambiguity_are_local_even_if_no_specific_cases_survive():
    work = replace(BASE, activity='work')
    b = story(L, W, '我工作时偏好热闹。', '我工作时偏好热闹。')
    b = (*b[:2], replace(b[2], source=replace(b[2].source, role='assistant')), b[3])
    a = run(b, work).assessments[0]
    assert a.state == 'suspended' and tuple(r.seq for r in a.refs) == (2, 4)
    assert run(b, replace(work, activity='other')).value == 'lively'
    texts = (L, W, '我工作时平时喜欢安静。', '我工作时收回偏好安静的说法。')
    a = run(story(*texts), work).assessments[0]
    assert a.state == 'ambiguous' and a.refs == (Ref(4, 1, 1),) and not a.value
    assert run(story(*texts, W), work).value == 'quiet'
    assert run(story(*texts, '无法解析。', Q), work).value == 'quiet'


@pytest.mark.parametrize('text', ['我工作时收回偏好安静的说法。', '之前你记反了，我工作时偏好热闹。'])
def test_missing_target_does_not_license_fallback(text):
    b = story(Q, text)
    d = run(b, replace(BASE, activity='work'))
    assert d.action == 'options' and d.assessments[0].refs == (Ref(2, 1, 1),)
    assert run(b, replace(BASE, activity='other')).value == 'quiet'
    assert run(story(Q, text, W), replace(BASE, activity='work')).value == 'quiet'


@pytest.mark.parametrize('text', ['我工作时今天不喜欢安静。', '我工作时今天偏好热闹。'])
def test_same_day_objection_only_blocks_in_scope_and_never_becomes_a_default(text):
    work = replace(BASE, activity='work')
    b = story(Q, text)
    d = decide(b, work, day=2)
    assert d.action == 'options' and d.assessments[0].state == 'temporary_conflict'
    assert d.assessments[0].refs == (Ref(1, 1, 1), Ref(2, 1, 1))
    assert checkup(b, work, d, day=2)['status'] == 'warn'
    assert decide(b, BASE, day=2).action == 'options'
    assert decide(b, replace(work, activity='other'), day=2).value == 'quiet'
    assert run(b, work).value == 'quiet'
    assert decide(story(text), work, day=1).value == ''
    assert decide(b, replace(work, current='quiet'), day=2).action == 'current'


def test_gap_and_same_episode_do_not_resurrect_support():
    b = story(Q, Q, L, Q)
    b = (*b[:2], replace(b[2], episode=None), replace(b[3], episode=1))
    assert run(b).assessments[0].state == 'unknown'
    assert run(b[:2]).assessments[0].refs == (Ref(1, 1, 1), Ref(2, 1, 1))


def test_references_keep_clause_version_and_only_live_support():
    b = (Evidence(Source(1, 1, '我选择了热闹的地方。' + L, version=7), 1),)
    assert run(b+b).assessments[0].refs == (Ref(1, 7, 2),)
    d = run(story(Q, '我从今天起偏好热闹。', '我选择了安静的地方。'))
    assert d.value == 'lively' and d.assessments[0].refs == (Ref(2, 1, 1),)


@pytest.mark.parametrize('facet,pair,text,token', [
    ('setting', PAIR, Q, '安静'), ('detail', ('brief', 'detailed'), '我偏好简短的回答。', '简短'),
    ('taste', ('light', 'spicy'), '我偏好清淡。', '清淡'),
])
def test_question_only_asks_for_current_outcome_both_answers_change_result(facet, pair, text, token):
    s = Situation(facet, pair[::-1], goal='choose', impact='high')
    b = story(text, text)
    assert run(b, replace(s, goal='browse')).value == pair[0]
    d = run(b, s)
    assert d.reason == 'confirm_current' and token in d.question and not d.value
    assert {run(b, replace(s, current=v, attention='asked')).value for v in pair} == set(pair)
    assert run((), s).question == d.question


def test_cost_and_interruption_policy_cross_product():
    for goal, impact, reversible, attention, evidence in product(
            ('choose', 'browse'), ('low', 'high'), (True, False), ('free', 'asked', 'busy', 'declined'),
            ((), story(Q), story(Q, L))):
        s = replace(BASE, goal=goal, impact=impact, reversible=reversible, attention=attention)
        d = run(evidence, s)
        costly_choice = goal == 'choose' and (impact == 'high' or not reversible)
        assert bool(d.question) == (costly_choice and attention == 'free')
        if costly_choice:
            assert not d.value and d.action == ('ask' if attention == 'free' else 'hold')
        else:
            assert d.action == ('suggest' if len(evidence) == 1 else 'options')


@pytest.mark.parametrize('kw', [dict(facet='pet'), dict(facet=None), dict(available=['quiet']),
    dict(available=('quiet', 'quiet')), dict(available=('light',)), dict(available=(True,)),
    dict(current='brief'), dict(current=True), dict(company='work'), dict(activity='alone'),
    dict(goal='execute'), dict(impact=1), dict(reversible=1), dict(attention='ask again')])
def test_bad_situation_fails_before_evidence(monkeypatch, kw):
    monkeypatch.setattr(ctx, 'associate', lambda *a, **k: pytest.fail('unexpected read'))
    s = replace(BASE, **kw)
    d = decide((), s, day=1)
    assert d == Decision('invalid', 'invalid_situation') and checkup((), s, d, day=1)['status'] == 'bad'


@pytest.mark.parametrize('batch,day', [(story(Q), True), (story(Q, L), 1), (story(Q)+story(L), 2), ([], 1)])
def test_broken_lineage_not_a_valid_choice(batch, day):
    d = decide(batch, COSTLY, day=day)
    assert d == Decision('invalid', 'invalid_evidence') and checkup(batch, COSTLY, d, day=day)['status'] == 'bad'


def test_health_and_audit_do_not_emit_source_attributes_or_questions():
    b = story(Q, L, F)
    d = run(b, COSTLY)
    health = checkup(b, COSTLY, d, day=10)
    assert health['status'] == 'warn'
    out = json.dumps([d.audit(), health], ensure_ascii=False)
    for token in ('安静', '热闹', '朋友', 'quiet', 'lively', 'friends', 'source', 'seq', d.question):
        assert token not in out
    assert checkup((), BASE, run(()), day=10)['status'] == 'idle'


def test_tamper_and_type_confusion_caught():
    b = story(Q)
    d = run(b)
    a = d.assessments[0]
    for altered in (replace(d, value='lively'), replace(d, question='私人问题'), replace(d, assessments=()),
                    replace(d, assessments=(replace(a, refs=(Ref(True, 1, 1),)),)), None):
        health = checkup(b, BASE, altered, day=10)
        assert health['status'] == 'bad' and '私人问题' not in str(health)


@pytest.mark.parametrize('s,bad', [(COSTLY, Decision('suggest', 'applicable', 'quiet')),
    (replace(COSTLY, attention='declined'), Decision('ask', 'confirm_current', question=ctx.question_for('setting'))),
    (replace(BASE, current='lively'), Decision('current', 'explicit', 'quiet')),
    (BASE, Decision('suggest', 'applicable', 'lively'))])
def test_checkup_can_reject_a_reproducible_policy_bug(monkeypatch, s, bad):
    b = story(Q)
    bad = replace(bad, assessments=run(b, s).assessments)
    monkeypatch.setattr(ctx, '_decide', lambda *_: bad)
    assert checkup(b, s, bad, day=10)['status'] == 'bad'


def test_fixed_preview():
    from scripts.m23_preview import demo
    lines, ok = demo()
    assert ok and len(lines) == 14 and sum('？' in line for line in lines) == 1

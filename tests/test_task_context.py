"""合成多轮反例：断链、送达与选择都只属于一件事。"""
from dataclasses import FrozenInstanceError, replace
from itertools import product
import json

import pytest

from yuandai import task_context as tc
from yuandai.cognitive_candidates import Source
from yuandai.cognitive_context import Situation, decide
from yuandai.cognitive_evidence import Evidence, associate
from yuandai.task_context import Request, Turn, checkup, preview

L, D, BACK = '午饭选餐厅', '晚饭选餐厅', '回到午饭'
BASE = Situation('setting', ('quiet', 'lively'))
P = replace(BASE, goal='choose', impact='high')
T = replace(P, facet='taste', available=('light', 'spicy'))
A = replace(P, facet='detail', available=('brief', 'detailed'))
H = (Evidence(Source(1, 1, '我偏好安静。'), 1),)


def ask(policy=P, start=1):
    return decide((), policy, day=1).question, start, 'assistant'


def batch(*rows):
    def turn(n, text, target=0, role='user', origin='original', day=1):
        return Turn(Source(n, day, text, role=role, origin=origin), target)
    return tuple(turn(n, row) if isinstance(row, str) else turn(n, *row) for n, row in enumerate(rows, 1))


def run(*rows, task=1, policy=P, day=1, history=()):
    turns = batch(*rows)
    args = dict(day=day, request=Request(task, policy) if task else None, history=history)
    s = preview(turns, **args)
    assert checkup(turns, s, **args)['status'] != 'bad'
    return s


@pytest.mark.parametrize('role', ['assistant', 'user'])
def test_failed_turn_expires_task_but_only_missing_user_breaks_preference(role):
    from yuandai import cognitive_candidates as candidates

    turns = batch(L, ('中断', 0, role, 'failed'))
    assert preview(turns, day=1).expired == (1,)
    sources = (H[0].source, turns[1].source, Source(3, 1, '我偏好安静。'))
    history = tuple(Evidence(s, s.seq) for s in sources)
    repeat = candidates.preview(sources, day=1).findings[-1]
    report = associate(history, day=1)
    assert (repeat.relation == 'repeat') == (role == 'assistant')
    assert [r.seq for r in report.cases[0].support] == ([1, 3] if role == 'assistant' else [3])


def test_candidate_contrast_is_not_a_license_to_recommend_general_preference():
    from yuandai import cognitive_candidates as candidates

    sources = (H[0].source, Source(2, 1, '我和朋友在一起时不喜欢热闹。'),
               Source(3, 1, '我和朋友在一起时这次偏好热闹。'))
    history = tuple(Evidence(s, s.seq) for s in sources)
    contrast = candidates.preview(sources, day=1).findings[-1]
    assert contrast.relation == 'exception' and contrast.against[0].seq == 1
    assert associate(history, day=1).links[-1].reason == 'occasion'
    scene = run(L, '和朋友一起', history=history, policy=BASE)
    assert scene.decision.action == 'options' and scene.decision.assessments[0].state == 'unranked'


def test_two_meals_do_not_share_answers_or_question_state():
    rows = L, '和朋友一起', ask(), '安静', D
    new = run(*rows, task=5)
    assert new.situation == P and new.decision.action == 'ask'
    assert run(*rows).fault == 'unresolved_task'
    old = run(*rows, '环境选热闹', BACK)
    assert old.situation == replace(P, current='quiet', company='friends', attention='asked')
    assert old.decision.value == 'quiet'
    assert old.tasks[1].fact('setting') == 'lively'
    with pytest.raises(FrozenInstanceError):
        old.focus.busy = True


@pytest.mark.parametrize('end', ['取消这件事', '这件事结束了'])
def test_closed_no_fallthrough_or_reuse(end):
    rows = L, D, ask(start=2), '安静', end
    assert not run(*rows).active
    assert run(*rows, '回到晚饭', task=2).decision is None
    fresh = run(*rows, D, ('热闹', 3), task=6)
    assert fresh.situation == P and fresh.decision.action == 'ask'
    assert run(*rows, BACK).active == 1


def test_pause_resume_and_ambiguous_target_never_picks_recent():
    rows = L, '我一个人', '先暂停这件事'
    assert not run(*rows).focus
    assert run(*rows, '继续之前那个').situation.company == 'alone'
    rows += (D, '另外，聊工作', '继续之前那个')
    s = run(*rows, '这次选热闹', task=5)
    assert s.ambiguous and s.clarification and not s.decision
    assert not any(t.fact('setting') for t in s.tasks)
    assert run(*rows, BACK).situation.company == 'alone'
    assert not run(L, L, BACK).decision


@pytest.mark.parametrize('rows,day', [((L, ask()), 2), ((L, ask(), ('断链', 0, 'system', 'failed')), 1),
                                      ((L, ask(), (BACK, 0, 'user', 'original', 2)), 2)])
def test_expire_active_and_questions(rows, day):
    s = run(*rows, day=day)
    assert s.expired == (1,) and s.tasks == () and not s.decision


def test_expire_suspended_too():
    s = run(L, D, (L, 0, 'user', 'original', 2), task=3, day=2)
    assert s.expired == (1, 2) and s.active == 3 and len(s.tasks) == 1


@pytest.mark.parametrize('policy,word,value', [(P, '热闹', 'lively'), (T, '辛辣', 'spicy'), (A, '详细', 'detailed')])
def test_proposed_delivered_answered_then_replay(policy, word, value):
    assert run(L, policy=policy).decision.action == 'ask'
    assert run(L, word, policy=policy).decision.action == 'ask'
    rows = L, ask(policy)
    assert run(*rows, policy=policy).decision.action == 'hold'
    assert run(*rows, D, BACK, policy=policy).decision.action == 'hold'
    s = run(*rows, word, (policy == P and '安静' or '简短', 2), policy=policy)
    assert s.decision.value == value and not s.focus.questions[0].pending
    assert s.changes[-1].reason == 'unbound_reply'


@pytest.mark.parametrize('reply', [('安静', 2), ('这次选安静', 2), ('不想回答', 2)])
def test_wrong_task_even_with_explicit_reference(reply):
    rows = L, ask(), D, ask(start=3), reply
    s = run(*rows, task=3)
    assert s.decision.reason == 'asked' and all(t.questions[0].pending for t in s.tasks)
    assert run(*rows, BACK, ('安静', 2)).decision.value == 'quiet'


@pytest.mark.parametrize('text', ['可能选安静', '可能选热闹'])
def test_referenced_uncertainty_keeps_question_open_without_reviving_history(text):
    rows = L, ask(), (text, 2)
    costly = run(*rows)
    assert costly.decision.action == 'hold' and not costly.situation.current
    assert costly.focus.questions[0].pending and costly.focus.slot('setting').kind == 'candidate'
    browse = run(*rows, policy=BASE, history=H)
    assert browse.decision.action == 'options' and not browse.decision.value
    assert browse.decision == run(L, ask(), text, policy=BASE, history=H).decision
    confirmed = run(*rows, ('热闹', 2))
    assert confirmed.decision.value == 'lively' and not confirmed.focus.questions[0].pending


def test_unrelated_tasks_do_not_silence_clarification():
    for attention in ('不想回答', '我现在忙'):
        rows = L, ask(), attention
        assert not run(*rows, '改成辛辣').clarification
        assert run(*rows, D, '改成辛辣', task=4).clarification


@pytest.mark.parametrize('text', ['清淡', '第二个', '朋友说我要安静', '这次选安静，朋友说要热闹', '我偏好安静', '可能选辛辣'])
def test_targeted_weak_wrong_or_partial_reply(text):
    s = run(L, ask(), (text, 2))
    assert s.decision.action == 'hold' and s.focus.slots == ()


def test_multiple_pending_or_nonadjacent_requires_reference():
    rows = L, ask(), ask(T), '清淡'
    assert run(*rows, policy=T).decision.action == 'hold'
    assert run(*rows, ('清淡', 3), policy=T).decision.value == 'light'
    assert run(*rows, ('热闹', 2)).decision.value == 'lively'
    assert run(L, ask(), '我一个人', '热闹').decision.action == 'hold'
    assert run(L, ask(T), '安静').situation == P


@pytest.mark.parametrize('q', [ask(start=0), ('随便问问', 1, 'assistant'), (*ask(), 'external'), (*ask(), 'summary')])
def test_unbound_questions_cannot_create_attention(q):
    assert run(L, q, '安静').situation == P


@pytest.mark.parametrize('role,origin', [('user', 'reported'), ('user', 'external'), ('user', 'summary'),
                                         ('assistant', 'original'), ('system', 'original'), ('tool', 'original')])
def test_indirect_source_cannot_answer_or_change_state(role, origin):
    s = run(L, ask(), ('安静', 2, role, origin), ('我一个人', 0, role, origin), (D, 0, role, origin))
    assert s.situation == replace(P, attention='asked') and len(s.tasks) == 1


def test_busy_decline_and_resumption_do_not_spend_another_question():
    assert run(L, '我现在忙', ask(), '我现在有空').decision.action == 'ask'
    rows = L, ask(), '不想回答', '我现在忙'
    assert run(*rows).decision.reason == 'busy'
    assert run(*rows, '我现在有空', ask(), ('热闹', 2)).decision.reason == 'declined'
    assert run(*rows, '我现在有空', policy=T).decision.action == 'ask'
    assert run(*rows, D, task=5).decision.action == 'ask'


def test_busy_after_ambiguous_turn_does_not_invite_more_questions():
    assert not run(L, D, '另外，聊工作', '继续之前那个', '我现在忙', task=4).clarification


def test_decline_cannot_turn_into_recommendation_by_switching_to_browse():
    s = run(L, ask(), '不想回答', policy=BASE, history=H)
    assert s.decision.action == 'options'


@pytest.mark.parametrize('text', ['改成辛辣', '撤回口味选择', '不对，口味选辛辣'])
def test_missing_correction_target_cannot_create_or_replace_a_choice(text):
    s = run(L, '口味选清淡', D, text, task=3, policy=T)
    assert not s.focus.slot('taste') and not s.decision
    assert s.tasks[0].fact('taste') == 'light'


def test_update_and_withdraw_are_local_and_do_not_revive_old_choice():
    rows = L, '环境选安静，口味选清淡，和朋友一起，正在工作', '不对，改成辛辣'
    s = run(*rows, policy=T)
    assert s.decision.value == 'spicy' and s.changes[-1].replaced == (tc.Slot('taste', 'light', 'stated', 2),)
    assert run(*rows, policy=replace(T, available=('light',))).decision.action == 'blocked'
    s = run(*rows, '撤回口味选择', policy=T)
    assert not s.situation.current and s.focus.slot('taste').kind == 'withdrawn'
    assert s.focus.fact('setting') == 'quiet' and (s.situation.company, s.situation.activity) == ('friends', 'work')
    assert s.decision.action == 'ask'


@pytest.mark.parametrize('text,kind', [('可能选热闹', 'candidate'), ('撤回环境选择', 'withdrawn')])
def test_history_cannot_revive_current(text, kind):
    before = associate(H, day=1)
    s = run(L, '环境选安静', text, policy=BASE, history=H)
    assert s.focus.slot('setting').kind == kind and s.decision.action == 'options' and not s.decision.value
    assert s.decision.assessments == decide(H, BASE, day=1).assessments
    assert run(L, policy=BASE, history=H).decision.value == 'quiet'
    assert associate(H, day=1) == before


def test_weak_hints_unknown_conditions_and_topic_are_not_facts():
    assert run(L, '朋友来接我').focus.slot('company').kind == 'inferred'
    assert run(L, '我一个人', '朋友来接我').situation.company == 'alone'
    assert run(L, '我一个人', '可能和朋友一起').situation.company == 'unknown'
    assert run(L, '和朋友一起，正在写周报', '同行还没定，活动还没定').situation == P
    assert run('另外，我工作时还是想安静一点').situation == P
    assert run('另外一个问题，写周报').situation.activity == 'unknown'


@pytest.mark.parametrize('text', ['我一个人，和朋友一起', '朋友说这次选安静', '我一个人，未知部分', '刚才那个', '另外，去散步'])
def test_no_partial_parse_or_guess(text):
    s = run(L, text)
    assert s.ambiguous and not s.focus.slots and s.decision is None


def test_replay_collisions_and_reordering_fail_closed():
    rows = batch(L, ask(), '安静')
    assert preview(rows + rows, day=1) == preview(rows, day=1)
    assert preview(rows + (replace(rows[-1], reply_to=2),), day=1).fault == 'reply_collision'
    assert preview(rows + batch(D), day=1).fault == 'source_collision'
    assert preview(rows[1:], day=1).fault == 'unordered'


@pytest.mark.parametrize('rows', [[], (None,), (Turn(None),), (Turn(Source(True, 1, L)),), batch(''), batch(' '),
                                  batch('x'*241), batch('a\nb'), batch((L, False)), batch((L, 1)), batch((L, -1)),
                                  batch((L, 0, 'hacker')), batch((L, 0, 'user', 'original', 2)), batch(L)*129])
def test_invalid_batch(rows):
    s = preview(rows, day=1)
    assert s.fault and not s.tasks and checkup(rows, s, day=1)['status'] == 'bad'


@pytest.mark.parametrize('req', [0, Request(False, P), Request(True, P), Request(-1, P), Request(1, None),
                                 *(Request(1, replace(P, **kw)) for kw in [dict(current='quiet'), dict(available=[]),
                                    dict(activity='work'), dict(company='alone'), dict(attention='asked'), dict(reversible=1)])])
def test_cannot_prefill_caller_context(req):
    s = preview(batch(L), day=1, request=req)
    assert s.fault in ('invalid_request', 'prefilled_context') and not s.decision


def test_health_privacy_and_invalid_history():
    rows = batch(L, ask(), '安静', '陌生材料abc123')
    s = preview(rows, day=1)
    health = checkup(rows, s, day=1)
    assert health['status'] == 'warn'
    result = json.dumps([s.audit(), health], ensure_ascii=False)
    for token in (L, '安静', 'quiet', 'lunch', 'abc123', 'reply_to', 'setting', '？'):
        assert token not in result
    assert checkup((), preview((), day=1), day=1)['status'] == 'idle'
    assert preview(batch(L), day=1, request=Request(1, P), history=(None,)).fault == 'invalid_history'


def test_tampered_results_or_broken_projection_cannot_pass(monkeypatch):
    rows, args = batch(L, ask(), '安静'), dict(day=1, request=Request(1, P))
    s = preview(rows, **args)
    assert checkup(rows, s, **args)['status'] == 'ok'
    for bad in [None, replace(s, active=True), replace(s, changes=()), replace(s, decision=None),
                replace(s, situation=P), replace(s, tasks=(replace(s.focus, questions=()),))]:
        assert checkup(rows, bad, **args)['status'] == 'bad'
    forged = replace(s, tasks=(replace(s.focus, slots=(tc.Slot('setting', 'lively', 'stated', 3),)),))
    monkeypatch.setattr(tc, 'preview', lambda *a, **kw: forged)
    assert checkup(rows, forged, **args)['status'] == 'bad'


def test_counterfactual_task_facet_and_delivery_matrix():
    policies = (P, T, A)
    words = ('安静', '清淡', '详细')
    for asked, answered, query, switched, targeted, delivered in product(range(3), range(3), range(3), (0, 1), (0, 1), (0, 1)):
        rows = [L, ask(policies[asked], delivered)]
        if switched:
            rows.append(D)
        rows.append((words[answered], 2 if targeted else 0))
        s = run(*rows, task=3 if switched else 1, policy=policies[query])
        bound = delivered and not switched and query == asked
        expected = ('current' if answered == asked else 'hold') if bound else 'ask'
        assert s.decision.action == expected, rows


def test_demo_is_fixed():
    from scripts.m24_preview import demo
    lines, passed = demo()
    assert passed and len(lines) == 16 and demo() == (lines, passed)

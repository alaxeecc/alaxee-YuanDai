"""0021：不只核对末句标签，还要检查哪些原话真正取得了处置或建议资格。"""
from dataclasses import replace
from itertools import permutations

import pytest

from scripts.lifecycle_cases import CONTROL, F, FOOD, L, OPEN, P, Q, W
from scripts.memory_comparison import deliver
from scripts.semantic_cases import PROBES, VAGUE
from scripts.semantic_comparison import demo, probes
from scripts.semantic_proposals import FIRST, SECOND
from yuandai import cognitive_lifecycle as life
from yuandai.cognitive_candidates import Ref
from yuandai.cognitive_context import Situation
from yuandai.cognitive_evidence import Evidence
from yuandai.semantic_links import checkup, preview
from yuandai.semantic_reading import Proposal


BASE = Situation('setting', ('quiet', 'lively'), company='alone')
TASTE = Situation('taste', ('light', 'spicy'))
PAUSE, REMOVE, RESTORE, UNSURE, PARTY = (s.lines[-1] for s in OPEN[:5])
CURRENT = PROBES[4].utterance


def history(*lines, episodes=()):
    rows = tuple(range(1, len(lines)+1))
    return tuple(Evidence(s, n) for s, n in zip(deliver(lines, rows, None), episodes or rows, strict=True))


def run(batch, scene=BASE, proposals=FIRST, day=1):
    result = preview(batch, scene, proposals, day=day)
    assert not result.replay.fault
    assert checkup(batch, scene, proposals, result, day=day)['status'] != 'bad'
    return result


@pytest.mark.parametrize('proposals', [FIRST, SECOND])
def test_control_unchanged_and_open_dispositions(proposals):
    for s in CONTROL:
        batch = history(*s.lines, episodes=s.episodes)
        scene = replace(BASE, company=s.company)
        result = run(batch, scene, proposals)
        assert result.replay == life.preview(batch, scene, day=1) and not result.reviews
    for story in OPEN:
        batch = history(*story.lines)
        result = run(batch, proposals=proposals)
        event = result.replay.events[-1]
        if story.lines[-1] == PARTY:
            assert event.kind == 'unread' and not result.replay.decision.value
            continue
        assert (event.kind, tuple(r.seq for r in event.targets)) == (story.event, story.targets)
        assert result.replay.decision.value == story.value
        if story.value:
            assert tuple(r.seq for r in result.replay.decision.assessments[0].refs) == story.refs


def test_frozen_inputs_and_each_probe_not_just_totals():
    assert len(demo()) == 6 and len(set(FIRST) - set(SECOND)) == 3
    for proposals in (FIRST, SECOND):
        counts = probes(proposals)
        assert counts['refused'] == counts['uncertain'] == 6
        assert counts['explicit'] == 9 and counts['wrong'] == 0
        for i, probe in enumerate(PROBES, 1):
            result = run(history(*probe.history, probe.utterance), proposals=proposals)
            if probe.intent == 'uncertain' or i == 12 or (i == 9 and proposals is SECOND):
                assert result.replay.events[-1].kind == 'unread'
                assert not result.replay.decision.value
                continue
            review = result.reviews[-1]
            assert review.intent == probe.intent and tuple(r.seq for r in review.targets) == probe.targets


def test_reference_resolution_ignores_frequency_task_and_active_status():
    for lines in set(permutations((Q, FOOD, Q))):
        for scene in (BASE, TASTE):
            result = run(history(*lines, VAGUE), scene)
            assert result.reviews[-1].reason == 'ambiguous'
            assert not result.replay.decision.value
    for lines in [(Q, W, FOOD), (Q, P, FOOD), (L, F), (Q, '我喜欢安静。'), (Q, '我不喜欢热闹。')]:
        assert run(history(*lines, VAGUE)).reviews[-1].reason == 'ambiguous'
    for line in (L, F, FOOD, '我工作时偏好简短的回答。'):
        result = run(history(line, line, VAGUE))
        assert result.reviews[-1].targets == (Ref(1, 1, 1), Ref(2, 1, 1))
        assert not result.replay.cases


def test_unspecified_scope_cannot_select_a_general_or_conditional_item():
    friends = ('我和朋友在一起时偏好安静。', '我和朋友在一起时暂不确定是否偏好安静。')
    for proposals in (FIRST, SECOND):
        result = run(history(Q, P, *friends, RESTORE), proposals=proposals)
        assert result.reviews[-1].reason == 'ambiguous' and not result.replay.decision.value
        assert result.replay.events[:-1] == run(history(Q, P, *friends), proposals=proposals).replay.events
        assert result.replay.events[-1].kind == 'unread' and not result.replay.events[-1].targets
        assert run(history(*friends, RESTORE), proposals=proposals).reviews[-1].reason == 'scope_mismatch'
    # 未想好以后喜欢哪种，不能由这一顿的安静包间排除热闹场所。
    result = run(history(Q, P, F, PROBES[8].utterance), replace(BASE, company='friends'))
    assert result.reviews[-1].reason == 'ambiguous' and not result.replay.decision.value


@pytest.mark.parametrize('line', ['我最近偏好清淡。', '我从明天起偏好热闹。', '我今天偏好安静。', '我这次偏好安静。'])
def test_temporary_claims_compete_but_cannot_authorize_withdrawal(line):
    result = run(history(Q, line, VAGUE))
    assert result.reviews[-1].reason == 'ambiguous' and not result.reviews[-1].targets
    # 断链会清空本轮可用项，但不能把未读事件记成撤回或改写历史。
    assert result.replay.events[:-1] == run(history(Q, line)).replay.events
    event = result.replay.events[-1]
    assert event.kind == 'unread' and not event.targets and not result.replay.decision.value
    assert run(history(line, VAGUE)).reviews[-1].reason == 'scope_mismatch'


def test_continuous_changes_new_evidence_not_revival():
    batch = history(Q, Q, PAUSE, RESTORE, REMOVE, RESTORE)
    result = run(batch)
    assert [r.intent for r in result.reviews] == ['pause', 'reaffirm', 'withdraw', 'reaffirm']
    assert [tuple(t.seq for t in r.targets) for r in result.reviews] == [(1, 2), (3,), (1, 2, 4), (5,)]
    assert result.replay.cases[0].support == result.replay.decision.assessments[0].refs == (Ref(6, 1, 1),)
    for n in range(1, len(batch)):
        assert run(batch[:n]).replay.events == result.replay.events[:n]
    assert batch[-1].source.text == RESTORE


def test_clauses_versions_retransmission_and_counted_evidence():
    batch = history(FOOD + Q, PAUSE)
    a = replace(batch[0], source=replace(batch[0].source, version=4))
    result = run((a, a, batch[1]))
    assert result.reviews[0].targets == (Ref(1, 4, 2),)
    assert len(result.replay.events) == 3
    for n in (1, 3):
        assert run(history(*([FOOD]*n), PROBES[6].utterance)).reviews[0].reason == 'count_mismatch'
    b = history(FOOD, FOOD, PROBES[6].utterance, episodes=(1, 1, 2))
    assert run(b).reviews[0].reason == 'count_mismatch'


def test_current_only_cannot_authorize_or_rewrite():
    batch = history(FOOD, CURRENT)
    result = run(batch, TASTE)
    assert result.replay.cases == run(batch[:1], TASTE).replay.cases
    assert result.reviews[0].intent == 'current' and not result.reviews[0].targets
    assert result.replay.events[-1].kind == 'exception'
    assert result.replay.events[-1].link.signal.horizon == 'once'
    # 未绑定这顿的历史查询不继承点菜要求，哪怕查询在同一天。
    assert result.replay.decision.value == run(batch, TASTE, day=2).replay.decision.value == 'light'
    assert result.replay.decision.assessments[0].refs == (Ref(1, 1, 1),)
    assert not run(history(FOOD, '我今天偏好辛辣。'), TASTE).replay.decision.value
    assert run(batch, replace(TASTE, current='spicy')).replay.decision.action == 'current'
    assert run(batch, replace(TASTE, current='spicy', available=('light',))).replay.decision.action == 'blocked'
    pending = PROBES[8].utterance
    assert run(history(Q, pending)).reviews[-1].reason == 'unverified_uncertainty'
    assert run(history(Q, P, pending)).replay.cases[0].state == 'suspended'
    assert run(history(Q, P, pending), proposals=SECOND).reviews[-1].reason == 'mismatch'


def test_cost_and_attention_still_bind_restored_support():
    batch = history(Q, W, RESTORE)
    costly = replace(BASE, goal='choose', impact='high')
    assert run(batch, costly).replay.decision.action == 'ask'
    assert run(batch, replace(costly, attention='declined')).replay.decision.action == 'hold'
    assert run(batch, replace(BASE, available=())).replay.decision.action == 'blocked'


def test_prompt_is_never_new_support():
    batch = history(Q, 'A:你是不是偏好热闹？', L)
    assert life.preview(batch, BASE, day=1).events[-1].kind == 'contested'
    result = run(batch)
    event = result.replay.events[-1]
    assert event.prompts == (Ref(2, 1, 0),) and event.link.reason == 'possible_echo_conflict'
    assert len(result.replay.cases) == 1 and result.replay.cases[0].state == 'suspended'
    for prompt in ['你是不是偏好安静？', RESTORE, Q, '换个说法？']:
        result = run(history(Q, P, 'A:' + prompt, RESTORE))
        assert result.reviews[-1].reason == 'prompt' and not result.replay.decision.value


@pytest.mark.parametrize('lines,reason', [((W, RESTORE), 'no_preference'), ((Q, RESTORE), 'not_pending'),
    ((Q, W, VAGUE), 'inactive'), ((Q, UNSURE, Q, REMOVE), 'gap'), ((Q, PAUSE + Q), 'multiple'),
    ((Q, UNSURE), 'abstained'), ((Q, '我并不这么认为。'), 'missing'), ((Q, PARTY), 'unsupported')])
def test_declines_are_not_dispositions(lines, reason):
    result = run(history(*lines))
    assert result.reviews[-1].reason == reason and not result.reviews[-1].targets
    assert result.replay.events[-1].kind == 'unread' and not result.replay.decision.value


@pytest.mark.parametrize('prompt', ['你是不是偏好安静？', '你是不是更喜欢安静？', RESTORE])
def test_derived_prompt_cannot_restore_a_withdrawn_preference(prompt):
    a, b, c, d = history(Q, REMOVE, 'A:' + prompt, Q)
    for row in (c, replace(c, derived_from=Ref(1, 1, 0))):
        result = run((a, b, row, d))
        event = result.replay.events[-1]
        assert event.kind == 'possible_echo' and event.prompts == (Ref(3, 1, 0),)
        assert not result.replay.cases and not result.replay.decision.value
        assert row.source.text == prompt


def test_current_must_be_new_and_cannot_cross_a_gap():
    a, b, c = history(FOOD, CURRENT, CURRENT, episodes=(1, 2, 2))
    repeated = replace(c, source=replace(c.source, day=2))
    result = run((a, b, repeated), TASTE, day=2)
    assert result.reviews[-1].reason == 'old_episode' and result.replay.events[-1].kind == 'unread'
    assert result.replay.events[:-1] == run((a, b), TASTE).replay.events
    assert not result.replay.events[-1].targets and not result.replay.decision.value
    assert run(history(FOOD, UNSURE, CURRENT), TASTE).reviews[-1].reason == 'gap'
    assert run(history(Q, '我可能偏好热闹。', VAGUE)).reviews[-1].reason == 'uncertain_history'


def test_old_episode_missing_material_and_lineage():
    for n in (1, 2):
        result = run(history(Q, W, RESTORE, episodes=(1, 2, n)))
        assert result.reviews[-1].reason == 'old_episode' and not result.replay.decision.value
    a, b, c = history(Q, P, RESTORE)
    assert preview((a, c), BASE, FIRST, day=1).replay.fault == 'unordered'
    assert preview((a, b, replace(c, derived_from=Ref(1, 9, 0))), BASE, FIRST, day=1).replay.fault == 'invalid_parent'
    for changed in [replace(c, episode=None), replace(c, derived_from=Ref(1, 1, 0)),
                    replace(c, source=replace(c.source, origin='summary')),
                    replace(c, source=replace(c.source, role='assistant'))]:
        result = run((a, b, changed))
        assert not result.reviews and not result.replay.decision.value
    result = run(history(Q, PAUSE, '开玩笑的。'))
    assert result.replay.events[1].link.reason == 'indirect'
    assert not any(r.source.seq == 2 for r in result.reviews)


def test_proposal_integrity_and_replay_tamper():
    batch = history(Q, PAUSE)
    p = FIRST[0]
    for proposal in [replace(p, cue='安静'), replace(p, intent='withdraw'), replace(p, value='lively'),
                     replace(p, condition='friends'), replace(p, quote=REMOVE), replace(p, cue='')]:
        result = run(batch, proposals=(proposal,))
        assert not result.reviews[0].intent and not result.replay.decision.value
    for proposals in [(p, p), (replace(p, cue=True),), ({'intent': 'withdraw', 'target': 1},), [p]]:
        result = preview(batch, BASE, proposals, day=1)
        assert result.replay.fault and checkup(batch, BASE, proposals, result, day=1)['status'] == 'bad'
    result = run(batch)
    for changed in [replace(result, reviews=()), replace(result, replay=run(batch[:1]).replay),
                    replace(result, reviews=(replace(result.reviews[0], targets=(Ref(True, 1, 1),)),))]:
        assert checkup(batch, BASE, FIRST, changed, day=1)['status'] == 'bad'
    assert checkup(batch, BASE, (), result, day=1)['status'] == 'bad'
    health = str(checkup(batch, BASE, FIRST, result, day=1))
    assert '安静' not in health and 'quiet' not in health


def test_composed_unseen_phrasing_and_negation():
    p = Proposal('和朋友在一起时选热闹的地方这事，等我再试几家再说。', 'pause', '等我再试几家再说', 'friends', 'lively')
    batch = history(Q, F, p.quote)
    assert run(batch, proposals=(p,)).replay.decision.value == 'quiet'
    assert not run(batch, replace(BASE, company='friends'), (p,)).replay.decision.value
    for line in ['如果' + p.quote, '我朋友说' + p.quote, p.quote.replace('等我', '不要等我'),
                 p.quote.replace('和朋友在一起时', '工作时'), p.quote + '不算。']:
        result = run(history(Q, F, line), proposals=(replace(p, quote=line),))
        assert result.replay.events[-1].kind == 'unread' and not result.replay.decision.value

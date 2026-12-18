"""0020：冻结原末行标签；另外按原行逐项断开依赖，不从重编号残包猜测覆盖。"""
from dataclasses import replace
from itertools import product

import pytest

from scripts import integrity_comparison as comparison
from scripts import lifecycle_comparison as baseline
from scripts.lifecycle_cases import CONTROL, F, FOOD, L, OPEN, P, PF, Q, W, WF
from yuandai.cognitive_candidates import Ref, Source
from yuandai.cognitive_context import Situation
from yuandai.cognitive_evidence import Evidence
from yuandai.cognitive_lifecycle import preview
from yuandai.evidence_integrity import checkup, retrieve

BASE = Situation('setting', ('quiet', 'lively'), company='alone')


def history(*lines, episodes=()):
    return tuple(Evidence(Source(i, 1, text.removeprefix('A:'), role='assistant' if text.startswith('A:') else 'user'),
                          episodes[i-1] if episodes else i) for i, text in enumerate(lines, 1))


def run(batch, scene=BASE, *, day=2, budget=4, unavailable=()):
    args = dict(day=day, budget=budget, unavailable=unavailable)
    result = retrieve(batch, scene, **args)
    health = checkup(batch, scene, result, **args)
    assert not result.fault and health['status'] != 'bad'
    if result.refused:
        assert health['status'] == 'warn' and not result.events
        assert result.decision == preview((), scene, day=day).decision
    else:
        full = preview(batch, scene, day=day)
        rows = {r.seq for r in result.required}
        assert len(rows) == len(result.required) <= budget
        assert result.events == tuple(e for e in full.events if e.link.source.seq in rows)
        assert result.decision == full.decision
        # 独立倒查：投递后紧邻的引导行不能跨过原批中被删掉的本人原话。
        for n in rows:
            e = batch[n-1]
            if e.source.direct and not e.derived_from:
                previous = n
                for i in sorted((i for i in rows if i < n), reverse=True):
                    if batch[i-1].source.direct and not batch[i-1].derived_from:
                        break
                    assert i == previous - 1
                    previous = i
    return result


@pytest.mark.parametrize('story', CONTROL + OPEN, ids=lambda s: s.key)
def test_remove_each_required_source(story):
    b = history(*story.lines, episodes=story.episodes)
    scene = replace(BASE, company=story.company)
    for end in range(1, len(b) + 1):
        prefix = b[:end]
        result = run(prefix, scene)
        assert not result.refused
        for ref in result.required:
            held = run(prefix, scene, unavailable=(ref,))
            assert held.refused == 'missing' and held.missing == (ref,)
            assert not held.decision.value and not any(a.refs for a in held.decision.assessments)


@pytest.mark.parametrize('stop', [P, W])
def test_same_text_distinct_experiences_and_budgets(stop):
    for last, kind, value in [(1, 'repeated', ''), (2, 'dependent', ''), (3, 'restored', 'quiet')]:
        b = history(Q, stop, Q, episodes=(1, 2, last))
        assert run(b, budget=2).refused == 'budget'
        full = run(b, budget=3)
        assert full.events[-1].kind == kind and full.decision.value == value
    # 丢掉的第一行甚至可能不是当前维度的陈述。
    b = history(FOOD, Q, stop, Q, episodes=(4, 2, 3, 4))
    assert run(b, budget=3).refused == 'budget'
    assert run(b).events[-1].kind == 'dependent'


@pytest.mark.parametrize('stop', [PF, WF])
def test_missing_local_evidence_does_not_poison_other_decisions(stop):
    b = history(Q, FOOD, F, stop)
    unavailable = (Ref(4, 1, 0),)
    r = run(b, budget=1, unavailable=unavailable)
    assert r.required == (Ref(1, 1, 0),) and r.decision.value == 'quiet'
    for company in ('friends', 'unknown'):
        assert run(b, replace(BASE, company=company), unavailable=unavailable).refused == 'missing'
    taste = Situation('taste', ('light', 'spicy'))
    assert run(b, taste, budget=1, unavailable=unavailable).decision.value == 'light'


def test_activity_and_temporary_objection():
    b = history('我偏好简短的回答。', '我写周报时偏好详细的回答。', '我今天不喜欢详细的回答。')
    scene = Situation('detail', ('brief', 'detailed'), activity='weekly')
    assert run(b, scene).decision.value == 'detailed'
    assert not run(b, scene, day=1).decision.value
    assert run(b, replace(scene, activity='unknown'), budget=2).refused == 'budget'
    assert run(b, replace(scene, activity='work'), budget=2).decision.value == 'brief'


def test_cross_day_multiclause_version_and_lineage():
    # 同行的口味分句若有前件，整组需要四行，不能只保留后半句。
    coupled = history(FOOD, FOOD + Q, FOOD, P, Q)
    assert run(coupled, budget=3).refused == 'budget'
    assert run(coupled).events[1].targets == (Ref(1, 1, 1),)
    b = history(F, FOOD + Q, FOOD, P, Q)
    b = (b[0], replace(b[1], source=replace(b[1].source, version=7)), *b[2:4],
         replace(b[4], source=replace(b[4].source, day=2, version=3)))
    result = run(b, budget=3)
    assert result.events[-2].targets == (Ref(2, 7, 2),)
    assert result.events[-1].targets == (Ref(4, 1, 1),)
    assert result.decision.assessments[0].refs == (Ref(2, 7, 2), Ref(5, 3, 1))
    b = history(F, FOOD, 'A:' + FOOD, 'A:' + Q, Q)
    b = (*b[:2], replace(b[2], derived_from=Ref(2, 1, 0)), replace(b[3], derived_from=Ref(3, 1, 0)), b[4])
    result = run(b)
    assert result.required == tuple(Ref(n, 1, 0) for n in (2, 3, 4, 5))
    assert result.events[-1].prompts == (Ref(4, 1, 0),)
    assert result.events[-1].kind == 'possible_echo' and not result.decision.value
    assert run(b, unavailable=(Ref(2, 1, 0),)).refused == 'missing'


@pytest.mark.parametrize('lines,episodes', [
    (('A:' + FOOD, FOOD, FOOD + Q), (1, 1, 1)),  # 继承的回声被伪装成直接回声
    (('A:你是不是偏好安静？', FOOD, Q), (1, 2, 1)),  # 读者未识别的引导问句
    (('A:' + FOOD, FOOD, 'A:' + L, Q), (1, 2, 3, 1)),  # 两段引导不能拼成一段
])
def test_prompt_context_drift_even_when_decision_is_unchanged(lines, episodes):
    b = history(*lines, episodes=episodes)
    assert preview(b, BASE, day=2).decision.value == 'quiet'
    for unavailable in ((), (Ref(2, 1, 0),)):
        held = run(b, budget=len(b)-1, unavailable=unavailable)
        assert held.refused == 'drift' and not held.decision.value


def test_adjacent_after_compression_is_not_adjacent_at_source():
    # 跨经历线索保留了助手，但剪掉口味行后原本独立的陈述看起来像回声。
    b = history('A:' + Q, FOOD, Q, episodes=(1, 2, 1))
    result = run(b)
    assert result.refused == 'drift' and not result.decision.value
    assert preview(b, BASE, day=2).decision.value == 'quiet'
    # 下一句玩笑撤销不能被当成无关噪声。
    b = history(Q, 'A:' + FOOD, '开玩笑的。')
    assert not run(b).decision.value and run(b).events[0].kind == 'unread'
    assert run(b, unavailable=(Ref(3, 1, 0),)).refused == 'missing'


@pytest.mark.parametrize('override,action', [
    ({}, 'options'), ({'current': 'lively'}, 'current'), ({'available': ()}, 'blocked'),
    ({'available': ('quiet',), 'current': 'lively'}, 'blocked'), ({'available': ('quiet',)}, 'options'),
    ({'goal': 'choose', 'impact': 'high'}, 'ask'),
    ({'goal': 'choose', 'reversible': False, 'attention': 'busy'}, 'hold'),
])
def test_no_history_does_not_mean_ignore_current_constraints(override, action):
    result = run(history(Q), replace(BASE, **override), budget=0)
    assert result.refused == 'budget' and result.decision.action == action
    assert not any(view.refs for view in result.decision.assessments)


def test_invalid_inputs_never_produce_advice():
    b = history(Q)
    for batch, scene, budget, missing in [
        (b, BASE, True, ()), (b, BASE, -1, ()), (b, BASE, 129, ()), (b, None, 4, ()),
        (b, BASE, 4, (Ref(1, True, 0),)), (b, BASE, 4, (Ref(1, 1, 1),)),
        (b, BASE, 4, (Ref(1, 2, 0),)), (b, BASE, 4, (Ref(1, 1, 0),)*2),
        (history(Q, L)[1:], BASE, 4, ()), (b + history(L), BASE, 4, ()),
    ]:
        r = retrieve(batch, scene, day=2, budget=budget, unavailable=missing)
        assert r.fault and not r.decision.value and not r.events
        assert checkup(batch, scene, r, day=2, budget=budget, unavailable=missing)['status'] == 'bad'
    assert run(b+b, budget=1) == run(b, budget=1)
    assert not run((), budget=0).refused


def test_tampering_or_smuggling_history_after_refusal_is_bad():
    b = history(FOOD, Q, P, Q)
    r = run(b)
    held = run(b, budget=2)
    for forged, budget in [
        (replace(r, required=r.required[1:]), 4), (replace(r, events=r.events[1:]), 4),
        (replace(r, required=(Ref(2, True, 0), *r.required[1:])), 4),
        (replace(held, decision=r.decision), 2), (replace(held, refused=''), 2),
    ]:
        item = checkup(b, BASE, forged, day=2, budget=budget)
        assert item['status'] == 'bad'
        assert all(x not in str(item) for x in (Q, 'quiet', 'Ref(', 'lively'))


def test_four_methods_match_frozen_baselines_and_report_misses(monkeypatch):
    for stories in (CONTROL, OPEN):
        for method, budget in [('all', None), ('linked', 2)]:
            _, old = baseline.evaluate(stories, budget)
            _, new = comparison.evaluate(stories, method)
            assert all(new[k] == old[k] for k in set(new) | set(old) if k != 'delivered')
    _, two = comparison.evaluate(CONTROL, 2)
    assert (two['grounded'], two['wrong'], two['miss'], two['budget']) == (6, 0, 5, 15)
    rows, four = comparison.evaluate(CONTROL, 4)
    assert four['grounded'] == four['withheld'] == 11 and not four['budget']
    assert [row[:3] for row in rows if 'absent' in row] == ['L14', 'L16', 'L17']
    _, natural = comparison.evaluate(OPEN, 4)
    assert natural['mismatch'] == 5 and natural['miss'] == 2
    assert len(comparison.demo()) == 120
    monkeypatch.setattr(comparison, 'OPEN', OPEN[1:])
    with pytest.raises(ValueError, match='incomplete'):
        comparison.demo()


def test_short_sequences_without_history_leakage():
    for lines in product((Q, L, P, W, FOOD, F, 'A:'+Q, '照旧吧。'), repeat=3):
        for episodes in ((1, 2, 3), (1, 2, 1)):
            b = history(*lines, episodes=episodes)
            result = run(b, budget=2)
            if not result.refused:
                assert result.decision == preview(b, BASE, day=2).decision

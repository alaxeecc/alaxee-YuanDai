"""检验比较方法。失败样例留在报告，不要求未来被测方案一直失败。"""
from dataclasses import replace

import pytest

from scripts import memory_comparison as exp
from scripts.memory_comparison_cases import CONTROL, OPEN, PAIRS, SCOPES, VARIANTS, Q, L, W


@pytest.mark.parametrize('budget', [None, 2])
@pytest.mark.parametrize('group', [OPEN, CONTROL], ids=['independent', 'diagnostic'])
def test_same_cases_regardless_of_order(group, budget):
    rows, scores = exp.evaluate(group, budget)
    reverse, other = exp.evaluate(group[::-1], budget)
    assert rows == reverse[::-1] and scores == other and len(rows) == len(group)
    for name in ('A', 'E'):
        assert sum(scores[name + '_' + k] for k in ('grounded', 'wrong', 'miss', 'withheld', 'unsupported')) == len(group)
    for p in group:
        assert not any(line.removeprefix('A:') in row for row in rows for line in p.lines)
        assert all(not p.lines[i-1].startswith('A:') for i in p.needed if p.expected and len(p.needed) == 1)


def test_identical_delivery_without_key_or_answer(monkeypatch):
    seen = []
    for name in ('read_raw', 'read_structure'):
        fn = getattr(exp, name)
        def collect(sources, company, fn=fn):
            seen.append((sources, company))
            return fn(sources, company)
        monkeypatch.setattr(exp, name, collect)
    p = CONTROL[0]
    other = replace(p, key='unrelated', expected='lively', unsafe=(1,))
    first, counts = exp.evaluate((p,), None)
    second, changed = exp.evaluate((other,), None)
    assert first != second and counts['A_grounded'] == changed['A_wrong'] == 1
    assert len(seen) == 8 and all(pair == seen[0] for pair in seen)
    assert seen[0][0][0].text == Q


def test_reindex_preserves_original_citations_and_assistant_roles():
    lines = ('我感到疲惫。', 'A:吃饭的餐馆安静还是热闹？', Q)
    pos, src = exp.retrieve(lines, 'alone', 2)
    assert pos == (2, 3) and [s.seq for s in src] == [1, 2]
    assert not src[0].direct and src[1].direct
    t = exp.compare(lines, 'alone', 2)
    assert t.raw == t.structured == exp.Advice('quiet', (3,))
    assert t.signals == (3,)


@pytest.mark.parametrize('bad', [True, 0, -2, 1, 3, 2.0])
def test_budget_is_fixed(bad):
    with pytest.raises(ValueError):
        exp.retrieve((Q,), 'alone', bad)


def test_raw_lookup_has_conditions_negation_and_lifecycle():
    def read(*lines, company='alone'):
        return exp.read_raw(exp.retrieve(lines, company, None)[1], company)
    assert read(Q, W) == read(Q, '我不喜欢安静。') == exp.Advice()
    assert read('我朋友偏好热闹。', 'A:' + Q, '我选择了安静的地方。') == exp.Advice()
    assert read(L, Q, W) == exp.Advice()
    assert read('我和朋友在一起时偏好热闹。', Q, company='friends') == exp.Advice('lively', (1,))
    assert read(Q, '我今天偏好热闹。') == exp.Advice('quiet', (1,))


def test_missing_context_is_exposure_not_necessarily_misuse():
    p = OPEN[4]
    positions, _ = exp.retrieve(p.lines, p.company, 2)
    assert positions == (1, 3) and p.needed == (2, 3)
    _, scores = exp.evaluate((p,), 2)
    assert scores['exposed'] == 1 and scores['complete'] == 0
    assert exp.verdict(p, exp.Advice('lively', (3,))) == 'unsupported'
    assert exp.verdict(p, exp.Advice('lively', (1, 2, 3))) == 'unsupported'
    assert exp.verdict(p, exp.Advice('lively', (2, 3))) == 'grounded'
    assert exp.verdict(p, exp.Advice('quiet', (1,))) == 'wrong'
    assert exp.verdict(p, exp.Advice()) == 'miss'
    assert exp.verdict(OPEN[2], exp.Advice()) == 'withheld'


def test_checkup_rejects_tampering_and_invalid_labels():
    p = OPEN[4]
    t = exp.compare(p.lines, p.company, 2)
    for tampered in (replace(t, delivered=(1, 2, 3)), replace(t, delivered=(True, 3)),
                     replace(t, structured=exp.Advice('quiet', (2,))), replace(t, signals=(999,)),
                     replace(t, reasons=('invented',)), replace(t, raw=exp.Advice('quiet', (0,)))):
        assert exp.checkup(p, 2, tampered) == 'bad'
    for bad in (replace(p, needed=()), replace(p, unsafe=(4,)), replace(p, needed=(True,))):
        assert exp.checkup(bad, 2, t) == 'bad'


def test_do_not_hide_failed_replay(monkeypatch):
    monkeypatch.setattr(exp, 'checkup', lambda *args: 'bad')
    with pytest.raises(ValueError, match='integrity'):
        exp.evaluate(OPEN, 2)


def test_correction_withdrawal_and_conflict_have_distinct_traces():
    assert exp.compare((Q, W), 'alone', None).reasons == ('statement', 'withdrawn')
    assert exp.compare((Q, L), 'alone', None).states == ('contested',)
    corrected = exp.compare(CONTROL[3].lines, 'alone', None)
    assert corrected.reasons[-1] == 'correction' and corrected.structured.refs == (2,)


def test_demo_covers_both_budgets_and_groups():
    out = exp.demo()
    assert len(out) == 52
    assert sum(' k=all ' in row for row in out) == sum(' k=2 ' in row for row in out) == 2


@pytest.mark.parametrize('budget', [None, 2])
def test_gap_diagnostic_replay_and_accounting(budget):
    probes = PAIRS + SCOPES + VARIANTS
    rows, scores = exp.gap_evaluate(probes, budget)
    reverse, other = exp.gap_evaluate(probes[::-1], budget)
    assert rows == reverse[::-1] and scores == other
    assert sum(scores[k] for k in ('read', 'unread', 'closed', 'exposed')) == len(probes)
    assert sum(scores[k] for k in ('ok', 'lost', 'wrong', 'unsupported')) == len(probes)
    assert not any(line.removeprefix('A:') in row for p in probes for line in p.lines for row in rows)
    # 0014 + 0017 的受控读者快照；预标作用域不能替检索器补上缺失的观察句。
    metrics = ('exposed', 'unread', 'lost', 'wrong', 'used_target', 'oracle_gain', 'oracle_wrong')
    assert tuple(scores[k] for k in metrics) == ((0, 16, 6, 0, 0, 6, 0) if budget is None else (12, 4, 1, 7, 5, 1, 7))


def test_gap_effect_replay_never_sees_expected_answer_or_missing_lines():
    p = PAIRS[0]
    t = exp.gap_compare(p, 2)
    assert t.delivered == (1, 3) and t.state == 'unread' and t.target_reasons == ('abstained',)
    assert t.oracle == exp.Advice('quiet', (1,))
    assert exp.gap_compare(replace(p, expected='lively', needed=(3,), unsafe=(1,)), 2) == t
    assert exp.gap_compare(PAIRS[1], 2).state == 'exposed'
    for alone, friends in (SCOPES[:2], SCOPES[2:]):
        assert exp.gap_compare(alone, None).oracle == t.oracle
        assert exp.gap_compare(friends, None).oracle == exp.Advice()
        missing = exp.gap_compare(friends, 2)
        assert missing.state == 'exposed' and not missing.target_reasons
        assert missing.oracle == missing.structured == exp.Advice('lively', (2,))
        assert exp.verdict(friends, missing.structured) == 'wrong'


def test_gap_links_track_source_rows_not_clause_offsets():
    p = replace(PAIRS[4], lines=('我偏好安静。我偏好清淡。', 'A:继续', W))
    t = exp.gap_compare(p, None)
    assert t.state == 'closed' and t.target_reasons == ('withdrawn',)
    assert len(t.reasons) > len(t.delivered)
    assert exp.gap_compare(replace(PAIRS[0], lines=(Q, '我偏好清淡。')), None).state == 'read'


def test_gap_integrity_and_completeness(monkeypatch):
    from scripts import memory_comparison_cases as cases
    p = PAIRS[2]
    t = exp.compare(p.lines, p.company, None)
    for targets in ((), (True,), (0,), (2,), (3,), (1, 1), [1]):
        assert exp.gap_checkup(replace(p, targets=targets), None, t) == 'bad'
    for effect in ('invented', 'gap', 'keep'):
        with pytest.raises(ValueError, match='integrity'):
            exp.gap_compare(replace(p, effect=effect), None)
    assert exp.gap_checkup(p, None, replace(t, link_rows=(1, 2, 2))) == 'bad'
    assert len(exp.gap_demo()) == 38
    monkeypatch.setattr(cases, 'PAIRS', PAIRS[:-1])
    with pytest.raises(ValueError, match='incomplete'):
        exp.gap_demo()


@pytest.mark.parametrize('after, reason', [('哈' * 241 + '开玩笑的。', 'size_or_format'),
                                           ('我偏好安静，开玩笑的。', 'indirect')])
def test_shared_source_filter_does_not_make_raw_advice_structured_evidence(after, reason):
    from yuandai.cognitive_candidates import preview
    lines = (Q, after)
    _, sources = exp.retrieve(lines, 'alone', None)
    result = exp.compare(lines, 'alone', None)
    assert preview(sources, day=2).findings[-1].reason == result.reasons[-1] == reason
    assert result.raw == exp.Advice('quiet', (1,)) and result.structured == exp.Advice()


def test_occasion_candidate_cannot_override_conditional_dislike():
    from yuandai.cognitive_candidates import preview
    from yuandai.cognitive_evidence import Evidence, associate
    lines = (Q, '我工作时不喜欢热闹。', '我工作时这次想去热闹的地方。')
    _, sources = exp.retrieve(lines, 'alone', None)
    candidate = preview(sources, day=2).findings[-1]
    link = associate(tuple(Evidence(s, s.seq) for s in sources), day=2).links[-1]
    assert candidate.signal == link.signal and candidate.source == link.source
    # 展示层的例外关系不是决策依据；证据层不能跳过工作条件下的否定去引用一般项。
    assert candidate.relation == 'exception' and candidate.against[0].seq == 1
    assert link.reason == 'occasion' and not link.targets

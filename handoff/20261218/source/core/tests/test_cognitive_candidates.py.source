"""只读原型：用同一句改变证据、时点或范围，而不是拿标签当输入。"""
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import json

import pytest

from yuandai.candidate_reading import local_reader
from yuandai.cognitive_candidates import MAX_SOURCES, MAX_TEXT, Ref, Source, checkup, preview


QUIET = '我平时偏好安静。'
OUTING = '我这次想去热闹的地方。'
CHANGE = '我从今天起偏好热闹。'
REPAIR = '之前你记反了，我偏好热闹。'
WITHDRAW = '我收回偏好安静的说法。'
PLAN = '我从明天起偏好热闹。'


def read(*texts):
    return preview(tuple(Source(i, i, t) for i, t in enumerate(texts, 1)), day=len(texts)).findings


def refs(*numbers):
    return tuple(Ref(n, 1, 1) for n in numbers)


def test_scope_and_time_do_not_implicitly_rewrite_history():
    results = read(QUIET, OUTING, '我和朋友在一起时偏好热闹。', '我最近越来越喜欢热闹。',
                   '我今天感到疲惫。', '我选择了热闹的地方。', '我偏好安静。', CHANGE)
    assert [f.relation for f in results] == [
        'new', 'exception', 'conditional', 'trend', 'state', 'hypothesis', 'repeat', 'change']
    first, one, local, trend, state, guess, same, changed = results
    assert first.signal.horizon == 'usual' and first.signal.basis == 'user_stated'
    assert local.signal.condition == 'friends' and local.against == refs(1)
    assert one.signal.horizon == 'once' and one.against == refs(1)
    assert trend.signal.horizon == 'trend' and state.signal.facet == 'mood'
    assert guess.signal.basis == 'inferred' and same.against == changed.against == refs(1)
    assert changed.stated_start == 8 and not first.stated_start


def test_same_four_sentences_as_the_pretagged_m1_probe():
    rows = read('我平时喜欢安静。', '这次我想去热闹的地方。', '最近我越来越喜欢热闹。', '我朋友喜欢热闹。')
    assert [r.relation for r in rows] == ['new', 'exception', 'trend', 'skipped']
    assert rows[1].against == rows[2].against == refs(1) and rows[3].reason == 'other_subject'
    assert read('我最近想去热闹的地方。')[0].relation == 'state'
    assert read('我一直喜欢安静。', '我今天想去热闹一点的地方。')[-1].relation == 'exception'


def test_context_changes_the_relation_not_the_sentence():
    assert read(OUTING)[0].relation == 'occasion'
    assert read('我偏好热闹。', OUTING)[-1].relation == 'occasion'
    assert read('我偏好清淡。', OUTING)[-1].against == ()
    assert read(QUIET, OUTING)[-1].relation == 'exception'
    assert read('我平时喜欢安静。', '这次我想去热闹的地方。')[-1].relation == 'exception'
    assert read('我喜欢安静。', '我喜欢热闹。')[-1].relation == 'new'
    assert read('我喜欢安静。', '我不喜欢安静。')[-1].relation == 'conflict'
    assert read('我养了一只猫。', '我养了一只狗。')[-1].relation == 'new'


@pytest.mark.parametrize('text', ['我这次写周报时想要详细的回答', '我写周报时这次想要详细的回答',
                                  '这次我写周报时想要详细的回答'])
def test_condition_and_time_are_independent(text):
    rows = read('我偏好详细的回答', '我写周报时偏好简短的回答', text, '我写周报时偏好简短的回答',
                '我工作时偏好简短的回答', '我偏好详细的回答')
    assert rows[2].signal.condition == 'weekly' and rows[2].signal.horizon == 'once'
    assert rows[2].relation == 'exception' and rows[2].against == rows[3].against == refs(2)
    assert rows[4].relation == 'conditional' and rows[4].against == rows[5].against == refs(1)


def test_repetition_never_promotes_a_guess_or_exception():
    rows = read(QUIET, *([OUTING, '我选择了热闹。'] * 40), '我偏好安静。')
    assert all(f.relation == 'exception' and f.against == refs(1) for f in rows[1:-1:2])
    assert all(f.signal.basis == 'inferred' and f.relation == 'hypothesis' for f in rows[2:-1:2])
    assert rows[-1].relation == 'repeat' and rows[-1].against == refs(1)


def test_usual_like_is_a_limited_reference_not_a_permanent_single_choice():
    rows = read('我喜欢安静', '我平时喜欢安静', '我最近越来越喜欢热闹', OUTING, WITHDRAW, OUTING)
    assert rows[1].relation == 'scope' and rows[1].against == refs(1)
    assert rows[2].relation == 'trend' and rows[2].against == refs(2)
    assert rows[3].relation == 'exception' and rows[3].against == refs(2)
    assert rows[4].relation == 'withdrawal' and rows[4].against == refs(2)
    assert rows[5].relation == 'occasion' and not rows[5].against
    assert read('我喜欢安静', OUTING)[-1].relation == 'occasion'


def test_counterevidence_is_not_a_new_default_or_permission_to_reuse_the_old_one():
    for negative in ('我不喜欢安静', '我工作时不喜欢安静'):
        rows = read(QUIET, negative, '我这次工作时想去热闹的地方', OUTING)
        assert rows[2].relation != 'exception'
        assert (rows[3].relation == 'exception') == ('工作时' in negative)
    rows = read('我平时喜欢安静', QUIET, WITHDRAW, OUTING)
    assert rows[2].reason == 'ambiguous_target' and rows[2].against == refs(1, 2)
    assert rows[3].relation == 'occasion' and not rows[3].against


@pytest.mark.parametrize('first,second', [(QUIET, '我不喜欢安静'), ('我不喜欢安静', QUIET)])
def test_same_value_opposing_predicates_need_review_in_either_order(first, second):
    batch = tuple(Source(i, i, text) for i, text in enumerate((first, second, first, OUTING), 1))
    report = preview(batch, day=4)
    assert report.findings[1].relation == 'conflict' and report.findings[1].against == refs(1)
    assert report.findings[2].relation != 'repeat'
    assert report.findings[3].relation == 'occasion'
    assert checkup(batch, report, day=4)['status'] == 'warn'


@pytest.mark.parametrize('first,second', [('我平时喜欢安静', QUIET), (QUIET, '我平时喜欢安静'),
                                          (QUIET, '我喜欢安静'), ('我喜欢安静', QUIET)])
def test_negation_with_multiple_positive_targets_pauses_the_conflicted_scope(first, second):
    rows = read('我工作时偏好安静', first, second, '我不喜欢安静', OUTING, '我这次工作时想去热闹的地方')
    assert rows[3].reason == 'ambiguous_target' and set(rows[3].against) == set(refs(2, 3))
    assert rows[4].relation == 'occasion' and not rows[4].against
    assert rows[5].relation == 'exception' and rows[5].against == refs(1)


def test_change_disputing_the_past_and_unexplained_conflict_differ():
    change = read(QUIET, CHANGE)[-1]
    repair = read(QUIET, REPAIR)[-1]
    conflict = read(QUIET, '我偏好热闹。', CHANGE)
    assert change.relation == 'change' and change.stated_start == 2
    assert repair.relation == 'correction' and repair.stated_start is None
    assert repair.against == change.against == refs(1)
    assert conflict[1].relation == 'conflict' and conflict[2].reason == 'ambiguous_target'
    assert conflict[2].against == refs(1, 2)
    assert read(REPAIR)[0].reason == 'missing_target'
    assert read('我偏好热闹。', REPAIR)[1].reason == 'same_correction'
    assert read('我独处时偏好安静。', REPAIR)[1].reason == 'missing_target'


def test_explicit_withdrawal_resolves_only_its_named_value():
    rows = read(QUIET, '我偏好热闹', '我收回偏好热闹的说法', '我偏好安静')
    assert rows[2].relation == 'withdrawal' and rows[2].against == refs(2)
    assert rows[3].relation == 'repeat' and rows[3].against == refs(1)
    rows = read(QUIET, CHANGE, WITHDRAW, '我收回偏好热闹的说法', OUTING)
    assert rows[2].reason == 'target_mismatch' and rows[3].against == refs(2)
    assert rows[4].relation == 'occasion' and not rows[4].against


@pytest.mark.parametrize('specific', [(), ('我独处时偏好安静', '我独处时平时喜欢安静')])
def test_unresolved_local_withdrawal_does_not_fall_back_to_general(specific):
    alone = '我独处时这次想去热闹的地方'
    rows = read(QUIET, *specific, '我独处时收回偏好安静的说法', alone, OUTING, '我独处时偏好安静', alone)
    assert rows[-5].relation == 'unresolved'
    assert rows[-4].relation == 'occasion' and not rows[-4].against
    assert rows[-3].against == refs(1)
    assert rows[-1].against == refs(len(rows) - 1)


def test_today_reaffirmed_does_not_cancel_tomorrows_intention():
    prefix = (Source(1, 1, QUIET), Source(2, 1, PLAN))
    repeated = prefix + (Source(3, 1, '我偏好安静。'),)
    for day in (2, 3):
        batch = repeated + (Source(4, day, '我偏好热闹。'),)
        result = preview(batch, day=day)
        assert checkup(batch, result, day=day)['status'] != 'bad'
        final = result.findings[-1]
        if day == 2:
            assert final.reason == 'intention_matched' and final.against == refs(1, 2)
        else:
            assert final.relation == 'conflict'
    cancelled = prefix + (Source(3, 1, '我收回偏好热闹的说法。'), Source(4, 2, '我偏好热闹。'))
    assert preview(cancelled, day=2).findings[-1].relation == 'conflict'


def test_a_future_statement_is_not_proof_even_after_the_date():
    batch = (Source(1, 1, QUIET), Source(2, 2, PLAN))
    early, late = (preview(batch, day=day).findings[-1] for day in (2, 10))
    assert early.stated_start == late.stated_start == 3
    assert early.relation == late.relation == 'intention'
    assert early.reason == 'not_yet' and late.reason == 'not_confirmed'
    assert read(QUIET, PLAN, OUTING)[-1].against == refs(1)
    confirmed = read(QUIET, PLAN, '我偏好热闹。')[-1]
    assert confirmed.relation == 'change' and confirmed.against == refs(1, 2)
    assert confirmed.reason == 'intention_matched' and confirmed.stated_start is None
    before = preview(batch + (Source(3, 2, '我偏好热闹。'),), day=10)
    assert before.findings[-1].relation == 'conflict'
    assert read(QUIET, PLAN, '我和朋友在一起时偏好热闹。')[-1].relation == 'conditional'


def test_same_utterance_two_changes_bind_distinct_clauses():
    first, repair, change = read(QUIET, '之前你记反了，我偏好热闹；我从今天起偏好安静。')
    assert repair.relation == 'correction' and repair.against == (first.source,)
    assert change.relation == 'change' and change.against == (repair.source,)
    assert change.source == Ref(2, 1, 2) and change.stated_start == 2


def test_disputing_the_old_choice_is_not_a_new_positive_preference():
    rows = read(QUIET, '之前你记反了，我不喜欢安静。', OUTING, CHANGE)
    assert rows[1].relation == 'correction' and rows[1].against == refs(1)
    assert rows[1].signal.predicate == 'dislike'
    assert rows[2].relation == 'occasion' and not rows[2].against
    assert rows[3].relation == 'new' and not rows[3].against


@pytest.mark.parametrize('prefix', ['我朋友偏好热闹', '我可能偏好热闹', '我可能想去热闹的地方'])
def test_a_nonbinding_clause_must_not_hide_a_withdrawal(prefix):
    rows = read(QUIET, prefix + '；' + WITHDRAW, OUTING)
    assert rows[-2].relation == 'withdrawal' and rows[-2].against == refs(1)
    assert rows[-1].relation == 'occasion' and not rows[-1].against


def test_reported_echo_does_not_erase_the_matching_original():
    rows = preview((Source(1, 1, '我偏好安静'), Source(2, 1, '朋友说我偏好安静')), day=1).findings
    assert rows[0].relation == 'new' and rows[1].reason == 'indirect'
    rows = preview((Source(1, 1, QUIET), Source(2, 1, '刚才那句是开玩笑的。')), day=1).findings
    assert all(not f.signal for f in rows)


@pytest.mark.parametrize('text', ['朋友说我偏好热闹', '假设我偏好热闹', '“我偏好安静”', '我喜欢热闹吗？',
                                  '我偏好安静。开玩笑的。', '我偏好热闹；前半句不算。', '我喜欢安静\n我偏好热闹',
                                  '我' * (MAX_TEXT + 1), '我养了安静', '我今天感到一只狗', '我偏好安静。' * 5])
def test_do_not_extract_a_convenient_fragment(text):
    rows = read(text)
    assert rows and all(f.relation == 'skipped' and not f.signal and not f.against for f in rows)


@pytest.mark.parametrize('text', ['我的密码是' + 'x' * 10, '我用sk_test_' + '0' * 12, '我偏好安静；邮箱是a@example.invalid',
                                  '我的姓名是合成甲', '这次请查https://example.invalid/'])
def test_sensitive_or_external_input_is_blocked_before_reader(text):
    calls = []
    row, = preview((Source(1, 1, text),), day=1, reader=lambda t: calls.append(t)).findings
    assert row.relation == 'skipped' and not calls
    assert text not in repr(row)


@pytest.mark.parametrize('kwargs', [dict(role='assistant'), dict(role='tool'), dict(role='system'),
                                    dict(origin='summary'), dict(origin='reported'), dict(origin='external'),
                                    dict(origin='failed')])
def test_only_user_originals_reach_the_reader(kwargs):
    calls = []
    batch = (Source(1, 1, QUIET), Source(2, 2, CHANGE, **kwargs), Source(3, 3, OUTING))
    def record(text):
        calls.append(text)
        return local_reader(text)
    first, ignored, last = preview(batch, day=3, reader=record).findings
    assert calls == [QUIET[:-1], OUTING[:-1]]
    assert ignored.relation == 'skipped' and not ignored.signal and first.signal
    assert last.against == (() if kwargs.get('origin') == 'failed' else refs(1))


def test_unreadable_message_breaks_comparison_instead_of_restoring_a_stale_claim():
    rows = read(QUIET, '这事不是之前那样，你搞反啦。', CHANGE)
    assert rows[1].reason == 'abstained' and not rows[-1].against
    assert rows[-1].relation == 'new'


@pytest.mark.parametrize('bad', [None, {}, (), '我喜欢安静', local_reader('我喜欢安静'),
                                 replace(local_reader('我不喜欢安静'), who=True)])
def test_a_reader_cannot_drop_negation_or_claim_approval(bad):
    row, = preview((Source(1, 1, '我不喜欢安静。'),), day=1, reader=lambda _: bad).findings
    assert not row.signal and row.reason == ('abstained' if bad is None else 'invalid_reading')


def test_failure_is_visible_without_echoing_reader_or_input():
    def broken(_):
        raise RuntimeError('合成错误正文')
    batch = (Source(1, 1, QUIET),)
    failed = preview(batch, day=1, reader=broken)
    assert failed.findings[0].relation == 'failed'
    assert failed.audit()['reasons'] == {'reader_error': 1}
    assert preview(batch, day=1, reader=None).audit()['reasons'] == {'disabled': 1}
    assert '合成错误正文' not in repr(failed) and QUIET not in repr(batch)
    log = json.dumps(preview(batch, day=1).audit(), ensure_ascii=False)
    assert not any(word in log for word in ('安静', 'quiet', 'setting', 'seq', 'version'))


def test_version_binding_exact_replay_and_read_only_input():
    s = Source(1, 1, QUIET, version=7)
    batch = (s, Source(2, 2, OUTING), s)
    before = deepcopy(batch)
    result = preview(batch, day=2)
    assert result == preview(before, day=2) and batch == before
    assert len(result.findings) == 2 and result.replays == 1
    assert result.findings[1].against == (Ref(1, 7, 1),)
    with pytest.raises(FrozenInstanceError):
        result.findings[0].signal.value = 'x'
    for duplicate in (replace(s, version=8), replace(s, text=CHANGE), replace(s, day=2), replace(s, role='assistant')):
        failed = preview(batch + (duplicate,), day=2, reader=lambda _: pytest.fail('must validate whole batch first'))
        assert failed.fault == 'source_collision' and not failed.findings


@pytest.mark.parametrize('batch,day', [((Source(1, 1, QUIET),) * (MAX_SOURCES + 1), 2),
                                       ((Source(1, 1, QUIET),), False), ((Source(1, 2, QUIET),), 1),
                                       ((Source(1, 2, QUIET), Source(2, 1, CHANGE)), 3),
                                       ((Source(2, 1, QUIET), Source(1, 2, CHANGE)), 3),
                                       ((Source(True, 1, QUIET),), 1), ((Source(1, 1, QUIET, version=0),), 1),
                                       ((Source(1, 1, QUIET, role='USER'),), 1), ((None,), 1)])
def test_invalid_material_is_rejected_as_a_whole(batch, day):
    result = preview(batch, day=day)
    assert result.fault and not result.findings
    assert checkup(batch, result, day=day)['status'] == 'bad'


def test_no_borrowing_across_a_gap_or_mistaking_two_likes_for_one_default():
    assert preview((Source(1, 1, QUIET), Source(3, 3, CHANGE)), day=3).fault == 'unordered'
    assert read('我平时喜欢安静', '我平时喜欢热闹', OUTING)[-1].relation == 'occasion'
    assert read('我平时偏好安静', '我工作时偏好热闹', '我工作时这次想去热闹的地方')[-1].against == refs(2)
    assert read('我平时偏好安静', '我工作时偏好热闹', OUTING)[-1].against == refs(1)
    assert read('我平时偏好安静', '我从明天起偏好热闹', '我偏好安静', '我偏好热闹')[-1].relation == 'conflict'


def test_checkup_checks_identity_and_links_without_calling_an_external_reader_twice():
    batch = (Source(1, 1, QUIET), Source(2, 2, OUTING), Source(3, 3, CHANGE))
    calls = []
    def reader(text):
        calls.append(text)
        return local_reader(text)
    good = preview(batch, day=3, reader=reader)
    assert checkup(batch, good, day=3)['status'] == 'ok' and len(calls) == 3
    first, one, change = good.findings
    for forged in (replace(change, against=()), replace(change, against=(one.source,)),
                   replace(change, against=(change.source,)), replace(change, against=(Ref(1, 2, 1),)),
                   replace(change, source=Ref(3, 9, 1)), replace(change, signal=None),
                   replace(change, relation='new', reason='first_in_scope'), replace(change, observed=5)):
        bad = replace(good, findings=(first, one, forged))
        assert checkup(batch, bad, day=3)['status'] == 'bad'
    assert checkup(batch, replace(good, findings=()), day=3)['status'] == 'bad'


def test_an_injected_reader_may_decline_even_if_the_local_reader_has_an_answer():
    batch = (Source(1, 1, QUIET), Source(2, 2, CHANGE), Source(3, 3, OUTING))
    report = preview(batch, day=3, reader=lambda t: None if t == CHANGE[:-1] else local_reader(t))
    assert checkup(batch, report, day=3)['status'] == 'warn'
    assert report.findings[-1].against == ()
    fake = replace(report, findings=report.findings[:2] + preview(batch, day=3).findings[2:])
    assert checkup(batch, fake, day=3)['status'] == 'bad'


def test_degraded_results_still_have_to_match_the_input_batch():
    batch = (Source(1, 1, QUIET),)
    for reader in (None, lambda _: None, lambda _: 1/0, local_reader):
        result = preview(batch, day=1, reader=reader)
        assert checkup((), result, day=1)['status'] == 'bad'
        for ref in [Ref(True, 1, 1), Ref(1, True, 1), Ref(1, 1, bool(result.findings[0].signal))]:
            forged = replace(result, findings=(replace(result.findings[0], source=ref),))
            assert checkup(batch, forged, day=1)['status'] == 'bad'


def test_offline_checkup_distinguishes_failure_abstention_conflict_and_no_evidence():
    batch = (Source(1, 1, QUIET),)
    assert checkup((), preview((), day=1), day=1)['status'] == 'idle'
    assert checkup(batch, preview(batch, day=1, reader=None), day=1)['status'] == 'idle'
    failed = preview(batch, day=1, reader=lambda _: 1/0)
    assert checkup(batch, failed, day=1)['status'] == 'warn'
    unknown = (Source(1, 1, '看情况吧'),)
    assert checkup(unknown, preview(unknown, day=1), day=1)['status'] == 'warn'
    unresolved = batch + (Source(2, 2, '我偏好热闹'),)
    result = preview(unresolved, day=2)
    status = checkup(unresolved, result, day=2)
    assert status['status'] == 'warn' and '待核 1' in status['value']
    assert '安静' not in repr(status) and '热闹' not in repr(status)


def test_offline_demo_is_read_only_and_shows_the_basis(monkeypatch):
    from scripts.m2_preview import STORY, demo
    from yuandai import checkup as health, memory, memory_tools

    def forbidden(*args, **kwargs):
        pytest.fail('预演不得走记忆服务、写入口、正式账本或文件')

    for target, names in [(memory.FileMemoryService, ['__init__', 'list_all', 'get', 'add', 'add_checked', 'negate']),
                          (memory_tools, ['remember', 'correct']), (health, ['mark', 'fell_back']),
                          (health.HealthWatch, ['run'])]:
        for name in names:
            monkeypatch.setattr(target, name, forbidden)
    with monkeypatch.context() as guard:
        guard.setattr('builtins.open', forbidden)
        guard.setattr('io.open', forbidden)
        lines, status = demo()
    assert status['status'] == 'ok' and len(lines) == len(STORY) + 2
    assert '一次例外；对照第3句' in lines[4] and '第1句、第10句' in lines[11]
    assert '纠错候选' in lines[12] and '指名撤回' in lines[13] and '仅这次' in lines[14]
    assert '事实候选' in lines[15]

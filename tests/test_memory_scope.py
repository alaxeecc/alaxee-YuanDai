"""同一批只读记忆跨任务使用：原话中的限制不能被摘要或旧索引抹掉。"""
from copy import deepcopy
import re
import time

import pytest

from yuandai import checkup
from yuandai.agent import Agent, BACKGROUND_HEAD
from yuandai.config import Settings
from yuandai.dialog_focus import Focus, resolve
from yuandai.memory import Memory
from yuandai.models import MockLLM
from yuandai.turn_memory import decide


def pref(mid, content, evidence=None, **kw):
    return Memory(id=mid, kind='preference', content=content, via='agent',
                  evidence=content if evidence is None else evidence, **kw)


def decisions(turn):
    return {d.memory_id: (d.use, d.reason) for d in turn.decisions}


@pytest.mark.parametrize('text,quote', [
    ('开头用问句', '只限这次，开头用问句'), ('这次用表格', ''), ('不用表格', '本轮不用表格'),
    ('先说过程', '先说过程，仅此一次'), ('今天回答简短', '回答简短'), ('回答最多50字', '这一次回答最多50字'),
])
@pytest.mark.parametrize('indexed', [True, False])
def test_once_never_becomes_a_default(text, quote, indexed):
    rows = [pref('once', text, quote), pref('usual', '用通俗语言')]
    t = decide('聊聊音乐', rows, {'once'} if indexed else set(), {}, time.time())
    assert decisions(t) == {'once': ('verify', 'scope_temporary'), 'usual': ('preference', 'default')}
    assert not t.limit and not t.reviewable


@pytest.mark.parametrize('query,expected', [
    ('帮我写周报', 'indexed'), ('能帮我写周报吗？', 'indexed'), ('写周报是什么意思？', 'scope_unknown'),
    ('请写邀请函', 'scope_unknown'),
])
def test_future_condition_and_polite_requests(query, expected):
    rows = [pref('future', '以后写周报，开头先写结论', '以后写周报，开头先写结论'),
            pref('when', '先列风险', '帮我写周报的时候，先列风险')]
    t = decide(query, rows, {m.id for m in rows}, {}, time.time())
    use = 'requirement' if expected == 'indexed' else 'verify'
    assert decisions(t) == {m.id: (use, expected) for m in rows}


@pytest.mark.parametrize('query,expected', [
    ('帮我写周报', 'indexed'), ('帮我写一份周报', 'indexed'), ('请写邀请函', 'scope_unknown'),
    ('先别写周报，改写邀请函', 'scope_excluded'), ('周报先不写了，写邮件', 'scope_excluded'),
    ('这次不用表格写周报', 'indexed'), ('“写周报”是什么意思？', 'scope_unknown'),
    ('同事说要写周报。请拟一封邮件', 'scope_unknown'), ('假设要写周报。', 'scope_unknown'),
])
def test_scopes_do_not_depend_on_which_text_kept_the_condition(query, expected):
    rows = [pref('summary', '写周报时先列风险', '先列风险'),
            pref('quote', '先列风险', '只在写周报时，先列风险'),
            pref('both', '写周报时先列风险', '我希望仅在写周报时先列风险')]
    t = decide(query, rows, {m.id for m in rows}, {}, time.time())
    use = 'requirement' if expected == 'indexed' else 'verify'
    assert decisions(t) == {m.id: (use, expected) for m in rows}


@pytest.mark.parametrize('query,expected', [
    ('帮我写周报。等等，先别写周报，改写邀请函。', 'scope_excluded'),
    ('先别写周报。还是帮我写周报吧。', 'indexed'),
    ('请写周报。刚才那句是开玩笑的。', 'scope_unknown'),
    ('写周报时要注意什么？', 'scope_unknown'),
    ('我昨天写周报，今天请写邀请函。', 'scope_unknown'),
    ('我已经写周报了，接着做预算。', 'scope_unknown'),
    ('写一份项目周报', 'indexed'), ('写一份「本周进展」项目周报', 'indexed'),
    ('请读周报，别写总结', 'scope_unknown'),
])
def test_last_direct_intent_for_the_same_task_wins(query, expected):
    rule = pref('rule', '先列风险', '只在写周报时，先列风险')
    t = decide(query, [rule], {'rule'}, {}, time.time())
    assert t.decisions[0].reason == expected


def test_unresolved_target_does_not_break_other_decisions():
    rows = [pref('broken', '先列风险', '只在帮我时，先列风险'), pref('usual', '用通俗语言')]
    t = decide('请写周报', rows, {'broken'}, {}, time.time())
    assert decisions(t) == {'broken': ('verify', 'scope_unknown'), 'usual': ('preference', 'default')}


@pytest.mark.parametrize('evidence', [
    '请只在写周报时，先列风险', '麻烦你仅在写周报时，先列风险', '请以后写周报时，先列风险',
])
def test_polite_prefix_before_a_condition_keeps_its_scope(evidence):
    rule = pref('rule', '先列风险', evidence)
    for query, reason in [('写周报', 'indexed'), ('写邀请函', 'scope_unknown')]:
        t = decide(query, [rule], {'rule'}, {}, time.time())
        assert t.decisions[0].reason == reason


def test_retracted_sentence_leaves_neither_scope_nor_limit():
    row = pref('rule', '先列风险', '只在写周报时，先列风险')
    t = decide('请写周报。刚才那句是开玩笑的。回答最多50字。刚才那句是开玩笑的。',
               [row], {'rule'}, {}, time.time())
    assert decisions(t) == {'rule': ('verify', 'scope_unknown')}
    assert not t.limit and not t.reviewable


@pytest.mark.parametrize('query,weekly,limit,format_reason', [
    ('回答最多50字。请写周报，开玩笑的。', 'scope_unknown', 50, 'indexed'),
    ('请写周报。回答最多50字，开玩笑的。', 'indexed', 0, 'indexed'),
    ('请写周报。朋友说要写邮件。刚才那句是开玩笑的。', 'indexed', 0, 'indexed'),
    ('请用表格。请写周报，开玩笑的。', 'scope_unknown', 0, 'format_override'),
    ('请写周报。请用表格。刚才那句是开玩笑的。', 'indexed', 0, 'indexed'),
])
def test_a_joke_only_retracts_its_own_or_the_adjacent_sentence(query, weekly, limit, format_reason):
    rows = [pref('weekly', '先列风险', '写周报时先列风险'), pref('layout', '平时不用表格')]
    t = decide(query, rows, {'weekly', 'layout'}, {}, time.time())
    assert (t.decisions[0].reason, t.limit, t.decisions[1].reason) == (weekly, limit, format_reason)


def test_scope_evidence_cannot_overrule_source_or_turn_intent():
    rows = [pref('bounded', '回答最多100字', '仅在演讲时，回答最多100字'),
            pref('other', '回答简短', '朋友说这次回答简短'),
            pref('guess', '这次使用表格', source='agent_inferred'),
            pref('ordinary', '从今天开始用通俗语言'),
            pref('conflict', '写邮件时放在末尾', '写总结时放在末尾')]
    t = decide('先写邮件，再写总结。回答最多200字。', rows, {m.id for m in rows}, {'bounded': 100}, time.time())
    assert (t.limit, t.limit_source) == (200, 'current')
    assert decisions(t) == {'bounded': ('verify', 'scope_unknown'), 'other': ('reference', 'unverified'),
                            'guess': ('reference', 'inferred'), 'ordinary': ('requirement', 'indexed'),
                            'conflict': ('verify', 'scope_unknown')}


def test_negation_wins_over_history_but_not_over_an_explicit_new_request():
    rule = pref('rule', '先列难点', '做预算时先列难点')
    for query, topic, reason in [('继续', '帮我做预算', 'indexed'), ('继续', '先不做预算', 'scope_excluded'),
                                 ('那就不用做预算了', '帮我做预算', 'scope_excluded'),
                                 ('继续做预算', '先不做预算', 'indexed')]:
        t = decide(query, [rule], {'rule'}, {}, time.time(), focus=Focus('continued', topic=topic))
        assert t.decisions[0].reason == reason
        assert not t.focus.topic


@pytest.mark.parametrize('query,topic,expected', [
    ('继续', '帮我写周报', 'indexed'), ('继续用表格', '帮我写周报', 'indexed'),
    ('具体说说', '帮我写周报', 'indexed'), ('继续写周报', '写邀请函', 'indexed'),
    ('继续写邀请函', '帮我写周报', 'scope_unknown'), ('继续做预算', '帮我写周报', 'scope_unknown'),
    ('继续', '继续写邀请函', 'scope_unknown'),
])
def test_continuation_inherits_topic_only_without_a_new_task(query, topic, expected):
    rule = pref('rule', '先列风险', '只在写周报时，先列风险')
    t = decide(query, [rule], {'rule'}, {}, time.time(), focus=Focus('continued', topic=topic))
    assert t.decisions[0].reason == expected


@pytest.mark.parametrize('with_options', [False, True])
@pytest.mark.parametrize('switch', ['继续写邀请函', '继续，先别写周报，改写邀请函', '继续，先别写周报',
                                     '继续，写总结时先列风险', '请写周报。等等，先别写周报，改写邀请函。'])
def test_real_focus_resolves_continuation_then_switches_without_reusing_choice(with_options, switch):
    rule = pref('rule', '先列风险', '只在写周报时，先列风险')
    history = []

    def send(query, reply='好。'):
        focus = resolve(history, query, time.time())
        t = decide(query, [rule], {'rule'}, {}, time.time(), focus=focus)
        history.extend([dict(role='user', content=query), dict(role='assistant', content=reply)])
        return t

    send('帮我写周报', 'A. 长版\nB. 短版' if with_options else '好。')
    if with_options:
        assert send('我选B').focus.label == 'B'
    assert send('具体说说').decisions[0].reason == 'indexed'
    assert send('继续').decisions[0].reason == 'indexed'
    change = send(switch)
    assert not change.focus.label and change.decisions[0].reason == ('scope_excluded' if '先别写周报' in switch else 'scope_unknown')
    assert send('继续').decisions[0].reason == 'scope_unknown'
    if with_options:
        assert send('回到周报，按刚才选的做').focus.label == 'B'


@pytest.mark.parametrize('follow,expected', [
    ('继续写一份周报吧', 'indexed'), ('继续写周报吧', 'indexed'),
    ('先别写周报，改写邀请函', 'scope_excluded'), ('继续，先别写周报，改写邀请函', 'scope_excluded'),
    ('继续，先别写周报', 'scope_excluded'), ('继续，写总结时先列风险', 'scope_unknown'),
    ('换个任务，讨论晚餐', 'scope_unknown'), ('继续用表格', 'indexed'),
    ('继续改成邀请函', 'scope_unknown'), ('继续换成邀请函', 'scope_unknown'),
])
def test_continuation_with_new_task_keeps_or_replaces_focus_consistently(follow, expected):
    rule = pref('rule', '先列风险', '只在写周报时，先列风险')
    history = [dict(role='user' if n % 2 == 0 else 'assistant', content=text)
               for n, text in enumerate(('帮我写周报', 'A. 长版\nB. 短版', '我选B', '收到。'))]
    focus = resolve(history, follow, time.time())
    t = decide(follow, [rule], {'rule'}, {}, time.time(), focus=focus)
    assert t.decisions[0].reason == expected
    assert focus.label == ('B' if expected == 'indexed' and follow == '继续用表格' else '')
    history += [dict(role='user', content=follow), dict(role='assistant', content='好。')]
    again = decide('继续', [rule], {'rule'}, {}, time.time(), focus=resolve(history, '继续', time.time()))
    assert again.decisions[0].reason == ('indexed' if expected == 'indexed' else 'scope_unknown')
    if expected != 'indexed' or follow in ('继续写一份周报吧', '继续写周报吧'):
        assert resolve(history, '回到周报，按刚才选的做', time.time()).label == 'B'


@pytest.mark.parametrize('switch', ['继续改成邀请函', '继续换成邀请函', '请写周报。等等，先别写周报，改写邀请函。'])
def test_switching_task_drops_old_selection_and_old_topic(switch):
    rule = pref('rule', '先列风险', '请只在写周报时，先列风险')
    history = [dict(role='user' if n % 2 == 0 else 'assistant', content=text)
               for n, text in enumerate(('帮我写周报', 'A. 长版\nB. 短版', '我选B', '收到。'))]
    focus = resolve(history, switch, time.time())
    assert not focus.label and '写周报' not in focus.topic
    history += [dict(role='user', content=switch), dict(role='assistant', content='好。')]
    continued = resolve(history, '继续', time.time())
    t = decide('继续', [rule], {'rule'}, {}, time.time(), focus=continued)
    assert not continued.label and t.decisions[0].reason == 'scope_unknown'


@pytest.mark.parametrize('kind', ['preference', 'fact', 'other'])
def test_stale_ask_cannot_promote_scoped_non_preference(kind):
    once = Memory(id='once', kind=kind, content='回答最多50字', evidence='这次回答最多50字', via='agent')
    t = decide('聊聊音乐', [once], {'once'}, {'once': 50}, time.time())
    assert decisions(t) == {'once': ('verify', 'scope_temporary')}
    assert not t.limit and not t.reviewable
    if kind != 'preference':
        plain = Memory(id='plain', kind=kind, content='今天聊音乐', evidence='今天聊音乐', via='agent')
        t = decide('聊聊音乐', [plain], set(), {}, time.time())
        assert decisions(t) == {'plain': ('background', 'stated')}


def requirement_ids(messages):
    """检查整份实际模型输入；旧轮缓存也不能继续宣告某项有效。"""
    found = set()
    for msg in messages:
        if msg['role'] != 'user':
            continue
        background = msg['content'].partition(BACKGROUND_HEAD)[2]
        for section in re.split(r'^## ', background, flags=re.M):
            if section.startswith(('他对你的要求（', '他的喜好和对你的要求（')):
                found.update(re.findall(r'^- \[([^]]+)\]', section, re.M))
    return found


def test_same_snapshot_switch_negate_resume_and_audit(tmp_path):
    rows = [pref('once', '开头用问句', '只限这次，开头用问句'),
            pref('weekly', '先列风险', '只在写周报时，先列风险'), pref('usual', '用通俗语言')]

    class Snapshot:
        def list_all(self):
            return deepcopy(rows)

    queries = [('写一封邀请函', False), ('帮我写周报', True), ('继续', True),
               ('先别写周报，改写邀请函', False), ('换个话题，谈谈音乐', False), ('请写周报', True),
               ('继续写邀请函', False), ('继续', False)]
    settings = Settings(working_dir=tmp_path, data_dir=tmp_path/'data', model='mock', base_url='mock://offline',
                        verify='off', memory_auto=False, evolve_rate='off')
    llm = MockLLM([{'role': 'assistant', 'content': '收到。', 'tool_calls': []} for _ in queries])
    a = Agent(settings, llm, memory=Snapshot())
    a.core._load()['items'].update({m.id: dict(core=True, ask=True) for m in rows})
    for query, weekly in queries:
        r = a.chat(query)
        assert r.ok and not r.tool_calls and r.model_calls == 1
        assert requirement_ids(llm.calls[-1]) == ({'usual', 'weekly'} if weekly else {'usual'})
        cap, = [e['data'] for e in a.tasks.events(r.task_id) if e['type'] == 'cap.memory']
        assert {ref['id']: (ref['use'], ref['reason']) for ref in cap['references']} == decisions(r.turn_memory)
        assert all(m.evidence not in str(cap) for m in rows)
    assert [m['content'] for m in a.history if m['role'] == 'user'] == [q for q, _ in queries]
    assert not settings.memory_file.exists()
    report = checkup.check_turn_memory(checkup.Window([(a.tasks, '')], 0, time.time()+10))
    assert report['status'] == checkup.OK and '范围暂缓 13 条（临时限定 8、明确排除 1、范围待核 4）' in report['detail']


def test_checkup_distinguishes_legacy_records_from_incomplete_or_malformed_new_records():
    old = dict(limit=0, limit_source='none', reasons={'scope_unknown': 1}, uses={'verify': 1})
    refs = [dict(reason='scope_unknown', use='verify')]
    full = [dict(id='A', source='user_stated', reason='scope_unknown', use='verify', version=1, state='active')]
    now = dict(old, scope=dict(reasons=old['reasons'], use=old['uses']))
    day = checkup.Window([], 0, 1)
    day.tasks.append({'events': [dict(type='cap.memory', data=data) for data in [
        dict(turn=old), dict(turn=old, references=refs), dict(turn=now, outcome='used', references=full),
    ]]})
    report = checkup.check_turn_memory(day)
    assert report['value'] == '0/3 次异常' and '范围暂缓 2 条' in report['detail']
    for bad in [dict(turn=now), dict(turn=now, references=[]), dict(turn=now, references='broken'),
                dict(turn=now, references=refs), dict(turn=now, outcome='used', references=refs),
                dict(turn=now, references=[dict(reason=[], use='verify')]),
                dict(turn=dict(now, reasons={'scope_unknown': '1'}), references=[]),
                dict(turn=dict(now, uses={'requirement': 1}), references=refs)]:
        day.tasks[0]['events'][-1]['data'] = bad
        assert checkup.check_turn_memory(day)['value'] == '1/3 次异常'


def test_checkup_checks_original_references_without_guessing_missing_reasons():
    old = dict(limit=0, limit_source='none')
    ref = dict(id='A', source='user_stated', use='history', version=1, state='denied')
    strict = dict(old, uses={'history': 1}, reasons={'inactive': 1}, scope=dict(reasons={}, use={}))
    day = checkup.Window([], 0, 1)
    def report(row, **extra):
        cap = dict(turn=row, outcome='skipped', references=[dict(ref, **extra)])
        day.tasks[:] = [{'events': [dict(type='cap.memory', data=cap)]}]
        return checkup.check_turn_memory(day)['value']

    assert report(old) == '0/1 次异常'  # 旧版引用允许没有原因
    assert report(strict, reason='inactive') == '0/1 次异常'
    assert report(strict) == '1/1 次异常'  # 无法复核新账本的逐项原因，不能抛 KeyError
    for bad in (dict(state=[]), dict(version=True), dict(use='requirement'), dict(id='')):
        assert report(old, **bad) == '1/1 次异常'


@pytest.mark.parametrize('wrong', ['requirement', 'preference'])
def test_checkup_rejects_scope_promoted_to_a_rule_even_if_totals_match(wrong):
    # 另一条恰好也是 verify；不能只看总数。
    cap = dict(turn=dict(limit=0, limit_source='none', reasons={'scope_temporary': 1, 'indexed': 1},
                         uses={'verify': 1, wrong: 1}, scope={'reasons': {'scope_temporary': 1}, 'use': {'verify': 1}}),
               references=[dict(reason='scope_temporary', use=wrong), dict(reason='indexed', use='verify')])
    day = checkup.Window([], 0, 1)
    day.tasks.append({'events': [{'type': 'cap.memory', 'data': cap},
                                 {'type': 'cap.memory', 'data': {'turn': dict(limit=0, limit_source='none')}}]})
    report = checkup.check_turn_memory(day)
    assert report['status'] == checkup.BAD and report['value'] == '1/2 次异常'

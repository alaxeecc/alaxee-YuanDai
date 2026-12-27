"""本轮适用性：同一段经历跨轮使用，不让临时要求污染长期事实或复盘。"""
from datetime import datetime
import json
import time

import pytest

from yuandai import checkup, turn_memory
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.evolve import Evolver
from yuandai.memory import Memory
from yuandai.models import MockLLM

NOW = datetime(2026, 12, 15, 12).timestamp()


def pref(mid='brief', text='默认回答不超过100字。', **kw):
    return Memory(id=mid, content=text, evidence=kw.pop('evidence', text), kind='preference', **kw)


def agent_for(root, *memories, answers=3):
    cfg = Settings(working_dir=root, data_dir=root / 'data', model='mock-a', base_url='mock://offline',
                   memory_auto=False, evolve_rate='off', verify='off')
    llm = MockLLM([{'role': 'assistant', 'content': '雨' * 175, 'tool_calls': []} for _ in range(answers)])
    agent = Agent(cfg, llm)
    for m in memories:
        agent.memory.add(m)
        agent.core._load()['items'][m.id] = dict(core=True, ask=True, limit=100 if m.id == 'brief' else 0)
    return agent


def prompt(agent):
    return '\n'.join(m.get('content') or '' for m in agent.llm.calls[-1])


def log(agent, query, result):
    agent.log_turn(query, result.answer, result)
    return json.loads(agent.settings.chat_log.read_text(encoding='utf-8').splitlines()[-1])


@pytest.mark.parametrize('verb', ['使用', '用', '改成', '整理成', '写成', '做成', '以'])
def test_format_negation_applies_to_the_whole_verb(verb):
    memories = [pref('no', '平时不用表格'), pref('yes', '平时用表格')]
    for prefix, overridden in [('', 'no'), ('不要', 'yes'), ('别', 'yes')]:
        turn = turn_memory.decide(prefix + verb + '表格', memories, set(), {}, NOW)
        assert [d.memory_id for d in turn.decisions if d.reason == 'format_override'] == [overridden]


def test_exception_does_not_teach_the_wrong_lesson_or_change_memory(tmp_path):
    a = agent_for(tmp_path, pref(), pref('order', '回答先说结论。'))
    before = a.settings.memory_file.read_bytes()
    questions = ['简单讲讲雨是怎么形成的。', '这次请详细讲，至少写150字，解释雨是怎么形成的。', '那雪呢？']
    default, detail, again = questions
    first = a.chat(default)
    assert '本轮回答上限为 100 字' in prompt(a)
    second = a.chat(detail)
    p = prompt(a)
    assert '本轮回答上限' not in p and '原有字数或简短偏好不生效' in p
    requirements = p.split('## 他对你的要求')[-1]
    assert '[brief]' not in requirements and '[order]' in requirements and default in p
    third = a.chat(again)
    assert '本轮回答上限为 100 字' in prompt(a) and '偏好不生效' not in prompt(a)
    assert [r.turn_memory.limit for r in (first, second, third)] == [100, 0, 100]
    assert all(r.ok for r in (first, second, third)) and len(a.llm.calls) == 3
    # 延迟写日志：最后一轮的限制不能借给第二轮。
    turns = [log(a, q, r) for q, r in zip(questions, (first, second, third))]
    assert [t.get('limit') for t in turns] == [100, None, 100]
    assert [t['limit_source'] for t in turns] == ['default', 'exception', 'default']
    ev = Evolver(tmp_path, lambda: None)
    rows = ev.observe(turns, [])
    assert [r.get('over_limit') for r in rows] == [[175, 100], None, [175, 100]]
    assert [c['user'] for c in ev._state()['candidates'] if '字以内' in c['problem']] == [default, again]
    assert a.settings.memory_file.read_bytes() == before
    data, = [e['data'] for e in a.tasks.events(second.task_id) if e['type'] == 'cap.memory']
    assert data['turn']['uses'] == {'exception': 1, 'requirement': 1}
    assert '结论' not in str(data['turn']) and detail not in str(data['turn'])


@pytest.mark.parametrize('query,source,n', [
    ('请详细解释这个问题', 'exception', 0), ('这次至少写200字', 'exception', 0),
    ('这次回答不超过300字。', 'current', 300), ('请用50字以内回答。', 'current', 50),
    ('请详细解释，回答最多200字', 'current', 200), ('回答最多80字，回答最多300字', 'conflict', 0),
    ('他刚才说“请详细解释”，这句话什么意思？', 'default', 100),
    ('同事要求详细解释。', 'default', 100), ('假设回答最多20字。', 'default', 100),
    ('`回答不超过30字` 是什么含义？', 'default', 100), ('不要详细解释', 'default', 100),
    ('标题不超过20字', 'uncertain', 0), ('这是一份200字的材料', 'uncertain', 0),
    ('至少写150字，回答不超过80字', 'conflict', 0),
    ('至少写150字，回答不超过200字', 'current', 200),
])
def test_only_direct_current_constraints(query, source, n):
    turn = turn_memory.decide(query, [pref()], {'brief'}, {'brief': 100}, NOW)
    assert (turn.limit_source, turn.limit) == (source, n)


def test_missing_or_bad_index_cannot_create_permanent_rules():
    default = turn_memory.decide('你好', [pref()], set(), {}, NOW)
    assert default.limit == 100 and default.limit_source == 'default'
    for m in [pref(evidence='这次回答不超过100字。'), pref(text='回答最多300字。', evidence='回答最多100字。')]:
        assert turn_memory.decide('你好', [m], {'brief'}, {'brief': 100}, NOW).limit == 0


def test_role_and_scope_do_not_depend_on_other_index_hits():
    memories = [pref(), pref('topic', '写总结时先列关键问题'), Memory(id='e', content='读了书', kind='event')]
    turn = turn_memory.decide('聊聊电影', memories, {'brief', 'e'}, {'brief': 100}, NOW)
    assert [(d.use, d.reason) for d in turn.decisions] == [
        ('requirement', 'indexed'), ('verify', 'scope_unknown'), ('history', 'event')]
    assert turn.limit == 100


def test_conflicting_defaults_and_unsupported_estimates_do_not_grade(tmp_path):
    a = agent_for(tmp_path, pref(), pref('other', '平时回答最多200字。'))
    a.core._load()['items']['other']['limit'] = 200
    result = a.chat('介绍木星')
    assert result.turn_memory.limit_source == 'conflict' and '冲突' in prompt(a)
    assert 'limit' not in log(a, '介绍木星', result)
    for evidence in ('请简短一点', '回答上限另定', ''):
        turn = turn_memory.decide('你好', [pref(evidence=evidence)], {'brief'}, {'brief': 100}, NOW)
        assert turn.limit == 0 and turn.decisions[0].reason == 'soft_length'
    # 没有演讲时不仅不能评分，连软性要求也不能当作适用于这次对话。
    scoped = pref(evidence='只在演讲时最多100字')
    turn = turn_memory.decide('你好', [scoped], {'brief'}, {'brief': 100}, NOW)
    assert turn.limit == 0 and not turn.reviewable
    assert turn.decisions == (turn_memory.Decision('brief', 'verify', 'scope_unknown'),)


def test_roles_survive_stale_ask_index_and_changing_context(tmp_path):
    a = agent_for(tmp_path, pref('sister', '他妹妹喜欢甜食'), pref('advice', '远黛建议买相机'),
                  pref('guess', '他不喜欢甜食', source='agent_inferred'), pref('report', '回答要短', evidence='朋友说回答要短'),
                  pref('scope', '写总结时先列关键问题'), Memory(id='p', content='2026-12-10 交货', kind='plan'),
                  Memory(id='birthday', content='每年12月10日生日', kind='plan'))
    a.now = lambda: NOW
    r = a.chat('写总结')
    reasons = {d.memory_id: d.reason for d in r.turn_memory.decisions}
    assert reasons == dict(sister='other_person', advice='proposal', guess='inferred', report='unverified',
                           scope='indexed', p='past_plan', birthday='plan')
    assert '结果未知' in prompt(a) and '不是他本人的偏好' in prompt(a)
    tail = prompt(a).split('## 他对你的要求')[-1]
    assert '[scope]' in tail and all(k not in tail for k in ('[guess]', '[sister]', '[advice]', '[p]', '[report]'))
    a.chat('推荐一本书')
    assert '适用范围或要求不明确' in prompt(a)
    assert '## 他对你的要求' not in prompt(a) and '## 他的喜好和对你的要求' not in prompt(a)


def test_failed_decision_and_read_do_not_leak_prior_limit(tmp_path, monkeypatch):
    a = agent_for(tmp_path, pref())
    a.chat('先说说天气')
    def broken(*args, **kwargs):
        raise ValueError('synthetic-only')
    monkeypatch.setattr(turn_memory, 'decide', broken)
    r = a.chat('下周呢')
    assert r.ok and r.turn_memory.failure == 'ValueError' and '只作背景' in prompt(a)
    assert 'limit' not in log(a, '下周呢', r)
    assert '本轮回答上限' not in prompt(a) and '## 他对你的要求' not in prompt(a)
    monkeypatch.setattr(a.memory, 'list_all', broken)
    r = a.chat('再说说')
    assert r.ok and 'limit' not in log(a, '再说说', r) and '[brief]' not in prompt(a)
    report = checkup.run_checks([(a.tasks, '')], time.time())
    item, = [i for i in report['items'] if i['key'] == 'turn_memory']
    assert item['status'] == checkup.BAD and '2/3' in item['value']


def test_compatible_dimensions_stay_active_and_quoted_text_is_not_an_override(tmp_path):
    a = agent_for(tmp_path, pref(), pref('format', '平时不用表格'), pref('order', '结论在前'))
    r = a.chat('这次用表格比较两种做法')
    assert {d.memory_id: d.use for d in r.turn_memory.decisions} == {
        'brief': 'requirement', 'format': 'exception', 'order': 'requirement'}
    assert '这次按当前明确的格式要求' in prompt(a) and r.turn_memory.limit == 100
    b = a.chat('朋友说“用表格”，你怎么看？')
    assert all(d.use == 'requirement' for d in b.turn_memory.decisions)
    assert '这次按当前明确的格式要求' not in prompt(a)


def test_added_and_resumed_do_not_grade_from_stale_snapshot(tmp_path):
    from yuandai.tools import Tool
    a = agent_for(tmp_path, pref())
    def change(**kw):
        a.add_while_busy('改成详细解释')
        return '完成'
    a.tools.register(Tool(name='change_context', description='临时补充', parameters={'type': 'object', 'properties': {}},
                          fn=change, read_only=True))
    a.llm.script.insert(0, {'content': None, 'tool_calls': [
        {'id': 'x', 'name': 'change_context', 'arguments': {}}]})
    r = a.chat('先看看')
    assert r.ok and '改成详细解释' in prompt(a)
    assert r.turn_memory.limit_source == 'amended' and 'limit' not in log(a, '先看看', r)
    stopped = a.chat('另一个问题', should_stop=lambda: True)
    assert not stopped.ok and stopped.turn_memory.limit == 100
    resumed = a.resume(stopped.task_id, interjection='这次要展开讲')
    assert resumed.ok and resumed.turn_memory.limit_source == 'resumed'
    assert 'limit' not in log(a, '继续', resumed)


def test_snapshot_keeps_its_own_lessons_and_no_recall_cache_crosses_roles(tmp_path):
    lesson = Memory(id='how', content='不确定时先查依据', kind='lesson', source='agent_inferred')
    a = agent_for(tmp_path, lesson, pref('kind', '先说结论'))
    r = a.chat('怎么选')
    assert '## 他对你的要求' in prompt(a)
    a.core._load()['items']['kind']['ask'] = False
    a.chat('再比较一次')
    assert '## 他对你的要求' not in prompt(a) and '## 他的喜好和对你的要求' in prompt(a)
    a.last_lessons = ['wrong-turn']
    assert log(a, '怎么选', r)['lessons'] == ['how']


def test_explicit_turn_limit_without_memory_and_legacy_log(tmp_path):
    a = agent_for(tmp_path)
    q = '回答最多50字'
    r = a.chat(q)
    row = log(a, q, r)
    assert row['limit_source'] == 'current' and row['limit'] == 50
    assert '本轮回答上限为 50 字' in prompt(a)
    a.chat('你好')
    assert '本轮回答上限' not in prompt(a)
    ev = Evolver(tmp_path, lambda: None)
    records = ev.observe([row, dict(row, t=1, limit_source='exception'),
                          {'t': 2, 'assistant': '雨' * 175, 'limit': 100}], [])
    assert [x.get('over_limit') for x in records] == [[175, 50], None, [175, 100]]

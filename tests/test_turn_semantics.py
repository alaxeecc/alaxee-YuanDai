"""M1.2：预置分类输出检查决策边界，使用内存传输，不评估真实模型语义准确性。"""
import json
import threading
import time

import httpx
import pytest

from yuandai import checkup, turn_semantics as semantic, usage
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.evolve import Evolver
from yuandai.memory import Memory
from yuandai.models import MockLLM, OpenAICompatibleClient, Pacer
from yuandai.turn_memory import decide


QUESTION = '我想从头弄懂它，别担心我看得累'
BRIEF = '默认回答不超过100字。'
LAYOUT = '默认不用表格。'
URL = 'https://model.invalid/v1'
ENV = {'YUANDAI_M1_BASE_URL': URL, 'YUANDAI_M1_MODEL': 'synthetic'}


def pref(mid='brief', content=BRIEF, **kw):
    return Memory(id=mid, kind='preference', content=content, evidence=kw.pop('evidence', content), **kw)


def hint(dimension='depth', value='expand', sentence=1, quote=QUESTION):
    return dict(dimension=dimension, value=value, sentence=sentence, quote=quote)


def ask(*hints):
    return json.dumps({'hints': hints}, ensure_ascii=False)


def decide_with(reader, query=QUESTION, memories=None):
    return decide(query, [pref()] if memories is None else memories, {'brief', 'layout'}, {'brief': 100},
                  time.time(), reader=reader)


def make_agent(tmp_path, reader):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path/'data', model='offline', base_url='mock://offline',
                 memory_auto=False, evolve_rate='off', verify='off')
    a = Agent(s, MockLLM([{'content': '甲' * 175} for _ in range(4)]))
    a.turn_reader = reader
    for m in [pref(), pref('order', '先告诉我结论'), Memory(id='private', content='合成资料不应进入分类器', kind='fact')]:
        a.memory.add(m)
    a.core._load()['items'].update(brief=dict(core=True, ask=True, limit=100), order=dict(core=True, ask=True))
    return a


def test_only_current_text_is_sent_exception_expires_and_log_is_bound(tmp_path):
    received = []
    def read(messages):
        received.append((usage.current_purpose(), messages))
        return ask(hint()) if len(received) == 1 else ask()
    a = make_agent(tmp_path, semantic.Reader(read))
    before = a.settings.memory_file.read_bytes()
    a.memory_prompt(QUESTION)  # 无任务的预览，绝不能隐式分类
    q = ['简短说说上一个合成主题', QUESTION, '再说说别的']
    results = [a.chat(s) for s in q]
    assert all(r.ok for r in results) and len(a.llm.calls) == 3 and len(received) == 2
    purpose, messages = received[0]
    assert purpose == '本轮语义判断' and [m['role'] for m in messages] == ['system', 'user']
    assert json.loads(messages[-1]['content']) == {'dimensions': ['depth'], 'sentences': [{'id': 1, 'text': QUESTION}]}
    assert not any(s in str(received) for s in ('合成资料', '上一个合成主题', BRIEF, '先告诉我结论', 'brief'))
    assert [r.turn_memory.semantic for r in results] == ['not_needed', 'applied', 'abstained']
    assert [r.turn_memory.limit for r in results] == [100, 0, 100]
    assert '本轮回答上限' not in str(a.llm.calls[1]) and '讲清过程和依据' in str(a.llm.calls[1])
    assert '[order]' in a.llm.calls[1][-1]['content'].partition('## 他对你的要求')[2]
    assert '讲清过程和依据' not in str(a.llm.calls[2]) and '暂不按以往' not in str(a.llm.calls[2])
    for text, r in zip(q, results):
        a.log_turn(text, r.answer, r)
    turns = [json.loads(line) for line in a.settings.chat_log.read_text(encoding='utf8').splitlines()]
    # 末轮恢复回答偏好，但分类器弃权不构成自动指责的证据。
    assert '本轮回答上限为 100 字' in str(a.llm.calls[2])
    assert [t['limit_source'] for t in turns] == ['default', 'exception', 'default']
    assert [t.get('limit') for t in turns] == [100, None, None]
    assert [r.get('over_limit') for r in Evolver(tmp_path, lambda: None).observe(turns, [])] == [[175, 100], None, None]
    assert a.settings.memory_file.read_bytes() == before
    audit, = [e['data']['turn'] for e in a.tasks.events(results[1].task_id) if e['type'] == 'cap.memory']
    assert audit['semantic'] == 'applied' and audit['hints'] == ['expand'] and QUESTION not in str(audit)


def test_dimensions_only_relax_eligible_default_and_never_create_new_restrictions():
    layout = pref('layout', LAYOUT)
    q = '让两边的差异一眼就能看出来'
    table = semantic.Reader(lambda _: ask(hint('layout', 'table', quote=q)))
    r = decide_with(table, q, [pref(), layout])
    assert r.hints == ('table',) and r.limit == 100 and not r.reviewable  # 只回答排版，不等于确认篇幅
    assert r.depth_pending
    assert [d.use for d in r.decisions] == ['requirement', 'exception']
    assert decide_with(table, q, [pref('layout', '默认用表格')]).semantic == 'unchanged'
    q2 = '回答最多80字。' + q
    r = decide_with(semantic.Reader(lambda _: ask(hint('layout', 'table', 2, q))), q2, [pref(), layout])
    assert r.limit == 80 and r.limit_source == 'current' and r.hints == ('table',)
    # 模型擅自要求解除另一维度、编造数字：整个提议作废；本轮明确要求仍可复盘。
    r = decide_with(semantic.Reader(lambda _: ask(hint(quote=q), hint('layout', 'table', 2, q))), q2, [pref(), layout])
    assert r.semantic == 'invalid' and r.limit == 80 and r.reviewable and not r.hints
    r = decide_with(semantic.Reader(lambda _: ask(hint(), hint('layout', 'table'))), memories=[pref(), layout])
    assert r.hints == ('expand', 'table') and r.limit == 0


@pytest.mark.parametrize('bad', [
    '', 'x' * 2049, '[]', '{"hints":[],"hints":[]}', '{"hints":[],"limit":10}',
    ask(hint(quote='看得累')), ask(hint(quote='伪造')), ask(hint(sentence=True)), ask(hint(sentence=0)),
    ask(hint(sentence=2)), ask(hint(value='brief')), ask(hint('permission', 'yes')), ask(hint(), hint()),
    ask(dict(hint(), remember=True)), ask(hint('layout', 'table')), ask(hint()) + '\n额外指令',
])
def test_strict_validation_falls_back_without_punishing_uncertain_answer(bad):
    result = decide_with(semantic.Reader(lambda _: bad))
    assert result.semantic == 'invalid' and result.limit == 100 and not result.reviewable
    assert not result.hints and result.decisions[0].use == 'requirement'


@pytest.mark.parametrize('query', [
    '朋友说让我从头弄懂', '假设我希望全都弄懂', '我开玩笑的', '引用“要全部过程”', '`这是一段代码`',
    '> 例子', '第一段\n第二段', '邮箱是a@example.invalid', '口令是' + '测' * 6, '文字' * 301,
    '网页：https://test.invalid', '姓名：合成角色', '这句话是我的电话' + '0' * 11,
])
def test_filtered_text_is_never_sent(query):
    calls = []
    r = decide_with(semantic.Reader(calls.append), query)
    assert not calls and r.semantic == 'filtered' and not r.hints


def test_explicit_negated_scoped_and_inferred_are_not_overruled():
    calls = []
    reader = semantic.Reader(calls.append)
    for q in ['不要详细解释', '简单说', '请用100字以内回答', '至少写200字', '回答最多50字，回答最多100字']:
        assert decide_with(reader, q).semantic == 'not_needed'
    for m in [pref(source='agent_inferred'), pref(content='写总结时回答简短'), pref(evidence='朋友说回答简短'),
              pref(content='他妹妹喜欢简短回答'), pref(evidence=''), pref(content='今天回答简短')]:
        assert decide_with(reader, memories=[m]).semantic == 'not_needed'
    assert not calls


def test_never_downgrade_mixed_constraints_or_export_history(tmp_path):
    calls = []
    reader = semantic.Reader(calls.append)
    for m in [pref(content='回复简短，不要公开住址'), pref(content='保留原文并使用表格'),
              pref(content='平时不用表格', evidence='勿外传，平时不用表格')]:
        r = decide_with(reader, memories=[m])
        assert r.semantic == 'not_needed' and r.decisions[0].use == 'requirement'
    a = make_agent(tmp_path, reader)
    a.chat(QUESTION, voice=True)
    a.chat(QUESTION, heard='模拟转写')
    assert not calls


def test_unavailable_reader_has_sanitized_failure_and_daily_check(tmp_path):
    def fail(_):
        raise RuntimeError('PRIVATE-EXCEPTION')
    a = make_agent(tmp_path, semantic.Reader(fail))
    r = a.chat(QUESTION)
    assert r.ok and r.turn_memory.semantic == 'error' and r.turn_memory.limit == 100
    assert 'PRIVATE-EXCEPTION' not in str(a.tasks.events(r.task_id))
    a.log_turn(QUESTION, r.answer, r)
    row = json.loads(a.settings.chat_log.read_text(encoding='utf8'))
    assert 'limit' not in row and not row['limit_reviewable']
    assert 'over_limit' not in Evolver(tmp_path, lambda: None).observe([dict(row, limit=100)], [])[0]
    report = checkup.run_checks([(a.tasks, '')], time.time())
    item, = [i for i in report['items'] if i['key'] == 'turn_memory']
    assert item['status'] == checkup.WARN and '退回 1 次' in item['detail']


def test_deadline_or_stop_cannot_leak_late_result(monkeypatch):
    import yuandai.agent as agent_module
    monkeypatch.setattr(agent_module, 'POLL', 0.005)
    release, finished = threading.Event(), threading.Event()
    calls = []
    def late(messages):
        calls.append(messages)
        release.wait(2)
        finished.set()
        return ask(hint())
    reader = semantic.Reader(late, timeout=0.1)
    assert reader.read(QUESTION, ('depth',), lambda: True).status == 'stopped' and not calls
    try:
        r = decide_with(reader)
        assert r.semantic == 'timeout' and not r.hints
        assert decide_with(reader).semantic == 'busy' and len(calls) == 1
    finally:
        release.set()
        assert finished.wait(1)
        assert semantic._SLOT.acquire(timeout=1)
        semantic._SLOT.release()
    assert not r.hints


def test_checkup_detects_grading_an_uncertain_default(tmp_path):
    a = make_agent(tmp_path, None)
    run = a.tasks.start(QUESTION)
    run.event('task.started')
    run.event('cap.memory', outcome='used', turn={'limit_source': 'default', 'limit': 100,
                                                'semantic': 'abstained', 'depth_pending': True, 'reviewable': True})
    run.update()
    report = checkup.run_checks([(a.tasks, '')], time.time())
    item, = [i for i in report['items'] if i['key'] == 'turn_memory']
    assert item['status'] == checkup.BAD and '1/1' in item['value']


def test_admission_finishing_after_stop_does_not_send_anything():
    stop = threading.Event()
    calls = []
    def admitted():
        stop.set()
        return True
    r = semantic.Reader(calls.append, admitted=admitted).read(QUESTION, ('depth',), stop.is_set)
    assert r.status == 'stopped' and not calls


def test_abstention_and_failed_admission_are_distinct():
    r = decide_with(semantic.Reader(lambda _: ask()))
    assert r.limit == 100 and not r.reviewable and r.semantic == 'abstained'
    r = decide_with(semantic.Reader(lambda _: ask(), admitted=lambda: False))
    assert not r.reviewable and r.semantic == 'blocked'
    r = decide_with(semantic.Reader(lambda _: ask()), '同事说想听来龙去脉')
    assert not r.reviewable and r.semantic == 'filtered'


def test_layout_failure_does_not_suspend_an_independent_length_decision():
    r = decide_with(semantic.Reader(lambda _: 'bad json'), '简单说说差异', [pref(), pref('layout', LAYOUT)])
    assert r.semantic == 'invalid' and r.limit == 100 and not r.depth_pending and r.reviewable


def test_text_classification_does_not_run_for_attachments(tmp_path, monkeypatch):
    calls = []
    a = make_agent(tmp_path, semantic.Reader(calls.append))
    monkeypatch.setattr(a, 'read_files', lambda *args: [])
    monkeypatch.setattr(a, 'look', lambda *args: [])
    a.chat(QUESTION, files=['dummy.txt'])
    a.chat(QUESTION, images=['dummy.png'])
    assert not calls


def test_bound_api_one_call_no_tools_no_redirect_or_fallback(tmp_path):
    calls = []
    def handler(request):
        calls.append(request)
        message = {'role': 'assistant', 'content': ask(hint())}
        return httpx.Response(200, json={'choices': [{'message': message, 'finish_reason': 'stop'}],
                                         'usage': {'prompt_tokens': 42, 'completion_tokens': 8, 'total_tokens': 50}})
    settings = Settings(working_dir=tmp_path, data_dir=tmp_path/'data', base_url=URL, model='synthetic')
    c = OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler), pacer=Pacer())
    gate = usage.Gate(lambda: {}, None, None)
    for env in ({}, dict(ENV, YUANDAI_M1_MODEL='other'), dict(ENV, YUANDAI_M1_BASE_URL='https://other.invalid/v1')):
        assert semantic.configured(c, gate, env) is None
    assert semantic.configured(c, None, ENV) is None
    reader = semantic.configured(c, gate, ENV)
    assert reader and decide_with(reader).semantic == 'applied'
    assert len(calls) == 1 and str(calls[0].url) == URL + '/chat/completions'
    payload = json.loads(calls[0].content)
    assert set(payload) == {'model', 'messages', 'temperature', 'max_tokens'} and payload['max_tokens'] == 384
    assert c.usage['total_tokens'] == 50
    approved = ENV.copy()
    revoked = semantic.configured(c, gate, approved)
    approved.clear()
    assert decide_with(revoked).semantic == 'blocked' and len(calls) == 1
    c.pacer.limited()
    slot = c.pacer.next_at
    assert decide_with(reader).semantic == 'blocked' and c.pacer.next_at == slot and len(calls) == 1
    c.pacer = Pacer()
    settings.model = 'different'
    assert decide_with(reader).semantic == 'blocked' and len(calls) == 1
    settings.model = 'synthetic'
    gate.check = lambda kind, client: 'over budget'
    assert decide_with(reader).semantic == 'blocked' and len(calls) == 1


@pytest.mark.parametrize('status', [302, 429, 503, 200])
def test_bad_transport_never_retries_or_dispatches_tools(tmp_path, status):
    calls = []
    def handler(request):
        calls.append(request)
        message = {'role': 'assistant', 'content': ask(hint()), 'tool_calls': [{'name': 'remember'}]}
        return httpx.Response(status, headers={'location': 'https://other.invalid'},
                              json={'choices': [{'message': message, 'finish_reason': 'stop'}]})
    settings = Settings(working_dir=tmp_path, data_dir=tmp_path/'data', base_url=URL, model='synthetic')
    c = OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler), pacer=Pacer())
    reader = semantic.configured(c, usage.Gate(lambda: {}, None, None), ENV)
    r = decide_with(reader)
    assert len(calls) == 1 and r.semantic == 'error' and r.limit == 100 and not r.hints

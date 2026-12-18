"""P1 首段模拟 HTTP 及预算停机。沿用同一份 24 轮冻结输入夹具，绝不读密钥。"""
import json

import httpx
import pytest

from scripts import m1_pilot_budget as budget, m1_pilot_pair as pair
from test_m1_pilot_budget import messages  # noqa: F401 — pytest fixture


def sample(req, n):
    body = json.loads(req.content)
    assert req.method == 'POST' and str(req.url) == 'https://api.deepseek.com/chat/completions'
    assert 'authorization' not in req.headers and len(body['messages']) == 2
    assert budget.digest(body.pop('messages')) == pair.PAIR[n-1]
    assert body == dict(model='deepseek-flash', thinking={'type': 'disabled'}, response_format={'type': 'json_object'},
                        temperature=0, tool_choice='none', stream=False, max_tokens=384)
    text = json.loads(json.loads(req.content)['messages'][1]['content'])['sentences'][0]['text']
    hints = [dict(sentence=1, quote=text, dimension='depth', value='expand')] if n == 1 else []
    msg = dict(role='assistant', content=json.dumps({'hints': hints}, ensure_ascii=False))
    usage = dict(prompt_tokens=300, completion_tokens=100, total_tokens=400, prompt_cache_hit_tokens=50,
                 prompt_cache_miss_tokens=250, completion_tokens_details={'reasoning_tokens': 0})
    return dict(id=f'synthetic-response-{n}', model=pair.MODEL, system_fingerprint='synthetic-only', usage=usage,
                choices=[dict(finish_reason='stop', message=msg)])


def test_pair_is_reserved_before_send_and_pauses_for_review(tmp_path, messages):
    path = tmp_path/'offline.db'
    calls = []
    def handler(req):
        calls.append(req)
        status = budget.checkup(path)
        assert status['pending'] == 5120 and status['attempts'] == len(calls)
        assert not status['can_reserve']
        return httpx.Response(200, json=sample(req, len(calls)))
    first, second = pair.rehearse(path, messages, httpx.MockTransport(handler))
    assert first.expanded and not second.expanded and first.fingerprint == second.fingerprint
    assert first.inputs == 300 and second.outputs == 100 and len(calls) == 2
    status = budget.checkup(path)
    assert status['needs_review'] and not status['can_reserve'] and status['paid'] == 10240
    assert not status['pending'] and not status['stopped']
    assert b'synthetic-only' not in path.read_bytes()
    with pytest.raises(FileExistsError):
        pair.rehearse(path, messages, httpx.MockTransport(handler))
    assert len(calls) == 2


@pytest.mark.parametrize('case', ['wrong_model', 'fingerprint', 'usage', 'tools', 'reasoning', 'cache', 'total',
                                  'server_tool', 'bool', 'huge', 'empty', 'wrong_quote', 'no_exception', 'carry',
                                  'redirect', 'timeout', 'truncated', 'duplicate', 'many', 'too_long'])
def test_halt_without_retry_or_release(tmp_path, messages, case):
    path = tmp_path/'pair.db'
    calls = []
    def handler(req):
        calls.append(req)
        data = sample(req, len(calls))
        usage, choice = data['usage'], data['choices'][0]
        msg = choice['message']
        if case == 'wrong_model': data['model'] = 'other'
        if case == 'fingerprint' and len(calls) == 2: data['system_fingerprint'] = 'changed'
        if case == 'usage': del data['usage']
        if case == 'tools': msg['tool_calls'] = [{'name': 'remember'}]
        if case == 'reasoning': usage['completion_tokens_details']['reasoning_tokens'] = 1
        if case == 'cache': usage['prompt_cache_miss_tokens'] += 1
        if case == 'total': usage['total_tokens'] += 1
        if case == 'server_tool': usage['server_tool_use'] = {'tool_fetch': 1}
        if case == 'bool': usage['completion_tokens'] = True
        if case == 'huge': usage.update(completion_tokens=385, total_tokens=685)
        if case == 'empty': msg['content'] = '    '
        if case == 'wrong_quote': msg['content'] = msg['content'].replace('月亮', '太阳')
        if case == 'no_exception': msg['content'] = '{"hints":[]}'
        if case == 'carry' and len(calls) == 2:
            quote = json.loads(json.loads(req.content)['messages'][1]['content'])['sentences'][0]['text']
            msg['content'] = json.dumps({'hints': [dict(dimension='depth', value='expand', sentence=1, quote=quote)]})
        if case == 'redirect': return httpx.Response(307, headers={'location': 'https://other.invalid'})
        if case == 'timeout': raise httpx.ReadTimeout('do not echo response')
        if case == 'truncated': choice['finish_reason'] = 'length'
        if case == 'duplicate': return httpx.Response(200, content='{"model":"other",' + json.dumps(data)[1:])
        if case == 'many': data['choices'].append(choice)
        if case == 'too_long': data['padding'] = 'x'*16385
        return httpx.Response(200, json=data)
    with pytest.raises(budget.Halt, match='预演中止'):
        pair.rehearse(path, messages, httpx.MockTransport(handler))
    count = 2 if case in ('fingerprint', 'carry') else 1
    state = budget.checkup(path)
    assert len(calls) == state['attempts'] == count
    assert state['stopped'] and state['pending'] == 5120 and not state['can_reserve']


def test_no_external_transport_or_unregistered_request(tmp_path, messages):
    path = tmp_path/'pair.db'
    with pytest.raises(budget.Halt):
        pair.rehearse(path, messages, None)
    with pytest.raises(budget.Halt):
        pair.request(3, messages[2])
    with pytest.raises(budget.Halt):
        pair.request(1, messages[1])
    with pytest.raises(budget.Halt):
        pair.rehearse(path, messages[:-1], httpx.MockTransport(lambda _: pytest.fail('no call allowed')))
    assert not path.exists()
    assert pair.binding(messages[:2], 'a'*64) != pair.binding(messages[:2], 'b'*64)

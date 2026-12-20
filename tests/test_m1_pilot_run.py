"""P1 首段串联验证：不读凭据，只用模拟传输和独立的合成核销回执。"""
import json
import secrets
from types import SimpleNamespace

import httpx
import pytest

from scripts import m1_pilot_access as access, m1_pilot_budget as budget, m1_pilot_cases as fixtures
from scripts import m1_pilot_pair as pair, m1_pilot_run as run
from test_m1_pilot_budget import messages  # noqa: F401
from test_m1_pilot_pair import sample


class SyntheticBills:
    tariff_digest = 'a' * 64
    worst_micro_yuan = 5120

    def input_ceiling(self, seq, body):
        assert budget.digest(json.loads(body)['messages']) == pair.PAIR[seq-1]
        return 1024

    def confirmed_charge(self, seq, receipt):
        assert (receipt.inputs, receipt.outputs, receipt.cache_hits) == (300, 100, 50)
        import hashlib
        return hashlib.sha256(f'synthetic-response-{seq}'.encode()).hexdigest(), 1302


@pytest.fixture
def env(monkeypatch):
    values = {access.KEY_ENV: secrets.token_hex()}
    monkeypatch.setattr(access, 'os', SimpleNamespace(environ=values))
    return values


def test_cannot_settle_without_either_receipt_or_bill(tmp_path, messages):
    path = tmp_path/'empty-receipt.db'
    budget.initialize(path, [budget.digest(m) for m in messages], 'b'*64, 5120)
    budget.reserve(path, 'b'*64, messages[0], 1024)
    with pytest.raises(budget.Halt, match='账单和回执不匹配'):
        budget.settle(path, 1, charge=0, inputs=300, outputs=100, passed=True)
    state = budget.checkup(path)
    assert state['stopped'] and state['pending'] == 5120 and state['paid'] == 0


def test_contrasting_controls_expose_false_equivalence():
    messages, report = run.preflight()
    assert report['messages'] == len(messages) == 12
    assert report['first_pair'] == ['10697a9e1403f40a5114c0ed5776b76c763392d1e38fe3f8285fbdbb5616f27a',
                                    '4f499784ea0f252236811ca10eb73f0b522f3977ee6931c6a2e8e78de38e8dbf']
    assert report['controls'] == {
        'rules': dict(missed=6, false_relax=0, restored=6, reviewable=12),
        'abstain': dict(missed=6, false_relax=0, restored=6, reviewable=3),
        'relax': dict(missed=0, false_relax=6, restored=0, reviewable=3)}


def test_even_an_unsent_row_is_frozen(tmp_path, monkeypatch):
    changed = tmp_path/'changed.md'
    changed.write_text(fixtures.PROTOCOL.read_text(encoding='utf8').replace('用一句话说说月相', '说说月相'), encoding='utf8')
    monkeypatch.setattr(fixtures, 'PROTOCOL', changed)
    with pytest.raises(budget.Halt, match='登记表'):
        run.preflight()


def test_live_without_audited_billing_is_blocked_before_key_or_ledger(tmp_path, messages, env, monkeypatch):
    directory = tmp_path/'not-created'
    monkeypatch.setattr(run, 'LEDGER_DIR', directory)
    with pytest.raises(budget.Halt, match='计费'):
        run._execute(directory, messages, SyntheticBills(), None)
    assert access.KEY_ENV in env and not directory.exists()


def test_two_receipts_drive_actual_decisions_not_usage_estimates(tmp_path, messages, env):
    key = env[access.KEY_ENV]
    directory = tmp_path/'run'
    path = directory/'usage.sqlite3'
    seen = []
    def handler(req):
        seen.append(req)
        seq = len(seen)
        state = budget.checkup(path)
        assert state['attempts'] == seq and state['pending'] == 5120
        assert state['paid'] == 1302*(seq-1)
        assert req.headers['Authorization'] == 'Bearer ' + key and not env
        assert req.url == httpx.URL(pair.URL) and req.content == pair.request(seq, messages[seq-1]).content
        return httpx.Response(200, json=sample(pair.request(seq, messages[seq-1]), seq))
    with access.pair_authorizer() as authorize:
        assert not env
        result = run._execute(directory, messages, SyntheticBills(), httpx.MockTransport(handler), authorize=authorize)
    assert [item['semantic'] for item in result] == ['applied', 'abstained']
    assert all('Authorization' not in req.headers for req in seen)
    assert key not in str(result) and key.encode() not in path.read_bytes()
    assert budget.checkup(path)['paid'] == 2604 and budget.checkup(path)['needs_review']
    env[access.KEY_ENV] = key
    with pytest.raises(FileExistsError):
        run._execute(directory, messages, SyntheticBills(), httpx.MockTransport(handler))
    assert len(seen) == 2


@pytest.mark.parametrize('case', ['no_bill','outside','changed','redirect','timeout','oversize','encoded','bad_fingerprint',
                                  'inconsistent_cache', 'missing_id', 'repeated_id', 'different_bill'])
def test_partial_or_unknown_does_not_retry_or_leak(tmp_path, messages, env, case):
    directory = tmp_path/'run'
    bills = SyntheticBills()
    key = env[access.KEY_ENV]
    requests = []
    if case in ('no_bill', 'outside'):
        bills.confirmed_charge = lambda seq, rec: None if case == 'no_bill' else (rec.response_digest, 5121)
    if case == 'different_bill':
        bills.confirmed_charge = lambda *_: ('f' * 64, 1302)
    def handler(req):
        requests.append(req)
        seq = len(requests)
        if case == 'redirect': return httpx.Response(307, headers={'location': 'https://other.invalid/'})
        if case == 'timeout': raise httpx.ReadTimeout(key)
        if case == 'oversize': return httpx.Response(200, content=b'x'*16385)
        if case == 'encoded': return httpx.Response(200, headers={'content-encoding':'unknown'}, content=b'x')
        if case == 'changed': bills.tariff_digest = 'b' * 64
        payload = sample(pair.request(seq, messages[seq-1]), seq)
        if case == 'bad_fingerprint' and seq == 2: payload['system_fingerprint'] = 'other'
        if case == 'inconsistent_cache': payload['usage']['prompt_tokens_details'] = {'cached_tokens': 49}
        if case == 'missing_id': del payload['id']
        if case == 'repeated_id': payload['id'] = 'synthetic-response-1'
        return httpx.Response(200, json=payload)
    with pytest.raises(budget.Halt) as err:
        run._execute(directory, messages, bills, httpx.MockTransport(handler))
    state = budget.checkup(directory/'usage.sqlite3')
    assert key not in str(err.value) and not env and all('Authorization' not in req.headers for req in requests)
    assert state['stopped'] and not state['can_reserve'] and len(requests) == (2 if case in ('bad_fingerprint', 'repeated_id') else 1)
    assert b'synthetic-response-' not in (directory/'usage.sqlite3').read_bytes()
    assert state['pending'] == (0 if case == 'changed' else 5120)
    if case == 'bad_fingerprint':
        assert state['settled'] == [{'seq': 1, 'micro_yuan': 1302}] and state['pending_seq'] == 2
    if case == 'no_bill':
        assert state['settled'] == [] and state['pending_seq'] == 1


@pytest.mark.parametrize('invalid', [None, False, 0, -1, 1025])
def test_both_input_bounds_must_pass_before_first_attempt(tmp_path, messages, env, invalid):
    bills = SyntheticBills()
    bills.input_ceiling = lambda seq, _: 1000 if seq == 1 else invalid
    directory = tmp_path/'blocked'
    with pytest.raises(budget.Halt, match='上界'):
        run._execute(directory, messages, bills, httpx.MockTransport(lambda _: pytest.fail('no request')))
    assert access.KEY_ENV in env and not directory.exists()

"""从冻结表重建真实分类消息，账本只在临时目录；没有网络、服务或实际费用。"""
import sqlite3

import pytest

from scripts import m1_pilot_budget as budget
from scripts.m1_pilot_cases import frozen_messages

PIN = 'a' * 64  # 合成的版本/价格/服务摘要，不是访问凭据


@pytest.fixture(scope='module')
def messages():
    return frozen_messages()


def create(tmp_path, messages, worst=5120):
    path = tmp_path/'ledger.sqlite3'
    budget.initialize(path, [budget.digest(m) for m in messages], PIN, worst)
    return path


def receipt(path, seq, charge=1000, passed=True):
    response_id = f'{seq:064x}'
    budget.note_response(path, seq, response_id)
    budget.settle(path, seq, charge=charge, inputs=500, outputs=120, passed=passed, bill_digest=response_id)


def test_frozen_12_two_stage_and_no_replay_after_reopen(tmp_path, messages):
    path = create(tmp_path, messages)
    for i, msg in enumerate(messages, 1):
        if i == 3:
            assert budget.checkup(path)['needs_review']
            with pytest.raises(budget.Halt):
                budget.reserve(path, PIN, msg, 1024)
            budget.confirm_first_pair(path, PIN)
        assert budget.reserve(path, PIN, msg, 1024) == i
        assert budget.checkup(path)['pending'] == 5120
        receipt(path, i, 5120)
    state = budget.checkup(path)
    assert state['paid'] == 61440 and state['attempts'] == 12 and not state['can_reserve']
    with pytest.raises(budget.Halt):
        budget.reserve(path, PIN, messages[0], 1024)
    with pytest.raises(FileExistsError):
        create(tmp_path, messages)


def test_no_rounding_above_yuan_even_by_one_micro(tmp_path, messages):
    path = create(tmp_path, messages, 500001)
    budget.reserve(path, PIN, messages[0], 1024)
    receipt(path, 1, 500000)
    with pytest.raises(budget.Halt, match='整轮上限'):
        budget.reserve(path, PIN, messages[1], 1024)
    assert budget.checkup(path)['attempts'] == 1 and budget.checkup(path)['stopped']


def test_exact_limit_and_unresolved_call_cannot_release_funds(tmp_path, messages):
    path = create(tmp_path, messages, 600000)
    budget.reserve(path, PIN, messages[0], 1024)
    receipt(path, 1, 400000)
    assert budget.reserve(path, PIN, messages[1], 1024) == 2
    assert budget.checkup(path)['remaining'] == 0
    with pytest.raises(budget.Halt):
        budget.confirm_first_pair(path, PIN)
    budget.stop(path)
    with pytest.raises(budget.Halt):
        receipt(path, 2, 0)
    assert budget.checkup(path)['pending'] == 600000


def test_no_parallel_or_duplicate_prepaid_call(tmp_path, messages):
    path = create(tmp_path, messages)
    with budget._transaction(path):
        with pytest.raises(sqlite3.OperationalError):
            budget.reserve(path, PIN, messages[0], 1024)
    assert budget.reserve(path, PIN, messages[0], 1024) == 1
    with pytest.raises(budget.Halt):
        budget.reserve(path, PIN, messages[1], 1024)
    receipt(path, 1)
    with pytest.raises(budget.Halt):
        budget.reserve(path, PIN, messages[0], 1024)
    assert budget.checkup(path)['stopped']


@pytest.mark.parametrize('worst', [0, -1, 1.5, True, None, 1000001])
def test_missing_or_invalid_upper_bound_fails_closed(tmp_path, messages, worst):
    with pytest.raises(budget.Halt):
        create(tmp_path, messages, worst)
    assert not (tmp_path/'ledger.sqlite3').exists()


@pytest.mark.parametrize('field,invalid', [('charge', None), ('charge', 5121), ('charge', -1), ('charge', False),
                                          ('inputs', 901), ('outputs', 385), ('passed', False)])
def test_bad_or_unverified_receipt_halts(tmp_path, messages, field, invalid):
    path = create(tmp_path, messages)
    budget.reserve(path, PIN, messages[0], 900)
    budget.note_response(path, 1, 'a'*64)
    data = dict(charge=1000, inputs=500, outputs=100, passed=True, bill_digest='a'*64)
    data[field] = invalid
    with pytest.raises(budget.Halt):
        budget.settle(path, 1, **data)
    state = budget.checkup(path)
    assert state['stopped'] and not state['can_reserve']
    assert (state['paid'], state['pending']) == ((1000, 0) if field == 'passed' else (0, 5120))
    with pytest.raises(budget.Halt):
        budget.reserve(path, PIN, messages[1], 900)


@pytest.mark.parametrize('reason', ['version', 'message', 'input'])
def test_preflight_mismatch_never_spends(tmp_path, messages, reason):
    path = create(tmp_path, messages)
    with pytest.raises(budget.Halt):
        budget.reserve(path, 'b'*64 if reason == 'version' else PIN,
                       [] if reason == 'message' else messages[0], 1025 if reason == 'input' else 1024)
    state = budget.checkup(path)
    assert state['attempts'] == 0 and state['stopped'] and not state['can_reserve']


def test_no_recreate_missing_or_accept_modified_manifest(tmp_path, messages):
    with pytest.raises(sqlite3.OperationalError):
        budget.checkup(tmp_path/'missing.sqlite3')
    with pytest.raises(budget.Halt):
        create(tmp_path, messages[::-1])
    path = create(tmp_path, messages)
    with budget._transaction(path) as db:
        db.execute("UPDATE calls SET digest='x' WHERE seq=12")
    with pytest.raises(budget.Halt):
        budget.reserve(path, PIN, messages[0], 1024)

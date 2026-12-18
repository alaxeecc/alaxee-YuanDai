"""P1 变量边界：所有值在夹具里临时生成，既不读取已有访问凭据，也不联网。"""
import secrets
from types import SimpleNamespace

import httpx
import pytest

from scripts import m1_pilot_access as access, m1_pilot_budget as budget, m1_pilot_pair as pair
from test_m1_pilot_budget import messages  # noqa: F401 — pytest fixture


@pytest.fixture
def isolated(monkeypatch):
    # 不查询宿主环境中的任何密钥，包括专用变量；模拟独立子进程的环境。
    env = {'DEEPSEEK_API_KEY': secrets.token_hex(), 'YUANDAI_API_KEY': secrets.token_hex()}
    monkeypatch.setattr(access, 'os', SimpleNamespace(environ=env))
    return env


def test_no_other_credential_source_or_default(isolated, messages):
    original = isolated.copy()
    with pytest.raises(access.AccessUnavailable, match='未设置'):
        with access.first_pair_access(messages[:2]):
            pytest.fail('缺 P1 变量不应取得请求')
    assert original == isolated


@pytest.mark.parametrize('value', ['', ' ', 'temp\r\nextra', 'bad\tvalue', '中文', 'x'*513])
def test_malformed_value_not_retained_or_echoed(isolated, value):
    isolated[access.KEY_ENV] = value
    with pytest.raises(access.AccessUnavailable) as caught:
        access.checkup()
    assert str(caught.value) in ('P1 专用临时变量未设置', 'P1 专用临时变量格式无效')
    assert access.KEY_ENV not in isolated


def test_checkup_is_one_shot_and_never_prints_value(isolated, capsys):
    value = secrets.token_hex()
    isolated[access.KEY_ENV] = value
    assert access.checkup() == 'P1 专用临时变量已设置（仅本地格式检查）'
    with pytest.raises(access.AccessUnavailable):
        access.checkup()
    captured = capsys.readouterr()
    assert value not in captured.out + captured.err


@pytest.mark.parametrize('abort', [False, True])
def test_frozen_body_only_and_remove_header_even_if_interrupted(isolated, messages, abort):
    value = secrets.token_hex()
    isolated[access.KEY_ENV] = value
    requests = ()
    try:
        with access.first_pair_access(messages[:2]) as requests:
            assert len(requests) == 2 and access.KEY_ENV not in isolated
            for i, req in enumerate(requests, 1):
                assert str(req.url) == 'https://api.deepseek.com/chat/completions'
                assert req.headers['Authorization'] == 'Bearer ' + value
                assert req.content == pair.request(i, messages[i-1]).content
                assert value.encode() not in req.content and value not in repr(req)
            if abort:
                raise httpx.ReadTimeout('synthetic timeout')
    except httpx.ReadTimeout:
        assert abort
    assert len(requests) == 2 and all('Authorization' not in req.headers for req in requests)
    assert access.KEY_ENV not in isolated


def test_not_even_a_third_registered_message_may_receive_the_key(isolated, messages):
    for invalid in (messages[:3], messages[1:3], messages[:2][::-1]):
        isolated[access.KEY_ENV] = secrets.token_hex()
        with pytest.raises((access.AccessUnavailable, budget.Halt)):
            with access.first_pair_access(invalid):
                pytest.fail('只允许冻结的首段')
        assert access.KEY_ENV not in isolated


def test_authorizer_uses_one_shot_capability_not_a_restored_environment(isolated, messages):
    isolated[access.KEY_ENV] = secrets.token_hex()
    with access.pair_authorizer() as sign:
        assert access.KEY_ENV not in isolated
        with sign(messages[:2]) as reqs:
            assert all('Authorization' in req.headers for req in reqs)
            assert access.KEY_ENV not in isolated
        with pytest.raises(access.AccessUnavailable):
            with sign(messages[:2]):
                pytest.fail('不能重复签名')
    with pytest.raises(access.AccessUnavailable):
        with sign(messages[:2]):
            pytest.fail('离开进程作用域后不可签名')
    assert all('Authorization' not in req.headers for req in reqs)


def test_cli_rejects_arguments_without_disclosing_them(isolated, monkeypatch, capsys):
    value = secrets.token_hex()
    monkeypatch.setattr(access.sys, 'argv', ['m1_pilot_access.py', value])
    assert access.main() == 2
    captured = capsys.readouterr()
    assert value not in captured.out + captured.err

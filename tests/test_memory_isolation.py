"""只模拟审计事件；不会创建套接字、读账号配置或写工作区外的文件。"""
import os
from pathlib import Path

import pytest

from scripts.memory_acceptance import guard


@pytest.mark.parametrize('event,args', [
    ('socket.connect', (None, ('127.0.0.1', 8765))),
    ('socket.getaddrinfo', ('service.invalid',)),
    ('socket.bind', (None, ('::1', 0))),
    ('subprocess.Popen', ()),
    ('os.symlink', ()),
    ('open', ('.env', 'r', os.O_RDONLY)),
    ('open', ('settings.local.yaml', 'r', os.O_RDONLY)),
    ('open', ('facts.jsonl', 'r', os.O_RDONLY)),
    ('open', ('chat_history.jsonl', 'r', os.O_RDONLY)),
    ('open', ('other.txt', 'a', os.O_APPEND | os.O_WRONLY)),
    ('os.rename', ('fixture/file', 'other.txt')),
    ('os.remove', ('fixture/../other.txt',)),
])
def test_denied_operations_leave_a_trace(event, args):
    blocked = []
    check = guard(Path('fixture').resolve(), blocked)
    with pytest.raises(PermissionError):
        check(event, args)
    assert len(blocked) == 1


@pytest.mark.parametrize('mode,flags', [('r', os.O_RDONLY), ('w', os.O_CREAT | os.O_WRONLY)])
def test_weekly_readonly_blocks_even_fixture_store(mode, flags):
    blocked = []
    root = Path('fixture').resolve()
    check = guard(root, blocked, weekly_readonly=True)
    with pytest.raises(PermissionError):
        check('open', (root / 'memory' / 'facts.jsonl', mode, flags))
    assert blocked == ['weekly memory store']


def test_weekly_readonly_blocks_fixture_replacement():
    blocked = []
    root = Path('fixture').resolve()
    check = guard(root, blocked, weekly_readonly=True)
    with pytest.raises(PermissionError):
        check('os.rename', (root / 'temp', root / 'facts.jsonl'))
    assert blocked == ['weekly memory store']


def test_fixture_allows_synthetic_files():
    blocked = []
    root = Path('fixture').resolve()
    check = guard(root, blocked)
    check('open', (root / 'facts.jsonl', 'w', os.O_CREAT | os.O_WRONLY))
    check('open', (root / 'facts.jsonl', 'r', os.O_RDONLY))
    check('os.rename', (root / 'temp', root / 'facts.jsonl'))
    assert not blocked

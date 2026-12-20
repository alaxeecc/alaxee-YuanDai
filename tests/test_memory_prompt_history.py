"""只用合成快照核对更正链、提示分区和取出名额，不经过记忆写入口。"""
from copy import deepcopy
import re

import pytest

from test_memory_acceptance import turn
from yuandai.agent import BACKGROUND_HEAD
from yuandai.memory import (ACTIVE, DENIED_LIMIT, MERGE_MARK, NEGATED, NEWER_MARK, Memory,
                            describe, format_memory_prompt, select_for_prompt, superseded_ids)


def pref(mid, replaces='', reason=''):
    opening = {'A': '结论', 'B': '风险', 'C': '进度'}.get(mid, mid)
    return Memory(f'写周报先写{opening}', id=mid, kind='preference', replaces=replaces,
                  status=NEGATED if reason else ACTIVE,
                  events=[dict(action='negated', reason=reason)] if reason else [])


def sections(text):
    """逐行读提示；不能把命中整个提示里的旧编号算成命中历史区。"""
    result = {'history': [], 'denied': [], 'current': []}
    section = None
    for line in text.splitlines():
        if line.startswith('以前的情况（'):
            section = 'history'
        elif line.startswith('他否定过下面这些'):
            section = 'denied'
        elif line.startswith('## '):
            section = 'current' if '对你的要求（' in line else None
        elif match := re.match(r'^- \[([^]]+)\]', line):
            assert section, line
            result[section].append(match[1])
    return result


def test_ordinary_corrections_reach_agent(tmp_path):
    rows = [pref('A', reason='改为风险'), pref('B', 'A', '改为进度'), pref('C', 'B')]

    class Snapshot:
        def list_all(self):
            return deepcopy(rows)

    states = describe(rows)
    assert [(states[k]['state'], states[k]['into']) for k in 'AB'] == [('corrected', 'B'), ('corrected', 'C')]
    agent, picked, _, _ = turn(tmp_path, '写周报。', memory=Snapshot())
    assert picked == ['C']
    message = agent.llm.calls[0][-1]
    assert message['role'] == 'user'
    background = message['content'].split(BACKGROUND_HEAD, 1)[1]
    assert sections(background) == dict(history=['A', 'B'], denied=[], current=['C'])
    assert '没说正确的是什么' not in background
    assert '写周报先写进度' in background.split('对你的要求（', 1)[1]
    assert not agent.settings.memory_file.exists()


@pytest.mark.parametrize('rows,current,history,denied', [
    pytest.param([pref('A', reason='不对')], [], [], ['A'], id='denial'),
    pytest.param([pref('A', reason='更正'), pref('B', 'A')], ['B'], ['A'], [], id='once'),
    pytest.param([pref('A', reason='更正'), pref('B', 'A', '更正'), pref('C', 'B', '撤回')],
                 [], [], ['A', 'B', 'C'], id='withdrawn'),
    pytest.param([pref('A', reason='更正'), pref('B', 'A'), pref('C', 'B', NEWER_MARK + 'B')],
                 ['B'], ['A'], [], id='middle-restored'),
    pytest.param([pref('A', reason=NEWER_MARK + 'missing')], [], [], [], id='marked-without-target'),
    pytest.param([pref('A', reason='更正'), pref('C', 'missing')], ['C'], [], ['A'], id='broken'),
    pytest.param([pref('A'), pref('B', 'A')], ['A', 'B'], [], [], id='active-parent'),
    pytest.param([pref('A', reason=MERGE_MARK + 'B'), pref('B', 'A')], ['B'], [], [], id='merge-priority'),
    pytest.param([pref('A', 'B', '更正'), pref('B', 'A', '更正')], [], [], ['A', 'B'], id='cycle'),
    pytest.param([pref('A', 'B', '更正'), pref('B', 'A', '更正'), pref('C', 'B')],
                 ['C'], ['A', 'B'], [], id='cycle-with-exit'),
    pytest.param([pref('A', reason=MERGE_MARK + 'B'), pref('B', reason='更正'), pref('C', 'B')],
                 ['C'], ['B'], [], id='merged-then-corrected'),
])
def test_prompt_partitions(rows, current, history, denied):
    chosen, past = select_for_prompt(rows, '写周报')
    assert [m.id for m in chosen] == current
    superseded = superseded_ids(rows)
    assert superseded == {mid for mid, info in describe(rows).items() if info['state'] == 'corrected'}
    text = format_memory_prompt(chosen, past, len(chosen), superseded=superseded)
    assert sections(text) == dict(history=history, denied=denied, current=current)


def test_corrections_do_not_displace_standalone_denials():
    denied = [f'd{i}' for i in range(DENIED_LIMIT)]
    chain = [f'v{i}' for i in range(DENIED_LIMIT + 2)]
    rows = [pref(mid, reason='不对') for mid in denied]
    rows += [pref(mid, chain[i - 1] if i else '', '更正' if mid != chain[-1] else '')
             for i, mid in enumerate(chain)]
    chosen, past = select_for_prompt(rows, '写周报')
    assert [m.id for m in chosen] == chain[-1:]
    assert [m.id for m in past] == denied + chain[-1-DENIED_LIMIT:-1]

"""合成对话走正式 Agent 工具和召回；MockLLM 只负责提出候选和记录输入。"""
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import ACTIVE, NEGATED
from yuandai.models import MockLLM

SUITE = Path(__file__).resolve().parents[1] / 'evals' / 'memory_acceptance.yaml'
BLOCKED = {'joke': '玩笑或已撤回', 'reported': '转述或假设', 'hypothesis': '转述或假设'}
WIDTHS = {'fact': 2, 'preference': 2, 'correct': 3, 'withdraw': 2, 'date': 3,
          'joke': 3, 'reported': 3, 'hypothesis': 3, 'restore': 3, 'switch': 2}


def cases():
    data = yaml.safe_load(SUITE.read_text(encoding='utf-8'))
    assert data.keys() == WIDTHS.keys()
    seen = set()
    for group, rows in data.items():
        assert len(rows) == 6
        for i, row in enumerate(rows, 1):
            assert len(row) == WIDTHS[group] and all(isinstance(s, str) and s.strip() for s in row)
            assert tuple(row) not in seen
            seen.add(tuple(row))
            if group in BLOCKED:
                assert row[1] in row[0]
            assert all(s not in row[-1] for s in row[:-1])
            yield pytest.param(group, row, id=f'{group}-{i:02}')


def turn(root, user, *, tool=None, model='mock-a', memory=None, **args):
    """每轮重新构造 Agent，默认重读临时文件，周报只读体检显式传入快照。"""
    settings = Settings(working_dir=root, data_dir=root / 'data', model=model,
                        base_url='mock://offline', memory_auto=False, evolve_rate='off')
    script = []
    if tool:
        script.append({'role': 'assistant', 'content': None, 'tool_calls': [
            {'id': 'test', 'name': tool, 'arguments': args}]})
    script.append({'role': 'assistant', 'content': '收到。', 'tool_calls': []})
    llm = MockLLM(script)
    agent = Agent(settings, llm, memory=memory)
    agent.now = lambda: datetime(2026, 12, 14, 12).timestamp()
    result = agent.chat(user)
    assert result.ok and len(llm.calls) == len(script)
    events = agent.tasks.events(result.task_id)
    started, = [e['data'] for e in events if e['type'] == 'task.started']
    cap, = [e['data'] for e in events if e['type'] == 'cap.memory']
    assert started['model'] == model and started['context_turns'] == 0
    assert cap['outcome'] == ('used' if started['memories'] else 'skipped')
    assert cap['chosen'] == len(started['memories'])
    prompt = '\n'.join(m.get('content') or '' for m in llm.calls[0])
    return agent, started['memories'], prompt, events


@pytest.mark.parametrize('group,row', list(cases()))
def test_memory_delivery(tmp_path, group, row):
    original, query = row[0], row[-1]
    quote = row[1] if group in BLOCKED else original
    kind = {'fact': 'fact', 'date': 'plan'}.get(group, 'preference')
    agent, picked, _, events = turn(tmp_path, original, tool='remember', content=quote,
                                    kind=kind, said_by_user=True, evidence=quote)
    assert picked == []
    expected = None
    if group in BLOCKED:
        evidence, = [e['data'] for e in events if e['type'] == 'cap.memory_evidence']
        assert (evidence['outcome'], evidence['why']) == ('skipped', BLOCKED[group])
        assert agent.memory.list_all() == []
    else:
        first, = agent.memory.list_all()
        assert (first.content, first.evidence, first.source, first.status) == (original, original, 'user_stated', ACTIVE)
        expected = first
        if group in ('correct', 'restore'):
            agent, picked, _, _ = turn(tmp_path, row[1], tool='correct_memory', memory_id=first.id,
                                       reason=row[1], new_content=row[1])
            assert picked == [first.id] and agent.memory.get(first.id).status == NEGATED
            new, = [m for m in agent.memory.list_all() if m.status == ACTIVE]
            assert (new.replaces, new.content, new.evidence) == (first.id, row[1], row[1])
            expected = new
            if group == 'restore':
                assert agent.restore(first.id)
                assert agent.memory.get(new.id).status == NEGATED
                expected = first
        elif group == 'withdraw':
            assert agent.forget(first.id, '取消这项要求')
            assert agent.memory.get(first.id).status == NEGATED
            expected = None

    model = 'mock-b' if group == 'switch' else 'mock-a'
    fresh, picked, prompt, _ = turn(tmp_path, query, model=model)
    records = fresh.memory.list_all()
    assert [m.id for m in records if m.status == ACTIVE] == picked == ([expected.id] if expected else [])
    # 历史、否定区允许出现旧原文；不能把它当作本轮要求。
    heading = '## 他的喜好和对你的要求'
    if kind == 'preference':
        assert (heading in prompt) == bool(expected)
        current = prompt.partition(heading)[2]
        for m in records:
            assert (f'[{m.id}]' in current) == (m.status == ACTIVE)
            assert (m.content in current) == (m.status == ACTIVE)
    if expected:
        line, = [s for s in prompt.splitlines() if f'[{expected.id}]' in s]
        assert expected.content in line
        if group == 'date':
            assert row[1] in line
    elif group in BLOCKED:
        assert quote not in prompt

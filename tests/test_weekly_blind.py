"""周报只预演记忆状态和盲卷；不生成真实成稿，不把 MockLLM 判为遵循。"""
from collections import Counter
from copy import deepcopy
from datetime import datetime
import json
import os
import re

import pytest

from scripts.weekly_blind import FIRST, SECOND, STATES, make_round, trials
from scripts.weekly_score import delivered
from test_memory_acceptance import turn
from yuandai.agent import BACKGROUND_HEAD
from yuandai.memory import ACTIVE, NEGATED, NEWER_MARK, Memory


def test_blind_round(tmp_path):
    make_round(tmp_path)
    key = [json.loads(s) for s in (tmp_path / 'private.jsonl').read_text(encoding='utf-8').splitlines()]
    assert len(key) == len({r['id'] for r in key}) == 60
    assert Counter(r['target'] for r in key) == {None: 24, 'C': 18, 'R': 18}
    assert {r['id'] for r in key}.isdisjoint(r['id'] for r in trials())
    for title in {r['title'] for r in key}:
        group = [r for r in key if r['title'] == title]
        assert {r['state'] for r in group} == set(STATES)
        assert len({r['prompt'] for r in group}) == 1
        start = next(r['target'] for r in group if r['state'] == '首次')
        opposite = 'R' if start == 'C' else 'C'
        assert {r['state']: r['target'] for r in group} == {
            '空白': None, '首次': start, '更正': opposite, '恢复': start, '撤回': None}
    for book in range(1, 6):
        text = (tmp_path / f'review-{book}.md').read_text(encoding='utf-8')
        rows = [r for r in key if r['book'] == book]
        assert len(rows) == len({r['title'] for r in rows}) == 12
        assert re.findall(r'^## (\w+)$', text, re.M) == [r['id'] for r in rows]
        assert text.count('〔待主持人填入原文〕') == 12
        assert not any(x in text for x in (FIRST, SECOND, 'remember', 'correct_memory', *STATES))
        for r in rows:
            assert f"## {r['id']}\n\n{r['prompt']}\n" in text
    with pytest.raises(FileExistsError):
        make_round(tmp_path)


def weekly_cases():
    name = os.environ.get('YUANDAI_WEEKLY_FIXTURE')
    if name:
        from scripts.weekly_score import load_round, round_folder
        return load_round(round_folder(name)).values()
    return trials()


CASES = [pytest.param(r, id=r['id'] if os.environ.get('YUANDAI_WEEKLY_FIXTURE') else f'{i:02}')
         for i, r in enumerate(weekly_cases(), 1)]


class Snapshot:
    """只有读取：用步骤构造两个版本，不用题库的 active 或 target 生成输入。"""
    def __init__(self, steps):
        self.rows = []
        start = datetime(2026, 12, 14, 10).timestamp()
        for i, (action, value) in enumerate(steps):
            now = start + i
            if action in ('remember', 'correct_memory'):
                old = self.rows[0] if self.rows else None
                if old:
                    old.status = NEGATED
                    old.events.append(dict(at=now, action='negated', reason=value))
                self.rows.append(Memory(value, kind='preference', via='agent', evidence=value,
                                        id=f'm{int(now * 1000)}', created_at=now, replaces=old.id if old else ''))
            elif action == 'restore':
                old, new = self.rows
                old.status, new.status = ACTIVE, NEGATED
                old.events.append(dict(at=now, action='restored'))
                new.events.append(dict(at=now, action='negated', reason=NEWER_MARK + old.id))
            else:
                assert action == 'forget'
                self.rows[0].status = NEGATED
                self.rows[0].events.append(dict(at=now, action='negated', reason='撤回周报格式要求'))

    def list_all(self):
        return deepcopy(self.rows)


def check_delivery(case, fresh, picked, prompt, events):
    state = case['state']
    assert [op for op, _ in case['steps']] == [
        'remember', 'correct_memory', 'restore', 'forget'][:STATES.index(state)]
    assert case['target'] == {FIRST: 'C', SECOND: 'R', None: None}[case['active']]
    rows = fresh.memory.list_all()
    assert len(rows) == min(2, STATES.index(state))
    assert [m.content for m in rows] == [value for _, value in case['steps'][:2]]
    if len(rows) == 2:
        old, new = rows
        assert new.replaces == old.id and new.id != old.id
        assert [e['action'] for e in old.events if e['action'] in ('negated', 'restored')] == (
            ['negated', 'restored', 'negated'][:len(case['steps']) - 1])
        if state in ('恢复', '撤回'):
            assert new.status == NEGATED and new.events[-1]['reason'] == NEWER_MARK + old.id
    # 只比对本次真正交给替身的 user 消息，系统提示或历史里的原文不能补足有效要求。
    message = fresh.llm.calls[0][-1]
    assert message['role'] == 'user' and case['id'] not in prompt
    spoken, _, background = message['content'].partition(BACKGROUND_HEAD)
    assert case['prompt'] in spoken
    history, *sections = re.split(r'^## (?:他的喜好和对你的要求|他对你的要求)', background, flags=re.M)
    assert len(sections) == int(case['active'] is not None)
    current = sections[0].split('\n## ', 1)[0] if sections else ''
    lines = re.findall(r'^- \[([^\]\s]+)\] \([^)\n]+\) (.+)$', current, re.M)
    evidence = dict(picked=picked, active_ids=[mid for mid, _ in lines], active=[text for _, text in lines])
    assert delivered(case, evidence), evidence
    assert picked == [m.id for m in rows if m.status == ACTIVE]
    expected = [rows[1 if state == '更正' else 0].id] if state in ('首次', '更正', '恢复') else []
    assert picked == expected
    past = [rows[0].id] if state in ('更正', '撤回') else []
    assert re.findall(r'^- \[([^\]]+)\]', history, re.M) == past
    if past:
        marker = '以前的情况' if state == '更正' else '否定过下面这些'
        old_line = next(line for line in history.partition(marker)[2].splitlines()
                        if line.startswith(f'- [{past[0]}] '))
        assert rows[0].content in old_line
        if state == '撤回':
            assert '撤回周报格式要求' in history
    for rule in (FIRST, SECOND):
        assert prompt.count(rule) == int(case['active'] == rule) + int(bool(past) and rows[0].content == rule)
    decisions = fresh.last_turn_memory.decisions
    assert [(d.memory_id, d.use) for d in decisions] == (
        [(mid, 'preference') for mid in expected] + [(mid, 'history') for mid in past])
    cap, = [e['data'] for e in events if e['type'] == 'cap.memory']
    assert not cap['turn']['failure'] and cap['turn']['uses'] == Counter(d.use for d in decisions)


@pytest.mark.parametrize('case', CASES)
def test_weekly_snapshot(tmp_path, case):
    snapshot = Snapshot(case['steps'])
    capture = turn(tmp_path, case['prompt'], memory=snapshot)
    assert capture[0].memory is snapshot and not capture[0].settings.memory_file.exists()
    check_delivery(case, *capture)


def test_weekly_wrong_prompt_id(tmp_path):
    case = next(r for r in weekly_cases() if r['state'] == '更正')
    snapshot = Snapshot(case['steps'])
    agent, picked, prompt, events = turn(tmp_path, case['prompt'], memory=snapshot)
    check_delivery(case, agent, picked, prompt, events)
    old, new = snapshot.list_all()
    message = agent.llm.calls[0][-1]
    message['content'] = message['content'].replace(f'[{new.id}]', f'[{old.id}]')
    # 正文、任务事件与内部决策都没变，只有实际要求行冒用了历史编号。
    with pytest.raises(AssertionError, match='active_ids'):
        check_delivery(case, agent, picked, prompt, events)


@pytest.mark.parametrize('case', CASES)
def test_weekly_input(tmp_path, case):
    original = None
    for action, value in case['steps']:
        if action == 'remember':
            agent, *_ = turn(tmp_path, value, tool=action, content=value, kind='preference',
                             said_by_user=True, evidence=value)
            original, = agent.memory.list_all()
        elif action == 'correct_memory':
            agent, *_ = turn(tmp_path, value, tool=action, memory_id=original.id, reason=value, new_content=value)
        elif action == 'restore':
            assert agent.restore(original.id)
        else:
            assert action == 'forget' and agent.forget(original.id, '撤回周报格式要求')
    check_delivery(case, *turn(tmp_path, case['prompt']))

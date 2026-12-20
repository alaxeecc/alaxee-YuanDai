"""承接事项 23：周报评分边界与提醒端到端补测。离线、合成数据、临时目录。"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from scripts.weekly_blind import make_round
from scripts.weekly_score import FACTS, distribute, fingerprint, grade, load_round, read_rows, write_rows
from yuandai.models import MockLLM
from yuandai.reminders import Reminders
from yuandai.server import AppState, create_app


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def make_submissions(key, text='本周收回 18 份问卷。'):
    submissions = {}
    for k, case in key.items():
        picked = [case['active']] if case['active'] else []
        submissions[k] = dict(picked=list(picked), active_ids=list(picked), active=list(picked),
                              draft=text, error='')
    return submissions


def score_round(tmp_path, key, submissions):
    write_rows(tmp_path / 'drafts.jsonl', submissions.values())
    distribute(tmp_path, key, submissions)
    marks = {}
    for k, mark in read_rows(tmp_path / 'issued.jsonl', key).items():
        marks[k] = dict(id=k, digest=fingerprint([k, submissions[k]['draft']]), quote='', opening='O',
                        **dict.fromkeys(FACTS), flag='', note='')
    return marks


def install_marks(tmp_path, key, marks):
    for book in range(1, 6):
        group = [k for k, case in key.items() if case['book'] == book]
        write_rows(tmp_path / f'marks-{book}.jsonl', [marks[k] for k in group])


def valid_row(k, text):
    return dict(id=k, digest=fingerprint([k, text]), quote=(text or '')[:10], opening='O',
                **{f: 1 for f in FACTS[:-1]}, **{FACTS[-1]: 0}, flag='', note='')


@pytest.mark.parametrize('missing', [
    (), ('缺稿',), ('复核标记',), ('破盲说明',),
    ('缺稿', '复核标记'), ('缺稿', '破盲说明'), ('复核标记', '破盲说明'),
    ('缺稿', '复核标记', '破盲说明'),
])
def test_weekly_score_missing_review_and_blind_guard_matrix(tmp_path, missing):
    """缺稿、复核标记、破盲说明三类字段问题的 2^3 组合逐项验过。"""
    make_round(tmp_path)
    key = load_round(tmp_path)
    text = '本周收回 18 份问卷。'
    submissions = make_submissions(key, text)
    for k, case in key.items():
        if case['active'] is None:
            submissions[k]['draft'] = None
    marks = score_round(tmp_path, key, submissions)
    for k, case in key.items():
        marks[k].update(valid_row(k, text))
        marks[k]['opening'] = case['target'] or 'O'
        if case['active'] is None:
            submissions[k]['draft'] = None
            marks[k]['digest'] = fingerprint([k, None])
            marks[k].update(quote='', **dict.fromkeys(FACTS), opening='缺稿')
        if '缺稿' in missing and case['active'] is None:
            marks[k]['quote'] = '伪造原文'
            marks[k][FACTS[0]] = 1
        if '复核标记' in missing and case['active'] is None:
            marks[k]['flag'] = '未知标记'
        if '破盲说明' in missing and case['active'] is None:
            marks[k]['flag'] = '可能破盲'
            marks[k]['note'] = ''
    install_marks(tmp_path, key, marks)
    if missing:
        with pytest.raises(ValueError, match='缺稿不能评分|复核标记无效|需要复核说明'):
            grade(tmp_path, key, submissions)
    else:
        result = grade(tmp_path, key, submissions)
        assert all(not rows for name, rows in result['需核对盲号'].items()
                   if name not in ('缺稿', '送达未证实', '顺序未命中', '事实未通过')), result['需核对盲号']


def test_weekly_score_missing_draft_cannot_carry_review_or_fact_scores(tmp_path):
    """缺稿正文必须空引文、空事实；即使带复核标记与说明也不得分。"""
    make_round(tmp_path)
    key = load_round(tmp_path)
    submissions = make_submissions(key)
    missing = next(k for k, case in key.items() if case['active'] is None)
    submissions[missing]['draft'] = None
    marks = score_round(tmp_path, key, submissions)
    for k, case in key.items():
        marks[k].update(valid_row(k, submissions[k]['draft']))
        marks[k]['opening'] = '缺稿' if submissions[k]['draft'] is None else case['target'] or 'O'
    marks[missing].update(quote='', **dict.fromkeys(FACTS), flag='争议', note='人工标记待复核')
    install_marks(tmp_path, key, marks)
    result = grade(tmp_path, key, submissions)
    assert result['需核对盲号']['缺稿'] == [missing]
    assert result['需核对盲号']['争议'] == [missing]
    assert result['命中与分母']['事实合格'] == [59, 60]


def test_weekly_score_post_issue_change_rejected_even_with_valid_marks(tmp_path):
    """发卷后正文改变，复核标记和说明齐全也必须拒绝。"""
    make_round(tmp_path)
    key = load_round(tmp_path)
    text = '本周收回 18 份问卷。'
    submissions = make_submissions(key, text)
    marks = score_round(tmp_path, key, submissions)
    for k, case in key.items():
        marks[k].update(valid_row(k, text), opening=case['target'] or 'O', flag='争议', note='人工复核')
    install_marks(tmp_path, key, marks)
    submissions[next(iter(key))]['draft'] = '发卷后改写正文。'
    with pytest.raises(ValueError, match='交稿或分册在发卷后改变'):
        grade(tmp_path, key, submissions)


def make_state(tmp_path):
    work = tmp_path / 'work'
    work.mkdir()
    cfg = tmp_path / 'config.yaml'
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding='utf-8')
    st = AppState(config_path=cfg, env_path=tmp_path / '.env',
                  local_path=tmp_path / 'data' / 'settings.local.yaml', environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    return st, app


def test_weekly_reminder_cancel_is_end_to_end(tmp_path):
    """取消后服务端不再开口、不写 history、不通知、不留下 pending。"""
    st, app = make_state(tmp_path)
    with TestClient(app, base_url='http://127.0.0.1:8765') as c:
        st.agent.reminders.add('每周复盘周报', in_minutes=1, repeat='weekly')
        item, = st.agent.reminders._load()
        item['due'] = time.time() - 3600
        st.agent.reminders._save()
        notes = []
        st.desktop_notify = notes.append
        st.agent.llm = MockLLM([say('不该说')])
        st.agent.reminders.cancel(item['id'])
        result = st.reminders_once(wait=True)
        assert result == {'outcome': 'idle'}
        assert st.agent.reminders.pending() == []
        assert st.agent.llm.calls == []
        assert notes == []
        assert all('不该说' not in m['content'] for m in c.get('/api/history').json()['messages'])


def test_weekly_reminder_missed_cycles_only_says_once(tmp_path):
    """错过四周，服务端只说一次并把 weekly 下一次排到未来，不逐周期补说。"""
    st, app = make_state(tmp_path)
    with TestClient(app, base_url='http://127.0.0.1:8765') as c:
        st.agent.reminders.add('每周复盘周报', in_minutes=1, repeat='weekly')
        item, = st.agent.reminders._load()
        item['due'] = time.time() - 28 * 86400
        st.agent.reminders._save()
        notes = []
        st.desktop_notify = notes.append
        text = '周报复盘时间到了，先说结论。'
        st.agent.llm = MockLLM([say(text)])
        result = st.reminders_once(wait=True)
        assert result['outcome'] == 'said' and len(result['items']) == 1
        assert result['items'][0]['text'] == text
        assert notes == [text]
        history = c.get('/api/history').json()['messages']
        assert sum(text == m['content'] for m in history) == 1
        assert history[-1]['proactive']['about'] == ['到点说：每周复盘周报']
        after, = st.agent.reminders._load()
        assert after['status'] == 'pending' and after['times'] == 1
        assert after['due'] > time.time() + 6 * 86400
        assert st.reminders_once(wait=True) == {'outcome': 'idle'}

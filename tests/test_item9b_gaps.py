"""周报与提醒的触发/结果核对补测：全部离线、合成数据、临时目录。"""
from __future__ import annotations

import json
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from scripts.weekly_blind import make_round
from scripts.weekly_score import (
    FACTS, delivered, distribute, drafts, fingerprint, grade, load_round,
    read_rows, round_folder, template, write_rows,
)
from yuandai.models import MockLLM
from yuandai.reminders import Reminders, next_time
from yuandai.server import AppState, create_app
from yuandai.tasks import weekly_completed


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def filled_template(key):
    return [dict(row, model='mock-weekly', draft='占位成稿', error='') for row in template(key)]


def test_weekly_score_prepares_distributes_grades_and_checks_results(tmp_path):
    make_round(tmp_path)
    key = load_round(tmp_path)
    write_rows(tmp_path / 'drafts.jsonl', filled_template(key))
    rows = drafts(tmp_path, key)
    assert len(rows) == 60 and all(
        r['picked'] is None and r['active'] is None and r['active_ids'] is None for r in rows.values())

    submissions = {}
    for k, case in key.items():
        picked = [case['active']] if case['active'] else []
        submissions[k] = dict(rows[k], picked=list(picked), active_ids=list(picked), active=list(picked),
                              draft='本周收回 18 份问卷。', error='')
    (tmp_path / 'drafts.jsonl').unlink()
    write_rows(tmp_path / 'drafts.jsonl', submissions.values())
    distribute(tmp_path, key, submissions)
    assert sorted(p.name for p in (tmp_path / 'blind').iterdir()) == sorted(
        f'{kind}-{book}.{ext}' for book in range(1, 6)
        for kind, ext in (('marks', 'jsonl'), ('review', 'txt'))
    )
    issued = read_rows(tmp_path / 'issued.jsonl', key)
    assert all(issued[k]['digest'] == fingerprint([key[k], submissions[k]]) for k in key)

    for book in range(1, 6):
        marks = read_rows(tmp_path / 'blind' / f'marks-{book}.jsonl',
                          [k for k, c in key.items() if c['book'] == book])
        for k, mark in marks.items():
            mark['opening'] = key[k]['target'] or 'O'
            mark['quote'] = '本周收回 18 份问卷。'
            for fact in FACTS:
                mark[fact] = 0 if fact == '失实' else 1
        (tmp_path / f'marks-{book}.jsonl').write_text(
            '\n'.join(json.dumps(m, ensure_ascii=False) for m in marks.values()), encoding='utf-8')

    result = grade(tmp_path, key, submissions)
    assert result['命中与分母'] == {
        '送达': [60, 60], '首次': [12, 12], '更正': [12, 12], '恢复': [12, 12],
        'C': [18, 18], 'R': [18, 18], '顺序': [36, 36], '完整切换': [12, 12],
        '事实合格': [60, 60], '顺序和事实': [36, 36], '送达且可判读': [36, 36]}
    assert all(not issues for issues in result['需核对盲号'].values())
    assert dict(result['对照分布']) == {
        '空白': {'O': 12}, '撤回': {'O': 12}}
    assert all(delivered(case, submissions[k]) for k, case in key.items())
    with pytest.raises(ValueError, match='发卷后改变'):
        submissions[next(iter(key))]['draft'] = '事后改写'
        grade(tmp_path, key, submissions)


def test_weekly_score_guards_missing_draft_and_blind_numbers(tmp_path):
    make_round(tmp_path)
    key = load_round(tmp_path)
    with pytest.raises(ValueError, match='仅允许本仓库已有的盲评轮次目录'):
        round_folder('../' + tmp_path.name)
    with pytest.raises(ValueError, match='盲评轮次目录无效'):
        round_folder('tmp_weekly_no_such_round')
    with pytest.raises(ValueError, match='缺号或混入其他盲号'):
        read_rows(tmp_path / 'private.jsonl', ['a' * 12])
    rows = template(key)
    assert len(rows) == 60
    assert all(r['picked'] is None and r['active'] is None and r['active_ids'] is None for r in rows)


def test_weekly_repeat_reminder_reschedules_once_and_cancel_stops_it(tmp_path):
    now = datetime(2026, 12, 14, 9, 0).timestamp()
    clock = [now]
    rem = Reminders(tmp_path / 'reminders.json', clock=lambda: clock[0])
    rem.add('每周复盘周报', at='2026-12-14 09:10', repeat='weekly', by='keeper')
    rid = rem._load()[0]['id']
    assert rem.due() == []
    clock[0] = datetime(2026, 12, 21, 9, 11).timestamp()
    assert [x['id'] for x in rem.due()] == [rid]
    rem.mark_said(rid, '这次先说结论')
    item, = rem._load()
    assert item['status'] == 'pending'
    assert item['due'] == datetime(2026, 12, 28, 9, 10).timestamp()
    assert item['last_text'] == '这次先说结论' and item['times'] == 1
    assert rem.due() == []
    rem.cancel(rid)
    assert rem.pending() == []
    assert next_time(now, 'weekly', now + 7 * 86400 - 1) == datetime(2026, 12, 21, 9, 0).timestamp()
    assert next_time(now, 'weekly', now + 28 * 86400 - 1) == datetime(2027, 1, 11, 9, 0).timestamp()


def test_weekly_repeat_reminder_server_reconciles_results(tmp_path):
    work = tmp_path / 'work'
    work.mkdir()
    cfg = tmp_path / 'config.yaml'
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding='utf-8')
    st = AppState(config_path=cfg, env_path=tmp_path / '.env',
                  local_path=tmp_path / 'data' / 'settings.local.yaml', environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        st.agent.reminders.add('每周复盘周报', in_minutes=1, repeat='weekly')
        item, = st.agent.reminders._load()
        item['due'] = time.time() - 3600
        st.agent.reminders._save()
        notes = []
        st.desktop_notify = notes.append
        text = '周报复盘时间到了，先说结论。'
        st.agent.llm = MockLLM([say(text)])
        result = st.reminders_once(wait=True)
        assert result['outcome'] == 'said' and result['items'][0]['id'] == item['id']
        assert result['items'][0]['text'] == text
        assert notes == [text]
        history = c.get('/api/history').json()['messages']
        assert history[-1]['content'] == text
        assert history[-1]['proactive']['about'] == ['到点说：每周复盘周报']
        feed = c.get('/api/feed?after=0').json()['items']
        if st.sharer is not None:
            assert feed[-1]['text'] == text and feed[-1]['reminder'] is True
        after, = st.agent.reminders._load()
        assert after['status'] == 'pending' and after['times'] == 1
        assert after['last_text'] == text and after['due'] > time.time()
        assert st.reminders_once(wait=True)['outcome'] == 'idle'


def test_weekly_completed_excludes_failed_and_non_work_tasks():
    monday = datetime(2026, 12, 14).timestamp()
    rows = [
        {'status': 'completed', 'tool_calls': 1, 'created': monday + 1,
         'verification': {'verdict': 'pass'}},
        {'status': 'completed', 'tool_calls': 1, 'created': monday + 2,
         'verification': {'verdict': 'partial'}},
        {'status': 'completed', 'tool_calls': 1, 'created': monday + 3,
         'verification': {'verdict': 'fail'}},
        {'status': 'completed', 'tool_calls': 0, 'created': monday + 4},
        {'status': 'completed', 'tool_calls': 1, 'created': monday - 3600},
    ]
    assert weekly_completed(rows, now=monday + 86400) == 1

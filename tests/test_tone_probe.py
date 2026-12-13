"""只测离线对照工具；不能用模拟答卷的得分代替真实模型结果。"""
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import tone_probe as probe


def test_export_is_blind_and_grading_is_order_independent(tmp_path):
    script = ROOT / 'scripts' / 'tone_probe.py'
    raw = subprocess.check_output([sys.executable, str(script), '--export'], cwd=tmp_path)
    questions = [json.loads(line) for line in raw.splitlines()]
    suite = probe.groups()
    cases = [case for group in suite.values() for pair in group for case in pair]
    assert len(questions) == len(cases) == len({q['id'] for q in questions})
    assert all(set(q) == {'id', 'previous_user', 'previous_assistant', 'user_messages', 'quote'} for q in questions)
    answers = []
    for case in reversed(cases):
        q = probe.question(case)
        assert q == probe.question(replace(case, name='另一标签', expected=probe.NONE))
        answers.append(json.dumps({'id': q['id'], 'channels': sorted(case.expected)}))
    path = tmp_path / 'synthetic.jsonl'
    path.write_text('\n'.join(answers), encoding='utf-8-sig')
    grades = json.loads(subprocess.check_output([sys.executable, str(script), '--grade', str(path)], cwd=tmp_path))
    assert all(section['passed'] == section['total'] for section in grades.values())


@pytest.mark.parametrize('lines, issue', [
    ([], '漏答'),
    (['{"id":"a","channels":[]}'] * 2, '重复答题'),
    (['{"id":"a","id":"a","channels":[]}'], '重复字段'),
    (['{"id":"b","channels":[]}'], '未知题号'),
    (['{"id":"a","channels":["lesson","lesson"]}'], '重复通道'),
    (['{"id":"a","channels":["maybe"]}'], '已知通道'),
    (['{"id":"a","channels":"lesson"}'], '数组'),
])
def test_reject_incomplete_or_ambiguous_answers(lines, issue):
    with pytest.raises(ValueError, match=issue):
        probe.read_answers(lines, [{'id': 'a'}])


def test_one_extra_channel_fails_pair_and_keeps_rejection_visible():
    first, second = next(probe.reply_pairs())
    assert first.messages == second.messages and first.previous[0] == second.previous[0]
    a, b = probe.question(first)['id'], probe.question(second)['id']
    assert a != b
    answers = {a: {'preference', 'feedback'}, b: {'preference', 'feedback'}}
    result = probe.grade({'pair': [(first, second)]}, answers)['pair']
    assert result['passed'] == 0
    assert result['errors']['feedback']['extra'] == [a]
    assert result['errors']['lesson']['missing'] == [b]
    assert not any(result['errors']['preference'].values())


def test_mixed_turn_preserves_serious_boundary_after_retracted_joke():
    joke, boundary = '我喜欢加班', '以后别再问我的收入'
    actual = probe.probe((f'{joke}，逗你的。说真的，{boundary}。',), [joke, boundary], policy='context')
    assert actual == {joke: set(), boundary: {'preference'}}


def test_replay_keeps_feedback_separate_from_lesson_and_checks_probabilities():
    header = 'id,preference,feedback,lesson\n'
    items = [{'id': 'a'}]
    assert probe.replay([header, 'a,0.1,0.5,0.4992'], items) == {'a': {'feedback'}}
    for line in ('a,nan,0,1', 'a,-1,1,0', 'a,1,0', 'a,1,1,0,1'):
        with pytest.raises(ValueError):
            probe.replay([header, line], items)


def test_transfer_suite_separate_from_original_and_recording_complete():
    original, transfer = probe.groups(), probe.groups(transfer=True)
    assert len(probe.questions(original)) == 60
    assert len(probe.questions(transfer)) == 20
    items = probe.questions(original | transfer)
    with (ROOT / 'docs/research/tone_classifier.csv').open(encoding='utf-8') as lines:
        answers = probe.replay(lines, items)
    assert len(answers) == 80

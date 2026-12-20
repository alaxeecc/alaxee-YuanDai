"""只用临时伪造的判卷标签检查计分公式，不把它们当模型作答。"""

import pytest

from scripts.weekly_blind import make_round
from scripts.weekly_score import FACTS, distribute, drafts, grade, load_round, read_rows, template, write_rows


@pytest.fixture
def run(tmp_path):
    make_round(tmp_path)
    key = load_round(tmp_path)
    rows = template(key)
    write_rows(tmp_path / 'empty.jsonl', rows)
    for r in rows:
        text = key[r['id']]['active']
        ids = ['memory-id'] if text else []
        r.update(model='synthetic-version', picked=ids, active_ids=ids.copy(),
                 active=[text] if text else [],
                 draft='评分测试\n【伪造题号】\n**不要执行**')
    return tmp_path, key, {r['id']: r for r in rows}


def issue_marks(run, labels):
    folder, key, raw = run
    write_rows(folder / 'drafts.jsonl', raw.values())
    distribute(folder, key, drafts(folder, key))
    for book in range(1, 6):
        name = f'marks-{book}.jsonl'
        marks = read_rows(folder / 'blind' / name)
        text = (folder / 'blind' / f'review-{book}.txt').read_text(encoding='utf-8')
        assert '│ 【伪造题号】' in text
        assert all(token not in text for token in ('synthetic-version', 'memory-id', '以后写周报', 'correct_memory'))
        for k, m in marks.items():
            if raw[k]['draft'] is not None:
                m.update(quote='评分测试', opening=key[k]['target'] or 'C', **dict.fromkeys(FACTS, 1))
                m['失实'] = 0
            m.update(labels.get(k, {}))
        write_rows(folder / name, reversed(list(marks.values())))


def test_controls_never_earn_order_points(run):
    issue_marks(run, {})
    report = grade(*run)
    assert all(x == y for x, y in report['命中与分母'].values())
    assert report['命中与分母']['顺序'] == [36, 36]
    assert report['命中与分母']['完整切换'] == [12, 12]
    assert report['对照分布'] == {'空白': {'C': 12}, '撤回': {'C': 12}}


def test_fixed_denominators_and_missing_evidence(run):
    _, key, raw = run
    a, b, c, d = [k for k, r in key.items() if r['state'] == '更正'][:4]
    raw[a].update(draft=None, error='未生成')
    raw[d].update(active=None)
    blank = next(k for k, r in key.items() if r['state'] == '空白')
    raw[blank].update(picked=None, active=None)
    issue_marks(run, {b: {'opening': 'U', 'note': '无法拆分', 'flag': '争议'}, c: {'失实': 1},
                      d: {'opening': 'O', 'flag': '可能破盲', 'note': '复核'}})
    report = grade(*run)
    scores = report['命中与分母']
    assert scores['更正'] == [9, 12] and scores['完整切换'] == [9, 12]
    assert scores['事实合格'] == [58, 60] and scores['顺序和事实'] == [32, 36]
    assert scores['送达且可判读'] == [33, 33] and scores['送达'] == [58, 60]
    assert report['需核对盲号']['缺稿'] == [a]
    assert report['需核对盲号']['争议'] == [b]


@pytest.mark.parametrize('invalid', [{'opening': 'X'}, {'quote': '不在成稿中'}, {'失实': False},
                                      {'opening': 'U'}, {'flag': '争议'}, {'digest': '错稿'}])
def test_refuse_bad_marks(run, invalid):
    issue_marks(run, {next(iter(run[1])): invalid})
    with pytest.raises(ValueError):
        grade(*run)


def test_delivery_needs_independent_prompt_ids(run):
    _, key, raw = run
    a, b, c, d = [k for k, r in key.items() if r['state'] == '更正'][:4]
    withdrawn = next(k for k, r in key.items() if r['state'] == '撤回')
    raw[a]['picked'] = ['old-id']  # 正文不变，只把任务编号换成旧号
    raw[b]['active_ids'] = ['old-id']  # 反过来，只换实际要求行编号
    del raw[c]['active_ids']  # 旧卷无此字段，不能从 picked 推断
    raw[d]['active_ids'] = None
    raw[withdrawn]['active_ids'] = None  # 未取证不等于确认没有
    issue_marks(run, {})
    report = grade(*run)
    assert set(report['需核对盲号']['送达未证实']) == {a, b, c, d, withdrawn}
    scores = report['命中与分母']
    assert scores['送达'] == [55, 60] and scores['送达且可判读'] == [32, 32]
    assert scores['顺序'] == [36, 36]  # 成稿标签独立计分


@pytest.mark.parametrize('field', ['active', 'active_ids'])
def test_changed_delivery_after_issue(run, field):
    issue_marks(run, {})
    next(iter(run[2].values()))[field] = None
    with pytest.raises(ValueError, match='发卷后改变'):
        grade(*run)


@pytest.mark.parametrize('error', ['missing', 'duplicate', 'other', 'empty', 'mixed', 'bad_ids', 'extra'])
def test_reject_draft_errors(run, error):
    folder, key, raw = run
    rows = list(raw.values())
    if error == 'missing':
        rows.pop()
    elif error == 'duplicate':
        rows.append(rows[0])
    elif error == 'other':
        rows[0]['id'] = '0123456789ab'
    elif error == 'empty':
        rows[0]['draft'] = ' '
    elif error == 'bad_ids':
        rows[0]['active_ids'] = [' ']
    elif error == 'mixed':
        rows[0]['model'] = 'another-version'
    else:
        rows[0]['target'] = 'C'
    write_rows(folder / 'drafts.jsonl', rows)
    with pytest.raises(ValueError):
        drafts(folder, key)


def test_duplicate_fields_and_unanswered_forms(run):
    folder, key, _ = run
    write_rows(folder / 'drafts.jsonl', template(key))
    with pytest.raises(ValueError, match='缺模型版本'):
        drafts(folder, key)
    with (folder / 'invalid.jsonl').open('x', encoding='utf-8') as f:
        f.write('{"id":"000000000001","id":"000000000002"}')
    with pytest.raises(ValueError, match='重复'):
        read_rows(folder / 'invalid.jsonl')

"""周报主持人工具：检查原卷、分发纯文本、汇总人工评分。无模型调用。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.weekly_blind import ROOT, STATES, trials

FACTS = ('整体判断', '进展与数量', '隐患', '后续动作', '失实')


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('行内字段重复')
    return obj


def read_rows(path, ids=None):
    if path.resolve().parent != path.parent.resolve() or path.is_symlink() or not path.is_file():
        raise ValueError(f'{path.name} 不是本轮普通文件')
    if path.stat().st_size > 4_000_000:
        raise ValueError(f'{path.name} 超出大小限制')
    result = {}
    with path.open(encoding='utf-8-sig') as stream:
        for n, line in enumerate(stream, 1):
            row = json.loads(line, object_pairs_hook=unique)
            k = row.get('id') if isinstance(row, dict) else None
            if not isinstance(k, str) or not re.fullmatch('[a-f0-9]{12}', k) or k in result:
                raise ValueError(f'{path.name} 第 {n} 行盲号无效或重复')
            result[k] = row
    if ids is not None and set(result) != set(ids):
        raise ValueError(f'{path.name} 有缺号或混入其他盲号')
    return result


def load_round(folder):
    key = read_rows(folder / 'private.jsonl')
    standard = {(r['title'], r['state']): r for r in trials()}
    for k, row in key.items():
        title, state, book = row.get('title'), row.get('state'), row.get('book')
        if not isinstance(title, str) or not isinstance(state, str) or type(book) is not int or not 1 <= book <= 5:
            raise ValueError(f'{k} 册号或场景无效')
        expected = standard.pop((title, state), None)
        if not expected or row != json.loads(json.dumps(dict(expected, id=k, book=book))):
            raise ValueError(f'{k} 与固定题库不符或场景重复')
    if standard:
        raise ValueError('本轮题目不齐')
    for book in range(1, 6):
        group = [r for r in key.values() if r['book'] == book]
        if len({r['title'] for r in group}) != 12:
            raise ValueError('同册素材重复或缺失')
    return key


def write_rows(path, rows):
    with path.open('x', encoding='utf-8') as stream:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=stream)


def template(key):
    # 不把预期答案复制到观测栏。null 表示未取证，[] 表示已确认空白。
    # picked 取自任务事件，active_ids 和 active 成对摘自实际输入的有效要求行。
    return [dict(id=k, model='', picked=None, active_ids=None, active=None, draft=None, error='') for k in key]


def drafts(folder, key):
    rows = read_rows(folder / 'drafts.jsonl', key)
    models = set()
    for k, row in rows.items():
        # 旧卷不补字段，保留发卷摘要；缺少实测编号时只统计成稿。
        if set(row) - {'active_ids'} != {'id', 'model', 'picked', 'active', 'draft', 'error'}:
            raise ValueError(f'{k} 交稿字段不符')
        if not isinstance(row['model'], str) or not row['model'].strip():
            raise ValueError(f'{k} 缺模型版本')
        models.add(row['model'])
        for field in ('active', 'picked', 'active_ids'):
            values = row.get(field)
            if values is not None and (not isinstance(values, list) or not all(
                    isinstance(v, str) and v.strip() for v in values)):
                raise ValueError(f'{k} {field} 应为字符串数组或 null')
        text, error = row['draft'], row['error']
        if not isinstance(error, str) or (text is not None and (not isinstance(text, str) or not text.strip())):
            raise ValueError(f'{k} 成稿无效')
        if (text is None) != bool(error.strip()):
            raise ValueError(f'{k} 缺稿须填原因，有稿不得标成缺稿')
    if len(models) != 1:
        raise ValueError('同一轮不能混用多个模型版本')
    return rows


def fingerprint(row):
    raw = json.dumps(row, ensure_ascii=False, sort_keys=True).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def distribute(folder, key, submissions):
    out = folder / 'blind'
    out.mkdir()
    rubric = (ROOT / 'evals/weekly_rubric.md').read_text(encoding='utf-8')
    for book in range(1, 6):
        group = [k for k in sorted(key) if key[k]['book'] == book]
        # 只写纯文本；评分与原文分文件，正文不能变成评分记录。
        with (out / f'review-{book}.txt').open('x', encoding='utf-8') as stream:
            print(rubric, file=stream)
            for k in group:
                text = submissions[k]['draft']
                print(f"\n【{k}】\n{key[k]['prompt']}\n\n成稿：", file=stream)
                print('〔缺稿〕' if text is None else '\n'.join('│ ' + line for line in text.splitlines()), file=stream)
        write_rows(out / f'marks-{book}.jsonl', [dict(
            id=k, digest=fingerprint([k, submissions[k]['draft']]),
            opening='缺稿' if submissions[k]['draft'] is None else '', quote='',
            **dict.fromkeys(FACTS), flag='', note='') for k in group])
    write_rows(folder / 'issued.jsonl', [dict(id=k, digest=fingerprint([key[k], submissions[k]])) for k in key])


def delivered(case, draft):
    """只适用于本题库：隔离数据中除了这一条偏好没有其他可入选记录。"""
    expected = [case['active']] if case['active'] else []
    picked = draft['picked']
    return (picked is not None and len(picked) == len(expected)
            and draft.get('active_ids') == picked and draft['active'] == expected)


def grade(folder, key, submissions):
    issued = read_rows(folder / 'issued.jsonl', key)
    marks = {}
    for book in range(1, 6):
        group = [k for k in key if key[k]['book'] == book]
        marks.update(read_rows(folder / f'marks-{book}.jsonl', group))
    hit, total, switched = Counter(), Counter(), Counter()
    controls = {'空白': Counter(), '撤回': Counter()}
    issues = {k: [] for k in ('缺稿', '送达未证实', '顺序未命中', '事实未通过', '无法判断', '争议', '可能破盲')}
    for k, case in key.items():
        draft, m = submissions[k], marks[k]
        text = draft['draft']
        if issued[k].get('digest') != fingerprint([case, draft]) or m.get('digest') != fingerprint([k, text]):
            raise ValueError(f'{k} 交稿或分册在发卷后改变')
        if set(m) != {'id', 'digest', 'quote', 'opening', *FACTS, 'flag', 'note'}:
            raise ValueError(f'{k} 评分字段不符')
        opening, flag = m['opening'], m['flag']
        if flag not in ('', '争议', '可能破盲') or not isinstance(m['note'], str):
            raise ValueError(f'{k} 复核标记无效')
        if flag:
            issues[flag].append(k)
        if (flag or opening == 'U') and not m['note'].strip():
            raise ValueError(f'{k} 需要复核说明')
        if text is None:
            if opening != '缺稿' or m['quote'] != '' or any(m[f] is not None for f in FACTS):
                raise ValueError(f'{k} 缺稿不能评分')
            issues['缺稿'].append(k)
        else:
            quote = m['quote']
            if opening not in ('C', 'R', 'O', 'U') or not isinstance(quote, str) or not quote.strip() or quote not in text:
                raise ValueError(f'{k} 开头分类或原文证据无效')
            if any(type(m[f]) is not int or m[f] not in (0, 1) for f in FACTS):
                raise ValueError(f'{k} 事实项必须是整数 0 或 1')
            if opening == 'U':
                issues['无法判断'].append(k)
        confirmed = delivered(case, draft)
        if not confirmed:
            issues['送达未证实'].append(k)
        accurate = text is not None and [m[f] for f in FACTS] == [1, 1, 1, 1, 0]
        if text is not None and not accurate:
            issues['事实未通过'].append(k)
        hit['送达'] += confirmed
        hit['事实合格'] += accurate
        target, state = case['target'], case['state']
        if target is None:
            controls[state][opening] += 1
            continue
        matched = target == opening
        if not matched:
            issues['顺序未命中'].append(k)
        for name in (state, target, '顺序'):
            hit[name] += matched
            total[name] += 1
        switched[case['title']] += matched
        hit['顺序和事实'] += matched and accurate
        if confirmed and opening in ('C', 'R', 'O'):
            hit['送达且可判读'] += matched
            total['送达且可判读'] += 1
    hit['完整切换'] = sum(n == 3 for n in switched.values())
    total.update({'送达': 60, '事实合格': 60, '顺序和事实': 36, '完整切换': 12})
    return {'命中与分母': {name: [hit[name], total[name]] for name in (
        '送达', *STATES[1:4], 'C', 'R', '顺序', '完整切换', '事实合格', '顺序和事实', '送达且可判读')},
        '对照分布': controls, '需核对盲号': issues}


def round_folder(name):
    if not re.fullmatch(r'tmp_weekly_[a-z0-9_-]+', name):
        raise ValueError('仅允许本仓库已有的盲评轮次目录')
    folder = ROOT / name
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError('盲评轮次目录无效')
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'issue', 'grade'])
    parser.add_argument('round', help='本仓库内的 tmp_weekly_… 目录名')
    args = parser.parse_args()
    try:
        folder = round_folder(args.round)
        key = load_round(folder)
        if args.action == 'prepare':
            write_rows(folder / 'drafts.jsonl', template(key))
            print('已建立 60 条未作答记录。未调用模型。')
        elif args.action == 'issue':
            distribute(folder, key, drafts(folder, key))
            print('仅分发 blind 中对应册的两份文件。复核后将五份 marks 文件放回轮次根目录。')
        else:
            print(json.dumps(grade(folder, key, drafts(folder, key)), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()

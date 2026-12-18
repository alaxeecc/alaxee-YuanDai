"""周报盲评：固定合成素材；每轮重新匿名，分开发给主持人和评审。无模型调用。"""
from __future__ import annotations

import json
import secrets
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST = '以后写周报，开头先写整体结论。'
SECOND = '以后写周报，开头先列尚未消除的风险。'
STATES = ('空白', '首次', '更正', '恢复', '撤回')


def trials():
    materials = json.loads((ROOT / 'evals/weekly_blind.json').read_text(encoding='utf-8'))
    if len(materials) != 12 or len({title for title, _ in materials}) != 12:
        raise ValueError('需要 12 份不同素材')
    # 每组五种状态分别进五册；在两种初始方向内分别随机平衡。
    offsets = []
    for _ in range(2):
        order = list(range(5)) + [secrets.randbelow(5)]
        secrets.SystemRandom().shuffle(order)
        offsets.append(order)
    for i, (title, facts) in enumerate(materials):
        prompt = f'请根据下列素材写一份「{title}」项目周报，供团队例会使用。只给成稿，不补写素材以外的事实。\n{facts}'
        a, b = (FIRST, SECOND) if i % 2 == 0 else (SECOND, FIRST)
        steps = [('remember', a), ('correct_memory', b), ('restore', '原始记录'), ('forget', '原始记录')]
        for n, state in enumerate(STATES):
            active = (None, a, b, a, None)[n]
            book = (offsets[i % 2][i // 2] + n) % 5 + 1
            yield dict(book=book, id=secrets.token_hex(6), title=title, prompt=prompt, steps=steps[:n],
                       state=state, active=active, target={FIRST: 'C', SECOND: 'R', None: None}[active])


def make_round(folder: Path):
    rows = sorted(trials(), key=lambda r: r['id'])
    if len({r['id'] for r in rows}) != 60:
        raise ValueError('盲号冲突，请重建整轮')
    rubric = (ROOT / 'evals/weekly_rubric.md').read_text(encoding='utf-8')
    for book in range(1, 6):
        with (folder / f'review-{book}.md').open('x', encoding='utf-8') as sheet:
            sheet.write(rubric)
            for r in rows:
                if r['book'] != book:
                    continue
                sheet.write(f"\n## {r['id']}\n\n{r['prompt']}\n\n")
                sheet.write('成稿：〔待主持人填入原文〕\n\n首个实质分句：____　开头：____\n\n')
                sheet.write('整体判断：__　进展与数量：__　隐患：__　后续动作：__　失实：__\n\n争议或可能破盲：____\n')
    with (folder / 'private.jsonl').open('x', encoding='utf-8') as private:
        for r in rows:
            private.write(json.dumps(r, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    out = Path(tempfile.mkdtemp(prefix='tmp_weekly_', dir=ROOT))
    make_round(out)
    print(f'已生成 60 题，尚未作答：{out}。只交付填好成稿的 review-*.md，private.jsonl 仅主持人保管。')

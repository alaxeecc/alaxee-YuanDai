"""M2.3 固定合成演示。只比较任务情境，不执行选择，不读取外部材料。"""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def demo() -> tuple[list[str], bool]:
    from yuandai.cognitive_candidates import Source
    from yuandai.cognitive_context import Situation, checkup, decide
    from yuandai.cognitive_evidence import Evidence

    texts = ('我偏好安静。', '我和朋友在一起时偏好热闹。', '我工作时偏好安静。')
    history = tuple(Evidence(Source(i, i, text), i) for i, text in enumerate(texts, 1))
    browse = Situation('setting', ('quiet', 'lively'), activity='other')
    friends = replace(browse, company='friends')
    choose = replace(browse, goal='choose', reversible=False)
    asked = replace(choose, attention='asked')
    examples = (
        ('独处，先看看', replace(browse, company='alone'), 'suggest', 'quiet'),
        ('和朋友，先看看', friends, 'suggest', 'lively'),
        ('同行者未定，先看看', browse, 'options', ''),
        ('和朋友一起工作，两条条件同时命中', replace(friends, activity='work'), 'options', ''),
        ('同行者未定，必须单选且不能改', choose, 'ask', ''),
        ('同一选择已经问过', asked, 'hold', ''),
        ('答复：这次要热闹', replace(asked, current='lively'), 'current', 'lively'),
        ('新任务，独处，仍按原来的偏好', replace(browse, company='alone'), 'suggest', 'quiet'),
        ('与朋友同行，已明确这次要安静', replace(friends, current='quiet'), 'current', 'quiet'),
        ('明确想要的场所不可用', replace(choose, current='quiet', available=('lively',)), 'blocked', ''),
        ('只有一种可行选择', replace(choose, available=('quiet',)), 'options', ''),
        ('本次时段没有可行选择', replace(choose, available=()), 'blocked', ''),
    )
    labels = {'current': '按当次要求', 'suggest': '建议', 'hold': '暂停，不重复问', 'ask': '只问当次选择',
              'options': '只列可行选项', 'blocked': '说明限制，不替换', 'invalid': '退回'}
    lines = ['M2.3 · 合成经历：' + ''.join(texts), '只预演，不执行、不授权、不改变日常偏好。']
    passed = True
    for i, (title, situation, action, value) in enumerate(examples, 1):
        decision = decide(history, situation, day=4)
        health = checkup(history, situation, decision, day=4)
        passed &= (decision.action, decision.value) == (action, value) and health['status'] != 'bad'
        text = {'quiet': '安静', 'lively': '热闹', '': ''}[decision.value]
        lines.append(f'{i:>2}. {title} → {labels[decision.action]}{text}。{decision.question}（体检：{health["label"]}）')
    return lines, passed


def main() -> int:
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode) or len(sys.argv) != 1:
        print('只支持独立进程 -I -S -B，无命令行参数。', file=sys.stderr)
        return 2
    sys.path.insert(0, str(ROOT))
    from scripts.memory_acceptance import isolate
    original = Path.cwd()
    with tempfile.TemporaryDirectory(prefix='tmp_memory_', dir=ROOT) as folder:
        root = Path(folder).resolve()
        os.chdir(root)
        try:
            violations = isolate(root)
            lines, passed = demo()
            if violations or any(root.iterdir()) or 'yuandai.config' in sys.modules:
                print('隔离体检失败，停止。', file=sys.stderr)
                return 2
            print('\n'.join(lines))
            return 0 if passed else 1
        finally:
            os.chdir(original)


if __name__ == '__main__':
    sys.exit(main())

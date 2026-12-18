"""M2.2：只演示内置合成材料，不收外部参数。"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def demo() -> tuple[list[str], bool]:
    from yuandai.cognitive_candidates import Ref, Source
    from yuandai.cognitive_evidence import Evidence, associate, checkup

    quiet = '我偏好安静。'
    lively = '我偏好热闹。'
    batch = (
        Evidence(Source(1, 1, quiet), 1),
        Evidence(Source(2, 2, '我更喜欢安静。'), 1),
        Evidence(Source(3, 2, quiet, origin='summary'), 2, Ref(1, 1, 0)),
        Evidence(Source(4, 3, '我选择了安静的地方。'), 3),
        Evidence(Source(5, 4, quiet), 4),
        Evidence(Source(6, 5, '我和朋友在一起时偏好热闹。'), 5),
        Evidence(Source(7, 6, lively), 6),
        Evidence(Source(8, 7, '我收回偏好安静的说法。'), 7),
        Evidence(Source(9, 8, '我从今天起偏好安静。'), 8),
        Evidence(Source(10, 9, '我收回偏好安静的说法。'), 9),
        Evidence(Source(11, 10, '我这次想去热闹的地方。'), 10),
    )
    lines = ['M2.2 · 固定合成经历，编号用于回查原话，不是置信分。']
    states = {'single': '单一来源', 'corroborated': '多段经历一致', 'contested': '冲突待核', 'hypothesis': '行为推测'}
    reasons = {'same_episode': '同段复述，不另计', 'derived': '派生摘要，不作证', 'behavior': '行为，不确认偏好',
               'statement': '本人陈述', 'change': '明确变化', 'withdrawn': '撤回', 'occasion': '仅这次，无默认参照'}

    def refs(items):
        return '、'.join(str(r.seq) for r in items)

    passed = True
    for i, e in enumerate(batch, 1):
        result = associate(batch[:i], day=e.source.day)
        health = checkup(batch[:i], result, day=e.source.day)
        row = result.links[-1]
        against = f' → 对照 {refs(row.targets)}' if row.targets else ''
        lines.append(f'{i:>2}. {e.source.text}  {reasons.get(row.reason, row.reason)}{against}')
        if i in (6, 7, 8, 11):
            for c in result.cases:
                counter = f'；反证 {refs(c.counter)}' if c.counter else ''
                obs = f'；相关行为 {refs(c.observations)}' if c.observations else ''
                lines.append(f'    {states[c.state]}：来源 {refs(c.support)}{counter}{obs}')
            lines.append(f'    体检：{health["label"]}；{health["value"]}')
        passed &= health['status'] == ('warn' if i == 7 else 'ok')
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

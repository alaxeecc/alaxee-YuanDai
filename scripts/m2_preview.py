"""M2.1 只读演示。只使用下面的合成经历，不接受文件、对话、配置或远程输入。"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

STORY = (
    '我平时偏好安静。',
    '这次我想去热闹的地方。',
    '我和朋友在一起时偏好热闹。',
    '我这次和朋友在一起时想去安静的地方。',
    '我最近越来越喜欢热闹。',
    '我今天感到疲惫。',
    '我选择了安静的地方。',
    '我朋友喜欢热闹。',
    '我可能喜欢热闹。',
    '我从明天起偏好热闹。',
    '我偏好热闹。',
    '之前你记反了，我偏好安静。',
    '我收回偏好安静的说法。',
    '我这次想去热闹的地方。',
    '我养了一只猫。',
)

_LABELS = {
    'new': '新候选', 'occasion': '仅这次', 'exception': '一次例外', 'conditional': '条件并存', 'scope': '补充日常范围',
    'trend': '趋势，未改变默认', 'state': '暂时状态', 'hypothesis': '行为推测，不当作本人偏好',
    'intention': '将来意向，日期不证明实现', 'change': '变化候选', 'correction': '纠错候选，质疑旧判断',
    'withdrawal': '指名撤回，不恢复更早的值', 'skipped': '跳过', 'conflict': '冲突待核',
    'unresolved': '对象待核', 'repeat': '与原说法相同', 'failed': '读取失败',
}


def demo() -> tuple[list[str], dict]:
    from yuandai.cognitive_candidates import Source, checkup, preview
    batch = tuple(Source(i, i, text) for i, text in enumerate(STORY, 1))
    report = preview(batch, day=len(batch))
    health = checkup(batch, report, day=len(batch))
    lines = ['M2.1 · 固定合成经历；仅为本次比较，不生成个人档案。']
    for f in report.findings:
        previous = '、'.join(f'第{r.seq}句' for r in f.against)
        note = f'；对照{previous}' if previous else ''
        if f.signal and f.signal.kind == 'fact':
            label = '事实候选'
        else:
            label = {'other_subject': '说的是别人', 'uncertain': '本人也未确定',
                     'intention_matched': '预告当天又明确陈述，提出变化候选'}.get(f.reason, _LABELS[f.relation])
        lines.append(f'{f.source.seq:>2}. {STORY[f.source.seq - 1]} → {label}{note}')
    lines.append(f'离线体检：{health["label"]}；{health["value"]}。')
    return lines, health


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
            lines, health = demo()
            if violations or any(root.iterdir()) or 'yuandai.config' in sys.modules:
                print('隔离体检失败，停止。', file=sys.stderr)
                return 2
            print('\n'.join(lines))
            return 0 if health['status'] == 'ok' else 1
        finally:
            os.chdir(original)


if __name__ == '__main__':
    sys.exit(main())

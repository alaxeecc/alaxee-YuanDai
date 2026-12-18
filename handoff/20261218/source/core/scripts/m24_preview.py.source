"""M2.4：固定合成故事。每次从头重放，不读聊天、不发问题。"""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def demo() -> tuple[list[str], bool]:
    from yuandai.cognitive_candidates import Source
    from yuandai.cognitive_context import Situation
    from yuandai.cognitive_evidence import Evidence
    from yuandai.task_context import Request, Turn, checkup, preview

    history = tuple(Evidence(Source(i, 1, text), i) for i, text in enumerate(
        ('我偏好安静。', '我和朋友在一起时偏好热闹。'), 1))
    browse = Situation('setting', ('quiet', 'lively'))
    choose = replace(browse, goal='choose', reversible=False)
    taste = Situation('taste', ('light', 'spicy'), goal='choose', impact='high')
    turns = []
    lines = ['M2.4 · 同一天的两顿饭。只预演，不下单、不写记忆。']
    labels = {'ask': '拟问', 'hold': '暂缓，不重复问', 'suggest': '建议', 'current': '当次选择',
              'options': '只列选项', 'blocked': '不可行，不替换', 'unresolved_task': '不沿用任务'}
    values = {'quiet': '安静', 'lively': '热闹', 'light': '清淡', 'spicy': '辛辣', '': ''}
    passed = True

    def add(text, reply=0, role='user', origin='original'):
        turns.append(Turn(Source(len(turns) + 1, 2, text, role=role, origin=origin), reply))
        return len(turns)

    def show(title, start, policy, expected, value='', day=2):
        nonlocal passed
        args = dict(day=day, request=Request(start, policy), history=history)
        scene = preview(tuple(turns), **args)
        health = checkup(tuple(turns), scene, **args)
        d = scene.decision
        actual = (d.action, d.value) if d else (scene.fault, '')
        passed &= actual == (expected, value) and health['status'] != 'bad'
        lines.append(f'{len(lines):>2}. {title} → {labels.get(actual[0], "异常")}{values[actual[1]]}。')
        return d.question if d else ''

    lunch = add('午饭选餐厅')
    add('和朋友一起')
    show('和朋友吃午饭，先看看', lunch, browse, 'suggest', 'lively')
    add('不对，同行还没定')
    show('同行改为未定', lunch, browse, 'options')
    question = show('午饭必须选，不能改', lunch, choose, 'ask')
    asked = add(question, lunch, 'assistant')
    show('问题已送达', lunch, choose, 'hold')
    dinner = add('晚饭选餐厅')
    add('安静', asked)
    show('另开晚饭，午饭的答复不串过来', dinner, choose, 'ask')
    add('回到午饭')
    show('切回午饭', lunch, choose, 'hold')
    add('热闹', asked, origin='reported')
    show('转述不算本人答复', lunch, choose, 'hold')
    add('安静', asked)
    show('本人明确回答午饭问题', lunch, choose, 'current', 'quiet')
    add('口味选清淡')
    add('改成辛辣')
    show('只改口味', lunch, taste, 'current', 'spicy')
    show('环境不受影响', lunch, choose, 'current', 'quiet')
    show('辛辣不可用', lunch, replace(taste, available=('light',)), 'blocked')
    add('撤回口味选择')
    show('撤回不恢复清淡', lunch, replace(taste, goal='browse'), 'options')
    add('这件事结束了')
    show('结束午饭，不自动切回晚饭', dinner, choose, 'unresolved_task')
    add('回到晚饭')
    show('明确回到晚饭，之前只是拟问', dinner, choose, 'ask')
    show('次日再看', dinner, choose, 'unresolved_task', day=3)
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

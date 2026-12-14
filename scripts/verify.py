"""推送前验证。UI 环境首次在 tests/e2e 下 npm install；人工验收截图。"""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def verify(ui: bool) -> None:
    steps = [['-m', 'pytest', '-q', 'tests'], ['tests/e2e/run_ui_check.py']]
    if ui:
        steps.append(['tests/e2e/run_isolated_layout.py', '--interaction-audit'])
        steps.append(['tests/e2e/run_ui_audit.py'])
    for args in steps:
        subprocess.run([sys.executable, *args], cwd=ROOT, check=True)
    print('请人工检查各尺寸截图与提醒。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ui', action='store_true', help='外观或布局变更，追加 UI 审计')
    verify(parser.parse_args().ui)

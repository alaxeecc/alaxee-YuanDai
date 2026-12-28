"""三条产品主线的合成回归抽样。复用既有断言和隔离，不对模型打分。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 每项一个完整 pytest nodeid，参数变体不能靠总数相互抵消。
SCENARIOS = {
    '认识你': (
        'test_memory_exam.py::test_select_episodes_keeps_recent_and_relevant',
        'test_memory_prompt_history.py::test_successive_corrections_and_reopening_a_chat_with_cached_requirements',
        'test_memory_scope.py::test_same_snapshot_switch_negate_resume_and_audit',
        'test_dialog_focus.py::test_switch_and_explicit_return_do_not_transfer_option_numbers',
        'test_share.py::test_blocked_reasons',
    ),
    '能帮你': (
        'test_memory_prompt_history.py::test_resume_does_not_replay_old_requirements_or_invent_a_new_recall[withdrawn]',
        'test_tasks.py::test_interrupted_read_only_call_is_redone',
        'test_tasks.py::test_interrupted_side_effect_call_is_not_redone',
        'test_tasks.py::test_objective_check_catches_file_changed_after_write',
    ),
    '在成长': (
        'test_evolve.py::test_unverified_turns_do_not_inflate_scores_or_model_recommendations',
        'test_evolve.py::test_study_rejects_a_lesson_that_breaks_what_she_could_do',
        'test_evolve.py::test_study_daily_cap_and_undo',
    ),
}


def run(root: Path) -> int:
    sys.path.insert(0, str(ROOT))
    from scripts.memory_acceptance import DeliveryCount, isolate

    violations = isolate(root)
    import pytest

    class Checks(DeliveryCount):
        @pytest.fixture
        def tmp_path(self):
            # 与隔离记忆验收一致：不用会在父目录创建链接的默认 tmp_path。
            with tempfile.TemporaryDirectory(dir=root) as path:
                yield Path(path)

        def pytest_runtest_logreport(self, report):
            if hasattr(report, 'wasxfail'):
                self.skipped.add(report.nodeid)
            super().pytest_runtest_logreport(report)

    checks = Checks()
    targets = [f'tests/{case}' for cases in SCENARIOS.values() for case in cases]
    if not all(SCENARIOS.values()) or len(set(targets)) != len(targets):
        raise ValueError('场景组为空或用例重复')
    code = pytest.main([
        '-q', '-rs', '--tb=short', '--noconftest', '-p', 'no:cacheprovider', '-p', 'no:logging',
        '-p', 'no:tmpdir', '-c', str(ROOT / 'pytest.ini'), *(str(ROOT / case) for case in targets),
    ], plugins=[checks])
    if violations:
        print('越界记录：', sorted(set(violations)), file=sys.stderr)
        return 2
    if code or checks.skipped or checks.passed != set(targets):
        print('未通过、跳过或清单不符：', sorted(checks.skipped | (checks.passed ^ set(targets))), file=sys.stderr)
        return int(code) or 1
    for name, cases in SCENARIOS.items():
        print(f'{name} {len(cases)}/{len(cases)}')
    print('合成回归通过，零跳过；未测真实回答、服务或长期效果。')
    return 0


if __name__ == '__main__':
    if not sys.flags.isolated or len(sys.argv) != 1:
        sys.exit('请运行 python -I -B -X utf8 tests/outcome_smoke.py')
    with tempfile.TemporaryDirectory(prefix='tmp_outcome_', dir=ROOT) as folder:
        os.chdir(folder)
        try:
            sys.exit(run(Path(folder).resolve()))
        finally:
            os.chdir(ROOT)

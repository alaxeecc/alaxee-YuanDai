"""独立进程入口：只跑合成记忆场景，不启动服务、不连接任何端口。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def guard(root: Path, violations: list[str], *, weekly_readonly: bool = False):
    """Python 审计钩子。即使被测代码吞掉异常，整轮仍然失败。不是 OS 沙箱。"""
    def deny(event):
        violations.append(event)
        raise PermissionError(f"offline memory check: {event}")

    def check(event, args):
        if event in {"socket.__new__", "socket.connect", "socket.bind", "socket.sendto",
                     "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
                     "socket.getnameinfo", "subprocess.Popen", "os.system", "os.startfile",
                     "os.posix_spawn", "os.exec", "os.spawn", "os.symlink", "os.link"}:
            deny(event)
        if event == "open":
            name, _, flags = args
            if isinstance(name, int):
                return
            path = Path(os.fsdecode(name))
            if path.name.lower().startswith('.env') or path.name.lower() == 'settings.local.yaml':
                deny('private config')
            if path.name.lower() in {'facts.jsonl', 'chat_history.jsonl'} and not path.resolve().is_relative_to(root):
                deny('private memory')
            if weekly_readonly and path.name.lower() == 'facts.jsonl':
                deny('weekly memory store')
            if not flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
                return
            paths = [path]
        elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.chmod", "os.truncate"}:
            paths = args[:2] if event == "os.rename" else args[:1]
        else:
            return
        for path in paths:
            if isinstance(path, int):
                continue
            target = Path(os.fsdecode(path)).resolve()
            if weekly_readonly and target.name.lower() == 'facts.jsonl':
                deny('weekly memory store')  # 包含临时文件原子替换。
            if not target.is_relative_to(root):
                deny(f"{event} outside fixture")
    return check


# 第一阶段正式入口，不依赖未接入的 M2 研究链和 M1 独立试验台。
REGRESSIONS = [
    'test_memory.py::test_weekly_preference_survives_fresh_agents_and_corrections',
    'test_memory.py::test_context_blocks_false_preferences_in_both_paths',
    'test_memory.py::test_memory_history_traces_multiple_changes',
    'test_memory_dates.py',
    'test_turn_memory.py',
    'test_dialog_focus.py',
    'test_did.py::test_next_turn_sees_what_the_last_turn_really_did',
    'test_conversation.py',
    'test_core_stages.py::test_each_task_records_one_ledger_before_the_task_ends',
    'test_core_stages.py::test_a_stopped_then_resumed_task_gets_a_second_ledger',
    'test_memory_prefetch.py::test_chat_entry_kicks_prefetch',
    'test_turn_semantics.py',
    'test_model_errors.py::test_pacer_spaces_calls_after_rate_limit_and_relaxes',
    'test_model_errors.py::test_rate_limit_is_retried_then_succeeds',
    'test_model_errors.py::test_streaming_hands_over_text_as_it_is_written_and_assembles_tool_calls',
    'test_router.py::test_each_step_records_the_real_model_and_grade',
    'test_checkup.py::test_agent_writes_memory_ledger',
    'test_checkup.py::test_healthy_day_is_ok',
    'test_checkup.py::test_memory_read_failure_is_not_silent',
    'test_tasks.py::test_task_has_id_ordered_events_and_meta',
    'test_tasks.py::test_stopped_task_can_be_resumed',
    'test_dates_and_asks.py::test_turn_log_records_the_limit_and_going_over_is_noticed_by_herself',
    'test_memory_core.py::test_guess_cannot_become_a_request_or_limit_even_with_a_stale_index',
    'test_memory_core.py::test_requests_to_her_are_marked_and_old_core_items_rejudged',
    'test_memory_core.py::test_agent_puts_core_memories_into_every_prompt',
    'test_memory_core.py::test_follow_up_questions_use_the_previous_message',
    'test_memory.py::test_lessons_go_into_prompt_in_their_own_section',
    'test_memory_prefetch.py::test_prefetch_and_recall_share_one_embed_call',
    'test_guards.py::test_prompt_and_tool_text_stay_under_baseline',
    'test_memory_exam.py::test_crowd_keeps_his_requests_apart_from_other_likes',
    'test_memory_exam.py::test_prompt_separates_outdated_from_denied_and_lists_episodes',
    'test_memory_newest.py::test_restore_on_a_correction_chain_survives_reopen_and_replay',
]


class DeliveryCount:
    # pytest 默认把跳过也视为成功；验收不允许缺题。
    def __init__(self):
        self.passed = set()
        self.skipped = set()

    def pytest_runtest_logreport(self, report):
        if report.skipped:
            self.skipped.add(report.nodeid)
        if report.when == 'call' and report.passed:
            self.passed.add(report.nodeid)


def isolate(root: Path, *, weekly_readonly: bool = False) -> list[str]:
    """只供新进程使用；调用方在退出前也要检查被吞掉的越界。"""
    # config 在 import 时就会定位数据，必须先设目录；不继承密钥、代理或 pytest 插件。
    if 'yuandai.config' in sys.modules:
        raise RuntimeError('必须使用新 Python 进程')
    for key in list(os.environ):
        if key.upper() not in {'SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'LANG', 'LC_ALL'}:
            del os.environ[key]
    for key in ('HOME', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'TEMP', 'TMP', 'TMPDIR'):
        os.environ[key] = str(root)
    os.environ.update(YUANDAI_HOME=str(root / 'home'), YUANDAI_BACKUP_DIR=str(root / 'backup'),
                      YUANDAI_NO_PY_HOOK='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
                      AUDIT_HARNESS_ACTIVE='1')
    tempfile.tempdir = str(root)
    sys.dont_write_bytecode = True
    violations = []
    sys.addaudithook(guard(root, violations, weekly_readonly=weekly_readonly))
    return violations


def run(root: Path, weekly_round: str | None = None, *, weekly_readonly: bool = False) -> int:
    violations = isolate(root, weekly_readonly=weekly_readonly)
    # 只发审计事件，不真正发起网络请求或启动进程。
    probes = [
        ('socket.connect', (), 'socket.connect'),
        ('socket.getaddrinfo', (), 'socket.getaddrinfo'),
        ('subprocess.Popen', (), 'subprocess.Popen'),
        ('open', (str(root / '.env'), 'r', os.O_RDONLY), 'private config'),
        ('open', (str(ROOT / 'facts.jsonl'), 'r', os.O_RDONLY), 'private memory'),
        ('open', (str(ROOT / 'probe'), 'w', os.O_WRONLY), 'open outside fixture'),
    ]
    if weekly_readonly:
        probes.append(('open', (str(root / 'facts.jsonl'), 'r', os.O_RDONLY), 'weekly memory store'))
    for event, args, expected in probes:
        try:
            sys.audit(event, *args)
        except PermissionError:
            if violations != [expected]:
                return 2
            violations.clear()
        else:
            return 2
    sys.path.insert(0, str(ROOT))
    import pytest
    if weekly_round:
        from scripts.weekly_score import round_folder, load_round
        folder = round_folder(weekly_round)
        load_round(folder)
        os.environ['YUANDAI_WEEKLY_FIXTURE'] = folder.name
        print(f'本轮盲号：{folder.name}（仅回放输入，不读成稿）', flush=True)

    class IsolatedPaths:
        # pytest 的默认 tmp_path 会尝试建 current 链接；只替换独立入口里的夹具。
        @pytest.fixture
        def tmp_path(self):
            with tempfile.TemporaryDirectory(prefix='case-', dir=root) as path:
                yield Path(path)

    from yuandai import config
    from yuandai.net import NET
    if config.DATA_DIR.resolve() != root / 'home' / 'data':
        raise RuntimeError('数据目录未隔离')
    NET.configure(mode='off')  # 只关代理发现；真正的网络限制是上面的钩子。
    NET.locked = True
    print('隔离体检：临时数据 / 禁用网络和子进程 / MockLLM；真实回答遵循：未测', flush=True)
    count = DeliveryCount()
    if weekly_readonly:
        print('周报只读快照、更正分区与偏好适用范围：不运行记忆写入回归', flush=True)
        targets = ['test_memory_isolation.py', 'test_weekly_blind.py::test_blind_round',
                   'test_weekly_blind.py::test_weekly_snapshot', 'test_weekly_blind.py::test_weekly_wrong_prompt_id',
                   'test_weekly_score.py']
    else:
        targets = ['test_memory_acceptance.py', 'test_memory_isolation.py', 'test_weekly_blind.py',
                   'test_weekly_score.py', *REGRESSIONS]
    targets.extend(['test_agent_grants_local.py', 'test_memory_prompt_history.py', 'test_memory_scope.py'])
    code = pytest.main([
        '-q', '--noconftest', '-p', 'no:cacheprovider', '-p', 'no:logging', '-p', 'no:tmpdir',
        '--tb=short', '-c', str(ROOT / 'pytest.ini'),
        *(str(ROOT / 'tests' / name) for name in targets),
    ], plugins=[count, IsolatedPaths()])
    if violations:
        print('隔离体检失败：', sorted(set(violations)), file=sys.stderr)
        return 2
    delivered = sum('test_memory_acceptance.py::test_memory_delivery[' in key for key in count.passed)
    weekly = sum('test_weekly_blind.py::test_weekly_input[' in key for key in count.passed)
    snapshots = sum('test_weekly_blind.py::test_weekly_snapshot[' in key for key in count.passed)
    required = 0 if weekly_readonly else 60
    summary = f'周报只读快照 {snapshots}/60'
    if not weekly_readonly:
        summary += f'，合成场景 {delivered}/60，周报写入回放 {weekly}/60'
    curriculum_skips = [node for node in count.skipped
                        if 'test_agent_grants_local.py' not in node]
    if not code and (delivered != required or weekly != required or snapshots != 60 or curriculum_skips):
        print(f'验收不完整：{summary}，跳过 {len(curriculum_skips)} 项；'
              f'本地授权隔离专项环境跳过 {len(count.skipped) - len(curriculum_skips)} 项', file=sys.stderr)
        return 1
    if not code:
        other = len(count.passed) - delivered - weekly - snapshots
        print(f'隔离体检通过：{summary}，另 {other} 项检查；'
              f'本地授权隔离专项环境跳过 {len(count.skipped)} 项，无越界记录。')
    return int(code)


if __name__ == '__main__':
    if not sys.flags.isolated:
        sys.exit('请单独运行 python -I -B -X utf8 scripts/memory_acceptance.py')
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--weekly-readonly', action='store_true', help='仅周报只读快照、更正分区、偏好范围、隔离与评分检查')
    parser.add_argument('weekly_round', nargs='?')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='tmp_memory_', dir=ROOT) as folder:
        os.chdir(folder)
        try:
            result = run(Path(folder).resolve(), args.weekly_round, weekly_readonly=args.weekly_readonly)
        finally:
            os.chdir(ROOT)
    sys.exit(result)

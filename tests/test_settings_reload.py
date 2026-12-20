"""用受控的抢锁顺序测试换实例，不启动服务、不登录、不读设置文件。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from yuandai import server


@pytest.fixture
def state(monkeypatch):
    st = server.AppState.__new__(server.AppState)
    st.lock = threading.Lock()
    st.busy = st.reload_pending = False
    st._reload_mcp_pending = False
    st.after_turn = []
    st.agent, st.settings = object(), object()
    st.load = Mock(return_value=object())
    st.extensions = SimpleNamespace(mcp=Mock())
    st.calls = []

    def reload():
        st.calls.append((st.busy, st.lock.locked()))
        st.agent = object()

    st.reload = reload
    monkeypatch.setattr(server.diag, 'report_exc', Mock())
    # 只替换 server 持有的引用；旧实现的半小时轮询也能立即跑完。
    monkeypatch.setattr(server, 'time', SimpleNamespace(sleep=Mock(), time=time.time))
    workers = []

    def worker(**kw):
        thread = threading.Thread(**kw)
        workers.append(thread)
        return thread

    monkeypatch.setattr(server, 'threading', SimpleNamespace(Thread=worker, Lock=threading.Lock))

    def restore(*names):
        st._settings_restored(list(names))
        thread = workers.pop()
        thread.join(timeout=3)
        assert not thread.is_alive()

    st.restore = restore
    st.workers = workers
    return st


def assert_unlocked(st):
    assert not st.lock.locked()  # 回调可能等网络，不能占着对话锁


class TurnWinsLock:
    """在恢复线程第一次拿锁前插入新对话，精确命中锁外判闲的窗口。"""
    def __init__(self, st):
        self.st = st
        self.lock = st.lock
        self.locked = self.lock.locked

    def __enter__(self):
        self.lock.acquire()
        self.st.busy = True
        self.st.lock = self.lock

    def __exit__(self, *args):
        self.lock.release()


@pytest.mark.parametrize('long_turn', [False, True])
def test_restore_never_swaps_a_live_agent(state, long_turn):
    st = state
    agent, settings = st.agent, st.settings
    if long_turn:
        st.busy = True
    else:
        st.lock = TurnWinsLock(st)
    st.restore('env')
    assert st.calls == [] and st.agent is agent and st.settings is settings
    assert st.reload_pending
    server.time.sleep.assert_not_called()
    st.load.assert_not_called()
    st.extensions.mcp.reload.assert_not_called()
    st.turn_over()  # 上一轮刚收尾、下一轮已开口
    assert st.calls == [] and st.reload_pending
    st.busy = False
    st.turn_over()
    st.turn_over()
    assert st.calls == [(False, True)] and st.agent is not agent and not st.reload_pending
    st.extensions.mcp.reload.assert_called_once_with(wait=False, force=True)


@pytest.mark.parametrize('name', ['settings', 'mcp', 'platforms', 'env'])
def test_idle_restore_only_reconnects_affected_services(state, name):
    state.restore(name)
    assert state.calls == [(False, True)] and not state.reload_pending
    if name == 'settings':
        state.extensions.mcp.reload.assert_not_called()
    else:
        state.extensions.mcp.reload.assert_called_once_with(wait=False, force=True)


@pytest.mark.parametrize('local_first', [True, False])
def test_local_and_cloud_changes_are_applied_once(state, local_first):
    st = state
    agent = st.agent
    st.busy = True
    st.restore('mcp')
    assert st.apply_settings() is False and st.settings is st.load.return_value
    st.restore('settings')
    assert st.agent is agent and not st.calls
    st.extensions.mcp.reload.assert_not_called()
    st.busy = False
    if local_first:  # 轮末补办之前，手动设置先拿到锁
        assert st.apply_settings() is True
    st.turn_over()
    assert st.calls == [(False, True)] and not st.reload_pending
    st.extensions.mcp.reload.assert_called_once_with(wait=False, force=True)


def test_failed_reload_keeps_pending_and_does_not_block_after_turn_jobs(state):
    st = state
    st.busy = True
    st.restore('env')
    job = Mock()
    st.after_turn.append(job)
    st.busy = False
    reload, st.reload = st.reload, Mock(side_effect=ValueError('invalid settings'))
    st.turn_over()
    server.diag.report_exc.assert_called_once()
    job.assert_called_once_with()
    assert st.reload_pending
    st.extensions.mcp.reload.assert_not_called()
    st.reload = reload
    st.turn_over()
    assert st.calls == [(False, True)] and not st.reload_pending
    st.extensions.mcp.reload.assert_called_once_with(wait=False, force=True)
    job.assert_called_once_with()


def test_failed_reconnect_retries_only_mcp_when_idle(state, monkeypatch):
    st = state
    fallback = Mock()
    monkeypatch.setattr(server.checkup, 'fell_back', fallback)
    reconnect = st.extensions.mcp.reload
    reconnect.side_effect = [RuntimeError('private details'), None]
    st.restore('platforms')
    fallback.assert_called_once_with('settings_mcp_reload', 'RuntimeError')
    assert not st.reload_pending and reconnect.call_count == 1
    st.busy = True
    st.turn_over()
    assert reconnect.call_count == 1
    st.busy = False
    st.turn_over()
    st.turn_over()
    assert reconnect.call_count == 2 and st.calls == [(False, True)]


def test_failed_preview_preserves_current_settings_and_pending_reload(state, monkeypatch):
    st = state
    st.busy = True
    settings = st.settings
    fallback = Mock()
    monkeypatch.setattr(server.checkup, 'fell_back', fallback)
    st.load.side_effect = ValueError('private details')
    assert st.apply_settings() is False
    assert st.settings is settings and st.reload_pending and not st.calls
    fallback.assert_called_once_with('settings_preview', 'ValueError')
    st.busy = False
    st.turn_over()
    assert st.calls == [(False, True)] and not st.reload_pending


def test_chat_add_still_reaches_the_agent_finishing_this_turn(state, monkeypatch):
    from yuandai.agent import RunResult

    st = state
    st.settings = SimpleNamespace(data_dir=Path('unused'))
    st.stop_event = threading.Event()
    st.world_hub = st.brain = st.patience = None
    st.note_user, st.save_session, st.describe_stickers = Mock(), Mock(), Mock()
    st.face, st.keeper = Mock(), Mock()
    answering = st.agent = server.Agent.__new__(server.Agent)
    answering._added_lock, answering._added = threading.Lock(), []
    answering.now = lambda: 1.0
    answering.log_turn = Mock()
    started, finish = threading.Event(), threading.Event()

    def answer(*args, **kwargs):
        started.set()
        assert finish.wait(timeout=5)
        return RunResult('答完了')

    answering.chat = answer
    # 只取流内容，不启 HTTP；从真实聊天线程读到 done，核对没来得及消费的补充。
    monkeypatch.setattr(server, 'StreamingResponse', lambda content, **kw: content)
    app = server.create_app(st)
    chat = next(r.endpoint for r in app.routes if r.path == '/api/chat')
    add = next(r.endpoint for r in app.routes if r.path == '/api/chat/add')
    stream = chat(server.ChatIn(message='先说一句'))
    thread = st.workers.pop()
    try:
        assert started.wait(timeout=3)
        st.restore('settings')
        assert st.agent is answering and st.reload_pending
        assert add(server.ChatIn(message='再补充一句')) == {'ok': True}
    finally:
        finish.set()
        thread.join(timeout=3)
    assert not thread.is_alive() and not st.busy
    done, = [json.loads(line.removeprefix('data: ')) for line in stream]
    assert done['answer'] == '答完了' and done['unread'] == ['再补充一句']
    assert st.calls == [(False, True)] and st.agent is not answering


@pytest.mark.parametrize('entry', ['text', 'voice', 'listen_error', 'carry', 'save_error'])
def test_first_idle_lock_already_sees_new_agent(state, monkeypatch, entry):
    import sys
    from yuandai.agent import RunResult

    st = state
    st.settings = SimpleNamespace(data_dir=Path('unused'))
    st.stop_event = threading.Event()
    st.world_hub = st.brain = st.patience = st._turn = None
    st.note_user, st.describe_stickers, st.face, st.keeper = Mock(), Mock(), Mock(), Mock()
    old = st.agent = Mock()
    old.chat.return_value = old.resume.return_value = RunResult('完成')
    old._left_unread.return_value = []
    monkeypatch.setattr(server, 'StreamingResponse', lambda content, **kw: content)
    # 只换掉可选的音视频管道，实际执行服务端的接听、挂断、文字入口。
    monkeypatch.setitem(sys.modules, 'yuandai.voice_pipeline', SimpleNamespace(Brain=SimpleNamespace, BrainBusy=ValueError))
    app = server.create_app(st)
    brain = app.state.make_voice_brain()
    talk = app.state.voice_talk
    chat = next(r.endpoint for r in app.routes if r.path == '/api/chat')
    observations = []
    lock = st.lock

    class ObserveRelease:
        locked = lock.locked

        def __enter__(self):
            lock.acquire()
            self.was_busy = st.busy

        def __exit__(self, *args):
            if self.was_busy and not st.busy:
                observations.append((st.agent, st.reload_pending, talk['owned'], st.active_job))
            lock.release()

    st.lock = ObserveRelease()
    saved = []

    def save():
        saved.append((st.busy, st.agent))
        if entry == 'save_error':
            raise OSError('write failed')

    def listen(*a, **kw):
        if entry == 'listen_error':
            raise RuntimeError('listen failed')
        return {'changed': False}

    st.voice_listen, st.save_session = listen, save
    st.reload_pending = True
    job = Mock(side_effect=lambda: assert_unlocked(st))
    st.after_turn.append(job)
    if entry == 'carry':
        talk['task'] = 't1'
        brain.stop()
    elif entry == 'listen_error':
        with pytest.raises(RuntimeError, match='listen failed'):
            brain.run('打开', Mock())
    elif entry == 'voice':
        assert brain.run('打开', Mock()) == '完成'
    else:
        stream = chat(server.ChatIn(message='打开'))
    for worker in st.workers:
        worker.join(timeout=3)
        assert not worker.is_alive()
    assert saved == [(True, old)] and st.agent is not old
    assert observations == [(st.agent, False, False, None)]
    assert not st.busy and not st.active_task_id and not st.taking_added
    assert st.calls == [(False, True)]
    job.assert_called_once_with()
    if entry == 'carry':
        old.resume.assert_called_once()
    if entry == 'save_error':
        server.diag.report_exc.assert_called_once_with('对话收尾保存')
    if entry == 'listen_error':
        old.chat.assert_not_called()
        st.agent = Mock()
        st.agent.chat.return_value = RunResult('完成')
        st.agent._left_unread.return_value = []
        stream = chat(server.ChatIn(message='改打字'))
    if entry in ('text', 'save_error', 'listen_error'):
        assert '完成' in ''.join(stream)


def test_failed_thread_start_releases_claim(state, monkeypatch):
    state.settings = SimpleNamespace(data_dir=Path('unused'))
    state.stop_event = threading.Event()
    app = server.create_app(state)
    chat = next(r.endpoint for r in app.routes if r.path == '/api/chat')
    monkeypatch.setattr(server.threading, 'Thread', Mock(return_value=Mock(start=Mock(side_effect=RuntimeError('start')))))
    with pytest.raises(RuntimeError, match='start'):
        chat(server.ChatIn(message='打开'))
    assert not state.busy and not state.taking_added and state.active_job is None


def test_stale_finish_cannot_release_another_turn(state):
    state.stop_event = threading.Event()
    first = state.claim_turn()
    state.turn_over(first)
    second = state.claim_turn(taking_added=True)
    assert state.claim_turn() is None
    state.turn_over(first)
    assert state.busy and state.active_job is second and state.taking_added
    state.turn_over(second)


def test_first_login_losing_lock_does_not_migrate_or_reload(state, monkeypatch):
    from fastapi import HTTPException
    from yuandai.api import memory

    st = state
    st.pi = Mock(migrated=False)
    st.pi.sign_out.side_effect = lambda: assert_unlocked(st)
    service = Mock()
    monkeypatch.setattr(memory.pc, 'CloudMemoryService', service)
    login = next(r.endpoint for r in memory.build(st).routes if r.path == '/api/pi/login')
    st.lock = TurnWinsLock(st)
    with pytest.raises(HTTPException) as error:
        login(SimpleNamespace(email='test@example.invalid', password='fake'))
    assert error.value.status_code == 409
    service.assert_not_called()
    assert not st.calls
    st.pi.sign_out.assert_called_once_with()
    st.pi.sync_settings_now.assert_not_called()


def test_migrated_login_during_chat_keeps_agent_and_wakes_sync(state, monkeypatch):
    from yuandai.api import memory

    st = state
    st.busy = True
    answering = st.agent
    st.pi = Mock(migrated=True, sync=True, settings=None)
    st.pi.status.return_value = {'signed_in': True}
    st.memory = Mock()
    service = Mock()
    monkeypatch.setattr(memory.pc, 'CloudMemoryService', service)
    login = next(r.endpoint for r in memory.build(st).routes if r.path == '/api/pi/login')
    result = login(SimpleNamespace(email='test@example.invalid', password='fake'))
    assert result['signed_in'] and result['migrated_now'] is None
    assert st.agent is answering and not st.calls
    service.assert_not_called()
    st.pi.sign_out.assert_not_called()
    st.memory.wake.set.assert_called_once_with()
    st.pi.sync_settings_now.assert_called_once_with()


def test_first_login_when_idle_migrates_and_reloads_under_same_lock(state, monkeypatch):
    from yuandai.api import memory

    st = state
    st.pi = Mock(migrated=False, settings=None)
    st.pi.status.return_value = {'signed_in': True}
    st.pi.sync_settings_now.side_effect = lambda: assert_unlocked(st)
    st.settings = SimpleNamespace(memory_file=object())
    service = Mock()

    def migrate(source):
        assert source is st.settings.memory_file
        assert st.lock.locked() and not st.busy and not st.calls
        return {'memories': 0}

    service.return_value.migrate_from.side_effect = migrate
    monkeypatch.setattr(memory.pc, 'CloudMemoryService', service)
    login = next(r.endpoint for r in memory.build(st).routes if r.path == '/api/pi/login')
    result = login(SimpleNamespace(email='test@example.invalid', password='fake'))
    assert result['migrated_now'] == {'memories': 0} and result['signed_in']
    assert st.calls == [(False, True)]
    st.pi.sign_out.assert_not_called()
    st.pi.sync_settings_now.assert_called_once_with()

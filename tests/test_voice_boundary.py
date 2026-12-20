"""Deterministic handoff at task checkpoints. No audio, network, model or real data."""
import asyncio
import json
import sys
import threading
from types import SimpleNamespace as NS

import pytest
from test_voice import env  # noqa: F401
from yuandai import server, voice as vc
from yuandai.models import MockLLM


class BrainBusy(Exception):
    pass


class Handler:
    def __init__(self):
        self._pcs_map = {}
        self.closed = 0

    async def handle_web_request(self, request, ready):
        pc = object()
        await ready(pc)
        self._pcs_map['pc'] = pc
        return {'sdp': 'fixture-sdp', 'pc_id': 'pc'}

    async def close(self):
        self.closed += 1
        self._pcs_map.clear()


class Rig:
    def __init__(self, env, patch):
        self.st, self.app = env['state'], env['app']
        self.client = env['client']
        self.chat_id = self.st.chat_id
        self.calls = self.st.in_call.__self__
        self.talk = self.app.state.voice_talk
        self.st.agent.llm = MockLLM([{'role': 'assistant', 'content': '已完成。', 'tool_calls': []}] * 4)
        patch.setattr(vc, 'sdp_candidates', lambda sdp: sdp == 'fixture-sdp')
        patch.setattr(server.diag, 'event', lambda *a, **kw: None)
        self.results, self.errors, self.events, self.tasks, self.logs = {}, [], [], [], []
        self.threads, self.carries = [], []
        self.ready, self.release = {}, {}
        self.thread_start_failure = False
        original_record = self.st.record_active_task
        original_log = self.st.agent.log_turn

        def record(step):
            original_record(step)
            if step.kind == 'task':
                self.tasks.append((step.data['task_id'], bool(step.data['resumed'])))
                self.pause('task-' + str(len(self.tasks)))

        def log(text, answer, result):
            self.logs.append((result.task_id, result.status))
            original_log(text, answer, result)

        def thread(*a, **kw):
            if kw.get('name') != 'voice-carry-on':
                return threading.Thread(*a, **kw)
            if self.thread_start_failure:
                def fail():
                    raise RuntimeError('synthetic thread failure')
                return NS(start=fail)
            work = kw.pop('target')
            number = len(self.carries) + 1
            def run():
                self.pause('start-' + str(number))
                work()
            t = threading.Thread(*a, target=lambda: self.safe(run), **kw)
            self.carries.append(t)
            self.threads.append(t)
            return t

        patch.setattr(self.st, 'record_active_task', record)
        patch.setattr(self.st.agent, 'log_turn', log)
        patch.setattr(server, 'threading', NS(**{**vars(threading), 'Thread': thread}))

    def safe(self, fn):
        try:
            fn()
        except BaseException as exc:
            self.errors.append(exc)

    def block(self, *names):
        for name in names:
            self.ready[name], self.release[name] = threading.Event(), threading.Event()

    def pause(self, name):
        if name in self.ready:
            self.ready[name].set()
            if not self.release[name].wait(6):
                self.errors.append(TimeoutError('gate ' + name))

    def wait(self, name):
        assert self.ready[name].wait(3), (name, self.errors)

    def go(self, name):
        self.release[name].set()

    def join(self, thread):
        thread.join(4)
        assert not thread.is_alive(), thread.name
        assert not self.errors, self.errors

    def route(self, path):
        return next(r.endpoint for r in self.app.routes if getattr(r, 'path', None) == path)

    def dial(self):
        def start(call, pc):
            call.brain = self.app.state.make_voice_brain(call)
        ticket = self.calls.issue()
        known = self.calls.claim(ticket, None)
        assert known is None
        asyncio.run(self.calls.offer(ticket, known, Handler, NS(sdp='input'), start))
        call = self.calls.current
        assert call.ticket == ticket and self.st.in_call()
        return call

    def say(self, call, name='first'):
        text = '请写一句问候。' if name == 'first' else '改成早上好。'
        def run():
            self.results[name] = call.brain.run(text, self.events.append)
        th = threading.Thread(target=lambda: self.safe(run), name=name, daemon=True)
        self.threads.append(th)
        th.start()
        return th

    def hang(self, call):
        fn = self.route('/api/voice/hangup')
        resp = asyncio.run(fn(server.HangupIn(by='button', call_id=call.ticket)))
        assert resp['ok'] and call.closed and call.handler.closed == 1
        call.brain.stop()  # pipe finally, same call
        return resp['working']

    def interrupted(self, hang_first=False):
        self.block('task-1')
        c = self.dial()
        t = self.say(c)
        self.wait('task-1')
        assert self.st.busy and self.talk['owned'] and self.st.active_task_id
        c.brain.interject()
        assert self.st.stop_event.is_set()
        if hang_first:
            assert self.hang(c)
        self.go('task-1')
        self.join(t)
        assert self.results['first'] == ''
        if not hang_first:
            assert self.talk['task'] == self.tasks[0][0] and not self.st.busy
            assert not self.hang(c)
        return c

    def check(self, case, runs, interjections):
        for th in self.threads:
            self.join(th)
        tid = self.tasks[0][0]
        meta = self.st.tasks.meta(tid)
        events = [ev['type'] for ev in self.st.tasks.events(tid)]
        desc = dict(case=case, state=meta['status'], runs=meta['runs'], workers=len(self.carries),
                    pending=bool(self.talk['task']), ids=len(set(k for k, _ in self.tasks)),
                    resumed=[res for _, res in self.tasks], logged=[s for _, s in self.logs],
                    stopped=events.count('task.stopped'), edits=events.count('task.interjected'),
                    answers=events.count('task.completed'), model=len(self.st.agent.llm.calls),
                    busy=self.st.busy, owned=self.talk['owned'])
        print('handoff', json.dumps(desc))
        assert not self.st.busy and not self.talk['owned'] and self.st.active_job is None
        assert not self.st.active_task_id and not self.talk['task']
        assert len(self.st.tasks.list(limit=10)) == 1
        assert meta['status'] == 'completed' and meta['runs'] == runs
        assert self.tasks == [(tid, False)] + [(tid, True)] * (runs-1)
        assert self.logs == [(tid, 'completed')]
        assert events.count('task.stopped') == runs-1 and events.count('task.completed') == 1
        assert events.count('task.interjected') == interjections and 'tool.called' not in events
        assert len(self.st.agent.llm.calls) == 1 and len(self.st.agent.history) == 2
        assert self.st.agent.history[-1]['task_id'] == tid
        assert self.st.agent.history[-1]['content'] == '已完成。'
        assert self.chat_id and self.st.chat_id == self.chat_id
        saved = self.st.chats.read(self.chat_id)['messages']
        assert [m['task_id'] for m in saved if m['role'] == 'assistant'] == [tid]
        assert saved[-1]['content'] == '已完成。'
        if interjections:
            assert '改成早上好' in self.st.agent.history[-2]['content']
            assert '改成早上好' in self.st.agent.llm.calls[0][-1]['content']


@pytest.fixture
def rig(env, monkeypatch):
    # 只替换可选的媒体管道；交接使用正式的 Agent、任务记录、前台锁和 HTTP 路由。
    monkeypatch.setitem(sys.modules, 'yuandai.voice_pipeline', NS(Brain=NS, BrainBusy=BrainBusy))
    rig = Rig(env, monkeypatch)
    try:
        yield rig
    finally:
        for gate in rig.release.values():
            gate.set()
        for th in rig.threads:
            th.join(4)
        assert not any(th.is_alive() for th in rig.threads) and not rig.errors


def test_normal_hangup_after_interjection(rig):
    rig.interrupted()
    rig.check('control', 2, 0)


def test_hangup_while_interrupted_before_checkpoint_returns(rig):
    rig.interrupted(hang_first=True)
    rig.check('hang-before-return', 2, 0)


def test_redial_claims_before_worker_start(rig):
    rig.block('start-1', 'task-2')
    old = rig.interrupted()
    rig.wait('start-1')
    c = rig.dial()
    t = rig.say(c, 'second')
    rig.wait('task-2')
    old.brain.interject()
    assert not rig.st.stop_event.is_set()
    rig.go('start-1')
    rig.join(rig.carries[0])
    rig.go('task-2')
    rig.join(t)
    rig.hang(c)
    rig.check('redial-first', 2, 1)


def test_worker_claims_before_redial(rig):
    rig.block('task-2')
    rig.interrupted()
    rig.wait('task-2')
    assert rig.talk['away'] and rig.talk['owned'] and not rig.st.stop_event.is_set()
    c = rig.dial()
    t = rig.say(c, 'second')
    assert rig.st.stop_event.wait(3)
    rig.go('task-2')
    rig.join(t)
    rig.hang(c)
    rig.check('worker-first', 3, 1)


def park(rig):
    """插话已到达检查点，尚未挂断或提交下一句。"""
    rig.block('task-1')
    call = rig.dial()
    first = rig.say(call)
    rig.wait('task-1')
    call.brain.interject()
    rig.go('task-1')
    rig.join(first)
    assert not rig.st.busy and rig.results['first'] == ''
    assert rig.talk['task'] == rig.tasks[0][0] and not rig.talk['away']
    assert not rig.carries
    return call


def check_parked(rig, runs, workers, *, logged_stop=False, switched=False):
    for th in rig.threads:
        rig.join(th)
    st, hand = rig.st, rig.st.voice_handoff
    tid = rig.tasks[0][0]
    meta = st.tasks.meta(tid)
    kinds = [e['type'] for e in st.tasks.events(tid)]
    assert len(st.tasks.list(limit=10)) == 1 and rig.tasks == [(tid, False)] + [(tid, True)] * (runs - 1)
    assert meta['status'] == 'stopped' and meta['runs'] == runs
    assert kinds.count('task.stopped') == runs
    assert not {'task.completed', 'tool.called', 'task.interjected'}.intersection(kinds)
    assert not st.agent.llm.calls
    if switched:
        assert not st.agent.history
    else:
        user, reply = st.agent.history
        assert user['role'] == 'user' and user['failed']
        assert reply['role'] == 'assistant' and reply['task_id'] == tid and reply['error']
        assert reply['status'] == 'stopped' and reply['resumable']
    assert rig.logs == ([(tid, 'stopped')] if logged_stop else [])
    assert len(rig.carries) == workers and not rig.talk['task']
    assert hand.queued is None and not hand.waiters and hand.chat_id is None
    assert not st.busy and not rig.talk['owned'] and st.active_job is None and not st.active_task_id


def explicit_stop(rig, by_task):
    if by_task:
        tid = rig.tasks[0][0]
        assert rig.st.active_task_id == tid
        out = rig.client.post(f'/api/tasks/{tid}/stop', json={})
    else:
        out = rig.client.post('/api/stop', json={})
    assert out.status_code == 200 and out.json()['ok'] and rig.st.stop_event.is_set()
    assert rig.talk['cancelled'] and not rig.talk['interjected'] and not rig.talk['task']


@pytest.mark.parametrize('by_task', [False, True])
def test_explicit_stop_overrides_interjection_before_return(rig, by_task):
    rig.block('task-1')
    call = rig.dial()
    th = rig.say(call)
    rig.wait('task-1')
    call.brain.interject()
    assert rig.talk['interjected']
    explicit_stop(rig, by_task)
    call.brain.interject()
    assert not rig.talk['interjected']
    rig.go('task-1')
    rig.join(th)
    assert rig.results['first'] == '' and not rig.hang(call)
    assert rig.events[-1]['type'] == 'done' and not rig.events[-1]['ok']
    check_parked(rig, 1, 0, logged_stop=True)


@pytest.mark.parametrize('queued', [False, True])
def test_stop_before_worker_claim_invalidates_parked_task(rig, queued):
    call = park(rig)
    if queued:
        rig.block('start-1')
        assert not rig.hang(call)
        rig.wait('start-1')
        assert rig.st.voice_handoff.queued is not None
    resp = rig.client.post(f'/api/tasks/{rig.tasks[0][0]}/stop', json={})
    assert resp.status_code == 409 and rig.talk['task'] == rig.tasks[0][0]
    explicit_stop(rig, False)
    if queued:
        rig.go('start-1')
    else:
        assert not rig.hang(call)
    call.brain.stop()
    check_parked(rig, 1, int(queued))


@pytest.mark.parametrize('by_task', [False, True])
@pytest.mark.parametrize('redial', [False, True])
def test_stop_carry_cancels_automatic_and_waiting_claims(rig, by_task, redial):
    rig.block('task-2')
    rig.interrupted()
    rig.wait('task-2')
    assert rig.talk['away'] and rig.talk['owned']
    assert not rig.st.stop_event.is_set()
    if redial:
        call = rig.dial()
        th = rig.say(call, 'second')
        assert rig.st.stop_event.wait(3)
        with rig.st.lock:
            assert rig.st.voice_handoff.waiters and rig.talk['interjected']
    explicit_stop(rig, by_task)
    assert not rig.st.voice_handoff.waiters
    rig.go('task-2')
    rig.join(rig.carries[0])
    if redial:
        rig.join(th)
        assert rig.results['second'] == '' and not rig.hang(call)
    check_parked(rig, 2, 1)


def test_wrong_task_stop_does_not_cancel_worker(rig):
    rig.block('task-2')
    rig.interrupted()
    rig.wait('task-2')
    resp = rig.client.post('/api/tasks/stale-task/stop', json={})
    assert resp.status_code == 409 and not rig.st.stop_event.is_set()
    rig.go('task-2')
    rig.check('wrong-stop', 2, 0)


def test_start_failure_retains_task_for_redial_and_reports_once(rig, monkeypatch):
    failures = []
    monkeypatch.setattr(server.checkup, 'fell_back', lambda cap, why: failures.append((cap, why)))
    rig.thread_start_failure = True
    old = rig.interrupted(hang_first=True)
    old.brain.stop()
    assert failures == [('voice_call', '挂断续做线程未能启动，保留任务等待接手')]
    tid = rig.tasks[0][0]
    assert rig.talk['away'] and rig.talk['task'] == tid and not rig.st.busy
    assert rig.st.voice_handoff.queued is None and not rig.carries and not rig.logs
    assert rig.st.tasks.meta(tid)['status'] == 'stopped'
    rig.thread_start_failure = False
    call = rig.dial()
    rig.join(rig.say(call, 'second'))
    assert not rig.hang(call) and not rig.carries
    rig.check('start-failure-redial', 2, 1)


def test_reset_refused_while_working_then_retried(rig):
    rig.block('task-2')
    rig.interrupted()
    rig.wait('task-2')
    old = rig.st.chat_id
    reset = rig.route('/api/reset')
    with pytest.raises(server.HTTPException) as err:
        reset({'expected_chat_id': old})
    assert err.value.status_code == 409 and rig.st.chat_id == old
    assert rig.st.busy and rig.st.active_task_id == rig.tasks[0][0]
    rig.go('task-2')
    rig.check('busy-reset', 2, 0)
    out = reset({'expected_chat_id': old})
    assert out['ok'] and old != out['chat_id'] == rig.st.chat_id and not rig.st.agent.history
    assert rig.st.tasks.meta(rig.tasks[0][0])['status'] == 'completed'


def test_stale_reset_keeps_parked_task_in_original_chat(rig):
    call = park(rig)
    old = rig.st.chat_id
    with pytest.raises(server.HTTPException) as err:
        rig.route('/api/reset')({'expected_chat_id': 'stale-chat'})
    assert err.value.status_code == 409 and rig.st.chat_id == old
    assert rig.talk['task'] == rig.tasks[0][0] and not rig.hang(call)
    rig.check('stale-reset', 2, 0)


def test_successful_reset_does_not_move_a_task_to_the_new_chat(rig, monkeypatch):
    rig.block('start-1')
    rig.interrupted()
    rig.wait('start-1')
    old = rig.st.chat_id
    assert rig.st.voice_handoff.chat_id == old
    marks = []
    monkeypatch.setattr(server.checkup, 'mark', lambda run, cap, outcome, why='', **kw: marks.append((cap, outcome, why)))
    out = rig.route('/api/reset')({'expected_chat_id': old})
    assert out['ok'] and old != out['chat_id'] == rig.st.chat_id
    rig.go('start-1')
    check_parked(rig, 1, 1, switched=True)
    assert ('voice_call', 'skipped', '对话已切换，原任务保留在任务页') in marks


def test_resume_failure_leaves_manual_checkpoint_not_automatic_loop(rig, monkeypatch):
    def failed(*a, **kw):
        raise OSError('fixture')
    failures = []
    monkeypatch.setattr(server.checkup, 'fell_back', lambda cap, why: failures.append((cap, why)))
    monkeypatch.setattr(rig.st.agent, 'resume', failed)
    rig.interrupted()
    check_parked(rig, 1, 1)
    assert failures == [('voice_call', '挂断后续做失败，请在任务页确认进度')]


def stream_in_thread(rig, path, body):
    def request():
        resp = rig.client.post(path, json=body)
        assert resp.status_code == 200, resp.status_code
        events = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith('data: ')]
        assert events[-1]['type'] == 'done' and sum(e['type'] == 'done' for e in events) == 1
        rig.results['stream'] = events[-1]
    th = threading.Thread(target=lambda: rig.safe(request), daemon=True, name='fixture-sse')
    rig.threads.append(th)
    th.start()
    return th


@pytest.mark.parametrize('queued,stop', [(True, 'task'), (False, 'chat'), (True, None), (False, None)])
def test_manual_resume_owns_checkpoint_even_after_stop(rig, monkeypatch, queued, stop):
    failures = []
    monkeypatch.setattr(server.checkup, 'fell_back', lambda cap, why: failures.append((cap, why)))
    call = park(rig)
    tid = rig.tasks[0][0]
    if queued:
        rig.block('start-1')
        assert not rig.hang(call)
        rig.wait('start-1')
    rig.block('task-2')
    req = stream_in_thread(rig, f'/api/tasks/{tid}/resume', {})
    rig.wait('task-2')
    assert rig.st.active_task_id == tid and not rig.talk['owned']
    if stop:
        path = f'/api/tasks/{tid}/stop' if stop == 'task' else '/api/stop'
        resp = rig.client.post(path, json={})
        assert resp.status_code == 200 and resp.json()['ok'] and rig.st.stop_event.is_set()
    rig.go('task-2')
    rig.join(req)
    result = rig.results['stream']
    assert result['task_id'] == tid and result['status'] == ('stopped' if stop else 'completed')
    if queued:
        rig.go('start-1')
    else:
        assert not rig.hang(call)
    for th in rig.threads:
        rig.join(th)
    meta = rig.st.tasks.meta(tid)
    print('manual', json.dumps(dict(queued=queued, stop=stop, stream=result['status'], final=meta['status'],
                                   runs=meta['runs'], workers=len(rig.carries), fallback=len(failures),
                                   model=len(rig.st.agent.llm.calls))))
    assert meta['status'] == result['status'] and meta['runs'] == 2
    assert rig.tasks == [(tid, False), (tid, True)] and not rig.logs and not failures
    assert len(rig.carries) == int(queued) and not rig.st.busy and not rig.talk['task']
    assert rig.st.voice_handoff.queued is None and rig.st.voice_handoff.chat_id is None
    assert len(rig.st.agent.llm.calls) == int(not stop)
    if stop:
        check_parked(rig, 2, int(queued))


@pytest.mark.parametrize('stop,fail', [(False, True), (True, True), (True, False), (False, False)])
def test_hangup_between_manual_claim_and_thread_start(rig, monkeypatch, stop, fail):
    call = park(rig)
    tid = rig.tasks[0][0]
    factory = server.threading.Thread

    def thread(*a, **kw):
        if not getattr(kw.get('target'), '__qualname__', '').endswith('_stream_job.<locals>.run'):
            return factory(*a, **kw)

        def start():
            assert rig.st.busy and not rig.st.active_task_id and rig.st.resuming_task_id == tid
            assert not rig.hang(call) and not rig.carries
            assert rig.client.post(f'/api/tasks/{tid}/stop').status_code == 409
            if stop:
                assert rig.route('/api/stop')()['ok'] and rig.st.stop_event.is_set()
            if fail:
                raise RuntimeError('fixture manual start')
            factory(*a, **kw).start()
        return NS(start=start)

    monkeypatch.setattr(server.threading, 'Thread', thread)
    path = f'/api/tasks/{tid}/resume'
    if fail:
        with pytest.raises(RuntimeError, match='fixture manual start'):
            rig.client.post(path, json={})
    else:
        rig.join(stream_in_thread(rig, path, {}))
        assert rig.results['stream']['status'] == ('stopped' if stop else 'completed')
    if stop:
        check_parked(rig, 1 if fail else 2, 0)
    elif fail:
        rig.check('manual-start-failed', 2, 0)
    else:
        assert not rig.carries and not rig.logs and rig.tasks == [(tid, False), (tid, True)]
    assert call.closed and not rig.st.resuming_task_id and not rig.talk['task']


def test_stop_unrelated_text_does_not_lose_pending_voice(rig):
    rig.block('start-1', 'task-2', 'start-2')
    rig.interrupted()
    rig.wait('start-1')
    tid = rig.tasks[0][0]
    req = stream_in_thread(rig, '/api/chat', {'message': '另外写个标题。'})
    rig.wait('task-2')
    other = rig.st.active_task_id
    assert other != tid and not rig.talk['owned']
    assert rig.client.post(f'/api/tasks/{tid}/resume', json={}).status_code == 409
    rig.go('start-1')
    rig.join(rig.carries[0])
    assert rig.client.post('/api/stop', json={}).status_code == 200
    assert rig.st.stop_event.is_set() and rig.talk['task'] == tid
    rig.go('task-2')
    rig.join(req)
    rig.wait('start-2')
    rig.go('start-2')
    rig.join(rig.carries[1])
    assert rig.results['stream']['status'] == 'stopped' and rig.results['stream']['task_id'] == other
    assert rig.st.tasks.meta(other)['status'] == 'stopped' and rig.st.tasks.meta(tid)['status'] == 'completed'
    assert rig.tasks == [(tid, False), (other, False), (tid, True)]
    assert rig.logs == [(other, 'stopped'), (tid, 'completed')] and len(rig.st.agent.llm.calls) == 1
    assert not rig.talk['task'] and not rig.st.busy and rig.st.voice_handoff.queued is None


def test_redial_times_out_without_stealing_or_dropping_task(rig, monkeypatch):
    from yuandai import voice_calls
    rig.block('task-2')
    rig.interrupted()
    rig.wait('task-2')
    call = rig.dial()
    with monkeypatch.context() as m:
        ticks = iter([10, 10.01, 30.01])
        delays = []
        m.setattr(voice_calls, 'time', NS(monotonic=lambda: next(ticks), sleep=delays.append))
        with pytest.raises(BrainBusy):
            call.brain.run('超时的补充。', rig.events.append)
    assert delays == [0.05] and not rig.st.voice_handoff.waiters
    assert rig.st.busy and rig.st.stop_event.is_set() and rig.st.active_task_id == rig.tasks[0][0]
    assert rig.hang(call)
    rig.go('task-2')
    rig.check('timeout', 3, 0)


def test_stop_during_redial_listen_does_not_create_a_second_task(rig, monkeypatch):
    rig.block('start-1', 'listen')
    rig.interrupted()
    rig.wait('start-1')
    call = rig.dial()
    original = rig.st.voice_listen

    def listen(*args, **kwargs):
        rig.pause('listen')
        return original(*args, **kwargs)

    monkeypatch.setattr(rig.st, 'voice_listen', listen)
    th = rig.say(call, 'second')
    rig.wait('listen')
    explicit_stop(rig, False)
    rig.go('listen')
    rig.join(th)
    rig.go('start-1')
    assert not rig.hang(call)
    check_parked(rig, 1, 1)
    assert rig.results['second'] == ''
    assert rig.events[-1]['type'] == 'done' and rig.events[-1]['status'] == 'stopped'


@pytest.mark.parametrize('exception', [KeyError, ValueError])
def test_redial_resume_error_never_submits_the_interjection_as_a_new_task(rig, monkeypatch, exception):
    call = park(rig)
    attempts, failures = [], []

    def resume(task_id, **kw):
        attempts.append((task_id, kw['interjection']))
        raise exception('private task details')

    monkeypatch.setattr(rig.st.agent, 'resume', resume)
    monkeypatch.setattr(server.checkup, 'fell_back', lambda cap, why: failures.append((cap, why)))
    rig.join(rig.say(call, 'second'))
    assert not rig.hang(call)
    check_parked(rig, 1, 0)
    assert attempts == [(rig.tasks[0][0], '改成早上好。')]
    assert len(failures) == 1 and failures[0][0] == 'voice_call'
    assert rig.events[-1]['type'] == 'done' and not rig.events[-1]['ok']
    assert 'private task details' not in str((failures, rig.events, rig.results))

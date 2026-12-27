"""真实 FastAPI 路由 + 临时任务库；只给现状读取提供合成快照，不启动服务器。"""
from copy import deepcopy
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from yuandai.api.task_detail import build
from yuandai.memory import Memory, NEGATED
from yuandai.tasks import TaskStore


REF = dict(id='A', source='user_stated', use='requirement', reason='indexed', version=1, state='active')
SECRET = '只在合成数据里的正文'


class Snapshot:
    calls = 0
    rows = None

    def list_all(self):
        self.calls += 1
        if self.rows is None:
            raise OSError(SECRET)
        return deepcopy(self.rows)


@pytest.fixture
def route(tmp_path):
    store, memory = TaskStore(tmp_path / 'tasks'), Snapshot()
    app = FastAPI()
    app.include_router(build(SimpleNamespace(tasks=store, memory=memory, workbench=None)))
    with TestClient(app) as client:
        def detail(*caps):
            run = store.start('合成任务')
            run.event('task.started', memories=['不可代替引用'])
            for cap in caps:
                run.event('cap.memory', **cap)
            run.update()
            url = '/api/tasks/' + run.task_id
            before = memory.calls
            default = client.get(url).raise_for_status().json()
            assert set(default) == {'task', 'events', 'sequence_problems', 'workbench'}
            assert default['events'] == store.events(run.task_id)
            assert client.get(url + '?evidence=false').json() == default and memory.calls == before
            response = client.get(url + '?evidence=true').raise_for_status()
            assert SECRET not in response.text
            assert store.events(run.task_id) == default['events']
            return response.json()['turn_memory']
        yield detail, memory


@pytest.mark.parametrize('caps,status', [
    ([], 'missing'), ([dict(outcome='used')], 'missing'),
    ([dict(outcome='used', references=[REF])] * 2, 'missing'),
    ([dict(outcome='used', references=[REF]), dict(outcome='failed')], 'missing'),
    ([dict(outcome='used', references=[])], 'missing'),
    ([dict(outcome='skipped', references=[])], 'empty'),
    ([dict(outcome='failed', references=[REF])], 'failed'),
    ([dict(outcome='skipped', references=[REF])], 'missing'),
    ([dict(outcome='unknown', references=[REF])], 'missing'),
    ([dict(outcome='used', references=[REF, REF])], 'missing'),
])
def test_only_one_consistent_ledger_can_describe_the_turn(route, caps, status):
    detail, memory = route
    assert detail(*caps) == {'status': status, 'items': []}
    assert memory.calls == 0


@pytest.mark.parametrize('bad', [dict(id=''), dict(id='  '), dict(id=42), dict(version=True),
    dict(version='1'), dict(version=-1), dict(state=[]), dict(source={}), dict(use=None),
    dict(reason=SECRET), dict(source='unknown', use='requirement'), dict(reason='scope_unknown'),
    dict(state='denied'), dict(state='corrected', use='preference')])
def test_invalid_reference_never_claims_a_decision(route, bad):
    detail, memory = route
    refs = [REF, dict(REF, id='B') | bad]
    assert detail(dict(outcome='used', references=refs)) == {'status': 'missing', 'items': []}
    assert not memory.calls


def test_corrections_do_not_rewrite_the_original_turn_or_disclose_text(route):
    detail, memory = route
    memory.rows = [Memory(SECRET, id='A', status=NEGATED, created_at=1),
                   Memory(SECRET, id='B', replaces='A', status=NEGATED, created_at=2),
                   Memory(SECRET, id='C', replaces='B', created_at=3, evidence=SECRET)]
    cap = dict(outcome='used', references=[dict(REF, content=SECRET, evidence=SECRET, tags=[SECRET],
                                               now='active', now_version=999)])
    assert detail(cap) == {'status': 'recorded', 'items': [dict(REF, now='corrected', now_version=1)]}
    memory.rows = []
    assert detail(cap) == {'status': 'recorded', 'items': [dict(REF, now='missing', now_version=None)]}
    memory.rows = None
    assert detail(cap) == {'status': 'unavailable', 'items': [REF]}
    assert memory.calls == 3


@pytest.mark.parametrize('broken', [False, True])
def test_evidence_prefers_readonly_and_never_retries_with_recovery(tmp_path, broken):
    store, memory = TaskStore(tmp_path / 'tasks'), Snapshot()
    run = store.start('合成任务')
    run.event('cap.memory', outcome='used', references=[REF])
    endpoint = build(SimpleNamespace(tasks=store, memory=memory, workbench=None)).routes[0].endpoint
    reads = []

    def readonly():
        reads.append(1)
        if broken:
            raise OSError(SECRET)
        return [Memory(SECRET, id='A', created_at=2)]

    memory.list_all_readonly = readonly
    memory.rows = []  # 可恢复的读取会把损坏伪装成空快照。
    assert 'turn_memory' not in endpoint(run.task_id) and not reads and memory.calls == 0
    response = endpoint(run.task_id, evidence=True)
    assert SECRET not in str(response)
    result = response['turn_memory']
    assert reads == [1] and memory.calls == 0
    if broken:
        assert result == {'status': 'unavailable', 'items': [REF]}
    else:
        assert result == {'status': 'recorded', 'items': [dict(REF, now='active', now_version=2)]}


def test_evidence_legacy_reader_only_when_readonly_is_absent(tmp_path):
    store, memory = TaskStore(tmp_path / 'tasks'), Snapshot()
    run = store.start('合成任务')
    run.event('cap.memory', outcome='used', references=[REF])
    endpoint = build(SimpleNamespace(tasks=store, memory=memory, workbench=None)).routes[0].endpoint
    memory.rows = []
    assert endpoint(run.task_id, evidence=True)['turn_memory'] == {
        'status': 'recorded', 'items': [dict(REF, now='missing', now_version=None)]}
    memory.list_all_readonly = None
    assert endpoint(run.task_id, evidence=True)['turn_memory'] == {'status': 'unavailable', 'items': [REF]}
    assert memory.calls == 1


def test_history_only_is_not_empty_or_a_reactivated_requirement(route):
    detail, memory = route
    old = dict(id='A', state='denied', use='history', source='user_stated', version=1)
    memory.rows = [Memory(SECRET, id='A', created_at=1, events=[dict(action='restored', at=4)])]
    assert detail(dict(outcome='skipped', references=[old])) == {
        'status': 'recorded', 'items': [dict(old, now='active', now_version=4)]}


@pytest.mark.parametrize('rows', [[Memory(SECRET, id='A', status='broken')],
    [Memory(SECRET, id='A', created_at=float('nan'))], [Memory(SECRET, id='A')] * 2])
def test_invalid_snapshot_is_not_an_absent_or_denied_memory(route, rows):
    detail, memory = route
    memory.rows = rows
    assert detail(dict(outcome='used', references=[REF])) == {'status': 'unavailable', 'items': [REF]}

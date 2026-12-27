"""任务过程：历史选择只认本任务的账本，现状另从原记忆接口读取。"""
from fastapi import APIRouter, HTTPException

from ..memory import ACTIVE, NEGATED, describe, version_time
from ..tasks import check_sequence, summarize
from ..turn_memory import recorded_references, valid_version


def turn_evidence(events, memory):
    caps = [e.get('data') for e in events if isinstance(e, dict) and e.get('type') == 'cap.memory']
    missing = {'status': 'missing', 'items': []}
    if len(caps) != 1 or not isinstance(caps[0], dict):
        return missing
    cap, = caps
    if cap.get('outcome') == 'failed':
        return {'status': 'failed', 'items': []}
    refs = recorded_references(cap)
    if refs is None:
        return missing
    if not refs:
        return {'status': 'empty', 'items': []}
    try:
        # 只有缺少只读接口的旧实现才兼容 list_all；坏行、待恢复等错误不能触发修复读取。
        try:
            read = memory.list_all_readonly
        except AttributeError:
            read = memory.list_all
        rows = read()
        if not isinstance(rows, list) or any(m.status not in (ACTIVE, NEGATED) or not isinstance(m.id, str)
                                             or not m.id.strip() or not valid_version(m.created_at) for m in rows):
            raise ValueError('现状快照不完整')
        versions = {m.id: version_time(m) for m in rows}
        if len(versions) != len(rows) or not all(map(valid_version, versions.values())):
            raise ValueError('现状编号或版本不可靠')
        current = describe(rows)
    except Exception:
        return {'status': 'unavailable', 'items': refs}
    items = [dict(r, now=current.get(r['id'], {}).get('state', 'missing'),
                  now_version=versions.get(r['id'])) for r in refs]
    return {'status': 'recorded', 'items': items}


def build(st) -> APIRouter:
    router = APIRouter()

    @router.get("/api/tasks/{task_id}")
    def task_detail(task_id: str, evidence: bool = False):
        meta = st.tasks.meta(task_id)
        if meta is None:
            raise HTTPException(404, "找不到这个任务")
        events = st.tasks.events(task_id)
        bench = st.workbench.brief(task_id) if st.workbench is not None else None
        detail = {"task": summarize(meta), "events": events, "sequence_problems": check_sequence(events),
                  "workbench": bench}
        if evidence:
            detail['turn_memory'] = turn_evidence(events, st.memory)
            # 旧账本可能夹带额外字段。依据视图中的事件副本也只展示定位信息，不改原事件。
            visible = []
            for event in events:
                cap = event.get('data')
                if event.get('type') == 'cap.memory' and isinstance(cap, dict) and 'references' in cap:
                    event = dict(event, data=dict(cap, references=recorded_references(cap) or []))
                visible.append(event)
            detail['events'] = visible
        return detail

    return router

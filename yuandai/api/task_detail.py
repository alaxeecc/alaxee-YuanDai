"""任务过程：历史选择只认本任务的账本，现状另从原记忆接口读取。"""
from fastapi import APIRouter, HTTPException

from ..memory import describe, version_time
from ..tasks import check_sequence, summarize


def turn_evidence(events, memory):
    caps = [e['data'] for e in events if e['type'] == 'cap.memory']
    missing = {'status': 'missing', 'items': []}
    if len(caps) != 1 or not isinstance(caps[0], dict):
        return missing
    cap, = caps
    if cap.get('outcome') == 'failed':
        return {'status': 'failed', 'items': []}
    refs = cap.get('references')
    if not isinstance(refs, list) or not all(isinstance(r, dict) and
            {'id', 'source', 'use', 'version', 'state'} <= r.keys() and isinstance(r['id'], str) for r in refs):
        return missing
    if not refs:
        return {'status': 'empty', 'items': []} if cap.get('outcome') == 'skipped' else missing
    try:
        rows = memory.list_all()
        current = describe(rows)
        versions = {m.id: version_time(m) for m in rows}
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
        return detail

    return router

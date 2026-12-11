"""Same-AppState coordination for manual/automatic updates and program repair.

This is not a cross-process or external Git lock. Jobs are kept in memory only.
"""
from __future__ import annotations

import secrets
import time
from contextlib import contextmanager


class UpdateBusy(Exception):
    pass


def begin(st, *, auto=False, queued_callback=None):
    with st.lock:
        if st.updating or st.repairing:
            raise UpdateBusy("正在更新或修程序，请等当前操作完成")
        if auto and st.busy:
            raise UpdateBusy("正在回答，暂不自动更新")
        queued = bool(st.busy and queued_callback is not None)
        job = {"id": secrets.token_hex(16), "phase": "queued" if queued else "running", "auto": auto, "at": time.time()}
        st.updating = True
        st.update_job = job
        if queued:
            st.after_turn.append(lambda: queued_callback(job["id"]))
        return job.copy()


def running(st, job_id):
    with st.lock:
        job = getattr(st, "update_job", None)
        if job and job["id"] == job_id:
            job["phase"] = "running"


def finish(st, job_id, result=None, error=""):
    with st.lock:
        job = getattr(st, "update_job", None)
        if job and job["id"] == job_id:
            job.update(phase="failed" if error else "done", message=error or str((result or {}).get("message") or ""),
                       restart=bool((result or {}).get("restart")), finished=time.time())
            st.updating = False


def activity(st):
    with st.lock:
        job = getattr(st, "update_job", None)
        return job.copy() if job else None


@contextmanager
def repair_decision(st):
    with st.lock:
        if st.updating or st.repairing:
            raise UpdateBusy("正在更新或修程序，请等当前操作完成")
        st.repairing = True
    try:
        yield
    finally:
        with st.lock:
            st.repairing = False

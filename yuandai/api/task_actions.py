"""任务页的定向停止与放下操作。"""
import json
import queue

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..tasks import group_tasks


class DismissTasksIn(BaseModel):
    task_ids: list[str] | None = None


def unstick(st) -> None:
    """仅在没有工作运行时恢复卡住的任务状态。"""
    if not (st.busy or st.sharing or st.side_busy() or st.background_busy()):
        st.tasks.recover_stuck()


def stream_queue(st, events: queue.Queue, job_token):
    """断流时只取消产生这条流的工作，绝不影响随后启动的工作。"""
    try:
        while True:
            try:
                item = events.get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if item is None:
                break
            yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
    finally:
        with st.lock:
            if st.busy and st.active_job is job_token:
                st.stop_event.set()


def build(st) -> APIRouter:
    router = APIRouter()

    @router.post("/api/tasks/{task_id}/stop")
    def task_stop(task_id: str):
        """仅停止已确认身份的当前前台任务；卡片过期时绝不停止另一项。"""
        with st.lock:
            if not st.busy or not st.active_task_id or st.active_task_id != task_id:
                raise HTTPException(409, "无法确认这项任务仍在前台运行，请刷新任务状态")
            st.turn_stopped()
            st.stop_event.set()
        return {"ok": True}

    @router.post("/api/tasks/{task_id}/dismiss")
    def task_dismiss(task_id: str):
        unstick(st)
        try:
            st.tasks.dismiss(task_id)
        except KeyError:
            raise HTTPException(404, "找不到这个任务") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    @router.post("/api/tasks/dismiss-unfinished")
    def task_dismiss_all(body: DismissTasksIn | None = None):
        """只放下确认过且仍未完成的任务；旧客户端未传列表时维持原有行为。"""
        unstick(st)
        selected = None if body is None or body.task_ids is None else set(body.task_ids)
        n = 0
        for m in group_tasks(st.tasks.list(limit=0))["unfinished"]:
            if selected is not None and m["task_id"] not in selected:
                continue
            try:
                st.tasks.dismiss(m["task_id"])
                n += 1
            except (KeyError, ValueError):
                pass
        result = {"ok": True, "dismissed": n}
        if selected is not None:
            result["skipped"] = len(selected) - n
        return result

    return router

"""工作文件夹（12-06 他：“工作区是默认的改不了，所有文件都混在一起”）：设置 → 能力 → 文件与权限 最上面那张卡片用。
换文件夹单独存（以前只能在“选模型 → 高级”里填、换模型时才一起存），存好马上生效；业务在 workspace.py。"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import config as cfg
from .. import workspace as ws


class WorkspaceIn(BaseModel):
    path: str | None = None      # 新的工作文件夹（完整路径）；None = 不换
    reset: bool = False          # 恢复默认的（%LOCALAPPDATA%\YuanDai\workspace）
    tidy: bool | None = None     # 每件事一个文件夹；None = 不改


class PickIn(BaseModel):
    start: str = ""


class TidyIn(BaseModel):
    expected_path: str = ""     # 防止确认后另一页面换了工作文件夹


def build(st) -> APIRouter:
    router = APIRouter()

    def _confirm(action: str) -> None:
        confirm = getattr(st, "confirm", None)         # 打开了“重要操作要 Windows Hello 确认”时弹（server.py 给的）
        if confirm is not None:
            confirm(action)

    @router.get("/api/workspace")
    def workspace_info():
        return ws.summary(st.settings)

    @router.post("/api/workspace")
    def workspace_save(body: WorkspaceIn):
        with st.local_settings_lock:
            local = cfg.read_local_settings(st.local_path)
            changed = False
            if body.reset:
                default = cfg.work_base()          # 写成实际的路径：config.yaml 里另写了工作目录也照样回到默认的
                if local.get("working_dir") != str(default):
                    local["working_dir"] = str(default)
                    changed = True
            elif body.path is not None:
                try:
                    new = ws.check_choice(body.path, st.settings.data_dir)
                except ValueError as e:
                    raise HTTPException(400, str(e)) from e
                try:
                    same = new.resolve() == Path(st.settings.working_dir).resolve()
                except OSError:
                    same = False
                if not same:
                    _confirm(f"把工作文件夹换成 {new}")
                    local["working_dir"] = str(new)
                    changed = True
            if body.tidy is not None and bool(st.settings.tidy) != body.tidy:
                local["tidy_workspace"] = body.tidy
                changed = True
            applied = True
            if changed:
                cfg.write_local_settings(local, st.local_path)
                applied = st.apply_settings()
            return {**ws.summary(st.settings), "applied": applied}

    @router.post("/api/workspace/pick")
    def workspace_pick(body: PickIn):
        """页面不在远黛自己的窗口里（浏览器、Edge 应用窗口）时弹系统的选择框；远黛窗口里页面直接用 pywebview 的。"""
        path, why = ws.pick_folder(body.start or str(st.settings.working_dir))
        return {"path": path, "why": why}

    @router.post("/api/workspace/open")
    def workspace_open():
        folder = Path(st.settings.working_dir)
        folder.mkdir(parents=True, exist_ok=True)
        return {"ok": ws.open_folder(folder), "path": str(folder)}

    @router.post("/api/workspace/tidy")
    def workspace_tidy(body: TidyIn | None = None):
        """把最外层散着的文件按日期收进“之前散放的文件/日期/”（他在卡片上点了才做）。"""
        root = Path(st.settings.working_dir)
        if body is not None and body.expected_path:
            try:
                matches = Path(body.expected_path).resolve() == root.resolve()
            except (OSError, ValueError, RuntimeError):
                matches = False
            if not matches:
                raise HTTPException(409, "工作文件夹已变化，请刷新并确认要整理的位置。")
        # 只操作刚才核对过的目录，即使整理时其他页面更改设置也不转向新目录。
        r = ws.tidy_up(root)
        return {**r, "state": ws.summary(st.settings)}

    return router

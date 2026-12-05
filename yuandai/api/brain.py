"""本地模型的轻量接口（12-06）：顶栏小面板和本地模型页每 5 秒问一次显卡、内存，不用每次拉整份 /api/brain。"""
from __future__ import annotations

from fastapi import APIRouter

from ..local_brain import STATUS_TEXT


def build(st) -> APIRouter:
    router = APIRouter()

    @router.get("/api/brain/machine")
    def brain_machine():
        """显卡、内存各自 一共 / 用了 / 模型占 / 别的程序占 / 空着，加上现在的模型和状态。"""
        b = st.brain
        return {"status": b.status, "status_text": STATUS_TEXT.get(b.status, b.status), "model": b.short_label() if b.model else "", "local": b.model.get("name") or "",
                **b.machine(fresh=True)}

    return router

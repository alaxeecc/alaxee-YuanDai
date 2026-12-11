"""顶栏小面板用的轻量接口（12-06）：
- 显卡、内存：小面板和本地模型页每 5 秒问一次，不用每次拉整份 /api/brain；
- “复杂的事换更强的模型”开关（他：“要不要换应该可以自己选择”），存在 settings.local.yaml 的 auto_stronger（会同步到他的账号）。"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import config as cfg

from ..local_brain import STATUS_TEXT


class StrongerBody(BaseModel):
    on: bool


def build(st) -> APIRouter:
    router = APIRouter()

    @router.get("/api/brain/machine")
    def brain_machine():
        """显卡、内存各自 一共 / 用了 / 模型占 / 别的程序占 / 空着，加上现在的模型和状态。"""
        b = st.brain
        return {"status": b.status, "status_text": STATUS_TEXT.get(b.status, b.status), "model": b.short_label() if b.model else "", "local": b.model.get("name") or "",
                **b.machine(fresh=True)}

    @router.get("/api/brain/live")
    def brain_live():
        """本地模型页“她正在做”一秒问一次（12-07 他要看模型的思考和输出滚动）：在做哪件事、这一问一答、前面几段、开引擎时的运行记录。"""
        return st.brain.live_info() if st.brain is not None else {}

    @router.get("/api/brain/now")
    def brain_now():
        """顶栏模型按钮每半分钟问一次：本地模型现在实际开着哪个（她会自己换：试速度、显存不够、换更好的）。"""
        return st.brain.now() if st.brain is not None else {}

    @router.get("/api/models/favorites")
    def model_favorites():
        local = cfg.read_local_settings(st.local_path)
        favorites = local.get("model_favorites")
        return {"favorites": [f for f in (favorites if isinstance(favorites, list) else [])
                              if isinstance(f, dict) and isinstance(f.get("provider"), str)
                              and isinstance(f.get("model"), str) and f["provider"] and f["model"]]}

    @router.get("/api/model/auto-stronger")
    def auto_stronger():
        return {"on": bool(st.settings.auto_stronger)}

    @router.post("/api/model/auto-stronger")
    def set_auto_stronger(body: StrongerBody):
        with st.local_settings_lock:
            local = cfg.read_local_settings(st.local_path)
            local["auto_stronger"] = bool(body.on)
            cfg.write_local_settings(local, st.local_path)
            st.apply_settings()
            return {"on": bool(st.settings.auto_stronger)}

    return router

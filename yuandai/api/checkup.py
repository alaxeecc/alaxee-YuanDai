"""每日体检的 HTTP 接口（checkup.py，12-05）。网页“她的进步”里那张卡片用。"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException


def build(st) -> APIRouter:
    router = APIRouter()

    @router.get("/api/checkup")
    async def checkup_latest():
        """最近一次体检；从没做过就当场做一次（不发云端）。"""
        if st.checkup is None:
            raise HTTPException(503, "还没准备好")
        rep = st.checkup.latest()
        if rep is None:
            rep = await asyncio.to_thread(st.checkup.run, False)
        return rep

    @router.post("/api/checkup/run")
    async def checkup_run():
        """当场重新体检（不发云端：一天一次的那份才发）。"""
        if st.checkup is None:
            raise HTTPException(503, "还没准备好")
        return await asyncio.to_thread(st.checkup.run, False)

    return router

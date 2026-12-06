"""她接入的平台、她自己装的工具（platforms.py / self_install.py）的 HTTP 接口。

对话框下面的卡片：她请他接入的（贴 Token、同意 / 不要），和她自己装好的（“她自己装了 X”：知道了 / 拿掉）；
设置 → 加本事 里的列表：装了什么、为什么、哪个版本、用过几次，一键拿掉。
加 / 拿掉 / 改外部服务都不用等她说完：mcp.reload 只重开变了的服务，她正在用的不会断（12-04）。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


class PlatformApproveIn(BaseModel):
    secrets: dict[str, str] = {}      # {变量名: 他贴的 Token}


def build(st) -> APIRouter:
    router = APIRouter()

    def _platforms():
        return getattr(st.agent, "platforms", None) if st.agent is not None else None

    def _view() -> dict:
        p = _platforms()
        return {"asks": p.pending() if p else [], "owned": p.owned() if p else [], "notices": p.notices() if p else []}

    def _confirm(action: str) -> None:
        confirm = getattr(st, "confirm", None)         # 打开了“重要操作要 Windows Hello 确认”时弹（server.py 给的）
        if confirm is not None:
            confirm(action)

    @router.get("/api/platforms")
    def platforms_list():
        return _view()

    @router.post("/api/platforms/{ask_id}/approve")
    def platform_approve(ask_id: str, body: PlatformApproveIn | None = None):
        p = _platforms()
        if p is None:
            raise HTTPException(404, "没有这张卡片")
        ask = next((a for a in p.pending() if a["id"] == ask_id), None)
        if ask is None:
            raise HTTPException(404, "这张卡片已经处理过了")
        _confirm(f"让远黛接入 {ask['title']}" + ("（会在你电脑上运行程序）" if ask["command"] else ""))
        try:
            r = p.approve(ask_id, (body.secrets if body else {}))
        except KeyError as e:
            raise HTTPException(404, "没有这张卡片") from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return _view() | r

    @router.post("/api/platforms/{ask_id}/reject")
    def platform_reject(ask_id: str):
        p = _platforms()
        try:
            r = p.reject(ask_id) if p else None
        except (KeyError, ValueError) as e:
            raise HTTPException(404, "这张卡片已经处理过了") from e
        if r is None:
            raise HTTPException(404, "没有这张卡片")
        return _view() | r

    @router.post("/api/platforms/{ask_id}/seen")
    def platform_seen(ask_id: str):
        """“她自己装了 X”那张小卡片：他点了知道了。"""
        p = _platforms()
        if p is None or not p.seen(ask_id):
            raise HTTPException(404, "没有这张卡片")
        return _view() | {"ok": True}

    @router.post("/api/platforms/owned/{name}/remove")
    def platform_remove(name: str):
        p = _platforms()
        if p is None:
            raise HTTPException(404, "没有这个平台")
        msg = p.disconnect(name)
        if msg.startswith("错误："):
            raise HTTPException(404, msg.removeprefix("错误："))
        return _view() | {"ok": True, "message": msg.replace("他电脑", "这台电脑")}

    return router

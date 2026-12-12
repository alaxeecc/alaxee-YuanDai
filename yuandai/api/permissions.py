"""独立保存权限及任务设置，不改动模型或凭据。"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import config as cfg


class PermissionsExplicit(BaseModel):
    # 独立保存不能因为漏字段而悄悄重置其他权限。
    allow_shell: bool
    allow_skill_scripts: bool
    allow_read_outside_root: bool
    allow_write_outside_root: bool


class PermissionsSettingsIn(BaseModel):
    permissions: PermissionsExplicit
    verify: bool
    stall_minutes: int = Field(ge=cfg.STALL_MIN // 60, le=cfg.STALL_MAX // 60)
    evolve_rate: str = Field(pattern=r"^(fast|normal|slow|off)$")


def build(st, get_state, confirm) -> APIRouter:
    router = APIRouter()
    @router.post("/api/permissions/settings")
    def save_permissions_settings(body: PermissionsSettingsIn):
        # 只更新权限和任务设置，不读取或写入模型、接口、密钥与温度。
        with st.local_settings_lock:
            local = cfg.read_local_settings(st.local_path)
            old = st.settings
            looser = [label for key, label in (("allow_shell", "允许运行命令"), ("allow_skill_scripts", "带脚本的技能"),
                                               ("allow_read_outside_root", "允许读工作目录以外的文件"),
                                               ("allow_write_outside_root", "允许写工作目录以外的文件"))
                      if getattr(body.permissions, key) and not getattr(old, key)]
            if looser:
                confirm("放宽权限：" + "、".join(looser))
            local["permissions"] = body.permissions.model_dump()
            local["verify"] = "auto" if body.verify else "off"
            budget = dict(local.get("budget")) if isinstance(local.get("budget"), dict) else {}
            budget["stall_timeout"] = body.stall_minutes * 60
            budget["evolve_rate"] = body.evolve_rate
            local["budget"] = budget
            cfg.write_local_settings(local, st.local_path)
            applied = st.apply_settings()
            return {"ok": True, "state": get_state(), "applied": applied}

    return router

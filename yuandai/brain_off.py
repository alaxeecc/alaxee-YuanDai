"""关掉本机大脑时的收尾：顺手把日常模型落回云端默认（2026-12-09 他明确要的）。
"刚关掉的那一刻"（enabled: true → false）如果日常设置还是本机大脑，按下面的规则挑一个能用的云端写回：
① 他“最近使用过”里，最近一次用过的云端（要填着 Key / 网关免 Key 才算数）；
② ①挑不出，就按快捷顺序挑第一个 填了 Key 且 有默认模型的云端（例如 DeepSeek → deepseek-flash）；
③ 都挑不出来：什么都不改，只提醒他自己点顶栏换。
"""
from __future__ import annotations

from . import local_brain as lb
from .providers import apply_cloud_fallback


def _remember_recent(local: dict, provider: str, base_url: str, model: str) -> None:
    """记录最近用过的模型（最多 8 个），供对话页快速切换。"""
    # 同一个地址可以添加成多个自定义接口（例如不同的 Key），所以按“服务 + 地址 + 模型”去重
    recent = [r for r in (local.get("recent") or [])
              if isinstance(r, dict) and not (r.get("provider") == provider and r.get("base_url") == base_url
                                               and r.get("model") == model)]
    local["recent"] = [{"provider": provider, "base_url": base_url, "model": model}] + recent[:7]


def turn_off(st, local: dict, was_enabled: bool):
    """st.brain.stop() + 落回云端默认；返回落回了哪家（None=本来就不用本机/挑不出来）。"""
    st.brain.stop()
    if not was_enabled:                       # 本来就是关的：只停一下，不乱切
        return None
    pick = apply_cloud_fallback(local, st.customs(), st.env_values(), remember=_remember_recent,
                                alias=lb.ALIAS, base_url=st.brain.url, current_provider=st.settings.provider)
    if pick:
        from . import config as cfg
        cfg.write_local_settings(local, st.local_path)
        st.apply_settings()
    return pick

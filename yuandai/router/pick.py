"""要紧 / 复杂的事找谁做（router/grade.py 判档，rank.py 打分）。

先看他设没设“复杂任务的模型”（agent.strong_llm）；没设就从他用过的模型里挑（设置里“最近用过”那几个，
routing.resolve 解析成 candidates）。挑的条件——宁可不换，也不换错：
  · 在她这里真用过、最近一周成了 ≥ 85%（至少 5 次），会用工具，现在没被跳过；
  · 不收费（免费、免费档、本机网关 magpie 这类）：收费的不自动用，要他自己设成“复杂任务的模型”；
  · 比现在的日常模型能力分高出 MARGIN 以上。
挑中的那个排第一、日常模型排第二（它出错就回到日常模型，不会因为换模型反而答不上）。
"""
from __future__ import annotations

import time
from typing import Any

from . import rank

MARGIN = 0.1
WEEK = 7 * 86400


def _proven(rec: dict | None, now: float) -> bool:
    if not rec or rec.get("sticky") or rec.get("tools") is False:
        return False
    log = [r for r in rec.get("log") or [] if not r.get("probe") and now - float(r.get("t") or 0) < WEEK]
    return len(log) >= 5 and sum(1 for r in log if r.get("ok")) / len(log) >= 0.85


def _free(base_url: str, model: str) -> bool:
    from ..api_health import free_note
    from ..models import gateway_name, is_local_url
    return bool(gateway_name(base_url) or is_local_url(base_url)) or free_note(base_url, model).get("free") in ("free", "tier")


def stronger(main: Any, candidates: list[tuple[str, Any]], health, now: float | None = None) -> tuple[str, Any, float] | None:
    """candidates：[(名字, 客户端)]。→ (名字, 客户端, 分) 或 None（没有更合适的，照旧用日常模型）。"""
    if health is None or not candidates:
        return None
    from ..api_health import key_of
    now = time.time() if now is None else now
    base = rank.of_client(main, health)[1]
    mine = getattr(getattr(main, "settings", None), "model", "")
    best = None
    for label, client in candidates:
        st = getattr(client, "settings", None)
        url, model = str(getattr(st, "base_url", "") or ""), str(getattr(st, "model", "") or "")
        if not model or model == mine or not _free(url, model):
            continue
        rec = health.data.get(key_of(url, model))
        if not _proven(rec, now) or health.skip_reason(url, model, now=now):
            continue
        t, s = rank.tier(rec, model), rank.score(rec, model)
        if t == rank.WEAK or s < base + MARGIN:
            continue
        if best is None or s > best[2]:
            best = (label, client, s)
    return best

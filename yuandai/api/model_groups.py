"""模型组的接口（12-07 路由第 2、4 次，router/groups.py）：

- GET  /api/model_groups          组、路由方式、模板、自动成组、各模型情况（首字、每秒写多少、成功率、档次、现在能不能用）
- POST /api/model_groups          存他编辑好的组（model_groups，跟着设置同步）
- POST /api/model_groups/template 用模板建一个组（稳 / 快 / 省 / 轮流）
- POST /api/model_groups/use      日常对话改用某个组（id 空 = 不用组，回到单个模型）
- GET  /api/model_groups/log      路由记录“最近 50 次”（本机缓存，不同步）

还有 wire()：每次套用设置时（AppState.reload）接上路由记录、各家模型清单、自动成组，把用模板建、他没改过的组按实测更新成员。
"""
from __future__ import annotations

import time
from dataclasses import replace as dc_replace

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import api_health
from .. import config as cfg
from ..providers import all_providers, get_provider
from ..router import groups as G
from ..router import order
from ..router.log import RouteLog, get_log, set_log


class GroupsIn(BaseModel):
    groups: list[dict]


class TemplateIn(BaseModel):
    template: str


class UseIn(BaseModel):
    id: str = ""


# ---------------------------------------------------------------- 套用设置时
def wire(st, settings) -> object:
    """接上路由记录、各家模型清单（缓存）、自动成组；用模板建的组按实测更新成员。→ 自动成组（routing.build 的 twins）。"""
    d = settings.data_dir
    log = get_log()
    if log is None or log.path != d / "routing_log.json":
        set_log(RouteLog(d / "routing_log.json"))
    cat = getattr(st, "catalog", None)
    if cat is None or cat.path != d / "model_catalog.json":
        st.catalog = G.Catalog(d / "model_catalog.json")

    def sources():
        return [(p["id"], p.get("name", ""), base, key) for p, base, key in st.pool_sources()]

    def make(base: str, model: str, key: str):
        return st.client_factory(dc_replace(settings, base_url=base, model=model, api_key=key))
    st.twins = G.Twins(sources, st.catalog, make)
    _refill(st, settings)
    return st.twins


def _refill(st, settings) -> None:
    """用模板建、他没改过的组：成员按现在的实测重新挑（挑不出来就留着原来的）。"""
    from ..routing import entry_of
    routes = settings.routes or {}
    tpl = [g for g in routes.get("groups") or [] if g.get("template")]
    if not tpl:
        return
    env, customs = st.env_values(), st.customs()
    cands = candidates(st, settings)
    for g in tpl:
        picked = G.from_template(g["template"], cands, st.health)
        if picked:
            g["members"] = [dict(entry_of(m["provider"], m["model"], env, customs), weight=1) for m in picked]


def candidates(st, settings=None) -> list[dict]:
    """他能用的模型：正在用的、收藏的、最近用过的、免费池里现在排在前面的（地址、Key 齐全的）。"""
    from ..routing import entry_of
    s = settings or st.settings
    local = cfg.read_local_settings(st.local_path)
    env, customs = st.env_values(), st.customs()
    seen, out = set(), []

    def add(pid: str, model: str) -> None:
        if not pid or not model or (pid, model) in seen:
            return
        seen.add((pid, model))
        e = entry_of(pid, model, env, customs)
        if e["enabled"]:
            out.append({"provider": pid, "model": model, "base_url": e["base_url"], "name": e["name"]})
    add(s.provider, s.model)
    for f in local.get("model_favorites") or []:
        if isinstance(f, dict):
            add(str(f.get("provider") or ""), str(f.get("model") or ""))
    for r in local.get("recent") or []:
        if isinstance(r, dict):
            add(str(r.get("provider") or ""), str(r.get("model") or ""))
    for p in all_providers(customs):                  # 填过 Key 的服务的默认模型
        if p.get("default_model") and (not p.get("key_env") or (env.get(p["key_env"]) or "").strip()):
            add(p["id"], p["default_model"])
    pool = getattr(st, "pool", None)
    if pool is not None:
        for m in pool.ranked(st.health)[:6]:
            add(str(m.get("provider") or ""), str(m.get("model") or ""))
    return out[:24]


def prune_recent(local: dict, providers: list[dict], models: list[dict]) -> list[dict]:
    """把 recent 里“这家已经列不出来了”的模型组清掉（例如 Magpie 里删掉的组）。

    只在某家的清单确实拿到了（error 为空）、而且这份清单里确实有 group/ 开头的条目时才清它名下的组：
    清单临时没拿到、或者这家根本不列组的时候，一律不动，免得误删。
    返回删掉的那些（没删就返回空列表）。调用方负责写回 settings.local.yaml。
    """
    listed = {(m.get("provider"), m.get("id")) for m in models}
    ok = {p.get("id") for p in providers if not p.get("error")}
    with_groups = {m.get("provider") for m in models if str(m.get("id") or "").startswith("group/")}
    keep, gone = [], []
    for r in local.get("recent") or []:
        if not isinstance(r, dict):
            keep.append(r)          # 不是字典的怪条目：不动它，只清该清的
            continue
        pid, model = str(r.get("provider") or ""), str(r.get("model") or "")
        if (model.startswith("group/") and pid in ok and pid in with_groups
                and (pid, model) not in listed):
            gone.append(r)
        else:
            keep.append(r)
    if gone:
        local["recent"] = keep
    return gone


def current(st) -> dict | None:
    """日常对话正在用的组（顶栏按钮上写组名）。"""
    routes = (st.settings.routes or {}) if st.settings is not None else {}
    g = next((x for x in routes.get("groups") or [] if x.get("id") == routes.get("main_group")), None)
    if not g:
        return None
    return {"id": g["id"], "name": g["name"], "mode": g["mode"], "mode_text": order.MODES.get(g["mode"], ""),
            "size": len([m for m in g["members"] if m.get("enabled")])}


# ---------------------------------------------------------------- 各模型情况
def _model_info(st, base: str, model: str, now: float) -> dict:
    from ..router import rank
    h = st.health
    rec = h.data.get(api_health.key_of(base, model)) if h is not None else None
    sp = order.speed(rec, now)
    log = [r for r in (rec or {}).get("log") or [] if not r.get("probe") and now - float(r.get("t") or 0) < 7 * 86400]
    out = {"tier": rank.TIER_WORD.get(rank.tier(rec, model), ""), "calls": len(log),
           "ok_rate": round(sum(1 for r in log if r.get("ok")) / len(log), 2) if log else None,
           "free": order.price(G._Stub(base, model)) == 0}
    if sp:
        out.update(ttft=sp["ttft"], tps=sp["tps"] or None, measured=sp["n"])
    skip = h.skip_reason(base, model) if h is not None else ""
    if skip:
        out["skip"] = skip
    return out


def _names(st) -> dict[str, str]:
    return {str(p["base_url"]).rstrip("/"): p["name"].replace("（本机）", "") for p in all_providers(st.customs())
            if p.get("base_url")}


def build(st) -> APIRouter:
    router = APIRouter()

    def info() -> dict:
        now = time.time()
        routes = st.settings.routes or {}
        groups = []
        for g in routes.get("groups") or []:
            members = [{"provider": m["provider"], "model": m["model"], "name": m.get("name", ""),
                        "weight": int(m.get("weight") or 1), "enabled": bool(m.get("enabled")),
                        "problem": m.get("problem", ""),
                        **(_model_info(st, m["base_url"], m["model"], now) if m.get("base_url") else {})}
                       for m in g["members"]]
            groups.append({"id": g["id"], "name": g["name"], "mode": g["mode"], "template": g.get("template", ""),
                           "members": members})
        # 自动成组：他在用的（正在用的、收藏的、最近用过的）在别家也有的
        auto, twins, names = [], getattr(st, "twins", None), _names(st)
        if twins is not None:
            for c in candidates(st):
                found = twins.find(c["base_url"], c["model"])
                if found:
                    auto.append({"model": c["model"], "members": [c["name"]] + [f[1] for f in found]})
        # 各模型情况：最近 7 天用过的（她这里的实测）
        models = []
        h = st.health
        if h is not None:
            for rec in list(h.data.values()):
                log = [r for r in rec.get("log") or [] if not r.get("probe") and now - float(r.get("t") or 0) < 7 * 86400]
                if not log:
                    continue
                base = rec.get("base_url", "")
                models.append({"model": rec.get("model", ""), "provider": names.get(base.rstrip("/"), ""),
                               **_model_info(st, base, rec.get("model", ""), now)})
            models.sort(key=lambda m: -m["calls"])
        return {"groups": groups, "main_group": routes.get("main_group", ""), "current": current(st),
                "modes": [{"id": k, "name": v, "note": order.MODE_NOTE[k]} for k, v in order.MODES.items()],
                "templates": [{"id": k, **v} for k, v in G.TEMPLATES.items()], "auto": auto, "models": models[:40],
                "candidates": [{"provider": c["provider"], "model": c["model"], "name": c["name"]} for c in candidates(st)]}

    def save(groups: list[dict], main: str | None = None) -> None:
        local = cfg.read_local_settings(st.local_path)
        clean = G.clean(groups)
        local["model_groups"] = clean
        if main is not None:
            local["main_group"] = main
        if local.get("main_group") and not any(g["id"] == local["main_group"] for g in clean):
            local.pop("main_group", None)        # 正在用的组被删了：回到单个模型
        if not clean:
            local.pop("model_groups", None)
        cfg.write_local_settings(local, st.local_path)
        st.apply_settings()

    @router.get("/api/model_groups")
    def groups_get():
        return info()

    @router.post("/api/model_groups")
    def groups_save(body: GroupsIn):
        with st.local_settings_lock:
            for g in body.groups:
                if not isinstance(g, dict):
                    raise HTTPException(400, "组的格式不对")
            save(body.groups)
            return info()

    @router.post("/api/model_groups/template")
    def groups_template(body: TemplateIn):
        with st.local_settings_lock:
            t = G.TEMPLATES.get(body.template)
            if t is None:
                raise HTTPException(400, "没有这个模板")
            members = G.from_template(body.template, candidates(st), st.health)
            if not members:
                raise HTTPException(400, "还没有能放进组的模型：先在 模型服务 里填好一家的 Key，或在顶栏收藏几个模型")
            local = cfg.read_local_settings(st.local_path)
            mine = G.clean(local.get("model_groups"))
            names = {g["name"] for g in mine}
            name = t["name"] if t["name"] not in names else next(f"{t['name']} {i}" for i in range(2, 99)
                                                                  if f"{t['name']} {i}" not in names)
            mine.append({"id": G.new_id(), "name": name, "mode": t["mode"], "template": body.template, "members": members})
            save(mine)
            return info()

    @router.post("/api/model_groups/use")
    def groups_use(body: UseIn):
        with st.local_settings_lock:
            local = cfg.read_local_settings(st.local_path)
            if not body.id:
                local.pop("main_group", None)
                cfg.write_local_settings(local, st.local_path)
                applied = st.apply_settings()
                return {"ok": True, "applied": applied, **info()}
            g = next((x for x in (st.settings.routes or {}).get("groups") or [] if x["id"] == body.id), None)
            if g is None:
                raise HTTPException(404, "没有这个组")
            lead = next((m for m in g["members"] if m.get("enabled")), None)
            if lead is None:
                why = next((m.get("problem") for m in g["members"] if m.get("problem")), "") or "组里还没有模型"
                raise HTTPException(400, f"这个组里没有能用的模型：{why}")
            p = get_provider(lead["provider"], st.customs()) or {}
            # 日常设置换成组里的第一个能用的（别处——价钱、顶栏、本机判断——照旧认得）；main_group 记着用的是组
            local["provider"] = lead["provider"]
            local["model"] = {**(local.get("model") or {}), "base_url": lead["base_url"], "model": lead["model"],
                              "api_key_env": p.get("key_env", lead.get("key_env", ""))}
            local["main_group"] = g["id"]
            cfg.write_local_settings(local, st.local_path)
            applied = st.apply_settings()
            return {"ok": True, "applied": applied, **info()}

    @router.get("/api/model_groups/log")
    def groups_log():
        log = get_log()
        return {"rows": log.recent() if log is not None else []}

    return router

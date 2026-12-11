"""新模型试用 → 同题 A/B 自动换（进化④b + ④ auto_any，2026-12-08）：
设置里出现没见过的模型（三栏 + **“最近使用”里只存没上岗的**）排队 → 拿她的旧题（含**试过没做对的**）新旧各跑同一套 →
**判分只认程序检查**（检查员 verdict / _judged 一类 AI 评分不参与——12-08 他定的验证规矩）→
新模型严格多对、有效题 ≥2：**自动写日常模型那一栏**（和 /api/switch 同一条写路）+ 通知 + **一键撤回**（存原值）；
差了 / 打平：直说，配置一个字不改。
从 server.py 搬出来的（架构守门：server.py 只许越来越短，tests/test_architecture.py）。"""
from __future__ import annotations

import threading

import os
import time

from . import diagnostics as diag
from . import config as cfg
from . import evals, routing, usage
from .evolve import AB_MIN_VALID, TRIAL_MAX_PER_DAY


class TrialHooks:
    """挂在 AppState 上的薄接口（server.py 只许越来越短——方法本体都在这个模块里）。"""

    def _factory_for_model(self, model: str):
        return factory_for(self, model)

    def _sync_models(self) -> None:
        sync(self)

    def start_study(self) -> bool:
        return start_study(self)

    def trial_now(self):
        return trial_now(self)

    def trial_undo(self) -> dict | None:
        return undo_brief(self)


def factory_for(st, model: str):
    """某个指定模型的做题工厂：在 routes 里找到它、按那栏的地址和 Key 走；就是主模型则按日常设置走。"""
    if st.eval_llm_factory is not None:            # 测试：假模型
        return st.eval_llm_factory
    s = st.settings
    if not s:
        return None
    rs = getattr(s, "routes", None) or {}
    route = next((r for r in rs.values() if isinstance(r, dict) and r.get("model") == model), None)
    if route is None and model != (s.model or ""):
        route = candidate_entry(st, model)         # “最近使用”里只存没上岗的：A/B 也要能跑它
        if route is None:
            return None                            # 配置里找不到这个模型

    def make(_s):
        base = evals._default_llm(s if route is None else routing.settings_for(s, route))
        return routing.RoutedLLM([(routing.label_of(base), base)], gate=st.gate, kind="background") \
            if st.gate else base
    return make


def sync(st) -> None:
    """对一遍配置里的模型（日常 / 复杂 / 后台 + 主模型）：没见过的新模型排队试用。登记出错不影响别的。"""
    ev, s = st.evolver, st.settings
    if ev is None or s is None:
        return
    try:
        rs = getattr(s, "routes", None) or {}
        names = [s.model] + [r.get("model") for r in rs.values() if isinstance(r, dict)]
        local = cfg.read_local_settings(getattr(st, "local_path", None))
        names += [r.get("model") for r in local.get("recent") or [] if isinstance(r, dict)]  # 只存没上岗的也是候选
        ev.sync_models([n for n in names if n])
    except Exception:  # noqa: BLE001
        diag.report_exc('登记新模型')


TRIAL_UNDO_ID = "trial-switch"    # /api/evolve/undo 用这个 id 撤回自动换的模型


def candidate_entry(st, model: str) -> dict | None:
    """候选模型的完整一栏（服务 / 地址 / Key 变量名）：先看路由里解析好的 candidates，再看“最近使用”。
    只按名字认得但找不到地址的返回 None（不换、不跑——没地址的模型没法用）。"""
    s = st.settings
    if s is None:
        return None
    rs = getattr(s, "routes", None) or {}
    c = next((x for x in rs.get("candidates") or [] if isinstance(x, dict) and x.get("model") == model), None)
    provider = str((c or {}).get("provider") or "")
    if not provider:
        try:
            local = cfg.read_local_settings(getattr(st, "local_path", None))
            r = next((x for x in local.get("recent") or [] if isinstance(x, dict) and x.get("model") == model), None)
            provider = str((r or {}).get("provider") or "")
        except Exception:  # noqa: BLE001 — 读不了就当没有这个候选
            return None
    if not provider:
        return None
    env = os.environ if getattr(st, "environ", None) is None else st.environ
    e = routing.entry_of(provider, model, env, st.customs())
    return e if e.get("base_url") else None


def _model_identity(settings) -> tuple:
    """比较试用开始和保存时的日常模型（含服务、地址和选中的模型组）。"""
    routes = getattr(settings, "routes", None) or {}
    return (getattr(settings, "provider", ""), str(getattr(settings, "base_url", "") or "").rstrip("/"),
            getattr(settings, "model", ""), routes.get("main_group", ""))


def apply_switch(st, model: str, *, expected: tuple | None = None) -> bool | None:
    """A/B 证明更好：把日常模型那一栏写成它（和 /api/switch 同一条写路），原值存进撤回记录。
    基准已变化或候选不存在返回 False；写入期间出错返回 None（结果需核对）。"""
    with st.local_settings_lock:
        if expected is not None and (st.settings is None or _model_identity(st.settings) != expected):
            return False
        entry = candidate_entry(st, model)
        if entry is None:
            return False
        try:
            local = cfg.read_local_settings(st.local_path)
            before = {"provider": local.get("provider"), "model": dict(local.get("model") or {}),
                      "main_group": local.get("main_group")}
            cur = st.settings
            local["provider"] = entry.get("provider") or local.get("provider") or ""
            local.pop("main_group", None)             # 换成单个模型：不再用组（和 /api/switch 一致）
            local["model"] = {**(local.get("model") or {}), "base_url": entry.get("base_url") or "",
                              "model": model, "api_key_env": entry.get("key_env") or "",
                              "temperature": getattr(cur, "temperature", None)}
            cfg.write_local_settings(local, st.local_path)
            if st.evolver is not None:
                after = {"provider": local.get("provider"), "model": dict(local.get("model") or {}),
                         "main_group": local.get("main_group")}
                st.evolver.trial_undo_set({"at": time.time(), "model": model, "before": before, "after": after})
            applied = st.apply_settings()
            diag.event("evolve.auto_switch", model=model, base_url=str(entry.get("base_url") or ""),
                       applied=bool(applied))
            return True
        except Exception:  # noqa: BLE001 — 写失败就不算换，别让试用线程崩
            diag.report_exc("自动换模型")
            return None


def undo_brief(st) -> dict | None:
    """能力页用：有没有可撤回的自动换（有就给按钮）。"""
    ev = st.evolver
    if ev is None:
        return None
    x = ev.trial_undo()
    if not isinstance(x, dict):
        return None
    return {"at": x.get("at"), "model": x.get("model"),
            "restored": str((((x.get("before") or {}).get("model")) or {}).get("model") or "")}


def undo_switch(st) -> dict | None:
    """一键撤回：把日常模型那一栏恢复成换之前的原值（12-08 他定：+通知+一键撤回）。"""
    with st.local_settings_lock:
        ev = st.evolver
        if ev is None:
            return None
        x = ev.trial_undo()
        if not isinstance(x, dict):
            return None
        try:
            local = cfg.read_local_settings(st.local_path)
            after = x.get("after")
            if not isinstance(after, dict):
                return {"conflict": True, "message": "旧撤回记录缺少切换后的版本，请检查后手动选择模型。"}
            current = {"provider": local.get("provider"), "model": dict(local.get("model") or {}),
                       "main_group": local.get("main_group")}
            if current != after:
                return {"conflict": True, "message": "日常模型或模型组已变化，为避免覆盖新选择，未撤回。"}
            before = x.get("before") or {}
            if before.get("model"):
                local["model"] = before["model"]
            else:
                local.pop("model", None)              # 原来就没有这一项：恢复成没有
            if before.get("provider"):
                local["provider"] = before["provider"]
            else:
                local.pop("provider", None)
            if before.get("main_group"):
                local["main_group"] = before["main_group"]
            else:
                local.pop("main_group", None)
            cfg.write_local_settings(local, st.local_path)
            applied = st.apply_settings()
            ev.trial_undo_take()
            diag.event("evolve.auto_switch_undo", model=x.get("model"), applied=bool(applied))
            restored = str((before.get("model") or {}).get("model") or "")
            try:
                text = (f"已撤回：日常模型恢复成 {restored or '原来的设置'}" if applied else
                        f"已保存撤回：日常模型将在这轮回答结束后恢复成 {restored or '原来的设置'}")
                st._evolve_notify(text)
            except Exception:  # noqa: BLE001
                pass
            return {"restored": restored or "原来的设置", "applied": bool(applied)}
        except Exception:  # noqa: BLE001
            diag.report_exc("撤回换模型")
            return {"uncertain": True, "message": "撤回结果未确认，请检查当前模型和设置后再决定。"}


def trial_now(st):
    """同题 A/B 试排队里第一个新模型（进化④ auto_any）：证明更好就自动写配置 + 通知（可撤回）；
    差了 / 打平：直说，配置一个字不改。"""
    ev, settings = st.evolver, st.settings
    if ev is None or settings is None:
        return None

    def trial_run(model: str, task: dict) -> dict:
        factory = factory_for(st, model)
        if factory is None:
            return {"passed": False, "error": "配置里找不到这个模型", "model_error": True}
        lessons = [c for _, c in st.lessons_now()]
        skill_dirs = [s["path"] for s in st.skills_now()]
        base = settings
        if model != (settings.model or ""):        # 候选：按它的地址/模型跑（真工厂自己也认得；测试工厂按 s.model 区分新旧）
            entry = candidate_entry(st, model)
            if entry is not None:
                base = routing.settings_for(settings, entry)
        return usage.as_purpose("新模型试用", lambda: evals.run_task(
            task, base, factory, should_stop=lambda: st.busy,
            lessons=lessons, skill_dirs=skill_dirs))

    incumbent = str(settings.model or "") or None
    expected = _model_identity(settings)
    rec = ev.run_model_trial(trial_run, incumbent=incumbent)
    if rec is None:
        return None
    recommended = bool(rec.get("switched"))
    if recommended:
        outcome = apply_switch(st, str(rec.get("model") or ""), expected=expected)
        rec["switched"] = outcome is True
        if outcome is False:
            rec["switch_error"] = "模型设置已变化或候选不可用，未自动切换"
        elif outcome is None:
            rec["switch_uncertain"] = True
            rec["switch_error"] = "自动切换结果未确认，请检查实际模型设置"
        ev.record_trial_outcome(rec)
    ab = rec.get("ab") or {}
    if rec.get("switched"):
        text = (f"同题 A/B：新模型 {rec['model']} 比现在用的 {ab.get('incumbent') or ''} "
                f"多对 {int(ab.get('cand') or 0) - int(ab.get('inc') or 0)} 道"
                f"（{ab.get('valid')} 道有效题，只按程序判分）——已保存日常模型切换，可能要等这轮回答结束后生效；不满意可以在能力页一键撤回。")
    elif recommended:
        text = f"新模型 {rec['model']} 在试用中表现更好，但{rec['switch_error']}；请检查后自己决定。"
    elif rec.get("worse") and ab:
        text = (f"同题 A/B：新模型 {rec['model']} 比现在用的 {ab.get('incumbent') or ''} "
                f"少对 {int(ab.get('inc') or 0) - int(ab.get('cand') or 0)} 道——比现在差，直说；配置没动。")
    elif rec.get("worse"):
        text = (f"新模型 {rec['model']} 试了她的 {rec['n']} 道旧题（现在模型都做对过）：过了 {rec['passed']} 道"
                "——比现在差，直说；换不换你定")
    else:
        text = (f"新模型 {rec['model']} 试了她的 {rec['n']} 道同题：过了 {rec['passed']} 道"
                + (f"（和现任打平 {ab.get('inc')} 道）" if ab else "")
                + "——不比现在差；换不换你定")
    diag.event("evolve.model_trial", model=rec["model"], n=rec["n"], passed=rec["passed"],
               worse=bool(rec["worse"]), switched=bool(rec.get("switched")), at=rec["at"])
    try:
        st._evolve_notify(text)
    except Exception:  # noqa: BLE001 — 通知失败不影响结果已记录
        pass
    return rec


def start_study(st) -> bool:
    """练习优先；练的没有了就试排队的新模型（一天最多 TRIAL_MAX_PER_DAY 个，run_model_trial 自己把关）。"""
    ev = st.evolver
    if ev is None or ev.running or st.agent is None:
        return False
    stt = ev.status()
    if ev.to_study() and stt["studied_today"] < stt["max_study_per_day"]:
        threading.Thread(target=st.study_now, daemon=True, name="evolve-study").start()
        return True
    if stt.get("trial_pending") and stt.get("trial_today", 0) < stt.get("max_trial_per_day", TRIAL_MAX_PER_DAY):
        threading.Thread(target=st.trial_now, daemon=True, name="evolve-trial").start()
        return True
    return False


def kick_after_study(st) -> None:
    """练习跑完了：还有该练的接着练，再试排队的新模型（一天最多 TRIAL_MAX_PER_DAY 个，run_model_trial 自己把关）。

    接着练（12-08 补）：踢练习的那一脚可能撞上前面的练习还在跑（start_study 不开始，之前没人补踢）——
    出包机连续两次红在“练习没跑起来”这类慢机器时序上。练完这一场就把队列里剩下的补上；
    这次练习自己报了错就不再连着踢（免得坏一场接着坏一场）。
    """
    ev = st.evolver
    if ev is None:
        return
    if getattr(ev, "last_error", "") == "" and getattr(st, "study_auto", True) \
            and not st.busy and st.start_study():
        return          # 练习优先（start_study 的规矩）：接着练的这一场自己会再踢下一场
    if ev.trial_queue() and not st.busy:
        threading.Thread(target=st.trial_now, daemon=True, name="evolve-trial").start()

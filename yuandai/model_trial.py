"""新模型试用（进化④b，2026-12-08）：设置里出现没见过的模型，先拿**她做对过的旧题**考一遍——
少对了就直说比现在差，通知 + 能力页显示；**配置一个字不改**（换不换他定，模型选择是他的权限）。
从 server.py 搬出来的（架构守门：server.py 只许越来越短，tests/test_architecture.py）。"""
from __future__ import annotations

import threading

from . import diagnostics as diag
from . import evals, routing, usage
from .evolve import TRIAL_MAX_PER_DAY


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
        return None                                # 配置里找不到这个模型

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
        ev.sync_models([s.model] + [r.get("model") for r in rs.values() if isinstance(r, dict)])
    except Exception:  # noqa: BLE001
        diag.report_exc('登记新模型')


def trial_now(st):
    """试排队里第一个新模型：结果直说（差了就是差了），不自动换。"""
    ev, settings = st.evolver, st.settings
    if ev is None or settings is None:
        return None

    def trial_run(model: str, task: dict) -> dict:
        factory = factory_for(st, model)
        if factory is None:
            return {"passed": False, "error": "配置里找不到这个模型"}
        lessons = [c for _, c in st.lessons_now()]
        skill_dirs = [s["path"] for s in st.skills_now()]
        return usage.as_purpose("新模型试用", lambda: evals.run_task(
            task, settings, factory, should_stop=lambda: st.busy,
            lessons=lessons, skill_dirs=skill_dirs))

    rec = ev.run_model_trial(trial_run)
    if rec is None:
        return None
    text = (f"新模型 {rec['model']} 试了她的 {rec['n']} 道旧题（现在模型都做对过）：过了 {rec['passed']} 道"
            + ("——比现在差，直说；换不换你定" if rec["worse"] else "——不比现在差；换不换你定"))
    diag.event("evolve.model_trial", model=rec["model"], n=rec["n"], passed=rec["passed"],
               worse=bool(rec["worse"]), at=rec["at"])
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
    """练习跑完了：排队的新模型接着试（触发点在 server.study_now 尾巴）。"""
    ev = st.evolver
    if ev is not None and ev.trial_queue() and not st.busy:
        threading.Thread(target=st.trial_now, daemon=True, name="evolve-trial").start()

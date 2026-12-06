"""记忆考试自己考（TOP_AGENT.md〇-1：场景考试进发布关卡）。

以前记忆考试（evals/memory_exam.yaml，20 题）只有他在评估页手点才跑，分数从来没进过发布的决定。现在：
- 装上新版本以后，他一段时间没说话、她也没在忙别的，就用**免费的云端模型**把记忆考试考一遍（整理和回答都用它）。
  不用本机模型（考一遍要一个多小时，占着他的显卡）；没有免费的就不考，不花他的钱、不用他点任何东西。
- 他一开口就停，三小时后空闲再从头考（模型出错太多没考完的，明天再考）；同一个版本考完一次就不再考。分数比上一版掉了很多，再考一次确认（免费模型时好时坏）。
- 结果作为 exam.memory 事件跟着运行记录传到云端；出安装包前 packaging/exam_gate.py 看最新分数，掉了不出包。
- 报告和手点的一样存在 data/evals/（评估页历史里看得到，标着“自动”）。

测试里不自己跑（conftest 把 AUTO 关掉）；从源码跑的开发版（版本号不是 0.16.4 这种）也不考：分数只对发出去的版本有意义。
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

AUTO = True                 # 测试里关掉
IDLE_NEED = 20 * 60         # 他多久没说话才开考
RETRY_GAP = 3 * 3600        # 没考完（他回来了）、没有免费模型，隔多久再试
ERROR_GAP = 24 * 3600       # 模型出错太多没考完（多半是免费额度用完了）：明天再试，别把她白天要用的额度耗光
CONFIRM_DROP = 0.15         # 比上一版低这么多（20 题里 3 题）：再考一次确认
MIN_VALID = 0.8             # 有效的题（不是模型出错）至少占这么多才算考完
RELEASE = re.compile(r"\d+\.\d+\.\d+")


class FreeOnly:
    """只放免费的云端模型过去：本机模型不用（太慢、占显卡），付费的、价钱不知道的都不用。"""

    def __init__(self, base=None):
        self.base = base

    def check(self, kind: str, client: Any) -> str:
        if getattr(client, "local", False):
            return "考试不用本机模型"
        s = getattr(client, "settings", None)
        if s is None:
            return "看不出是哪个模型"
        if not getattr(client, "pool_free", False):
            from .usage import price_of
            prices = None
            try:
                prices = self.base.cost().get("prices") if self.base is not None else None
            except Exception:  # noqa: BLE001
                prices = None
            if not price_of(getattr(s, "model", ""), False, prices).free:
                return "考试只用免费的模型"
        return self.base.check(kind, client) if self.base is not None else ""


class Tally:
    """包一层：记下每次实际是哪个模型答的（免费池里的会换），报告里写用得最多的那个。"""

    def __init__(self, llm):
        self.llm = llm
        self.used: Counter = Counter()

    @property
    def settings(self):
        return getattr(self.llm, "settings", None)

    @property
    def label(self) -> str:
        return self.top() or getattr(self.llm, "label", "")

    def top(self) -> str:
        return self.used.most_common(1)[0][0] if self.used else ""

    def __getattr__(self, name: str):
        return getattr(self.llm, name)        # 别的（take_notice、on_wait……）照原样

    def chat(self, messages, tools=None, on_text=None, on_reasoning=None, on_alive=None):
        from .models import chat_with
        out = chat_with(self.llm, messages, tools, on_text, on_reasoning=on_reasoning, on_alive=on_alive)
        self.used[str(getattr(self.llm, "used", "") or getattr(self.llm, "label", ""))] += 1
        return out


def free_llm(st) -> Any | None:
    """后台那条路里免费的云端模型（连同免费模型池）；一个都没有 = None。"""
    from . import routing
    llm = st.background_llm
    chain = list(getattr(llm, "chain", None) or [(routing.label_of(llm), llm)])
    extra = getattr(llm, "extra", None)
    gate = FreeOnly(getattr(st, "gate", None))
    pool = []
    if extra is not None:
        try:
            pool = list(extra() or [])
        except Exception:  # noqa: BLE001
            pool = []
    if not any(not gate.check("background", c) for _, c in chain + pool):
        return None
    return Tally(routing.RoutedLLM(chain, gate=gate, kind="background", extra=extra))


def state_path(data_dir: Path) -> Path:
    return Path(data_dir) / "evals" / "auto_exam.json"


def load_state(data_dir: Path) -> dict:
    try:
        d = json.loads(state_path(data_dir).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data_dir: Path, state: dict) -> None:
    p = state_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def wants_run(state: dict, version: str, exam_v: str) -> bool:
    """这个版本还要不要考：没考完过要；考完了但比上一版掉了很多、还没确认过的，再考一次。"""
    runs = (state.get("runs") or {}).get(f"{version}|{exam_v}") or []
    if not runs:
        return True
    if len(runs) >= 2:
        return False
    prev = [r for k, rs in (state.get("runs") or {}).items() if k.endswith(f"|{exam_v}") and not k.startswith(f"{version}|")
            for r in rs]
    if not prev:
        return False
    last_prev = max(prev, key=lambda r: r.get("at", 0))
    return runs[0].get("rate", 0) < last_prev.get("rate", 0) - CONFIRM_DROP


def score(report: dict) -> dict:
    s = report.get("summary") or {}
    total, valid = int(s.get("total") or 0), int(s.get("valid") or 0)
    passed = sum(1 for r in report.get("results") or [] if r.get("passed") and not r.get("model_error"))
    complete = bool(report.get("complete")) and total > 0 and valid >= total * MIN_VALID
    return {"passed": passed, "valid": valid, "total": total, "complete": complete,
            "rate": round(passed / valid, 3) if valid else 0.0,
            "failed": [r.get("id") for r in report.get("results") or [] if not r.get("passed") and not r.get("model_error")]}


def tick(st) -> dict:
    """mind_once 里每圈问一次：到时候了就在后台开考。"""
    if not AUTO:
        return {"outcome": "off"}
    from .updates import running
    version = running()
    if not RELEASE.fullmatch(version or ""):
        return {"outcome": "dev"}
    if st.busy or st.eval_status.get("running") or st.improve_status.get("running") or st.reviewing \
            or st.sorting_core or st.idle_for() < IDLE_NEED:
        return {"outcome": "idle"}
    from . import memory_exam
    data_dir = st.settings.data_dir
    state = load_state(data_dir)
    if time.time() < float(state.get("next_at") or 0):
        return {"outcome": "idle"}
    try:
        exam = memory_exam.load_exam(st.memory_exam)
    except Exception:  # noqa: BLE001
        return {"outcome": "no_exam"}
    exam_v = str(exam.get("version") or 0)
    if not wants_run(state, version, exam_v):
        return {"outcome": "done"}
    llm = free_llm(st)
    state["next_at"] = time.time() + RETRY_GAP
    if llm is None:
        state["skipped"] = "没有免费的云端模型"
        save_state(data_dir, state)
        return {"outcome": "no_free_model"}
    save_state(data_dir, state)
    with st.lock:
        if st.eval_status.get("running"):
            return {"outcome": "idle"}
        st.eval_stop.clear()
        st.eval_status = {"running": True, "auto": True, "suite": "memory", "index": 0, "total": len(exam["tasks"]),
                          "current": "", "results": [], "report_id": "", "error": "", "aborted": ""}
    threading.Thread(target=run, args=(st, exam, llm, version, exam_v), daemon=True, name="auto-exam").start()
    return {"outcome": "started"}


def run(st, exam: dict, llm, version: str, exam_v: str) -> dict:
    from . import diagnostics as diag, evals, memory_exam
    data_dir = st.settings.data_dir

    def stop() -> bool:
        return st.eval_stop.is_set() or st.busy or st.idle_for() < 60

    from .server import _eval_brief

    def progress(p: dict) -> None:
        st.eval_status.update(index=p["index"], current=p["current"], results=[_eval_brief(r) for r in p["results"]])
    result: dict = {}
    try:
        report = memory_exam.run_exam(st.settings, exam, llm_factory=lambda _s: llm, keeper_llm_getter=lambda: llm,
                                      on_progress=progress, should_stop=stop, check_first=True)
        report["auto"], report["model"] = True, llm.top() or report.get("model", "")
        result = score(report)
        if report["results"]:
            st.eval_status["report_id"] = evals.save_report(report, data_dir).stem
        st.eval_status["results"] = [_eval_brief(r) for r in report["results"]]
        st.eval_status.update(aborted=report.get("aborted", ""), summary=report.get("summary"))
        if result["complete"]:
            state = load_state(data_dir)
            state.setdefault("runs", {}).setdefault(f"{version}|{exam_v}", []).append(
                {"at": time.time(), "rate": result["rate"], "passed": result["passed"], "valid": result["valid"],
                 "model": report["model"]})
            state["next_at"] = 0            # 考完了：要确认的话下次空闲就考，不用等三小时
            save_state(data_dir, state)
            diag.event("exam.memory", exam_v=exam_v, model=report["model"], seconds=round(time.time() - report["started"]),
                       **{k: result[k] for k in ("passed", "valid", "total", "complete", "rate", "failed")})
        elif (report.get("summary") or {}).get("model_errors") and not report.get("stopped"):
            state = load_state(data_dir)
            state["next_at"] = time.time() + ERROR_GAP
            save_state(data_dir, state)
    except Exception as e:  # noqa: BLE001 — 考试出错不能拖垮别的
        st.eval_status["error"] = f"{type(e).__name__}: {e}"
        diag.report_exc("记忆考试（自动）")
    finally:
        st.eval_status["running"] = False
    return result

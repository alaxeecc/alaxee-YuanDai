# -*- coding: utf-8 -*-
"""带脚本技能的准入自测（⑥-2 第 2 层，12-09）。

save_skill 带 scripts/ 的不直接进库：先暂存 data/sandbox/skill-admit/<名字>/（layer1 检查存时已过），
mind 心跳（mind_once → tick）发现暂存就真跑 evals——用她出的题、带技能/不带技能各跑一遍、
程序+评分员判分（复用 skill_evals 那套，状态和停止按钮共用 skill_eval_status / skill_eval_stop，
和设置页手动跑评估互不并发）。判过的才 save_new 进 data/skills/ 并主动说一声告诉他；
没过的说清哪个用例、什么证据，暂存留着改好了重新 save_skill 再测。

判定（_decide）：跑不通（通过率 <100%）拒；她一次都没想到用这个 Skill 拒（描述没写清楚）；
和这个技能名上一次报告的 with_skill 通过率比，掉了 = 回归变差，拒；装了反而更差（delta<0）拒。
网络抖动/被停下（用例没跑完）不冤枉她：静默重试，最多 MAX_ATTEMPTS 次，之后如实报错。
"""
from __future__ import annotations

import json
import secrets
import shutil
import threading
import time
from pathlib import Path

MAX_ATTEMPTS = 3
_attempts: dict[str, int] = {}          # 每个暂存处重试了几次（同一时间只跑一个，普通 dict 就够）


def new_run_id() -> str:
    return secrets.token_hex(16)


def stage_root(data_dir) -> Path:
    return Path(data_dir) / "sandbox" / "skill-admit"


def _first_pending(data_dir) -> Path | None:
    root = stage_root(data_dir)
    if not root.is_dir():
        return None
    for d in sorted(root.iterdir()):
        m = d / "admit.json"
        if not m.is_file():
            continue
        try:
            meta = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if meta.get("outcome") == "pending":
            return d
    return None


def tick(st) -> dict:
    """mind_once 每圈看一眼：有待测的暂存技能、又没在跑评估，就在后台开跑（线程不挡心跳）。"""
    if getattr(st, "settings", None) is None or getattr(st, "extensions", None) is None:
        return {"outcome": "off"}
    with st.lock:
        if st.skill_eval_status.get("running"):
            return {"outcome": "busy"}
        stage = _first_pending(st.settings.data_dir)
        if stage is None:
            return {"outcome": "none"}
        try:
            meta = json.loads((stage / "admit.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"outcome": "broken"}
        st.skill_eval_stop.clear()
        st.skill_eval_status = {"running": True, "run_id": new_run_id(), "skill": str(meta.get("name") or stage.name),
                                "index": 0, "total": 0, "current": "准备暂存自测…", "report_id": "",
                                "error": "", "summary": None}
    threading.Thread(target=_run_stage, args=(st, stage, meta), daemon=True, name="skill-admit").start()
    return {"outcome": "started", "skill": meta.get("name")}


def _run_stage(st, stage: Path, meta: dict) -> None:
    try:
        _run_stage_inner(st, stage, meta)
    finally:
        with st.lock:
            st.skill_eval_status["running"] = False      # 无论如何放开：手动评估和下一圈心跳都能接着用


def _run_stage_inner(st, stage: Path, meta: dict) -> None:
    from . import evals as evals_mod
    from . import skill_evals as se
    from .skills import _load_skill
    name = str(meta.get("name") or stage.name)
    key = str(stage)
    try:
        skill, err = _load_skill(stage / "SKILL.md", "user")
        if err or skill is None:
            raise ValueError(err or "暂存的 SKILL.md 读不了")
        settings = st.settings
        prev = None
        older = se.list_reports(settings.data_dir, name)   # 上一次报告（这轮还没存，取到的一定是上次的）
        if older and older[0].get("summary"):
            prev = older[0]["summary"]
        factory = st.eval_llm_factory or evals_mod._default_llm
        grader = factory(settings) if st.eval_llm_factory else ((st.agent.verify_llm if st.agent else None)
                                                                or factory(settings))
        suite = se.load_evals(stage)
        with st.lock:
            st.skill_eval_status.update(total=len(suite["evals"]) * 2, current="暂存技能自测中…", error="")
        report = se.run_skill_evals(
            skill, settings, factory, grader,
            on_progress=lambda p: st.skill_eval_status.update(index=p["index"], current=p["current"]),
            should_stop=st.skill_eval_stop.is_set)
        report_id = se.save_report(report, settings.data_dir).stem if report.get("cases") else ""
        outcome, why = _decide(report, prev)
        if outcome == "retry":
            n = _attempts.get(key, 0) + 1
            _attempts[key] = n
            if n < MAX_ATTEMPTS:                          # 网络抖动不冤枉她：静默再来
                with st.lock:
                    st.skill_eval_status.update(report_id=report_id, summary=report.get("summary"), current="")
                return
            outcome, why = "failed", f"试了 {MAX_ATTEMPTS} 次都没跑完：{why}"
        if outcome == "passed":
            library = st.extensions.skills
            s = library.save_new(meta["name"], meta["description"], meta["instructions"],
                                 files=meta.get("files") or {})
            _attempts.pop(key, None)
            shutil.rmtree(stage, ignore_errors=True)
            with st.lock:
                st.skill_eval_status.update(report_id=report_id, summary=report.get("summary"), current="")
            _say(st, f"带脚本的技能 {s.name} 自测通过（你的题全部通过），已进技能库（第 {s.version} 版），现在就生效。")
            return
        meta = {**meta, "outcome": outcome, "why": why, "failed_at": round(time.time(), 3)}
        (stage / "admit.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        _attempts.pop(key, None)
        with st.lock:
            st.skill_eval_status.update(report_id=report_id, summary=report.get("summary"), current="")
        _say(st, f"带脚本的技能 {name} 自测没过：{why}。暂存还留在 {stage}，改好了重新 save_skill 就会再测。")
    except Exception as e:  # noqa: BLE001 — 自测本身出错（读不了、存不了、接口炸）：同样先重试再如实报
        msg = f"{type(e).__name__}: {e}"
        n = _attempts.get(key, 0) + 1
        _attempts[key] = n
        if n < MAX_ATTEMPTS:
            with st.lock:
                st.skill_eval_status.update(current="", error=msg)
            return
        try:
            (stage / "admit.json").write_text(
                json.dumps({**meta, "outcome": "error", "why": msg}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        _attempts.pop(key, None)
        with st.lock:
            st.skill_eval_status.update(current="", error=msg)
        _say(st, f"带脚本的技能 {name} 自测出错（试了 {MAX_ATTEMPTS} 次）：{msg}。暂存在 {stage}。")


def _decide(report: dict, prev: dict | None) -> tuple[str, str]:
    """→ (outcome, why)：passed / failed / retry（retry = 环境问题，别怪技能）。"""
    if report.get("aborted"):
        return "retry", "自测被停下了"
    s = report.get("summary") or {}
    w = s.get("with_skill") or {}
    if not report.get("cases"):
        return "retry", "没跑完任何用例"
    if w.get("failed_runs"):
        return "retry", f"{w['failed_runs']} 次没跑完（多半是模型连接问题）"
    if not w.get("total"):
        return "failed", "用例没有可判的检查条件"
    if w.get("used_skill") == 0:
        return "failed", "她一次都没想到用这个 Skill（" + str(s.get("verdict") or "描述没写清楚什么时候用") + "）"
    pr = float(w.get("pass_rate") or 0)
    if prev:                                            # 先比上一次：更新时退步比“没跑通”说得更准
        ppr = float((prev.get("with_skill") or {}).get("pass_rate") or 0)
        if ppr > pr:
            return "failed", f"回归变差：上次 {ppr:.0%} → 这次 {pr:.0%}"
    if pr < 1.0:
        bad = []
        for c in report.get("cases") or []:
            g = (c.get("with_skill") or {}).get("grading") or {}
            if int(g.get("passed") or 0) < int(g.get("total") or 0):
                miss = "、".join(str(a.get("text") or "")[:40] for a in g.get("assertions") or []
                                if not a.get("passed"))
                bad.append(f"{c.get('id')}（{miss or '没通过'}）")
        return "failed", f"跑不通（通过率 {pr:.0%}）：" + "；".join(bad[:5])
    if float(s.get("delta") or 0) < 0:
        return "failed", "装了这个 Skill 结果反而更差（" + str(s.get("verdict") or "") + "）"
    return "passed", ""


def _say(st, text: str) -> None:
    """告诉他（和提醒/答应的事同一条主动说话的路：进聊天记录 + 桌面通知）。"""
    about = [{"t": time.time(), "tell": "技能自测：" + text[:40]}]
    with st.lock:
        rec = st.sharer.record("said", about, text=text, gesture="") if getattr(st, "sharer", None) else None
        st.agent._history.append({"role": "assistant", "content": text, "proactive": {
            "id": rec["id"] if rec else 0, "t": round(time.time(), 3),
            "about": [a["tell"] for a in about]}})
    st.save_session()
    notify = getattr(st, "desktop_notify", None)
    if notify is not None:
        try:
            notify(text)
        except Exception:  # noqa: BLE001 — 通知弹不出来不影响结论
            pass

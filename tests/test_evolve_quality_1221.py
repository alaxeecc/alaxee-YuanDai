"""自进化反例（2026-12-21）：合成数据、离线、只验证判据；三项挂起能力未启用。"""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import diagnostics
from yuandai.evolve import Evolver, _Abort


def _evolver(tmp_path):
    return Evolver(tmp_path, llm_getter=lambda: None)


def _outcome(ev, t, signal, **extra):
    rec = {"t": t, "user": f"样本{t}", "status": "completed", "signal": signal, "verdict": "", "model": "test",
           "tools": 0, "lessons": [], "skills": []}
    rec.update(extra)
    ev._append(ev.outcomes_path, rec)


def _case(ev, name, passed, at):
    cid = f"own-{int(at * 1000)}"
    task = {"id": cid, "title": name, "prompt": name, "checks": [{"answer_contains": ["好"]}]}
    case = {"id": cid, "created": at, "status": "active", "task": task, "runs": 1, "passes": 1,
            "last_passed": passed, "last_run": at, "source": "user", "lessons_in_play": [], "skills_in_play": []}
    ev._append(ev.cases_path, case)


def _result(task, ok):
    return {"id": task["id"], "passed": ok, "answer": "好" if ok else "",
            "checks": [{"check": "任务正常结束", "ok": True, "detail": ""},
                       {"check": "回答包含 好", "ok": ok, "detail": ""}],
            "status": "completed", "model_error": False, "error": "", "model": "test"}


def _study(ev, runner, teacher):
    case = ev.cases()[0]
    changed = []

    def adopt(lesson, evidence):
        changed.append(("adopt", lesson))
        return "m-new"

    def retire(mid, why):
        changed.append(("retire", mid))

    def save_skill(name, desc, instructions):
        changed.append(("skill", name))
        return ""

    return ev._study_one(case, runner, None, teacher, "", lambda: [], adopt, retire, lambda: False,
                         lambda: [], save_skill, None), changed


class _Scripted:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[0]["content"])
        r = self.replies.pop(0) if self.replies else {"lesson": "", "why": "合成"}
        return {"role": "assistant", "content": json.dumps(r, ensure_ascii=False), "tool_calls": []}


def _teacher(**outcome):
    return _Scripted({"lesson": "合成方法：先核对要求再回答", "why": "合成", **outcome})


def _seeded(tmp_path, weak, held):
    ev = _evolver(tmp_path)
    now = time.time()
    _case(ev, "待学题", False, now - 10)
    for i, ok in enumerate(held):
        _case(ev, f"旧题{i}", ok, now - 8 + i)
    return ev, lambda task, lessons, skills=(): weak(task, lessons, skills)


def _only_candidate_works(task, lessons):
    return _result(task, task["title"] == "待学题" and bool(lessons))


def _better_candidate(task, lessons):
    if task["title"] == "待学题":
        return _result(task, bool(lessons))
    return _result(task, task["title"] == "旧题0" or not lessons)


def test_identical_score_does_not_replace(tmp_path):
    # 备选方法让旧题 2/2→2/2，本题 0→1；逐项对照只把“旧题相同”记为 2/2，不能靠本题总分反转绕过回归约束。
    ev, weak = _seeded(tmp_path, lambda t, ls, ss=(): _only_candidate_works(t, ls) if t["title"] == "待学题"
                       else _result(t, True), [True, True])
    outcome, changed = _study(ev, weak, _teacher())
    assert outcome["result"] == "learned" and changed == [("adopt", "合成方法：先核对要求再回答")]
    assert outcome["result"] == "learned" and changed == [("adopt", "合成方法：先核对要求再回答")]
    assert outcome["change"]["checked"] == 2
    assert outcome["change"]["checked_from"] == {"own": 2, "human": 0}
    assert outcome["change"]["comparison"] == {"valid": 3, "inc": 2, "cand": 3, "regressed": 0}


def test_worse_candidate_does_not_replace(tmp_path):
    ev, weak = _seeded(tmp_path, lambda t, ls, ss=(): _only_candidate_works(t, ls) if t["title"] == "待学题"
                       else _result(t, not ls), [True, True])
    outcome, changed = _study(ev, weak, _teacher())
    assert outcome["result"] == "not_learned" and changed == []
    assert outcome["result"] == "not_learned" and "技能名不合规" in outcome["note"]


def test_bad_version_can_roll_back_without_partial_state(tmp_path):
    ev = _evolver(tmp_path)
    old = ev._log_change("lesson", None, memory_id="old", content="合成旧方法")
    new = ev._log_change("lesson", None, memory_id="new", content="合成新方法", dropped=[("old", "合成旧方法")])
    calls, state = [], {"old": "active", "new": "active"}

    def negate(mid, why):
        calls.append(("negate", mid))
        state[mid] = "negated"
        return True

    def restore(mid):
        calls.append(("restore", mid))
        state[mid] = "active"
        return True

    with pytest.raises(ValueError, match="撤回未完成"):
        ev.undo(new["id"], negate, lambda *_: False)
    assert calls == [] and state == {"old": "active", "new": "active"}
    assert not ev.changes()[1].get("undone")
    ev.undo(new["id"], negate, restore)
    assert calls == [("restore", "old"), ("negate", "new")]
    assert state == {"old": "active", "new": "negated"}
    assert ev.changes()[1]["undone"]


def test_tie_and_worse_scores_do_not_replace():
    from yuandai.evolve import Evolver as E
    ok, bad, err = {"passed": True}, {"passed": False}, {"passed": False, "model_error": True}
    assert E.decide_pair_scores([(ok, ok), (bad, bad)]) == {"valid": 2, "inc": 1, "cand": 1,
                                                           "regressed": 0, "decision": "keep", "reason": "未证明更好"}
    tie = E.decide_pair_scores([(ok, ok), (ok, bad)])
    assert tie["decision"] == "keep" and tie["reason"] == "旧题退步"
    assert E.decide_pair_scores([(err, ok), (err, ok)]) == {"valid": 0, "inc": 0, "cand": 0,
                                                           "regressed": 0, "decision": "keep", "reason": "证据不足"}
    assert E.decide_pair_scores([(bad, ok), (ok, ok)])["decision"] == "adopt"


def test_missing_evidence_does_not_auto_promote(tmp_path):
    ev = _evolver(tmp_path)
    now = time.time()
    _outcome(ev, now - 300, "failed")
    _outcome(ev, now - 200, "unfinished")
    ev._append(ev.outcomes_path, {"t": now - 100, "user": "合成", "status": "completed", "lessons": ["m-old"]})
    pending = ev.pending_evidence(now=now)
    assert pending["third_signal"] == {"enabled": False, "failed": 1, "unfinished": 1,
                                       "requires": ["signal_quality_43", "replay", "verified_reference", "check_case"]}
    assert pending["retire_merge"]["enabled"] is False
    assert pending["pi_method"] == {"enabled": False,
                                    "requires": ["owner_decision", "pi_contract", "write_authorization"]}
    assert not any("m-old" in json.dumps(v, ensure_ascii=False) for v in pending.values())


def test_bad_program_evidence_aborts_and_is_recorded(tmp_path):
    ev, weak = _seeded(tmp_path, lambda t, ls, ss=(): {"passed": True, "status": "completed", "model": "test"}, [True])
    with pytest.raises(_Abort, match="判分"):
        ev._study_one(ev.cases()[0], weak, None, _Scripted(), "", lambda: [], lambda *_: "",
                      lambda *_: None, lambda: False, lambda: [], None, None)
    assert not any(c["case_id"] for c in ev.changes())


def test_trial_requires_program_evidence_not_ai_judgement(tmp_path):
    ev = _evolver(tmp_path)
    now = time.time()
    for i in range(2):
        _case(ev, f"旧题{i}", True, now - 10 + i)
    ev.sync_models(["main-x"])
    ev.sync_models(["main-x", "cand-x"])

    def bad_result(model, task):
        return _result(task, True)

    rec = ev.run_model_trial(bad_result, now=now, incumbent="main-x")
    assert rec is not None and rec["ab"] == {"incumbent": "main-x", "inc": 2, "cand": 2, "valid": 2}
    assert rec["worse"] is False and rec["switched"] is False

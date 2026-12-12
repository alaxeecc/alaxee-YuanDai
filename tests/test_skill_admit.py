# -*- coding: utf-8 -*-
"""⑥-2 带附带文件的技能：沙箱自测过了才准进 data/skills/（12-09）。

EVOLVE_ROADMAP ⑥ 第 2 步「只在沙箱里自测：她自己出的带脚本技能，先在临时文件夹里
跑通 + 回归不变差，才准进 data/skills/」的第 1 层：程序能查的先查死——
路径/大小/后缀合规、.py 编译过、evals/evals.json 结构对（load_evals），
检查在归档之前（没过旧版原样不动），没过的那份留在 data/sandbox/skill-admit 对着改。
第 2 层（真跑 evals + 回归对比）还没做，文档里记着。
"""
from __future__ import annotations

from pathlib import Path

import pytest

import json

from yuandai.skills import SkillLibrary



def _settings(folder, skill_scripts: bool = False):
    from yuandai.config import load_settings
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "work").mkdir(exist_ok=True)
    cfg = folder / "config.yaml"
    cfg.write_text(
        f"working_dir: {folder / 'work'}\n"
        f"data_dir: {folder / 'data'}\n"
        "permissions:\n"
        "  allow_shell: true\n"
        f"  allow_skill_scripts: {'true' if skill_scripts else 'false'}\n",
        encoding="utf-8")
    return load_settings(cfg, env_path=folder / ".env", environ={}, local_path=folder / "local.yaml")


GOOD_PY = "def main():\n    return 1\n"
BAD_PY = "def main(:\n    return 1\n"                      # 语法错
def _evals_ok(name):
    return json.dumps({"skill_name": name, "evals": [{"id": 1, "prompt": "问一句", "assertions": ["答了"]}]}, ensure_ascii=False)


def _evals_script(name):
    return json.dumps({"skill_name": name, "evals": [{"id": 1, "prompt": "让它跑一遍", "assertions": ["跑通了"]}]}, ensure_ascii=False)


@pytest.fixture
def lib(tmp_path):
    return SkillLibrary(None, tmp_path / "data" / "skills", tmp_path / "data" / "skills-state.json")


def _stage(lib, name):
    return lib.user_dir.parent / "sandbox" / "skill-admit" / name


def test_scripts_admitted_after_sandbox_check(lib):
    s = lib.save_new("csv-tidy", "整理 CSV", "1. 看列", files={"scripts/run.py": GOOD_PY})
    assert (s.path / "scripts" / "run.py").read_text(encoding="utf-8") == GOOD_PY
    assert "scripts/run.py" in s.files() and s.needs_shell()
    assert not _stage(lib, "csv-tidy").exists()           # 过了：暂存清掉


def test_broken_script_rejected_old_version_intact(lib):
    lib.save_new("tea-notes", "记录喝茶", "第一版", files={"scripts/run.py": GOOD_PY})
    with pytest.raises(ValueError) as e:
        lib.save_new("tea-notes", "记录喝茶", "第二版", files={"scripts/run.py": BAD_PY})
    assert "编译不过" in str(e.value)
    s = lib.get("tea-notes")
    assert "第一版" in s.body()                            # 旧版原样（检查在归档之前）
    assert (s.path / "scripts" / "run.py").read_text(encoding="utf-8") == GOOD_PY
    assert lib.history("tea-notes") == []                 # 失败没在历史里留痕
    assert _stage(lib, "tea-notes").is_dir()              # 没过的那份留在沙箱里对着改
    assert (_stage(lib, "tea-notes") / "scripts" / "run.py").read_text(encoding="utf-8") == BAD_PY


def test_bad_paths_and_shapes_rejected(lib):
    cases = [
        ({"../evil.py": "x"}, "相对路径"),
        ({"scripts/notes.txt": "x"}, "能执行的脚本"),
        ({"run.py": "x"}, "只能放在"),
        ({"evals/other.json": "{}"}, "evals.json"),
        ({"scripts/empty.py": "   "}, "非空"),
        ({"scripts/big.py": "x" * 200_001}, "太长"),
        ("not-a-dict", "键值对"),
    ]
    for files, msg in cases:
        with pytest.raises(ValueError) as e:
            lib.save_new("x-skill", "d", "i", files=files)
        assert msg in str(e.value), (files, e.value)
    assert not (lib.user_dir / "x-skill").exists()        # 一条都没入库


def test_evals_structure_gate(lib):
    ok = lib.save_new("q-ask", "d", "i", files={"evals/evals.json": _evals_ok("q-ask")})
    assert "evals/evals.json" in ok.files()
    with pytest.raises(ValueError) as e:
        lib.save_new("q-bad", "d", "i", files={"evals/evals.json": '{"skill_name": "q-bad", "evals": []}'})
    assert "没有 evals 列表" in str(e.value)
    with pytest.raises(ValueError) as e:
        lib.save_new("q-syntax", "d", "i", files={"evals/evals.json": "{oops"})
    assert "不是合法的 JSON" in str(e.value)


def test_evals_referenced_files_must_come_along(lib):
    def _need(name):
        return json.dumps({"skill_name": name, "evals": [{"id": 1, "prompt": "p", "files": ["references/data.csv"], "assertions": ["a"]}]}, ensure_ascii=False)

    with pytest.raises(ValueError) as e:
        lib.save_new("q-miss", "d", "i", files={"evals/evals.json": _need("q-miss")})
    assert "不在技能文件夹里" in str(e.value)                # 引用的文件没一起给 → 拦
    s = lib.save_new("q-full", "d", "i",
                     files={"evals/evals.json": _need("q-full"), "references/data.csv": "a,b\n1,2\n"})
    assert "references/data.csv" in s.files() and "evals/evals.json" in s.files()


def test_plain_text_skill_creates_no_staging(lib):
    lib.save_new("plain", "d", "i")
    assert not (lib.user_dir.parent / "sandbox" / "skill-admit").exists()


class _Reg:
    def __init__(self):
        self.tools = {}
        self.providers = []

    def register(self, t):
        self.tools[t.name] = t

    def add_provider(self, fn):
        self.providers.append(fn)


def test_tool_wrapper_messages(lib):
    from yuandai.skills import register_skill_tools
    reg = _Reg()
    register_skill_tools(reg, lib)
    fn = reg.tools["save_skill"].fn
    bad = fn(name="my-skill", description="d", instructions="i", files={"scripts/run.py": BAD_PY})
    assert bad.startswith("错误：") and "编译不过" in bad
    staged = fn(name="my-skill2", description="d", instructions="i",
                files={"scripts/run.py": GOOD_PY, "evals/evals.json": _evals_ok("my-skill2")})
    assert staged.startswith("已暂存") and "别在回答里依赖它" in staged   # 带脚本：暂存真跑，不直接进库
    no_quiz = fn(name="my-skill4", description="d", instructions="i", files={"scripts/run.py": GOOD_PY})
    assert "给自己出题" in no_quiz                     # 带脚本没题：不收
    plain = fn(name="my-skill3", description="d", instructions="i")
    assert plain.startswith("已保存") and "暂存" not in plain


# ===================== ⑥-2 第 2 层：暂存 + 真跑自测才入库 =====================

def _stage_fixture(lib, name="demo-skill"):
    return lib.stage_new(name, "演示", "1. 跑", files={"scripts/run.py": GOOD_PY, "evals/evals.json": _evals_script(name)})


def test_stage_new_pending_and_requires_own_questions(lib):
    stage = _stage_fixture(lib)
    assert (stage / "SKILL.md").is_file() and (stage / "scripts" / "run.py").is_file()
    import json
    meta = json.loads((stage / "admit.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "pending" and meta["name"] == "demo-skill"
    assert meta["files"]["scripts/run.py"] == GOOD_PY      # 入库时要用的 payload
    assert lib.get("demo-skill") is None                   # 还没进库
    with pytest.raises(ValueError) as e:                   # 带脚本没题：不收
        lib.stage_new("no-quiz", "d", "i", files={"scripts/run.py": GOOD_PY})
    assert "给自己出题" in str(e.value)
    with pytest.raises(ValueError) as e:                   # 没有脚本不走暂存
        lib.stage_new("text-only", "d", "i", files={"evals/evals.json": _evals_script("text-only")})
    assert "只有带脚本" in str(e.value)


def test_save_skill_routes_scripts_to_staging(lib):
    from yuandai.skills import register_skill_tools
    reg = _Reg()
    register_skill_tools(reg, lib)
    fn = reg.tools["save_skill"].fn
    out = fn(name="demo-skill", description="演示", instructions="1. 跑",
             files={"scripts/run.py": GOOD_PY, "evals/evals.json": _evals_script("demo-skill")})
    assert out.startswith("已暂存") and "别在回答里依赖它" in out and lib.get("demo-skill") is None
    out2 = fn(name="plain2", description="d", instructions="i", files={"evals/evals.json": _evals_ok("plain2")})
    assert out2.startswith("已保存")                        # 没脚本：直接进库（layer1 照旧）


def _report(pr=1.0, used=1, failed_runs=0, delta=0.5, aborted="", bad_ids=()):
    cases = []
    for cid in ("t1", "t2"):
        if cid in bad_ids:
            grading = {"passed": 0, "total": 1,
                       "assertions": [{"text": "跑通了", "passed": False, "evidence": "没跑"}]}
        else:
            grading = {"passed": 1, "total": 1,
                       "assertions": [{"text": "跑通了", "passed": True, "evidence": "ok"}]}
        cases.append({"id": cid, "with_skill": {"grading": grading, "status": "completed",
                                                "skills_used": ["demo-skill"] if used else []},
                      "without_skill": {"grading": grading, "status": "completed"}})
    return {"aborted": aborted, "cases": cases, "skill": "demo-skill",
            "summary": {"delta": delta, "verdict": "装了更好",
                        "with_skill": {"pass_rate": pr, "failed_runs": failed_runs, "used_skill": used,
                                       "total": 2, "passed": int(pr * 2), "runs": 2},
                        "without_skill": {"pass_rate": 0.5}}}


def test_decide_all_branches():
    from yuandai.skill_admit import _decide
    assert _decide(_report(), None) == ("passed", "")
    assert _decide(_report(aborted="你点了停止"), None)[0] == "retry"
    assert _decide(_report(failed_runs=1), None)[0] == "retry"
    assert _decide(_report(used=0), None)[0] == "failed"   # 一次都没想到用
    out, why = _decide(_report(pr=0.5, bad_ids=("t1",)), None)
    assert out == "failed" and "跑不通" in why and "t1" in why
    out, why = _decide(_report(pr=0.5), {"with_skill": {"pass_rate": 1.0}})
    assert out == "failed" and "回归变差" in why            # 更新退步：说得比“没跑通”更准
    assert _decide(_report(pr=1.0), {"with_skill": {"pass_rate": 1.0}})[0] == "passed"   # 持平不算退步
    assert _decide(_report(pr=1.0), {"with_skill": {"pass_rate": 0.8}})[0] == "passed"
    assert _decide(_report(delta=-0.2), None)[0] == "failed"


class _St:
    def __init__(self, settings, library):
        import threading
        from types import SimpleNamespace
        self.settings = settings
        self.lock = threading.RLock()
        self.skill_eval_status = {"running": False}
        self.skill_eval_stop = threading.Event()
        self.eval_llm_factory = lambda s: object()          # 评分员给个假的：run 被 monkeypatch，不碰真模型
        self.agent = SimpleNamespace(_history=[], verify_llm=None)
        self.extensions = SimpleNamespace(skills=library)
        self.sharer = None
        self.desktop_notify = None
        self.said = []
        self.save_session = lambda: None
        self.save_session_calls = 0

    def save_session(self):                                  # noqa: F811 — 实例属性换成方法
        self.save_session_calls += 1


def _patch_run(monkeypatch, report, prev=None, said=None):
    from yuandai import skill_evals as se
    monkeypatch.setattr(se, "run_skill_evals", lambda *a, **k: report)
    monkeypatch.setattr(se, "list_reports", lambda data_dir, name: ([{"summary": prev}] if prev else []))
    monkeypatch.setattr(se, "save_report", lambda r, d: d / "r1.json")
    monkeypatch.setattr("yuandai.skill_admit._say",
                        lambda st, text: (said if said is not None else []).append(text))


def test_run_stage_pass_admits_and_clears_stage(lib, tmp_path, monkeypatch):
    st = _St(_settings(tmp_path), lib)
    stage = _stage_fixture(lib)
    said = []
    _patch_run(monkeypatch, _report(), said=said)
    from yuandai import skill_admit
    skill_admit._run_stage(st, stage, {"name": "demo-skill", "description": "演示",
                                       "instructions": "1. 跑", "files": {"scripts/run.py": GOOD_PY,
                                                                         "evals/evals.json": _evals_script("demo-skill")}})
    s = lib.get("demo-skill")
    assert s is not None and "scripts/run.py" in s.files()  # 真进库了
    assert not stage.exists()                               # 暂存清掉
    assert st.skill_eval_status["running"] is False         # finally 放开
    assert said and "自测通过" in said[0]


def test_run_stage_fail_keeps_stage_and_reports(lib, tmp_path, monkeypatch):
    st = _St(_settings(tmp_path), lib)
    stage = _stage_fixture(lib)
    said = []
    _patch_run(monkeypatch, _report(pr=0.5, bad_ids=("t1",)), said=said)
    from yuandai import skill_admit
    meta = {"name": "demo-skill", "description": "演示", "instructions": "1. 跑",
            "files": {"scripts/run.py": GOOD_PY, "evals/evals.json": _evals_script("demo-skill")}}
    skill_admit._run_stage(st, stage, meta)
    import json
    assert lib.get("demo-skill") is None
    assert stage.exists()                                   # 暂存留着改
    m = json.loads((stage / "admit.json").read_text(encoding="utf-8"))
    assert m["outcome"] == "failed" and "跑不通" in m["why"]
    assert said and "没过" in said[0]


def test_run_stage_retries_on_flaky_then_errors(lib, tmp_path, monkeypatch):
    from yuandai import skill_admit
    st = _St(_settings(tmp_path), lib)
    stage = _stage_fixture(lib)
    said = []
    meta = {"name": "demo-skill", "description": "演示", "instructions": "1. 跑",
            "files": {"scripts/run.py": GOOD_PY, "evals/evals.json": _evals_script("demo-skill")}}
    _patch_run(monkeypatch, _report(failed_runs=2), said=said)
    skill_admit._run_stage(st, stage, meta)
    import json
    key = str(stage)
    assert skill_admit._attempts.get(key) == 1 and said == []   # 第 1 次：静默重试
    assert json.loads((stage / "admit.json").read_text(encoding="utf-8"))["outcome"] == "pending"
    skill_admit._attempts[key] = skill_admit.MAX_ATTEMPTS - 1
    skill_admit._run_stage(st, stage, meta)
    m = json.loads((stage / "admit.json").read_text(encoding="utf-8"))
    assert m["outcome"] == "failed" and "试了" in m["why"] and said  # 试满：如实报
    skill_admit._attempts.pop(key, None)


def test_tick_spawns_thread_and_guards(lib, tmp_path, monkeypatch):
    from yuandai import skill_admit
    st = _St(_settings(tmp_path), lib)
    assert skill_admit.tick(st) == {"outcome": "none"}       # 没暂存
    stage = _stage_fixture(lib)
    captured = {}

    class _Thread:
        def __init__(self, target=None, args=(), daemon=None, name=None):
            captured["target"] = target

        def start(self):
            captured["started"] = True

    monkeypatch.setattr(skill_admit, "threading", type("M", (), {"Thread": _Thread}))
    out = skill_admit.tick(st)
    assert out == {"outcome": "started", "skill": "demo-skill"}
    assert captured["target"] is skill_admit._run_stage
    assert st.skill_eval_status["running"] is True           # 手动评估的 409 闸也看得见
    st.skill_eval_status["running"] = True
    assert skill_admit.tick(st) == {"outcome": "busy"}       # 正在跑不重入
    skill_admit._attempts.pop(str(stage), None)


def test_server_wires_admit_into_mind():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "yuandai" / "server.py").read_text(encoding="utf-8")
    assert "from . import browser_exam, exam_auto, memory_exam, skill_admit" in text
    assert '"admit": skill_admit.tick(self)' in text

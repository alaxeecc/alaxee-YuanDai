"""GASP 一键脚本：在 UE 外只测挑动画、改名、走路速度这些纯函数，以及 ue_body gasp 命令怎么开编辑器、怎么接第 2 步。"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from yuandai import ue_body

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gasp_import", ROOT / "yuandai/assets/ue/gasp_import.py")
gi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gi)

# GASP 风格的名字（一部分来自公开的动画列表，一部分是同样命名习惯的待机 / 蹲）
NAMES = [
    "M_Neutral_Walk_Loop_F", "M_Neutral_Walk_Loop_B", "M_Neutral_Walk_Loop_FL", "M_Neutral_Walk_Loop_F_L_20",
    "M_Neutral_Walk_Loop_RR_offset", "M_Neutral_Walk_Pivot_F_B_Lfoot", "M_Neutral_Walk_Start_F_Lfoot",
    "M_Neutral_Walk_Hourglass_RL_FL_Rfoot", "M_Neutral_Run_Loop_F", "M_Neutral_Jog_Loop_F",
    "M_Neutral_Stand_Idle_Loop", "M_Neutral_Stand_Idle_Loop_Lean", "M_Neutral_Stand_Idle_Break_01",
    "M_Neutral_Stand_Idle_Break_02", "M_Neutral_Stand_Idle_Turn_L_90", "M_Neutral_Stand_Idle_Additive",
    "M_Neutral_Crouch_Idle_Loop", "M_Neutral_Crouch_Walk_Loop_F", "M_Neutral_Stand_Idle_Loop_Rifle",
]


def test_pick_takes_plain_forward_walk_and_standing_loops():
    c = gi.pick(NAMES)
    assert c["walk"] == ["M_Neutral_Walk_Loop_F"]
    assert c["pose_stand"] == ["M_Neutral_Stand_Idle_Loop"]
    assert c["idle"] == ["M_Neutral_Stand_Idle_Break_01", "M_Neutral_Stand_Idle_Break_02"]
    assert c["pose_squat"] == ["M_Neutral_Crouch_Idle_Loop"]


def test_pick_never_takes_run_turn_additive_or_weapon():
    c = gi.pick(NAMES)
    every = [n for lst in c.values() for n in lst]
    for bad in ("Run", "Jog", "Turn", "Additive", "Rifle", "Lean", "Pivot", "Start", "Hourglass", "offset"):
        assert not any(bad in n for n in every), bad


def test_pick_falls_back_when_names_are_different():
    c = gi.pick(["Walk_Fwd", "Idle", "Idle_Look_Around", "Run_Fwd"])
    assert c["walk"] == ["Walk_Fwd"]
    assert c["pose_stand"] == ["Idle"]
    assert c["idle"] == ["Idle_Look_Around"]
    assert c["pose_squat"] == []


def test_pick_caps_counts_and_prefers_neutral():
    names = [f"Stand_Idle_Loop_{i}" for i in range(6)] + ["M_Neutral_Stand_Idle_Loop"]
    c = gi.pick(names)
    assert len(c["pose_stand"]) == gi.MAX_STAND
    assert c["pose_stand"][0] == "M_Neutral_Stand_Idle_Loop"


def test_targets_names_match_what_yuandai_body_looks_for():
    t = gi.targets({"walk": ["W"], "pose_stand": ["A", "B"], "idle": ["X", "Y"], "pose_squat": ["C"]})
    assert t == {"W": "walk", "A": "pose_stand", "B": "pose_stand_2", "X": "idle_1", "Y": "idle_2", "C": "pose_squat"}
    body = importlib.util.spec_from_file_location("yb", ROOT / "yuandai/assets/ue/yuandai_body.py")
    yb = importlib.util.module_from_spec(body)
    body.loader.exec_module(yb)
    assert yb.category("walk") == "walk"
    assert yb.category("idle_1") == "idle"
    assert yb.pose_key("pose_stand_2") == "stand_2"
    assert yb.pose_choices("stand", {"stand": ["a"], "stand_2": ["b"]}) == ["a", "b"]


def test_replaced_only_touches_the_kinds_gasp_replaces():
    for n in ("walk", "Walk_01", "A_walk", "idle_stretch", "AM_idle_2", "pose_stand", "pose_squat_2"):
        assert gi.replaced(n), n
    for n in ("wave_01", "laugh", "pose_sit", "talk_2", "greet", "shy"):
        assert not gi.replaced(n), n


def test_walk_rate():
    assert gi.walk_rate(150.0, 1.0) == round(110 / 150, 3)
    assert gi.walk_rate(0.0, 1.2) is None          # 原地走（没有根运动）量不出
    assert gi.walk_rate(1000.0, 1.0) is None       # 太快，不像走路
    assert gi.walk_rate(100.0, 0.0) is None


def test_target_project_from_script_location(tmp_path, monkeypatch):
    p = tmp_path / "Unreal Projects" / "KpopGirlRyu"
    (p / "Content" / "Python").mkdir(parents=True)
    assert gi.project_dir_of_script(str(p / "Content" / "Python" / "gasp_import.py")) == str(p)
    assert gi.project_dir_of_script(str(tmp_path / "x.py")) == ""
    monkeypatch.setenv("YD_GASP_TARGET", "D:/x")
    assert gi.target_project() == "D:/x"
    assert gi.same_dir(str(p), str(p) + "/")
    assert not gi.same_dir(str(p), "")


def test_run_needs_unreal():
    import pytest
    with pytest.raises(RuntimeError):
        gi.run()


def _project(root: Path, name: str, assoc: str = "5.8") -> Path:
    d = root / name
    d.mkdir(parents=True)
    (d / f"{name}.uproject").write_text(json.dumps({"EngineAssociation": assoc}), encoding="utf-8")
    return d


def test_find_editor_from_launcher_list(tmp_path, monkeypatch):
    proj = _project(tmp_path, "GASP")
    eng = tmp_path / "Epic Games" / "UE_5.8"
    exe = eng / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    dat = tmp_path / "LauncherInstalled.dat"
    dat.write_text(json.dumps({"InstallationList": [
        {"AppName": "UE_5.4", "InstallLocation": str(tmp_path / "nope")},
        {"AppName": "UE_5.8", "InstallLocation": str(eng)}]}), encoding="utf-8")
    assert ue_body.find_editor(proj / "GASP.uproject", dat) == exe
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path / "pf"))
    assert ue_body.find_editor(proj / "GASP.uproject", tmp_path / "missing.dat") is None
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))          # 默认位置：<Program Files>/Epic Games/UE_5.8
    assert ue_body.find_editor(proj / "GASP.uproject", tmp_path / "missing.dat") == exe


def test_install_copies_gasp_script(tmp_path):
    t = _project(tmp_path, "KpopGirlRyu")
    ue_body.install(t, tmp_path / "data")
    assert (t / "Content" / "Python" / "gasp_import.py").read_text(encoding="utf-8") == \
        (ROOT / "yuandai/assets/ue/gasp_import.py").read_text(encoding="utf-8")


def test_gasp_runs_editor_then_retargets_in_open_project(tmp_path, monkeypatch):
    g, t = _project(tmp_path, "GASP"), _project(tmp_path, "KpopGirlRyu")
    exe = tmp_path / "UnrealEditor.exe"
    exe.write_text("", encoding="utf-8")
    calls = {}

    def runner(cmd, env, timeout):
        calls["cmd"], calls["env"] = cmd, env
        (t / "Saved").mkdir(exist_ok=True)
        (t / "Saved" / "yuandai_gasp.json").write_text("{}", encoding="utf-8")
        (g / "Saved").mkdir(exist_ok=True)
        (g / "Saved" / "yuandai_gasp_report.txt").write_text("成功\nwalk: M_Neutral_Walk_Loop_F", encoding="utf-8")

    sent = {}

    def fake_run_python(code, token, host="127.0.0.1", port=0, timeout=0):
        sent["code"], sent["token"] = code, token
        return {"ok": True, "output": "成功\nwalk ← M_Neutral_Walk_Loop_F"}

    monkeypatch.setattr(ue_body, "run_python", fake_run_python)
    out = ue_body.gasp(g, t, tmp_path / "data", editor=exe, runner=runner)
    cmd = calls["cmd"] if isinstance(calls["cmd"], str) else " ".join(calls["cmd"])
    assert "GASP.uproject" in cmd and "-run=pythonscript" in cmd and "-nullrhi" in cmd
    assert str(t / "Content" / "Python" / "gasp_import.py") in cmd
    assert calls["env"]["YD_GASP_TARGET"] == str(t) and calls["env"]["YD_GASP_AUTORUN"] == "1"
    assert "gasp_import.run()" in sent["code"] and sent["token"]
    text = "\n".join(out)
    assert "GASP 那边：成功" in text and "她的项目那边：成功" in text


def test_gasp_stops_when_export_left_no_manifest(tmp_path, monkeypatch):
    g, t = _project(tmp_path, "GASP"), _project(tmp_path, "KpopGirlRyu")
    exe = tmp_path / "UnrealEditor.exe"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(ue_body, "run_python", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不该跑")))
    out = ue_body.gasp(g, t, tmp_path / "data", editor=exe, runner=lambda *a, **k: None)
    text = "\n".join(out)
    assert "没有留下结果" in text and "第 2 步不做" in text


def test_gasp_rejects_same_project(tmp_path):
    import pytest
    t = _project(tmp_path, "KpopGirlRyu")
    with pytest.raises(ValueError):
        ue_body.gasp(t, t, tmp_path / "data", editor=tmp_path / "x.exe", runner=lambda *a, **k: None)


def test_pick_real_gasp_names_prefers_relaxed():
    """用户电脑上 GASP（UE 5.8）里真实的名字（远黛 2026-11-26 列出来的）。"""
    names = ["M_Relaxed_Walk_Loop_F", "M_Neutral_Walk_Loop_F", "M_Relaxed_Stand_Idle_Loop", "M_Neutral_Stand_Idle_Loop",
             "M_Relaxed_Stand_Idle_Break_v02", "M_Relaxed_Stand_Idle_Break_v05", "M_Relaxed_Stand_Idle_Break_v09",
             "M_Relaxed_Stand_Idle_Break_v12", "M_Neutral_Crouch_Idle_Loop"]
    c = gi.pick(names)
    assert c["walk"] == ["M_Relaxed_Walk_Loop_F"]
    assert c["pose_stand"][:2] == ["M_Relaxed_Stand_Idle_Loop", "M_Neutral_Stand_Idle_Loop"]
    assert c["idle"] == ["M_Relaxed_Stand_Idle_Break_v02", "M_Relaxed_Stand_Idle_Break_v05",
                         "M_Relaxed_Stand_Idle_Break_v09", "M_Relaxed_Stand_Idle_Break_v12"]
    assert c["pose_squat"] == ["M_Neutral_Crouch_Idle_Loop"]

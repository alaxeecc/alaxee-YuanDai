# -*- coding: utf-8 -*-
"""⑥ 带脚本的技能（会执行代码）：默认关（权限开关管）、开了跑在 data/sandbox、沙箱外的写法拦一层（12-09）。

对应 docs/EVOLVE_ROADMAP.md ⑥ 第 1 步“先做沙箱和权限”——EVOLVE.md 记着
“还没做：带脚本的技能（会执行代码，要先有沙箱和权限设计）”，这里就是那份设计的落地：
① allow_skill_scripts 默认关（打开走“放宽权限”的 Windows Hello 确认）；
② 开了以后命令在 data/sandbox 里跑（相对的技能路径先变绝对）；
③ 命令里的写法指向沙箱外面的，报出路径不执行（读不拦）。拦不全，边界还是①这个开关。
"""
from __future__ import annotations

import sys
from pathlib import Path

from yuandai.config import load_settings
from yuandai.tools import (ToolRegistry, _absolutize_skill_paths, _is_skill_script,
                           _sandbox_dir, _skill_script_writes_outside)


def _settings(folder, skill_scripts: bool = False):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "work").mkdir(exist_ok=True)
    cfg = folder / "config.yaml"
    cfg.write_text(
        f"working_dir: {folder / 'work'}\n"
        f"data_dir: {folder / 'data'}\n"
        "permissions:\n"
        "  allow_shell: true\n"                          # shell 常开：这些测试专测技能脚本那道闸
        f"  allow_skill_scripts: {'true' if skill_scripts else 'false'}\n",
        encoding="utf-8")
    return load_settings(cfg, env_path=folder / ".env", environ={}, local_path=folder / "local.yaml")


def test_skill_script_detection():
    yes = ["python skills/demo/scripts/run.py",
           r"powershell C:\data\skills\t\scripts\a.ps1",
           "bash /opt/x/skills/y/scripts/job.sh",
           "python data/skills/demo/rebuild.py"]           # 脚本后缀也算（不只 scripts/ 下）
    no = ["cat skills/demo/SKILL.md", "dir skills", "python helper.py", "pip install skillz"]
    for c in yes:
        assert _is_skill_script(c), c
    for c in no:
        assert not _is_skill_script(c), c


def test_gate_off_refuses_both_command_tools(tmp_path):
    st = _settings(tmp_path)
    assert st.allow_skill_scripts is False                # 默认关
    tools = ToolRegistry(st)
    out = tools._run_command("python skills/demo/scripts/run.py")
    assert "默认关" in out and "设置 → 权限" in out
    out2 = tools._start_command("python skills/demo/scripts/run.py", name="t")
    assert "默认关" in out2


def test_gate_on_runs_script_in_sandbox(tmp_path):
    st = _settings(tmp_path, skill_scripts=True)
    script_dir = Path(st.working_dir) / "skills" / "demo" / "scripts"
    script_dir.mkdir(parents=True)
    (script_dir / "where.py").write_text(
        "import os\nprint('CWD=' + os.getcwd().replace(chr(92), '/'))\n", encoding="utf-8")
    out = ToolRegistry(st)._run_command(f"{sys.executable} skills/demo/scripts/where.py")
    assert "CWD=" in out, out                           # 真跑起来了
    assert "/sandbox" in out, out                       # 且 cwd 是 data/sandbox（相对路径先变绝对了）


def test_writes_outside_sandbox_are_refused(tmp_path):
    st = _settings(tmp_path, skill_scripts=True)
    tools = ToolRegistry(st)
    out = tools._run_command(f"python skills/demo/scripts/run.py copy {tmp_path}/a.txt {tmp_path}/b.txt")
    assert "沙箱外面" in out and "a.txt" in out and "没有执行" in out
    assert not (tmp_path / "b.txt").exists()


def test_write_check_helpers():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        sb = _sandbox_dir(Path(d) / "data")
        assert _skill_script_writes_outside("del " + str(Path(d) / "x.txt"), sb) != ""
        assert _skill_script_writes_outside("python skills/a/scripts/b.py", sb) == ""   # 没有写法
        assert _skill_script_writes_outside("copy x.txt y.txt", sb) == ""               # 都在沙箱里
    base = Path("/base")
    out = _absolutize_skill_paths("python skills/a/scripts/x.py --flag", base)
    assert str(base / "skills" / "a" / "scripts" / "x.py") in out and "--flag" in out
    same = "python /already/abs/skills/a/scripts/x.py"
    assert _absolutize_skill_paths(same, base) == same                                  # 绝对的不动


def test_settings_model_and_webui_toggle():
    from yuandai.server import Permissions
    assert Permissions().allow_skill_scripts is False
    assert Permissions(allow_skill_scripts=True).model_dump()["allow_skill_scripts"] is True
    root = Path(__file__).resolve().parents[1]
    html = (root / "yuandai" / "webui" / "index.html").read_text(encoding="utf-8")
    js = (root / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")
    assert 'id="p-skill-scripts"' in html                 # 设置 → 权限有这一行
    assert "s.permissions.allow_skill_scripts" in js      # 读
    assert "allow_skill_scripts: " in js                  # 写回

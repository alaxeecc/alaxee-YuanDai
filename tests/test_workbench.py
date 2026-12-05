"""她的工作台（workbench.py）：改他的 git 项目先拿副本、在副本里跑命令和检查、过了才合并、能撤回；
不是 git 项目的文件改之前留底；她装的 Python 包不进远黛自己的 Python。不联网、不需要 API Key。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry
from yuandai.workbench import MERGED, OPEN, UNDONE, Workbench, register_tools

pytestmark = [pytest.mark.skipif(shutil.which("git") is None, reason="要 git"),
              pytest.mark.skipif(sys.platform == "win32", reason="命令用的是 sh 写法")]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def site(tmp_path):
    """他的一个 git 项目（像 alaxee-Personal-Site）。"""
    repo = tmp_path / "work" / "site"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Alaxee")
    git(repo, "config", "user.email", "a@example.com")
    (repo / "index.html").write_text("<h1>old</h1>\n", encoding="utf-8")
    (repo / "check.sh").write_text("grep -q new index.html\n", encoding="utf-8")
    (repo / ".gitignore").write_text("node_modules/\n.env\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    return repo


@pytest.fixture
def reg(tmp_path):
    s = Settings(working_dir=tmp_path / "work", data_dir=tmp_path / "data", model="fake", allow_shell=True)
    r = ToolRegistry(s)
    bench = Workbench(s.data_dir)
    register_tools(r, bench)
    r.task_id = "t1"
    return r, bench


def test_first_write_in_a_git_project_goes_to_a_copy(reg, site):
    r, bench = reg
    out = r.call("write_file", {"path": str(site / "index.html"), "content": "<h1>new</h1>\n"})
    assert "副本" in out and "workbench_finish" in out
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>old</h1>\n"          # 他的项目没动
    copy = Path(bench.open_copies("t1")[0]["copy"])
    assert (copy / "index.html").read_text(encoding="utf-8") == "<h1>new</h1>\n"
    assert bench.root in copy.parents
    # 之后读这个项目、在里面跑命令，都是副本里的
    assert "new" in r.call("read_file", {"path": str(site / "index.html")})
    assert "new" in r.call("run_command", {"command": "cat index.html", "cwd": str(site)})
    assert "new" in r.call("run_command", {"command": f"cat {site}/index.html"})
    assert [t for t, _ in bench.drain("t1")] == ["copy"]


def test_finish_runs_the_check_and_only_merges_when_it_passes(reg, site):
    r, bench = reg
    r.call("write_file", {"path": str(site / "index.html"), "content": "<h1>oops</h1>\n"})
    out = r.call("workbench_finish", {"summary": "改标题", "check": "sh check.sh"})
    assert "检查没过" in out and "没有合并" in out
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>old</h1>\n"
    assert bench.open_copies("t1")                                       # 副本留着接着改
    r.call("edit_file", {"path": str(site / "index.html"), "old_text": "oops", "new_text": "new"})
    out = r.call("workbench_finish", {"summary": "改标题", "check": "sh check.sh"})
    assert "已经合并回 site" in out, out
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>new</h1>\n"
    assert "远黛：改标题" in git(site, "log", "-1", "--format=%s")
    assert git(site, "status", "--porcelain") == ""
    assert not bench.open_copies("t1") and git(site, "worktree", "list").count("\n") == 0
    c = bench.state("t1")["copies"][0]
    assert c["status"] == MERGED and c["files"] == ["index.html"]
    types = [t for t, _ in bench.drain("t1")]
    assert types == ["copy", "check", "check", "merged"]
    # 撤回：退掉那次合并（新加一次提交）
    res = bench.undo("t1")
    assert res["ok"], res
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>old</h1>\n"
    assert bench.state("t1")["copies"][0]["status"] == UNDONE
    assert bench.brief("t1")["undoable"] is False


def test_merge_refuses_when_his_project_has_uncommitted_changes_to_the_same_file(reg, site):
    r, bench = reg
    r.call("write_file", {"path": str(site / "index.html"), "content": "<h1>new</h1>\n"})
    (site / "index.html").write_text("<h1>his own edit</h1>\n", encoding="utf-8")
    out = r.call("workbench_finish", {"summary": "改标题", "skip_check": True})
    assert "合并回 site 没成" in out
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>his own edit</h1>\n"
    assert bench.open_copies("t1")[0]["status"] == OPEN


def test_node_modules_and_env_are_available_but_never_committed(reg, site):
    r, bench = reg
    (site / "node_modules" / "pkg").mkdir(parents=True)
    (site / "node_modules" / "pkg" / "index.js").write_text("x", encoding="utf-8")
    (site / ".env").write_text("TOKEN=1", encoding="utf-8")
    r.call("write_file", {"path": str(site / "index.html"), "content": "<h1>new</h1>\n"})
    copy = Path(bench.open_copies("t1")[0]["copy"])
    assert (copy / "node_modules" / "pkg" / "index.js").exists() and (copy / ".env").exists()
    out = r.call("workbench_finish", {"summary": "x", "skip_check": True})
    assert "已经合并" in out, out
    files = git(site, "show", "--name-only", "--format=", "HEAD^2")
    assert files == "index.html"
    assert (site / "node_modules" / "pkg" / "index.js").exists()           # 收副本时没顺着链接删掉真的


def test_finish_without_changes_just_closes_the_copy(reg, site):
    r, bench = reg
    r.call("write_file", {"path": str(site / "index.html"), "content": "<h1>old</h1>\n"})
    assert "没改东西" in r.call("workbench_finish", {"summary": "x"})
    assert not bench.open_copies("t1")


def test_detect_check(tmp_path):
    b = Workbench(tmp_path / "data")
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "package.json").write_text('{"scripts": {"build": "vite build", "test": "vitest"}}', encoding="utf-8")
    assert b.detect_check(tmp_path / "a") == "npm run build"
    (tmp_path / "b" / "tests").mkdir(parents=True)
    assert b.detect_check(tmp_path / "b") == "python -m pytest -q -x"
    assert b.detect_check(tmp_path) == ""


def test_plain_files_are_saved_before_changing_and_undo_puts_them_back(reg, tmp_path):
    r, bench = reg
    f = tmp_path / "work" / "notes" / "clash.yaml"
    f.parent.mkdir(parents=True)
    f.write_text("port: 7890\n", encoding="utf-8")
    r.call("edit_file", {"path": str(f), "old_text": "7890", "new_text": "7897"})
    r.call("write_file", {"path": str(f), "content": "broken"})
    r.call("write_file", {"path": str(f.parent / "new.txt"), "content": "hi"})
    assert f.read_text(encoding="utf-8") == "broken"
    assert bench.brief("t1")["undoable"]
    res = bench.undo("t1")
    assert res["ok"], res
    assert f.read_text(encoding="utf-8") == "port: 7890\n"                 # 回到这个任务第一次改之前
    assert not (f.parent / "new.txt").exists()


def test_no_task_or_no_workbench_means_old_behaviour(tmp_path, site):
    s = Settings(working_dir=tmp_path / "work", data_dir=tmp_path / "data", model="fake", allow_shell=True)
    r = ToolRegistry(s)
    r.call("write_file", {"path": str(site / "index.html"), "content": "direct"})
    assert (site / "index.html").read_text(encoding="utf-8") == "direct"


def test_own_program_and_data_are_not_his_projects(tmp_path, site):
    b = Workbench(tmp_path / "data", protected=lambda: [site, None])
    assert b.repo_of(site / "index.html") is None
    b2 = Workbench(tmp_path / "data")
    assert b2.repo_of(site / "sub" / "new.txt") == site.resolve()
    inner = tmp_path / "data" / "ventures" / "v1"
    inner.mkdir(parents=True)
    git(inner, "init", "-q")
    assert b2.repo_of(inner / "a.txt") is None


def test_python_hook_only_affects_her_commands(tmp_path):
    b = Workbench(tmp_path / "data")
    lib = tmp_path / "purelib"
    lib.mkdir()
    assert b.install_hook(lib)
    probe = ("import site, sys, os; site.addsitedir(sys.argv[1]); "
             "i = [n for n, x in enumerate(sys.path) if 'site-packages' in x or x == os.environ.get('YUANDAI_WORK_PY')]; "
             "print(sys.path[i[0]]); print(os.environ.get('PIP_TARGET', '-')); import json; print(json.__name__)")
    env = {k: v for k, v in os.environ.items() if k not in ("YUANDAI_WORK_PY", "PIP_TARGET")}
    plain = subprocess.run([sys.executable, "-c", probe, str(lib)], env=env, capture_output=True, text=True, encoding="utf-8").stdout
    assert str(b.py_lib) not in plain and plain.split("\n")[1] == "-"     # 远黛自己运行时：什么都不变
    env.update(b.py_env())
    hers = subprocess.run([sys.executable, "-c", probe, str(lib)], env=env, capture_output=True, text=True, encoding="utf-8").stdout
    assert hers.split("\n")[0] == str(b.py_lib) and hers.split("\n")[1] == str(b.py_lib)


def test_agent_reminds_once_about_unmerged_copy_and_records_events(tmp_path, site):
    s = Settings(working_dir=tmp_path / "work", data_dir=tmp_path / "data", model="fake", allow_shell=True,
                 max_steps=10)
    tools = ToolRegistry(s)
    bench = Workbench(s.data_dir)
    register_tools(tools, bench)

    def call(name, args, cid):
        return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}

    llm = MockLLM([
        call("write_file", {"path": str(site / "index.html"), "content": "<h1>new</h1>\n"}, "c1"),
        {"role": "assistant", "content": "改好了。", "tool_calls": []},
        call("workbench_finish", {"summary": "改标题", "check": "sh check.sh"}, "c2"),
        {"role": "assistant", "content": "改好了，检查过了，已经合并。", "tool_calls": []},
    ] + [{"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'}] * 3)
    agent = Agent(s, llm, tools, FileMemoryService(s.memory_file))
    agent.progress = lambda _l: None
    agent.acceptance = False
    res = agent.chat("把网站标题改成 new")
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>new</h1>\n"
    reminded = [m for msgs in llm.calls for m in msgs if "还没合并回他的项目" in str(m.get("content"))]
    assert reminded
    types = [e["type"] for e in agent.tasks.events(res.task_id)]
    assert "workbench.copy" in types and "workbench.unmerged" in types and "workbench.merged" in types


def test_server_wires_the_workbench_and_he_can_undo_from_the_task_page(tmp_path, site):
    import httpx
    from fastapi.testclient import TestClient

    from yuandai.server import AppState, create_app
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path / 'work'}\ndata_dir: {tmp_path / 'data'}\npermissions:\n  allow_shell: true\n",
                   encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                  environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert {"workbench_finish", "workbench_discard"} <= set(st.agent.tools.all_tools())
        assert st.workbench.py_ready is False                          # 测试里不往这个 Python 放 .pth
        run = st.agent.tasks.start(goal="改网站标题")
        tools = st.agent.tools
        tools.task_id = run.task_id
        tools.call("write_file", {"path": str(site / "index.html"), "content": "<h1>new</h1>\n"})
        assert "已经合并" in tools.call("workbench_finish", {"summary": "改标题", "skip_check": True})
        run.update(status="completed")
        card = next(t for t in c.get("/api/tasks/overview").json()["done"] if t["task_id"] == run.task_id)
        assert card["workbench"]["undoable"] and card["workbench"]["copies"][0]["status"] == "merged"
        assert c.get(f"/api/tasks/{run.task_id}").json()["workbench"]["copies"][0]["files"] == ["index.html"]
        r = c.post(f"/api/tasks/{run.task_id}/workbench/undo").json()
        assert r["ok"] and not r["workbench"]["undoable"]
        assert (site / "index.html").read_text(encoding="utf-8") == "<h1>old</h1>\n"
        assert st.agent.tasks.meta(run.task_id)["status"] == "completed"          # 撤回不改任务状态
        assert "workbench.undone" in [e["type"] for e in st.agent.tasks.events(run.task_id)]
        assert c.post("/api/tasks/nope/workbench/undo").status_code == 404


def test_pip_installs_are_recorded_with_where_they_went(tmp_path):
    b = Workbench(tmp_path / "data")
    b.saw_pip("t", "python -m pip install openpyxl -q")
    b.saw_pip("t", 'cd x && "D:\\AData\\ComfyUI_windows_portable\\python_embeded\\python.exe" -m pip install "pyglet<2" -q')
    b.saw_pip("t", "dir && echo hi")
    b.install_hook(tmp_path)
    b.saw_pip("t", "pip install formulas -i https://pypi.tuna.tsinghua.edu.cn/simple")
    b.saw_pip("t", "C:/proj/.venv/Scripts/pip.exe install x")
    got = [(d["into"], d["command"][:12]) for t, d in b.drain("t")]
    assert [g[0] for g in got] == ["program", "other", "workbench", "other"], got


def test_scratch_files_are_not_merged_into_his_project(reg, site):
    """12-06 她改自己代码时写了 _patch_honesty.py、_patch2～6.py 六个补丁脚本，合并时一起进了他的项目：临时文件不带进去。"""
    r, bench = reg
    r.call("write_file", {"path": str(site / "index.html"), "content": "<h1>new</h1>\n"})
    for name in ("_patch_honesty.py", "_patch2.py", "tmp_check.txt", "pytest_full.log"):
        r.call("write_file", {"path": str(site / name), "content": "x\n"})
    r.call("write_file", {"path": str(site / "patch_notes.md"), "content": "正经文件\n"})
    out = r.call("workbench_finish", {"summary": "改标题", "check": "sh check.sh"})
    assert "已经合并回 site" in out and "临时文件没带进去" in out and "_patch_honesty.py" in out, out
    assert (site / "index.html").read_text(encoding="utf-8") == "<h1>new</h1>\n"
    assert (site / "patch_notes.md").is_file()
    for name in ("_patch_honesty.py", "_patch2.py", "tmp_check.txt", "pytest_full.log"):
        assert not (site / name).exists()
    assert sorted(bench.state("t1")["copies"][0]["files"]) == ["index.html", "patch_notes.md"]

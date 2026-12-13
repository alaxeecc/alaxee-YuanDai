"""她自己修程序（self_repair.py）：在副本里改 → 程序检查、跑全部测试 → 他点同意才改进程序，能撤回。

用临时的 git 仓库当“程序”（一个小包 + 测试），不碰真的程序文件夹。"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import self_repair as sr
from yuandai.models import MockLLM
from yuandai.self_repair import SelfRepair

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="没有 git")

BUGGY = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    # 2026-12-02：以前写成了减法\n    return a + b\n"
NEW_TEST = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "prog"
    (root / "tests").mkdir(parents=True)
    (root / "calc.py").write_text(BUGGY, encoding="utf-8")
    (root / "tests" / "test_other.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (root / "conftest.py").write_text("", encoding="utf-8")       # 让 pytest 从仓库根导入 calc
    (root / ".gitignore").write_text("/data/\n__pycache__/\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root


class FakeAgent:
    """在副本里照着 edits 改文件，回答 answer。"""

    def __init__(self, code: Path, edits: dict, answer="原因：加法写成了减法\n改了什么：改回加法\n怎么验证的：加了测试",
                 status="completed", stop=False):
        self.code, self.edits, self.answer, self.status, self.stop = code, edits, answer, status, stop
        self.prompts = []

    def chat(self, prompt, should_stop=None, **_):
        self.prompts.append(prompt)
        for rel, text in self.edits.items():
            (self.code / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.code / rel).write_text(text, encoding="utf-8")
        return SimpleNamespace(status=self.status, answer=self.answer, error="")


def make(tmp_path, repo, edits, **kw):
    told, recorded, agents = [], [], []
    rp = SelfRepair(tmp_path / "data", repo, notify=lambda w, d: told.append((w, d)),
                    record=lambda item, t, data: recorded.append((t, data)))

    def make_agent(code):
        a = FakeAgent(code, edits, **kw)
        agents.append(a)
        return a
    return rp, make_agent, told, recorded, agents


def test_fix_tested_proposed_applied_and_undone(tmp_path, repo):
    rp, make_agent, told, recorded, agents = make(tmp_path, repo, {"calc.py": FIXED, "tests/test_calc.py": NEW_TEST})
    out = rp.request("calc.add 算出来的数不对，2 加 3 得 -1", "他说：加法怎么是减的")
    assert "记下了（fix001）" in out and "别跟他说已经修好了" in out
    assert "已经记着了" in rp.request("calc.add 算出来的数不对，2 加 3 得 -1")     # 同一个问题不重复记
    item = rp.due()
    r = rp.run(item, make_agent, should_stop=lambda: False, allow_shell=True)
    assert r["outcome"] == "proposed", rp.get("fix001")
    x = rp.get("fix001")
    assert x["status"] == sr.PROPOSED and sorted(x["files"]) == ["calc.py", "tests/test_calc.py"]
    assert "2 passed" in x["tests"] and x["answer"].startswith("原因：")
    assert "calc.add 算出来的数不对" in agents[0].prompts[0] and "他说的" in agents[0].prompts[0]
    assert "run_command" in agents[0].prompts[0]                       # 能运行命令：让她自己跑相关测试
    assert told and "点同意" in told[0][0]
    assert recorded[-1][0] == "selfrepair.proposed" and "return a + b" in recorded[-1][1]["patch"]
    assert (repo / "calc.py").read_text(encoding="utf-8") == BUGGY      # 他同意以前程序没变
    assert not (tmp_path / "data" / "self_repair" / "fix001" / "code").exists()   # 副本收掉了
    assert "worktree" not in git(repo, "worktree", "list").split("\n", 1)[-1]
    x = rp.apply("fix001")
    assert (repo / "calc.py").read_text(encoding="utf-8") == FIXED and x["status"] == sr.APPLIED
    log = git(repo, "log", "-1", "--format=%an|%s")
    assert log.startswith("远黛|远黛自己修：calc.add")
    assert recorded[-1][0] == "selfrepair.applied"
    with pytest.raises(ValueError):
        rp.apply("fix001")                                             # 不能同意两次
    rp.undo("fix001")
    assert (repo / "calc.py").read_text(encoding="utf-8") == BUGGY and rp.get("fix001")["status"] == sr.UNDONE


def test_merged_by_the_developer_is_marked_and_not_offered_again(tmp_path, repo):
    """开发者审过她还没被同意的改动、原样合进了新版（他 git pull 以后）：不再让他点同意；改过再合的，套不上就说对不上。"""
    rp, make_agent, told, recorded, agents = make(tmp_path, repo, {"calc.py": FIXED, "tests/test_calc.py": NEW_TEST})
    rp.request("calc.add 算出来的数不对，2 加 3 得 -1")
    rp.request("另一处：calc.add 的说明写错了，应该写加法")
    assert rp.run(rp.due(), make_agent, should_stop=lambda: False)["outcome"] == "proposed"
    assert rp.status()["items"][-1]["status"] == sr.PROPOSED                        # 还没合：照样等他同意
    patch = tmp_path / "data" / "self_repair" / "fix001" / "fix.patch"
    git(repo, "apply", "--index", str(patch))                                       # 开发者原样合进 main，他更新了
    git(repo, "commit", "-qm", "合进远黛修的 fix001")
    info = rp.status()
    x = next(i for i in info["items"] if i["id"] == "fix001")
    assert x["status"] == sr.MERGED and x["status_text"] == "已经在新版里了"
    assert recorded[-1][0] == "selfrepair.merged"                                  # 云端看得到
    with pytest.raises(ValueError, match="不能同意"):
        rp.apply("fix001")
    # 第二条：开发者改过再合（和她的不一样）→ 不算在新版里；点同意时说对不上
    rp2, make2, _, rec2, _ = make(tmp_path / "b", repo, {"calc.py": FIXED + "# 她写的说明\n",
                                                         "tests/test_calc2.py": NEW_TEST})
    rp2.request("calc 的注释要改")
    assert rp2.run(rp2.due(), make2, should_stop=lambda: False)["outcome"] == "proposed"
    (repo / "calc.py").write_text(FIXED + "# 开发者改过的说明\n", encoding="utf-8")
    git(repo, "commit", "-qam", "开发者自己改了同一处")
    assert rp2.status()["items"][0]["status"] == sr.PROPOSED
    with pytest.raises(ValueError, match="对不上了"):
        rp2.apply("fix001")


@pytest.mark.parametrize("edits, why", [
    ({}, "没改代码"),
    ({"calc.py": FIXED}, "没有加测试"),
    ({"calc.py": FIXED, "tests/test_calc.py": NEW_TEST, ".env": "KEY=1"}, "不许改的文件"),
    ({"calc.py": FIXED, "tests/test_calc.py": NEW_TEST, "data/x.txt": "1", "config.yaml": "a: 1"}, "不许改的文件"),
    ({"calc.py": BUGGY.replace("a - b", "a * b"), "tests/test_calc.py": NEW_TEST}, "测试没通过"),
])
def test_program_checks_not_the_model(tmp_path, repo, edits, why):
    rp, make_agent, told, recorded, _ = make(tmp_path, repo, edits)
    rp.request("calc.add 算错了，2 加 3 不等于 5")
    r = rp.run(rp.due(), make_agent, should_stop=lambda: False)
    x = rp.get("fix001")
    assert r["outcome"] == sr.FAILED and why in x["error"], x
    assert not told and recorded[-1][0] == "selfrepair.failed"
    assert (repo / "calc.py").read_text(encoding="utf-8") == BUGGY


def test_breaking_an_old_test_fails_but_already_broken_tests_dont_count(tmp_path, repo):
    # 改坏了原来能过的测试：不算修好
    breaks = {"calc.py": FIXED, "tests/test_calc.py": NEW_TEST, "tests/test_other.py": "def test_ok():\n    assert False\n"}
    rp, make_agent, *_ = make(tmp_path, repo, breaks)
    rp.request("calc.add 算错了，2 加 3 不等于 5")
    rp.run(rp.due(), make_agent, should_stop=lambda: False)
    assert "这次改坏的" in rp.get("fix001")["error"] and "test_other.py::test_ok" in rp.get("fix001")["error"]
    # 他电脑上原来就过不了的测试：不是这次改坏的，照样算修好
    (repo / "tests" / "test_windows.py").write_text("def test_win():\n    assert False\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a test that always fails here")
    rp2, make_agent2, *_ = make(tmp_path / "b", repo, {"calc.py": FIXED, "tests/test_calc.py": NEW_TEST})
    rp2.request("calc.add 算错了，2 加 3 不等于 5")
    assert rp2.run(rp2.due(), make_agent2, should_stop=lambda: False)["outcome"] == "proposed"
    assert "原来的版本上也挂" in rp2.get("fix001")["tests"]


def test_interrupted_goes_back_to_the_queue_and_discard_is_remembered(tmp_path, repo):
    rp, make_agent, *_ = make(tmp_path, repo, {"calc.py": FIXED}, status="stopped")
    rp.request("calc.add 算错了，2 加 3 不等于 5", source="self")
    r = rp.run(rp.due(), make_agent, should_stop=lambda: True)
    x = rp.get("fix001")
    assert r["outcome"] == "retry" and x["status"] == sr.QUEUED and "他来找你说话了" in x["error"]
    assert rp.due() is None                                            # 过一会儿再修
    rp.discard("fix001")
    assert "他没要" in rp.request("calc.add 算错了，2 加 3 不等于 5！", source="self")   # 她自己别再提
    assert "记下了" in rp.request("calc.add 算错了，2 加 3 不等于 5！", source="him")   # 他又说了：照记


def test_unavailable_without_a_git_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    rp = SelfRepair(tmp_path / "data", plain)
    assert "不是 git 仓库" in rp.unavailable()
    assert "改不了自己的程序" in rp.request("某个工具老是报错，应该能用")


def installed_app(tmp_path) -> Path:
    """装好的程序文件夹的样子：程序 + 测试 + 自带的 Python（不进仓库），没有 .git。"""
    app = tmp_path / "app"
    (app / "tests").mkdir(parents=True)
    (app / "calc.py").write_text(BUGGY, encoding="utf-8")
    (app / "tests" / "test_other.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (app / "conftest.py").write_text("", encoding="utf-8")
    (app / "python").mkdir()
    (app / "python" / "python.exe").write_bytes(b"x" * 10)
    (app / "installed.json").write_text("{}", encoding="utf-8")
    return app


def test_installed_build_fixes_itself_without_the_developer(tmp_path):
    """2026-12-03 他：“她还是不能自己进化吗，光依赖你不是个好主意”。装好的程序（没有 git 仓库）以前只能把毛病记进云端等开发者，
    现在第一次修时把程序文件夹变成仓库（自带的 Python 不进去），和从 git 拿下来的一样：在副本里改、跑测试、他同意就改进程序。"""
    app = installed_app(tmp_path)
    info = {"version": "2026.1203.2000", "sha": "abcdef1234", "repo": "a/b"}
    recorded = []
    rp = SelfRepair(tmp_path / "data", app, installed=lambda: info,
                    record=lambda item, t, d: recorded.append((item.get("id"), t, d)))
    # 以前“安装包装的”修不了、记成没修成的那条：能修以后重新排上
    rp._save([{"id": "fix001", "t": 1, "updated": 1, "problem": "回复变成纯文字、不发语音条了", "evidence": "",
               "source": "him", "key": "", "status": sr.FAILED, "attempts": 0,
               "error": "这是安装包装的远黛，程序文件夹里没有能安全改和撤回的代码副本"}])
    assert rp.unavailable() == ""
    out = rp.request("calc.add 算出来的数不对，2 加 3 得 -1", "他说：加法怎么是减的")
    assert "副本里改" in out and "新版里修" not in out and not any(t == "selfrepair.reported" for _i, t, _d in recorded)
    agents = []

    def make_agent(code):
        a = FakeAgent(code, {"calc.py": FIXED, "tests/test_calc.py": NEW_TEST})
        agents.append(a)
        return a
    r = rp.run(rp.get("fix002"), make_agent, should_stop=lambda: False)
    assert r["outcome"] == "proposed", rp.get("fix002")
    assert (app / ".git").exists() and (app / ".gitignore").exists()
    tracked = git(app, "ls-files").split()
    assert "calc.py" in tracked and "tests/test_other.py" in tracked
    assert not any(f.startswith("python/") or f == "installed.json" for f in tracked)      # 自带的 Python 不进仓库
    assert git(app, "log", "--format=%s").strip().splitlines()[-1].startswith("安装版 v2026.1203.2000（abcdef1）")
    assert rp.get("fix001")["status"] == sr.QUEUED and rp.get("fix001")["error"] == ""      # 重新排上了
    assert any(t == "selfrepair.adopted" and d["revived"] == ["fix001"] for _i, t, d in recorded)
    assert "中文注释" in agents[0].prompts[0] and "PROJECT_STATE.md" not in agents[0].prompts[0]   # 安装包里没有这两份文档
    rp.apply("fix002")
    assert (app / "calc.py").read_text(encoding="utf-8") == FIXED and rp.get("fix002")["status"] == sr.APPLIED

    # 他更新了：新版安装包把程序文件盖掉（她改的没了），别的文件也变了 → 新版记下来，她改过的再改上
    (app / "calc.py").write_text(BUGGY, encoding="utf-8")
    (app / "tests" / "test_calc.py").unlink()
    (app / "new.py").write_text("X = 1\n", encoding="utf-8")
    info["version"], info["sha"] = "2026.1204.0900", "1234567890"
    assert rp.prepare() == ""
    assert (app / "calc.py").read_text(encoding="utf-8") == FIXED and (app / "tests" / "test_calc.py").exists()
    log = git(app, "log", "--format=%s").splitlines()
    assert log[0].startswith("远黛自己修（更新后再改上）") and log[1].startswith("更新到 v2026.1204.0900")
    assert "new.py" in git(app, "ls-files").split()
    assert recorded[-1][1] == "selfrepair.reapplied" and rp.get("fix002")["status"] == sr.APPLIED

    # 再更新：开发者把她的改动原样合进了新版 → 标成“已经在新版里了”，不再改一遍
    info["version"] = "2026.1205.0900"
    assert rp.prepare() == ""
    assert rp.get("fix002")["status"] == sr.MERGED and recorded[-1][1] == "selfrepair.merged"


def test_installed_build_gets_git_itself_and_needs_shipped_tests(tmp_path, monkeypatch):
    """电脑上没有 git：自己下一个免安装的 MinGit（这里换成假的：把真的 git 链过去）。安装包没带测试的老版本：说清楚要更新。"""
    import os
    app = installed_app(tmp_path)
    info = {"version": "2026.1203.2000", "sha": "abc"}
    real = shutil.which("git")
    fetched = []

    def fake_fetch(target: Path):
        fetched.append(target)
        if os.name == "nt":
            import subprocess
            target.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cmd", "/c", "mklink", "/J", str(target / "cmd"), str(Path(real).parent)],
                           check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            (target / "cmd").mkdir(parents=True)
            (target / "cmd" / "git").symlink_to(real)

    rp = SelfRepair(tmp_path / "data", app, installed=lambda: info, git="no-such-git-here", fetch_git=fake_fetch)
    assert rp.unavailable() == ""
    assert rp.prepare() == "" and fetched == [tmp_path / "data" / "tools" / "mingit"]
    assert rp.git.endswith(("git", "git.exe")) and (app / ".git").exists()
    assert rp.prepare() == "" and len(fetched) == 1                     # 下过一次就用下好的
    rp2 = SelfRepair(tmp_path / "data", app, installed=lambda: info, git="no-such-git-here", fetch_git=fake_fetch)
    assert rp2._find_git() and len(fetched) == 1

    def broken(target):
        raise RuntimeError("下载地址都用不了")
    old = installed_app(tmp_path / "old")
    rp3 = SelfRepair(tmp_path / "data3", old, installed=lambda: info, git="no-such-git-here", fetch_git=broken)
    assert "下载地址都用不了" in rp3.prepare() and "下载地址都用不了" in rp3.unavailable()
    shutil.rmtree(old / "tests")
    assert "没带测试" in SelfRepair(tmp_path / "data4", old, installed=lambda: info).unavailable()
    rp4 = SelfRepair(tmp_path / "data5", app, installed=lambda: {}, python=str(tmp_path / "py" / "pythonw.exe"))
    assert rp4.python.endswith("pythonw.exe")                                 # 旁边没有 python.exe：照用
    (tmp_path / "py").mkdir()
    (tmp_path / "py" / "python.exe").write_bytes(b"")
    rp5 = SelfRepair(tmp_path / "data5", app, python=str(tmp_path / "py" / "pythonw.exe"))
    assert rp5.python.endswith("python.exe") and not rp5.python.endswith("pythonw.exe")

def test_crash_detection_and_forbidden_paths():
    assert sr.crash_of("read_file", "错误：工具 read_file 执行失败：AttributeError: 'NoneType'") == "AttributeError"
    assert sr.crash_of("read_file", "错误：工具 read_file 执行失败：ConnectError: 连不上") == ""     # 外部原因
    assert sr.crash_of("browser__x", "错误：工具 browser__x 执行失败：KeyError: 1") == ""          # 别人的程序
    assert all(sr.forbidden(p) for p in (".env", "x/.env", "config.yaml", "data/a", "memory/x.js", "AGENTS.md"))
    assert not any(sr.forbidden(p) for p in ("yuandai/agent.py", "tests/test_x.py", "docs/config.yaml"))


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c-{name}-{len(args)}", "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def test_server_finds_crashes_fixes_when_idle_and_he_approves_in_the_page(tmp_path, repo):
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    st.repair_root = repo
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert st.repair.project == repo                               # 千万别拿真的程序文件夹来试
        assert {"fix_myself", "my_fixes"} <= set(st.agent.tools.all_tools())
        # 自带的工具崩了：记下来（他不用说）
        st._program_problems([{"user": "算一下", "stumbles": [
            {"tool": "calc_tool", "err": "错误：工具 calc_tool 执行失败：AttributeError: 'NoneType' object has no attribute 'x'"},
            {"tool": "browser__click", "err": "错误：工具 browser__click 执行失败：KeyError: 1"}]}], [])
        items = st.repair.items()
        assert len(items) == 1 and items[0]["source"] == "self" and "calc_tool" in items[0]["problem"]
        # 她摸索的经验没帮上、被换掉（进化记录真实的样子，evolve._log_change 写出来的）：也记下来
        retired = st.evolver._log_change("retire", None, why="同样的错又出了 3 次", dropped=[("m-1", "先点上传按钮再传")],
                                         checked=0, tool="browser__browser_file_upload", err="Error: no modal state")
        st._program_problems([], [retired])
        stuck = [i for i in st.repair.items() if i["key"] == "stuck:browser__browser_file_upload"]
        assert len(stuck) == 1 and "先点上传按钮再传" in stuck[0]["evidence"], st.repair.items()
        st.repair.discard(stuck[0]["id"])
        assert st.repair_once(wait=True)["outcome"] == "idle"           # 他刚还在：不修
        st.repair_llm_factory = lambda s: MockLLM([
            call("write_file", path="calc.py", content=FIXED),
            call("write_file", path="tests/test_calc.py", content=NEW_TEST),
            say("原因：加法写成了减法\n改了什么：改回加法\n怎么验证的：加了测试")])
        r = st.repair_once(force=True, wait=True)
        assert r["outcome"] == "proposed" and r.get("files"), r
        info = c.get("/api/self_repair").json()
        x = next(i for i in info["items"] if "calc_tool" in i["problem"])
        assert x["status"] == "proposed" and x["status_text"] == "修好了，等你同意" and info["unavailable"] == ""
        assert "+    return a + b" in c.get(f"/api/self_repair/{x['id']}").json()["patch"]
        from yuandai.reminders import SELFFIX
        rem = [i for i in st.agent.reminders.pending() if i.get("by") == SELFFIX]   # 要跟他说一声（半夜就等到早上）
        assert len(rem) == 1 and "点同意" in rem[0]["what"] and "加法写成了减法" in rem[0]["said"]
        prompt = st.agent.reminders.prompt_for(rem[0])
        assert "别说成已经生效了" in prompt and "她自己修程序" in prompt
        task = st.tasks.meta(st.repair.get(x["id"])["task_id"])
        assert task["goal"].startswith("她自己修程序：") and task["status"] == "completed"
        assert any(e["type"] == "selfrepair.proposed" for e in st.tasks.events(task["task_id"]))
        assert c.post("/api/self_repair/apply", json={"id": x["id"]}).json()["restart"] is True
        assert (repo / "calc.py").read_text(encoding="utf-8") == FIXED
        assert c.post("/api/self_repair/apply", json={"id": x["id"]}).status_code == 400
        assert c.post("/api/self_repair/undo", json={"id": x["id"]}).status_code == 200
        assert (repo / "calc.py").read_text(encoding="utf-8") == BUGGY


class CrlfAgent(FakeAgent):
    """像 Windows 上那样写文件：每行 \\r\\n 结尾。"""

    def chat(self, prompt, should_stop=None, **_):
        self.prompts.append(prompt)
        for rel, text in self.edits.items():
            (self.code / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.code / rel).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
        return SimpleNamespace(status=self.status, answer=self.answer, error="")


def test_installed_build_with_crlf_files_can_apply_its_fix(tmp_path):
    """2026-12-05 发布前在 Windows 上跑测试测出来：装好的程序文件是 \\r\\n 结尾（安装包在 Windows 上打的），
    补丁按文字读丢了 \\r，和文件对不上，“改进程序”一直说“这份改动对不上了”——装好的远黛自己修的东西永远改不上。"""
    app = installed_app(tmp_path)
    (app / "calc.py").write_bytes(BUGGY.replace("\n", "\r\n").encode("utf-8"))
    rp = SelfRepair(tmp_path / "data", app, installed=lambda: {"version": "2026.1205.1000", "sha": "abc1234", "repo": "a/b"})
    rp.request("calc.add 算出来的数不对，2 加 3 得 -1", "他说：加法怎么是减的")
    r = rp.run(rp.get("fix001"), lambda code: CrlfAgent(code, {"calc.py": FIXED, "tests/test_calc.py": NEW_TEST}),
               should_stop=lambda: False)
    assert r["outcome"] == "proposed", rp.get("fix001")
    assert b"\r\n" in (tmp_path / "data" / "self_repair" / "fix001" / "fix.patch").read_bytes()
    rp.apply("fix001")
    assert (app / "calc.py").read_bytes() == FIXED.replace("\n", "\r\n").encode("utf-8")
    assert rp.get("fix001")["status"] == sr.APPLIED


def test_repair_decisions_are_serialized_and_stale_queued_work_does_not_start(tmp_path, repo, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    rp, make_agent, *_ = make(tmp_path, repo, {})
    rp.request("模拟第一条程序修复问题")
    stale = rp.due()
    rp.discard(stale["id"])
    assert rp.run(stale, make_agent, lambda: False)["outcome"] == "idle"
    assert rp.get(stale["id"])["status"] == sr.DISCARDED

    rp.request("模拟另一条不同的修复问题")
    item = rp.due()
    rp._edit(item["id"], lambda x: x.update(status=sr.PROPOSED, files=["calc.py"], answer="模拟", tests="模拟"))
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(rp, "prepare", lambda: (entered.set(), release.wait(3), "")[-1])
    monkeypatch.setattr(sr.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0, stderr=""))
    monkeypatch.setattr(rp, "_run_git", lambda *args, **kwargs: "fake-commit")
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            applying = pool.submit(rp.apply, item["id"])
            assert entered.wait(2)
            discarding = pool.submit(rp.discard, item["id"])
            assert not discarding.done()
            release.set()
            assert applying.result(timeout=2)["status"] == sr.APPLIED
            with pytest.raises(ValueError):
                discarding.result(timeout=2)
        assert rp.get(item["id"])["status"] == sr.APPLIED
    finally:
        release.set()

"""程序版本和更新（updates.py）：用临时的“GitHub”（裸仓库）和他电脑上的程序（克隆），不碰真的程序文件夹。"""
from __future__ import annotations

import shutil
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import updates as upd
from yuandai.updates import Updates

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="没有 git")


def git(cwd, *args, who="t"):
    return subprocess.run(["git", "-c", f"user.name={who}", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


@pytest.fixture
def world(tmp_path):
    """dev：开发者那边；hub：GitHub；home：他电脑上的程序。"""
    hub, dev, home = tmp_path / "hub.git", tmp_path / "dev", tmp_path / "home"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(hub))
    git(tmp_path, "clone", "-q", str(hub), str(dev))
    git(dev, "checkout", "-q", "-b", "main")
    (dev / "a.py").write_text("x = 1\n", encoding="utf-8")
    (dev / "b.py").write_text("y = 1\n", encoding="utf-8")
    git(dev, "add", "-A")
    git(dev, "commit", "-qm", "init")
    git(dev, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(hub), str(home))
    return hub, dev, home


def pr(dev, num, title, path, text):
    """像 GitHub 合并 PR 那样：分支上一个提交 + 一个合并提交（PR 标题在说明里）。"""
    git(dev, "checkout", "-q", "-b", f"pr{num}")
    (dev / path).write_text(text, encoding="utf-8")
    git(dev, "commit", "-qam", f"work for {num}")
    git(dev, "checkout", "-q", "main")
    git(dev, "merge", "-q", "--no-ff", f"pr{num}", "-m", f"Merge pull request #{num} from alaxeecc/arena/x\n\n{title}")
    git(dev, "push", "-q", "origin", "main")


def head(cwd):
    return git(cwd, "rev-parse", "HEAD").strip()


def test_check_lists_new_improvements_and_update_fast_forwards(world):
    hub, dev, home = world
    up = Updates(home)
    s = up.status(fetch=True)
    assert s["ok"] and s["behind"] == 0 and s["news"] == [] and s["branch"] == "main" and not s["error"]
    pr(dev, 136, "程序叫她接着做时：那版他看不到", "a.py", "x = 2\n")
    pr(dev, 137, "程序版本和更新", "b.py", "y = 2\n")
    assert up.status()["behind"] == 0                    # 没 fetch：只看本机已经拿到的
    s = up.status(fetch=True)
    assert s["behind"] == 2 and [n["title"] for n in s["news"]] == ["#137 程序版本和更新", "#136 程序叫她接着做时：那版他看不到"]
    r = up.apply()
    assert r["ok"] and r["updated"] == 2 and r["restart"] and head(home) == head(dev)
    assert (home / "b.py").read_text(encoding="utf-8") == "y = 2\n"
    assert up.apply()["updated"] == 0                    # 已经是最新的


def test_her_approved_fixes_are_kept_when_updating(world):
    hub, dev, home = world
    (home / "b.py").write_text("y = 1  # 她修的\n", encoding="utf-8")
    git(home, "commit", "-qam", "远黛自己修：b", who="远黛")          # 他点了同意（self_repair.apply 的提交）
    pr(dev, 138, "改 a", "a.py", "x = 3\n")
    up = Updates(home)
    s = up.status(fetch=True)
    assert s["behind"] == 1 and s["hers"] == 1 and s["others"] == 0
    assert up.apply()["ok"]
    assert (home / "a.py").read_text(encoding="utf-8") == "x = 3\n"
    assert (home / "b.py").read_text(encoding="utf-8") == "y = 1  # 她修的\n"


def test_conflict_with_her_fix_changes_nothing(world):
    hub, dev, home = world
    (home / "a.py").write_text("x = 10\n", encoding="utf-8")
    git(home, "commit", "-qam", "远黛自己修：a", who="远黛")
    pr(dev, 139, "也改 a", "a.py", "x = 20\n")
    before = head(home)
    up = Updates(home)
    with pytest.raises(ValueError, match="同一处"):
        up.apply()
    assert head(home) == before and not (home / ".git" / "MERGE_HEAD").exists()
    assert (home / "a.py").read_text(encoding="utf-8") == "x = 10\n"
    assert git(home, "status", "--porcelain", "--untracked-files=no").strip() == ""


def test_his_own_edits_are_never_overwritten(world):
    hub, dev, home = world
    (home / "a.py").write_text("x = 'mine'\n", encoding="utf-8")       # 他自己改过、没提交
    pr(dev, 140, "改 a", "a.py", "x = 4\n")
    up = Updates(home)
    assert up.status(fetch=True)["version"].endswith("+改动")
    with pytest.raises(ValueError, match="什么都没动"):
        up.apply()
    assert (home / "a.py").read_text(encoding="utf-8") == "x = 'mine'\n"


def test_follows_the_work_branch_he_is_on_then_main_once_it_is_merged(world):
    """12-02：他的程序跟的是开发者的工作分支（arena/…），以前提示“不是 main，先不动”。"""
    hub, dev, home = world
    work = "arena/e4b62031-x"
    git(dev, "checkout", "-q", "-b", work)
    git(dev, "push", "-q", "-u", "origin", work)
    git(home, "fetch", "-q")
    git(home, "checkout", "-q", "-b", work, f"origin/{work}")          # 他电脑上：跟着工作分支
    # 1) 工作分支上有 main 还没有的改进：跟工作分支
    (dev / "a.py").write_text("x = 'work'\n", encoding="utf-8")
    git(dev, "commit", "-qam", "还没合进 main 的改进")
    git(dev, "push", "-q", "origin", work)
    up = Updates(home)
    s = up.status(fetch=True)
    assert s["branch"] == work and s["target"] == f"origin/{work}" and s["behind"] == 1
    assert up.apply()["ok"] and (home / "a.py").read_text(encoding="utf-8") == "x = 'work'\n"
    # 2) 工作分支合进了 main，之后开发者换了新的工作分支、也合进了 main：他这条不会再动了，跟 main
    git(dev, "checkout", "-q", "main")
    git(dev, "merge", "-q", "--no-ff", work, "-m", "Merge pull request #142 from alaxeecc/arena/e4b62031-x\n\n改进")
    git(dev, "push", "-q", "origin", "main")
    pr(dev, 143, "下一个会话的改进", "b.py", "y = 'next'\n")
    s = up.status(fetch=True)
    assert s["target"] == "origin/main" and s["behind"] >= 1 and s["news"][0]["title"] == "#143 下一个会话的改进"
    r = up.apply()
    assert r["ok"] and (home / "b.py").read_text(encoding="utf-8") == "y = 'next'\n"
    assert head(home) == head(dev)                                         # 快进：他电脑上没多出合并提交
    assert up.status(fetch=True)["behind"] == 0


def test_merging_the_work_branch_into_main_is_not_a_second_update(world):
    """12-02 他说“每次都更新两次”：他跟着工作分支更新完（重启一次），开发者把这条分支合进 main，
    GitHub 多出一个合并提交——内容他早就有了，以前也提示“1 个改进”，点了又要重启一次。"""
    hub, dev, home = world
    work = "arena/e4b62031-x"
    git(dev, "checkout", "-q", "-b", work)
    git(dev, "push", "-q", "-u", "origin", work)
    git(home, "fetch", "-q")
    git(home, "checkout", "-q", "-b", work, f"origin/{work}")
    (dev / "a.py").write_text("x = 'tts'\n", encoding="utf-8")
    git(dev, "commit", "-qam", "朗读放在服务器上")
    git(dev, "push", "-q", "origin", work)
    up = Updates(home)
    assert up.status(fetch=True)["behind"] == 1
    assert up.apply()["updated"] == 1                                       # 第一次：真更新
    git(dev, "checkout", "-q", "main")                                      # 开发者合 PR（main 上多一个合并提交）
    git(dev, "merge", "-q", "--no-ff", work, "-m", f"Merge pull request #144 from alaxeecc/{work}\n\n朗读放在服务器上")
    git(dev, "push", "-q", "origin", "main")
    s = up.status(fetch=True)
    assert s["behind"] == 0 and s["news"] == []                              # 不再提示
    assert up.apply()["updated"] == 0
    # main 上再来一个真的新改进（别的分支合进来的）：只算这一个，不把 #144 再算一遍
    pr(dev, 145, "下一个改进", "b.py", "y = 145\n")
    s = up.status(fetch=True)
    assert s["behind"] == 1 and [n["title"] for n in s["news"]] == ["#145 下一个改进"]
    assert up.apply()["ok"] and (home / "b.py").read_text(encoding="utf-8") == "y = 145\n"
    assert up.status(fetch=True)["behind"] == 0


def test_after_updating_to_main_the_work_branch_still_updates(world):
    """他电脑上停在 main 的合并提交上（以前点过第二次更新），之后工作分支又有新改进：合得进来，不算“她改过”的地方。"""
    hub, dev, home = world
    work = "arena/e4b62031-y"
    git(dev, "checkout", "-q", "-b", work)
    (dev / "a.py").write_text("x = 'w1'\n", encoding="utf-8")
    git(dev, "commit", "-qam", "w1")
    git(dev, "push", "-q", "-u", "origin", work)
    git(dev, "checkout", "-q", "main")
    git(dev, "merge", "-q", "--no-ff", work, "-m", "Merge pull request #150 from x\n\nw1")
    git(dev, "push", "-q", "origin", "main")
    git(home, "fetch", "-q")
    git(home, "checkout", "-q", "-b", work, f"origin/{work}")
    git(home, "merge", "-q", "--ff-only", "origin/main")                    # 他点过“第二次更新”：停在 main 上
    git(dev, "checkout", "-q", work)
    (dev / "b.py").write_text("y = 'w2'\n", encoding="utf-8")
    git(dev, "commit", "-qam", "w2")
    git(dev, "push", "-q", "origin", work)
    up = Updates(home)
    s = up.status(fetch=True)
    assert s["target"] == f"origin/{work}" and s["behind"] == 1 and s["hers"] == 0 and s["others"] == 0
    assert up.apply()["ok"] and (home / "b.py").read_text(encoding="utf-8") == "y = 'w2'\n"
    assert up.status(fetch=True)["behind"] == 0


def test_detached_head_or_no_network_is_refused(world, tmp_path):
    hub, dev, home = world
    git(home, "checkout", "-q", "--detach")
    pr(dev, 144, "改 a", "a.py", "x = 9\n")
    with pytest.raises(ValueError, match="没在任何分支上"):
        Updates(home).apply()
    git(home, "checkout", "-q", "main")
    git(home, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    s = Updates(home).status(fetch=True)
    assert s["ok"] and s["error"].startswith("连不上")                # 连不上：照实说，不崩
    assert not Updates(tmp_path).status()["ok"]                       # 不是 git 仓库


def test_page_and_task_record_show_the_version(tmp_path, world, monkeypatch):
    from yuandai.server import AppState, create_app
    hub, dev, home = world
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    st.update_root = home
    monkeypatch.setattr(upd, "_RUNNING", "")
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert st.updates.project == home                                # 千万别拿真的程序文件夹来试
        assert upd.running() == head(home)[:7]                           # 启动时记下这次跑的是哪一版
        assert st.updates_once()["outcome"] == "idle"                    # 测试（不是双击打开的）：后台不连网
        pr(dev, 141, "新功能", "b.py", "y = 5\n")
        assert c.post("/api/updates/apply").status_code == 403          # 要网页上点
        r = c.post("/api/updates/check", headers={"X-Yuandai": "1"}).json()
        assert r["behind"] == 1 and r["news"][0]["title"] == "#141 新功能"
        assert c.get("/api/updates").json()["behind"] == 1
        st.busy = True                                                   # 她在回答：说完这句再更新（不报“等她忙完”）
        r = c.post("/api/updates/apply", headers={"X-Yuandai": "1"}).json()
        assert r["ok"] and r["later"] and head(home) != head(dev)
        assert c.get("/api/ping").json()["update_activity"]["phase"] == "queued"
        assert c.post("/api/updates/apply", headers={"X-Yuandai": "1"}).status_code == 409
        assert c.post("/api/self_repair/discard", json={"id": "fixture"}).status_code == 409
        assert len(st.after_turn) == 1
        st.busy = False
        st.turn_over()
        assert head(home) == head(dev) and not st.after_turn
        assert c.get("/api/ping").json()["update_activity"]["phase"] == "done"
        pr(dev, 142, "再一个", "b.py", "y = 6\n")
        c.post("/api/updates/check", headers={"X-Yuandai": "1"})
        r = c.post("/api/updates/apply", headers={"X-Yuandai": "1"}).json()
        assert r["ok"] and r["restart"] and head(home) == head(dev)


def test_task_record_carries_the_version(tmp_path, monkeypatch):
    """每个任务开头的记录带上版本（会同步到云端，开发者看得到他电脑上跑的是哪一版）。"""
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    from yuandai.tools import ToolRegistry
    monkeypatch.setattr(upd, "_RUNNING", "1c99e1c")
    (tmp_path / "w").mkdir()
    s = Settings(working_dir=tmp_path / "w", data_dir=tmp_path / "data", max_steps=4, verify=False)
    agent = Agent(s, MockLLM([{"role": "assistant", "content": "在呢", "tool_calls": []}]), ToolRegistry(s),
                  FileMemoryService(s.memory_file))
    agent.progress = lambda _l: None
    r = agent.chat("在吗")
    started = next(e for e in agent.tasks.events(r.task_id) if e["type"] == "task.started")
    assert started["data"]["version"] == "1c99e1c"


def test_installed_app_updates_itself_when_she_is_quiet():
    """2026-12-02 他问“为什么正常软件更新一次就行”：装好的远黛有新版时，他十分钟没说话、她也没在忙，就自己装上重开。"""
    import time as _time
    import threading
    from types import SimpleNamespace

    from yuandai.server import AppState

    applied, restarted = [], []

    class FakeUp:
        last = {"mode": "release", "behind": 1, "target": "v2026.1202.1800"}

        def apply(self):
            applied.append(1)
            return {"restart": True}

    def state(**kw):
        st = SimpleNamespace(lock=threading.Lock(), updates=FakeUp(), restart_fn=lambda: restarted.append(1), can_restart=lambda: True,
                             busy=False, repairing=False, updating=False, idle_for=lambda: 900.0,
                             voice_active=lambda: False, _update_tried_at=0.0, AUTO_UPDATE_IDLE=600.0)
        st.__dict__.update(kw)
        return st

    assert AppState.auto_update_ready(state()) is True
    assert AppState.auto_update_ready(state(idle_for=lambda: 120.0)) is False        # 他刚说过话
    assert AppState.auto_update_ready(state(busy=True)) is False                     # 她在回答
    assert AppState.auto_update_ready(state(voice_active=lambda: True)) is False     # 在通话
    assert AppState.auto_update_ready(state(can_restart=lambda: False)) is False     # 不是双击打开的：重开不了
    git = state()
    git.updates.last = {"mode": "git", "behind": 3}
    assert AppState.auto_update_ready(git) is False                                  # 开发用的 git 版还是他点
    FakeUp.last = {"mode": "release", "behind": 1}

    st = state()
    AppState.auto_update(st, wait=True)
    assert applied == [1] and restarted == [1] and st.updating is False
    assert AppState.auto_update_ready(st) is False                                   # 一小时内不再试
    st._update_tried_at = _time.time() - 3700
    assert AppState.auto_update_ready(st) is True


def test_update_guard_serializes_automatic_and_manual_and_exposes_completion():
    import threading
    from types import SimpleNamespace
    from yuandai.api import update_guard

    st = SimpleNamespace(lock=threading.Lock(), updating=False, repairing=False, busy=True, after_turn=[])
    seen = []
    job = update_guard.begin(st, queued_callback=lambda rid: seen.append(rid))
    assert job["phase"] == "queued" and st.updating and len(st.after_turn) == 1
    with pytest.raises(update_guard.UpdateBusy):
        update_guard.begin(st, queued_callback=lambda rid: None)
    with pytest.raises(update_guard.UpdateBusy):
        with update_guard.repair_decision(st):
            pass
    st.after_turn.pop()()
    assert seen == [job["id"]]
    update_guard.running(st, job["id"])
    assert update_guard.activity(st)["phase"] == "running"
    update_guard.finish(st, job["id"], error="模拟断线")
    assert not st.updating and update_guard.activity(st)["phase"] == "failed"
    st.busy = False
    with update_guard.repair_decision(st):
        with pytest.raises(update_guard.UpdateBusy):
            update_guard.begin(st, auto=True)
    auto = update_guard.begin(st, auto=True)
    update_guard.finish(st, job["id"], {"message": "迟到结果"})
    assert st.updating and update_guard.activity(st)["id"] == auto["id"]
    update_guard.finish(st, auto["id"], {"message": "完成"})
    assert not st.updating and update_guard.activity(st)["phase"] == "done"

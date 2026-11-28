"""她自己运行本机模型（local_brain.py）+ 每句话想不想（models.thinking）。"""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import local_brain as lb
from yuandai.agent import needs_thought
from yuandai.config import Settings
from yuandai.models import OpenAICompatibleClient, thinking


# ---------------------------------------------------------------- 假的进程和网络
class FakeProc:
    def __init__(self, log=None, exit_code=None, write=""):
        self.code = exit_code
        self.terminated = False
        if write and log is not None:
            log.write(write)
            log.flush()

    def poll(self):
        return self.code

    @property
    def returncode(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 0

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


class Popen:
    """记下每次启动的命令；plan 里按顺序给出每次启动的结果（(退出码, 写进日志的话)）。"""

    def __init__(self, plan=None):
        self.calls, self.procs = [], []
        self.plan = list(plan or [])

    def __call__(self, cmd, stdout=None, **kw):
        self.calls.append(cmd)
        code, text = self.plan.pop(0) if self.plan else (None, "")
        p = FakeProc(stdout, code, text)
        self.procs.append(p)
        return p


def healthy(req: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"status": "ok"})


class Heavy:
    def __init__(self):
        self.name = ""

    def running(self):
        return self.name


@pytest.fixture
def files(tmp_path):
    gguf = tmp_path / "models" / "Qwen3.6-35B-A3B-Q4_K_M.gguf"
    gguf.parent.mkdir()
    gguf.write_bytes(b"GGUF")
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / lb.exe_name()).write_text("x")
    return gguf, engine


def make(tmp_path, files, popen=None, heavy=None, **conf):
    gguf, engine = files
    c = lb.BrainConf(enabled=True, gguf=str(gguf), engine=str(engine), **conf)
    holder = {"c": c}
    b = lb.LocalBrain(tmp_path / "data", lambda: holder["c"], heavy, transport=httpx.MockTransport(healthy),
                      popen=popen or Popen())
    return b, holder


# ---------------------------------------------------------------- 设置
def test_conf_load_clamps_and_reads_text_bools():
    c = lb.BrainConf.load({"enabled": "false", "kv_q8": "on", "ctx": 999999, "parallel": 9, "batch": 10,
                           "nope": 1, "port": "abc"})
    assert c.enabled is False and c.kv_q8 is True
    assert c.ctx == 262144 and c.parallel == 4 and c.batch == 256 and c.port == lb.PORT
    assert lb.BrainConf.load(None) == lb.BrainConf()


def test_command_has_the_speed_flags_and_a_minimal_fallback(tmp_path, files):
    b, _ = make(tmp_path, files, parallel=2, batch=2048, kv_q8=True, extra="--threads 6")
    cmd = b.command()
    assert cmd[0].endswith(lb.exe_name())
    for flag in ("--jinja", "--kv-unified", "--cache-reuse", "-ctk", "--alias"):
        assert flag in cmd
    assert cmd[cmd.index("--parallel") + 1] == "2" and cmd[cmd.index("-b") + 1] == "2048"
    assert cmd[-2:] == ["--threads", "6"]
    mini = b.command(minimal=True)
    assert "--kv-unified" not in mini and "-ctk" not in mini and "--jinja" in mini


def test_problem_explains_what_is_missing(tmp_path, files):
    b, h = make(tmp_path, files)
    assert b.problem() == ""
    h["c"].gguf = ""
    assert "GGUF" in b.problem()
    h["c"].gguf = str(tmp_path / "nope.gguf")
    assert "找不到" in b.problem()
    h["c"].gguf, h["c"].engine = str(files[0]), str(tmp_path / "empty")
    assert "引擎" in b.problem()


# ---------------------------------------------------------------- 启动、让出显卡、重开
def test_start_becomes_ready_and_stop_ends_the_process(tmp_path, files):
    popen = Popen()
    b, _ = make(tmp_path, files, popen=popen)
    assert b.start(wait=True) == ""
    assert b.status == lb.READY and len(popen.calls) == 1
    assert b.info()["status_text"] == lb.STATUS_TEXT[lb.READY]
    b.stop()
    assert popen.procs[0].terminated and b.status == lb.OFF


def test_tick_yields_to_ue_and_comes_back(tmp_path, files):
    popen, heavy = Popen(), Heavy()
    b, _ = make(tmp_path, files, popen=popen, heavy=heavy)
    b.start(wait=True)
    heavy.name = "UnrealEditor.exe"
    assert b.tick() == lb.YIELDED
    assert popen.procs[0].terminated and "UnrealEditor" in b.error
    assert b.tick() == lb.YIELDED and len(popen.calls) == 1        # UE 还开着：不重开
    heavy.name = ""
    b.tick()
    assert len(popen.calls) == 2                                     # UE 关了：自己开起来


def test_yield_can_be_turned_off(tmp_path, files):
    heavy = Heavy()
    heavy.name = "UnrealEditor.exe"
    b, _ = make(tmp_path, files, heavy=heavy, yield_to_heavy=False)
    b.start(wait=True)
    assert b.tick() == lb.READY


def test_disabled_stops_it(tmp_path, files):
    popen = Popen()
    b, h = make(tmp_path, files, popen=popen)
    b.start(wait=True)
    h["c"].enabled = False
    assert b.tick() == lb.OFF and popen.procs[0].terminated


def test_crash_restarts_but_not_forever(tmp_path, files):
    popen = Popen()
    b, _ = make(tmp_path, files, popen=popen)
    b.start(wait=True)
    for _ in range(lb.RESTART_LIMIT):
        b.proc.code = 1                         # 意外退出
        b.status = lb.READY
        b.tick()
        b._wait_ready()
    n = len(popen.calls)
    assert n == 1 + lb.RESTART_LIMIT
    b.proc.code = 1
    assert b.tick() == lb.FAILED and len(popen.calls) == n and "反复" in b.error
    b.restart()                                 # 他点“重新启动”：重新算
    assert len(popen.calls) == n + 1


def test_old_engine_falls_back_to_minimal_flags(tmp_path, files):
    popen = Popen(plan=[(1, "error: unknown argument: --kv-unified\n"), (None, "")])
    b, _ = make(tmp_path, files, popen=popen)
    b.start(wait=True)
    deadline = time.time() + 5
    while b.status != lb.READY and time.time() < deadline:
        time.sleep(0.05)
    assert len(popen.calls) == 2
    assert "--kv-unified" in popen.calls[0] and "--kv-unified" not in popen.calls[1]
    assert b.status == lb.READY and b.info()["minimal"]


def test_engine_exit_is_reported_with_the_log(tmp_path, files):
    popen = Popen(plan=[(1, "loading model\nerror: out of memory\n")])
    b, _ = make(tmp_path, files, popen=popen)
    b.start(wait=True)
    assert b.status == lb.FAILED and "out of memory" in b.error


# ---------------------------------------------------------------- 找模型文件、下载引擎
def test_scan_ggufs_lists_chat_models_only(tmp_path):
    root = tmp_path / "LocModel" / "models"
    root.mkdir(parents=True)

    def big(name, size=lb.MIN_GGUF + 1):
        with open(root / name, "wb") as f:
            f.truncate(size)                  # 稀疏文件：不真占硬盘

    big("Qwen3.6-35B-A3B-Q4_K_M.gguf")
    big("mmproj-Qwen3.6-F16.gguf")
    big("tiny.gguf", 1000)
    big("Big-Model-00001-of-00002.gguf")
    big("Big-Model-00002-of-00002.gguf")
    found = lb.scan_ggufs([tmp_path])
    assert [f["name"] for f in found] == ["Big-Model-00001-of-00002.gguf", "Qwen3.6-35B-A3B-Q4_K_M.gguf"]


def test_download_engine_from_github_release(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"build/bin/{lb.exe_name()}", "binary")
        z.writestr("build/bin/ggml-vulkan.dll", "dll")
    data = buf.getvalue()
    names = [p for p in lb.asset_patterns()]

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.github.com":
            return httpx.Response(200, json={"tag_name": "b9999", "assets": [
                {"name": "llama-b9999-bin-other.zip", "browser_download_url": "https://x/other.zip", "size": 1},
                {"name": f"llama-b9999-{names[0]}", "browser_download_url": "https://dl.example/engine.zip",
                 "size": len(data)}]})
        return httpx.Response(200, content=data, headers={"content-length": str(len(data))})

    b = lb.LocalBrain(tmp_path, lambda: lb.BrainConf(), transport=httpx.MockTransport(handler))
    job = b.download_engine(wait=True)
    assert job["error"] == "" and job["done"].endswith(lb.exe_name())
    assert "b9999" in job["done"] and b.engine_path() is not None


# ---------------------------------------------------------------- 每句话想不想
def capture(status_first=200, body_first=None):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        if len(seen) == 1 and status_first != 200:
            return httpx.Response(status_first, json=body_first or {})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    return seen, httpx.MockTransport(handler)


def test_local_requests_carry_the_thinking_switch():
    seen, t = capture()
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:8091/v1", model=lb.ALIAS), transport=t)
    thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    thinking(True, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    c.chat([{"role": "user", "content": "嗨"}])
    assert seen[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert seen[1]["chat_template_kwargs"] == {"enable_thinking": True}
    assert "chat_template_kwargs" not in seen[2]                       # 没说：跟着模型程序自己的设置


def test_cloud_requests_never_carry_it():
    seen, t = capture()
    c = OpenAICompatibleClient(Settings(base_url="https://api.deepseek.com/v1", model="deepseek-flash", api_key="k"),
                               transport=t)
    thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    assert "chat_template_kwargs" not in seen[0]


def test_a_server_that_rejects_it_gets_one_retry_without(tmp_path):
    seen, t = capture(400, {"error": {"message": "Unrecognized request argument: chat_template_kwargs"}})
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:1234/v1", model="m"), transport=t, retry_waits=())
    r = thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    assert r["content"] == "好" and "chat_template_kwargs" not in seen[1]
    thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    assert "chat_template_kwargs" not in seen[2]                       # 记住了：以后不带


def test_needs_thought_heuristic():
    assert not needs_thought("今天好累啊")
    assert not needs_thought("晚安～")
    assert needs_thought("这两个方案哪个好？")
    assert needs_thought("帮我算一下 128*3 是多少")
    assert needs_thought("为什么我总是睡不好")
    assert needs_thought("长" * 130)


def test_agent_think_mode_follows_the_setting():
    from types import SimpleNamespace

    from yuandai.agent import Agent
    fake = SimpleNamespace(settings=SimpleNamespace(thinking="auto"))
    assert Agent._think_mode(fake, True) is True and Agent._think_mode(fake, False) is False
    fake.settings.thinking = "off"
    assert Agent._think_mode(fake, True) is False
    fake.settings.thinking = "on"
    assert Agent._think_mode(fake, False) is True
    fake.settings.thinking = "server"
    assert Agent._think_mode(fake, True) is None


# ---------------------------------------------------------------- 设置页
@pytest.fixture
def app_state(tmp_path):
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    s = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml",
                 environ={})
    s.mind_every = None
    s.brain_every = 0
    s.brain_popen = Popen()
    s.brain_transport = httpx.MockTransport(healthy)
    s.brain = None
    s.reload()
    app = create_app(s, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        yield s, c


def test_brain_settings_save_start_and_use(app_state, files):
    st, c = app_state
    gguf, engine = files
    info = c.get("/api/brain").json()
    assert info["status"] == lb.OFF and info["model"] == lb.ALIAS and info["thinking"] == "auto"
    r = c.post("/api/brain", json={"gguf": str(gguf) + "x"})
    assert r.status_code == 400 and "找不到" in r.json()["detail"]
    r = c.post("/api/brain", json={"enabled": True, "gguf": str(gguf), "engine": str(engine), "thinking": "off",
                                   "ctx": 16384})
    assert r.status_code == 200, r.text
    assert st.settings.brain.enabled and st.settings.brain.ctx == 16384 and st.settings.thinking == "off"
    deadline = time.time() + 5
    while st.brain.status != lb.READY and time.time() < deadline:
        time.sleep(0.05)
    assert st.brain.status == lb.READY and st.brain_popen.calls
    assert c.get("/api/brain").json()["used_by"] == []
    r = c.post("/api/brain/use", json={"roles": ["main", "strong", "background"]})
    assert r.status_code == 200, r.text
    assert st.settings.base_url == "http://127.0.0.1:8091/v1" and st.settings.model == lb.ALIAS
    assert r.json()["used_by"] == ["日常", "复杂任务", "后台的事"]
    r = c.post("/api/brain", json={"enabled": False})
    assert r.status_code == 200 and st.brain.status == lb.OFF


def test_brain_provider_is_listed(app_state):
    _, c = app_state
    ids = [p["id"] for p in c.get("/api/state").json()["providers"]]
    assert "yuandai" in ids

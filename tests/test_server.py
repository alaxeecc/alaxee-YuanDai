"""网页界面后端测试：不联网、不需要 Key，所有文件写在临时目录。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.config import read_env_file, read_local_settings, write_env_value, write_local_settings
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app


def fake_model_server(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/models"):
        if request.headers.get("authorization") != "Bearer sk-good-key-1234":
            return httpx.Response(401, text="bad key")
        return httpx.Response(200, json={"data": [
            {"id": "model-b"}, {"id": "models/model-a"}, {"id": "text-embedding-3-small"},
            {"id": "dall-e-3"}, {"id": "model-b"},
            {"id": "or/model-c", "name": "Model C", "supported_parameters": ["temperature"],
             "architecture": {"output_modalities": ["text"]}},
            {"id": "or/painter", "architecture": {"output_modalities": ["image"]}},
        ]})
    body = json.loads(request.content)
    assert body["tools"][0]["function"]["name"] == "ping"
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "你好"}}]})


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "hello.txt").write_text("远黛你好", encoding="utf-8")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    client = TestClient(create_app(state, transport=httpx.MockTransport(fake_model_server)),
                        base_url="http://127.0.0.1:8765")
    return {"client": client, "state": state, "tmp": tmp_path, "work": work}


def save(client, work, **over):
    body = {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/", "model": "deepseek-chat",
            "api_key": "sk-good-key-1234", "working_dir": str(work), "temperature": 0.3,
            "permissions": {"allow_shell": False}}
    body.update(over)
    return client.post("/api/settings", json=body)


def test_page_and_first_run_state(env):
    c = env["client"]
    assert "远黛" in c.get("/").text
    assert c.get("/static/app.js").status_code == 200
    st = c.get("/api/state").json()
    assert st["configured"] is False
    assert any(p["id"] == "ollama" and not p["needs_key"] for p in st["providers"])


def test_save_settings_writes_local_files_and_masks_key(env):
    c, tmp = env["client"], env["tmp"]
    r = save(c, env["work"])
    assert r.status_code == 200, r.text
    st = r.json()["state"]
    assert st["configured"] is True
    assert st["settings"]["base_url"] == "https://api.deepseek.com/v1"
    assert st["settings"]["key_masked"] == "••••1234"
    assert "sk-good-key-1234" not in r.text            # 完整 Key 不会发回浏览器
    assert read_env_file(tmp / ".env")["DEEPSEEK_API_KEY"] == "sk-good-key-1234"
    local = (tmp / "data" / "settings.local.yaml").read_text(encoding="utf-8")
    assert "sk-good" not in local and "deepseek-chat" in local
    # 运行中的远黛已切换到新设置
    assert env["state"].settings.api_key == "sk-good-key-1234"
    assert env["state"].settings.temperature == 0.3

    # 再保存时 Key 留空 = 沿用；切到本机模型不需要 Key
    assert save(c, env["work"], api_key="").json()["state"]["settings"]["key_saved"] is True
    st = save(c, env["work"], provider="ollama", base_url="http://localhost:11434/v1",
              model="qwen3:14b", api_key="").json()["state"]
    assert st["settings"]["provider"] == "ollama" and st["settings"]["key_saved"] is False


def test_save_settings_validation(env):
    c = env["client"]
    assert save(c, env["work"], base_url="api.deepseek.com").status_code == 400
    assert save(c, env["work"], model="  ").status_code == 400
    assert save(c, env["work"], working_dir=str(env["tmp"] / "nope")).status_code == 400


def test_permissions_settings_do_not_require_or_change_model(env):
    c, st, tmp = env["client"], env["state"], env["tmp"]
    body = {"permissions": {"allow_shell": False, "allow_skill_scripts": False,
                            "allow_read_outside_root": False, "allow_write_outside_root": False},
            "verify": False, "stall_minutes": 17, "evolve_rate": "slow"}
    # 首次使用、还没有模型时也能保存。
    first = c.post("/api/permissions/settings", json=body)
    assert first.status_code == 200, first.text
    assert first.json()["state"]["configured"] is False
    assert not (tmp / ".env").exists()
    assert st.settings.stall_timeout == 17 * 60 and st.settings.evolve_rate == "slow"

    assert save(c, env["work"]).status_code == 200
    local = read_local_settings(st.local_path)
    local["main_group"] = "existing-group"
    local["budget"]["custom_value"] = 123
    write_local_settings(local, st.local_path)
    before = read_local_settings(st.local_path)
    env_before = (tmp / ".env").read_bytes()
    r = c.post("/api/permissions/settings", json={**body, "verify": True, "stall_minutes": 13, "evolve_rate": "off"})
    assert r.status_code == 200, r.text
    after = read_local_settings(st.local_path)
    for key in ("provider", "model", "custom_providers", "recent", "main_group", "working_dir"):
        assert after.get(key) == before.get(key)
    assert after["budget"]["custom_value"] == 123
    assert (tmp / ".env").read_bytes() == env_before
    assert r.json()["state"]["settings"]["model"] == "deepseek-chat"
    assert c.post("/api/permissions/settings", json={**body, "stall_minutes": 2}).status_code == 422
    assert c.post("/api/permissions/settings", json={**body, "evolve_rate": "invalid"}).status_code == 422
    assert c.post("/api/permissions/settings", json={**body, "permissions": {"allow_shell": False}}).status_code == 422
    assert read_local_settings(st.local_path) == after
    # 正在回答时按既有策略保存，等待本轮结束后重载，不动当前模型组。
    st.busy = True
    try:
        busy = c.post("/api/permissions/settings", json={**body, "stall_minutes": 14})
        assert busy.status_code == 200 and busy.json()["applied"] is False
        assert st.reload_pending and read_local_settings(st.local_path)["main_group"] == "existing-group"
    finally:
        st.busy = False


def test_models_and_connection_test(env):
    c = env["client"]
    probe = {"provider": "custom", "base_url": "https://example.test/v1", "api_key": "sk-good-key-1234"}
    r = c.post("/api/models", json=probe).json()
    assert r["ok"] is True
    ids = [m["id"] for m in r["models"]]
    # 全部返回、去重；能聊天的排前面，画图/向量等排后面
    assert ids == ["model-a", "model-b", "or/model-c", "dall-e-3", "or/painter", "text-embedding-3-small"]
    kinds = {m["id"]: m["kind"] for m in r["models"]}
    assert kinds["model-a"] == "chat" and kinds["dall-e-3"] == "other"
    assert kinds["text-embedding-3-small"] == "other" and kinds["or/painter"] == "other"
    c_model = next(m for m in r["models"] if m["id"] == "or/model-c")
    assert c_model["tools"] is False and c_model["name"] == "Model C"
    bad = c.post("/api/models", json={**probe, "api_key": "wrong"}).json()
    assert bad["ok"] is False and "401" in bad["error"]
    r = c.post("/api/test", json={**probe, "model": "model-a"}).json()
    assert r["ok"] is True and r["reply"] == "你好"
    assert c.post("/api/test", json=probe).json()["ok"] is False   # 没填模型


def test_chat_stream_with_tool_call(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.agent.chat_voice = lambda: "sometimes"          # 这里只看工具和检查的事件顺序（办事的语音开头见 test_expressive）
    st.agent.llm = MockLLM([
        {"role": "assistant", "content": "我读一下。", "tool_calls": [
            {"id": "c1", "name": "read_file", "arguments": {"path": "hello.txt"}}]},
        {"role": "assistant", "content": "文件里写的是：远黛你好", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "回答和文件内容一致", "problems": []}'},
    ])
    with c.stream("POST", "/api/chat", json={"message": "hello.txt 里写了什么"}) as r:
        assert r.status_code == 200
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    # 回答边写边显示的草稿（answer_draft）：开场白和回答都有；这里看的是其余事件的顺序
    drafted = "".join(e.get("text", "") for e in events if e["type"] == "answer_draft")
    assert "我读一下。" in drafted and "文件里写的是：远黛你好" in drafted
    events = [e for e in events if e["type"] != "answer_draft"]
    kinds = [e["type"] for e in events]
    assert kinds == ["task", "thought", "tool_call", "tool_result", "verifying", "verify", "answer", "done"]
    assert "远黛你好" in events[3]["result_preview"]
    assert events[5]["verdict"] == "pass"
    done = events[-1]
    assert done["ok"] is True and done["tool_calls"] == 1 and done["status"] == "completed"
    assert done["verification"]["verdict"] == "pass" and done["task_id"] == events[0]["task_id"]
    assert [m["role"] for m in c.get("/api/history").json()["messages"]] == ["user", "assistant"]
    assert st.busy is False

    # 新对话清空会话，但记忆不受影响
    assert c.post("/api/reset", json={}).json()["ok"] is True
    assert c.get("/api/history").json()["messages"] == []


def test_chat_done_and_task_event_report_written_file(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.agent.llm = MockLLM([
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "write-report", "name": "write_file",
             "arguments": {"path": "report.txt", "content": "verified report"}}]},
        {"role": "assistant", "content": "报告已交付。", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "文件已核验", "problems": []}'},
    ])

    events = _sse(c, "/api/chat", {"message": "写一份报告"})
    done = events[-1]
    delivered = str(env["work"] / "report.txt")
    assert (env["work"] / "report.txt").read_text(encoding="utf-8") == "verified report"
    assert [card["path"] for card in done["files"]] == [delivered]
    assert done["progress"]["delivered_documents"] == [delivered]
    completed = next(event for event in st.tasks.events(done["task_id"])
                     if event["type"] == "task.completed")
    assert completed["data"]["progress"]["delivered_documents"] == [delivered]


def test_chat_can_be_stopped(env):
    c, st = env["client"], env["state"]
    st.stop_event.set()
    st.agent.llm = MockLLM([{"role": "assistant", "content": "不会走到这里", "tool_calls": []}])
    # /api/chat 开始时会清除停止标记，所以这里直接验证 Agent 的停止逻辑
    r = st.agent.chat("hi", should_stop=lambda: True)
    assert r.ok is False and "停止" in r.answer and st.agent.llm.calls == []


def test_memories_api(env):
    c = env["client"]
    m = c.post("/api/memories", json={"content": "我喜欢 喝茶", "tags": ["#偏好", " "]}).json()["memory"]
    assert m["tags"] == ["偏好"] and m["source"] == "user_stated"
    assert c.post(f"/api/memories/{m['id']}/forget", json={"reason": "不喝了"}).json()["ok"]
    got = c.get("/api/memories").json()["memories"][0]
    assert got["status"] == "negated" and got["events"][-1]["reason"] == "不喝了"
    assert c.post(f"/api/memories/{m['id']}/restore", json={}).json()["ok"]
    assert c.get("/api/memories").json()["memories"][0]["status"] == "active"
    assert c.post("/api/memories/nope/forget", json={}).status_code == 404


def test_only_local_requests_allowed(env):
    app = env["client"].app
    evil_host = TestClient(app, base_url="http://evil.example")
    assert evil_host.get("/api/state").status_code == 403
    c = env["client"]
    r = c.post("/api/memories", json={"content": "x"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    r = c.post("/api/memories", json={"content": "x"}, headers={"Origin": "http://127.0.0.1:8765"})
    assert r.status_code == 200
    assert TestClient(app, base_url="http://localhost:9000").get("/api/ping").json()["app"] == "yuandai"


def test_write_env_value_keeps_other_lines(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# 注释\nA=1\nexport B=2\n", encoding="utf-8")
    write_env_value(p, "B", "3")
    write_env_value(p, "C", "4")
    text = p.read_text(encoding="utf-8")
    assert text.startswith("# 注释\nA=1\n")
    assert read_env_file(p) == {"A": "1", "B": "3", "C": "4"}


def test_quick_switch_and_recent(env):
    c = env["client"]
    save(c, env["work"])                                     # deepseek / deepseek-chat
    st = save(c, env["work"], provider="ollama", base_url="http://localhost:11434/v1",
              model="qwen3:14b", api_key="").json()["state"]
    assert [r["model"] for r in st["recent"]] == ["qwen3:14b", "deepseek-chat"]

    # 同一服务内换模型：只改模型
    st = c.post("/api/switch", json={"model": "llama3.1:8b"}).json()["state"]
    assert st["settings"]["model"] == "llama3.1:8b" and st["settings"]["provider"] == "ollama"
    assert env["state"].settings.model == "llama3.1:8b"

    # 从“最近使用”切回另一个服务：地址和 Key 一起换回来
    st = c.post("/api/switch", json={"model": "deepseek-chat", "provider": "deepseek",
                                     "base_url": "https://api.deepseek.com/v1"}).json()["state"]
    assert st["settings"]["provider"] == "deepseek" and st["settings"]["key_saved"] is True
    assert env["state"].settings.api_key == "sk-good-key-1234"
    assert env["state"].settings.temperature == 0.3          # 其他设置保持不变
    assert [r["model"] for r in st["recent"]][:3] == ["deepseek-chat", "llama3.1:8b", "qwen3:14b"]



def test_settings_change_while_she_answers_applies_after_the_turn(env):
    """12-04 他：体检完了点“排好”，报“远黛正在回答，等她说完再排”，卡在那。
    现在她回答时也能改：马上存好、页面上马上看到；正在说的这一轮不换 Agent（换了这一轮的话会丢），说完自动换上。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    agent = st.agent
    st.busy = True
    r = c.post("/api/switch", json={"model": "deepseek-reasoner"})
    assert r.status_code == 200 and r.json()["applied"] is False
    assert r.json()["state"]["settings"]["model"] == "deepseek-reasoner"     # 页面上马上是新的
    assert st.agent is agent and st.agent.llm is agent.llm                    # 这一轮还用原来的
    st.busy = False
    st.turn_over()                                                            # 这一轮说完
    assert st.agent is not agent and st.settings.model == "deepseek-reasoner" and not st.reload_pending
    # 没在回答：照旧马上生效
    assert c.post("/api/switch", json={"model": "deepseek-chat"}).json()["applied"] is True
    assert st.settings.model == "deepseek-chat"
    st.turn_over()                                                            # 没有待换的：什么都不做


def test_busy_switch_clears_task_state_when_the_new_model_is_applied(env):
    c, st = env["client"], env["state"]
    assert save(c, env["work"]).status_code == 200
    old_agent = st.agent
    token = st.claim_turn(resuming="old-task")
    assert token is not None
    from yuandai.agent import StepRecord
    st.record_active_task(StepRecord("task", {"task_id": "old-task"}))

    switched = c.post("/api/switch", json={"model": "deepseek-reasoner"})
    assert switched.status_code == 200 and switched.json()["applied"] is False
    assert st.agent is old_agent and st.active_task_id == "old-task" and st.reload_pending

    st.turn_over(token)
    assert not st.busy and st.active_job is None and st.active_task_id == ""
    assert st.resuming_task_id == "" and not st.reload_pending
    assert st.agent is not old_agent and st.settings.model == "deepseek-reasoner"


def test_restore_and_switch_during_chat_keep_one_agent_until_saved(env, monkeypatch):
    """真实请求和会话存取；只替换模型、外部重连。流结束时轮末换实例可能还没做完。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from unittest.mock import Mock

    c, st = env["client"], env["state"]
    assert save(c, env["work"]).status_code == 200
    answering = st.agent
    chat_id, session_id = st.chat_id, answering.session_id
    started, finish, registered, settled = Event(), Event(), Event(), Event()

    class PausedModel(MockLLM):
        def chat(self, *args, **kwargs):
            started.set()
            assert finish.wait(timeout=10)
            return super().chat(*args, **kwargs)

    model = answering.llm = PausedModel([{"role": "assistant", "content": "收到", "tool_calls": []}])
    reload_agent = Mock(wraps=st.reload)
    reconnect = Mock()
    monkeypatch.setattr(st, "reload", reload_agent)
    monkeypatch.setattr(st.extensions.mcp, "reload", reconnect)
    apply_pending = st._apply_pending_locked

    def observe_registration():
        applied = apply_pending()
        registered.set()
        return applied

    monkeypatch.setattr(st, "_apply_pending_locked", observe_registration)
    with ThreadPoolExecutor(max_workers=1) as pool:
        stream = pool.submit(_sse, c, "/api/chat", {"message": "第一句"})
        try:
            assert started.wait(timeout=5)
            for name, target in [("env", "model-a"), ("settings", "model-b")]:
                registered.clear()
                st._settings_restored([name])
                assert registered.wait(timeout=3)
                result = c.post("/api/switch", json={"model": target}).json()
                assert result["applied"] is False and result["state"]["settings"]["model"] == target
            assert read_local_settings(st.local_path)["model"]["model"] == "model-b"
            assert st.agent is answering and st.agent.llm is model and st.reload_pending
            reload_agent.assert_not_called()
            reconnect.assert_not_called()
            assert c.post("/api/chat/add", json={"message": "再补一句"}).json() == {"ok": True}
            with st.lock:
                st.after_turn.append(settled.set)
        finally:
            finish.set()
        done, = [event for event in stream.result(timeout=10) if event["type"] == "done"]
    assert done["answer"] == "收到" and done["unread"] == ["再补一句"]
    assert settled.wait(timeout=5) and not st.busy and not st.reload_pending
    assert st.agent is not answering and st.settings.model == "model-b"
    assert (st.chat_id, st.agent.session_id) == (chat_id, session_id)
    for history in (st.agent.history, st.chats.read(chat_id)["messages"]):
        assert [m["content"] for m in history] == ["第一句", "收到"]
    st.turn_over()
    reload_agent.assert_called_once_with()
    reconnect.assert_called_once_with(wait=False, force=True)


def test_current_models_uses_saved_key(env):
    c = env["client"]
    save(c, env["work"], base_url="https://example.test/v1")
    r = c.get("/api/models/current").json()
    assert r["ok"] and r["models"][0]["id"] == "model-a"
    assert c.get("/api/models/current?refresh=1").json()["ok"]


def test_ping_version_and_shutdown(env, monkeypatch):
    import yuandai.server as srv
    c = env["client"]
    r = c.get("/api/ping").json()
    assert r["app"] == "yuandai" and r["version"] == srv.RUNNING_VERSION and r["stale"] is False
    # 文件更新了但进程没重启 → stale，网页据此提示重启
    monkeypatch.setattr(srv.CODE, "changed", lambda: ["webui/app.js"])
    r = c.get("/api/ping").json()
    assert r["stale"] is True and r["changed"] == ["webui/app.js"]

    # 关闭旧版本：必须带自定义请求头（其他网站的页面发不出），且只对启动器运行的实例有效
    assert c.post("/api/shutdown").status_code == 403
    assert c.post("/api/shutdown", headers={"X-Yuandai": "1"}).status_code == 409

    class FakeServer:
        should_exit = False
    c.app.state.uvicorn_server = FakeServer()
    assert c.post("/api/shutdown", headers={"X-Yuandai": "1"}).json()["ok"] is True
    assert c.app.state.uvicorn_server.should_exit is True
    assert c.post("/api/shutdown", headers={"X-Yuandai": "1", "Origin": "https://evil.example"}).status_code == 403


def test_restart_requires_launcher(env, monkeypatch):
    c = env["client"]
    assert c.post("/api/restart").status_code == 403
    assert c.post("/api/restart", headers={"X-Yuandai": "1"}).status_code == 409   # 不是启动器运行的

    class FakeServer:
        should_exit = False
    c.app.state.uvicorn_server = FakeServer()
    monkeypatch.setenv("YUANDAI_LAUNCHER", "1")
    assert c.get("/api/ping").json()["can_restart"] is True
    assert c.post("/api/restart", headers={"X-Yuandai": "1"}).json()["ok"] is True
    import yuandai.server as srv
    assert c.app.state.exit_code == srv.RESTART_CODE and c.app.state.uvicorn_server.should_exit


def test_restart_while_she_answers_waits_for_the_turn(env, monkeypatch):
    """以前她在回答时点“立即重启”报“等她说完再重启”；现在记下来，这一句说完自己重启（网页看进程号换了再刷新）。"""
    import os
    c, st = env["client"], env["state"]

    class FakeServer:
        should_exit = False
    c.app.state.uvicorn_server = FakeServer()
    monkeypatch.setenv("YUANDAI_LAUNCHER", "1")
    st.busy = True
    r = c.post("/api/restart", headers={"X-Yuandai": "1"}).json()
    assert r["ok"] and r["later"] and r["pid"] == os.getpid()
    assert not c.app.state.uvicorn_server.should_exit                 # 这一句还没说完：不动
    st.busy = False
    st.turn_over()
    assert c.app.state.uvicorn_server.should_exit and not st.after_turn


def test_new_chat_right_after_stop_waits_for_her_to_finish(env):
    """网页上“新对话”会先让她停下；服务端放下 busy 晚一点点也不该报“先停止”。"""
    import threading
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.busy = True
    threading.Timer(0.3, lambda: setattr(st, "busy", False)).start()
    assert c.post("/api/reset", json={}).json()["ok"] is True


def test_find_old_instance_pid_on_windows(monkeypatch):
    import subprocess as sp
    import yuandai.server as srv
    out = ("活动连接\n\n  协议  本地地址          外部地址        状态           PID\n"
           "  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1100\n"
           "  TCP    127.0.0.1:8765         0.0.0.0:0              侦听            4321\n"
           "  TCP    127.0.0.1:8765         127.0.0.1:51000        ESTABLISHED     4321\n")
    monkeypatch.setattr(srv.sys, "platform", "win32")
    monkeypatch.setattr(sp, "run", lambda *a, **k: sp.CompletedProcess(a, 0, stdout=out))
    assert srv._listening_pid(8765) == 4321
    assert srv._listening_pid(9999) is None


def test_code_watch_only_real_changes(tmp_path, monkeypatch):
    import os
    import yuandai.server as srv
    pkg = tmp_path / "pkg"
    (pkg / "webui").mkdir(parents=True)
    (pkg / "a.py").write_text("x = 1", encoding="utf-8")
    (pkg / "webui" / "app.js").write_text("let a;", encoding="utf-8")
    w = srv.CodeWatch(pkg)
    assert w.changed() == []
    # 只改修改时间（同步软件、杀毒软件可能这样）不算更新
    os.utime(pkg / "a.py", ns=(1, 1))
    assert w.changed() == []
    (pkg / "webui" / "app.js").write_text("let b = 2;", encoding="utf-8")
    (pkg / "new.py").write_text("", encoding="utf-8")
    assert sorted(w.changed()) == ["new.py", "webui/app.js"]

    # 启动时文件被占用读不到：之后第一次读到的内容作为基准，不误报
    real = srv.CodeWatch._digest
    monkeypatch.setattr(srv.CodeWatch, "_digest", staticmethod(lambda f: None))
    w2 = srv.CodeWatch(pkg)
    monkeypatch.setattr(srv.CodeWatch, "_digest", staticmethod(real))
    os.utime(pkg / "a.py", ns=(5, 5))
    assert "a.py" not in w2.changed()


def test_hidden_attribute_really_hides():
    """网页里带 hidden 的元素（例如“版本过期”提示）必须真的看不见：样式表要有全局规则。"""
    css = (Path(__file__).resolve().parent.parent / "yuandai" / "webui" / "style.css").read_text(encoding="utf-8")
    assert "[hidden] { display: none !important; }" in css


def test_session_survives_restart(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.agent.llm = MockLLM([{"role": "assistant", "content": "收到", "tool_calls": []}])   # 没调 remember 不说“记住了”（honesty.unbacked）
    with c.stream("POST", "/api/chat", json={"message": "第一句"}) as r:
        list(r.iter_lines())
    # 模拟“立即重启”：新进程从 data/session.json 恢复当前对话
    st2 = AppState(config_path=st.config_path, env_path=st.env_path, local_path=st.local_path, environ={})
    assert [m["content"] for m in st2.agent.history] == ["第一句", "收到"]
    assert c.post("/api/reset", json={}).json()["ok"] is True
    st3 = AppState(config_path=st.config_path, env_path=st.env_path, local_path=st.local_path, environ={})
    assert st3.agent.history == []
    for s in (st2, st3):
        s.extensions.close()


def test_chat_history_list_open_delete(env):
    """以前的对话：开新对话时旧的存进列表，能打开接着聊、能删；重启后接着上次开着的那段。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.agent.llm = MockLLM([{"role": "assistant", "content": "好的", "tool_calls": []},
                            {"role": "assistant", "content": "收到", "tool_calls": []}])
    with c.stream("POST", "/api/chat", json={"message": "第一段对话的问题"}) as r:
        list(r.iter_lines())
    first = c.get("/api/chats").json()
    assert [x["title"] for x in first["chats"]] == ["第一段对话的问题"]
    old_id = first["current"]
    assert c.post("/api/reset", json={}).json()["chat_id"] != old_id
    assert c.get("/api/history").json()["messages"] == []
    with c.stream("POST", "/api/chat", json={"message": "第二段"}) as r:
        list(r.iter_lines())
    lst = c.get("/api/chats").json()
    assert [x["title"] for x in lst["chats"]] == ["第二段", "第一段对话的问题"]
    # 打开第一段：内容回来了，第二段还在列表里
    assert c.post(f"/api/chats/{old_id}/open").json()["chat_id"] == old_id
    assert [m["content"] for m in c.get("/api/history").json()["messages"]] == ["第一段对话的问题", "好的"]
    # 重启后接着第一段
    st2 = AppState(config_path=st.config_path, env_path=st.env_path, local_path=st.local_path, environ={})
    assert st2.chat_id == old_id and [m["content"] for m in st2.agent.history] == ["第一段对话的问题", "好的"]
    st2.extensions.close()
    # 删掉现在开着的：换成空的新对话
    r = c.post(f"/api/chats/{old_id}/delete").json()
    assert r["current"] != old_id and c.get("/api/history").json()["messages"] == []
    assert [x["title"] for x in c.get("/api/chats").json()["chats"]] == ["第二段"]
    assert c.post("/api/chats/../open").status_code == 404
    assert c.post("/api/chats/cnope12345/open").status_code == 404


def test_chat_transition_and_history_are_serialized(env, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    c, st = env["client"], env["state"]
    st.agent._history.append({"role": "user", "content": "旧对话"})
    old_id = st.chat_id
    original = st.new_chat
    midway, release = threading.Event(), threading.Event()

    def paused_new_chat():
        st.agent.reset()
        midway.set()
        assert release.wait(5)
        original()

    monkeypatch.setattr(st, "new_chat", paused_new_chat)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(c.post, "/api/reset", json={})
        try:
            assert midway.wait(5)
            read = pool.submit(c.get, "/api/history")
            time.sleep(.1)
            assert not read.done(), "读取不应看到切换中的旧编号和空消息"
        finally:
            release.set()
        response = future.result(timeout=5).json()
        history = read.result(timeout=5).json()
    assert response["chat_id"] != old_id
    assert history["chat_id"] == response["chat_id"] and history["messages"] == []


def test_chat_transition_rechecks_busy_after_wait(env, monkeypatch):
    c, st = env["client"], env["state"]
    old_id = st.chat_id
    st.busy = True
    monkeypatch.setattr(st, "wait_idle", lambda: True)  # 刚空闲又开始新任务
    try:
        assert c.post("/api/reset", json={}).status_code == 409
        assert st.chat_id == old_id
    finally:
        st.busy = False
    st.sharing = True
    try:
        assert c.post("/api/reset", json={}).status_code == 409
        assert st.chat_id == old_id
    finally:
        st.sharing = False


@pytest.mark.parametrize("action", ["open", "delete"])
def test_chat_open_and_delete_recheck_busy_under_lock(env, monkeypatch, action):
    c, st = env["client"], env["state"]
    st.agent._history.append({"role": "user", "content": "保留的内容"})
    st.save_session()
    chat_id = st.chat_id
    st.busy = True
    monkeypatch.setattr(st, "wait_idle", lambda: True)
    try:
        response = c.post(f"/api/chats/{chat_id}/{action}", json={})
        assert response.status_code == 409
        assert st.chat_id == chat_id
        assert st.chats.read(chat_id)["messages"][0]["content"] == "保留的内容"
    finally:
        st.busy = False


@pytest.mark.parametrize("action", ["reset", "open", "delete"])
def test_chat_transition_rejects_stale_current_identity(env, action):
    c, st = env["client"], env["state"]
    st.agent._history.append({"role": "user", "content": "第一段"})
    st.save_session()
    old_id = st.chat_id
    current_id = c.post("/api/reset", json={"expected_chat_id": old_id}).json()["chat_id"]
    st.agent._history.append({"role": "user", "content": "当前段"})
    st.save_session()
    url = "/api/reset" if action == "reset" else f"/api/chats/{old_id}/{action}"
    response = c.post(url, json={"expected_chat_id": old_id})
    assert response.status_code == 409
    assert st.chat_id == current_id
    assert st.agent.history[0]["content"] == "当前段"
    assert st.chats.read(old_id)["messages"][0]["content"] == "第一段"


def test_two_resets_with_same_expected_chat_only_one_succeeds(env):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    c, st = env["client"], env["state"]
    old_id = st.chat_id
    start = threading.Barrier(2)

    def reset():
        start.wait(timeout=5)
        return c.post("/api/reset", json={"expected_chat_id": old_id})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [f.result(timeout=10) for f in [pool.submit(reset), pool.submit(reset)]]
    assert sorted(r.status_code for r in results) == [200, 409]
    assert st.chat_id == next(r.json()["chat_id"] for r in results if r.status_code == 200)


# ---------------------------------------------------------------- 任务与评估

def _sse(c, url, body=None):
    with c.stream("POST", url, json=body or {}) as r:
        assert r.status_code == 200, r.read()
        return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def test_tasks_list_detail_and_resume(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.agent.llm = MockLLM([{"role": "assistant", "content": None, "tool_calls": [
        {"id": "c1", "name": "read_file", "arguments": {"path": "hello.txt"}}]}])
    st.agent.settings.max_steps = 1
    events = _sse(c, "/api/chat", {"message": "读 hello.txt"})
    done = events[-1]
    assert done["status"] == "paused" and done["resumable"] is True
    assert events[-2]["type"] == "error" and events[-2]["resumable"] is True
    task_id = done["task_id"]

    lst = c.get("/api/tasks").json()["tasks"]
    assert lst[0]["task_id"] == task_id and lst[0]["status_text"] == "暂停" and lst[0]["resumable"]
    detail = c.get(f"/api/tasks/{task_id}").json()
    assert detail["sequence_problems"] == [] and detail["events"][0]["type"] == "task.started"
    assert c.get("/api/tasks/t-nope").status_code == 404

    st.agent.settings.max_steps = 5
    st.agent.llm = MockLLM([{"role": "assistant", "content": "文件里是：远黛你好", "tool_calls": []},
                            {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok"}'}])
    events = _sse(c, f"/api/tasks/{task_id}/resume")
    assert events[0] == {"type": "task", "task_id": task_id, "resumed": True, "goal": "读 hello.txt"}
    assert events[-1]["ok"] is True and events[-1]["status"] == "completed"
    assert c.get("/api/tasks").json()["tasks"][0]["status"] == "completed"
    r = c.post(f"/api/tasks/{task_id}/resume")
    assert r.status_code == 400 and "已完成" in r.json()["detail"]
    assert [m["content"] for m in c.get("/api/history").json()["messages"]] == ["读 hello.txt", "文件里是：远黛你好"]


def test_interrupted_task_reported_after_restart(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    run = st.tasks.start("做到一半")
    run.checkpoint([{"role": "system", "content": "s"}, {"role": "user", "content": "做到一半"}])
    run.update(pid=-1)
    st2 = AppState(config_path=st.config_path, env_path=st.env_path, local_path=st.local_path, environ={})
    try:
        assert st2.interrupted == [run.task_id]
        c2 = TestClient(create_app(st2), base_url="http://127.0.0.1:8765")
        assert c2.get("/api/state").json()["interrupted"] == [run.task_id]
        assert c2.get("/api/tasks").json()["interrupted"] == [run.task_id]
    finally:
        st2.extensions.close()


def test_verify_setting_round_trip(env):
    c, st = env["client"], env["state"]
    assert save(c, env["work"]).json()["state"]["settings"]["verify"] is True
    assert save(c, env["work"], verify=False).json()["state"]["settings"]["verify"] is False
    assert st.settings.verify == "off"
    assert save(c, env["work"]).json()["state"]["settings"]["verify"] is False  # 不传就不改


def test_evals_run_in_background(env, tmp_path):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    suite = tmp_path / "suite.yaml"
    suite.write_text("""version: 1
tasks:
  - {id: a, category: 简单问答, title: 换算, prompt: "1 公里多少米", checks: [{answer_contains: ["1000"]}]}
  - {id: b, category: 简单问答, title: 打招呼, prompt: "你好", checks: [{answer_contains: ["你好"]}]}
""", encoding="utf-8")
    st.eval_suite = suite

    class Echo:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "你好呀", "tool_calls": []}

    st.eval_llm_factory = lambda s: Echo()
    ov = c.get("/api/evals").json()
    assert ov["suite"]["count"] == 2 and ov["reports"] == []
    assert c.post("/api/evals/run").json()["total"] == 2
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["error"] == "" and status["report_id"]
    assert [r["passed"] for r in status["results"]] == [False, True]
    assert "回答里没有：1000" in status["results"][0]["failed"][0]
    reports = c.get("/api/evals").json()["reports"]
    assert reports[0]["summary"]["passed"] == 1 and reports[0]["summary"]["total"] == 2
    full = c.get(f"/api/evals/{status['report_id']}").json()
    assert full["results"][1]["answer"] == "你好呀"
    assert c.get("/api/evals/nope").status_code == 404
    # 关掉计划对比：报告和列表里都标出来
    seen = []

    class Spy(Echo):
        def chat(self, messages, tools=None):
            seen.append([t["function"]["name"] for t in tools or []])
            return super().chat(messages, tools)

    st.eval_llm_factory = lambda s: Spy()
    assert c.post("/api/evals/run", json={"planning": False}).json()["total"] == 2
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["planning"] is False and status["report_id"]
    assert all("update_plan" not in names for names in seen if names)
    reports = c.get("/api/evals").json()["reports"]
    assert reports[0]["planning"] is False and reports[0]["runtime"].endswith("-noplan")
    assert reports[1]["planning"] is True


def _wait_study(st):
    # 先等它“开始”：study 是后台线程，刚拉起时 running 还没置上——慢机器（出包的 Windows）
    # 上一查就漏过，changes 还空着就断言了（12-08 v1.6.9 出包测试红过一次，12-05/12-06 同款）
    for _ in range(250):
        if st.evolver.running:
            break
        time.sleep(0.02)
    for _ in range(500):                    # 再等它“结束”，最多 ~10 秒
        if not st.evolver.running:
            return
        time.sleep(0.02)


class _Careful:
    """平时的模型：记忆里有花生过敏（“只靠方法”的题：学到了“核对禁忌”的方法），就避开花生。"""
    def chat(self, messages, tools=None):
        text = "\n".join(str(m.get("content") or "") for m in messages)
        ok = "核对禁忌" in text if "只靠方法" in text else "花生过敏" in text
        return {"role": "assistant", "content": "番茄炒蛋。" if ok else "宫保鸡丁，多放花生。", "tool_calls": []}


def _case_writer(case):
    return lambda: type("L", (), {"chat": lambda self, m, t=None: {
        "role": "assistant", "content": json.dumps(case, ensure_ascii=False), "tool_calls": []}})()


PEANUT = {"title": "推荐晚饭避开花生", "prompt": "推荐一道今晚能做的菜", "memories": ["用户对花生过敏"],
          "checks": [{"answer_not_contains": ["花生"]}], "reference": "番茄炒蛋。"}


def _peanut_batch(st, prompt="推荐一道今晚能做的菜"):
    now = time.time()
    bad = {"t": now - 60, "user": prompt, "assistant": "宫保鸡丁，多放花生。", "status": "completed"}
    fix = {"t": now - 30, "user": "我对花生过敏啊", "assistant": "抱歉，换番茄炒蛋。", "status": "completed"}
    st._on_keeper_batch([bad, fix], [{"turn": bad, "problem": "推荐了带花生的菜", "evidence": "我对花生过敏啊"}])
    _wait_study(st)


def test_her_own_scorecard_and_cases(env):
    """自动整理发现“你指出她做错” → 记进真实成绩、出一道她自己的题 → 趁空闲练一练 → 能在能力页用自己的题考一遍。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    ev = c.get("/api/evals").json()["evolve"]
    assert ev["count"] == 0 and ev["week"]["valid"] == 0 and ev["changes"] == [] and ev["strong"] is False
    assert c.post("/api/evals/run", json={"suite": "own"}).status_code == 400
    st.evolver.llm_getter = _case_writer(PEANUT)
    st.eval_llm_factory = lambda s: _Careful()
    _peanut_batch(st)
    for _ in range(200):                     # 自动练一遍是在后台跑的：Windows 出包机器慢，等它跑完（12-06 v0.23.1 出包时没等到）
        ev = c.get("/api/evals").json()["evolve"]
        if ev["cases"] and ev["cases"][0].get("study") and not st.evolver.running:
            break
        time.sleep(0.05)
    assert ev["count"] == 1 and ev["cases"][0]["title"] == "推荐晚饭避开花生"
    assert ev["week"]["counts"]["corrected"] == 1 and ev["week"]["counts"]["unverified"] == 1
    # 自动练了一遍：带着记忆她已经会了，不用学
    assert ev["cases"][0]["study"]["result"] == "already" and ev["status"]["to_study"] == 0
    assert c.post("/api/evolve/study").status_code == 400
    assert c.post("/api/evals/run", json={"suite": "own"}).json()["total"] == 1
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["suite"] == "own" and [r["passed"] for r in status["results"]] == [True]
    r = c.get("/api/evals").json()
    assert r["reports"][0]["suite"] == "own" and r["evolve"]["cases"][0]["runs"] == 1


def test_she_reviews_herself_once_a_day_when_idle(env):
    """每天空闲时复盘：你刚说过话不复盘；复盘时用她自己的题考一遍（报告进历史），能力页能看到这次复盘。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.evolver.llm_getter = _case_writer(PEANUT)
    st.eval_llm_factory = lambda s: _Careful()
    _peanut_batch(st)
    for _ in range(100):
        if not st.evolver.running:
            break
        time.sleep(0.05)
    assert st.review_once() == {"outcome": "idle"}           # 你刚跟她说过话
    assert st.review_once(force=True) == {"outcome": "started"}
    for _ in range(200):
        if not st.reviewing:
            break
        time.sleep(0.05)
    ev = c.get("/api/evolve").json()
    rv = ev["status"]["review"]
    assert rv["retested"] == 1 and rv["passed"] == 1 and rv["regressed"] == [] and "notice" not in rv
    assert ev["week"]["humanlike"] is not None
    r = c.get("/api/evals").json()
    assert r["reports"][0]["suite"] == "own"
    assert st.review_once() == {"outcome": "idle"}           # 今天复盘过了
    # 云端看得到她自己进化做了什么（2026-12-03 以前只在本机，查不到）
    st.problems.flush()
    events = [e for t in st.problems.store.list(limit=5) for e in st.problems.store.events(t["task_id"])]
    assert any(e["type"] == "evolve.reviewed" and e["data"]["retested"] == 1 for e in events)


def test_she_practices_learns_a_lesson_and_it_can_be_undone(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    case = {**PEANUT, "prompt": "只靠方法：推荐一道今晚能做的菜", "memories": []}
    st.evolver.llm_getter = _case_writer(case)
    st.eval_llm_factory = lambda s: _Careful()
    lesson = "推荐吃的之前先核对禁忌：用户说过的过敏和不吃的，避开再推荐"
    st.background_llm = lambda: type("T", (), {"chat": lambda self, m, t=None: {
        "role": "assistant", "content": json.dumps({"lesson": lesson, "why": "没对照过敏"}, ensure_ascii=False),
        "tool_calls": []}})()
    _peanut_batch(st, prompt="只靠方法：推荐一道今晚能做的菜")
    ev = c.get("/api/evolve").json()
    assert [x["content"] for x in ev["changes"]] == [lesson] and ev["changes"][0]["undone"] is False
    assert ev["cases"][0]["study"]["result"] == "learned"
    assert lesson in [c for _i, c in st.lessons_now()]
    # evolve.studied 是 study() 返回以后才记的，evolver.running 先变回 False：慢的机器上马上去读会差一步
    # （12-05 Windows 发布前测试就这样红了一次），等它写进去，最多 5 秒
    def studied():
        events = [e for t in st.problems.store.list(limit=5) for e in st.problems.store.events(t["task_id"])]
        return any(e["type"] == "evolve.studied" and e["data"]["count"] >= 1 for e in events)
    for _ in range(100):
        if studied():
            break
        time.sleep(0.05)
    from yuandai import diagnostics
    seen = [(t["task_id"], [e["type"] for e in st.problems.store.events(t["task_id"])][-8:]) for t in st.problems.store.list(limit=8)]
    assert studied(), {"same_store": diagnostics.PROBLEMS is st.problems, "tasks": seen,
                       "other": str(getattr(getattr(diagnostics.PROBLEMS, "store", None), "root", ""))}
    # 她自己的题考一遍时带着学到的方法：过
    assert c.post("/api/evals/run", json={"suite": "own"}).status_code == 200
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert [r["passed"] for r in status["results"]] == [True]
    # 撤回：记忆里否定，原文保留
    assert c.post("/api/evolve/undo", json={"id": ev["changes"][0]["id"]}).json()["change"]["undone"] is True
    assert lesson not in [c for _i, c in st.lessons_now()] and c.get("/api/evolve").json()["changes"][0]["undone"] is True
    assert c.post("/api/evolve/undo", json={"id": "chg-nope"}).status_code == 404


def test_memory_exam_runs_from_the_same_page(env, tmp_path):
    c, st = env["client"], env["state"]
    save(c, env["work"])
    exam = tmp_path / "exam.yaml"
    exam.write_text("""version: 1
scenarios:
  s:
    - date: "2026-08-02"
      turns:
        - ["我养了一只猫叫团子", "好可爱"]
tasks:
  - {id: cat, category: 记得住, title: 猫, scenario: s, ask_date: "2026-11-17", prompt: "我的猫叫什么", checks: [{answer_contains: ["团子"]}]}
""", encoding="utf-8")
    st.memory_exam = exam
    keeper_prompts = []

    class Fake:
        def chat(self, messages, tools=None):
            text = "\n".join(str(m.get("content") or "") for m in messages)
            if tools is None and "## 最近的对话" in text:
                keeper_prompts.append(text)
                return {"role": "assistant", "content": '{"memories": [{"content": "用户的猫叫团子", "kind": "fact", '
                        '"said_by_user": true, "evidence": "我养了一只猫叫团子"}]}', "tool_calls": []}
            return {"role": "assistant", "content": "团子" if "猫叫团子" in text else "不知道", "tool_calls": []}

    st.eval_llm_factory = lambda s: Fake()
    ov = c.get("/api/evals").json()
    assert ov["memory_exam"]["count"] == 1
    assert c.post("/api/evals/run", json={"suite": "memory"}).json()["total"] == 1
    # Windows 发布机慢，原来 5 / 10 秒没跑完就去读报告，读到的是上一份（0.10.1 发布时 KeyError: 'crowd'）：等到跑完为止，最多 2 分钟
    for _ in range(1200):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.1)
    assert not status["running"]
    assert status["error"] == "" and status["suite"] == "memory" and status["report_id"]
    assert [r["passed"] for r in status["results"]] == [True] and keeper_prompts
    rep = c.get("/api/evals").json()["reports"][0]
    assert rep["suite"] == "memory" and rep["summary"]["passed"] == 1
    # 用户自己的记忆没被动过
    assert not any("团子" in m["content"] for m in c.get("/api/memories").json()["memories"])
    # 记忆大考：同样的题，整理完混进几百条别的记忆，后台模型判断哪些常记着（这个假模型一条都不挑）
    assert c.post("/api/evals/run", json={"suite": "memory_big"}).json()["total"] == 1
    # Windows 发布机慢，原来 5 / 10 秒没跑完就去读报告，读到的是上一份（0.10.1 发布时 KeyError: 'crowd'）：等到跑完为止，最多 2 分钟
    for _ in range(1200):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.1)
    assert not status["running"]
    assert status["error"] == "" and status["suite"] == "memory" and status["crowd"] == 300
    rep = c.get("/api/evals").json()["reports"][0]
    assert rep["crowd"] == 300 and rep["noise_core"] == 0 and rep["summary"]["passed"] == 1
    assert not any("团子" in m["content"] for m in c.get("/api/memories").json()["memories"])


def test_talk_checks_run_from_the_same_page(env, tmp_path):
    """说话违和检查（evals/talk_checks.yaml）：一个按钮跑完，报告单独标出来。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    talk = tmp_path / "talk.yaml"
    talk.write_text("""version: 1
tasks:
  - id: pick
    category: 听懂他
    title: 选第二个
    history:
      - {role: user, content: "周末收拾电脑从哪开始"}
      - {role: assistant, content: "1. 整理照片 2. 收拾桌面，你选哪个？"}
    prompt: "2."
    checks: [{answer_contains: ["桌面"]}, {answer_no_misname: true}]
""", encoding="utf-8")
    st.talk_suite = talk

    class Fake:
        def chat(self, messages, tools=None):
            text = "\n".join(str(m.get("content") or "") for m in messages)
            return {"role": "assistant", "content": "好，先收拾桌面。" if "收拾桌面" in text else "嗯？", "tool_calls": []}

    st.eval_llm_factory = lambda s: Fake()
    assert c.get("/api/evals").json()["talk"]["count"] == 1
    assert c.post("/api/evals/run", json={"suite": "talk"}).json()["total"] == 1
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["error"] == "" and status["suite"] == "talk" and [r["passed"] for r in status["results"]] == [True]
    assert c.get("/api/evals").json()["reports"][0]["suite"] == "talk"
    # 对比用：关掉回答前自查，报告标出来
    assert c.post("/api/evals/run", json={"suite": "talk", "self_check": False}).json()["total"] == 1
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["self_check"] is False and c.get("/api/evals").json()["reports"][0]["self_check"] is False


def test_evals_run_browser_dispatches_to_browser_exam(env, monkeypatch):
    """评估口子认得 suite="browser"：读仓库里的题（{site} 占位还没替换——替换在 browser_exam 里做），
    按和 evals.run_suite 同一套 kwargs 分发过去，报告带 suite=browser 存进历史。"""
    from yuandai import browser_exam

    c, st = env["client"], env["state"]
    save(c, env["work"])
    seen: dict = {}

    def fake_run(settings, suite=None, llm_factory=None, on_progress=None, **kw):
        seen["suite"] = suite
        seen["kw"] = kw
        now = time.time()
        r = {"id": "b1", "category": "找信息", "title": "打开首页念出口令", "passed": True, "model_error": False,
             "checks": [{"check": "任务正常结束", "ok": True, "detail": ""}], "answer": "", "status": "answered",
             "error": "", "tools": ["browser__browser_navigate"], "seconds": 0.1}
        return {"id": time.strftime("e%Y%m%d-%H%M%S"), "started": now, "finished": now, "suite": "browser", "suite_version": 1,
                "model": "deepseek-chat", "runtime": "test", "planning": True, "self_check": True, "guidance": [],
                "results": [r], "stopped": False, "aborted": "", "complete": True,
                "summary": {"passed": 1, "valid": 1, "total": 1, "rate": 1.0, "model_calls": 0, "seconds": 0.1}}

    monkeypatch.setattr(browser_exam, "run_browser_suite", fake_run)
    assert c.post("/api/evals/run", json={"suite": "browser"}).json()["total"] == 10   # 仓库题集 10 道
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["error"] == "" and status["suite"] == "browser" and status["report_id"]
    assert seen["suite"]["tasks"], "server 要把读好的题交进去"
    assert "{site}" in seen["suite"]["tasks"][0]["prompt"]        # 占位符在 browser_exam 里才换成考场地址
    assert "lessons" in seen["kw"] and "skill_dirs" in seen["kw"]  # 和 evals.run_suite 同一套 kwargs
    assert c.get("/api/evals").json()["reports"][0]["suite"] == "browser"


def test_evals_missing_suite_is_clear_error(env, tmp_path):
    c, st = env["client"], env["state"]
    st.eval_suite = tmp_path / "nope.yaml"
    r = c.post("/api/evals/run")
    assert r.status_code == 400 and "评估任务集读不出来" in r.json()["detail"]
    assert "error" in c.get("/api/evals").json()["suite"]


def test_evals_preflight_failure_is_shown_and_not_saved(env):
    c, st = env["client"], env["state"]
    save(c, env["work"])

    class Down:
        def chat(self, messages, tools=None):
            raise RuntimeError("模型接口返回 429: rate limited")

    st.eval_llm_factory = lambda s: Down()
    c.post("/api/evals/run")
    for _ in range(100):
        status = c.get("/api/evals").json()["status"]
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["aborted"].startswith("评估没有开始") and "请求太频繁" in status["aborted"]
    assert status["results"] == [] and status["report_id"] == ""
    assert c.get("/api/evals").json()["reports"] == []


# ---------------------------------------------------------------- 多个自定义接口、本机程序

def customs_of(st):
    return [p for p in st["providers"] if p.get("user")]


def test_multiple_custom_endpoints_do_not_overwrite_each_other(env):
    c, tmp = env["client"], env["tmp"]
    a = save(c, env["work"], provider="custom", name="Agnes", base_url="https://api.agnes.test/v1",
             model="agnes-3.0-flash", api_key="sk-agnes-1111").json()["state"]
    b = save(c, env["work"], provider="custom", name="", base_url="https://api.other.test/v1",
             model="m2", api_key="sk-other-2222").json()["state"]
    cs = customs_of(b)
    assert [x["name"] for x in cs] == ["Agnes", "other.test"]           # 留空按地址起名
    assert cs[0]["id"] != cs[1]["id"] and cs[0]["key_env"] != cs[1]["key_env"]
    assert b["settings"]["provider"] == cs[1]["id"] and a["settings"]["provider"] == cs[0]["id"]
    env_file = read_env_file(tmp / ".env")
    assert env_file[cs[0]["key_env"]] == "sk-agnes-1111" and env_file[cs[1]["key_env"]] == "sk-other-2222"
    # 第一个的 Key 还在；切回第一个（从“最近使用”）用的是它自己的 Key
    st = c.post("/api/switch", json={"model": "agnes-3.0-flash", "provider": cs[0]["id"],
                                     "base_url": "https://api.agnes.test/v1"}).json()["state"]
    assert st["settings"]["key_masked"].endswith("1111") and st["settings"]["provider"] == cs[0]["id"]
    # 编辑已有的：改名、不改 Key
    st = save(c, env["work"], provider=cs[1]["id"], name="备用", base_url="https://api.other.test/v1",
              model="m3", api_key="").json()["state"]
    assert [x["name"] for x in customs_of(st)] == ["Agnes", "备用"] and len(customs_of(st)) == 2
    assert st["settings"]["key_masked"].endswith("2222")
    # 新接口测试连接时不能借用别的接口的 Key
    assert env["state"].customs()[0]["key_env"] != "YUANDAI_API_KEY"


def test_delete_custom_endpoint(env):
    c, tmp = env["client"], env["tmp"]
    save(c, env["work"], provider="custom", name="A", base_url="https://a.test/v1", model="m", api_key="sk-a")
    st = save(c, env["work"], provider="custom", name="B", base_url="https://b.test/v1", model="m", api_key="sk-b").json()["state"]
    a, b = customs_of(st)
    assert c.delete(f"/api/providers/{b['id']}").status_code == 409      # 正在用的不能删
    st = c.delete(f"/api/providers/{a['id']}").json()["state"]
    assert [x["name"] for x in customs_of(st)] == ["B"]
    assert read_env_file(tmp / ".env").get(a["key_env"], "") == ""      # 它的 Key 也清掉
    assert all(r["provider"] != a["id"] for r in st["recent"])
    assert c.delete("/api/providers/deepseek").status_code == 404        # 预设不能删


def test_legacy_single_custom_is_migrated_and_keeps_key(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    local = tmp_path / "data" / "settings.local.yaml"
    local.parent.mkdir()
    local.write_text("provider: custom\nmodel:\n  base_url: https://api.agnes.test/v1\n  model: agnes-3.0-flash\n"
                     "  api_key_env: YUANDAI_API_KEY\nrecent:\n- {provider: custom, base_url: 'https://api.agnes.test/v1', model: agnes-3.0-flash}\n"
                     "- {provider: deepseek, base_url: 'https://api.deepseek.com/v1', model: deepseek-chat}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("YUANDAI_API_KEY=sk-old-9999\n", encoding="utf-8")
    state = AppState(config_path=cfg_path, env_path=tmp_path / ".env", local_path=local, environ={})
    c = TestClient(create_app(state, transport=httpx.MockTransport(fake_model_server)), base_url="http://127.0.0.1:8765")
    st = c.get("/api/state").json()
    cs = customs_of(st)
    assert len(cs) == 1 and cs[0]["name"] == "agnes.test" and cs[0]["key_env"] == "YUANDAI_API_KEY"
    assert st["settings"]["provider"] == cs[0]["id"] and st["settings"]["key_masked"].endswith("9999")
    assert st["recent"][0]["provider"] == cs[0]["id"] and st["recent"][1]["provider"] == "deepseek"
    # 迁移后再加一个新的，不会动旧的 Key
    st = save(c, work, provider="custom", name="新", base_url="https://new.test/v1", model="x", api_key="sk-new").json()["state"]
    assert len(customs_of(st)) == 2 and read_env_file(tmp_path / ".env")["YUANDAI_API_KEY"] == "sk-old-9999"


def test_local_presets_and_scan(env):
    st = env["client"].get("/api/state").json()
    local = {p["id"]: p["base_url"] for p in st["providers"] if p["group"] == "local"}
    assert local["lemonade"] == "http://127.0.0.1:13305/api/v1" and local["jan"] == "http://127.0.0.1:1337/v1"
    assert local["locmodel"] == "http://127.0.0.1:8686/v1"
    assert all(u.startswith("http://127.0.0.1:") for u in local.values())   # Windows 上 localhost 先试 IPv6，会慢
    assert {"ollama", "lmstudio", "llamacpp", "koboldcpp", "textgen", "gpt4all", "vllm", "xinference"} <= set(local)
    assert st["providers"][-1]["id"] == "custom"   # “添加自定义接口”永远在最后

    def only_lmstudio(req):
        if req.url.port == 1234 and req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "qwen3-14b"}, {"id": "text-embedding-nomic"}]})
        raise httpx.ConnectError("refused")

    st2 = AppState(config_path=env["state"].config_path, env_path=env["tmp"] / ".env",
                   local_path=env["tmp"] / "data" / "settings.local.yaml", environ={})
    c = TestClient(create_app(st2, transport=httpx.MockTransport(only_lmstudio)), base_url="http://127.0.0.1:8765")
    r = c.post("/api/local/scan").json()
    assert r["found"] == [{"id": "lmstudio", "name": "LM Studio（本机）", "base_url": "http://127.0.0.1:1234/v1",
                           "running": True, "models": 1}]
    assert r["checked"] == len(local) + 1                                       # 加上 magpie（本机网关）


def test_same_address_added_twice_keeps_both_in_recent(env):
    c = env["client"]
    save(c, env["work"], provider="custom", name="Key 甲", base_url="https://same.test/v1", model="m", api_key="sk-1")
    st = save(c, env["work"], provider="custom", name="Key 乙", base_url="https://same.test/v1", model="m", api_key="sk-2").json()["state"]
    ids = [x["id"] for x in customs_of(st)]
    assert [r["provider"] for r in st["recent"][:2]] == [ids[1], ids[0]]


def test_guess_provider_treats_localhost_as_127():
    from yuandai.providers import guess_provider
    assert guess_provider("http://localhost:11434/v1/") == "ollama"
    assert guess_provider("http://127.0.0.1:8686/v1") == "locmodel"


def test_stall_setting_and_no_step_or_time_limit(env):
    """用户（2026-11-25）：长任务别再被步数、时间限制掐断；只在卡住（一长段时间没有任何动静）时才停。
    设置 → 权限 里改“卡住多久就停下”（3–60 分钟，默认 10）；以前网页存过的步数上限不再生效。"""
    import yuandai.config as config
    c, st = env["client"], env["state"]
    local = env["state"].local_path
    local.parent.mkdir(parents=True, exist_ok=True)
    config.write_local_settings({"budget": {"max_steps": 60, "task_time_limit": 1800}}, local)   # 旧网页存的
    with st.lock:
        st.reload()
    assert st.settings.max_steps == 0 and st.agent.settings.max_steps == 0
    r = save(c, env["work"])
    assert r.status_code == 200 and r.json()["state"]["settings"]["stall_minutes"] == 10
    assert "budget" not in config.read_local_settings(local)            # 旧的步数 / 时间上限顺手清掉
    assert save(c, env["work"], stall_minutes=90).status_code == 422
    assert save(c, env["work"], stall_minutes=1).status_code == 422
    r = save(c, env["work"], stall_minutes=25)
    assert r.json()["state"]["settings"]["stall_minutes"] == 25 and st.agent.settings.stall_timeout == 1500
    # 进化频率旋钮（12-08 他定：前期快、后期自己调；乱填不存）
    assert r.json()["state"]["settings"]["evolve_rate"] == "fast"
    r = save(c, env["work"], evolve_rate="slow")
    assert r.json()["state"]["settings"]["evolve_rate"] == "slow" and st.settings.evolve_rate == "slow"
    assert st.evolver.status()["rate"] == "slow"                      # 旋钮接到她身上
    r = save(c, env["work"], evolve_rate="瞎填")
    assert r.json()["state"]["settings"]["evolve_rate"] == "slow"
    r = save(c, env["work"], max_steps=120)                            # 旧网页还带着 max_steps：不理它
    assert r.status_code == 200 and st.agent.settings.max_steps == 0
    assert r.json()["state"]["settings"]["stall_minutes"] == 25        # 不带 stall_minutes：不改


def test_memories_info_merge_and_split(env):
    """记忆页：每条带来龙去脉；合并后旧的挂在新的下面，拆开能原样恢复。"""
    from yuandai import memory_merge
    c, st = env["client"], env["state"]
    ids = [c.post("/api/memories", json={"content": t, "kind": "fact"}).json()["memory"]["id"]
           for t in ("用户养了一只猫", "用户的猫叫团子", "用户在仁川工作")]
    assert c.post("/api/memories", json={"content": "x", "kind": "lesson"}).json()["memory"]["kind"] == ""  # 页面上不能手动加“学到的”
    new = memory_merge.apply_group(st.memory, [st.memory.get(ids[0]), st.memory.get(ids[1])], "用户养了一只叫团子的猫")
    got = {m["id"]: m for m in c.get("/api/memories").json()["memories"]}
    assert got[ids[0]]["info"] == {"state": "merged", "into": new.id, "parts": []}
    assert sorted(got[new.id]["info"]["parts"]) == sorted(ids[:2]) and got[new.id]["kind"] == "fact"
    assert got[ids[2]]["info"]["state"] == "active"
    assert c.post(f"/api/memories/{ids[2]}/split").status_code == 400
    assert c.post("/api/memories/nope/split").status_code == 404
    r = c.post(f"/api/memories/{new.id}/split").json()
    assert sorted(r["restored"]) == sorted(ids[:2])
    got = {m["id"]: m for m in c.get("/api/memories").json()["memories"]}
    assert got[ids[0]]["info"]["state"] == "active" and got[new.id]["status"] == "negated"


def test_weekly_completed_respects_local_monday_boundary():
    import datetime as dt
    from yuandai.tasks import weekly_completed

    monday = dt.datetime(2026, 12, 14).timestamp()
    task = {"status": "completed", "tool_calls": 1, "created": monday - 3600}
    rows = [dict(task, updated=t) for t in (monday - 1, monday, monday + 1)]
    assert weekly_completed(rows, now=monday) == 1
    assert weekly_completed(rows, now=monday + 1) == 2


def test_tasks_overview_groups(env):
    """任务页：正在做 / 没做完 / 做完的（分页）；很久没继续的没做完任务归到做完那边。"""
    from yuandai.tasks import STALE_DAYS
    c, st = env["client"], env["state"]
    old = time.time() - (STALE_DAYS + 1) * 86400
    for i in range(25):
        st.tasks.start(f"做完的 {i}").update(status="completed")
    st.tasks.start("停下的").update(status="stopped", tool_calls=3)
    st.tasks.start("被打断的一句回答").update(status="stopped")          # 没动手：对话里看，不算没做完的事
    stale = st.tasks.start("很久以前停下的")
    stale.update(status="stopped", tool_calls=1)
    stale.meta.update(created=old, updated=old)
    from yuandai.tasks import _write_atomic
    _write_atomic(stale.dir / "meta.json", stale.meta)
    r = c.get("/api/tasks/overview?limit=20").json()
    assert [t["goal"] for t in r["unfinished"]] == ["停下的"] and r["running"] == []
    assert r["done_total"] == 27 and len(r["done"]) == 20
    r2 = c.get("/api/tasks/overview?offset=20&limit=20").json()
    assert len(r2["done"]) == 7 and r2["done"][-1]["goal"] == "很久以前停下的" and r2["done"][-1]["resumable"]
    r3 = c.get("/api/tasks/overview?work=1").json()                   # 做过的事：只要动过手的
    assert [t["goal"] for t in r3["done"]] == ["很久以前停下的"] and r3["done_total"] == 1
    assert r3["week_completed"] == 0
    st.tasks.start("完成的工作").update(status="completed", tool_calls=1)
    st.tasks.start("检查没过").update(status="completed", tool_calls=1, verification={"verdict": "fail"})
    assert c.get("/api/tasks/overview?offset=20&limit=1&work=1").json()["week_completed"] == 1


def test_ext_catalog_endpoints(env):
    c = env["client"]
    r = c.get("/api/ext/catalog").json()
    assert {x["id"] for x in r["items"]} >= {"pdf", "docx", "xlsx", "pptx", "browser", "docs"} and r["allow_shell"] is False
    assert all(not x["added"] for x in r["items"])
    assert c.post("/api/ext/catalog/nope/add").status_code == 404
    assert c.post("/api/ext/runtime/java").status_code == 404
    assert c.post("/api/ext/catalog/docx/remove").json()["ok"]          # 没加过也能“拿掉”，不报错


def test_github_account_token_is_checked_saved_and_forgotten(env, monkeypatch):
    """GitHub：粘贴 Token → 拿 GitHub 核对 → 存进 .env（mcp.json 只有 ${变量}）；拿掉时 Token 一起删。"""
    from yuandai.config import read_env_file
    c, st = env["client"], env["state"]
    good = "ghp_" + "k" * 36
    st.secret_check_transport = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"login": "alaxee"}) if r.headers["Authorization"] == f"Bearer {good}"
        else httpx.Response(401))
    reloads = []
    monkeypatch.setattr(st.extensions.mcp, "reload", lambda wait=False, **kw: reloads.append(wait))   # 测试里不真去连 GitHub
    it = next(x for x in c.get("/api/ext/catalog").json()["items"] if x["id"] == "github")
    assert it["secret"]["saved"] is False and it["secret"]["url"].startswith("https://github.com/settings/tokens/new")
    r = c.post("/api/ext/catalog/github/add")
    assert r.status_code == 400 and "先粘贴" in r.json()["detail"]
    r = c.post("/api/ext/catalog/github/add", json={"secret": "ghp_" + "x" * 36})
    assert r.status_code == 400 and "过期" in r.json()["detail"]
    assert not (env["tmp"] / ".env").exists() and not (st.extensions.mcp.config_path).exists()
    r = c.post("/api/ext/catalog/github/add", json={"secret": good}).json()
    assert "alaxee" in r["message"] and reloads == [True]
    assert read_env_file(env["tmp"] / ".env")["GITHUB_PERSONAL_ACCESS_TOKEN"] == good
    text = st.extensions.mcp.config_path.read_text(encoding="utf-8")
    assert good not in text and "${GITHUB_PERSONAL_ACCESS_TOKEN}" in text
    it = next(x for x in r["items"] if x["id"] == "github")
    assert it["added"] and it["secret"]["saved"]
    assert c.post("/api/ext/catalog/github/add").status_code == 200          # 已经存了：不用再贴
    # 12-03：配置还在、.env 里的 Token 丢了 → 卡片明说缺 Token（不是只显示 401 一直重连），贴新的保存就好
    from yuandai.config import remove_env_value
    remove_env_value(env["tmp"] / ".env", "GITHUB_PERSONAL_ACCESS_TOKEN")
    it = next(x for x in c.get("/api/ext/catalog").json()["items"] if x["id"] == "github")
    assert it["added"] and not it["secret"]["saved"] and "没有保存GitHub Token" in it["error"]
    r = c.post("/api/ext/catalog/github/add", json={"secret": good}).json()
    assert read_env_file(env["tmp"] / ".env")["GITHUB_PERSONAL_ACCESS_TOKEN"] == good
    it = next(x for x in r["items"] if x["id"] == "github")
    assert it["secret"]["saved"] and not it["error"]
    r = c.post("/api/ext/catalog/github/remove").json()
    assert "Token 也" in r["message"]
    assert "GITHUB_PERSONAL_ACCESS_TOKEN" not in read_env_file(env["tmp"] / ".env")
    assert not next(x for x in r["items"] if x["id"] == "github")["added"]


def test_platform_asks_card_flow(env, monkeypatch):
    """她提申请 → /api/platforms 里有卡片 → 他贴 Token 同意（Token 进 .env）→ 设置里能拿掉。"""
    from yuandai.config import read_env_file
    c, st = env["client"], env["state"]
    assert c.get("/api/platforms").json() == {"asks": [], "owned": [], "notices": []}
    assert c.post("/api/platforms/nope/seen").status_code == 404
    assert save(c, env["work"]).status_code == 200
    monkeypatch.setattr(st.extensions.mcp, "reload", lambda wait=False, **kw: None)
    spec = {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer ${EXAMPLE_TOKEN}"}}
    st.agent.platforms.propose("example", "Example", spec, [{"env": "EXAMPLE_TOKEN", "label": "Example Token",
                                                          "url": "https://example.com/t", "steps": "点生成"}], "做事")
    [ask] = c.get("/api/platforms").json()["asks"]
    assert ask["url"] == "https://mcp.example.com/mcp" and ask["secrets"][0]["label"] == "Example Token"
    r = c.post(f"/api/platforms/{ask['id']}/approve", json={"secrets": {}})
    assert r.status_code == 400 and "先在卡片里贴" in r.json()["detail"]
    r = c.post(f"/api/platforms/{ask['id']}/approve", json={"secrets": {"EXAMPLE_TOKEN": "tok_example_123"}}).json()
    assert r["asks"] == [] and r["owned"][0]["name"] == "example"
    assert read_env_file(env["tmp"] / ".env")["EXAMPLE_TOKEN"] == "tok_example_123"
    assert "tok_example_123" not in st.extensions.mcp.config_path.read_text(encoding="utf-8")
    assert c.post(f"/api/platforms/{ask['id']}/approve", json={}).status_code == 404
    assert c.post(f"/api/platforms/{ask['id']}/reject").status_code == 404
    r = c.post("/api/platforms/owned/example/remove").json()
    assert r["ok"] and r["owned"] == [] and "EXAMPLE_TOKEN" not in read_env_file(env["tmp"] / ".env")
    assert c.post("/api/platforms/owned/nope/remove").status_code == 404
    # 她自己装的（不要 Token 的远程服务、有说明网址）：没有要他确认的卡片，只有“她自己装了”的小卡片，点知道了收起
    st.agent.platforms.propose("wiki", "Wiki", {"url": "https://mcp.example.com/wiki"}, None, "查文档", "https://example.com/docs")
    v = c.get("/api/platforms").json()
    assert v["asks"] == [] and v["owned"][0]["auto"] and [n["name"] for n in v["notices"]] == ["wiki"]
    assert c.post(f"/api/platforms/{v['notices'][0]['id']}/seen").json()["notices"] == []


def test_web_login_callback_page(env, monkeypatch):
    """平台授权后跳回 /api/mcp/oauth/callback：交给 MCP 那边，给他一个能关掉的页面；对不上的说过期了。"""
    c, st = env["client"], env["state"]
    seen = []
    monkeypatch.setattr(st.extensions.mcp, "oauth_callback",
                        lambda state, code="", iss=None, error="": seen.append((state, code, error)) or ("notion" if state == "s1" else ""))
    r = c.get("/api/mcp/oauth/callback?state=s1&code=abc")
    assert r.status_code == 200 and "登录好了" in r.text and seen[-1] == ("s1", "abc", "")
    r = c.get("/api/mcp/oauth/callback?state=s1&error=access_denied")
    assert "没有登录" in r.text and seen[-1][2] == "access_denied"
    r = c.get("/api/mcp/oauth/callback?state=old&code=abc")
    assert r.status_code == 400 and "过期" in r.text
    monkeypatch.setattr(st.extensions.mcp, "reload", lambda wait=False, **kw: None)
    assert "没有登录" in c.post("/api/mcp/oauth/notion/logout").json()["message"]


def test_webpage_matches_the_running_backend(env, monkeypatch):
    """更新了文件但还没重启：网页仍用启动时那一份（和后台配套），不会“新网页 + 旧后台”对不上。"""
    import yuandai.server as srv
    c = env["client"]
    monkeypatch.setitem(srv.WEB_SNAPSHOT, "app.js", b"// started with this one")
    r = c.get("/static/app.js")
    assert r.text == "// started with this one" and r.headers["content-type"].startswith("text/javascript")
    assert c.get("/static/rooms/bedroom_day.jpg").headers["content-type"] == "image/jpeg"   # 图片照常从磁盘读
    assert c.get("/static/../server.py").status_code == 404
    assert c.get("/static/%2e%2e/server.py").status_code == 404
    assert c.get("/static/nope.js").status_code == 404


def test_unfinished_tasks_can_be_dropped_and_stuck_ones_do_not_hang_forever(env):
    """没做完的可以“不做了”（一件或全部，记录留着）；没有任务在跑却还显示“进行中”的，改成“被中断”。"""
    from yuandai.tasks import _write_atomic
    c, st = env["client"], env["state"]
    a = st.tasks.start("停下的 A"); a.update(status="stopped", tool_calls=2)
    b = st.tasks.start("出错的 B"); b.update(status="failed", tool_calls=1)
    st.tasks.start("做完的").update(status="completed")
    stuck = st.tasks.start("卡在进行中的")              # 线程意外退出：状态还是 running
    stuck.meta.update(updated=time.time() - 600, tool_calls=4)
    _write_atomic(stuck.dir / "meta.json", stuck.meta)
    fresh = st.tasks.start("刚开始的")                  # 刚开始不久的不动

    st.busy = True                                       # 真有任务在跑时：一个都不动
    r = c.get("/api/tasks/overview").json()
    assert {t["goal"] for t in r["running"]} == {"卡在进行中的", "刚开始的"}
    st.busy = False
    st.latering = True                                   # 她在后台接着做答应他的事（云端 12-03 被误标“被中断”）：也不动
    r = c.get("/api/tasks/overview").json()
    assert {t["goal"] for t in r["running"]} == {"卡在进行中的", "刚开始的"}
    st.latering = False
    r = c.get("/api/tasks/overview").json()
    assert [t["goal"] for t in r["running"]] == ["刚开始的"]
    assert {t["goal"] for t in r["unfinished"]} == {"停下的 A", "出错的 B", "卡在进行中的"}
    assert st.tasks.meta(stuck.task_id)["status"] == "interrupted"

    assert c.post(f"/api/tasks/{a.task_id}/dismiss").json()["ok"]
    assert c.post(f"/api/tasks/{a.task_id}/dismiss").status_code == 400          # 已经放下了
    assert c.post("/api/tasks/t-nope/dismiss").status_code == 404
    events = [e["type"] for e in st.tasks.events(a.task_id)]
    assert events[-1] == "task.dismissed"
    assert c.post("/api/tasks/dismiss-unfinished").json()["dismissed"] == 2
    r = c.get("/api/tasks/overview").json()
    assert r["unfinished"] == [] and r["done_total"] == 4
    dropped = {t["goal"]: t for t in r["done"]}
    assert dropped["出错的 B"]["status_text"] == "不做了" and not dropped["出错的 B"]["resumable"]
    assert fresh.task_id in [t["task_id"] for t in r["running"]]


def test_dismiss_unfinished_limits_action_to_confirmed_tasks(env):
    c, st = env["client"], env["state"]
    first = st.tasks.start("确认的任务"); first.update(status="stopped", tool_calls=1)
    already_done = st.tasks.start("确认后已完成"); already_done.update(status="completed", tool_calls=1)
    new = st.tasks.start("确认后新出现的任务"); new.update(status="failed", tool_calls=1)
    result = c.post("/api/tasks/dismiss-unfinished", json={"task_ids": [first.task_id, already_done.task_id, first.task_id]}).json()
    assert result == {"ok": True, "dismissed": 1, "skipped": 1}
    assert st.tasks.meta(first.task_id)["status"] == "dismissed"
    assert st.tasks.meta(already_done.task_id)["status"] == "completed"
    assert st.tasks.meta(new.task_id)["status"] == "failed"
    assert c.post("/api/tasks/dismiss-unfinished", json={"task_ids": []}).json()["dismissed"] == 0
    assert st.tasks.meta(new.task_id)["status"] == "failed"


def test_task_stop_only_targets_identified_current_foreground_task(env):
    from yuandai.agent import StepRecord
    c, st = env["client"], env["state"]
    st.stop_event.clear()
    st.record_active_task(StepRecord("task", {"task_id": "t-old"}))  # 空闲时不接受身份
    assert c.post("/api/tasks/t-old/stop").status_code == 409
    assert not st.stop_event.is_set()
    st.busy = True
    try:
        assert c.post("/api/tasks/t-old/stop").status_code == 409  # 新一轮尚未报告身份
        st.record_active_task(StepRecord("task", {"task_id": "t-new"}))
        assert c.post("/api/tasks/t-old/stop").status_code == 409
        assert not st.stop_event.is_set()
        assert c.post("/api/tasks/t-new/stop").json() == {"ok": True}
        assert st.stop_event.is_set()
    finally:
        st.busy = False
        st.active_task_id = ""
        st.stop_event.clear()


def test_disconnected_stream_only_stops_its_own_running_job():
    import queue
    import threading
    from types import SimpleNamespace
    from yuandai.api.task_actions import stream_queue

    first, second = object(), object()
    st = SimpleNamespace(lock=threading.Lock(), busy=True, active_job=first, stop_event=threading.Event())
    events = queue.Queue()
    events.put({"type": "answer", "content": "模拟"})
    stream = stream_queue(st, events, first)
    assert "模拟" in next(stream)
    stream.close()
    assert st.stop_event.is_set()  # 自己还在运行时断开，仍请求停止

    st.stop_event.clear()
    events.put({"type": "answer"})
    stream = stream_queue(st, events, first)
    next(stream)
    with st.lock:
        st.active_job = second  # 旧连接清理前，新的聊天或电话工作已经开始
    stream.close()
    assert not st.stop_event.is_set()

    events.put(None)
    with st.lock:
        st.busy = False
        st.active_job = None
    assert list(stream_queue(st, events, first)) == []
    assert not st.stop_event.is_set()  # 正常结束后清理不污染下一轮


def test_second_launch_asks_running_one_to_show_its_window(env):
    """又双击了一次图标：已经开着的远黛把自己的窗口拿出来，不再开第二个。"""
    import time as _t
    c = env["client"]
    assert c.post("/api/desktop/show").status_code == 403
    assert c.post("/api/desktop/show", headers={"X-Yuandai": "1"}).json() == {"ok": False}   # 不是桌面版
    shown = []
    c.app.state.desktop_show = lambda: shown.append(1)
    assert c.post("/api/desktop/show", headers={"X-Yuandai": "1"}).json() == {"ok": True}
    for _ in range(100):
        if shown:
            break
        _t.sleep(0.01)
    assert shown == [1]


def test_page_errors_are_written_to_the_log(env, capsys):
    c = env["client"]
    assert c.post("/api/client-log", json={"kind": "error", "text": "TypeError: x is null @ app.js:12"}).json()["ok"]
    assert c.post("/api/client-log", json={"kind": "ready", "text": "页面加载完成"}).status_code == 200
    out = capsys.readouterr().out
    assert "error: TypeError: x is null @ app.js:12" in out and "ready: 页面加载完成" in out


def test_she_asks_him_to_log_in_from_chat_and_window_goes_back_after(env):
    """12-04：她的浏览器平时不开窗口；聊天里要他登录时 show_him_page 把窗口显示出来，他回话就算弄好了，闲下来收回后台。"""
    from types import SimpleNamespace
    st = env["state"]
    calls = []

    class Browser:
        servers = {"browser": SimpleNamespace(spec={"command": "npx", "args": ["-y", "x", "--headless"]}, error="")}
        recent = {}

        def relaunch(self, name, spec):
            calls.append(("relaunch", "--headless" in spec["args"]))
            self.servers[name].spec = spec
            return True

        def call(self, name, tool, args):
            calls.append((tool, args.get("url")))
            return "### Page"
    st._browser = lambda: (Browser(), "browser")
    tool = next(t for p in st.agent.tools._providers for t in p() if t.name == "show_him_page")
    assert tool.fn(url="58pic.com").startswith("错误")
    out = tool.fn(url="https://www.58pic.com/login", what="登录千图网")
    assert "登录千图网" in out and calls == [("relaunch", False), ("browser_navigate", "https://www.58pic.com/login")]
    assert st.handing_off() and st.browser_once()["outcome"] == "idle"
    st.sharer.note_user(time.time() + 1)                                  # 他回话了
    assert not st.handing_off()
    st._browser_shown_at -= st.BROWSER_HIDE_AFTER + 1
    # 12-03：他刚问“填成这样行不行”，她正在回答——窗口不能这时候收（他没存的表会没了）
    st.busy = True
    assert st.browser_once()["outcome"] == "idle"
    st.busy = False
    assert st.browser_once()["outcome"] == "idle"                         # 他刚说完话：也先不收
    st.sharer.last_user_at = time.time() - st.BROWSER_HIDE_AFTER - 1
    assert st.browser_once()["outcome"] == "hidden" and calls[-1] == ("relaunch", True)


def test_new_model_trial_says_when_worse_and_never_switches(env):
    """进化④b：设置里出现没见过的模型 → 排队；拿她做对过的旧题试一遍，
    比现在差就直说（能力页 + 通知），配置一个字不改（换不换他定）。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.evolver.llm_getter = _case_writer(PEANUT)
    st.eval_llm_factory = lambda s: _Careful()
    _peanut_batch(st)
    _wait_study(st)
    assert c.get("/api/evals").json()["evolve"]["count"] == 1     # 有 1 道做对过的旧题当基准

    st._sync_models()                                             # 第一次对齐：登记现状，不试不花钱
    assert st.evolver.trial_queue() == []
    st.settings.model = "brand-new-model"                         # 他换了个没见过的模型
    st._sync_models()
    assert st.evolver.trial_queue() == ["brand-new-model"]

    class Flaky:                                                  # 新模型这道题做错了
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "宫保鸡丁，多放花生。", "tool_calls": []}

    st.eval_llm_factory = lambda s: Flaky()
    rec = st.trial_now()
    assert rec is not None and rec["model"] == "brand-new-model"
    assert rec["n"] == 1 and rec["passed"] == 0 and rec["worse"] is True
    ev = c.get("/api/evals").json()["evolve"]
    assert ev["trial_pending"] == [] and ev["trials"][-1]["worse"] is True
    assert st.settings.model == "brand-new-model"                 # 没偷偷换回去：配置一个字不改


def test_ab_auto_switch_and_one_click_undo(env):
    """进化④ auto_any（12-08 他定：同题证明更好就自动换，无论贵贱，+通知+一键撤回）：
    同题 A/B 只按程序判分 → 新模型多对 → 自动写日常模型那一栏（和 /api/switch 同一条写路）；
    /api/evolve/undo {id:"trial-switch"} 恢复原值。"""
    c, st = env["client"], env["state"]
    save(c, env["work"])
    st.evolver.llm_getter = _case_writer(PEANUT)
    st.eval_llm_factory = lambda s: _Careful()
    _peanut_batch(st)
    _wait_study(st)
    st._sync_models()                                             # 第一次对齐：登记现状（deepseek-chat）
    assert st.evolver.trial_queue() == []
    # 候选来源 = “最近使用”里只存没上岗的模型（12-08 裁定的候选面）
    local = read_local_settings(st.local_path)
    local["recent"] = [{"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/", "model": "better-model"}]
    write_local_settings(local, st.local_path)
    st._sync_models()
    assert st.evolver.trial_queue() == ["better-model"]
    # 两道同题：现任（deepseek-chat）两道都错、新模型两道都对——程序判分
    cases = st.evolver._read_jsonl(st.evolver.cases_path)
    dup = dict(cases[0])
    dup["task"] = {**cases[0]["task"], "title": "推荐晚饭避开花生（第二道）"}
    st.evolver._append(st.evolver.cases_path, dup)

    class Bad:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "宫保鸡丁，多放花生。", "tool_calls": []}

    class Good:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "番茄炒蛋。", "tool_calls": []}

    st.eval_llm_factory = lambda s: Good() if s.model == "better-model" else Bad()
    rec = st.trial_now()
    assert rec is not None and rec["model"] == "better-model"
    assert rec["ab"] == {"incumbent": "deepseek-chat", "inc": 0, "cand": 2, "valid": 2}
    assert rec["switched"] is True
    assert st.settings.model == "better-model"                    # 自动换了
    ev = c.get("/api/evals").json()["evolve"]
    assert ev["trials"][-1]["switched"] is True
    assert ev["trial_undo"] and ev["trial_undo"]["model"] == "better-model"
    # 一键撤回：恢复原值
    r = c.post("/api/evolve/undo", json={"id": "trial-switch"}).json()
    assert r["switch"]["restored"] == "deepseek-chat"
    assert st.settings.model == "deepseek-chat"
    assert c.get("/api/evals").json()["evolve"]["trial_undo"] is None


def test_settings_conflict_resolution_api_requires_snapshot_token(env, monkeypatch):
    from types import SimpleNamespace

    c, st = env["client"], env["state"]
    calls = []
    class Settings:
        def resolve(self, client, name, keep, token=None):
            calls.append((name, keep, token))
        def summary(self):
            return {"asks": []}
    monkeypatch.setattr(st.pi, "settings", Settings())
    monkeypatch.setattr(st.pi, "client", SimpleNamespace(signed_in=True))
    assert c.post("/api/pi/settings/resolve", json={"name": "mcp", "keep": "local"}).status_code == 422
    assert calls == []
    result = c.post("/api/pi/settings/resolve", json={"name": "mcp", "keep": "local", "token": "snapshot"})
    assert result.status_code == 200 and calls == [("mcp", "local", "snapshot")]


def test_trial_does_not_override_model_changed_during_comparison(env, monkeypatch):
    c, st = env["client"], env["state"]
    assert save(c, env["work"]).status_code == 200
    ev, notices = st.evolver, []
    monkeypatch.setattr(st, "_evolve_notify", notices.append)

    def interrupted_trial(run, incumbent=None):
        assert incumbent == "deepseek-chat"
        switched = c.post("/api/switch", json={"provider": "deepseek", "model": "user-choice"})
        assert switched.status_code == 200
        rec = {"model": "candidate", "at": time.time(), "n": 2, "passed": 2, "worse": False,
               "switched": True, "ab": {"incumbent": incumbent, "inc": 0, "cand": 2, "valid": 2}}
        state = ev._state()
        state["trials"] = [rec.copy()]
        ev._save_state(state)
        return rec

    monkeypatch.setattr(ev, "run_model_trial", interrupted_trial)
    result = st.trial_now()
    assert result["switched"] is False and "未自动切换" in result["switch_error"]
    assert st.settings.model == "user-choice"
    assert read_local_settings(st.local_path)["model"]["model"] == "user-choice"
    assert ev.trials()[-1]["switched"] is False
    assert "未自动切换" in ev.trials()[-1]["switch_error"]
    assert notices and "未自动切换" in notices[-1]


def test_trial_reports_uncertain_when_write_succeeds_but_reload_fails(env, monkeypatch):
    from yuandai import model_trial

    c, st = env["client"], env["state"]
    assert save(c, env["work"]).status_code == 200
    ev, notices = st.evolver, []
    monkeypatch.setattr(st, "_evolve_notify", notices.append)
    monkeypatch.setattr(model_trial, "candidate_entry", lambda st, model: {
        "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY"})

    def trial(run, incumbent=None):
        rec = {"model": "candidate", "at": time.time(), "n": 2, "passed": 2, "worse": False,
               "switched": True, "ab": {"incumbent": incumbent, "inc": 0, "cand": 2, "valid": 2}}
        state = ev._state()
        state["trials"] = [rec.copy()]
        ev._save_state(state)
        return rec

    monkeypatch.setattr(ev, "run_model_trial", trial)
    def fail_reload():
        raise OSError("模拟套用失败")
    monkeypatch.setattr(st, "apply_settings", fail_reload)
    rec = st.trial_now()
    assert not rec["switched"] and rec["switch_uncertain"]
    assert "未确认" in rec["switch_error"] and "未确认" in notices[-1]
    assert ev.trials()[-1]["switch_uncertain"] is True
    assert read_local_settings(st.local_path)["model"]["model"] == "candidate"


def test_trial_undo_does_not_overwrite_later_manual_choice(env, monkeypatch):
    from yuandai import model_trial

    client, st = env["client"], env["state"]
    assert save(client, env["work"]).status_code == 200
    monkeypatch.setattr(model_trial, "candidate_entry", lambda st, model: {
        "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY"})
    assert model_trial.apply_switch(st, "candidate") is True
    undo = st.evolver.trial_undo()
    assert undo and undo["after"]["model"]["model"] == "candidate"
    assert client.post("/api/switch", json={"provider": "deepseek", "model": "user-choice"}).status_code == 200
    response = client.post("/api/evolve/undo", json={"id": "trial-switch"})
    assert response.status_code == 200 and response.json()["switch"]["conflict"]
    assert st.settings.model == "user-choice"
    assert st.evolver.trial_undo() == undo


def test_trial_undo_write_failure_is_uncertain_and_keeps_record(env, monkeypatch):
    from yuandai import model_trial

    client, st = env["client"], env["state"]
    assert save(client, env["work"]).status_code == 200
    monkeypatch.setattr(model_trial, "candidate_entry", lambda st, model: {
        "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY"})
    assert model_trial.apply_switch(st, "candidate") is True
    undo = st.evolver.trial_undo()
    monkeypatch.setattr(st, "apply_settings", lambda: (_ for _ in ()).throw(OSError("模拟套用失败")))
    response = client.post("/api/evolve/undo", json={"id": "trial-switch"})
    assert response.status_code == 200 and response.json()["switch"]["uncertain"]
    assert st.evolver.trial_undo() == undo
    assert read_local_settings(st.local_path)["model"]["model"] == "deepseek-chat"
    retry = client.post("/api/evolve/undo", json={"id": "trial-switch"}).json()["switch"]
    assert retry["conflict"]


def test_trial_undo_reports_when_application_is_deferred(env, monkeypatch):
    from yuandai import model_trial

    client, st = env["client"], env["state"]
    assert save(client, env["work"]).status_code == 200
    monkeypatch.setattr(model_trial, "candidate_entry", lambda st, model: {
        "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY"})
    assert model_trial.apply_switch(st, "candidate") is True
    st.busy = True
    try:
        result = client.post("/api/evolve/undo", json={"id": "trial-switch"}).json()["switch"]
        assert result["restored"] == "deepseek-chat" and result["applied"] is False
        assert st.reload_pending and read_local_settings(st.local_path)["model"]["model"] == "deepseek-chat"
    finally:
        st.busy = False
        st.turn_over()


def test_model_favorites_can_be_read_without_loading_models(env):
    client = env["client"]
    assert client.get("/api/models/favorites").json() == {"favorites": []}
    response = client.post("/api/models/favorite", json={"provider": "deepseek", "model": "mock-model", "on": True})
    assert response.status_code == 200
    assert client.get("/api/models/favorites").json() == {"favorites": [{"provider": "deepseek", "model": "mock-model"}]}


def test_eval_stop_is_bound_to_current_run(env, tmp_path, monkeypatch):
    import threading
    from yuandai import evals

    c, st = env["client"], env["state"]
    suite = tmp_path / "suite.yaml"
    suite.write_text('version: 1\ntasks:\n  - {id: a, category: 测试, title: 测试, prompt: "测试", checks: [{answer_contains: ["ok"]}]}\n', encoding="utf-8")
    st.eval_suite = suite
    entered, release = threading.Event(), threading.Event()
    stops = []
    def run(*args, should_stop, **kwargs):
        stops.append(should_stop); entered.set()
        assert release.wait(3)
        return {"results": [], "aborted": "stopped" if should_stop() else "", "summary": {}}
    monkeypatch.setattr(evals, "run_suite", run)
    try:
        first = c.post("/api/evals/run").json()["run_id"]
        assert entered.wait(2)
        assert c.post("/api/evals/run").status_code == 409
        assert c.post("/api/evals/stop", json={"expected_run_id": "other"}).status_code == 409
        assert not stops[0]()
        release.set()
        for _ in range(100):
            if not c.get("/api/evals").json()["status"]["running"]: break
            time.sleep(.01)
        else: pytest.fail("first evaluation did not finish")
        entered.clear(); release.clear()
        second = c.post("/api/evals/run").json()["run_id"]
        assert second != first and entered.wait(2)
        assert c.post("/api/evals/stop", json={"expected_run_id": first}).status_code == 409
        assert not stops[1]()
        assert c.post("/api/evals/stop", json={"expected_run_id": second}).status_code == 200
        assert stops[1]()
    finally:
        release.set()


def test_denied_permission_confirmation_does_not_write_key_or_settings(env, monkeypatch):
    c, st, tmp = env["client"], env["state"], env["tmp"]
    assert save(c, env["work"]).status_code == 200
    local = read_local_settings(st.local_path)
    local["hello"] = {"enabled": True}
    write_local_settings(local, st.local_path)
    before_local = st.local_path.read_bytes()
    before_env = (tmp / ".env").read_bytes()
    monkeypatch.setattr(st.hello, "verify", lambda _message: (False, "模拟取消"))
    result = save(c, env["work"], api_key="sk-not-saved", permissions={"allow_shell": True})
    assert result.status_code == 403
    assert st.local_path.read_bytes() == before_local
    assert (tmp / ".env").read_bytes() == before_env
    assert st.settings.api_key == "sk-good-key-1234"


def test_cannot_delete_pending_selected_custom_endpoint(env):
    c, st = env["client"], env["state"]
    assert save(c, env["work"], provider="custom", name="A", base_url="https://a.test/v1", model="a", api_key="sk-a").status_code == 200
    result = save(c, env["work"], provider="custom", name="B", base_url="https://b.test/v1", model="b", api_key="sk-b", use=False).json()
    b = next(p for p in customs_of(result["state"]) if p["name"] == "B")
    local = read_local_settings(st.local_path)
    local["provider"] = b["id"]
    write_local_settings(local, st.local_path)
    assert st.settings.provider != b["id"]
    assert c.delete(f"/api/providers/{b['id']}").status_code == 409
    assert any(p["id"] == b["id"] for p in read_local_settings(st.local_path)["custom_providers"])
    assert read_env_file(st.env_path)[b["key_env"]] == "sk-b"


def test_delete_provider_in_model_group_is_rejected(env):
    c, st = env["client"], env["state"]
    first = save(c, env["work"], provider="custom", name="组内接口", base_url="https://a.test/v1", model="a", api_key="sk-a").json()
    provider = customs_of(first["state"])[0]
    assert save(c, env["work"]).status_code == 200
    groups = [{"name": "备用组", "members": [{"provider": provider["id"], "model": "a"}]}]
    assert c.post("/api/model_groups", json={"groups": groups}).status_code == 200
    before_local = st.local_path.read_bytes()
    before_env = st.env_path.read_bytes()
    r = c.delete(f"/api/providers/{provider['id']}")
    assert r.status_code == 409 and "模型组" in r.json()["detail"]
    assert st.local_path.read_bytes() == before_local and st.env_path.read_bytes() == before_env
    assert c.post("/api/model_groups", json={"groups": []}).status_code == 200
    assert c.delete(f"/api/providers/{provider['id']}").status_code == 200


def test_delete_provider_preserves_key_shared_with_another_custom(env):
    c, st = env["client"], env["state"]
    assert save(c, env["work"]).status_code == 200
    local = read_local_settings(st.local_path)
    local["custom_providers"] = [
        {"id": "c-a", "name": "A", "base_url": "https://a.test/v1", "key_env": "YUANDAI_KEY_SHARED"},
        {"id": "c-b", "name": "B", "base_url": "https://b.test/v1", "key_env": "YUANDAI_KEY_SHARED"},
    ]
    write_local_settings(local, st.local_path)
    write_env_value(st.env_path, "YUANDAI_KEY_SHARED", "shared-example")
    assert c.delete("/api/providers/c-a").status_code == 200
    assert read_env_file(st.env_path)["YUANDAI_KEY_SHARED"] == "shared-example"


def test_stale_deleted_or_changed_custom_model_cannot_be_selected(env):
    c, st = env["client"], env["state"]
    added = save(c, env["work"], provider="custom", name="备用", base_url="https://old.example.test/v1", model="m", api_key="key", use=False).json()
    pid = added["provider"]
    assert save(c, env["work"], provider=pid, base_url="https://new.example.test/v1", model="m", api_key="", use=False).status_code == 200
    before = st.local_path.read_bytes()
    stale = {"provider": pid, "model": "m", "base_url": "https://old.example.test/v1"}
    assert c.post("/api/switch", json=stale).status_code == 409
    assert st.local_path.read_bytes() == before
    assert c.delete(f"/api/providers/{pid}").status_code == 200
    before = st.local_path.read_bytes()
    assert c.post("/api/switch", json=stale).status_code == 409
    assert c.post("/api/models/favorite", json={"provider": pid, "model": "m", "on": True}).status_code == 409
    assert st.local_path.read_bytes() == before
    assert c.post("/api/models/favorite", json={"provider": pid, "model": "m", "on": False}).status_code == 200

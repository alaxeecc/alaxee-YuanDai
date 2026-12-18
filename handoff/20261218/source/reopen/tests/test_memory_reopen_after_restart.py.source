"""乙对话更正后重建服务，重开甲续问，再撤回。只替换只读快照，不调记忆写入口。"""
import json
import socket
import sys
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from yuandai import server
from yuandai.agent import BACKGROUND_HEAD
from yuandai.memory import NEGATED, Memory
from yuandai.models import MockLLM


def _chat(client, llm, text, reply, recalled):
    llm.script.append({"content": reply})
    before = len(llm.calls)
    response = client.post("/api/chat", json={"message": text})
    response.raise_for_status()
    frames = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    assert not any(frame["type"] == "recording" for frame in frames)
    done = frames[-1]
    assert done["type"] == "done" and done["ok"], done
    assert done["answer"] == reply and len(llm.calls) == before + 1
    events = client.get(f"/api/tasks/{done['task_id']}").raise_for_status().json()["events"]
    started, = [e["data"] for e in events if e["type"] == "task.started"]
    assert started["goal"] == text and started["memories"] == recalled
    messages = llm.calls[-1]
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"].partition(BACKGROUND_HEAD)[0].rstrip().endswith(text)
    return messages


def _memories(client):
    rows = client.get("/api/memories").raise_for_status().json()["memories"]
    return {m["id"]: (m["content"], m["info"]["state"], m["info"]["into"]) for m in rows}


def _history(client, chat_id):
    history = client.get("/api/history").raise_for_status().json()
    assert history["chat_id"] == chat_id
    assert all("context" not in m for m in history["messages"])
    return [(m["role"], m["content"]) for m in history["messages"]]


def _evidence(messages, *versions):
    """查假模型收到的系统消息和每一轮附加背景；双方原话不是当前依据。"""
    seen = set()
    for msg in messages:
        if msg["role"] == "assistant":
            continue
        text = msg["content"]
        if msg["role"] == "user":
            spoken, _, text = text.partition(BACKGROUND_HEAD)
            assert all(f"[{m.id}]" not in spoken for m in versions)
        # “以前的情况”后面可能另起一节写仍有效的要求，不能从此截断整份提示。
        kind = "current"
        for line in text.splitlines():
            if line.startswith("## "):
                kind = "current"
            elif line.startswith("以前的情况（"):
                kind = "past"
            elif "否定过下面这些" in line:
                kind = "denied"
            for m in versions:
                marker = f"[{m.id}]"
                if marker in line or m.content in line:
                    assert marker in line and m.content in line
                    seen.add((kind, m.id))
    return seen


@pytest.fixture
def offline(monkeypatch):
    # TestClient 只走进程内请求，连本机的 PI、模型等服务也不应访问。
    blocked = Mock(side_effect=OSError("此测试禁止联网"))
    real_connect = socket.socket.connect

    def connect(sock, address):
        # Windows 的 asyncio 用临时回环连接实现 socketpair，唤醒事件循环。
        if sys.platform == "win32" and sys._getframe(1).f_code is getattr(socket.socketpair, "__code__", None):
            return real_connect(sock, address)
        return blocked(address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo"):
        monkeypatch.setattr(socket, name, blocked)
    for name in ("connect_ex", "sendto", "sendmsg"):
        if hasattr(socket.socket, name):
            monkeypatch.setattr(socket.socket, name, blocked)
    yield
    blocked.assert_not_called()  # 即使业务吞掉网络异常，测试也必须失败。


def test_correct_elsewhere_restart_reopen_and_withdraw(tmp_path, monkeypatch, offline):
    old = Memory("周报先写青松组进度", id="pref-a", kind="preference", created_at=1700000000)
    new = Memory("周报先写云杉组风险", id="pref-b", kind="preference", created_at=1700000010, replaces=old.id)
    snapshot = (old,)
    # 只提供读操作；每次取新的副本，既不写本地记忆库，也不创建 PI 客户端。
    monkeypatch.setattr(server, "FileMemoryService", lambda path: SimpleNamespace(
        path=path, list_all=lambda: deepcopy(list(snapshot))))
    monkeypatch.setattr(server.pc, "PIManager", lambda root, *_: SimpleNamespace(
        root=root / "pi", migrated=False, client=None))
    # 两次建服务都不挂语音条回调：短回复默认会触发 Edge 朗读，不受 network.mode 控制。
    monkeypatch.setattr(server.AppState, "voice_note", None)
    monkeypatch.setenv("YUANDAI_BACKUP_DIR", str(tmp_path / "backup"))
    config = tmp_path / "config.yaml"
    config.write_text(json.dumps({
        "working_dir": str(tmp_path), "data_dir": str(tmp_path / "data"),
        "memory": {"auto": False}, "meaning": {"provider": "off"}, "network": {"mode": "off"},
    }), encoding="utf-8")

    @contextmanager
    def service():
        llm = MockLLM([])
        monkeypatch.setattr(server, "OpenAICompatibleClient", lambda _: llm)
        state = server.AppState(config_path=config, env_path=tmp_path / ".env",
                                local_path=tmp_path / "local.yaml", environ={})
        # 进程内走正式路由，不启动桌面后台服务。
        with closing(state.extensions):
            assert state.settings.data_dir == tmp_path / "data" and not state.settings.memory_auto
            app = server.create_app(state)
            with closing(TestClient(app, base_url="http://127.0.0.1")) as client:
                try:
                    yield client, llm
                finally:
                    state.agent.source_watch.stop()  # 不让上一轮服务的网页监控线程留到重建之后

    first, answer = f"以后{old.content}。", f"好，{old.content}。"
    correction = f"改一下，以后{new.content}。"
    original = [("user", first), ("assistant", answer)]
    corrected = {("past", old.id), ("current", new.id)}
    with service() as (client, llm):
        a = client.get("/api/history").raise_for_status().json()["chat_id"]
        sent = _chat(client, llm, first, answer, [old.id])
        assert _evidence(sent, old, new) == {("current", old.id)}
        b = client.post("/api/reset").raise_for_status().json()["chat_id"]
        assert a != b
        # 乙拿到的是更正完成后的快照，不靠假模型的答复证明写入成功。
        snapshot = (replace(old, status=NEGATED), new)
        sent = _chat(client, llm, correction, "好。", [new.id])
        assert _evidence(sent, old, new) == corrected

    with service() as (client, llm):
        assert _history(client, b) == [("user", correction), ("assistant", "好。")]
        assert _memories(client) == {
            old.id: (old.content, "corrected", new.id), new.id: (new.content, "active", ""),
        }
        # 确认磁盘上的甲确实携带过期背景，不能靠空历史误过。
        cached = client.app.state.yd.chats.read(a)["messages"][0]["context"]
        assert f"[{old.id}]" in cached and old.content in cached
        client.post(f"/api/chats/{a}/open").raise_for_status()
        assert _history(client, a) == original
        sent = _chat(client, llm, "周报现在怎么开头？", "收到。", [new.id])
        assert _evidence(sent, old, new) == corrected

        snapshot = (replace(old, status=NEGATED), replace(new, status=NEGATED))
        withdrawn = _chat(client, llm, "周报开头还有要求吗？", "收到。", [])
        assert _evidence(withdrawn, old, new) == {("denied", old.id), ("denied", new.id)}
        assert _memories(client) == {old.id: (old.content, "denied", ""), new.id: (new.content, "denied", "")}
        for messages in (sent, withdrawn):
            assert messages[1]["role"] == "user"
            assert messages[1]["content"].partition(BACKGROUND_HEAD)[0].rstrip().endswith(first)
            assert messages[2]["role"] == "assistant" and messages[2]["content"] == answer
            assert all(correction not in m["content"] for m in messages)
        assert _history(client, a)[:2] == original
        client.post(f"/api/chats/{b}/open").raise_for_status()
        assert _history(client, b) == [("user", correction), ("assistant", "好。")]

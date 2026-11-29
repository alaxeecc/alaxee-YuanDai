"""聊天和后台的事都用本机模型时：后台的事等他停下来再用模型（不让他的下一句排队、不挤掉提示缓存）。"""
from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai.routing import RoutedLLM
from yuandai.server import AppState, create_app


def client(url):
    return SimpleNamespace(settings=SimpleNamespace(base_url=url, model="m"), chat=lambda *a, **k: {})


@pytest.fixture
def st(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    s = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    s.mind_every = None
    app = create_app(s, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        yield s


def test_local_shared_detection(st):
    st.agent.llm = RoutedLLM([("本机", client("http://127.0.0.1:8080/v1"))])
    st.background = None                                   # 后台的事没单独设：用日常模型（套一层 RoutedLLM）
    assert st.local_shared()
    st.background = RoutedLLM([("智谱", client("https://open.bigmodel.cn/api/paas/v4"))])
    assert not st.local_shared()                           # 后台用云端：不抢
    st.agent.llm = RoutedLLM([("云", client("https://api.deepseek.com"))])
    st.background = RoutedLLM([("本机", client("http://localhost:1234/v1"))])
    assert not st.local_shared()                           # 聊天用云端：不抢


def test_keeper_and_life_wait_for_him_on_a_local_model(st):
    st.agent.llm = RoutedLLM([("本机", client("http://127.0.0.1:8080/v1"))])
    st.background = None
    st.keeper_delay = 20.0
    assert st.keeper_wait() == st.LOCAL_QUIET              # 整理记忆：等他停下来 3 分钟
    st.idle_for = lambda: 30
    assert st.local_quiet()
    st.idle_for = lambda: st.LOCAL_QUIET + 1
    assert not st.local_quiet()
    st.busy = True
    assert st.local_quiet()
    st.busy = False
    assert not st.keeper_busy()
    st.in_call = lambda: True                             # 语音通话中：两句之间再安静也不去用模型
    assert st.local_quiet() and st.keeper_busy()
    st.in_call = lambda: False
    st.agent.llm = RoutedLLM([("云", client("https://api.deepseek.com"))])
    st.idle_for = lambda: 1
    assert st.keeper_wait() == 20.0 and not st.local_quiet()   # 云端：照旧
    st.in_call = lambda: True
    assert not st.local_quiet() and not st.keeper_busy()      # 云端不抢本机模型：通话中后台照常


def test_keeper_accepts_a_delay_function(tmp_path):
    from yuandai.memory import FileMemoryService
    from yuandai.memory_keeper import MemoryKeeper
    k = MemoryKeeper(FileMemoryService(tmp_path / "f.jsonl"), tmp_path / "chat.jsonl", tmp_path / "k.json",
                     llm_getter=lambda: None, delay=lambda: 123.0)
    k.poke()
    assert k._timer is not None and k._timer.interval == 123.0
    k._timer.cancel()

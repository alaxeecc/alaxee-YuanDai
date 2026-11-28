"""本机模型把上一句回答又说一遍（llama.cpp MTP 留着上一次请求的状态）：她不把它当回答，整段重新读再问一次。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM, current_fresh
from yuandai.tools import ToolRegistry

OLD = "今天天气不错，适合出去走走，记得带把伞以防万一。"


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


class LocalMock(MockLLM):
    def __init__(self, script, url="http://127.0.0.1:8090/v1"):
        super().__init__(script)
        self.settings = SimpleNamespace(base_url=url, model="yuandai-brain")
        self.fresh = []

    def chat(self, messages, tools=None, **kw):
        self.fresh.append(current_fresh())
        return super().chat(messages, tools, **kw)


def agent_with(settings, llm, history):
    a = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    a._history.extend(history)
    return a


def test_echo_of_the_previous_answer_is_asked_again_fresh(settings):
    llm = LocalMock([{"role": "assistant", "content": OLD},
                     {"role": "assistant", "content": "三点开会，别忘了带上周的报表。"}])
    a = agent_with(settings, llm, [{"role": "user", "content": "今天天气怎么样"}, {"role": "assistant", "content": OLD}])
    res = a.chat("下午几点开会？")
    assert res.answer.startswith("三点开会") and llm.fresh == [False, True]
    assert a._history[-1]["content"].startswith("三点开会")


def test_same_question_again_or_cloud_model_is_not_an_echo(settings):
    llm = LocalMock([{"role": "assistant", "content": OLD}])
    a = agent_with(settings, llm, [{"role": "user", "content": "今天天气怎么样"}, {"role": "assistant", "content": OLD}])
    assert a.chat("今天天气怎么样").answer == OLD and len(llm.calls) == 1
    cloud = LocalMock([{"role": "assistant", "content": OLD}], url="https://api.deepseek.com/v1")
    b = agent_with(settings, cloud, [{"role": "user", "content": "今天天气怎么样"}, {"role": "assistant", "content": OLD}])
    assert b.chat("下午几点开会？").answer == OLD and len(cloud.calls) == 1


def test_echo_twice_gives_up_after_one_retry(settings):
    llm = LocalMock([{"role": "assistant", "content": OLD}, {"role": "assistant", "content": OLD}])
    a = agent_with(settings, llm, [{"role": "user", "content": "今天天气怎么样"}, {"role": "assistant", "content": OLD}])
    assert a.chat("下午几点开会？").answer == OLD and len(llm.calls) == 2


def test_fresh_requests_skip_the_prompt_cache():
    import httpx
    from yuandai.models import OpenAICompatibleClient, fresh
    from yuandai.config import Settings
    sent = []

    def handler(req):
        import json
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    s = Settings(base_url="http://127.0.0.1:8090/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    c.chat([{"role": "user", "content": "hi"}])
    fresh(lambda: c.chat([{"role": "user", "content": "hi"}]))
    assert "cache_prompt" not in sent[0] and sent[1]["cache_prompt"] is False

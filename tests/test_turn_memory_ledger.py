"""同一实例跨轮与新会话的记忆判定，不读真实数据。"""
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import Memory
from yuandai.models import MockLLM
from yuandai.turn_memory import decide


def test_turn_has_one_source_for_prompt_limit_and_ledger(tmp_path):
    class Snapshot:
        def list_all(self):
            return [Memory("回答要简短", id="a", kind="preference"),
                    Memory("偏爱蓝色", id="b", kind="preference")]

    settings = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", base_url="mock://offline")
    agent = Agent(settings, MockLLM([]), memory=Snapshot())
    agent.core._load()["items"]["a"] = {"core": True, "ask": True, "limit": 80}
    for reset in (True, False):
        prompt, picked = agent.memory_prompt("写周报")
        turn = agent.last_turn_memory
        assert {m.id for m in picked} == {"a", "b"}
        assert {d.memory_id: d.use for d in turn.decisions} == {"a": "requirement", "b": "background"}
        assert "80 字以内" in prompt and prompt.index("偏爱蓝色") < prompt.index("## 他对你的要求")
        assert agent.last_reply_limit == turn.limit == agent.last_memory_cap["turn"]["limit"] == 80
        assert "回答要简短" not in str(turn.audit())
        if reset:
            agent.reset()
            assert not agent.last_memory_cap
        else:
            def broken():
                raise OSError("测试读取失败")
            agent.memory.list_all = broken
            assert agent.memory_prompt("再来") == ("", [])
            assert agent.last_memory_cap["turn"] == agent.last_turn_memory.audit()
            assert agent.last_turn_memory.failure == "OSError"
        assert not agent.last_turn_memory.decisions and agent.last_reply_limit == 0
        assert not agent.core.last_prompt


def test_inferred_or_expired_rows_never_supply_limits():
    rows = [Memory("猜测简短", id="g", source="agent_inferred", kind="preference"),
            Memory("2020-01-01 去旅行", id="p", kind="plan"), Memory("喜欢绿色", id="r", kind="preference")]
    turn = decide(rows, asks={"g", "p"}, limits={"g": 20, "p": 30}, now=1800000000,
                  denied=[Memory("撤回的要求", id="x", status="negated")])
    assert [(d.memory_id, d.use) for d in turn.decisions] == [
        ("g", "reference"), ("p", "history"), ("r", "preference"), ("x", "history")]
    assert turn.limit == 0 and turn.audit()["uses"]["history"] == 2

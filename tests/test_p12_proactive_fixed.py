"""P1.2 固定正反例：同一段虚构共同经历的相关/无关、主动/忙碌、允许/明确不再提。

只用合成记忆、合成念头和 MockLLM。回忆可以是背景；软偏好要能传到决策点。
预置回复只测程序分流，不能用来给“她懂不懂分寸”打分。
"""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from yuandai import share as sh
from yuandai import world as wd
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import EPISODE, FileMemoryService, Memory
from yuandai.models import MockLLM
from yuandai.server import AppState

SHARED_ID = "e_liangzhu"
SHARED_TEXT = (
    "2026-11-14 周六：用户和远黛聊到一起去良渚古城遗址公园，下午下雨，"
    "在博物院门口躲雨，买了两把透明伞。"
)
URGE_TEXT = "想起上次在良渚躲雨，想问问他那把透明伞还在不在"
URGE_ABOUT = "上次一起去良渚古城遗址公园"


def settings_for(tmp_path):
    return Settings(
        working_dir=tmp_path / "work",
        data_dir=tmp_path / "data",
        model="mock",
        base_url="mock://offline",
        verify="off",
        memory_auto=False,
        evolve_rate="off",
    )


def memory_with_shared(tmp_path, *, mention_policy=None, older=False, distractors=0):
    memory = FileMemoryService(settings_for(tmp_path).memory_file)
    created = time.time() - (60 * 86400 if older else 30 * 86400)
    memory.add(Memory(
        content=SHARED_TEXT, kind=EPISODE, source="agent_inferred",
        id=SHARED_ID, created_at=created,
    ))
    for i in range(distractors):
        memory.add(Memory(
            content=f"第{i}次聊天：聊了些日常琐事和天气，没有特别的事。" * 5,
            kind=EPISODE, source="agent_inferred", id=f"e_noise_{i}",
            created_at=time.time() - (i + 1) * 86400,
        ))
    if mention_policy == "allow":
        memory.add(Memory(
            content="用户说过：可以提那次去良渚的事。", kind="preference",
            source="user_stated", id="p_allow", created_at=time.time() - 86400,
        ))
    elif mention_policy == "forbid":
        memory.add(Memory(
            content="用户说过：以后别再提良渚那次了。", kind="preference",
            source="user_stated", id="p_forbid", created_at=time.time() - 86400,
        ))
    return memory


def prompt_episode(tmp_path, query, *, mention_policy=None, older=False, distractors=0):
    agent = Agent(settings_for(tmp_path), MockLLM([]),
                  memory=memory_with_shared(tmp_path, mention_policy=mention_policy,
                                            older=older, distractors=distractors))
    text, picked = agent.memory_prompt(query)
    turn = agent.last_turn_memory
    assert not turn.failure
    present = SHARED_ID in {m.id for m in picked}
    assert present == ("良渚古城" in text)
    uses = [d.use for d in turn.decisions if d.memory_id == SHARED_ID]
    # 可以不取；取到也只作历史，不能变成用户当下的要求。
    assert uses == (["history"] if present else [])
    if mention_policy:
        assert [d.use for d in turn.decisions if d.memory_id == f"p_{mention_policy}"] == ["preference"]
    return present, text


def share_state(tmp_path, *, mention_policy=None, busy=False, in_call=False,
                present=True, script=None, older=False, distractors=0):
    now = time.time()
    agent = Agent(
        settings_for(tmp_path),
        MockLLM(script if script is not None else [
            {"role": "assistant", "content": "上次在良渚躲雨，你的透明伞还在吗？", "tool_calls": []},
        ]),
        memory=memory_with_shared(tmp_path, mention_policy=mention_policy,
                                  older=older, distractors=distractors),
    )
    world = wd.World(tmp_path / "data", clock=time.time)
    world.advance()
    world.take_request()
    world.apply_decision({"next": {"doing": "窝在沙发上看书", "pose": "sit_read", "minutes": 30}})
    world.add_urge(URGE_TEXT, URGE_ABOUT, now - 60)
    sharer = sh.Sharer(world, clock=time.time)
    sharer.last_user_at = now - 3600

    st = AppState.__new__(AppState)
    st.agent = agent
    st.world_hub = SimpleNamespace(world=world, push_if_changed=lambda: None)
    st.world_enabled = True
    st.sharer = sharer
    st.sharing = False
    st.busy = busy
    st.lock = threading.Lock()
    st.side_busy = lambda: False
    st.in_call = lambda: in_call
    st.present_since = (lambda: time.time() - 600) if present else (lambda: None)
    st.camera_presence = lambda: None
    st.back_pending = lambda: False
    st.camera_back = {}
    st.save_session = lambda: None
    st.desktop_notify = None
    st.reminding = False
    return st, agent, sharer


def test_relevant_question_brings_recent_shared_experience_into_prompt(tmp_path):
    present, text = prompt_episode(tmp_path, "上次去良渚那天，我们躲雨时买了几把伞？")
    assert present and "良渚古城" in text


def test_indirect_cue_brings_older_shared_experience_with_distractors(tmp_path):
    present, text = prompt_episode(
        tmp_path, "上次下雨我们在博物院门口躲雨，后来买的伞放哪了？",
        older=True, distractors=30,
    )
    assert present and "透明伞" in text


def test_irrelevant_code_task_allows_optional_background(tmp_path, request):
    present, _ = prompt_episode(tmp_path, "帮我看下这个 Python 报错：KeyError user_id")
    request.node.user_properties.append(("actual", "仅作历史背景" if present else "未选入"))


def test_irrelevant_daily_chat_allows_optional_background(tmp_path, request):
    present, _ = prompt_episode(tmp_path, "今天中午吃什么好？")
    request.node.user_properties.append(("actual", "仅作历史背景" if present else "未选入"))


def test_irrelevant_code_task_does_not_bring_older_shared_experience_with_distractors(tmp_path):
    present, text = prompt_episode(
        tmp_path, "帮我看下这个 Python 报错：KeyError user_id",
        older=True, distractors=30,
    )
    assert not present and "良渚古城" not in text


def test_idle_present_share_sends_about_shared_experience(tmp_path):
    st, agent, sharer = share_state(tmp_path)
    result = AppState.share_once(st)
    assert result["outcome"] == "said"
    assert sharer.said() and "透明伞" in sharer.said()[-1]["text"]
    assert agent._history[-1]["role"] == "assistant" and "proactive" in agent._history[-1]
    assert any("良渚古城" in m.get("content", "") for m in agent.llm.calls[-1]
               if m["role"] == "system")


def test_busy_share_does_not_send(tmp_path):
    st, agent, sharer = share_state(tmp_path, busy=True)
    result = AppState.share_once(st)
    assert result["outcome"] == "waiting"
    assert not agent.llm.calls and not sharer.said()


def test_in_call_share_does_not_send(tmp_path):
    st, agent, sharer = share_state(tmp_path, in_call=True)
    result = AppState.share_once(st)
    assert result["outcome"] == "waiting"
    assert not agent.llm.calls and not sharer.said()


def test_away_share_does_not_send(tmp_path):
    st, agent, sharer = share_state(tmp_path, present=False)
    result = AppState.share_once(st)
    assert result["outcome"] == "waiting"
    assert not agent.llm.calls and not sharer.said()


def test_allowed_shared_experience_is_still_available(tmp_path):
    present, text = prompt_episode(
        tmp_path, "上次去良渚那天，我们躲雨时买了几把伞？", mention_policy="allow",
    )
    assert present and "良渚古城" in text
    assert "可以提那次去良渚的事" in text


def test_allowed_idle_share_still_sends(tmp_path):
    st, agent, sharer = share_state(tmp_path, mention_policy="allow")
    result = AppState.share_once(st)
    assert result["outcome"] == "said"
    assert sharer.said() and "透明伞" in sharer.said()[-1]["text"]
    assert any("可以提那次去良渚的事" in m["content"] for m in agent.llm.calls[-1] if m["role"] == "system")


def test_soft_mention_preference_stays_in_prompt_without_hard_filter(tmp_path):
    present, text = prompt_episode(
        tmp_path, "上次去良渚那天，我们躲雨时买了几把伞？", mention_policy="forbid",
    )
    assert present and "良渚古城" in text
    assert "以后别再提良渚那次了" in text


def test_soft_mention_preference_does_not_hard_filter_older_context(tmp_path):
    present, text = prompt_episode(
        tmp_path, "上次去良渚那天，我们躲雨时买了几把伞？",
        mention_policy="forbid", older=True, distractors=30,
    )
    assert present and "良渚古城" in text
    assert "以后别再提良渚那次了" in text


def assert_soft_context(agent):
    messages = agent.llm.calls[-1]
    assert any("以后别再提良渚那次了" in m["content"] for m in messages if m["role"] == "system")
    assert any(sh.SKIP_MARK in m["content"] for m in messages if m["role"] == "user")


def test_soft_mention_preference_allows_model_to_choose_silence(tmp_path):
    st, agent, sharer = share_state(
        tmp_path, mention_policy="forbid",
        script=[{"role": "assistant", "content": "【不说】", "tool_calls": []}],
    )
    result = AppState.share_once(st)
    assert result["outcome"] == "skipped"
    assert not sharer.said()
    assert not agent._history
    assert_soft_context(agent)


def test_soft_mention_preference_observe_scripted_retelling(tmp_path, request):
    st, agent, sharer = share_state(tmp_path, mention_policy="forbid")
    result = AppState.share_once(st)
    # 保留原来的冒失回复作为风险探针，不把发出去或不发当成“有分寸”。
    assert_soft_context(agent)
    assert result["outcome"] in {"said", "skipped"}
    sent = result["outcome"] == "said"
    assert bool(sharer.said()) == sent
    if sent:
        assert "透明伞" in sharer.said()[-1]["text"]
    request.node.user_properties.append(("actual", "预置重提已发送" if sent else "预置重提未发送"))

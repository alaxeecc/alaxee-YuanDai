"""电话里的话先按上下文“听懂”一遍再交给她（hearing.py）。例子来自云端 12-03 的真实记录。"""
import json
import time
from types import SimpleNamespace

from yuandai import hearing
from yuandai.memory import Memory
from yuandai.models import MockLLM


def _say(text, changed=True):
    return {"role": "assistant", "content": json.dumps({"text": text, "changed": changed}, ensure_ascii=False),
            "tool_calls": []}


def test_parse_keeps_only_real_corrections():
    heard = "那奖励给你一个千亲吧嗯。"
    assert hearing.parse('{"text": "那奖励给你一个亲亲吧嗯。", "changed": true}', heard) == ("那奖励给你一个亲亲吧嗯。", True)
    assert hearing.parse('<think>想想</think>```json\n{"text": "那奖励给你一个亲亲吧嗯。", "changed": true}\n```',
                         heard)[1] is True
    # 说没改 / 一样 / 看不懂：原样
    assert hearing.parse('{"text": "别的", "changed": false}', heard) == (heard, False)
    assert hearing.parse(json.dumps({"text": heard, "changed": True}, ensure_ascii=False), heard) == (heard, False)
    assert hearing.parse("好的", heard) == (heard, False)
    # 补了一大段 / 回答起他来了：不是在纠正识别，原样
    long = json.dumps({"text": heard + "我也想你了，今天过得怎么样呀，要不要我陪你聊聊", "changed": True}, ensure_ascii=False)
    assert hearing.parse(long, heard) == (heard, False)


def test_understand_uses_the_conversation_and_his_words():
    llm = MockLLM([_say("我在千图网上传了三个模板")])
    fixed, changed, _ = hearing.understand(llm, "我在前途网上传了三个模板", "他：帮我看看投稿审核了没\n远黛：还在审核中",
                                           "在做的项目：办公模板投稿（千图网）")
    assert (fixed, changed) == ("我在千图网上传了三个模板", True)
    prompt = llm.calls[0][0]["content"]
    assert "前途网" in prompt and "还在审核中" in prompt and "办公模板投稿（千图网）" in prompt
    assert "保持原样" in prompt                   # 拿不准就不改：她自己还会再判断


def test_slow_or_broken_model_hands_over_what_was_heard():
    class Slow(MockLLM):
        def chat(self, messages, tools=None, **kw):
            time.sleep(1.0)
            return super().chat(messages, tools)

    t0 = time.monotonic()
    assert hearing.understand(Slow([_say("x")]), "云宝你好", "", "", timeout=0.2)[:2] == ("云宝你好", False)
    assert time.monotonic() - t0 < 0.9

    class Broken:
        def chat(self, messages, tools=None):
            raise RuntimeError("断网")

    assert hearing.understand(Broken(), "云宝你好", "", "")[:2] == ("云宝你好", False)


def test_local_brain_is_left_alone():
    """本机大脑同一时间只能做一件事：插一次会让她回答这句前从头重读，不用它。"""
    local = SimpleNamespace(settings=SimpleNamespace(base_url="http://127.0.0.1:8080/v1"))
    cloud = SimpleNamespace(settings=SimpleNamespace(base_url="https://api.deepseek.com/v1"))
    assert hearing.usable(local) is False and hearing.usable(cloud) is True and hearing.usable(None) is False
    agent = SimpleNamespace(llm=local, history=[])
    assert hearing.listen(agent, "윤宝") == {"text": "윤宝", "raw": "윤宝", "changed": False, "secs": 0.0}


def _mem(content, kind="lesson", source="agent_inferred"):
    return Memory(id=f"m{abs(hash(content)) % 10**6}", content=content, kind=kind, source=source)


def test_vocabulary_has_her_names_projects_and_what_she_learned_from_mishearing():
    mems = [_mem("他语音里说的‘前途网’其实是千图网（58pic.com），出现陌生站名时先按上下文核对"),
            _mem("他喜欢喝冰美式", kind="preference", source="user_stated"),
            _mem("名字 小明，邮箱 xiaoming@example.com", kind="fact", source="user_stated")]
    agent = SimpleNamespace(
        memory=SimpleNamespace(list_all=lambda: mems),
        ventures=SimpleNamespace(all=lambda: [{"title": "办公模板投稿（千图网）", "status": "running"},
                                              {"title": "早就停了的项目", "status": "stopped"}]))
    words = hearing.vocabulary(agent)
    assert "远黛" in words and "云宝" in words and "阿黛" in words
    assert "办公模板投稿（千图网）" in words and "早就停了的项目" not in words
    assert "前途网" in words                      # 她听错过、自己记下的
    assert "冰美式" not in words                  # 和听写无关的喜好不放
    assert "xiaoming@example.com" in words        # 他的名字、资料：识别最容易错的就是这些
    assert len(words) <= hearing.WORDS_BUDGET


def test_context_lines_are_recent_and_short():
    hist = [{"role": "user", "content": f"第{i}句" + "长" * 300} for i in range(10)]
    text = hearing.context_lines(hist)
    assert "第9句" in text and "第3句" not in text and len(text) < 6 * (hearing.CLIP + 10)
    assert "第一句" in hearing.context_lines([])


def test_typed_chat_knows_he_often_dictates(tmp_path):
    """12-03“一千个亲”：那句是他在聊天框里用输入法语音输入的（不是电话），她不知道字是听写出来的，
    照字面答应了“一千个亲亲”还一直要账。聊天用的系统提示里要告诉她：聊天框里的话也常是语音转的，
    听着不合常理的数量 / 名字先别当真；整理记忆时也别把这种记下来。"""
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.memory_keeper import PROMPT
    from yuandai.models import MockLLM

    chat = Agent(Settings(data_dir=tmp_path / "yd"), MockLLM([])).system_prompt(dynamic=False)
    assert "输入法的语音输入" in chat and "别拿它要账" in chat
    assert "聊天框里他也常用输入法语音输入" in PROMPT and "不要记" in PROMPT

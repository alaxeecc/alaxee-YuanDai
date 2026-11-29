"""2026-12-14：回答里不写【笑】【挥手】这种舞台说明（真人发消息不会这样写）；对得上的动作照样交给屏幕里的身体。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.agent import SYSTEM_PROMPT, Agent, SpokenStream
from yuandai.config import Settings
from yuandai.gestures import split_gesture
from yuandai.models import MockLLM


def test_stage_directions_are_taken_out_and_still_move_her_body():
    said = ("【笑】\n\n好。\n\n我自己的名字嘛，就两个：大名远黛，小名停云。\n\n"
            "要是发现我哪里答得慢，直接指出来就行，我记着。\n\n【挥手】")
    text, gesture = split_gesture(said)
    assert text == "好。\n\n我自己的名字嘛，就两个：大名远黛，小名停云。\n\n要是发现我哪里答得慢，直接指出来就行，我记着。"
    assert gesture == "laugh"                                    # 第一个对得上的动作：给屏幕里的她
    assert split_gesture("这个（笑）你又熬夜了 *叹气*") == ("这个你又熬夜了", "laugh")
    assert split_gesture("（轻轻歪头）嗯？") == ("嗯？", "")


def test_ordinary_brackets_are_left_alone():
    for x in ("【注意】先备份", "见（第 3 步）", "- [ ] 待办", "[链接](http://a.com)", "他说（大意）没事",
              "把你卖掉（开玩笑的）", "（一）准备", "*重点*"):
        assert split_gesture(x) == (x, ""), x


def test_she_does_not_read_them_aloud():
    out = []
    sp = SpokenStream(out.append)
    for ch in "【笑】\n\n好呀（挥手）明天见":
        sp.feed(ch)
    sp.end()
    assert "".join(out) == "好呀明天见"


def test_she_is_told_to_show_feelings_in_words(tmp_path):
    assert "【笑】（挥手）*叹气*" in SYSTEM_PROMPT
    agent = Agent(Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off"),
                  llm=MockLLM([{"content": "【笑】\n哈哈，你又来了。\n【挥手】"}]))
    r = agent.chat("嗨")
    assert r.answer == "哈哈，你又来了。" and agent.history[-1]["content"] == "哈哈，你又来了。"


def test_she_does_not_show_or_read_media_markers_while_typing():
    """【语音】【表情包：…】【图片：…】边写边出来时就去掉（以前要等写完，聊天框和语音里会先冒出来）。"""
    from yuandai.expressive import split_media
    for x in ("【语音】\n晚安呀，早点睡", "好呀【表情包：开心】", "给你看【图片：C:/Users/me/Pictures/2026/海边日落那张.jpg】\n好看吧",
              "【注意】别忘了", "[语音条]来啦", "我发个语音给你", "【笑】\n【表情包：得意】哼哼"):
        out = []
        sp = SpokenStream(out.append)
        for ch in x:
            sp.feed(ch)
        sp.end()
        want = split_media(split_gesture(x)[0])[0].strip()
        assert "".join(out).strip() == want, (x, out)
        assert not any(w in "".join(out) for w in ("【语音", "表情包", "【图片", "[语音"))

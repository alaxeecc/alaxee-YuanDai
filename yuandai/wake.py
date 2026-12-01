"""喊她的名字叫醒她（远黛 / 阿黛 / 停云 / 云宝）：不点“语音”，直接开口叫她，就开始语音通话。

怎么做的（全在这台电脑上，免费、不联网，声音不出这台电脑）：
- 网页开着时（远黛自己的窗口或浏览器），设置里打开“喊名字叫醒她”后，网页一直听着麦克风；
  听到一小段人声（不到 5 秒）就交给这里，用本机语音识别（SenseVoice，和通话时用的同一个）认出字；
- 认出的话里有她的名字、而且是在叫她（名字在开头，或者整句话很短），网页就开始语音通话；
  名字后面接着说的话（“阿黛，明天会下雨吗”）当成通话里的第一句，她直接回答，不用再说一遍。
- 只认本机识别：一直开着的麦克风不能把声音传到云端。本机识别没准备好时这个功能不工作（设置里会说明）。

识别会把名字写成同音字（“远代”“阿呆”“婷云”“云豹”）：同音字也认，但要求后面跟着停顿（逗号）或整句话就是名字，
免得“元代的历史”“停运了”“云豹”这种平常的话把她叫起来。
"""
from __future__ import annotations

import re

NAMES = ("远黛", "阿黛", "停云", "云宝")      # 他叫她的名字（12-01）
RATE = 16000                                   # 网页送来的声音：16 kHz、16 位单声道
MIN_BYTES = int(RATE * 2 * 0.3)                # 太短（不到 0.3 秒）：咳嗽、敲桌子
MAX_BYTES = int(RATE * 2 * 6)                  # 太长（超过 6 秒）：在跟别人说话、电视，不认
# 识别常写成的同音字（不分声调）
_SOUNDS = {
    "远": "远元原园员圆源缘援院愿苑袁猿媛渊鸳",
    "黛": "黛代带待呆戴袋贷岱殆怠逮玳埭",
    "阿": "阿啊",
    "停": "停亭婷庭听挺廷霆蜓田甜",          # 他说“停云”，识别写成过“田云”（12-01 的记录）
    "云": "云运允韵匀芸耘昀筠晕",
    "宝": "宝保报抱包豹饱堡褒鸨葆",
}
_LEAD = "喂嘿哎诶欸嗨哈啊呀嗯唉hiHI"   # 叫名字前常带的一声
LEAD_MAX = 3                           # 名字前面最多几个字（“喂，远黛”“哎阿黛”）
SHORT = 8                              # 整句不超过这么多字：名字在哪都算叫她（“在吗远黛”）
_PUNCT = re.compile(r"[\s，。！？、,.!?~…—\-：:；;“”\"'（）()]")
_TAGS = re.compile(r"<\|[^|>]*\|>")


def _sounds_like(a: str, b: str) -> bool:
    return a == b or a in _SOUNDS.get(b, b)


def find_name(text: str) -> dict | None:
    """识别出的一句话 → 是不是在叫她：{"name": 叫的哪个名字, "rest": 名字后面接着说的话}；不是返回 None。"""
    raw = _TAGS.sub("", text or "").strip()
    chars = [(i, c) for i, c in enumerate(raw) if not _PUNCT.fullmatch(c)]   # 去掉标点后的字（记着原来的位置）
    plain = "".join(c for _, c in chars)
    if len(plain) < 2:
        return None
    for k in range(len(plain) - 1):
        two = plain[k:k + 2]
        name = next((n for n in NAMES if _sounds_like(two[0], n[0]) and _sounds_like(two[1], n[1])), None)
        if name is None:
            continue
        end = chars[k + 1][0] + 1                      # 名字最后一个字后面（原文里的位置）
        after = raw[end:]
        paused = not after.strip() or bool(_PUNCT.fullmatch(after.lstrip(" ")[:1]))   # 名字后面停了一下 / 话到这儿
        before = plain[:k]
        if before and (len(before) > LEAD_MAX or any(c not in _LEAD for c in before)):
            # 名字前面还有别的话：短短一句、名字在句末（“在吗远黛”）才是叫她；“我家云宝很可爱”是在说她
            if len(plain) > SHORT or not paused:
                continue
        if two != name and not paused:
            continue                                   # 同音字（“阿呆”“停运”）：后面得停一下，或者话就到这儿，才算叫她
        rest = after.lstrip(" ，。！？、,.!?~…—-：:；;").strip()
        again = find_name(rest) if rest else None
        if again is not None and any(_sounds_like(a, b) for a, b in zip(_PUNCT.sub("", rest)[:2], again["name"])):
            rest = again["rest"]                       # “云宝云宝”“阿黛，阿黛”：叫了两遍
        if len(_PUNCT.sub("", rest)) < 2:
            rest = ""                                  # 只是“远黛？”“阿黛呀”：叫她，没说别的
        return {"name": name, "rest": rest}
    return None

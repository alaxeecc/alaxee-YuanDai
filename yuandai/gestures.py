"""她说话时配的动作（屏幕小世界里的身体表现）。

远黛自己决定要不要配动作：想撒娇、开玩笑、说悄悄话时凑近屏幕，打招呼挥手，被逗笑了笑……
做法是在回答最前面单独写一行【动作：凑近】。程序把这一行取出来交给屏幕小世界，从回答里删掉——
用户在聊天里看不到，朗读不会念，记忆里也不会有。这样不用多调用一次模型，换什么模型都能用。
"""
from __future__ import annotations

import re

# 她写的名字 → 协议里的动作 id（渲染端按 id 播动画）
GESTURES = {
    "凑近": "lean_in",   # 走到屏幕前，身体前倾把脸凑近你说
    "挥手": "wave",
    "笑": "laugh",
    "害羞": "shy",
    "嘟嘴": "pout",
}

_LINE = re.compile(r"[ \t]*[【\[]\s*动作\s*[:：]\s*([^】\]\n]{1,12}?)\s*[】\]][ \t]*\n?")


def split_gesture(text: str) -> tuple[str, str]:
    """从回答里取出动作标记。返回（去掉标记后的回答，动作 id；没有或不认识就是空）。

    只认第一个标记；回答里其他位置出现的同样格式的行也一并删掉，免得露给用户。
    """
    if not text:
        return text, ""
    if "动作" not in text:
        return drop_empty_fences(text), ""
    gesture = ""
    m = _LINE.search(text)
    if m:
        gesture = GESTURES.get(m.group(1).strip(), "")
    cleaned = drop_empty_fences(_LINE.sub("", text)).strip()
    return cleaned, gesture


# 空的代码框：有的模型把【动作：笑】包在 ``` 里写在最后，删掉标记后只剩一个空框；模型自己也偶尔吐出空框
_EMPTY_FENCE = re.compile(r"(?:^|\n)[ \t]*(`{3,}|~{3,})[\w+#.-]*[ \t]*\n(?:[ \t]*\n)*[ \t]*\1[ \t]*(?=\n|$)")


def drop_empty_fences(text: str) -> str:
    """去掉回答里什么都没有的代码框（聊天里会显示成一个空黑框）。"""
    if not text or ("```" not in text and "~~~" not in text):
        return text
    out = _EMPTY_FENCE.sub("", text)
    return out.strip() if out != text else text


def prompt(allow_lean: bool = True) -> str:
    """告诉远黛怎么配动作（只在屏幕小世界开着时加进系统提示）。"""
    names = [n for n in GESTURES if allow_lean or n != "凑近"]
    lean = ("凑近＝走到屏幕前、身体前倾把脸凑近用户说话，适合撒娇、开玩笑、说悄悄话、特别想让用户看着你的时候；"
            if allow_lean else "")
    return (
        "说话时可以配一个动作，让屏幕里的你更生动：在回答最前面单独写一行【动作：X】，X 是 "
        + "、".join(names) + " 之一。"
        + lean
        + "挥手＝打招呼或道别；笑＝开心、被逗笑；害羞＝被夸、不好意思；嘟嘴＝假装生气、撒娇地抱怨。"
        "按你这句话想表达的感觉来选；大多数回答不需要动作，就不要写；办正事（查资料、改文件、回答问题）时一般不需要。"
        "这一行只给屏幕里的身体看，用户看不到，不要在正文里提到它。"
    )

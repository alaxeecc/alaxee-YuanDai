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


# 模型自己写的“舞台说明”：【笑】（挥手）*叹气* [歪头] 这种。真人发消息不会这么写——情绪在话里、语气里。
# 只认括号里很短、像动作 / 表情的（带下面这些字），【注意】【总结】这类小标题不动。（2026-12-14 他说：要和真人一模一样，去 AI 化）
_ACT = (r"笑|挥手|招手|摆手|害羞|脸红|红了脸|嘟嘴|撅嘴|噘嘴|凑近|靠近|凑过来|眨眼|眨眨眼|歪头|歪着头|叹气|叹了口气|摊手|耸肩|点头|摇头|"
        r"吐舌|捂脸|抱抱|拥抱|蹭|托腮|撇嘴|皱眉|眯眼|伸懒腰|打哈欠|哈欠|跺脚|鼓掌|拍手|比心|低头|抬头|小声|轻声|停顿|沉默|"
        r"想了想|愣|撒娇|委屈|生气|惊讶|偷看|看着你|看向你|揉眼|揉揉|戳|拍拍|转圈|晃|挠头|咬唇|抿嘴|扶额|捂嘴|叉腰|哼|嘻嘻|"
        r"开心|难过|无奈|得意|认真|动作|表情")
_OPEN_CLOSE = (("【", "】"), ("[", "]"), ("［", "］"), ("（", "）"), ("(", ")"), ("*", "*"), ("〔", "〕"))
_STAGE = re.compile("|".join(
    rf"{re.escape(o)}\s*((?:(?!{re.escape(c)})[^\n{re.escape(o)}]){{0,10}}?(?:{_ACT})(?:(?!{re.escape(c)})[^\n]){{0,10}}?)\s*{re.escape(c)}"
    for o, c in _OPEN_CLOSE))
_WORD_GESTURE = (("挥手", "wave"), ("招手", "wave"), ("摆手", "wave"), ("凑近", "lean_in"), ("靠近", "lean_in"),
                 ("凑过来", "lean_in"), ("害羞", "shy"), ("脸红", "shy"), ("红了脸", "shy"), ("嘟嘴", "pout"),
                 ("撅嘴", "pout"), ("噘嘴", "pout"), ("笑", "laugh"))


def _stage_ok(inner: str) -> bool:
    """括号里像不像动作 / 表情：短、是中文、没有数字和英文字母（“（见第 3 步）”“[link]”不算）。"""
    t = inner.strip()
    if "玩笑" in t or "笑话" in t:                           # “（开玩笑的）”是真人也会写的话，不是动作
        return False
    return 0 < len(t) <= 12 and not re.search(r"[0-9A-Za-z/:：，,。.!?？！]", t)


def stage_at_start(buf: str) -> int:
    """buf 开头是一个舞台说明：返回它的长度；不是 = 0（边说边念时用，见 agent.SpokenStream）。"""
    m = _STAGE.match(buf)
    if not m or not _stage_ok(next(g for g in m.groups() if g is not None)):
        return 0
    return m.end()


OPENERS = "".join(o for o, _ in _OPEN_CLOSE)
CLOSERS = "".join(c for _, c in _OPEN_CLOSE)


def strip_stage(text: str) -> tuple[str, str]:
    """去掉回答里的舞台说明（【笑】（挥手）*叹气*），返回（去掉以后的回答，第一个能对上的动作 id）。
    屏幕小世界开着时，对得上的动作照样交给身体做；聊天里看不到，朗读也不会念。"""
    if not text:
        return text, ""
    gesture = ""

    def cut(m: re.Match) -> str:
        nonlocal gesture
        inner = next(g for g in m.groups() if g is not None)
        if not _stage_ok(inner):
            return m.group(0)
        if not gesture:
            gesture = next((gid for w, gid in _WORD_GESTURE if w in inner), "")
        return "\x00"
    out = _STAGE.sub(cut, text)
    if "\x00" not in out:
        return text, ""
    out = re.sub(r"[ \t]*\x00[ \t]*", "", out)            # 标记连同两边的空格一起去掉
    out = re.sub(r"\n[ \t]*(?=\n)", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out, gesture


def split_gesture(text: str) -> tuple[str, str]:
    """从回答里取出动作标记。返回（去掉标记后的回答，动作 id；没有或不认识就是空）。

    只认第一个标记；回答里其他位置出现的同样格式的行也一并删掉，免得露给用户。
    模型没按格式写、直接写成【笑】（挥手）这种舞台说明的，也一并去掉（strip_stage），对得上的动作照样给身体。
    """
    if not text:
        return text, ""
    gesture = ""
    if "动作" in text:
        m = _LINE.search(text)
        if m:
            gesture = GESTURES.get(m.group(1).strip(), "")
        text = _LINE.sub("", text)
    text, acted = strip_stage(text)
    cleaned = drop_empty_fences(text).strip()
    return cleaned, gesture or acted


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
        "正文里不要再写动作、表情（【笑】（挥手）*叹气* 这种都不要）：开心、害羞、无奈就从说的话和语气里出来。"
    )

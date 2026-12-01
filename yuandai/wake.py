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

ALIASES_MAX = 20                               # 他最多记下几种识别写成的叫法

NAMES = ("远黛", "阿黛", "停云", "云宝")      # 他叫她的名字（12-01）
RATE = 16000                                   # 网页送来的声音：16 kHz、16 位单声道
MIN_BYTES = int(RATE * 2 * 0.3)                # 太短（不到 0.3 秒）：咳嗽、敲桌子
MAX_BYTES = int(RATE * 2 * 6)                  # 太长（超过 6 秒）：在跟别人说话、电视，不认
# 识别常写成的同音字（不分声调）。12-02 他说“停云”“云宝”很难叫醒、“远黛”“阿黛”很容易：以前这张表是手挑的十来个字，
# 识别写成表外的字（“丁云”“定运”“雲寶”“云爆”……）就认不出来。现在按拼音生成：常用简体字（GB2312 一级）
# 和常用繁体字（Big5，识别有时出繁体）里，最常用读音是下面这些的都算——
#   远 yuan、黛 dai、阿 a；停 ting / tin / ding / tian（前后鼻音、t/d 常混，以前记录里写成过“田云”）；
#   云 yun；宝 bao / pao。（yong 不算：“拥抱”“停用”是平常话，会被叫起来）
# 同音字照旧要求后面停一下或整句就是名字（find_name），所以字多了也不会被平常的话叫起来。
# 还是认不出的，他可以在设置里把识别写成的样子点一下“这是在叫她”记下来（aliases）。
_SOUNDS = {
    "远": "远元原园员圆源缘援院愿苑袁猿媛渊鸳冤垣辕怨沅爰員淵湲園圓遠鳶緣鴛轅願騵",
    "黛": "黛代带待呆戴袋贷岱殆怠逮玳埭歹傣迨帶貸",
    "阿": "阿啊",
    "停": "停亭婷庭听挺廷霆蜓田甜丁盯叮钉顶鼎锭定订天添填恬舔腆厅烃汀艇仃忝畋訂酊釘梃頂鈿錠靦闐聽廳",
    "云": "云运允韵匀芸耘昀筠晕郧陨蕴酝孕勻紜雲慍暈運隕氳熨醞韻蘊",
    "宝": "宝保报抱包豹饱堡褒鸨葆苞胞薄雹暴鲍爆抛咆刨炮袍跑泡庖拋皰砲匏報鉋飽褓鮑寶鑤",
}
_LEAD = "喂嘿哎诶欸嗨哈啊呀嗯唉hiHI"   # 叫名字前常带的一声
LEAD_MAX = 3                           # 名字前面最多几个字（“喂，远黛”“哎阿黛”）
SHORT = 8                              # 整句不超过这么多字：名字在哪都算叫她（“在吗远黛”）
_PUNCT = re.compile(r"[\s，。！？、,.!?~…—\-：:；;“”\"'（）()]")
_TAGS = re.compile(r"<\|[^|>]*\|>")


def _sounds_like(a: str, b: str) -> bool:
    return a == b or a in _SOUNDS.get(b, b)


def plain_text(text: str) -> str:
    """识别出的话去掉标签、标点、空格：给“没叫醒时听成了什么”和记下的叫法用。"""
    return _PUNCT.sub("", _TAGS.sub("", text or ""))


def clean_alias(text: str) -> str:
    """他点“这是在叫她”记下的叫法：2–6 个字（去掉标点）；不合格返回空。"""
    t = plain_text(text)[:6]
    return t if len(t) >= 2 else ""


def find_name(text: str, aliases: list[str] | tuple = ()) -> dict | None:
    """识别出的一句话 → 是不是在叫她：{"name": 叫的哪个名字, "rest": 名字后面接着说的话}；不是返回 None。
    aliases：他记下的、识别会把她名字写成的样子（“丁运”“勇报”），和同音字一样算，后面要停一下或整句就是它。"""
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
    return _find_alias(raw, plain, chars, aliases)


def _find_alias(raw: str, plain: str, chars: list, aliases) -> dict | None:
    for a in sorted({clean_alias(x) for x in aliases or ()} - {""}, key=len, reverse=True):
        k = plain.find(a)
        if k < 0:
            continue
        before = plain[:k]
        after = raw[chars[k + len(a) - 1][0] + 1:]
        paused = not after.strip() or bool(_PUNCT.fullmatch(after.lstrip(" ")[:1]))
        if before and (len(before) > LEAD_MAX or any(c not in _LEAD for c in before)) and (len(plain) > SHORT or not paused):
            continue
        if not paused:
            continue                                   # 和同音字一样：后面得停一下，或者话就到这儿
        rest = after.lstrip(" ，。！？、,.!?~…—-：:；;").strip()
        return {"name": a, "rest": rest if len(_PUNCT.sub("", rest)) >= 2 else ""}
    return None

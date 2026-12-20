"""0021：原话 → 有限语义。这里只核对句子，不接触历史、行号或任务。"""
from dataclasses import dataclass, fields
import re

from .cognitive_candidates import MAX_TEXT


@dataclass(frozen=True, slots=True, repr=False)
class Proposal:
    quote: str
    intent: str
    cue: str = ''
    condition: str = ''
    value: str = ''


@dataclass(frozen=True)
class Reading:
    intent: str
    condition: str
    value: str
    count: int = 0  # 明说几回才核对次数；不是用多数消歧
    still_unsure: bool = False


# 语法只认封闭的成分组合。每个表达都必须完整覆盖，不能靠命中关键词放行。
_PLACES = {'安静': 'quiet', '清静': 'quiet', '热闹': 'lively'}
_TASTES = {'淡': 'light', '清淡': 'light', '辣': 'spicy', '麻辣': 'spicy', '辛辣': 'spicy'}
_PLACE = r'(?P<place>安静|清静|热闹)'
_TASTE = r'(?P<taste>淡|清淡|辣|麻辣|辛辣)'
_COMPANY = r'(?P<friends>跟朋友出去|和朋友在一起时|跟朋友一起时)?'
_DOUBT = r'我(?:还没想明白|最近也说不准|还没拿准)'
_WAIT = r'先别拿这(?:点|个)(?:给我们)?挑地方'
_EXPERIENCE = (r'(?:试了几家|这趟出门住了几家不同的旅店，我算弄明白了|'
               r'地方吵不吵那件事我想清楚了|我现在想明白了)')
_PREFERENCE = r'(?:还是|确实)?(?:更喜欢|更中意)' + _PLACE + r'(?:点儿)?的(?:店|地方)?'
_RULES = {
    'pause': (
        _COMPANY + r'选' + _PLACE + r'的地方这事，(?P<cue>等我再试几家再说)',
        _COMPANY + r'到底(?:喜不喜欢(?P<social>凑热闹)|是不是(?P<crowd>人多点)才开心|喜不喜欢'
        + _PLACE + r')，' + _DOUBT + r'，(?P<cue>' + _WAIT + r')',
    ),
    'withdraw': (
        _COMPANY + _PLACE + r'不是我的要求，(?P<cue>以后别按那条选了)',
        r'我以前说的(?P<cue>那个喜好不算数了)，以后别再照着选了',
        r'前后(?P<count>两|三)回(?P<cue>说我口味' + _TASTE + r'的话都不算了)(?:，那阵子是拔了牙才那么吃的)?',
    ),
    'reaffirm': (
        _EXPERIENCE + r'，' + _COMPANY + r'(?P<cue>(?:往后挑地方我)?' + _PREFERENCE + r')',
        _EXPERIENCE + r'，' + _COMPANY + r'我(?P<cue>' + _PREFERENCE + r')',
    ),
    'current': (
        r'(?P<cue>就(?:今晚|今天)这顿给我点个' + _TASTE + r'的)，平时的口味没变',
        r'(?:今晚得跟会计对账，)?(?P<cue>就这顿帮我订个(?:听得清对方说话的)?' + _PLACE
        + r'包间)，(?P<unsure>往后我喜欢哪种还没想好)',
    ),
}


def valid_proposal(p):
    return type(p) is Proposal and all(type(v := getattr(p, f.name)) is str and len(v) <= MAX_TEXT
                                       for f in fields(Proposal)) and bool(p.quote)


def _parse(text: str, intent: str) -> tuple[Reading, str] | None:
    for pattern in _RULES[intent]:
        m = re.fullmatch(pattern, text.removesuffix('。'))
        if not m:
            continue
        parts = m.groupdict()
        condition = 'friends' if parts.get('friends') else ''
        value = (_PLACES.get(parts.get('place')) or _TASTES.get(parts.get('taste'))
                 or ('lively' if parts.get('social') or parts.get('crowd') else ''))
        count = {'两': 2, '三': 3}.get(parts.get('count'), 0)
        return Reading(intent, condition, value, count, bool(parts.get('unsure'))), parts['cue']
    return None


def verify(text: str, p: Proposal) -> tuple[Reading | None, str]:
    if not valid_proposal(p) or text != p.quote:
        return None, 'invalid_proposal'
    if p.intent == 'uncertain':
        return None, 'abstained'
    if p.intent not in _RULES or not p.cue or p.cue not in text:
        return None, 'invalid_proposal'
    parsed = _parse(text, p.intent)
    if not parsed:
        return None, 'unsupported'
    reading, cue = parsed
    # 冻结读者的 general 只表示重申句没有条件词，不能拿它缩小指代范围。
    condition = '' if p.intent == 'reaffirm' and p.condition == 'general' else p.condition
    if (p.cue, condition, p.value) != (cue, reading.condition, reading.value):
        return None, 'mismatch'
    return reading, ''

"""本轮只读的范围判断。只收窄已有偏好，不从原话、话题或索引推导新要求。"""
from __future__ import annotations

import re


# 同一组原因用于决定提示中的注记和体检；正文和匹配到的条件不进账本。
SCOPE_NOTES = {
    'scope_temporary': '（原来有临时限定，不沿用为本轮要求）',
    'scope_excluded': '（这次明确不做对应的事，不套用这条要求）',
    'scope_unknown': '（适用范围或要求不明确，不作硬限制；必要时核实）',
}

# “从今天起”给出的是起点，不是截止时间。无法核实临时要求仍有效时不自动续期。
_TEMPORARY = re.compile(r'(?:这(?:一)?(?:次|回|轮)|本次|本轮|今天|今日)(?!开始|起|以后|之后)|仅此一次|只此一次|(?:仅|只)限一次')
_CLAUSE = re.compile(r'[，,。！？!?；;：:\n]')
# 保留动作：“写周报时”和“只在写周报时”是同一条件，读周报不是写周报。
# 单个“时”要有明确引导词或动作，不能把“小时、计时、时间”当条件。
_POLITE = r'(?:(?:请(?:你)?|麻烦(?:你)?|帮我|给我|替我)\s*)*'
_CONDITION = re.compile(
    r'^(?:(?:用户|他|我)(?:希望|要求)?)?' + _POLITE + r'(?:你|远黛)?(?:以后|今后)?'
    r'(?:(?:只有在|只在|仅在|每当|当|在|如果|每次|(?=[写做给]))(.{2,24}?)(?:的时候|(?<!小)时(?!间|候)|期间|项目中)'
    r'|(.{2,24}?)(?:的时候|期间|项目中))')
# 没有“时”的显式前置条件，如“以后写周报，先列风险”。
_LEADING = re.compile(r'^(?:只有在|只在|仅在|如果|(?:以后|今后)(?=(?:写|做|给)))((?:写|做|给)?[^，,。！？!?；;：:\n]{1,23})$')
_MENTION = re.compile(r'如果|比如|例如|举例|为例|例子|假定|如何|怎么写|讨论|谈谈|说说|是什么意思|注意什么')
_OTHER = re.compile(r'同事|朋友|老板|老师说|家人|室友|客户|别人')
_PAST = re.compile(r'(?:已经|曾经|之前|上次|昨天|昨日|刚刚|刚才)(?:也|已经|在|还在|就|才)?$')
_NEGATIVE = re.compile(r'(?:不(?:要|用|必|再|想|需要|打算)?|别|无需|取消|暂停|停止)(?:再|继续|帮我|替我|去|来)*$')


def _normalize(text: str) -> str:
    return re.sub(r'([写做])一?[份封个篇张本]', r'\1', text.strip())


def _target(text: str) -> str:
    # 原话里的“帮我写周报的时候”与整理后的“写周报时”是同一条件。
    return re.sub(r'^(?:请(?:你)?|帮我|给我|替我|麻烦(?:你)?)', '', _normalize(text))


def _conditions(text: str):
    parts = _CLAUSE.split(text)
    for i, raw in enumerate(parts):
        clause = _normalize(raw)
        if match := _CONDITION.match(clause):
            yield _target(match[1] or match[2])
        elif i + 1 < len(parts) and (match := _LEADING.match(clause)):
            yield _target(match[1])


def targets(text: str) -> set[str]:
    """一句话里作为条件提到的事。用于判断续接时是否需要重新确认范围。"""
    return set(_conditions(text))


def _state(target: str, text: str) -> str:
    action = target[:1] if target.startswith(('写', '做', '给')) else ''
    rest = target[len(action):]
    if not rest:  # 只剩称呼或动作，不能误命中所有请求，也不应中断其他记忆的判断。
        return 'scope_unknown'
    # 当前请求与续接话题不混用。同一条消息内改口，以最后一次明确指向该任务的表达为准。
    for raw in reversed(_CLAUSE.split(text)):
        clause = _normalize(raw)
        if rest not in clause or _MENTION.search(clause) or _OTHER.search(clause) or _CONDITION.match(clause):
            continue
        before, _, after = clause.rpartition(rest)
        if action and not before.endswith(action):
            # “写一份「标题」项目周报”：标题已被替换；修饰词不是任务，不能从引文里取动作。
            before = re.sub(r'(?:引用)?项目$|引用$', '', before)
            if not before.endswith(action):
                # 宾语前置：“周报先不写了”。仅提及对象不够证明正在做这件事。
                prefix, verb, _ = after.partition(action)
                if verb and _NEGATIVE.search(prefix):
                    return 'scope_excluded'
                continue
        prefix = before.removesuffix(action)
        if _PAST.search(prefix):
            continue
        # 否定要紧靠这个动作；“不用表格写周报”否定的是表格。
        return 'scope_excluded' if _NEGATIVE.search(prefix) else ''
    return 'scope_unknown'


def defer_reason(content: str, evidence: str, request: str) -> str:
    """返回暂不适用的原因。空串只表示通过范围检查，仍由原有规则判定用途。"""
    if _TEMPORARY.search(content) or _TEMPORARY.search(evidence):
        return 'scope_temporary'
    conditions = targets(content) | targets(evidence)
    if not conditions:
        return ''
    if len(conditions) != 1:  # 摘要和原话给出不同范围时，不任取一个，也不推断两者等价。
        return 'scope_unknown'
    return _state(conditions.pop(), request)

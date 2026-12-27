"""一次召回的只读决策。仅消费本轮原话、已获准的候选和已有索引；不写记忆、不授权。

来源决定能不能作要求，情境决定这次是否适用。模型估计的字数不等于用户给出的硬上限。
没有可靠结构时宁可留作背景，不猜测适用主体、任务范围或是否已经完成。
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
import math
import re

from .dialog_focus import Focus
from .memory import ACTIVE, Memory, plan_date_passed, version_time
from .memory_tools import evidence_issue, is_joke
from .turn_scope import SCOPE_NOTES, defer_reason, targets
from .turn_semantics import Reader, Reading


@dataclass(frozen=True)
class Decision:
    memory_id: str
    use: str
    reason: str

    def note(self) -> str:
        # 标注紧贴原文；会话复用按整行比对，角色改变即失效。
        if self.reason in SCOPE_NOTES:
            return SCOPE_NOTES[self.reason]
        if self.reason == 'semantic_depth':
            return '（本轮可能更想弄清过程，暂不按以往的简短偏好限制篇幅；其他要求保留）'
        if self.reason == 'semantic_layout':
            return '（本轮可能希望换一种排版，仅暂缓原来的表格偏好）'
        if self.use == 'exception' and self.reason != 'format_override':
            return '（仅本轮：长短按当前请求，原有字数或简短偏好不生效；其他适用要求保留）'
        if self.use == 'verify':
            return '（适用范围或要求不明确，不作硬限制；必要时核实）'
        return {
            'proposal': '（远黛的建议，不代表对方已经决定）',
            'other_person': '（说的是别人，不是他本人的偏好或指令）',
            'unverified': '（可能是转述、假设或撤回，不当作本人要求）',
            'past_plan': '（计划中的日期已过，结果未知，不当作待办）',
            'plan': '（计划，不是完成证据或执行授权）',
            'event': '（以往的经历，不是这次的新要求）',
            'format_override': '（这次按当前明确的格式要求，其他适用要求保留）',
            'other_source': '（非本人陈述，仅作参考）',
            'soft_length': '（长短按原意参考，不另加字数限制）',
            'fallback': '（本轮未能核实适用性，只作背景，不据此行动）',
        }.get(self.reason, '')


# 历史账本不含正文。旧版允许没有 reason；不透传任意字符串或嵌套字段。
_REFERENCE_FIELDS = ('id', 'source', 'use', 'reason', 'version', 'state')
_REASONS = {
    'indexed', 'default', 'stated', 'inactive', 'event', 'plan', 'past_plan', 'proposal', 'other_person',
    'unverified', 'inferred', 'other_source', 'fallback', 'lesson', 'episode', 'self', 'knowledge',
    'soft_length', 'format_override', 'current', 'exception', 'uncertain', 'conflict',
    'semantic_depth', 'semantic_layout', *SCOPE_NOTES,
}


def valid_version(value) -> bool:
    return type(value) in (float, int) and 0 <= value < math.inf


def recorded_references(cap: dict) -> list[dict] | None:
    """无可靠记录返回 None，明确未入选返回 []。体检和详情共用同一份判据。"""
    refs = cap.get('references')
    outcome = cap.get('outcome')
    if not isinstance(refs, list) or outcome not in ('used', 'skipped'):
        return None
    result, seen = [], set()
    for ref in refs:
        if not isinstance(ref, dict):
            return None
        mid, source, use = ref.get('id'), ref.get('source'), ref.get('use')
        state, reason = ref.get('state'), ref.get('reason')
        if (not isinstance(mid, str) or not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,128}', mid) or mid in seen
                or source not in ('user_stated', 'agent_inferred', 'system', 'unknown')
                or use not in ('requirement', 'preference', 'reference', 'history', 'background', 'verify', 'exception')
                or state not in ('active', 'denied', 'corrected') or not valid_version(ref.get('version'))
                or ('reason' in ref and (not isinstance(reason, str) or reason not in _REASONS))):
            return None
        if (state != 'active' and use != 'history' or reason in SCOPE_NOTES and use != 'verify'
                or use in ('requirement', 'preference') and source != 'user_stated'):
            return None
        result.append({k: ref[k] for k in _REFERENCE_FIELDS if k in ref})
        seen.add(mid)
    # 纯否定/更正的历史条目也会进入提示，但不计入 picked。
    if not result and outcome == 'used' or outcome == 'skipped' and any(r['state'] == 'active' for r in result):
        return None
    return result


def may_review(source: str, depth_pending: bool) -> bool:
    """排版得到解释，不代表篇幅也得到解释；只有确实交给分类器而未判明的篇幅待定。"""
    return source == 'current' or (source == 'default' and not depth_pending)


@dataclass(frozen=True)
class TurnMemory:
    decisions: tuple[Decision, ...] = ()
    limit: int = 0
    limit_source: str = 'none'
    failure: str = ''
    semantic: str = 'disabled'
    hints: tuple[str, ...] = ()
    depth_pending: bool = False
    focus: Focus = Focus()
    related_facts: tuple[str, ...] = ()  # 仅指向已入选的记录，不复制正文

    def with_context(self, lessons, episodes, mine, known, denied) -> TurnMemory:
        extra = [Decision(m.id, 'reference', 'lesson') for m in lessons]
        extra.extend(Decision(m.id, 'history', 'episode') for m in episodes)
        extra.extend(Decision(m.id, 'background', 'self') for m in mine)
        extra.extend(Decision(m.id, 'reference', 'knowledge') for m in known)
        extra.extend(Decision(m.id, 'history', 'inactive') for m in denied)
        return replace(self, decisions=self.decisions + tuple(extra))

    def amended(self) -> TurnMemory:
        return replace(self, limit=0, limit_source='amended', focus=Focus('amended'), related_facts=())

    @property
    def reviewable(self) -> bool:
        return may_review(self.limit_source, self.depth_pending)

    def instruction(self) -> str:
        parts = []
        if note := self.focus.instruction():
            parts.append(note)
        if self.limit_source == 'default':
            parts.append(f'按以往默认，本轮回答上限为 {self.limit} 字。先理解这次真正需要的深度，'
                         '若他明确或含蓄地希望讲透，优先满足本轮意图；引用、举例不算改变要求。')
        elif self.limit:
            parts.append(f'本轮回答上限为 {self.limit} 字；后续补充如有变化，以新要求为准。')
        if self.limit_source == 'conflict':
            parts.append('长短要求有冲突，不能自行认定最短的上限；以本轮明确要求为准，必要时核实。')
        # 只渲染程序预写的短语；提议既不是用户原话，也不是来自记忆的新事实。
        labels = {'expand': '讲清过程和依据', 'table': '用表格对比', 'prose': '用连贯文字说明'}
        if self.hints:
            parts.append('仅本轮推测，可能希望' + '、'.join(labels[h] for h in self.hints) + '。以实际原话为准，不当作长期偏好。')
        return '\n'.join(parts)

    def references(self, memories: list[Memory], superseded: set[str]) -> list[dict]:
        """只存当次快照中的定位信息，不持久化原话、正文、标签或证据。"""
        by_id = {m.id: m for m in memories}
        refs = []
        for decision in self.decisions:
            m = by_id[decision.memory_id]
            state = 'active' if m.status == ACTIVE else ('corrected' if m.id in superseded else 'denied')
            source = m.source if m.source in ('user_stated', 'agent_inferred', 'system') else 'unknown'
            refs.append(dict(id=m.id, use=decision.use, reason=decision.reason, source=source,
                             version=version_time(m), state=state))
        return refs

    def audit(self) -> dict:
        # 进已有 cap.memory；不复制原话、正文或用户画像，入选不等于实际遵循。
        scoped = [d for d in self.decisions if d.reason in SCOPE_NOTES]
        return {'uses': dict(Counter(d.use for d in self.decisions)),
                'reasons': dict(Counter(d.reason for d in self.decisions)),
                # 只记范围的用途和原因计数；不写记忆 ID、条件或用户文本。
                'scope': {'use': dict(Counter(d.use for d in scoped)),
                          'reasons': dict(Counter(d.reason for d in scoped))},
                'limit_source': self.limit_source, 'limit': self.limit, 'failure': self.failure,
                'semantic': self.semantic, 'hints': list(self.hints), 'depth_pending': self.depth_pending,
                'reviewable': self.reviewable, 'focus': self.focus.audit(), 'linked_facts': len(self.related_facts)}


# 只对明确、独立的回答限制自动计分，不将“材料有 500 字”“标题 20 字以内”当成整轮上限。
_BOUND = re.compile(r'(?:不超过|最多|控制在|限|至多)\s*([1-9]\d{0,4})\s*字(?:以[内下]|之内)?|([1-9]\d{0,4})\s*字(?:以[内下]|之内)')
_PREFIX = re.compile(r'(?:他|我|用户)?(?:希望|要求|想让)?(?:你|远黛)?(?:默认|平时|通常|一般|以后|每次|这次|本次|本轮|请|的|都|用|在|要|\s)*'
                     r'(?:回答|回复|答复|答复内容|回答长度|回复长度|答案)?(?:请|都|要|用|在|\s)*')
_QUOTED = re.compile(r'```[\s\S]*?```|`[^`]*`|“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"|^\s*>.*$', re.M)
_DETAIL = re.compile(r'(?<!不)(?<!别)(?<!不要)(?<!不用)(?<!无需)(?<!不必)(?:详细(?:地)?(?:讲|说|写|回答|解释|展开|分析|介绍|说明|点|些|一点)|展开(?:讲|说|写|分析)|细说|深入分析|不限字数|不限制字数|不用简短|别太简短|越详细越好)')
_LENGTH = re.compile(r'简短|简洁|精简|长篇|长短|字数|太长|短一点|一两句话|\d+\s*字')
_OTHER = re.compile(r'^(?:他|我|用户)?的?(?:朋友|同事|客户|老板|[哥姐弟妹爸妈]{2}|家人|老师|室友|伴侣|妻子|丈夫|孩子|女儿|儿子)(?:的|喜欢|希望|想|要求|不|偏好|习惯|说|需要|爱)')
_ADVICE = re.compile(r'^(?:远黛|助手|AI)(?:曾经?|之前|当时)?(?:建议|推荐|提议|猜测|认为)')
# 条件、临时限定和当前请求的核实在 turn_scope.py；这里不解析新的约束。


def _limit(clause: str) -> int:
    found = _BOUND.search(clause)
    if not found or found.start() > 48 or not _PREFIX.fullmatch(clause[:found.start()].strip()):
        return 0
    if clause[found.end():].strip() not in ('', '回答', '回复', '答复'):
        return 0
    return int(found[1] or found[2])


@dataclass(frozen=True)
class TurnContext:
    """按维度覆盖。补充别的要求时，不抹掉兼容的偏好。"""
    length: str = 'none'
    maximum: int = 0
    table: bool | None = None
    scope_text: str = ''
    length_fixed: bool = False
    layout_fixed: bool = False


_TABLE_VERB = r'(?:使用|用|做成|写成|改成|整理成|以)'


def _table(text: str) -> bool | None:
    # 两种极性共用动词表，避免否定句只命中后半段的肯定表达。
    if re.search(r'(?:不要|不用|不喜欢|避免|别|禁止)' + _TABLE_VERB + r'?表格', text):
        return False
    if re.search(_TABLE_VERB + r'表格', text):
        return True
    return None


def _direct_sentences(text: str) -> list[str]:
    """保留直接陈述的句子；句尾玩笑只撤同句紧邻分句，单独玩笑只撤紧邻的上一句。"""
    direct: list[str] = []
    previous_direct = False
    for sentence in re.split(r'(?<=[。！？!?；;])|\n', _QUOTED.sub('引用', text)):
        if not sentence.strip():
            continue
        issue = evidence_issue([sentence], sentence)
        if issue == '玩笑或已撤回':
            if is_joke(sentence):
                # 单独一句玩笑撤回紧邻的上一句；中间隔着转述时不越过它。
                if previous_direct and direct:
                    direct.pop()
                previous_direct = False
                continue
            clauses = [part.strip() for part in re.split(r'[,，]', sentence) if part.strip()]
            if clauses and is_joke(clauses[-1]):
                kept = clauses[:-2] if len(clauses) > 1 else []
                joined = '，'.join(kept)
                if joined and not evidence_issue([joined], joined):
                    direct.append(joined)
                    previous_direct = True
                else:
                    previous_direct = False
                continue
        if issue:
            previous_direct = False
            continue
        direct.append(sentence)
        previous_direct = True
    return direct


def _request(text: str) -> TurnContext:
    """只看这句本人要求；不把上一句检索词、引文、转述或附件当新约束。"""
    direct = _direct_sentences(text)
    bounds, formats = set(), set()
    floor = 0
    override = uncertain = False
    for sentence in direct:
        for raw in re.split(r'[,，]', sentence.strip().rstrip('。！？!?；;')):
            clause = raw.strip()
            table = _table(clause)
            if table is not None:
                formats.add(table)
            n = _limit(clause)
            minimum = re.search(r'(?:至少|不少于|最少|不低于)(?:写|回答|回复)?\s*([1-9]\d{0,4})\s*字', clause)
            if n:
                bounds.add(n)
            elif minimum:
                floor = max(floor, int(minimum[1]))
            elif _DETAIL.search(clause):
                override = True
            elif re.search(r'\d+\s*字|详细|展开|字数', clause) and not re.search(r'(?:不要|不用|不必|无需|别)(?:详细|展开)', clause):
                uncertain = True
    maximum = next(iter(bounds), 0)
    if len(bounds) > 1 or (maximum and maximum < floor):
        mode, maximum = 'conflict', 0
    elif maximum:
        mode = 'current'
    else:
        mode = 'exception' if override or floor else 'uncertain' if uncertain else 'none'
    original = '\n'.join(direct)
    # 已有明确限制、互相矛盾的要求或否定，均不得交给另一模型改判。
    fixed = bool(_LENGTH.search(original) or re.search(r'详细|展开|简单|简要|概括|精炼|一句话|别啰嗦', original))
    return TurnContext(mode, maximum, next(iter(formats)) if len(formats) == 1 else None,
                       original, fixed or mode != 'none', bool(formats) or '表格' in original)


def _role(m: Memory, now: float) -> str:
    if m.status != ACTIVE:
        return 'inactive'
    if _ADVICE.match(m.content.strip()) or _ADVICE.match(m.evidence.strip()):
        return 'proposal'
    if m.source != 'user_stated':
        return 'inferred' if m.source == 'agent_inferred' else 'other_source'
    if m.evidence and evidence_issue([m.evidence], m.evidence):
        return 'unverified'
    if _OTHER.match(m.content) or _OTHER.match(m.evidence):
        return 'other_person'
    if m.kind == 'plan':
        return 'past_plan' if plan_date_passed(m, now) else 'plan'
    if m.kind == 'event':
        return 'event'
    return ''


def _rules(context: TurnContext, chosen: list[Memory], asks: set[str], limits: dict[str, int], now: float) -> TurnMemory:
    """先判主体和时效，再判情境、默认要求和本轮覆盖。冲突不能靠取最小值解决。"""
    request, explicit = context.length, context.maximum
    roles = {m.id: _role(m, now) for m in chosen}
    # 范围约束可能成为本轮要求或默认偏好的记录；纯资料不因叙述里的“今天”或“的时候”被改判为待核要求。
    candidate = {m.id for m in chosen if not roles[m.id] and (m.kind == 'preference' or m.id in asks)}
    scopes = {m.id: defer_reason(m.content, m.evidence, context.scope_text)
              for m in chosen if m.id in candidate}
    # 被范围暂缓的索引命中不算作本轮要求，也不能把其他通用偏好挤到背景里。
    direct = {m.id for m in chosen if not roles[m.id] and not scopes.get(m.id) and m.id in asks}
    decisions = []
    defaults = {}
    for m in chosen:
        reason = roles[m.id]
        if reason:
            use = 'history' if reason in ('inactive', 'past_plan', 'event') else 'reference'
        elif scopes.get(m.id):
            use, reason = 'verify', scopes[m.id]
        elif m.id not in direct and m.kind != 'preference':
            use, reason = 'background', 'stated'
        else:
            if m.id in direct:
                use, reason = 'requirement', 'indexed'
            elif direct:
                use, reason = 'background', 'stated'
            else:
                use, reason = 'preference', 'default'
            if context.table is not None and _table(m.content) == (not context.table):
                use, reason = 'exception', 'format_override'
            elif m.id in limits or _LENGTH.search(m.content):
                if request != 'none':
                    use = 'exception' if request in ('current', 'exception') else 'verify'
                    reason = request
                else:
                    # 空索引也能识别有原话的明确默认；估值、摘要与原话不符均不能判错。
                    n = _limit(m.evidence.strip(' 。！'))
                    if n and _limit(m.content.strip(' 。！')) == n and limits.get(m.id, n) == n:
                        defaults[m.id] = n
                    elif m.id in limits:
                        reason = 'soft_length'
        decisions.append(Decision(m.id, use, reason))
    if len(set(defaults.values())) > 1:
        decisions = [Decision(d.memory_id, 'verify', 'conflict') if d.memory_id in defaults else d for d in decisions]
        return TurnMemory(tuple(decisions), limit_source='conflict')
    if defaults:
        return TurnMemory(tuple(decisions), next(iter(defaults.values())), 'default')
    return TurnMemory(tuple(decisions), explicit, request)


# 这是旧记忆可暂缓的范围，不是对本次说法做关键词分类。只认整条都在描述输出风格的记录。
# 不能把“回复简短，不要公开住址”等复合记录整体挪出要求区。
_STYLE = re.compile(r'(?:他|我|用户)?(?:希望|喜欢|要求)?(?:远黛|你)?(?:平时|默认|通常|一般|每次|以后)?'
                    r'(?:回答|回复|说话|答复)?(?:尽量|要|请|都|用)?'
                    r'(?:(?P<brief>简短|简洁|精简|短一点|一两句话|不要太长)(?:点|些|一些|一点|就好|就行)?|'
                    r'(?P<layout>(?:不要|不用|不喜欢|避免|别|禁止)?(?:使用|用|做成|写成|改成|整理成|以)?表格))')


def _style(text: str) -> str:
    text = text.strip(' 。！')
    if _limit(text):
        return 'brief'
    match = _STYLE.fullmatch(text)
    if not match:
        return ''
    if match['brief']:
        return 'brief'
    table = _table(text)
    return '' if table is None else ('table' if table else 'prose')


def _eligible(context: TurnContext, base: TurnMemory, chosen: list[Memory]) -> tuple[set[str], dict[str, bool]]:
    """只允许对已有的、能独立辨认的回答风格默认项提议例外，不让模型选择任意记忆。"""
    depth, layout = set(), {}
    for d, m in zip(base.decisions, chosen):
        if d.use not in ('preference', 'requirement', 'background') or not m.evidence or m.source != 'user_stated':
            continue
        if m.kind != 'preference' and d.use != 'requirement':
            continue
        style = _style(m.content)
        if not style or style != _style(m.evidence) or re.search(r'这次|今天|本轮|本次', m.evidence):
            continue
        if style == 'brief' and not context.length_fixed and base.limit_source in ('default', 'none'):
            depth.add(m.id)
        if style in ('table', 'prose') and not context.layout_fixed:
            layout[m.id] = style == 'table'
    return depth, layout


def _apply(base: TurnMemory, reading: Reading, depth: set[str], layout: dict[str, bool]) -> TurnMemory:
    # 单向降级：语义提议只能暂停已选的同维度偏好，不能增加要求、创建上限或改变来源。
    expand = depth if reading.depth == 'expand' else set()
    change = {mid for mid, table in layout.items() if reading.layout in ('table', 'prose')
              and table != (reading.layout == 'table')}
    if not expand and not change:
        status = 'unchanged' if reading.status == 'proposed' else reading.status
        return replace(base, semantic=status)
    decisions = []
    for decision in base.decisions:
        mid = decision.memory_id
        if mid in expand or mid in change:
            reason = 'semantic_depth' if mid in expand else 'semantic_layout'
            decision = Decision(mid, 'exception', reason)
        decisions.append(decision)
    hints = tuple(v for v in ('expand' if expand else '', reading.layout if change else '') if v)
    return replace(base, decisions=tuple(decisions), limit=0 if expand else base.limit,
                   limit_source='exception' if expand else base.limit_source, semantic='applied', hints=hints)


_ABOUT = re.compile(r'什么意思|是什么|什么是|怎么写|怎么做|为什么|有哪些|要点|区别|含义|如何|怎么理解|注意什么|要注意什么')
_ASK = re.compile(r'帮我|给我|替我|麻烦|请(?:你)?(?:写|做|给|帮|拟|整理|列|总结|翻译|修改)')
# 只有没带新任务的续接才沿用旧话题；“继续写邀请函”不能借上一轮“写周报”的范围。
_CONTINUATION_TOKEN = (
    r'(?:好的?|嗯+|行|可以|那么|那|就|先|再|请|麻烦|你|继续|接着|然后|往下|下去|'
    r'展开|详细|具体|简单|通俗|简短|简洁|精简|多|讲讲|说说|写写|做做|写|做|给|讲|说|看|用|按|照|'
    r'表格|列表|分点|要点|文字|一点|一些|些|点|一下|吧|呢|啊|呀)'
)
_CONTINUATION = re.compile(rf'^{_CONTINUATION_TOKEN}+$')


def _pure_continuation(text: str) -> bool:
    compact = re.sub(r'[\s，,。！!？?；;：:]', '', text)
    return bool(compact) and bool(_CONTINUATION.fullmatch(compact))


def _local_scope(text: str) -> str:
    # 只保留能通过本人陈述核对的片段；引文、转述、假设、玩笑、询问含义不证明任务存在。
    return '\n'.join(part for part in _direct_sentences(text)
                     if not (re.search(r'[？?]', part) and _ABOUT.search(part) and not _ASK.search(part)))


def _continued_scope(text: str, focus: Focus) -> str:
    """同一窗口确认过的续接可沿用话题；本轮明确换事、否定或重说任务时不沿用。"""
    if not focus.topic or focus.mode not in ('selected', 'candidate', 'continued') or focus.recovered:
        return ''
    local = _local_scope(text)
    topic = _local_scope(focus.topic)
    # 本轮或旧话题本身已经带了条件，或本轮已经提出自己的任务时，不把旧话题拼进来充当范围。
    if not local or not topic or targets(local) or targets(topic) or not _pure_continuation(local):
        return ''
    return topic


def decide(text: str, chosen: list[Memory], asks: set[str], limits: dict[str, int], now: float, *,
           reader: Reader | None = None, stopped: Callable[[], bool] = lambda: False,
           focus: Focus = Focus()) -> TurnMemory:
    context = _request(text)
    continued = _continued_scope(text, focus)
    context = replace(context, scope_text=_local_scope(text) + ('\n' + continued if continued else ''))
    base = _rules(context, chosen, asks, limits, now)
    # 二次核对：检索命中不是选择证据。只标出有原话支持的同名事实，不修改 focus 或权限。
    name = focus.option.strip(' 。')
    related = ()
    if focus.mode in ('selected', 'candidate') and 2 <= len(name) <= 40:
        related = tuple(m.id for m, d in zip(chosen, base.decisions) if m.kind == 'fact' and d.reason == 'stated'
                        and name in m.content and name in m.evidence)[:3]
    base = replace(base, focus=focus.snapshot(), related_facts=related)
    if reader is None:
        return base
    depth, layout = _eligible(context, base, chosen)
    dimensions = tuple(d for d, candidates in (('depth', depth), ('layout', layout)) if candidates)
    if not dimensions:
        return replace(base, semantic='not_needed')
    try:
        reading = reader.read(text, dimensions, stopped)
        turn = _apply(base, reading, depth, layout)
    except Exception:
        # 分类器出错不能吞掉明确要求，更不能把异常文本当作提示或账本内容。
        turn = replace(base, semantic='error')
    return replace(turn, depth_pending=bool(depth) and 'expand' not in turn.hints)

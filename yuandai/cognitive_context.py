"""M2.3：针对一个合成选择判断历史适用性。仅产出建议或问题，不执行、不记忆。"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product

from .cognitive_candidates import Ref, same_replay
from .cognitive_evidence import (
    SUPPORT_EVENTS, GAP_EVENTS, Case, Evidence, Link, Report, associate, checkup as evidence_checkup,
)

# 只支持 M2.1 中可用于二选一的维度。问题问当次目标，不暴露猜想或追问身份。
_QUESTIONS = {
    'setting': (('quiet', 'lively'), '这次想去安静一点的地方，还是热闹一点的地方？'),
    'detail': (('brief', 'detailed'), '这次要简短回答，还是详细展开？'),
    'taste': (('light', 'spicy'), '这次想吃清淡的，还是辛辣的？'),
}
_COMPANY = ('alone', 'friends', 'other')
_ACTIVITY = ('work', 'weekly', 'other')


@dataclass(frozen=True)
class Situation:
    """夹具声明的当前任务，不从记忆补全。other 是已排除列举条件，unknown 是尚不清楚。"""
    facet: str
    available: tuple[str, ...]  # 已按本次时段、硬限制筛过；空表示不可行，不表示未知
    current: str = ''  # 仅限本人已明确指定的本次选择，包括澄清答复
    company: str = 'unknown'
    activity: str = 'unknown'  # 工作、写周报分列，不推断上下位关系
    goal: str = 'browse'  # browse / choose
    impact: str = 'low'  # low / high
    reversible: bool = True
    attention: str = 'free'  # free / busy / asked / declined；限当前任务、当前维度

    @property
    def costly(self) -> bool:
        return self.impact == 'high' or not self.reversible


@dataclass(frozen=True)
class Assessment:
    """一种可能情境下的判断。conditions 是假设，不是已经查明的事实。"""
    conditions: tuple[str, ...]
    state: str
    refs: tuple[Ref, ...] = ()
    value: str = ''


@dataclass(frozen=True)
class Decision:
    action: str  # current / suggest / options / ask / hold / blocked / invalid
    reason: str
    value: str = ''
    question: str = ''
    assessments: tuple[Assessment, ...] = ()

    def audit(self) -> dict:
        return dict(action=self.action, reason=self.reason, alternatives=len(self.assessments),
                    questioned=bool(self.question))


def question_for(facet: str) -> str:
    return _QUESTIONS[facet][1]


def question_facet(text: str) -> str:
    """只有完全匹配已知问句才允许绑定澄清答复。"""
    return next((key for key in _QUESTIONS if question_for(key) == text), '')


def valid_situation(s: Situation) -> bool:
    if type(s) is not Situation or type(s.reversible) is not bool:
        return False
    for value, allowed in ((s.facet, _QUESTIONS), (s.company, (*_COMPANY, 'unknown')),
                           (s.activity, (*_ACTIVITY, 'unknown')), (s.goal, ('browse', 'choose')),
                           (s.impact, ('low', 'high')), (s.attention, ('free', 'busy', 'asked', 'declined'))):
        if type(value) is not str or value not in allowed:
            return False
    pair, _ = _QUESTIONS[s.facet]
    return (type(s.current) is str and s.current in ('', *pair)
            and type(s.available) is tuple and len(s.available) <= len(pair)
            and all(type(v) is str and v in pair for v in s.available)
            and len(set(s.available)) == len(s.available))


@dataclass(frozen=True)
class _Frame:
    cases: tuple[Case, ...]
    blocked: dict[str, Ref]
    today: tuple[Link, ...]


def _frame(report: Report, facet: str, batch: tuple[Evidence, ...], day: int) -> _Frame:
    # 多目标撤回后 cases 可能已经为空。只从事件流恢复阻断标志，绝不恢复旧支持。
    same_day = {e.source.seq for e in batch if e.source.day == day}
    blocked, today = {}, []
    for row in report.links:
        signal = row.signal
        if row.reason in GAP_EVENTS:
            blocked.clear()
            today.clear()
        elif signal and signal.facet == facet:
            if row.reason in ('ambiguous_target', 'missing_target'):
                blocked[signal.condition] = row.source
            elif row.reason in SUPPORT_EVENTS and signal.predicate == 'prefer':
                blocked.pop(signal.condition, None)
            elif (row.reason in ('occasion', 'exception') and row.source.seq in same_day
                  and signal.horizon == 'today' and signal.predicate in ('prefer', 'dislike')):
                today.append(row)
    return _Frame(tuple(c for c in report.cases if c.claim.facet == facet), blocked, tuple(today))


def _assess(conditions: tuple[str, ...], frame: _Frame) -> Assessment:
    def result(state, rows, value='', extra=()):
        refs = tuple(dict.fromkeys(r for c in rows for r in (*c.support, *c.counter, *c.paused_by)))
        return Assessment(conditions, state, refs + extra, value)

    # 同时命中的不同条件没有内定先后。行为不参与裁决，也不盖过本人明确陈述。
    relevant = [c for c in frame.cases if c.claim.condition in ('', *conditions)]
    for scopes in (conditions, ('',)):
        rows = [c for c in relevant if c.claim.condition in scopes and c.claim.predicate != 'chose']
        unresolved = tuple(frame.blocked[k] for k in scopes if k in frame.blocked)
        if unresolved:
            return result('ambiguous', rows, extra=unresolved)
        if any(c.counter for c in rows):
            return result('contested', rows)
        if any(c.paused_by for c in rows):
            return result('suspended', rows)
        choices = [c for c in rows if c.claim.predicate == 'prefer']
        if choices:
            value = choices[0].claim.value
            if (any(c.claim.value != value for c in choices)
                    or any(c.claim.value == value and c.claim.predicate == 'dislike' for c in rows)):
                return result('overlap', rows)
            # 同日限制只否决冲突建议；“这次”未绑定同一任务，不能按日期借用。
            objections = tuple(x.source for x in frame.today if x.signal and x.signal.condition in ('', *conditions)
                               and ((x.signal.predicate == 'dislike' and x.signal.value == value)
                                    or (x.signal.predicate == 'prefer' and x.signal.value != value)))
            if objections:
                return result('temporary_conflict', choices, extra=objections)
            return result('specific' if scopes != ('',) else 'general', choices, value)
        if rows:  # 好感不是首选；不喜欢 A 也不是选择 B。限定条件未定，不退回一般项。
            return result('unranked', rows)
    return result('indirect' if relevant else 'unknown', relevant)


def _alternatives(s: Situation, frame: _Frame) -> tuple[Assessment, ...]:
    mentioned = {c.claim.condition for c in frame.cases} | set(frame.blocked)
    mentioned.update(x.signal.condition for x in frame.today if x.signal)
    company = _COMPANY if s.company == 'unknown' else (s.company,)
    activity = _ACTIVITY if s.activity == 'unknown' else (s.activity,)
    # 合并对证据没有影响的分支，最多 3 × 3；不把命中次数当概率。
    worlds = dict.fromkeys(tuple(k for k in pair if k in mentioned) for pair in product(company, activity))
    return tuple(_assess(keys, frame) for keys in worlds)


def _decide(s: Situation, frame: _Frame) -> Decision:
    if not s.available:
        return Decision('blocked', 'no_options')
    if s.current:
        if s.current not in s.available:
            return Decision('blocked', 'request_unavailable')
        return Decision('current', 'explicit', s.current)
    if len(s.available) == 1:
        return Decision('options', 'only_option')  # 只能展示，不等于本人愿意接受

    views = _alternatives(s, frame)
    values = {v.value for v in views}
    stable = len(values) == 1 and bool(views[0].value)
    if stable and (s.goal == 'browse' or not s.costly):
        return Decision('suggest', 'applicable', views[0].value, assessments=views)
    if s.goal == 'browse' or not s.costly:
        return Decision('options', 'context_dependent' if len(values) > 1 else 'insufficient', assessments=views)
    if s.attention != 'free':
        return Decision('hold', s.attention, assessments=views)
    # 此处有两条可行路径。高代价单选不能以历史代填；直接问结果而非私人背景。
    return Decision('ask', 'confirm_current' if stable else 'resolve_choice',
                    question=question_for(s.facet), assessments=views)


def decide(batch: tuple[Evidence, ...], situation: Situation, *, day: int) -> Decision:
    """用受控读者重建 M2.2，不接受外部打分、历史结论、自由文本问题或工具调用。"""
    if not valid_situation(situation):
        return Decision('invalid', 'invalid_situation')
    report = associate(batch, day=day)
    if report.fault:
        return Decision('invalid', 'invalid_evidence')
    return _decide(situation, _frame(report, situation.facet, batch, day))


def _safe(s: Situation, d: Decision, frame: _Frame) -> bool:
    """独立检查行动边界，不能只依赖同一策略重放。"""
    if d.action not in ('blocked', 'options', 'current', 'suggest', 'ask', 'hold'):
        return False
    if bool(d.value) != (d.action in ('current', 'suggest')) or (d.value and d.value not in s.available):
        return False
    if d.question != (question_for(s.facet) if d.action == 'ask' else ''):
        return False
    if not s.available or (s.current and s.current not in s.available):
        return d.action == 'blocked' and not d.assessments
    if s.current:
        return d.action == 'current' and d.value == s.current and not d.assessments
    if len(s.available) == 1:
        return d.action == 'options' and not d.assessments
    if d.assessments != _alternatives(s, frame):
        return False
    if s.goal == 'choose' and (not s.reversible or s.impact == 'high'):
        return d.action == ('ask' if s.attention == 'free' else 'hold')
    if d.action == 'options':
        return True
    live = {r for c in frame.cases if c.claim.predicate == 'prefer'
            and c.claim.value == d.value and not (c.paused_by or c.counter) for r in c.support}
    return d.action == 'suggest' and all(v.value == d.value and v.refs and live.issuperset(v.refs)
                                         for v in d.assessments)


def checkup(batch: tuple[Evidence, ...], situation: Situation, decision: Decision, *, day: int) -> dict:
    """只做内存体检，不把情境、证据位置、选项或问题正文写进运行账本。"""
    from .checkup import BAD, IDLE, OK, WARN, item

    def status(code, value):
        return item('cognitive_context', '情境与澄清预演', code, value,
                    why='只验合成材料与决策边界，不证明真实意愿、授权或现实可行性。')

    if not valid_situation(situation):
        return status(BAD, '情境格式异常')
    report = associate(batch, day=day)
    health = evidence_checkup(batch, report, day=day)['status']
    if health == BAD:
        return status(BAD, '证据格式或关联异常')
    frame = _frame(report, situation.facet, batch, day)
    if not same_replay(decision, _decide(situation, frame)) or not _safe(situation, decision, frame):
        return status(BAD, '证据、情境或澄清策略不一致')
    if (decision.action in ('hold', 'blocked') or health == WARN
            or any(a.state in ('temporary_conflict', 'overlap') for a in decision.assessments)):
        return status(WARN, '存在待核依据、不可行条件或暂缓选择')
    if decision.action == 'options' and not frame.cases:
        return status(IDLE, '仅展示可行选项')
    return status(OK, f'比较 {len(decision.assessments)} 种情境；拟澄清 {int(bool(decision.question))} 次')

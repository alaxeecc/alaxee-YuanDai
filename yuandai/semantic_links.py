"""0021：只在完整合成前缀内，把核过的提议投影给 0019；不输出替代原文。"""
from dataclasses import dataclass, replace
import re

from . import cognitive_lifecycle as life
from .candidate_reading import _CONDITIONS, _VALUES, local_reader
from .cognitive_candidates import MAX_SOURCES, MAX_TEXT, Ref, same_replay
from .cognitive_context import Situation, valid_situation
from .cognitive_evidence import (
    GAP_EVENTS, SUPPORT_EVENTS, Evidence, _build, _echo_key, _echoes, _validate,
)
from .semantic_reading import Proposal, Reading, _parse, valid_proposal, verify


@dataclass(frozen=True)
class Review:
    source: Ref
    reason: str
    intent: str = ''
    targets: tuple[Ref, ...] = ()


@dataclass(frozen=True)
class Result:
    replay: life.Preview
    reviews: tuple[Review, ...] = ()


_WORDS = {v: word for word, (_, v) in _VALUES.items()}
_FACETS = {v: facet for facet, v in _VALUES.values()}
_SCOPES = {v: word for word, v in _CONDITIONS.items()}
_VERBS = {'withdraw': '收回偏好', 'pause': '暂不确定是否偏好', 'reaffirm': '偏好', 'current': '这次偏好'}
_KINDS = {'withdraw': ('withdrawn',), 'pause': ('paused',), 'reaffirm': ('restored',),
          'current': ('occasion', 'exception')}


def _target(reading: Reading, history, episode):
    """先按历史命题消歧，最后才问这一项当前是否有资格被处置。"""
    if any(e.kind == 'unread' for e in history.events):
        return None, 'gap'
    if any(e.link.episode == episode for e in history.events):
        return None, 'old_episode'
    if reading.intent == 'current' and not reading.still_unsure:
        return ('', reading.value, ()), ''
    claims = {}
    for event in history.events:
        row = event.link
        if row.reason == 'uncertain':  # 旧读者没有保留猜测的具体内容，不能证明与前件无关。
            return None, 'uncertain_history'
        s = row.signal
        if not s or s.predicate not in ('prefer', 'like', 'dislike', 'pause', 'withdraw'):
            continue
        if reading.still_unsure:
            # 「往后喜欢哪种还没想好」覆盖整个维度，当次所选不能替它限定值。
            if s.facet != _FACETS[reading.value]:
                continue
        elif reading.value and reading.value != s.value:
            continue
        if reading.condition and reading.condition != s.condition:
            continue
        # 与回声共用命题和时间分组。临时、趋势和未来表态不能在消歧前隐去。
        k, horizon = _echo_key(s)
        if s.predicate in ('pause', 'withdraw'):
            k = replace(k, predicate='prefer')
        rows = claims.setdefault((k, horizon), [])
        if row.reason in SUPPORT_EVENTS:
            rows.append(row.source)
    if len(claims) != 1:
        return None, 'ambiguous' if claims else 'no_target'
    (key, horizon), supports = next(iter(claims.items()))
    if horizon or (reading.intent == 'reaffirm' and reading.condition != key.condition):
        return None, 'scope_mismatch'
    if key.predicate != 'prefer' or not supports:
        return None, 'no_preference'
    case = next((c for c in history.cases if c.claim == key), None)
    if reading.intent == 'current':
        if not case or not case.paused_by or key.condition:
            return None, 'unverified_uncertainty'
        return ('', reading.value, ()), ''
    if reading.intent == 'reaffirm':
        if case:
            targets = case.paused_by
        else:
            closed = [e for e in history.events if e.link.reason in life.CLOSING_EVENTS
                      and supports[-1] in e.targets]
            targets = (closed[-1].link.source,) if closed and closed[-1].kind == 'withdrawn' else ()
        if not targets:
            return None, 'not_pending'
    else:
        if not case:
            return None, 'inactive'
        targets = case.support
        if reading.count and (len(targets) != reading.count or targets != tuple(supports)):
            return None, 'count_mismatch'
    return (key.condition, key.value, targets), ''


def _project(e, reading, prior, situation, day):
    ref = Ref(e.source.seq, e.source.version, 0)
    if prior and (prior[-1].derived_from or not prior[-1].source.direct):
        return e, Review(ref, 'prompt')
    history = life.preview(tuple(prior), situation, day=day)
    target, why = _target(reading, history, e.episode)
    if why:
        return e, Review(ref, why)
    condition, value, targets = target
    intent = reading.intent
    suffix = '的说法' if intent == 'withdraw' else ''
    text = '我' + _SCOPES[condition] + _VERBS[intent] + _WORDS[value] + suffix + '。'
    candidate = replace(e, source=replace(e.source, text=text))
    trial = life.preview((*prior, candidate), situation, day=day)
    event = trial.events[-1]
    # 当次对照的参照项不是处置目标；不授予任务权限，也不改支持。
    if (event.kind not in _KINDS[intent] or event.prompts or event.link.source != replace(ref, clause=1)
            or (trial.cases != history.cases if intent == 'current' else event.targets != targets)):
        return e, Review(ref, 'conflict')
    return candidate, Review(event.link.source, 'verified', intent, targets)


def _prompt(e):
    # 派生行也会诱发回声。只作本地引导匹配，保留角色和父引用，不能成为支持。
    s = e.source
    if (s.direct and not e.derived_from) or len(s.text) > MAX_TEXT:
        return e
    if m := re.fullmatch(r'你是不是([^。；？]+)？', s.text):
        text = '我' + m[1] + '。'
        if _echoes(text) or life._pause(text):
            return replace(e, source=replace(s, text=text))
    if parsed := _parse(s.text, 'reaffirm'):
        reading, _ = parsed
        text = '我' + _SCOPES[reading.condition] + '偏好' + _WORDS[reading.value] + '。'
        return replace(e, source=replace(s, text=text))
    return e


def _replay(batch, situation, proposals, day):
    def fail(why):
        return (), Result(life.Preview(fault=why))

    entries, fault = _validate(batch, day)
    if fault or not valid_situation(situation):
        return fail(fault or 'invalid_situation')
    if type(proposals) is not tuple or len(proposals) > MAX_SOURCES or not all(map(valid_proposal, proposals)):
        return fail('invalid_proposal')
    by_text = {p.quote: p for p in proposals}
    if len(by_text) != len(proposals):
        return fail('duplicate_proposal')
    # 用未投影全文的原预筛（包括下一句玩笑撤回）做入口，不因替换邻句而放宽。
    raw = _build(batch, day, local_reader, {}, lifecycle=life._Lifecycle())
    eligible = {row.source.seq for row in raw.links if row.reason == 'abstained'}
    projected, reviews = [], []
    for e in entries:
        s = e.source
        if s.seq not in eligible:
            projected.append(_prompt(e))
            continue
        ref = Ref(s.seq, s.version, 0)
        if any(c in s.text.removesuffix('。') for c in '。；'):
            reading, why = None, 'multiple'
        elif s.text not in by_text:
            reading, why = None, 'missing'
        else:
            reading, why = verify(s.text, by_text[s.text])
        if not reading:
            review = Review(ref, why)
        else:
            e, review = _project(e, reading, projected, situation, day)
        reviews.append(review)
        projected.append(e)
    packet = tuple(projected[e.source.seq-1] for e in batch)
    replay = life.preview(packet, situation, day=day)
    events = {x.link.source: x for x in replay.events}
    for review in reviews:
        event = events.get(review.source)
        if not event or (not review.intent and event.kind != 'unread') or (review.intent and (
                event.kind not in _KINDS[review.intent] or event.prompts
                or review.intent != 'current' and event.targets != review.targets)):
            return fail('projection_drift')
    if any(row.reason in GAP_EVENTS and row.source.seq not in eligible and (
            row.source not in events or events[row.source].link.reason != row.reason) for row in raw.links):
        return fail('filter_drift')
    return packet, Result(replay, tuple(reviews))


def preview(batch: tuple[Evidence, ...], situation: Situation, proposals: tuple[Proposal, ...], *, day: int) -> Result:
    return _replay(batch, situation, proposals, day)[1]


def checkup(batch, situation, proposals, result, *, day):
    from .checkup import BAD, WARN, item

    packet, expected = _replay(batch, situation, proposals, day)
    if expected.replay.fault or not same_replay(result, expected):
        code, detail = BAD, '来源、提议或投影不一致'
    else:
        status = life.checkup(packet, situation, result.replay, day=day)
        refused = sum(not x.intent for x in result.reviews)
        code = status['status']
        if refused and code != BAD:
            code = WARN
        detail = f'核对 {len(result.reviews)} 条，退回 {refused} 条' if code != BAD else '事件或依据不一致'
    return item('cognitive_semantic', '语义关联预演', code, detail, why='只核对本批合成提议，不认证现实意愿。')

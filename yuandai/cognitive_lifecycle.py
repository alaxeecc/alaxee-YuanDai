"""0019：从本批证据重建变化及本次许可。无存储、模型或真实记忆入口。"""
from __future__ import annotations

from dataclasses import dataclass, replace

from .candidate_reading import Signal, ground, local_reader
from .cognitive_candidates import MAX_TEXT, Ref, same_replay
from .cognitive_context import Decision, Situation, _decide, _frame, _safe, valid_situation
from .cognitive_evidence import (
    CLOSING_EVENTS, GAP_EVENTS, SUPPORT_EVENTS, Case, Claim, Evidence, Link,
    _Ledger, _build, _consistent, _echo_key, _echoes,
)


def _pause(text: str) -> Signal | None:
    # 非原话也会在本地检查可能的引导，不把超长材料交给读者。
    if len(text) > MAX_TEXT:
        return None
    before, sep, after = text.removesuffix('。').partition('暂不确定是否偏好')
    if not sep:
        return None
    clause = before + '偏好' + after
    parts = local_reader(clause)
    if not parts or before != '我' + parts.condition or after != parts.value:
        return None
    signal, _ = ground(clause, parts)
    return replace(signal, predicate='pause') if signal else None


@dataclass(frozen=True)
class Event:
    link: Link
    kind: str
    targets: tuple[Ref, ...] = ()  # 暂停指向支持，恢复指向暂停或关闭事件
    prompts: tuple[Ref, ...] = ()  # 引起可能回声的非本人原话（整行）


@dataclass(frozen=True)
class Preview:
    events: tuple[Event, ...] = ()
    cases: tuple[Case, ...] = ()
    decision: Decision = Decision('invalid', 'invalid_evidence')
    fault: str = ''


def _prompts(batch, links):
    """从当前原话向前查连续引导；同经历再述沿用原依赖。"""
    material = {e.source.seq: e for e in batch}
    remembered, result = {}, {}
    for row in links:
        if not row.reason.startswith('possible_echo'):
            continue
        key = _echo_key(row.signal)
        identity = row.episode, key
        refs = []
        for n in range(row.source.seq - 1, 0, -1):
            e = material[n]
            if e.source.direct and not e.derived_from:
                break
            if (row.signal.predicate == 'pause' and _pause(e.source.text) == row.signal
                    or key in _echoes(e.source.text)):
                refs.append(Ref(n, e.source.version, 0))
        if refs:
            remembered[identity] = tuple(reversed(refs))
        result[row.source] = remembered.get(identity, ())
    return result


class _Lifecycle(_Ledger):
    """0014 的同一份账：先审恢复资格，再允许入账、核销或对照当次愿望。"""
    pause = staticmethod(_pause)

    def __init__(self):
        super().__init__()
        self.first: dict[int | None, int] = {}
        self.closed: dict[Claim, Ref] = {}
        self.blocked: dict[tuple[str, str], Ref] = {}
        self.barrier: dict[tuple[str, str], Ref] = {}
        self.events: dict[Ref, Event] = {}

    def _block(self, scope, ref):
        if scope not in self.blocked or self.blocked[scope].seq <= ref.seq:
            self.blocked[scope] = ref
        self.ambiguous.add(scope)

    def gap(self):
        for k, pauses in self.pauses.items():
            self._block((k.facet, k.condition), pauses[-1])
        super().gap()
        self.closed.clear()  # 阻断仍在，但不能越过未读懂的原话断言恢复了哪一项。
        self.ambiguous.update(self.blocked)

    def _suspend(self, ref, episode, s, *, echo):
        key = Claim.of(s)
        scope = key.facet, key.condition
        prior = self.seen.setdefault((episode, key), ref)
        if prior != ref and not echo:
            return Link(ref, episode, 'same_episode', s, (prior,))
        target = replace(key, predicate='prefer')
        self.barrier[scope] = ref
        if target not in self.active:
            self._block(scope, ref)
            return Link(ref, episode, 'possible_echo' if echo else 'missing_target', s)
        self.pauses.setdefault(target, []).append(ref)
        return Link(ref, episode, 'possible_echo_conflict' if echo else 'pause_request', s,
                    self.refs([target]))

    def echo(self, ref, episode, s):
        if s.predicate == 'pause':
            self.echoes.add((episode, _echo_key(s)))
            return self._suspend(ref, episode, s, echo=True)
        row = super().echo(ref, episode, s)
        if row.targets:
            self.barrier[s.facet, s.condition] = ref
        return row

    def accept(self, ref, episode, s):
        if s.predicate == 'pause':
            return self._suspend(ref, episode, s, echo=False)
        key = Claim.of(s)
        scope = key.facet, key.condition
        barrier = self.barrier.get(scope)
        # 经历组不是时间戳。只有在阻断之后首次出现的经历才有资格重新作证。
        if (barrier and self.first[episode] <= barrier.seq and (episode, key) not in self.seen
                and s.predicate in ('prefer', 'like', 'dislike')
                and s.horizon in ('usual', 'unspecified', 'since')):
            self.seen[episode, key] = ref
            return Link(ref, episode, 'dependent', s, (barrier,))

        prior = self.refs([key]) if key in self.active else ()
        pending = tuple(self.pauses.get(key, ()))
        if key in self.closed:
            pending += (self.closed[key],)
        before = tuple(self.active)
        row = super().accept(ref, episode, s)
        if row.reason in CLOSING_EVENTS:
            for old in before:
                if old not in self.active:
                    self.closed[old] = ref
            self.barrier[scope] = ref
        if row.reason in ('withdrawn', 'missing_target', 'ambiguous_target'):
            self.barrier[scope] = ref
            self._block(scope, ref)
        if row.reason not in SUPPORT_EVENTS or key.predicate != 'prefer':
            return row
        self.blocked.pop(scope, None)
        self.pauses.pop(key, None)
        self.closed.pop(key, None)
        if row.reason in ('change', 'correction'):
            event = Event(row, 'changed', row.targets)
        elif row.targets:
            event = Event(row, 'contested', row.targets)
        elif pending:
            event = Event(row, 'restored', pending)
        else:
            event = Event(row, 'corroborated' if prior else 'formed', prior)
        self.events[ref] = event
        return row

    def event(self, row):
        if row.source in self.events:
            return self.events[row.source]
        kind = 'unread' if row.reason in GAP_EVENTS else {
            'same_episode': 'repeated', 'pause_request': 'paused', 'possible_echo_conflict': 'paused',
        }.get(row.reason, row.reason)
        return Event(row, kind, row.targets)


def _replay(batch, situation, day):
    ledger = _Lifecycle()
    report = _build(batch, day, local_reader, {}, lifecycle=ledger)
    if report.fault:
        return report, None, Preview(fault=report.fault)
    prompts = _prompts(batch, report.links)
    events = tuple(replace(ledger.event(row), prompts=prompts.get(row.source, ())) for row in report.links)
    frame = _frame(report, situation.facet, batch, day)
    frame.blocked.update({condition: r for (facet, condition), r in ledger.blocked.items()
                          if facet == situation.facet})
    return report, frame, Preview(events, report.cases, _decide(situation, frame))


def preview(batch: tuple[Evidence, ...], situation: Situation, *, day: int) -> Preview:
    if not valid_situation(situation):
        return Preview(fault='invalid_situation')
    return _replay(batch, situation, day)[2]


def _dependencies(events):
    seen, whole, first, barriers = {}, set(), {}, {}
    for event in events:
        row = event.link
        start = first.setdefault(row.episode, row.source.seq)
        # 派生关系指向整行；原话事件按分句出现，不一定另有第 0 句。
        targets = whole if row.reason in ('derived', 'failed_source') else seen
        if (any(r not in targets for r in event.targets)
                or any(r not in seen or seen[r].kind not in ('derived', 'not_original', 'unread')
                       for r in event.prompts)
                or row.reason.startswith('possible_echo') and not event.prompts
                or event.kind == 'paused' and not event.targets
                or event.kind == 'restored' and (not event.targets or any(
                    (seen[r].kind != 'paused' and seen[r].link.reason not in CLOSING_EVENTS)
                    or start <= r.seq for r in event.targets))):
            return False
        if row.signal:
            scope = row.signal.facet, row.signal.condition
            barrier = barriers.get(scope)
            if row.reason == 'dependent' and (not barrier or event.targets != (barrier,) or start > barrier.seq):
                return False
            if (row.reason in SUPPORT_EVENTS and row.signal.predicate in ('prefer', 'like', 'dislike')
                    and barrier and start <= barrier.seq):
                return False
            if (event.kind in ('paused', 'missing_target') or row.reason in CLOSING_EVENTS
                    or row.reason == 'possible_echo' and row.signal.predicate == 'pause'):
                barriers[scope] = row.source
        seen[row.source] = event
        whole.add(replace(row.source, clause=0))
    return True


def checkup(batch, situation, result, *, day):
    """重放并独立检查原句、核销和引用；不把材料或属性写进体检。"""
    from .checkup import BAD, IDLE, OK, WARN, item

    def status(code, text):
        return item('cognitive_lifecycle', '认知生命周期预演', code, text,
                    why='仅核对合成材料，不证明现实中的独立性或意愿。')

    if not valid_situation(situation):
        return status(BAD, '情境格式异常')
    report, frame, expected = _replay(batch, situation, day)
    if report.fault or not _consistent(report, batch, on_abstain=_pause):
        return status(BAD, '来源或核销不一致')
    if not same_replay(result, expected) or not _safe(situation, result.decision, frame):
        return status(BAD, '处置或引用不一致')
    if not _dependencies(expected.events):
        return status(BAD, '事件依赖不一致')
    pending = sum(e.kind in ('unread', 'paused', 'dependent', 'possible_echo', 'missing_target',
                             'ambiguous_target', 'same_correction') for e in expected.events)
    warn = pending or frame.blocked or any(c.counter for c in report.cases) or result.decision.action in ('hold', 'blocked')
    return status(WARN if warn else OK if report.cases else IDLE,
                  f'事件 {len(expected.events)} 条，待核或退回 {pending} 条，重放 {report.replays} 次')

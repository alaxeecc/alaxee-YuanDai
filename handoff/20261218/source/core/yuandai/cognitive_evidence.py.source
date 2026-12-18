"""M2.2：只在一批有来源说明的合成经历内关联证据。不存储、不确认、不调用 PI。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .candidate_reading import Reader, Signal, ground, local_reader
from .cognitive_candidates import (
    MAX_CLAUSES, MAX_SOURCES, MAX_TEXT, Ref, Source, positive_id, read_evidence_source,
    replay_declines, same_replay, validate_sources,
)


@dataclass(frozen=True)
class Evidence:
    source: Source
    episode: int | None = None  # 合成材料声明的经历组；不是日期、聊天号或认证
    derived_from: Ref | None = None  # 只允许引用前面的整条材料（分句 0），不能指定裁决目标


@dataclass(frozen=True)
class Link:
    source: Ref
    episode: int | None
    reason: str
    signal: Signal | None = None
    targets: tuple[Ref, ...] = ()  # 当时的依据，不随最终状态改写


@dataclass(frozen=True)
class Claim:
    facet: str
    condition: str
    predicate: str
    value: str

    @classmethod
    def of(cls, s: Signal) -> Claim:
        return cls(s.facet, s.condition, s.predicate, s.value)


@dataclass(frozen=True)
class Case:
    claim: Claim
    support: tuple[Ref, ...]  # 每段经历一个代表，回到 Link 查时间、依据和原话位置
    counter: tuple[Ref, ...] = ()
    observations: tuple[Ref, ...] = ()  # 同范围同对象的行为，只作旁证，不参与支持或否决

    paused_by: tuple[Ref, ...] = ()  # 疑似复述不能撤销本人证据，也不能用来消解冲突

    @property
    def state(self) -> str:
        if self.claim.predicate == 'chose':
            return 'hypothesis'
        if self.counter:
            return 'contested'
        if self.paused_by:
            return 'suspended'
        return 'corroborated' if len(self.support) > 1 else 'single'


@dataclass(frozen=True)
class Report:
    links: tuple[Link, ...] = ()
    cases: tuple[Case, ...] = ()  # 最后一个连续片段内仍可比较的命题，包括冲突双方
    replays: int = 0
    fault: str = ''

    def audit(self) -> dict:
        return dict(fault=self.fault, replays=self.replays,
                    reasons=dict(Counter(x.reason for x in self.links)),
                    states=dict(Counter(c.state for c in self.cases)))


def _validate(batch, day):
    if type(batch) is not tuple or len(batch) > MAX_SOURCES or any(type(e) is not Evidence for e in batch):
        return [], 'invalid_batch'
    _, fault = validate_sources(tuple(e.source for e in batch), day)
    if fault:
        return [], fault
    seen = {}
    for e in batch:
        n, parent = e.source.seq, e.derived_from
        if e.episode is not None and not positive_id(e.episode):
            return [], 'invalid_episode'
        if parent is not None:
            if (type(parent) is not Ref or not positive_id(parent.seq) or not positive_id(parent.version)
                    or type(parent.clause) is not int or parent.clause != 0 or parent.seq >= n
                    or parent.seq not in seen or seen[parent.seq].source.version != parent.version):
                return [], 'invalid_parent'
        if seen.setdefault(n, e) != e:
            return [], 'lineage_collision'
    return list(seen.values()), ''


def _opposes(a: Claim, b: Claim) -> bool:
    if (a.facet, a.condition) != (b.facet, b.condition):
        return False
    if a.predicate == b.predicate == 'prefer':
        return a.value != b.value
    return a.value == b.value and {a.predicate, b.predicate} in ({'like', 'dislike'}, {'prefer', 'dislike'})


def _echo_key(s: Signal) -> tuple[Claim, str]:
    # 当次、趋势、未来的回声不能暂停日常偏好，反过来也不能掩盖日常陈述。
    horizon = '' if s.horizon in ('usual', 'unspecified', 'since') else s.horizon
    return Claim.of(s), horizon


def _echoes(text: str) -> set[tuple[Claim, str]]:
    """只识别有限语法内相邻的回声；不把助手、工具或转述交给外部读者。"""
    result = set()
    if len(text) <= MAX_TEXT:
        for clause in text.rstrip('。').replace('；', '。').split('。'):
            parts = local_reader(clause)
            if parts:
                signal, _ = ground(clause, parts)
                if signal:
                    result.add(_echo_key(signal))
    return result


SUPPORT_EVENTS = {'statement', 'behavior', 'change', 'correction'}
CLOSING_EVENTS = {'withdrawn', 'change', 'correction', 'ambiguous_target'}
GAP_EVENTS = {'unknown_episode', 'failed_source', 'abstained', 'reader_error', 'invalid_reading',
         'sensitive', 'indirect', 'size_or_format', 'unsupported', 'disabled'}


class _Ledger:
    def __init__(self):
        self.active: dict[Claim, list[Link]] = {}
        # 同一次经历的复述不能在撤回、替换或断链后把旧值重新带回来。
        self.seen: dict[tuple[int, Claim], Ref] = {}
        self.echoes: set[tuple[int, tuple[Claim, str]]] = set()
        self.habits: set[Ref] = set()  # “平时”可以补足同源陈述的范围，不增加第二份证据

        self.pauses: dict[Claim, list[Ref]] = {}
        self.ambiguous: set[tuple[str, str]] = set()

    def gap(self):
        self.active.clear()
        self.pauses.clear()
        self.ambiguous.clear()

    def usual(self, key: Claim) -> bool:
        return any(x.source in self.habits for x in self.active[key])

    def echo(self, ref: Ref, episode: int, s: Signal) -> Link:
        key, horizon = _echo_key(s)
        self.echoes.add((episode, (key, horizon)))
        if horizon:
            return Link(ref, episode, 'possible_echo', s)
        # 未能证明独立，既不能用它更正旧说法，也不能无视可能的本人否定。
        targets = [k for k in self.active if _opposes(key, k) or (
            s.predicate == 'withdraw' and (s.facet, s.condition, s.value) == (k.facet, k.condition, k.value)
            and k.predicate in ('prefer', 'like'))]
        refs = self.refs(targets)
        for k in targets:
            self.pauses.setdefault(k, []).append(ref)
        return Link(ref, episode, 'possible_echo_conflict' if refs else 'possible_echo', s, refs)

    def refs(self, keys) -> tuple[Ref, ...]:
        return tuple(row.source for k in keys for row in self.active[k])

    def occasion(self, s: Signal) -> tuple[Ref, ...]:
        for condition in dict.fromkeys((s.condition, '')):
            scope = [k for k in self.active if (k.facet, k.condition) == (s.facet, condition)]
            if (s.facet, condition) in self.ambiguous or any(k in self.pauses for k in scope):
                return ()  # 限定场景待核，不能绕回一般偏好
            choices = [k for k in scope if k.predicate == 'prefer'] or [
                k for k in scope if k.predicate == 'like' and self.usual(k)]
            if choices:
                if len(choices) != 1 or any(_opposes(choices[0], k) for k in scope):
                    return ()
                return self.refs(choices)
            if any(k.predicate == 'dislike' for k in scope):
                return ()  # 不能绕过限定条件中的否定，改用一般偏好
        return ()

    def accept(self, ref: Ref, episode: int, s: Signal) -> Link:
        def link(why, targets=()):
            return Link(ref, episode, why, s, targets)

        key = Claim.of(s)
        if s.predicate == 'feel' or s.horizon in ('future', 'recent', 'trend'):
            return link('state' if s.predicate == 'feel' else s.horizon)
        if s.predicate == 'wish' or (s.horizon in ('today', 'once') and s.predicate != 'chose'):
            refs = self.occasion(s) if s.predicate in ('prefer', 'wish') else ()
            differs = any(k.value != s.value and rows[0].source in refs for k, rows in self.active.items())
            return link('exception' if differs else 'occasion', refs)

        prior = self.seen.setdefault((episode, key), ref)
        if s.horizon == 'usual':
            self.habits.add(prior)
        if prior != ref:
            return link('same_episode', (prior,))
        scope = [k for k in self.active if (k.facet, k.condition) == (s.facet, s.condition)]
        rivals = [k for k in scope if _opposes(k, key)]
        why = 'behavior' if s.predicate == 'chose' else 'statement'
        if s.predicate == 'withdraw':
            targets = [k for k in scope if k.value == s.value and (k.predicate == 'prefer' or (
                k.predicate == 'like' and self.usual(k)))]
            why = 'withdrawn'
        elif s.repair or (s.horizon == 'since' and rivals):
            targets = rivals + ([key] if key in self.active else [])
            why = 'correction' if s.repair else 'change'
            if targets == [key]:
                return link('same_correction', self.refs(targets))
        else:
            targets = []

        refs = self.refs(targets)
        if why in CLOSING_EVENTS and not targets:
            # 和情境判断一致：找不到该条件的前件，不等于可以绕回一般偏好。
            self.ambiguous.add((s.facet, s.condition))
            return link('missing_target')
        for k in targets:
            del self.active[k]
            self.pauses.pop(k, None)
        if len(targets) > 1:
            self.ambiguous.add((s.facet, s.condition))
            return link('ambiguous_target', refs)
        if why in SUPPORT_EVENTS and s.predicate == 'prefer':
            self.ambiguous.discard((s.facet, s.condition))
        row = link(why, refs or self.refs(rivals))
        if why in SUPPORT_EVENTS:
            self.active.setdefault(key, []).append(row)
        return row

    def cases(self) -> tuple[Case, ...]:
        return tuple(Case(k, self.refs([k]), self.refs(o for o in self.active if _opposes(k, o)),
                          self.refs(o for o in self.active if o.predicate == 'chose'
                                    and k.predicate in ('prefer', 'like', 'dislike')
                                    and (o.facet, o.condition, o.value) == (k.facet, k.condition, k.value)),
                          tuple(self.pauses.get(k, ())))
                     for k in self.active)


def associate(batch: tuple[Evidence, ...], *, day: int, reader: Reader | None = local_reader) -> Report:
    """读者只见当前原话分句。所有 ID、派生关系与判定都由程序在本批内处理。"""
    return _build(batch, day, reader, {})


def _build(batch, day, reader, declines, *, lifecycle=None):
    entries, fault = _validate(batch, day)
    if fault:
        return Report(fault=fault)
    ledger = lifecycle if lifecycle is not None else _Ledger()
    links = []
    echoes = set()
    for i, e in enumerate(entries):
        s = e.source
        whole = Ref(s.seq, s.version, 0)
        if lifecycle is not None:
            lifecycle.first.setdefault(e.episode, s.seq)
        if e.derived_from or not s.direct:
            if s.role == 'user' and s.origin == 'failed':
                why = 'failed_source'
                ledger.gap()
            else:
                why = 'derived' if e.derived_from else 'not_original'
            links.append(Link(whole, e.episode, why, targets=(e.derived_from,) if e.derived_from else ()))
            echoes.update(_echoes(s.text))
            if lifecycle is not None and (pause := lifecycle.pause(s.text)):
                echoes.add(_echo_key(pause))
            continue
        if e.episode is None:
            why = 'unknown_episode'
        else:
            later = (x.source for x in entries[i+1:] if x.derived_from is None)
            signals, why = read_evidence_source(s, later, reader, declines)
            # 仅 0019 的内部预演可补认整行暂停。非原话、未知经历及预筛拒绝都不能进入。
            if why == 'abstained' and lifecycle is not None and (pause := lifecycle.pause(s.text)):
                signals, why = [(pause, '')], ''
        if why:
            links.append(Link(whole, e.episode, why))
            ledger.gap()
        else:
            for j, (signal, skipped) in enumerate(signals, 1):
                ref = Ref(s.seq, s.version, j)
                if not signal:
                    links.append(Link(ref, e.episode, skipped))
                elif _echo_key(signal) in echoes or (e.episode, _echo_key(signal)) in ledger.echoes:
                    links.append(ledger.echo(ref, e.episode, signal))
                else:
                    links.append(ledger.accept(ref, e.episode, signal))
        echoes.clear()
    return Report(tuple(links), ledger.cases(), len(batch) - len(entries))


def _consistent(report: Report, batch: tuple[Evidence, ...], *, on_abstain=None) -> bool:
    """独立沿引用核销，再从存活原话核对分组；不把确定性重放等同于证据正确。"""
    material = {e.source.seq: e for e in batch}
    live = {}
    pauses = {}
    sources = set()
    for x in report.links:
        e = material.get(x.source.seq)
        if (not e or x.episode != e.episode or x.source.version != e.source.version
                or x.source in sources or any(r not in sources for r in x.targets if r.clause)):
            return False
        if x.signal:
            clauses = e.source.text.removesuffix('。').replace('；', '。').split('。')
            if not e.source.direct or e.derived_from or not e.episode or not 1 <= x.source.clause <= len(clauses):
                return False
            text = clauses[x.source.clause - 1]
            if x.signal.predicate == 'pause':
                if not on_abstain or len(clauses) != 1 or on_abstain(e.source.text) != x.signal:
                    return False
            elif ground(text, local_reader(text))[0] != x.signal:
                return False
        sources.add(x.source)
        if x.reason in GAP_EVENTS:
            live.clear()
            pauses.clear()
        if x.reason in ('possible_echo_conflict', 'pause_request'):
            if not x.signal or not x.targets or any(r not in live for r in x.targets):
                return False
            for k in {live[r] for r in x.targets}:
                pauses.setdefault(k, []).append(x.source)
        if x.reason in CLOSING_EVENTS:
            if not x.signal or not x.targets:
                return False
            for r in x.targets:
                old = live.pop(r, None)
                if old is None or (old.facet, old.condition) != (x.signal.facet, x.signal.condition):
                    return False
                pauses.pop(old, None)
                if x.signal.predicate == 'withdraw' and old.value != x.signal.value:
                    return False
        if x.reason in SUPPORT_EVENTS:
            if not x.signal or x.signal.predicate not in ('prefer', 'like', 'dislike', 'owns', 'chose'):
                return False
            live[x.source] = Claim.of(x.signal)
            if on_abstain and x.signal.predicate == 'prefer':
                pauses.pop(live[x.source], None)
    episodes = {x.source: x.episode for x in report.links}
    if len(report.cases) != len(set(live.values())):
        return False
    for c in report.cases:
        if not c.support or len({episodes.get(r) for r in c.support}) != len(c.support):
            return False
        if c.support != tuple(r for r, k in live.items() if k == c.claim):
            return False
        opposite = {r for r, k in live.items() if _opposes(k, c.claim)}
        if set(c.counter) != opposite or len(c.counter) != len(opposite):
            return False
        k = c.claim
        behavior = Claim(k.facet, k.condition, 'chose', k.value)
        observed = tuple(r for r, b in live.items() if b == behavior) if k.predicate in ('prefer', 'like', 'dislike') else ()
        if c.observations != observed or c.paused_by != tuple(pauses.get(k, ())):
            return False
    return {c.claim for c in report.cases} == set(live.values())


def checkup(batch: tuple[Evidence, ...], report: Report, *, day: int) -> dict:
    """只返回本次内存体检。弃答不是证据；不输出原话、属性、位置或异常正文。"""
    from .checkup import BAD, IDLE, OK, WARN, item

    def status(code, value):
        return item('cognitive_evidence', '证据关联预演', code, value,
                    why='仅检查合成来源和关联一致性，不证明来源真实或偏好已获确认。')

    if (type(report) is not Report or type(report.links) is not tuple or len(report.links) > MAX_SOURCES * MAX_CLAUSES
            or any(type(x) is not Link or type(x.source) is not Ref or type(x.source.seq) is not int
                   or type(x.reason) is not str for x in report.links)):
        return status(BAD, '证据格式异常')
    disabled = any(x.reason == 'disabled' for x in report.links)
    declines = replay_declines(report.links)
    expected = _build(batch, day, None if disabled else local_reader, declines)
    if expected.fault or not same_replay(report, expected) or not _consistent(report, batch):
        return status(BAD, '来源、关联或核销不一致')
    disputes = sum(c.state == 'contested' for c in report.cases)
    pending = sum(x.reason in GAP_EVENTS - {'disabled'} or x.reason in (
        'ambiguous_target', 'same_correction', 'missing_target', 'possible_echo', 'possible_echo_conflict') for x in report.links)
    code = WARN if disputes or pending else IDLE if disabled or not report.cases else OK
    return status(code, f'在比较 {len(report.cases)} 项，其中冲突 {disputes} 项；待核或退回 {pending} 条，重放 {report.replays} 次')

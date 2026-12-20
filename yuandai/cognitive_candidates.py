"""M2.1：合成原话 → 本次可丢弃的认知候选和相对变化。无记忆服务、工具、文件或模型接线。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, fields, is_dataclass
import re

from .candidate_reading import Reader, Signal, ground, local_reader
from .memory import Memory, normalize
from .memory_core import is_profile
from .memory_tools import evidence_issue, looks_secret
from .tasks import redact

MAX_SOURCES = 128
MAX_TEXT = 240
MAX_CLAUSES = 4


@dataclass(frozen=True)
class Source:
    """单份合成材料中按发言顺序编号；day 是叙述日，不一定是事实起效日。"""
    seq: int
    day: int
    text: str = field(repr=False)
    version: int = 1
    role: str = 'user'
    origin: str = 'original'

    @property
    def direct(self) -> bool:
        return self.role == 'user' and self.origin == 'original'


@dataclass(frozen=True)
class Ref:
    seq: int
    version: int
    clause: int  # 1 起算；0 表示整条未产出命题


@dataclass(frozen=True)
class Finding:
    source: Ref
    observed: int
    relation: str
    reason: str
    signal: Signal | None = None
    against: tuple[Ref, ...] = ()

    @property
    def stated_start(self) -> int | None:
        """只返回明示的起点。纠错没有凭空推定的生效日，未来意向也不证明已经发生。"""
        if self.signal and self.signal.horizon in ('since', 'future'):
            return self.observed + int(self.signal.horizon == 'future')
        return None


@dataclass(frozen=True)
class Preview:
    findings: tuple[Finding, ...] = ()
    replays: int = 0
    fault: str = ''

    def audit(self) -> dict:
        # 不复制原话、个人属性值、源编号、模型响应和异常文本。只在内存中使用。
        return dict(fault=self.fault, replays=self.replays,
                    relations=dict(Counter(f.relation for f in self.findings)),
                    reasons=dict(Counter(f.reason for f in self.findings)))


def same_replay(actual, expected) -> bool:
    # 以可信重建值的结构为准，避免 True == 1、子类或自定义 __eq__ 混过核对。
    if type(actual) is not type(expected):
        return False
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(same_replay(a, b) for a, b in zip(actual, expected))
    if is_dataclass(expected):
        return all(same_replay(getattr(actual, f.name), getattr(expected, f.name)) for f in fields(expected))
    return actual == expected


def positive_id(n) -> bool:
    return type(n) is int and 0 < n < 2**31


def validate_sources(batch: tuple[Source, ...], day: int) -> tuple[list[Source], str]:
    """先核完整批，不能让后到的同号异文悄悄保留第一次解释。"""
    if type(batch) is not tuple or len(batch) > MAX_SOURCES or not positive_id(day):
        return [], 'invalid_batch'
    seen = {}
    last_day = last_seq = 0
    for s in batch:
        if (type(s) is not Source or not all(positive_id(x) for x in (s.seq, s.version, s.day))
                or type(s.text) is not str or type(s.role) is not str or type(s.origin) is not str
                or s.role not in ('user', 'assistant', 'tool', 'system')
                or s.origin not in ('original', 'summary', 'reported', 'external', 'failed')):
            return [], 'invalid_source'
        if s.seq in seen:
            if s != seen[s.seq]:
                return [], 'source_collision'
            continue
        if not last_day <= s.day <= day or s.seq != last_seq + 1:
            return [], 'unordered'
        last_day, last_seq = s.day, s.seq
        seen[s.seq] = s
    return list(seen.values()), ''


def read_source(s: Source, following: str, reader: Reader | None) -> tuple[list[tuple[Signal | None, str]], str]:
    """只读本人原话。following 只用于核查撤销玩笑，不交给读者。"""
    if not s.direct:
        return [], 'not_original'
    text = s.text
    if not 0 < len(text) <= MAX_TEXT or not text.isprintable():
        return [], 'size_or_format'
    if (looks_secret(text) or redact(text) != text or is_profile(Memory(content=text, kind='fact'))
            or re.search(r'[A-Za-z0-9_@/]', text)):
        return [], 'sensitive'
    # evidence_issue 会从后往前找匹配。下一条只能提供紧邻的玩笑撤回，不能以转述覆盖本条。
    messages = [text] if normalize(text) in normalize(following) else [text, following]
    if evidence_issue(messages, text) or any(c in text for c in '“”「」『』‘’"\'`<>：:?!？！'):
        return [], 'indirect'
    clauses = text.removesuffix('。').replace('；', '。').split('。')
    if not 1 <= len(clauses) <= MAX_CLAUSES or not all(clauses):
        return [], 'size_or_format'
    if reader is None:
        return [], 'disabled'
    signals = []
    for clause in clauses:
        try:
            parts = reader(clause)
            if parts is None:
                return [], 'abstained'
            signal, reason = ground(clause, parts)
        except Exception:
            return [], 'reader_error'
        if not signal and reason not in ('other_subject', 'uncertain'):
            return [], reason  # 有不明分句，不能只采纳前半句
        signals.append((signal, reason))  # 明确他人或猜测只跳过这一句，后面可能还有本人撤回
    return signals, ''


class _Comparison:
    """只在一次 preview 内比较同一主体的相同维度，不给个人事实打分或晋升。"""
    def __init__(self, day: int):
        self.day = day
        self.slots: dict[tuple[str, str, str], list[Finding]] = {}
        self.plans: dict[tuple[str, str, str], Finding] = {}
        self.ambiguous: set[tuple[str, str]] = set()

    def _occasion(self, claim: Signal) -> list[Finding]:
        # 仅对比当次选择时，明确的“平时喜欢”也可以是参照；多项并存时不强定唯一首选。
        disputed = set()
        for condition in dict.fromkeys((claim.condition, '')):
            if (claim.facet, condition) in self.ambiguous:
                return []
            usual = []
            for (facet, value, scope), rows in self.slots.items():
                if (facet, scope) != (claim.facet, condition) or not value or not rows:
                    continue
                if len(rows) > 1 or rows[0].signal.predicate == 'dislike':
                    disputed.add(value)
                elif rows[0].signal.predicate == 'like' and rows[0].signal.horizon == 'usual':
                    usual.extend(rows)
            choices = self.slots.get((claim.facet, '', condition)) or usual
            if choices:
                # 不推断“不喜欢安静”意味着“喜欢热闹”，也不继续按安静推断例外。
                return [] if any(f.signal.value in disputed for f in choices) else choices
        return []

    def _withdraw(self, claim: Signal) -> tuple[str, str, tuple[Ref, ...]]:
        # 同一范围内，可能收回明确首选或“平时喜欢”，不能跨条件撤回，也不能选其中一条猜。
        facet, value, scope = claim.facet, claim.value, claim.condition
        explicit = self.slots.get((facet, '', scope), [])
        likes = self.slots.get((facet, value, scope), [])
        matches = [(rows, f) for rows in (likes, explicit) for f in rows if f.signal.value == value
                   and (f.signal.predicate == 'prefer' or (f.signal.predicate == 'like' and f.signal.horizon == 'usual'))]
        if not matches:
            return 'unresolved', 'target_mismatch' if explicit or likes else 'missing_target', ()
        refs = tuple(sorted((f.source for _, f in matches), key=lambda r: (r.seq, r.clause)))
        for rows, f in matches:
            rows.remove(f)  # 仅停止后续比较，不更改已输出的证据；不复活更早的版本
        if len(matches) > 1:
            return 'unresolved', 'ambiguous_target', refs
        return 'withdrawal', 'explicit_withdrawal', refs

    def _opposite(self, claim: Signal) -> list[Finding]:
        # 首选是单值，反感按对象存；“首选 A”和“不喜欢 A”虽不在同一槽，仍需相互质疑。
        if claim.predicate not in ('prefer', 'dislike'):
            return []
        value = '' if claim.predicate == 'dislike' else claim.value
        rows = self.slots.get((claim.facet, value, claim.condition), [])
        return [f for f in rows if f.signal.value == claim.value and f.signal.predicate in ('prefer', 'dislike')]

    def compare(self, s: Source, index: int, claim: Signal) -> Finding:
        key = (*claim.slot, claim.condition)
        exact = self.slots.get(key, [])
        # 限定情境可以参照一般说法，绝不能修改它。不同条件不猜包含关系。
        general = self.slots.get((*claim.slot, ''), []) if claim.condition else []
        refs = tuple(f.source for f in exact)
        prior = exact[0].signal if len(exact) == 1 else None
        same = prior and (prior.predicate, prior.value) == (claim.predicate, claim.value)

        scope = claim.facet, claim.condition

        def result(relation, reason, against=refs):
            if reason in ('ambiguous_target', 'missing_target', 'target_mismatch'):
                self.ambiguous.add(scope)
            elif claim.predicate == 'prefer' and relation in ('new', 'conditional', 'change', 'correction', 'repeat', 'scope'):
                self.ambiguous.discard(scope)
            return Finding(Ref(s.seq, s.version, index), s.day, relation, reason, claim, against)

        if claim.predicate == 'chose':
            return result('hypothesis', 'behavior_only')
        if claim.predicate == 'feel':
            return result('state', 'emotion_only')
        if claim.horizon == 'future':
            plan = result('intention', 'not_yet' if self.day < s.day + 1 else 'not_confirmed')
            self.plans[key] = plan
            return plan
        if claim.horizon in ('recent', 'trend'):
            if claim.horizon == 'trend':
                context = exact or self._occasion(claim)
                return result('trend', 'recent_only', tuple(f.source for f in context))
            return result('state', 'recent_only')
        if claim.horizon in ('today', 'once') or claim.predicate == 'wish':
            if claim.predicate not in ('prefer', 'wish'):
                return result('occasion', 'occasion_only')
            choices = self._occasion(claim)
            differs = len(choices) == 1 and choices[0].signal.value != claim.value
            return result('exception' if differs else 'occasion', 'occasion_only', tuple(f.source for f in choices))

        # 重申当下的旧值不等于取消明天的意向。到期后的首次比较仍消耗它，
        # 撤回、纠错或提前改口也不允许以后再拿旧意向作证。
        plan = self.plans.get(key)
        if plan and (s.day >= plan.stated_start or not same or claim.repair):
            del self.plans[key]
        if claim.predicate == 'withdraw':
            return result(*self._withdraw(claim))
        opposite = self._opposite(claim)
        if opposite:
            other = opposite[0]
            if exact or len(opposite) != 1:
                # 多个说法都可能被否定。只暂停同范围、同值的参照，不把旧值当作仍然有效。
                for row in (*exact, *opposite):
                    if row.signal.value == claim.value:
                        self.slots[(*row.signal.slot, claim.condition)].remove(row)
                return result('unresolved', 'ambiguous_target', refs + tuple(f.source for f in opposite))
            if claim.repair or claim.horizon == 'since':
                # 只摘掉明确矛盾的原值，不反推另一种偏好。
                self.slots[(*other.signal.slot, claim.condition)].remove(other)
                finding = (result('correction', 'past_disputed', (other.source,)) if claim.repair
                           else result('change', 'explicit_start', (other.source,)))
            else:
                finding = result('conflict', 'incompatible', (other.source,))
            self.slots[key] = [finding]
            return finding
        if claim.repair:
            if not prior:
                return result('unresolved', 'ambiguous_target' if exact else 'missing_target')
            if same:
                return result('unresolved', 'same_correction')
            finding = result('correction', 'past_disputed')
        elif len(exact) > 1:
            return result('unresolved', 'ambiguous_target')
        elif not prior:
            if claim.condition:
                finding = result('conditional', 'narrow_scope', tuple(f.source for f in general))
            else:
                finding = result('new', 'first_in_scope')
        elif same and claim.horizon == 'usual' and prior.horizon != 'usual':
            finding = result('scope', 'explicit_habit')
        elif same:
            return result('repeat', 'same_claim')
        elif claim.horizon == 'since':
            finding = result('change', 'explicit_start')
        elif (plan and plan.stated_start == s.day and claim.horizon == 'unspecified'
              and (claim.predicate, claim.value) == (plan.signal.predicate, plan.signal.value)):
            # 原话分别保留：只有到了所说的那天又亲口说出新值，才提示可能发生变化。
            finding = result('change', 'intention_matched', refs + (plan.source,))
        else:
            # 没有明确变化或纠错线索，不能拿后说的覆盖先说的。
            conflict = result('conflict', 'incompatible')
            exact.append(conflict)
            return conflict
        self.slots[key] = [finding]
        return finding


_FAILURES = frozenset({'reader_error', 'invalid_reading'})


def replay_declines(rows) -> dict[int, str]:
    """候选与证据体检都只复现整条弃答或读取故障，不能借重放指定关系。"""
    return {r.source.seq: r.reason for r in rows if r.reason in _FAILURES or r.reason == 'abstained'}


def read_evidence_source(s: Source, later, reader: Reader | None, declines: dict[int, str]):
    """later 按原序提供后续非派生来源。只核对同日下一句本人原话，来源过滤先于重放。"""
    following = next((m.text for m in later if m.day == s.day and m.direct), '')
    signals, why = read_source(s, following if len(following) <= MAX_TEXT else '', reader)
    if s.seq in declines and why in ('', 'abstained', 'unsupported'):
        return [], declines[s.seq]
    return signals, why


def preview(batch: tuple[Source, ...], *, day: int, reader: Reader | None = local_reader) -> Preview:
    """显式传入一个完整、有序的合成片段；读者仅见当前分句，不接触历史和前一轮结果。"""
    return _rebuild(batch, day, reader, {})


def _rebuild(batch, day, reader, declines: dict[int, str]) -> Preview:
    sources, fault = validate_sources(batch, day)
    if fault:
        return Preview(fault=fault)
    comparisons = _Comparison(day)
    findings = []
    for i, s in enumerate(sources):
        signals, why = read_evidence_source(s, sources[i+1:], reader, declines)
        if why:
            relation = 'failed' if why in _FAILURES else 'skipped'
            findings.append(Finding(Ref(s.seq, s.version, 0), s.day, relation, why))
            # 未解释的本人消息可能含有否定或更正，不能跨越这一缺口认领旧目标。
            if s.direct or (s.role == 'user' and s.origin == 'failed'):
                comparisons = _Comparison(day)
            continue
        for index, (signal, why) in enumerate(signals, 1):
            if signal is None:
                findings.append(Finding(Ref(s.seq, s.version, index), s.day, 'skipped', why))
            else:
                findings.append(comparisons.compare(s, index, signal))
    return Preview(tuple(findings), len(batch) - len(sources))


def _links_ok(rows: tuple[Finding, ...]) -> bool:
    """独立检查来源方向和目标资格，即使重放会稳定地重复同一个错误。"""
    def valid(ref):
        return (type(ref) is Ref and positive_id(ref.seq) and positive_id(ref.version)
                and type(ref.clause) is int and 0 <= ref.clause <= MAX_CLAUSES)

    seen = {}
    for f in rows:
        if (type(f) is not Finding or not valid(f.source) or not positive_id(f.observed)
                or type(f.against) is not tuple or not all(valid(ref) for ref in f.against)
                or type(f.relation) is not str or type(f.reason) is not str
                or (f.signal is not None and (type(f.signal) is not Signal or type(f.signal.repair) is not bool))):
            return False
        if f.source in seen or len(set(f.against)) != len(f.against):
            return False
        for ref in f.against:
            old = seen.get(ref)
            if not old or not f.signal or not old.signal or old.signal.facet != f.signal.facet:
                return False
            if old.relation == 'intention':
                if (f.reason != 'intention_matched' or old.stated_start != f.observed
                        or old.signal.condition != f.signal.condition or old.signal.value != f.signal.value):
                    return False
            elif old.relation not in ('new', 'conditional', 'scope', 'change', 'correction', 'conflict'):
                return False
            if old.signal.condition and old.signal.condition != f.signal.condition:
                return False
        if f.relation in ('change', 'correction', 'withdrawal', 'repeat', 'conflict', 'exception', 'scope'):
            if len(f.against) != (2 if f.reason == 'intention_matched' else 1):
                return False
            prior = seen[f.against[0]].signal
            if f.relation != 'exception' and prior.condition != f.signal.condition:
                return False
            if f.relation == 'withdrawal' and prior.value != f.signal.value:
                return False
        seen[f.source] = f
    return True


def checkup(batch: tuple[Source, ...], report: Preview, *, day: int) -> dict:
    """仅用于离线原型。不调用 HealthWatch，不读生产记录、不保存、不上送。"""
    from .checkup import BAD, IDLE, OK, WARN, item

    def status(code, detail):
        return item('candidate_preview', '认知候选预演', code, detail,
                    why='检查本批原话、版本和变化依据，不证明开放域理解或长期记忆已更新。')

    if (type(report) is not Preview or report.fault or type(report.replays) is not int
            or type(report.findings) is not tuple or len(report.findings) > MAX_SOURCES * MAX_CLAUSES):
        return status(BAD, '来源批次不可核实')
    rows = report.findings
    if not _links_ok(rows):
        return status(BAD, '比较对象或证据顺序异常')
    disabled = any(f.reason == 'disabled' for f in rows)
    declines = replay_declines(rows)
    if not same_replay(report, _rebuild(batch, day, None if disabled else local_reader, declines)):
        return status(BAD, '重放与候选不一致')
    if any(f.relation == 'failed' for f in rows):
        return status(WARN, '语义读取失败，未采纳')
    if disabled:
        return status(IDLE, '语义读取关闭')
    n = sum(f.signal is not None for f in rows)
    skipped = len(rows) - n
    uncertain = sum(f.relation in ('unresolved', 'conflict') for f in rows)
    fallback = sum(f.reason in ('abstained', 'unsupported', 'size_or_format', 'indirect') for f in rows)
    code = WARN if fallback or uncertain else OK if n else IDLE
    return status(code, f'有依据 {n} 项，跳过 {skipped} 项，待核 {uncertain} 项，重放去重 {report.replays} 次')

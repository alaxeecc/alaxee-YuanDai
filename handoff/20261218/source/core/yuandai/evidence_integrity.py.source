"""0020：只在完整合成前缀内选证。索引可否决，不向包内读者提供结论。"""
from __future__ import annotations

from dataclasses import dataclass, replace

from . import cognitive_lifecycle as life
from .cognitive_candidates import MAX_SOURCES, Ref, same_replay
from .cognitive_context import Decision, Situation, _ACTIVITY, _COMPANY, valid_situation
from .cognitive_evidence import Evidence, _validate


@dataclass(frozen=True)
class Retrieval:
    # 以下全是原批坐标；required 和 missing 是整行（分句 0），不是引用许可。
    required: tuple[Ref, ...] = ()
    missing: tuple[Ref, ...] = ()
    events: tuple[life.Event, ...] = ()
    decision: Decision = Decision('invalid', 'invalid_evidence')
    refused: str = ''
    fault: str = ''


def _prompt_contexts(entries):
    """以原行号记录每句本人原话前连续的非原话；不依赖读者能否识别引导。"""
    contexts, prompts = {}, []
    for e in entries:
        if e.source.direct and not e.derived_from:
            contexts[e.source.seq] = tuple(prompts)
            prompts.clear()
        else:
            prompts.append(e.source.seq)
    return contexts


def _required(entries, events, scene, contexts):
    companies = _COMPANY if scene.company == 'unknown' else (scene.company,)
    activities = _ACTIVITY if scene.activity == 'unknown' else (scene.activity,)
    scopes = {'', *companies, *activities}
    first, edges = {}, {}
    for e in entries:
        n = e.source.seq
        edges[n] = set(contexts.get(n, ()))
        if e.episode is not None:
            edges[n].add(first.setdefault(e.episode, n))
        if e.derived_from:
            edges[n].add(e.derived_from.seq)

    pending = []
    for event in events:
        link = event.link
        n, s = link.source.seq, link.signal
        if event.kind == 'unread' or (s and s.facet == scene.facet and s.condition in scopes):
            pending.append(n)
        # 整行投递：同一行的其他分句也必须能交代其来源。
        edges[n].update(r.seq for r in (*link.targets, *event.targets, *event.prompts))
    needed = set()
    while pending:
        n = pending.pop()
        if n not in needed:
            needed.add(n)
            pending.extend(edges[n] - needed)
    return tuple(Ref(e.source.seq, e.source.version, 0) for e in entries if e.source.seq in needed)


def _pack(entries, required):
    # 保留角色、经历、日期与版本；不给读者填充虚构空行或传递索引的判断。
    local = {r.seq: i for i, r in enumerate(required, 1)}
    result = []
    for ref in required:
        e = entries[ref.seq - 1]
        parent = e.derived_from
        if parent:
            parent = replace(parent, seq=local[parent.seq])
        result.append(Evidence(replace(e.source, seq=local[ref.seq]), e.episode, parent))
    return tuple(result)


def _original(packet, required):
    def original(r):
        return replace(r, seq=required[r.seq - 1].seq)

    def refs(items):
        return tuple(original(r) for r in items)

    events = []
    for event in packet.events:
        row = event.link
        link = replace(row, source=original(row.source), targets=refs(row.targets))
        events.append(replace(event, link=link, targets=refs(event.targets), prompts=refs(event.prompts)))
    views = tuple(replace(a, refs=refs(a.refs)) for a in packet.decision.assessments)
    return tuple(events), replace(packet.decision, assessments=views)


def retrieve(batch: tuple[Evidence, ...], scene: Situation, *, day: int, budget: int,
             unavailable: tuple[Ref, ...] = ()) -> Retrieval:
    """unavailable 仅模拟建索引后无法投递的原行，不能用它声明上游完整性。"""
    if not valid_situation(scene):
        return Retrieval(fault='invalid_situation')
    if type(budget) is not int or not 0 <= budget <= MAX_SOURCES:
        return Retrieval(fault='invalid_budget')
    entries, fault = _validate(batch, day)
    if fault:
        return Retrieval(fault=fault)
    if (type(unavailable) is not tuple or len(unavailable) > len(entries)
            or any(type(r) is not Ref or type(r.seq) is not int or not 1 <= r.seq <= len(entries)
                   or not same_replay(r, Ref(r.seq, entries[r.seq-1].source.version, 0)) for r in unavailable)
            or len(set(unavailable)) != len(unavailable)):
        return Retrieval(fault='invalid_unavailable')

    index = life.preview(batch, scene, day=day)
    if index.fault:
        return Retrieval(fault=index.fault)
    contexts = _prompt_contexts(entries)
    required = _required(entries, index.events, scene, contexts)
    missing = tuple(r for r in required if r in unavailable)

    def refuse(why):
        # 不交付残包或改写历史。沿用无历史时对明示、可行性和打扰成本的处理。
        return Retrieval(required, missing, decision=life.preview((), scene, day=day).decision, refused=why)

    if missing:
        return refuse('missing')
    if len(required) > budget:
        return refuse('budget')
    # 即使事件和引用相同，剪掉中间的本人原话也可能凭空制造问答关系。
    projected = _prompt_contexts(entries[r.seq - 1] for r in required)
    if any(prompts != contexts[n] for n, prompts in projected.items()):
        return refuse('drift')
    packet = life.preview(_pack(entries, required), scene, day=day)
    if packet.fault:
        return Retrieval(fault=packet.fault)
    events, decision = _original(packet, required)
    selected = {r.seq for r in required}
    expected = tuple(e for e in index.events if e.link.source.seq in selected)
    # 跳过中间行可能制造新的相邻关系（引导、玩笑撤销）。只否决，绝不用全史回填。
    if not same_replay(events, expected) or not same_replay(decision, index.decision):
        return refuse('drift')
    return Retrieval(required, events=events, decision=decision)


def checkup(batch, scene, result, *, day, budget, unavailable=()):
    """合成材料内核对计划、版本、两次重放和拒用边界；报告不含位置、属性或原话。"""
    from .checkup import BAD, IDLE, OK, WARN, item

    def status(code, text):
        return item('evidence_integrity', '取回证据完整性', code, text,
                    why='仅核对本批合成材料，不证明上游覆盖或语义正确。')

    expected = retrieve(batch, scene, day=day, budget=budget, unavailable=unavailable)
    if expected.fault or not same_replay(result, expected):
        return status(BAD, '来源、依赖或交付不一致')
    full = life.preview(batch, scene, day=day)
    health = life.checkup(batch, scene, full, day=day)['status']
    if health == BAD:
        return status(BAD, '索引依据异常')
    if result.refused:
        if (result.events or result.decision.action == 'suggest'
                or any(a.refs for a in result.decision.assessments)):
            return status(BAD, '退回后仍引用历史')
        reason = {'budget': '超过行数上限', 'missing': '依赖缺失', 'drift': '压缩改变判断'}
        return status(WARN, f'{reason[result.refused]}，整组退回；需要 {len(result.required)} 行')

    rows = {r.seq: r.version for r in result.required}
    if (len(rows) > budget or result.missing or any(r in unavailable for r in result.required)
            or not same_replay(result.decision, full.decision)
            or any(rows.get(r.seq) != r.version for a in result.decision.assessments for r in a.refs)):
        return status(BAD, '预算、引用或结论不一致')
    entries, _ = _validate(batch, day)
    packed = _pack(entries, result.required)
    packet = life.preview(packed, scene, day=day)
    local = life.checkup(packed, scene, packet, day=day)['status']
    if local == BAD:
        return status(BAD, '包内依据异常')
    code = WARN if WARN in (health, local) else OK if rows else IDLE
    return status(code, f'投递 {len(rows)} 行，事件 {len(result.events)} 条')

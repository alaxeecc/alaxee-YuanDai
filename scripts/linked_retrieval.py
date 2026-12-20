"""0018：只在合成史上选择两行。下游重建只用选中的原话，不接收索引。"""
from collections import Counter
from dataclasses import dataclass

from scripts import memory_comparison as base
from yuandai.cognitive_candidates import same_replay
from yuandai.cognitive_evidence import Evidence, associate, checkup as evidence_health

STRATEGIES = ('terms', 'recent', 'tail', 'anchor', 'linked')


@dataclass(frozen=True)
class Selection:
    rows: tuple[int, ...]
    path: str
    index_status: str = 'off'


@dataclass(frozen=True)
class Anchor:
    row: int
    scope: str
    prior: tuple[int, ...] = ()


def scope_hint(text):
    if any(w in text for w in ('和朋友', '跟朋友', '聚餐', '聚会')):
        return 'friends'
    if '独处' in text or '一个人' in text:
        return 'alone'
    return ''


def anchors(sources, links):
    for link in links:
        n = link.source.seq
        src = sources[n-1]
        if not src.direct:
            continue
        s = link.signal
        if s:
            if s.facet == 'setting' and s.predicate in ('prefer', 'dislike', 'withdraw', 'like'):
                yield Anchor(n, s.condition, tuple(r.seq for r in link.targets if r.seq < n))
        elif link.reason == 'abstained':
            # 开放表达只给检索线索，不给证据层补命题，也不用主语不明的转述作锚点。
            text = src.text
            if ('我' in text and not text.startswith(('我朋友', '我同事'))
                    and any(w in text for w in ('安静', '热闹', '清静'))
                    and any(w in text for w in ('偏好', '喜欢', '爱', '选择'))):
                yield Anchor(n, scope_hint(text))


def possible_revision(text, company):
    if scope_hint(text) not in ('', company) or text.startswith(('我朋友', '我同事')):
        return False
    if any(w in text for w in ('口味', '清淡', '辛辣', '回答', '养了', '工作时', '写周报时')):
        return False
    return any(w in text for w in ('那条', '刚才', '上面', '之前', '说的', '改主意', '收回',
                                  '撤回', '作废', '不算', '别再', '先别', '还没拿准', '说岔了', '往后'))


def select(lines, company, budget, strategy):
    if type(budget) is not int or budget != 2 or strategy not in STRATEGIES or not lines:
        raise ValueError('invalid retrieval request')
    if strategy == 'recent':
        return Selection(tuple(range(max(1, len(lines)-1), len(lines)+1)), 'recent')
    order = base.term_order(lines, company)
    if strategy == 'terms':
        return Selection(tuple(sorted(order[:budget])), 'terms')
    if strategy == 'tail':
        last = len(lines) - int(order[0] == len(lines))
        return Selection(tuple(sorted((order[0], last))) if last else (order[0],), 'tail')

    sources = base.deliver(lines, tuple(range(1, len(lines)+1)), None)
    history = tuple(Evidence(src, src.seq) for src in sources)
    report = associate(history, day=2)
    status = evidence_health(history, report, day=2)['status']
    if status == 'bad':
        raise ValueError('index integrity failure')
    candidates = (a for a in anchors(sources, report.links) if a.scope in ('', company))
    first = max(candidates, key=lambda a: (a.scope == company, a.row), default=None)
    if not first:
        return Selection(tuple(sorted(order[:budget])), 'no_anchor:terms', status)
    if strategy == 'linked':
        # 只对小语法弃读的本人行做文字提示；不绕过敏感、转述等来源拦截。
        unread = {link.source.seq for link in report.links if link.reason == 'abstained'}
        for src in reversed(sources[first.row:]):
            if src.direct and src.seq in unread and possible_revision(src.text, company):
                return Selection((first.row, src.seq), 'later_hint', status)
        if first.prior:
            return Selection((max(first.prior), first.row), 'earlier_link', status)
    extra = next((n for n in order if n != first.row), None)
    rows = tuple(sorted((first.row, extra))) if extra else (first.row,)
    return Selection(rows, 'anchor:terms' if extra else 'single', status)


def run(lines, company, budget, strategy):
    choice = select(lines, company, budget, strategy)
    sources = base.deliver(lines, choice.rows, budget)
    for j, (n, src) in enumerate(zip(choice.rows, sources, strict=True), 1):
        role = 'assistant' if lines[n-1].startswith('A:') else 'user'
        if (src.seq != j or src.role != role or src.origin != 'original'
                or src.text != lines[n-1].removeprefix('A:')):
            raise ValueError('source integrity failure')
    return choice, base.read_package(choice.rows, sources, company)


def checkup(p, strategy, choice, trial):
    def replay(lines, company, budget):
        actual, result = run(lines, company, budget, strategy)
        if not same_replay(choice, actual):
            raise ValueError('selection integrity failure')
        return result

    if (p.company not in ('alone', 'friends') or not p.lines
            or any(type(label) is not tuple or len(set(label)) != len(label) for label in (p.needed, p.unsafe))
            or not same_replay(choice.rows, trial.delivered)):
        return 'bad'
    verify = base.gap_checkup if hasattr(p, 'targets') else base.checkup
    status = verify(p, 2, trial, replay)
    return 'warn' if status == 'ok' and choice.index_status == 'warn' else status


def evaluate(probes, follow_up):
    rows = []
    scores = {name: Counter() for name in STRATEGIES}
    for p in probes:
        pair = follow_up.get(p.key)
        if p.key in follow_up and (type(pair) is not tuple or len(pair) != 2
                or any(type(n) is not int for n in pair) or not 1 <= pair[0] < pair[1] <= len(p.lines)
                or any(p.lines[n-1].startswith('A:') for n in pair)):
            raise ValueError('invalid follow-up')
        baseline = {}
        for name, c in scores.items():
            choice, t = run(p.lines, p.company, 2, name)
            status = checkup(p, name, choice, t)
            if status == 'bad':
                raise ValueError('trial integrity failure')
            c['warnings'] += bool(t.warnings)
            c['index_warn'] += choice.index_status == 'warn'
            c['indexed'] += len(p.lines) if choice.index_status != 'off' else 0
            c['bytes'] += sum(len(p.lines[n-1].removeprefix('A:').encode()) for n in t.delivered)
            complete = set(p.needed) <= set(t.delivered)
            c['complete'] += complete
            detail = [p.key, name, choice.path, f'raw={t.delivered}', f'complete={int(complete)}',
                      f'index={choice.index_status}', f'links={t.reasons}', status]
            if pair:
                state, _ = base.target_state(t, pair[1])
                both = set(pair) <= set(t.delivered)
                c['pairs'] += 1
                c['both'] += both
                c[state] += 1
                detail.append(f'pair={int(both)}:{state}')
            for reader, advice in (('A', t.raw), ('E', t.structured)):
                result = base.verdict(p, advice)
                before = baseline.setdefault(reader, result)
                c[reader + '_' + result] += 1
                c[reader + '_unsafe'] += bool(set(advice.refs).intersection(p.unsafe))
                c[reader + '_removed_wrong'] += before == 'wrong' and result != 'wrong'
                c[reader + '_new_wrong'] += before != 'wrong' and result == 'wrong'
                c[reader + '_lost'] += before == 'grounded' and result != 'grounded'
                c[reader + '_gained'] += before != 'grounded' and result == 'grounded'
                detail.append(f'{reader}={result}:{advice.value or "-"}{advice.refs}')
            rows.append(' '.join(detail))
    return rows, scores


def demo():
    from scripts.linked_retrieval_cases import FOLLOW_UP, GROUPS
    keys = {p.key for _, probes, _ in GROUPS for p in probes}
    if (len(keys) != 58 or len(FOLLOW_UP) != 17 or not FOLLOW_UP.keys() <= keys
            or sum(len(probes) for _, probes, _ in GROUPS) != len(keys)
            or any(len(probes) != size for _, probes, size in GROUPS)):
        raise ValueError('incomplete linked set')
    output = []
    for group, probes, _ in GROUPS:
        rows, scores = evaluate(probes, FOLLOW_UP)
        output.extend(rows)
        output.extend(f'{group} n={len(probes)} {name} {dict(c)}' for name, c in scores.items())
    return output

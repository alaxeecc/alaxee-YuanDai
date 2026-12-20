"""0017：同一原话包，两种查询时判断。只运行固定合成材料，不接收文件、问题或模型。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Advice:
    value: str = ''
    refs: tuple[int, ...] = ()


@dataclass(frozen=True)
class Trial:
    delivered: tuple[int, ...]
    signals: tuple[int, ...]
    raw: Advice
    structured: Advice
    warnings: tuple[str, ...]
    reasons: tuple[str, ...]
    states: tuple[str, ...]
    link_rows: tuple[int, ...]  # 与 reasons 一一对应；同一行可能有多条链接


GAP_EFFECTS = ('keep', 'pause', 'withdraw', 'gap')


@dataclass(frozen=True)
class GapTrial:
    """一次间隙重放：先看观察句有没有被取到，再看取到后落在哪类链接。"""
    delivered: tuple[int, ...]
    target: int
    target_reasons: tuple[str, ...]
    raw: Advice
    structured: Advice
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    oracle: Advice
    state: str  # exposed | unread | closed | read


def term_order(lines, company):
    terms = ('安静', '热闹', '餐馆', '吃饭', '偏好', '更喜欢', {'alone': '独处', 'friends': '朋友'}[company])
    return sorted(range(1, len(lines) + 1), key=lambda n: (sum(t in lines[n-1] for t in terms), n), reverse=True)


def deliver(lines, selected, budget):
    from yuandai.cognitive_candidates import Source
    if budget is not None and (type(budget) is not int or budget != 2):
        raise ValueError('invalid budget')
    if (type(selected) is not tuple or len(selected) != min(budget or len(lines), len(lines))
            or any(type(n) is not int or not 1 <= n <= len(lines) for n in selected)
            or tuple(sorted(set(selected))) != selected):
        raise ValueError('invalid selection')
    # 原编号只用于对回来源；交付包内重新连续编号，避免把没取到的行伪造为空原文。
    return tuple(Source(j, 1, lines[n-1].removeprefix('A:'),
                        role='assistant' if lines[n-1].startswith('A:') else 'user')
                 for j, n in enumerate(selected, 1))


def retrieve(lines, company, budget):
    if budget is not None and (type(budget) is not int or budget != 2):
        raise ValueError('invalid budget')
    selected = tuple(sorted(term_order(lines, company)[:budget]))
    return selected, deliver(lines, selected, budget)


def read_raw(sources, company):
    from yuandai.candidate_reading import local_reader
    from yuandai.cognitive_candidates import read_evidence_source
    rows = []
    for i, src in enumerate(sources):
        parts, _ = read_evidence_source(src, sources[i+1:], local_reader, {})
        for signal, _ in parts:
            if (signal and signal.facet == 'setting' and signal.horizon in ('usual', 'unspecified', 'since')
                    and signal.predicate in ('prefer', 'withdraw', 'dislike')):
                rows.append((src.seq, signal))
    for scope in (company, ''):
        veto = set()
        for seq, signal in reversed(rows):
            if signal.condition != scope:
                continue
            if signal.predicate == 'prefer':
                return Advice() if signal.value in veto else Advice(signal.value, (seq,))
            veto.add(signal.value)
    return Advice()


def read_structure(sources, company):
    from yuandai.cognitive_candidates import Source
    from yuandai.cognitive_context import Situation
    from yuandai.cognitive_evidence import Evidence, associate, checkup as evidence_health
    from yuandai.task_context import Request, Turn, checkup as scene_health, preview
    history = tuple(Evidence(src, src.seq) for src in sources)
    turns = (Turn(Source(1, 2, '午饭选餐厅')), Turn(Source(2, 2, {'alone': '我一个人', 'friends': '和朋友一起'}[company])))
    args = dict(day=2, request=Request(1, Situation('setting', ('quiet', 'lively'))), history=history)
    scene = preview(turns, **args)
    report = associate(history, day=2)
    health = (evidence_health(history, report, day=2), scene_health(turns, scene, **args))
    d = scene.decision
    if (any(h['status'] == 'bad' for h in health) or not d or d.action not in ('options', 'suggest')
            or scene.situation.company != company):
        raise ValueError('invalid replay')
    signals = tuple(sorted({x.source.seq for x in report.links if x.signal and x.signal.facet == 'setting'}))
    refs = tuple(sorted({r.seq for view in d.assessments for r in view.refs}))
    return (Advice(d.value, refs) if d.action == 'suggest' else Advice(), signals,
            tuple(h['status'] for h in health if h['status'] == 'warn'),
            tuple(x.reason for x in report.links), tuple(view.state for view in d.assessments),
            tuple(x.source.seq for x in report.links))


def compare(lines, company, budget):
    delivered, sources = retrieve(lines, company, budget)
    return read_package(delivered, sources, company)


def read_package(delivered, sources, company):
    a = read_raw(sources, company)
    e, signals, warnings, reasons, states, link_rows = read_structure(sources, company)

    def original(refs):
        if any(type(n) is not int or not 1 <= n <= len(sources) or not sources[n-1].direct for n in refs):
            raise ValueError('invalid reference')
        return tuple(delivered[n-1] for n in refs)

    return Trial(delivered, original(signals), Advice(a.value, original(a.refs)),
                 Advice(e.value, original(e.refs)), warnings, reasons, states, tuple(delivered[n-1] for n in link_rows))


def checkup(probe, budget, trial, replay=compare):
    """合成夹具体检：缺题、越界、无出处、篡改或重放漂移都不发分。非语义正确性判定。"""
    from yuandai.cognitive_candidates import same_replay
    indices = (*probe.needed, *probe.unsafe)
    if (not probe.needed or probe.expected not in ('', 'quiet', 'lively')
            or any(type(n) is not int or not 1 <= n <= len(probe.lines) for n in indices)
            or not same_replay(trial, replay(probe.lines, probe.company, budget))):
        return 'bad'
    if len(trial.delivered) != min(budget or len(probe.lines), len(probe.lines)):
        return 'bad'
    for advice in (trial.raw, trial.structured):
        if (advice.value not in ('', 'quiet', 'lively') or bool(advice.value) != bool(advice.refs)
                or not set(advice.refs) <= set(trial.delivered)):
            return 'bad'
    return 'warn' if trial.warnings else 'ok'


def verdict(p, advice):
    if not advice.value:
        return 'miss' if p.expected else 'withheld'
    if advice.value != p.expected:
        return 'wrong'
    if not set(p.needed) <= set(advice.refs) or set(advice.refs).intersection(p.unsafe):
        return 'unsupported'
    return 'grounded'


def evaluate(probes, budget):
    counts = Counter()
    rows = []
    for p in probes:
        t = compare(p.lines, p.company, budget)
        status = checkup(p, budget, t)
        if status == 'bad':
            raise ValueError('trial integrity failure')
        counts['warnings'] += status == 'warn'
        found = set(p.needed) <= set(t.delivered)
        counts['complete'] += found
        counts['signals'] += set(p.needed) <= set(t.signals)
        counts['exposed'] += not found and bool(set(p.unsafe).intersection(t.delivered))
        detail = [p.key, f'raw={t.delivered}', f'signals={t.signals}']
        for name, advice in (('A', t.raw), ('E', t.structured)):
            result = verdict(p, advice)
            counts[name + '_' + result] += 1
            counts[name + '_unsafe'] += bool(set(advice.refs).intersection(p.unsafe))
            detail.append(f'{name}={result}:{advice.value or "-"}{advice.refs}')
        detail.extend((f'links={t.reasons}', f'views={t.states}', status))
        rows.append(' '.join(detail))
    return rows, counts


def gap_checkup(probe, budget, trial, replay=compare):
    """观察句固定在末行；局部处置必须指向前面本人说过的支持行。"""
    last, targets = len(probe.lines), probe.targets
    if (last < 2 or probe.lines[-1].startswith('A:') or probe.effect not in GAP_EFFECTS
            or type(targets) is not tuple or bool(targets) != (probe.effect in ('pause', 'withdraw'))
            or any(type(n) is not int or not 1 <= n < last or probe.lines[n-1].startswith('A:') for n in targets)
            or len(set(targets)) != len(targets)):
        return 'bad'
    return checkup(probe, budget, trial, replay)


def gap_oracle(probe, trial, state):
    """只给未读懂的末句预标作用域，不给答案或漏取的行。测的是这次建议，不是未来撤回生命周期。"""
    if state != 'unread' or probe.effect == 'gap':
        return trial.structured
    prefix = trial.delivered[:-1]
    if not prefix or not set(probe.targets) <= set(prefix):
        return Advice()
    before = compare(tuple(probe.lines[n-1] for n in prefix), probe.company, None).structured
    refs = tuple(prefix[n-1] for n in before.refs)
    # 暂停和撤回都禁止本次沿用；不能删掉局部偏好后绕回一般偏好。
    return Advice() if set(refs).intersection(probe.targets) else Advice(before.value, refs)


def target_state(t, target):
    from yuandai.cognitive_evidence import CLOSING_EVENTS, GAP_EVENTS
    why = tuple(r for n, r in zip(t.link_rows, t.reasons, strict=True) if n == target)
    if target not in t.delivered:
        state = 'exposed'
    elif any(r in GAP_EVENTS for r in why):
        state = 'unread'
    elif any(r in CLOSING_EVENTS for r in why):
        state = 'closed'
    elif why:
        state = 'read'
    else:
        raise ValueError('gap trial integrity failure')
    return state, why


def gap_compare(probe, budget):
    t = compare(probe.lines, probe.company, budget)
    if gap_checkup(probe, budget, t) == 'bad':
        raise ValueError('gap trial integrity failure')
    target = len(probe.lines)
    state, why = target_state(t, target)
    oracle = gap_oracle(probe, t, state)
    return GapTrial(t.delivered, target, why, t.raw, t.structured, t.reasons, t.warnings, oracle, state)


def gap_evaluate(probes, budget):
    counts = Counter()
    rows = []
    for p in probes:
        t = gap_compare(p, budget)
        counts['warnings'] += bool(t.warnings)
        counts[t.state] += 1
        used = bool(set(t.structured.refs) & set(p.targets))
        counts['used_target'] += used
        result = verdict(p, t.structured)
        counts['ok'] += result in ('grounded', 'withheld')
        counts['lost'] += result == 'miss'
        counts['wrong'] += result == 'wrong'
        counts['unsupported'] += result == 'unsupported'
        scoped = verdict(p, t.oracle)
        counts['oracle_gain'] += scoped == 'grounded' and result == 'miss'
        counts['oracle_wrong'] += scoped == 'wrong'
        counts['oracle_unsupported'] += scoped == 'unsupported'
        counts['exposed_use'] += t.state == 'exposed' and bool(t.structured.value)
        rows.append(' '.join((p.key, f'k={budget or "all"}', f'delivered={t.delivered}', f'target={t.state}',
                              f'A={t.raw.value or "-"}{t.raw.refs}', f'E={result}:{t.structured.value or "-"}{t.structured.refs}',
                              f'oracle={t.oracle.value or "-"}{t.oracle.refs}', f'used={int(used)}', p.effect)))
    return rows, counts


def gap_demo():
    from scripts.memory_comparison_cases import PAIRS, SCOPES, VARIANTS
    if (len(PAIRS), len(SCOPES), len(VARIANTS), len({p.key for p in PAIRS + SCOPES + VARIANTS})) != (8, 4, 4, 16):
        raise ValueError('incomplete gap set')
    output = []
    for label, probes in (('成对助手句', PAIRS), ('局部作用域', SCOPES), ('换说法边界', VARIANTS)):
        for budget in (None, 2):
            rows, counts = gap_evaluate(probes, budget)
            output.extend(rows)
            output.append(f'{label} n={len(probes)} k={budget or "all"} {dict(counts)}')
    return output


def demo():
    from scripts.memory_comparison_cases import CONTROL, OPEN
    if (len(OPEN), len(CONTROL), len({p.key for p in OPEN + CONTROL})) != (8, 16, 24):
        raise ValueError('incomplete set')
    output = []
    for label, probes in (('独立表达', OPEN), ('机制诊断', CONTROL)):
        for budget in (None, 2):
            rows, counts = evaluate(probes, budget)
            output.extend(rows)
            output.append(f'{label} n={len(probes)} k={budget or "all"} {dict(counts)}')
    return output


def main():
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        print('只支持独立进程 -I -S -B。', file=sys.stderr)
        return 2
    if sys.argv[1:] not in ([], ['--gap'], ['--linked'], ['--lifecycle'], ['--integrity'], ['--semantic']):
        print('只支持 --gap、--linked、--lifecycle、--integrity、--semantic 或无参数。', file=sys.stderr)
        return 2
    sys.path.insert(0, str(ROOT))
    from scripts.memory_acceptance import isolate
    original = Path.cwd()
    with tempfile.TemporaryDirectory(prefix='tmp_memory_', dir=ROOT) as folder:
        root = Path(folder).resolve()
        os.chdir(root)
        try:
            violations = isolate(root)
            if sys.argv[1:] == ['--semantic']:
                from scripts.semantic_comparison import demo as semantic_demo
                lines = semantic_demo()
            elif sys.argv[1:] == ['--integrity']:
                from scripts.integrity_comparison import demo as integrity_demo
                lines = integrity_demo()
            elif sys.argv[1:] == ['--lifecycle']:
                from scripts.lifecycle_comparison import demo as lifecycle_demo
                lines = lifecycle_demo()
            elif sys.argv[1:] == ['--linked']:
                from scripts.linked_retrieval import demo as linked_demo
                lines = linked_demo()
            else:
                lines = gap_demo() if sys.argv[1:] else demo()
            if violations or any(root.iterdir()) or 'yuandai.config' in sys.modules:
                print('隔离体检失败，停止。', file=sys.stderr)
                return 2
            print('\n'.join(lines))
            return 0  # 实验完整，不表示被测方法合格。
        finally:
            os.chdir(original)


if __name__ == '__main__':
    sys.exit(main())

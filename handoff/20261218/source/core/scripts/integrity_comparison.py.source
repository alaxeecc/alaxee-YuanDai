"""0020：同一批 0019 末行标签；分开记整组退回、事件、建议与引用。"""
from collections import Counter

from scripts.lifecycle_cases import CONTROL, OPEN
from scripts.lifecycle_comparison import replay
from scripts.memory_comparison import deliver
from yuandai.cognitive_context import Situation
from yuandai.cognitive_evidence import Evidence
from yuandai.evidence_integrity import checkup, retrieve


def _trial(story, end, method):
    if method in ('all', 'linked'):
        rows, result, health = replay(story, end, None if method == 'all' else 2)
        return rows, result, health, '', rows
    lines = story.lines[:end]
    source_rows = tuple(range(1, end+1))
    sources = deliver(lines, source_rows, None)
    batch = tuple(Evidence(s, story.episodes[s.seq-1] if story.episodes else s.seq) for s in sources)
    scene = Situation('setting', ('quiet', 'lively'), company=story.company)
    result = retrieve(batch, scene, day=2, budget=method)
    health = checkup(batch, scene, result, day=2, budget=method)['status']
    if health == 'bad':
        raise ValueError(f'{story.key}:{end} invalid integrity replay')
    rows = () if result.refused else tuple(r.seq for r in result.required)
    # 新包已还原原行坐标。旧包的 refs 是连续的包内坐标。
    return rows, result, health, result.refused, source_rows


def evaluate(stories, method):
    counts, output = Counter(), []
    for story in stories:
        size = len(story.lines)
        for end in range(1, size + 1):
            rows, result, health, refused, coords = _trial(story, end, method)
            counts['prefixes'] += 1
            counts['warnings'] += health == 'warn'
        counts['delivered'] += len(rows)
        counts['incomplete'] += not set(story.needed) <= set(rows)
        if refused:
            counts[refused] += 1
        event = result.events[-1] if size in rows else None
        kind = event.kind if event else 'absent'
        targets = tuple(coords[r.seq-1] for r in event.targets) if event else ()
        counts['mismatch'] += (kind, targets) != (story.event, story.targets)
        d = result.decision
        refs = tuple(dict.fromkeys(coords[r.seq-1] for a in d.assessments for r in a.refs)) if d.value else ()
        verdict = ('wrong' if d.value and d.value != story.value else 'miss' if d.value != story.value
                   else 'bad_refs' if refs != story.refs else 'grounded' if d.value else 'withheld')
        counts[verdict] += 1
        output.append(f'{story.key} raw={rows} refused={refused or "-"} {kind}{targets} {verdict}={d.value or "-"}{refs}')
    return output, counts


def demo():
    output = []
    for label, stories, prefix, size in [('control', CONTROL, 'L', 22), ('open', OPEN, 'B', 6)]:
        if tuple(s.key for s in stories) != tuple(f'{prefix}{i:02}' for i in range(1, size+1)):
            raise ValueError('incomplete integrity set')
        for method in ('all', 'linked', 2, 4):
            rows, counts = evaluate(stories, method)
            output.extend(rows)
            output.append(f'{label} n={size} method={method} {dict(counts)}')
    return output

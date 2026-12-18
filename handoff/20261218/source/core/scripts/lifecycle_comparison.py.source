"""0019：每个时点独立投递，末行处置与建议分开核对；不改 0018 的选择规则。"""
from collections import Counter

from scripts.lifecycle_cases import CONTROL, OPEN
from scripts.linked_retrieval import select
from scripts.memory_comparison import deliver
from yuandai.cognitive_context import Situation
from yuandai.cognitive_evidence import Evidence
from yuandai.cognitive_lifecycle import checkup, preview


def replay(story, end, budget):
    lines = story.lines[:end]
    rows = (select(lines, story.company, budget, 'linked').rows if budget is not None
            else tuple(range(1, end + 1)))
    sources = deliver(lines, rows, budget)
    batch = tuple(Evidence(src, story.episodes[n-1] if story.episodes else n)
                  for src, n in zip(sources, rows, strict=True))
    situation = Situation('setting', ('quiet', 'lively'), company=story.company)
    result = preview(batch, situation, day=2)
    health = checkup(batch, situation, result, day=2)['status']
    if health == 'bad':
        raise ValueError(f'{story.key}:{end} invalid replay')
    return rows, result, health


def evaluate(stories, budget, *, replay_fn=replay):
    counts, output = Counter(), []
    for story in stories:
        size = len(story.lines)
        if (not size or not story.needed or (story.episodes and len(story.episodes) != size)
                or bool(story.value) != bool(story.refs) or not set(story.targets + story.refs) <= set(story.needed)
                or any(type(n) is not int or not 1 <= n <= size for n in story.needed)
                or any(n >= size for n in story.targets)):
            raise ValueError('invalid labels')
        for end in range(1, size + 1):
            rows, result, health = replay_fn(story, end, budget)
            counts['prefixes'] += 1
            counts['warnings'] += health == 'warn'
        # 末行没有取回，不能把包内其他行的事件算作命中。
        event = result.events[-1] if size in rows else None
        kind = event.kind if event else 'absent'
        targets = tuple(rows[r.seq-1] for r in event.targets) if event else ()
        d = result.decision
        refs = tuple(dict.fromkeys(rows[r.seq-1] for a in d.assessments for r in a.refs)) if d.value else ()
        complete = set(story.needed) <= set(rows)
        matched = (kind, targets) == (story.event, story.targets)
        advice = ('wrong' if d.value and d.value != story.value else 'miss' if d.value != story.value
                  else 'bad_refs' if refs != story.refs else 'grounded' if d.value else 'withheld')
        counts['incomplete'] += not complete
        counts['mismatch'] += not matched
        counts[advice] += 1
        output.append(f'{story.key} raw={rows} complete={int(complete)} {kind}{targets} '
                      f'match={int(matched)} {advice}={d.value or "-"}{refs}')
    return output, counts


def demo():
    output = []
    for label, stories, prefix, size in [('control', CONTROL, 'L', 22), ('open', OPEN, 'B', 6)]:
        if tuple(s.key for s in stories) != tuple(f'{prefix}{i:02}' for i in range(1, size+1)):
            raise ValueError('incomplete lifecycle set')
        for budget in (None, 2):
            rows, counts = evaluate(stories, budget)
            output.extend(rows)
            output.append(f'{label} n={size} k={budget or "all"} {dict(counts)}')
    return output

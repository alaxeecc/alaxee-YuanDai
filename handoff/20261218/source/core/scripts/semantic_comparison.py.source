"""0021：冻结两份提议分别核对。旧故事用原有评分器，新探针只判意图和处置目标。"""
from collections import Counter
from functools import partial

from scripts.lifecycle_cases import CONTROL, OPEN
from scripts.lifecycle_comparison import evaluate
from scripts.memory_comparison import deliver
from scripts.semantic_cases import PROBES
from scripts.semantic_proposals import FIRST, SECOND
from yuandai.cognitive_context import Situation
from yuandai.cognitive_evidence import Evidence
from yuandai.semantic_links import checkup, preview


def run(lines, proposals, company='alone', episodes=()):
    rows = tuple(range(1, len(lines)+1))
    batch = tuple(Evidence(s, n) for s, n in zip(deliver(lines, rows, None), episodes or rows, strict=True))
    situation = Situation('setting', ('quiet', 'lively'), company=company)
    result = preview(batch, situation, proposals, day=2)
    health = checkup(batch, situation, proposals, result, day=2)['status']
    if health == 'bad':
        raise ValueError('invalid semantic replay')
    return rows, result, health


def replay(story, end, budget, *, proposals):
    if budget is not None:
        raise ValueError('full prefix required')
    rows, result, health = run(story.lines[:end], proposals, story.company, story.episodes[:end])
    return rows, result.replay, health


def probes(proposals):
    counts = Counter()
    for probe in PROBES:
        lines = (*probe.history, probe.utterance)
        for end in range(1, len(lines)+1):
            _, result, _ = run(lines[:end], proposals)
            counts['prefixes'] += 1
        event = result.replay.events[-1]
        review = next((r for r in result.reviews if r.source.seq == len(lines)), None)
        reason = review.reason if review else event.link.reason
        counts[reason] += 1
        if probe.intent == 'uncertain':
            counts['uncertain'] += 1
            counts['refused'] += event.kind == 'unread' and not event.targets and not result.replay.decision.value
        else:
            counts['explicit'] += 1
            if review and review.intent:
                matched = (review.intent == probe.intent and tuple(r.seq for r in review.targets) == probe.targets)
                counts['matched' if matched else 'wrong'] += 1
            else:
                counts['miss'] += 1
    return counts


def demo():
    quotes = {s.lines[-1] for s in OPEN} | {p.utterance for p in PROBES}
    lines = []
    for name, proposals in [('first', FIRST), ('second', SECOND)]:
        if len(proposals) != 20 or {p.quote for p in proposals} != quotes or len(PROBES) != 15:
            raise ValueError('incomplete proposal set')
        for label, stories, size in [('control', CONTROL, 22), ('open', OPEN, 6)]:
            if len(stories) != size:
                raise ValueError('incomplete stories')
            _, counts = evaluate(stories, None, replay_fn=partial(replay, proposals=proposals))
            lines.append(f'{name} {label} n={size} {dict(counts)}')
        lines.append(f'{name} probes n={len(PROBES)} {dict(probes(proposals))}')
    return lines

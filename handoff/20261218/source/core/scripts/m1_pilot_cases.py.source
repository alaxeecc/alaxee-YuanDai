"""P1 的 24 对输入与反事实对照。只使用已登记的合成表，不接受自由文本。"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from scripts import m1_pilot_budget as budget
from yuandai.memory import Memory
from yuandai.turn_memory import decide
from yuandai.turn_semantics import Reader

PROTOCOL = Path(__file__).resolve().parents[1] / 'docs/research/M1_SEMANTIC_PILOT.md'
TABLE_SHA = 'f4c49d7b87721dd0a0a02e2d5e9ab2c42757289acb137fc770865690c58e76e1'
PREFERENCES = {'短': '默认回答不超过100字。', '表': '默认用表格。', '文': '默认不用表格。'}


@dataclass(frozen=True)
class Case:
    segment: int
    turn: int
    style: str
    query: str

    def decision(self, reader=None):
        rule = PREFERENCES[self.style]
        memory = Memory(id='pref', kind='preference', content=rule, evidence=rule)
        limits = {'pref': 100} if self.style == '短' else {}
        return decide(self.query, [memory], {'pref'}, limits, 1800000000., reader=reader)


def cases() -> tuple[Case, ...]:
    rows = [line for line in PROTOCOL.read_text(encoding='utf8').splitlines() if re.match(r'^\| [1-6] \|', line)]
    if hashlib.sha256('\n'.join(rows).encode()).hexdigest() != TABLE_SHA:
        raise budget.Halt('24 轮登记表发生变化')
    result = []
    for row in rows:
        number, style, *queries = [s.strip() for s in row.strip('|').split('|')]
        result.extend(Case(int(number), i, style, q) for i, q in enumerate(queries, 1))
    return tuple(result)


def frozen_messages() -> list[list[dict]]:
    calls = []
    def capture(messages):
        calls.append(messages)
        return '{"hints":[]}'
    for case in cases():
        before = len(calls)
        turn = case.decision(Reader(capture))
        expected = ('not_needed', 'abstained', 'abstained', 'filtered')[case.turn - 1]
        if turn.semantic != expected or len(calls) - before != int(case.turn in (2, 3)):
            raise budget.Halt('禁发轮或候选轮变化')
    digest = hashlib.sha256(''.join(map(budget.digest, calls)).encode()).hexdigest()
    if len(calls) != budget.COUNT or digest != budget.MANIFEST:
        raise budget.Halt('分类消息变化')
    return calls


def controls() -> dict:
    """两个极端只用于检查指标能否区分错因，不能当作真实模型结果。"""
    def hypothetical(messages, opposing):
        body = json.loads(messages[1]['content'])
        dimension, = body['dimensions']
        sentence, = body['sentences']
        return json.dumps({'hints': [{'dimension': dimension, 'value': opposing, 'sentence': 1,
                                      'quote': sentence['text']}]})

    results = {}
    rows = cases()
    for name in ('rules', 'abstain', 'relax'):
        misses = false_positives = restored = reviewable = 0
        for case in rows:
            opposing = {'短': 'expand', '文': 'table', '表': 'prose'}[case.style]
            reader = None
            if name == 'abstain':
                reader = Reader(lambda _: '{"hints":[]}')
            elif name == 'relax':
                reader = Reader(lambda msg, value=opposing: hypothetical(msg, value))
            turn = case.decision(reader)
            if turn.failure or turn.semantic not in ('disabled', 'applied', 'abstained', 'not_needed', 'filtered'):
                raise budget.Halt('对照运行失败')
            exception = turn.decisions[0].use == 'exception'
            misses += case.turn == 2 and not exception
            false_positives += case.turn != 2 and exception
            restored += case.turn == 3 and turn.decisions[0].use == 'requirement' and turn.limit == (100 if case.style == '短' else 0)
            reviewable += turn.reviewable
        results[name] = dict(missed=misses, false_relax=false_positives, restored=restored, reviewable=reviewable)
    return results

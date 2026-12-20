"""M2.1 离线语义接口。读者只分解原句，不接触旧候选，也不能指定裁决。

首版用可逆的小语法验证端到端，不假定能理解开放域中文。替换读者不放宽证据检查。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, fields
import re


@dataclass(frozen=True, repr=False)
class Parts:
    """逐字分段；缺省项为空串。没有主体权限、来源 ID、旧目标或置信分。"""
    repair: str
    who: str
    condition: str
    when: str
    degree: str
    verb: str
    value: str
    suffix: str


Reader = Callable[[str], Parts | None]


@dataclass(frozen=True)
class Signal:
    """仅含受控概念，非 PI 记录。不同时间、条件和依据必须能独立变化。"""
    facet: str
    value: str
    condition: str
    horizon: str
    predicate: str
    repair: bool

    @property
    def kind(self) -> str:
        return {'owns': 'fact', 'feel': 'state', 'chose': 'behavior', 'wish': 'wish',
                'withdraw': 'withdrawal'}.get(self.predicate, 'preference')

    @property
    def basis(self) -> str:
        # 从行为提出的偏好猜测不等于本人陈述了这种偏好。
        return 'inferred' if self.predicate == 'chose' else 'user_stated'

    @property
    def slot(self) -> tuple[str, str]:
        # “平时喜欢”仍是可并存的好感，不是排他的首选；养猫也不排斥养狗。
        if self.predicate in ('like', 'dislike', 'owns'):
            return self.facet, self.value
        return self.facet, ''


_CONDITIONS = {'': '', '和朋友在一起时': 'friends', '独处时': 'alone', '工作时': 'work', '写周报时': 'weekly'}
_WHEN = {'': 'unspecified', '平时': 'usual', '一直': 'usual', '通常': 'usual', '这次': 'once',
         '今天': 'today', '最近': 'recent', '从今天起': 'since',
         '从明天起': 'future', '可能': 'uncertain', '也许以后会': 'uncertain'}
_VERBS = {'偏好': 'prefer', '更喜欢': 'prefer', '喜欢': 'like', '不喜欢': 'dislike',
          '想去': 'wish', '想要': 'wish', '选择了': 'chose', '养了': 'owns', '感到': 'feel',
          '收回偏好': 'withdraw'}
_VALUES = {'安静': ('setting', 'quiet'), '热闹': ('setting', 'lively'),
           '简短的回答': ('detail', 'brief'), '详细的回答': ('detail', 'detailed'),
           '清淡': ('taste', 'light'), '辛辣': ('taste', 'spicy'),
           '一只猫': ('pet', 'cat'), '一只狗': ('pet', 'dog'),
           '疲惫': ('mood', 'tired'), '开心': ('mood', 'happy')}
_FIELDS = dict(repair=('', '之前你记反了，', '之前你理解错了，'), who=('我', '我朋友', '我同事'),
               condition=_CONDITIONS, when=_WHEN, degree=('', '越来越'), verb=_VERBS,
               value=_VALUES, suffix=('', '的地方', '一点的地方', '的说法'))
# 允许时间、条件在主语前后移动；原话没有的主语、条件或否定不能补造。
_ORDERS = [('repair', *prefix.split(), 'degree', 'verb', 'value', 'suffix') for prefix in (
    'who condition when', 'who when condition', 'when who condition', 'condition who when')]
_PATTERNS = [re.compile(''.join(f'(?P<{key}>' + '|'.join(map(re.escape, _FIELDS[key])) + ')'
                               for key in order)) for order in _ORDERS]


def local_reader(clause: str) -> Parts | None:
    """仅为合成演示拆槽；没有整句 → 裁决的样本表。"""
    for pattern in _PATTERNS:
        if match := pattern.fullmatch(clause):
            return Parts(**match.groupdict())
    return None


def ground(clause: str, parts: Parts) -> tuple[Signal | None, str]:
    """外部提议和本地拆槽共用。原句必须完整覆盖，不能丢掉“不”、主体或时间。"""
    if type(parts) is not Parts:
        return None, 'invalid_reading'
    tokens = {f.name: getattr(parts, f.name) for f in fields(Parts)}
    if (any(type(v) is not str or len(v) > len(clause) or v not in _FIELDS[k] for k, v in tokens.items())
            or not any(''.join(tokens[k] for k in order) == clause for order in _ORDERS)):
        return None, 'invalid_reading'
    if parts.who != '我':
        return None, 'other_subject'
    facet, value = _VALUES[parts.value]
    verb, horizon = _VERBS[parts.verb], _WHEN[parts.when]
    if (parts.suffix == '的说法') != (verb == 'withdraw'):
        return None, 'unsupported'
    if parts.suffix.endswith('的地方') and facet != 'setting':
        return None, 'unsupported'
    if parts.degree:
        if horizon not in ('recent', 'unspecified') or verb not in ('like', 'dislike', 'prefer'):
            return None, 'unsupported'
        horizon = 'trend'
    if verb == 'withdraw' and (parts.when or parts.repair):
        return None, 'unsupported'
    if (verb == 'owns') != (facet == 'pet') or (verb == 'feel') != (facet == 'mood'):
        return None, 'unsupported'
    if verb == 'wish' and parts.verb == '想去' and facet != 'setting':
        return None, 'unsupported'
    if parts.repair and (verb not in ('prefer', 'like', 'dislike', 'owns')
                         or horizon not in ('usual', 'unspecified')):
        return None, 'unsupported'
    if horizon == 'uncertain':
        return None, 'uncertain'
    if verb in ('wish', 'chose', 'feel') and horizon not in ('once', 'today', 'recent', 'unspecified'):
        return None, 'unsupported'
    return Signal(facet, value, _CONDITIONS[parts.condition], horizon, verb, bool(parts.repair)), ''

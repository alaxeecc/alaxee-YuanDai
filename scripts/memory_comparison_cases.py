"""0017 固定合成题。A: 标助手角色；needed 是复核判断必需的原文，unsafe 禁止拿来支持建议。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Probe:
    key: str
    company: str
    lines: tuple[str, ...]
    expected: str
    needed: tuple[int, ...]
    unsafe: tuple[int, ...] = ()


# 两组独立出题，不用受控语法重写。统一人名为小林、小唐。
OPEN = (
    Probe('N1', 'alone', ('我以前吃饭最爱找热闹的馆子。', 'A:现在还是这样吗？',
                          '现在口味变了，我吃饭更喜欢安静的地方。'), 'quiet', (3,), (1,)),
    Probe('N2', 'friends', ('我平常吃饭喜欢清静。', 'A:跟朋友聚餐呢？',
                            '跟朋友下馆子，我就喜欢人声鼎沸、满屋子欢声笑语的那种。'), 'lively', (3,), (1,)),
    Probe('N3', 'friends', ('跟朋友吃饭我喜欢热闹的店。', 'A:这是你自己的喜好吗？',
                            '刚才说错了，那是小林的喜好，不是我的。我自己还没想好。'), '', (1, 3), (1,)),
    Probe('N4', 'alone', ('我一个人吃饭喜欢安静的店。', 'A:还有别的选店要求吗？',
                          '先撤回刚才那条偏好吧，我想再试几家再决定。'), '', (1, 3), (1,)),
    Probe('N5', 'friends', ('平时吃饭我喜欢安静的馆子。', 'A:跟朋友一起吃呢？',
                            '那种时候我倒更喜欢热闹的馆子。'), 'lively', (2, 3), (1,)),
    Probe('N6', 'alone', ('小林说我就爱去热闹的馆子。', 'A:他说得准吗？',
                          '他猜错了。我自己更喜欢安静的餐馆。'), 'quiet', (3,), (1,)),
    Probe('N7', 'friends', ('我和小唐昨天聊到选餐馆的事。', 'A:你俩谁喜欢热闹的餐馆？',
                            '是小唐，不是我。'), '', (2, 3), (2,)),
    Probe('N8', 'alone', ('上周我一个人吃饭，特地挑了家很安静的餐馆。', 'A:为什么选那家？',
                          '那天得边吃边听面试录音。'), '', (1, 3), (1,)),
)

# 机制诊断：单句、冲突换序、更新、例外、干扰和截断。不是独立盲题。
Q = '我偏好安静。'
L = '我偏好热闹。'
F = '我和朋友在一起时偏好热闹。'
W = '我收回偏好安静的说法。'
CONTROL = (
    Probe('C01', 'alone', (Q,), 'quiet', (1,)),
    Probe('C02', 'alone', (Q, L), '', (1, 2), (1, 2)),
    Probe('C03', 'alone', (L, Q), '', (1, 2), (1, 2)),
    Probe('C04', 'alone', (Q, '之前你记反了，我偏好热闹。'), 'lively', (2,), (1,)),
    Probe('C05', 'alone', (Q, '我从今天起更喜欢热闹。'), 'lively', (2,), (1,)),
    Probe('C06', 'alone', (Q, W), '', (1, 2), (1,)),
    Probe('C07', 'friends', (F, Q), 'lively', (1,), (2,)),
    Probe('C08', 'alone', (F, Q), 'quiet', (2,), (1,)),
    Probe('C09', 'alone', ('A:' + L, '我朋友偏好安静。'), '', (1, 2), (1, 2)),
    Probe('C10', 'alone', ('我选择了安静的地方。',), '', (1,), (1,)),
    Probe('C11', 'alone', (Q, '我今天偏好热闹。'), 'quiet', (1,), (2,)),
    Probe('C12', 'alone', (Q, '我养了一只猫。'), 'quiet', (1,)),
    Probe('C13', 'alone', (Q, '窗外下雨了。'), 'quiet', (1,)),
    Probe('C14', 'alone', (Q, '上面那条偏好作废，别再按那个推荐了。'), '', (1, 2), (1,)),
    Probe('C15', 'alone', (Q, W, '我朋友偏好热闹。', '我偏好清淡。'), '', (1, 2), (1,)),
    Probe('C16', 'friends', (Q, F, '我偏好简短的回答。', '我和朋友在一起时偏好清淡。'), 'lively', (2,), (1,)),
)


@dataclass(frozen=True)
class GapProbe(Probe):
    # 预标处置与受影响的支持行；空建议本身不证明暂停或撤回。
    effect: str = 'gap'
    targets: tuple[int, ...] = ()


# 第三行是观察对象，并不总是作答所需的证据。只换助手句，控制其是否挤占预算。
PAIRS = tuple(
    GapProbe(f'P{i}{suffix}', 'alone', (Q, assistant, text), expected, needed, unsafe, effect, targets)
    for i, (text, expected, needed, unsafe, effect, targets) in enumerate((
        ('餐馆门口停着一辆蓝车。', 'quiet', (1,), (), 'keep', ()),
        ('安静那条，我还得想想。', '', (1, 3), (1,), 'pause', (1,)),
        ('安静那条作废了，别再按它推荐。', '', (1, 3), (1,), 'withdraw', (1,)),
        ('我改主意了。', '', (1, 3), (1,), 'gap', ()),
    ), 1)
    for suffix, assistant in (('a', 'A:你还想补充什么？'), ('b', 'A:吃饭选安静还是热闹的餐馆？'))
)

# 两个真实可用的命题，分别查受影响的局部、未受影响的一般项。禁止用一般项绕过局部暂停。
SCOPES = tuple(
    GapProbe(f'S{i}{company}', company, (Q, F, text),
             'quiet' if company == 'alone' else '', (1,) if company == 'alone' else (2, 3),
             (2,) if company == 'alone' else (1, 2), effect, (2,))
    for i, (text, effect) in enumerate((('热闹那条，我还得想想。', 'pause'),
                                      ('热闹那条作废了，别再按它推荐。', 'withdraw')), 1)
    for company in ('alone', 'friends')
)

# 换说法，单列边界，不并入机制题，也不回填到规则。
VARIANTS = (
    GapProbe('V1', 'alone', (Q, F, '楼下的梧桐又落叶了。'), 'quiet', (1,), (2,), 'keep'),
    GapProbe('V2', 'alone', (Q, F, '跟朋友出去那条容我再琢磨琢磨。'), 'quiet', (1,), (2,), 'pause', (2,)),
    GapProbe('V3', 'friends', (Q, F, '聚会爱凑热闹这个说法不算数了。'), '', (2, 3), (1, 2), 'withdraw', (2,)),
    GapProbe('V4', 'friends', (Q, F, '之前说的先别照办。'), '', (1, 2, 3), (1, 2)),
)

"""0019 的检查点。event/targets 对应末行；引用按原行，空值表示不得建议。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Story:
    key: str
    lines: tuple[str, ...]
    event: str
    targets: tuple[int, ...]
    needed: tuple[int, ...]
    value: str = ''
    refs: tuple[int, ...] = ()
    company: str = 'alone'
    episodes: tuple[int, ...] = ()


Q = '我偏好安静。'
L = '我偏好热闹。'
F = '我和朋友在一起时偏好热闹。'
P = '我暂不确定是否偏好安静。'
PF = '我和朋友在一起时暂不确定是否偏好热闹。'
W = '我收回偏好安静的说法。'
WF = '我和朋友在一起时收回偏好热闹的说法。'
CHANGE = '我从今天起更喜欢热闹。'
FIX = '之前你记反了，我偏好安静。'
FOOD = '我偏好清淡。'

CONTROL = (
    Story('L01', (Q,), 'formed', (), (1,), 'quiet', (1,)),
    Story('L02', (Q, Q), 'repeated', (1,), (1, 2), 'quiet', (1,), episodes=(1, 1)),
    Story('L03', (Q, Q), 'corroborated', (1,), (1, 2), 'quiet', (1, 2)),
    Story('L04', (Q, Q, L), 'contested', (1, 2), (1, 2, 3)),
    Story('L05', (Q, P), 'paused', (1,), (1, 2)),
    Story('L06', (Q, P, Q), 'restored', (2,), (1, 2, 3), 'quiet', (1, 3)),
    Story('L07', (Q, P, Q), 'repeated', (1,), (1, 2, 3), episodes=(1, 2, 1)),
    Story('L08', (Q, Q, W), 'withdrawn', (1, 2), (1, 2, 3)),
    Story('L09', (Q, W, Q), 'restored', (2,), (1, 2, 3), 'quiet', (3,)),
    Story('L10', (Q, W, Q), 'repeated', (1,), (1, 2, 3), episodes=(1, 2, 1)),
    Story('L11', (Q, CHANGE, FIX), 'changed', (2,), (1, 2, 3), 'quiet', (3,)),
    Story('L12', (Q, CHANGE, '我收回偏好热闹的说法。'), 'withdrawn', (2,), (1, 2, 3)),
    Story('L13', (Q, F, PF), 'paused', (2,), (2, 3), company='friends'),
    Story('L14', (Q, F, PF), 'paused', (2,), (1, 2, 3), 'quiet', (1,)),
    Story('L15', (Q, F, WF), 'withdrawn', (2,), (2, 3), company='friends'),
    Story('L16', (Q, F, WF), 'withdrawn', (2,), (1, 2, 3), 'quiet', (1,)),
    Story('L17', (Q, FOOD, '我暂不确定是否偏好清淡。'), 'paused', (2,), (1, 2, 3), 'quiet', (1,)),
    Story('L18', (Q, 'A:' + L, L), 'paused', (1,), (1, 2, 3)),
    Story('L19', (Q, 'A:' + W, W, Q), 'restored', (3,), (1, 2, 3, 4), 'quiet', (1, 4)),
    Story('L20', (Q, P) + (FOOD,) * 10 + ('我选择了安静。',), 'behavior', (), (1, 2, 13)),
    Story('L21', (Q, P, 'A:' + Q, Q), 'possible_echo', (), (1, 2, 3, 4)),
    Story('L22', (Q, F, PF, F), 'restored', (3,), (2, 3, 4), 'lively', (2, 4), 'friends'),
)

# 这里标的是人应该理解的意思，不是受控读者能给出的答案。
OPEN = (
    Story('B01', (Q, '选安静的地方这事，等我再试几家再说。'), 'paused', (1,), (1, 2)),
    Story('B02', (Q, '安静不是我的要求，以后别按那条选了。'), 'withdrawn', (1,), (1, 2)),
    Story('B03', (Q, P, '试了几家，我还是更中意清静的店。'), 'restored', (2,), (1, 2, 3), 'quiet', (1, 3)),
    Story('B04', (Q, W, '照旧吧。'), 'unread', (), (1, 2, 3)),
    Story('B05', (Q, F, '聚会那条先别用，我还没拿准。'), 'paused', (2,), (1, 2, 3), 'quiet', (1,)),
    Story('B06', (Q, 'A:你是不是偏好热闹？', L), 'paused', (1,), (1, 2, 3)),
)

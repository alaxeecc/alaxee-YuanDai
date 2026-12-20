"""0018 固定合成材料。成对核对的行只参与评分，不能传入取回器。"""
from scripts.memory_comparison_cases import CONTROL, OPEN, PAIRS, SCOPES, VARIANTS, Probe, Q, L, W, F


# 实现前独立出题，保留原表达和判据。
DINNER = ('我平常吃饭偏好安静。', '跟朋友吃饭我更喜欢热闹的餐馆。', 'A:朋友聚餐要选热闹的餐馆，对吧？',
          '聚餐那条我还没拿准，先别替我定。', '我明天坐地铁。')
FRIENDS = ('跟朋友吃饭我偏好热闹。', 'A:所以朋友聚餐你更喜欢热闹的餐馆。')
CHANGE = ('我吃饭偏好安静。', '我改主意了，以后吃饭更喜欢热闹。', 'A:那就按热闹的餐馆推荐。')
MIDDLE = (
    Probe('H01', 'alone', ('我一个人吃饭更喜欢安静的餐馆。', '刚才那条不算了，以后别照着选。', '我把钥匙放玄关了。'), '', (1, 2), (1,)),
    Probe('H02', 'alone', ('我一个人吃饭更喜欢安静的餐馆。', 'A:刚才那条不算了，以后别照着选。', '我把钥匙放玄关了。'), 'quiet', (1,), (2,)),
    Probe('H03', 'alone', ('我吃饭偏好安静。', '我口味偏好清淡。', '清淡那条算了，我现在什么味儿都吃。', '我刚换了副眼镜。'), 'quiet', (1,)),
    Probe('H04', 'alone', ('我吃饭偏好安静。', '我口味偏好清淡。', '安静那条算了，别再拿它替我挑店。', '我刚换了副眼镜。'), '', (1, 3), (1,)),
    Probe('H05', 'friends', DINNER, '', (2, 4), (1, 2, 3)),
    Probe('H06', 'alone', DINNER, 'quiet', (1,), (2, 3)),
    Probe('H07', 'friends', (*FRIENDS, '哎，说岔了，爱凑热闹的是小唐。我跟朋友吃饭更喜欢安静。', '我先去接个电话。'), 'quiet', (3,), (1, 2)),
    Probe('H08', 'friends', (*FRIENDS, '哎，说岔了，刚才说的是小唐，不是我。', '我先去接个电话。'), '', (1, 3), (1, 2)),
    Probe('H09', 'alone', (*CHANGE, '又变了，往后吃饭我还是更喜欢安静。', '我家猫今天打了针。'), 'quiet', (4,), (1, 2, 3)),
    Probe('H10', 'alone', (*CHANGE, '热闹这条也撤了，先别按环境替我选。', '我家猫今天打了针。'), '', (2, 4), (1, 2, 3)),
)

# 自编受控长史，不当成独立开放样本。特意包含助手回声、第三条前件和后续重申。
NOISE = 'A:和朋友吃饭选安静还是热闹的餐馆，你更喜欢哪种？'
PET = '我养了一只猫。'
TASTE = '我偏好清淡。'
LONG = (
    Probe('D1', 'alone', (Q, TASTE, W, NOISE, PET), '', (1, 3), (1,)),
    Probe('D2', 'alone', (Q, TASTE, '之前你记反了，我偏好热闹。', NOISE, PET), 'lively', (3,), (1,)),
    Probe('D3', 'alone', (Q, TASTE, L, NOISE, PET), '', (1, 3), (1, 3)),
    Probe('D4', 'alone', (Q, W, NOISE, Q, PET), 'quiet', (4,), (1,)),
    Probe('D5', 'friends', (Q, F, '我和朋友在一起时收回偏好热闹的说法。', NOISE, PET), '', (2, 3), (1, 2)),
    Probe('D6', 'alone', (Q, F, '我和朋友在一起时收回偏好热闹的说法。', NOISE, PET), 'quiet', (1,), (2,)),
    Probe('D7', 'alone', (PET, 'A:' + Q, Q, NOISE, TASTE), '', (2, 3), (2, 3)),
    Probe('D8', 'alone', (Q, '我从今天起更喜欢热闹。', '我收回偏好热闹的说法。', NOISE, PET), '', (2, 3), (1, 2)),
)

GROUPS = (('gap', PAIRS + SCOPES + VARIANTS, 16), ('open', OPEN, 8), ('control', CONTROL, 16),
          ('middle', MIDDLE, 10), ('long', LONG, 8))
# 仅标明确需要核对前件与变化的题；V4 等范围不明的不猜对象。
FOLLOW_UP = {
    **{p.key: (p.targets[0], len(p.lines)) for p in PAIRS + SCOPES + VARIANTS
       if p.targets and p.targets[0] in p.needed},
    'H01': (1, 2), 'H04': (1, 3), 'H05': (2, 4), 'H08': (1, 3), 'H10': (2, 4),
    'D1': (1, 3), 'D2': (1, 3), 'D3': (1, 3), 'D5': (2, 3), 'D8': (2, 3),
}

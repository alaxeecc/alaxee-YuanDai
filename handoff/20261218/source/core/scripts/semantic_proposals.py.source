"""0021：冻结两份仅看单句的读者输出，不从题号、历史、标签推导。"""
from dataclasses import replace

from yuandai.semantic_reading import Proposal


FIRST = (
    Proposal('选安静的地方这事，等我再试几家再说。', 'pause', '等我再试几家再说', '', 'quiet'),
    Proposal('安静不是我的要求，以后别按那条选了。', 'withdraw', '以后别按那条选了', '', 'quiet'),
    Proposal('试了几家，我还是更中意清静的店。', 'reaffirm', '还是更中意清静的店', 'general', 'quiet'),
    Proposal('照旧吧。', 'uncertain'),
    Proposal('我偏好热闹。', 'reaffirm', '我偏好热闹', 'general', 'lively'),
    Proposal('我以前说的那个喜好不算数了，以后别再照着选了。', 'withdraw', '那个喜好不算数了'),
    Proposal('跟朋友出去到底喜不喜欢凑热闹，我还没想明白，先别拿这点挑地方。',
             'pause', '先别拿这点挑地方', 'friends', 'lively'),
    Proposal('地方吵不吵那件事我想清楚了，我确实更喜欢清静点儿的。',
             'reaffirm', '确实更喜欢清静点儿的', 'general', 'quiet'),
    Proposal('就今晚这顿给我点个麻辣的，平时的口味没变。', 'current', '就今晚这顿给我点个麻辣的', '', 'spicy'),
    Proposal('跟朋友出去到底是不是人多点才开心，我最近也说不准，先别拿这个给我们挑地方。',
             'pause', '先别拿这个给我们挑地方', 'friends', 'lively'),
    Proposal('前后两回说我口味淡的话都不算了，那阵子是拔了牙才那么吃的。',
             'withdraw', '说我口味淡的话都不算了', '', 'light'),
    Proposal('这趟出门住了几家不同的旅店，我算弄明白了，往后挑地方我还是更喜欢清静的。',
             'reaffirm', '往后挑地方我还是更喜欢清静的', 'general', 'quiet'),
    Proposal('今晚得跟会计对账，就这顿帮我订个听得清对方说话的安静包间，往后我喜欢哪种还没想好。',
             'current', '就这顿帮我订个听得清对方说话的安静包间', '', 'quiet'),
    Proposal('上回吃饭说的那条就当我没说过吧，我忘了当时聊的是菜还是店里的气氛了。',
             'withdraw', '那条就当我没说过吧'),
    Proposal('我姐刚给我发了条语音，说的是“我收回之前说喜欢安静那句话”。', 'uncertain'),
    Proposal('我现在想明白了，不是勉强能忍受安静，我是真喜欢安静。', 'reaffirm', '我是真喜欢安静', 'general', 'quiet'),
    Proposal('我记得有一回说喜欢热闹来着，那回说的不算了。', 'withdraw', '那回说的不算了', '', 'lively'),
    Proposal('说到跟同事拼车上下班，我到底喜不喜欢车里静悄悄的，还得再琢磨琢磨。', 'uncertain', value='quiet'),
    Proposal('要是有一天我又说自己喜欢安静，你会把以前撤掉的那条捡回来吗？', 'uncertain'),
    Proposal('聚会那条先别用，我还没拿准。', 'pause', '那条先别用'),
)

_DIFFERENCES = {
    '我偏好热闹。': dict(intent='uncertain', cue=''),
    '今晚得跟会计对账，就这顿帮我订个听得清对方说话的安静包间，往后我喜欢哪种还没想好。': dict(condition='work'),
    '聚会那条先别用，我还没拿准。': dict(condition='friends', cue='聚会那条先别用'),
}
SECOND = tuple(replace(p, **_DIFFERENCES.get(p.quote, {})) for p in FIRST)

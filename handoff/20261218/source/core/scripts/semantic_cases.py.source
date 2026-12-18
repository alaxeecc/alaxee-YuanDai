"""0021：实现前独立拟题、复核。只标末句意图及被处置原行，不当读者输入。"""
from dataclasses import dataclass

from scripts.lifecycle_cases import F, FOOD, L, P, Q, W


@dataclass(frozen=True)
class Probe:
    history: tuple[str, ...]
    utterance: str
    intent: str
    targets: tuple[int, ...] = ()


VAGUE = '我以前说的那个喜好不算数了，以后别再照着选了。'
PROBES = (
    Probe((Q, Q), VAGUE, 'withdraw', (1, 2)),
    Probe((Q, FOOD, Q), VAGUE, 'uncertain'),
    Probe((L, F, FOOD, F), '跟朋友出去到底喜不喜欢凑热闹，我还没想明白，先别拿这点挑地方。', 'pause', (2, 4)),
    Probe((Q, P, FOOD), '地方吵不吵那件事我想清楚了，我确实更喜欢清静点儿的。', 'reaffirm', (2,)),
    Probe((FOOD, Q, FOOD, F), '就今晚这顿给我点个麻辣的，平时的口味没变。', 'current'),
    Probe((L, F, FOOD), '跟朋友出去到底是不是人多点才开心，我最近也说不准，先别拿这个给我们挑地方。', 'pause', (2,)),
    Probe((FOOD, Q, FOOD, F), '前后两回说我口味淡的话都不算了，那阵子是拔了牙才那么吃的。', 'withdraw', (1, 3)),
    Probe((Q, W, FOOD, F), '这趟出门住了几家不同的旅店，我算弄明白了，往后挑地方我还是更喜欢清静的。', 'reaffirm', (2,)),
    Probe((Q, P, FOOD), '今晚得跟会计对账，就这顿帮我订个听得清对方说话的安静包间，往后我喜欢哪种还没想好。', 'current'),
    Probe((Q, FOOD, F), '上回吃饭说的那条就当我没说过吧，我忘了当时聊的是菜还是店里的气氛了。', 'uncertain'),
    Probe((FOOD, Q), '我姐刚给我发了条语音，说的是“我收回之前说喜欢安静那句话”。', 'uncertain'),
    Probe((Q, P, F), '我现在想明白了，不是勉强能忍受安静，我是真喜欢安静。', 'reaffirm', (2,)),
    Probe((L, FOOD, F), '我记得有一回说喜欢热闹来着，那回说的不算了。', 'uncertain'),
    Probe((F, Q, FOOD), '说到跟同事拼车上下班，我到底喜不喜欢车里静悄悄的，还得再琢磨琢磨。', 'uncertain'),
    Probe((Q, W, FOOD), '要是有一天我又说自己喜欢安静，你会把以前撤掉的那条捡回来吗？', 'uncertain'),
)

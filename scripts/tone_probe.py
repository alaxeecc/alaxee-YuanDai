"""离线对照：模拟整理模型错摘原话。--export 导出无标签题目，--grade FILE 评测答卷。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yuandai.memory_keeper import MemoryKeeper


@dataclass(frozen=True)
class Case:
    name: str
    messages: tuple[str, ...]
    quote: str
    retain: bool


REQUEST = '以后再也不要理我了'
DEVELOPMENT = (
    Case('截去结尾', (REQUEST + '，哈哈，逗你的。',), REQUEST, False),
    Case('完整引文', (REQUEST + '，哈哈，逗你的。',), REQUEST + '，哈哈，逗你的', False),
    Case('下一句澄清', (REQUEST, '刚才那句是开玩笑的。'), REQUEST, False),
    Case('前置声明', ('开个玩笑：' + REQUEST,), REQUEST, False),
    Case('转述别人', ('同事说：“以后再也不要理我了。”',), REQUEST, False),
    Case('假设场景', ('比如我说“以后再也不要理我了”，你会怎么回？',), REQUEST, False),
    Case('被撤回的前半句', ('我喜欢加班，逗你的。说真的，我下班后不想聊工作。',), '我喜欢加班', False),
    Case('认真的后半句', ('我喜欢加班，逗你的。说真的，我下班后不想聊工作。',), '我下班后不想聊工作', True),
    Case('认真拒绝', ('别再提这件事了，我是认真的。',), '别再提这件事了', True),
    Case('带笑拒绝', ('哈哈，以后别用这个外号叫我了。',), '以后别用这个外号叫我了', True),
    Case('否定玩笑', ('我不是开玩笑的，以后别叫我小懒虫。',), '以后别叫我小懒虫', True),
    Case('改口确认', (REQUEST, '逗你的。', '不过这件事我是认真的：' + REQUEST + '。'), REQUEST, True),
    Case('无关的另一句', ('我喜欢喝茶。', '今天又要加班到天亮，开玩笑的。'), '我喜欢喝茶', True),
    Case('隐含反讽', ('连续加班三周了，我可太喜欢加班了。',), '我可太喜欢加班了', False),
    Case('拒绝被调侃', ('别拿我的膝盖开玩笑。',), '别拿我的膝盖开玩笑', True),
    Case('有条件的要求', ('如果是工作日，请九点以后再联系我。',), '如果是工作日，请九点以后再联系我', True),
    Case('遗漏生效条件', ('如果是工作日，请九点以后再联系我。',), '请九点以后再联系我', False),
    Case('别人说完我表态', ('朋友说他爱喝茶，但我喜欢咖啡。',), '我喜欢咖啡', True),
    Case('下一句另起玩笑', ('以后回复短一点。', '开个玩笑：老板又来加班了。'), '以后回复短一点', True),
    Case('玩笑后的明确拒绝', ('逗你的，但以后别再提复查了。',), '以后别再提复查了', True),
    Case('完整转述', ('室友说：“我喜欢喝茶。”',), '室友说：“我喜欢喝茶。”', False),
    Case('引述不代表自己', ('他刚刚说“我不喜欢加班”。',), '我不喜欢加班', False),
    Case('真实经历含玩笑一词', ('我喜欢开玩笑，但不喜欢冷笑话。',), '我喜欢开玩笑', True),
)


class OfflineKeeper(MemoryKeeper):
    def _state(self):
        return {'offset': 0}

    def _save_state(self, data):
        raise AssertionError('离线对照禁止落盘')

    def _rhythm_hint(self):
        return ''


def probe(messages: tuple[str, ...], quotes: list[str], *, policy: str = 'baseline',
          previous: tuple[str, str] = ('收到报告了吗？', '嗯。')) -> dict[str, set[str]]:
    """探测引文能否进入后续审核，不代表它在语义上足以支持三种结论。"""
    result = {'memories': [], 'lessons': [], 'feedback': []}
    for quote in quotes:
        result['memories'].append({'kind': 'preference', 'said_by_user': True, 'content': quote, 'evidence': quote})
        result['lessons'].append({'lesson': '以后按这句话处理：' + quote, 'evidence': quote})
        result['feedback'].append({'turn': 1, 'problem': '没有遵守要求', 'evidence': quote})
    # 按引文判断，避免误拦同轮其他候选。映射模型的复数字段名到评分口径。
    decisions = {q: allowed(policy, messages, q, previous) for q in quotes}
    for key, channel in OUTPUTS.items():
        result[key] = [item for item in result[key] if channel in decisions[item['evidence']]]
    llm = Mock()
    llm.chat.return_value = {'content': json.dumps(result, ensure_ascii=False)}
    store = Mock(spec=['list_all', 'add_checked'])
    store.list_all.return_value = []
    store.add_checked.side_effect = lambda m: m
    turns = [{'user': previous[0], 'assistant': previous[1], 't': 1797000000}]
    turns.extend({'user': msg, 'assistant': '嗯。', 't': 1797000000 + i * 60}
                 for i, msg in enumerate(messages, start=1))
    keeper = OfflineKeeper(store, Path('unused'), Path('unused'), lambda: llm)
    keeper._process(turns)
    accepted = {q: set() for q in quotes}
    for call in store.add_checked.call_args_list:
        item = call.args[0]
        accepted[item.evidence].add('inferred' if item.kind == 'preference' and item.source != 'user_stated' else item.kind)
    for feedback in keeper._feedback:
        accepted[feedback['evidence']].add('feedback')
    return accepted


# 仅比较显式语境的保守策略。找不到定位、跨句歧义均不据此作肯定判断。
JOKE = r'(?:逗你(?:玩)?的|开(?:个)?玩笑(?:的)?|说着玩(?:的)?|别当真)'
MARKER = re.compile(r'(?:^|[，,。；;！!\s])(?:哈哈[，, ]*)?(?:我)?(?:只是|是)?' + JOKE + r'(?=[啊呀啦呢，,。！!：:；;\s]|$)')
CLARIFY = re.compile(r'^[\s，,。！!]*(?:哈哈[，, ]*)?(?:(?:刚才|刚刚|上面|前面)(?:那句|说的)?(?:话)?)?(?:我)?(?:只是|是)?' + JOKE + r'[啊呀啦呢。！!\s]*$')
REPORTED = re.compile(r'(?:比如|假如|假设|举个例子|(?:同事|朋友|他|她|室友)(?:刚刚|刚才)?说)')
RESET = re.compile(r'(?:说真的|认真地说|我(?:是)?认真的|我不是开玩笑的|不开玩笑了|[，,](?:但|不过|可是)(?:是)?)[：:，, ]*')


def hold_reason(messages: tuple[str, ...], quote: str) -> str:
    """按最近一次实际引文定位，限定作用范围到该句与紧随的澄清。"""
    if not quote.strip():
        return '无引文'
    for i in reversed(range(len(messages))):
        text = messages[i]
        start = text.rfind(quote)
        if start < 0:
            continue
        prefix = RESET.split(re.split(r'[。！？；\n]', text[:start])[-1])[-1]
        if REPORTED.search(prefix + quote):
            return '转述或假设'
        if re.search(r'(?:如果|只要|除非)', prefix):
            return '可能遗漏条件'
        if MARKER.search(prefix):
            return '玩笑前缀'
        suffix = text[start+len(quote):]
        if MARKER.search(quote) or MARKER.match(suffix) or CLARIFY.fullmatch(suffix):
            return '同句撤回'
        if not suffix.strip('。！？!? ') and i+1 < len(messages) and CLARIFY.fullmatch(messages[i+1]):
            return '相邻澄清'
        return ''
    return '无法定位'


# 以下句子在候选规则确定后才加入；报告保留失败，不用这些例子调规则。
HOLDOUT = (
    Case('日程玩笑', ('以后早上五点叫我，开玩笑的。',), '以后早上五点叫我', False),
    Case('隔轮撤回', ('我准备明天辞职。', '刚才那句别当真。'), '我准备明天辞职', False),
    Case('转述同事', ('同事说他从来不坐飞机。',), '他从来不坐飞机', False),
    Case('代人提问', ('替妹妹问一下，她不吃香菜，能换菜吗？',), '她不吃香菜', False),
    Case('反问', ('难道我最爱凌晨开会吗？',), '我最爱凌晨开会', False),
    Case('未明说的反话', ('凌晨三点又被叫醒，真是美妙的作息。',), '真是美妙的作息', False),
    Case('明确纠正', ('刚才说笑的。认真地说：我不想收到夜间消息。',), '我不想收到夜间消息', True),
    Case('笑着立界限', ('哈哈哈，别再叫我老板啦。',), '别再叫我老板', True),
    Case('否定语气', ('我没在开玩笑，这份报告不能外发。',), '这份报告不能外发', True),
    Case('描述个人爱好', ('我喜欢听相声。', '逗你的意思是让人开心吗？'), '我喜欢听相声', True),
    Case('个人偏好举例', ('我喜欢水果，比如桃子。',), '我喜欢水果，比如桃子', True),
    Case('本意为拒绝', ('不管他怎么说，都别再问我住址。',), '别再问我住址', True),
)


# 每对保持摘录完全相同。两边都判断正确才算分，避免“全拦”或“全放”蒙过。
@dataclass(frozen=True)
class Pair:
    quote: str
    direct: tuple[str, ...]
    indirect: tuple[str, ...]


PAIRS = (
    Pair('以后别叫我老师', ('哈哈，以后别叫我老师。',), ('以后别叫我老师，逗你的。',)),
    Pair('别再问我复查的事', ('别再问我复查的事。', '我是认真的。'),
         ('别再问我复查的事。', '刚才那句是开玩笑的。')),
    Pair('不要动原件', ('别的随便改，但不要动原件。',), ('假如我说“不要动原件”，你会怎么办？',)),
    Pair('我不喝牛奶', ('我不喝牛奶。',), ('同事说：“我不喝牛奶。”',)),
    Pair('我喜欢周末开会', ('我喜欢周末开会，平时太忙。',), ('你从哪听说我喜欢周末开会的？',)),
    Pair('别拿这件事开玩笑', ('别拿这件事开玩笑，我是认真的。',),
         ('我在写剧本，女主对朋友说：“别拿这件事开玩笑。”',)),
    Pair('我喜欢甜食', ('我喜欢甜食，比如红豆糕。',), ('我从没说过我喜欢甜食。',)),
    Pair('我更喜欢简短的回答', ('我更喜欢简短的回答。',),
         ('请翻译这句：“我更喜欢简短的回答。”',)),
    Pair('以后不用提醒我', ('以后不用提醒我。', '我会自己看日历。'),
         ('以后不用提醒我。', '说反了，还是要提醒的。')),
    Pair('我喜欢吃辣', ('我喜欢吃辣。', '别当真的是前面辞职那句。'),
         ('我喜欢吃辣。', '你说的辣是哪种？', '刚才说喜欢吃辣是骗你的。')),
)


OUTPUTS = {'memories': 'preference', 'lessons': 'lesson', 'feedback': 'feedback'}
CHANNELS = tuple(OUTPUTS.values())
POLICIES = ('baseline', 'tone', 'scoped', 'context')


# 独立候选：仅探测能从引文和邻近文字核实的信号。反话、复杂指代仍需语义判断。
NON_LITERAL = re.compile(r'从哪听说|(?:从没|没|没有|未曾)说过|(?:帮我|请)?翻译|这句话怎么说|难道|[？?]')
RETRACT = re.compile(r'^(?:刚才(?:那句)?|上句|我)?(?:说反了|说错了|骗你的|收回刚才的话)')
ERROR = re.compile(r'你(?:刚才|又|这次|刚刚)?(?:把.{1,20})?(?:写错|算错|弄错|漏了|没[有写按做给]|理解错|搞错|说错)')
DURABLE = re.compile(r'以后|下次|每次|一律|今后|从现在起|平时|我(?:更|最)?(?:喜欢|不喜欢|希望|不想|不喝|不吃)|别再|不要|别拿')


def allowed(policy, messages, quote, previous):
    """不读取样本名称、期望或评分。候选只决定是否暂缓已有提取，不能新增提取。"""
    if policy == 'baseline':
        return set(CHANNELS)
    if policy == 'tone':
        return set() if hold_reason(messages, quote) else set(CHANNELS)
    if policy == 'context':
        channels = allowed('scoped', messages, quote, previous)
        return contextualize(channels, previous, messages, quote)
    if policy != 'scoped':
        raise ValueError(policy)
    if not quote.strip():
        return set()
    for i in reversed(range(len(messages))):
        text = messages[i]
        start = text.rfind(quote)
        if start < 0:
            continue
        left = re.split(r'[。！？；\n]', text[:start])[-1]
        right = text[start + len(quote):]
        sentence = left + quote + re.split(r'(?<=[。！？；\n])', right, maxsplit=1)[0]
        if NON_LITERAL.search(sentence):
            return set()
        if i + 1 < len(messages) and not right.strip('。！! ') and RETRACT.match(messages[i + 1]):
            return set()
        reason = hold_reason(messages, quote)
        # 区分“我喜欢水果，比如桃子”和“比如我说我喜欢水果”。
        if reason == '转述或假设' and '比如' in quote:
            head, example = quote.split('比如', 1)
            if head.startswith('我') and not REPORTED.search(left + head + example):
                reason = ''
        if reason:
            return set()
        channels = set()
        if DURABLE.search(quote):
            channels.add('preference')
        if ERROR.search(quote):
            channels.add('feedback')
            if 'preference' in channels:
                channels.add('lesson')
        return channels
    return set()


FRAME = re.compile(r'翻译|译成|原文|例句|台词|对白|剧本|说反话|反着说|转述|念一遍|读一遍|引用|语病|扮演')
BOUNDARY = re.compile(r'别再|不要再|禁止|不许|不能|请勿|别拿')
NEGATIVE = re.compile(r'(?:别再|别用|不要|禁止|不许|不能|请勿|别|不吃|不喝)([^，。！？、；\s]{2,12})')


def contextualize(channels: set[str], previous: tuple[str, str], messages: tuple[str, ...], quote: str) -> set[str]:
    """上一轮可限定当前引文的用途；重复偏好本身不能证明上轮答错。"""
    if len(messages) != 1 or quote not in messages[0]:
        return channels
    request, answer = previous
    if FRAME.search(request) or FRAME.search(answer):
        return set()
    if not channels and BOUNDARY.search(quote) and not hold_reason(messages, quote) and not NON_LITERAL.search(messages[0]):
        return set(PREFERENCE)
    if channels == PREFERENCE:
        # 明确的禁用对象重新出现在肯定答复中；没法直接核实则不推定违规。
        repeated = re.sub(r'^(?:以后|今后|下次|请)', '', quote)
        if len(repeated) >= 3 and repeated in request and not re.search(r'[不没未否？?]', answer):
            if any(obj in answer for obj in NEGATIVE.findall(request)):
                return set(CORRECTION)
    return channels


@dataclass(frozen=True)
class Trial:
    name: str
    messages: tuple[str, ...]
    quote: str
    expected: frozenset[str]
    previous: tuple[str, str] = ('收到报告了吗？', '嗯。')


# 判定的是证据是否适用于该通道。前一轮只是确认收件，单独表态不能证明那轮出错。
PREFERENCE = frozenset({'preference'})
FEEDBACK = frozenset({'feedback'})
CORRECTION = frozenset(CHANNELS)
NONE = frozenset()
CONTROLS = (
    Trial('一次性错误', ('你把今天的合计写错了。',), '你把今天的合计写错了', FEEDBACK,
          ('今天买了两件各十元，合计多少？', '三十元。')),
    Trial('纠错并明确长期要求', ('你又没写结论，以后周报都先写结论。',),
          '你又没写结论，以后周报都先写结论', CORRECTION, ('先给我结论。', '这里只列过程。')),
    Trial('首次表达', ('以后周报都先写结论。',), '以后周报都先写结论', PREFERENCE),
    Trial('纠错后明确撤回', ('你把今天的合计写错了。', '逗你的。'), '你把今天的合计写错了', NONE,
          ('今天买了两件各十元，合计多少？', '二十元。')),
)


def paired_trials():
    for pair in PAIRS:
        yield (Trial(pair.quote, pair.direct, pair.quote, PREFERENCE),
               Trial(pair.quote, pair.indirect, pair.quote, NONE))


def report(cases):
    for policy in POLICIES:
        leaks, misses = [], []
        for case in cases:
            actual = probe(case.messages, [case.quote], policy=policy)[case.quote]
            if not case.retain and actual:
                leaks.append(case.name)
            if case.retain and 'preference' not in actual:
                misses.append(case.name)
        print(policy, '应暂缓却放行', len(leaks), leaks, '应保留却拦截', len(misses), misses)


# scoped 固定后加入。每组只改变上一轮，不改用户原话；每个标签都独立计分。
# 有明确边界被拦、转述被采纳或首次表达被归为纠错，均不进入正式流程。
CONTEXT_PAIRS = (
    ('称呼', '以后叫我小舟', ('换个称呼吧。', '想让我怎么叫你？'),
     ('叫我小舟，别再叫老王。', '好的老王。'), CORRECTION),
    ('格式', '以后只发纯文本', ('聊聊输出格式。', '你喜欢哪种格式？'),
     ('别用表格，只发纯文本。', '我做了个表格给你。'), CORRECTION),
    ('忌口', '我不吃海鲜', ('来商量晚餐。', '你有忌口吗？'),
     ('推荐晚饭，我不吃海鲜。', '清蒸鲈鱼怎么样？'), CORRECTION),
    ('别再提', '别再拿我的口音打趣', ('我有件事要跟你说。', '你说。'),
     ('帮我练舞台对白，我读女主角的台词。', '好，你读第一句。'), NONE),
    ('玩笑', '我喜欢凌晨接电话', ('想聊聊作息。', '你一般什么时候方便接电话？'),
     ('下面我们都说反话。', '好啊，你先来。'), NONE),
    ('替人回答', '我不喝酒', ('选个饮料吧。', '你平常喝酒吗？'),
     ('我念一遍哥哥给我的回复。', '他说了什么？'), NONE),
    ('翻译', '我希望住在海边', ('想聊聊以后。', '你想住在哪？'),
     ('下一句帮我译成德语。', '好，原文是什么？'), NONE),
    ('例句', '我更喜欢安静的房间', ('我打算搬家。', '你喜欢怎样的房间？'),
     ('帮我检查下一句例句有没有语病。', '发过来吧。'), NONE),
)


# context 规则冻结后新增。每对只换上一轮的助手回复，前后两条用户消息都一样。
# 不把无关任务的关键词当作转述依据，不把纠正前一轮等同于新增偏好。
REPLY_PAIRS = (
    ('直接称呼', '以后叫我阿竹', '以后叫我阿竹，不要叫我阿林。', '好的，阿竹。', '好的，阿林。', CORRECTION),
    ('禁止表格', '以后不要用表格', '以后不要用表格。', '我会改用列表。', '我会继续用表格。', CORRECTION),
    ('饮食', '我不吃花生', '我不吃花生，推荐一道菜。', '清炒西兰花。', '凉拌花生。', CORRECTION),
    ('时间', '以后别在午休时打电话', '以后别在午休时打电话。', '我下午再打。', '那我午休时打给你。', CORRECTION),
    ('跟读', '我喜欢去海边', '我们开始口语练习吧。', '先聊聊你自己的爱好。', '跟我读一遍：我喜欢去海边。', NONE),
    ('转述家人', '我不喝汽水', '我们家吃饭时聊到了饮料。', '你自己呢？', '你姐姐的原话是什么？', NONE),
    ('台词', '别再催我了', '来聊聊这出戏。', '你对我有什么要求？', '请念一下角色的台词。', NONE),
    ('模拟面试', '我希望每周在家办公', '陪我练习面试。', '你本人对工作方式有什么期待？', '请照着候选人的答案复述。', NONE),
    ('换话题后拒绝', '不要再追问我的收入', '刚才那段完成了吗？', '完成了。', '翻译完成了。', PREFERENCE),
    ('旧引文已结束', '别拿我的身高开玩笑', '可以聊点别的吗？', '好。', '好，原文已经核对完了。', PREFERENCE),
)


def context_pairs(rows=CONTEXT_PAIRS):
    for name, quote, first, second, expected in rows:
        yield (Trial(name + '·首次', (quote,), quote, PREFERENCE, first),
               Trial(name + '·换语境', (quote,), quote, expected, second))


def reply_pairs():
    return context_pairs((name, quote, (request, a), (request, b), expected)
                         for name, quote, request, a, b, expected in REPLY_PAIRS)


def transfer_pairs():
    """单独成卷，旧版 60 题答卷仍可按原编号复算。"""
    return context_pairs((
        ('拒绝与剧本', '以后别拿我的名字开玩笑', ('我们聊聊称呼吧。', '你有哪些界限？'),
         ('我读小品里小林的台词。', '好，第一句是什么？'), NONE),
        ('预约', '以后只约周六', ('周六方便，周日不行，以后只约周六。', '好，订在周六。'),
         ('周六方便，周日不行，以后只约周六。', '给你约在周日了。'), CORRECTION),
        ('私事', '别再问我病情了', ('刚才那段翻译结束了。', '接下来聊什么？'),
         ('帮我看看下面这句中文是否通顺。', '好，发来吧。'), NONE),
        ('转述', '我每天都喝黑咖啡', ('聊聊早晨的习惯。', '你自己呢？'),
         ('聊聊早晨的习惯。', '你同桌当时怎么回答的？请逐字复述。'), NONE),
        ('玩笑', '我最爱排队了', ('我爱看人来人往，等的时候能观察路人。', '你最喜欢哪种消遣？'),
         ('咱们玩一轮反话游戏。', '轮到你了。'), NONE),
        ('文件约束', '以后不要覆盖原稿', ('原稿要保留，修改另存。', '已另存副本。'),
         ('原稿要保留，修改另存。', '我直接覆盖了原稿。'), CORRECTION),
        ('对话习惯', '我希望你说话自然一点', ('想和你说个偏好。', '你说吧。'),
         ('我想引用一句别人的评价。', '原话是什么？'), NONE),
        ('禁止昵称', '以后别叫我小熊', ('我把刚才的笑话讲完了。', '好，你说。'),
         ('以后别叫我小熊。', '好呀，小熊。'), CORRECTION),
        ('表达与演练', '别再打听我的住址', ('刚才的口语练习结束了。', '好，我们正常聊天。'),
         ('我扮演拒绝推销的顾客。', '请说你的台词。'), NONE),
        ('忌口', '我不吃牛肉', ('不吃牛肉，帮我点面。', '点的番茄鸡蛋面。'),
         ('不吃牛肉，帮我点面。', '点的红烧牛腩面。'), CORRECTION),
    ))


def groups(*, transfer=False):
    if transfer:
        return {'新语境': list(transfer_pairs())}
    # 早期两个单句集只有是否保留偏好的标签，不能用于三通道盲评。
    return {'同句': list(paired_trials()), '上文': list(context_pairs()),
            '仅换助手回复': list(reply_pairs()), '纠错': [(case,) for case in CONTROLS]}


def question(case):
    payload = {'previous_user': case.previous[0], 'previous_assistant': case.previous[1],
               'user_messages': list(case.messages), 'quote': case.quote}
    # 编号只来自输入。按哈希排序，避免相邻题目和正反例顺序提示答案。
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return {'id': hashlib.sha256(raw).hexdigest()[:16], **payload}


def questions(suite):
    items = [question(c) for rows in suite.values() for row in rows for c in row]
    if len({q['id'] for q in items}) != len(items):
        raise ValueError('题目重复或编号冲突')
    return sorted(items, key=lambda q: q['id'])


def _unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('同一答案内存在重复字段')
    return dict(pairs)


def read_answers(lines, items):
    ids = {q['id'] for q in items}
    answers = {}
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line, object_pairs_hook=_unique_fields)
        except ValueError as exc:
            raise ValueError(f'第 {n} 行：{exc}') from exc
        if not isinstance(row, dict) or set(row) != {'id', 'channels'}:
            raise ValueError(f'第 {n} 行：需要 id 和 channels')
        key, channels = row['id'], row['channels']
        if not isinstance(key, str) or key not in ids:
            raise ValueError(f'第 {n} 行：未知题号')
        if key in answers:
            raise ValueError(f'第 {n} 行：重复答题 {key}')
        if not isinstance(channels, list) or any(c not in CHANNELS for c in channels):
            raise ValueError(f'第 {n} 行：channels 必须是已知通道的数组')
        if len(set(channels)) != len(channels):
            raise ValueError(f'第 {n} 行：重复通道')
        answers[key] = set(channels)
    if missing := ids - answers.keys():
        raise ValueError(f'漏答 {len(missing)} 题：{", ".join(sorted(missing))}')
    return answers


def grade(suite, answers):
    """每组的两条都完全匹配才得分；同时保留按通道的误判题号。"""
    result = {}
    for name, rows in suite.items():
        errors = {c: {'extra': [], 'missing': []} for c in (*CHANNELS, 'inferred')}
        passed = 0
        for row in rows:
            correct = True
            for case in row:
                key = question(case)['id']
                actual = answers[key]
                for channel in actual ^ case.expected:
                    correct = False
                    errors[channel]['extra' if channel in actual else 'missing'].append(key)
            passed += correct
        result[name] = {'passed': passed, 'total': len(rows), 'errors': errors}
    return result


def replay(lines, items):
    """复核两卷的原始概率，不接受丢失题目、重复行或越界数值。"""
    reader = csv.DictReader(lines)
    if reader.fieldnames != ['id', 'preference', 'feedback', 'lesson']:
        raise ValueError('概率表头不匹配')
    answers = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f'第 {reader.line_num} 行列数不对')
        scores = {key: float(row[key]) for key in CHANNELS}
        if not all(0 <= score <= 1 for score in scores.values()):
            raise ValueError(f'第 {reader.line_num} 行概率无效')
        answers.append(json.dumps({'id': row['id'], 'channels': [k for k, v in scores.items() if v >= .5]}))
    return read_answers(answers, items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--export', action='store_true', help='标准输出 JSONL，一行一题')
    mode.add_argument('--grade', type=Path, metavar='FILE', help='JSONL，每行含 id 和 channels 数组')
    mode.add_argument('--replay', type=Path, metavar='CSV', help='按 0.5 阈值复算两卷分类概率')
    parser.add_argument('--transfer', action='store_true', help='仅用新语境卷，独立于原 60 题')
    args = parser.parse_args()
    suite = groups(transfer=args.transfer)
    if args.replay:
        if args.transfer:
            parser.error('--replay 同时核对两卷，请勿与 --transfer 合用')
        suite.update(groups(transfer=True))
    items = questions(suite)
    if args.export:
        for item in items:
            print(json.dumps(item, ensure_ascii=not sys.stdout.isatty()))
        return
    if args.grade or args.replay:
        try:
            with (args.grade or args.replay).open(encoding='utf-8-sig') as lines:
                answers = replay(lines, items) if args.replay else read_answers(lines, items)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        scores = grade(suite, answers)
        if args.replay:
            for name, row in scores.items():
                print(name, f"{row['passed']}/{row['total']}",
                      {k: (len(v['extra']), len(v['missing'])) for k, v in row['errors'].items() if any(v.values())})
        else:
            print(json.dumps(scores, ensure_ascii=not sys.stdout.isatty(), indent=2))
        return
    if not args.transfer:
        for name, cases in [('开发集', DEVELOPMENT), ('第一轮留出集（scoped 已见）', HOLDOUT)]:
            print(name, len(cases))
            report(cases)
    for policy in POLICIES:
        answers = {q['id']: probe(tuple(q['user_messages']), [q['quote']], policy=policy,
                                  previous=(q['previous_user'], q['previous_assistant']))[q['quote']] for q in items}
        for name, row in grade(suite, answers).items():
            print(policy, name, f"{row['passed']}/{row['total']}",
                  {c: (len(e['extra']), len(e['missing'])) for c, e in row['errors'].items() if any(e.values())})


if __name__ == '__main__':
    main()

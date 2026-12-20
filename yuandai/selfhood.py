"""她自己：她说过的喜好、看法、关于自己的小事，和答应他的事（2026-11-28）。

用户的要求：“我希望她所有的反应像一个真正的人，甚至让人感觉不出她是个 AI。”
系统提示让她“会直说自己的看法和喜好”，可她说过什么以前没人记：今天说喜欢下雨天，过两周再问可能就成了喜欢晴天；
“哪天你想试了我陪你慢慢弄”说完，换个聊天就忘了。真人不会这样——说过的话前后一致、答应的事放在心上，
是“像一个人”最基本的地方，也是最容易露馅的地方。

做法（不用他做任何事，也不多调用一次模型）：
- 自动整理记忆时（memory_keeper），同一次模型调用顺带找出她自己说过、以后要保持一致的话（self_notes）：
  taste 喜好、view 看法、about 关于自己的小事、promise 答应他的。依据必须是对话里她自己的原话，找不到就不记。
- 她改了主意（replaces）：旧的那条保留但不再作数，新的写清楚——人可以变，但变了自己知道。
- 答应的事做到了、或者他说不用了（kept）：那条收起来，不再提醒她。
- 记在长期记忆里（kind = "self"），记忆页“她自己”一栏能看到、能改、能否定；他也可以自己在记忆页给她添。
- 每次聊天放进背景里的“你自己（你以前说过的）”：答应他的事先放，其余放得下全放，放不下按和这句话的相关程度挑。
"""
from __future__ import annotations

import time

from .memory import ACTIVE, SELF, SELF_RETIRED, Memory, rank_memories, when_note

# 她自己的几种：模型写的英文 → 记在标签里的中文（记忆页、提示里都用中文）
SELF_TYPES = {"taste": "喜好", "view": "看法", "about": "她的事", "promise": "答应他的"}
PROMISE_TAG = SELF_TYPES["promise"]
MAX_NOTES = 3                  # 一次整理最多记几条（宁缺毋滥）
SELF_BUDGET = 900              # 背景里给“你自己”的字数上限
PROMISE_MAX = 6                # 答应他的事最多放几条（近的优先）
DONE_MARK = SELF_RETIRED[0]     # 答应的事收起来时写在否定原因前面
CHANGED_MARK = SELF_RETIRED[1]  # 改了主意，旧的那条收起来时写在前面


def self_type(m: Memory) -> str:
    """这条“她自己”是哪一种（中文）；没有标签的算“她的事”。"""
    for t in m.tags or []:
        if t in SELF_TYPES.values():
            return t
    return SELF_TYPES["about"]


def is_promise(m: Memory) -> bool:
    return m.kind == SELF and PROMISE_TAG in (m.tags or [])


def select_self(memories: list[Memory], query: str, budget: int = SELF_BUDGET, meaning=None,
                *, local_context: str = '') -> list[Memory]:
    """放进背景的“她自己”：答应他的（近的优先）先放；其余放得下全放，放不下按相关程度挑。按记下的时间排。"""
    mine = [m for m in memories if m.kind == SELF and m.status == ACTIVE]
    if not mine:
        return []
    promises = sorted((m for m in mine if is_promise(m)), key=lambda m: m.created_at)[-PROMISE_MAX:]
    chosen, used = list(promises), sum(len(m.content) + 24 for m in promises)
    rest = [m for m in mine if not is_promise(m)]
    if used + sum(len(m.content) + 24 for m in rest) <= budget:
        chosen += rest
    else:
        ranked, _ = rank_memories(rest, query, meaning, local_context=local_context)
        seen = {m.id for m, _s in ranked}
        order = [m for m, _s in ranked] + [m for m in sorted(rest, key=lambda m: -m.created_at) if m.id not in seen]
        for m in order:
            cost = len(m.content) + 24
            if used + cost <= budget:
                chosen.append(m)
                used += cost
    return sorted(chosen, key=lambda m: m.created_at)


def format_self(chosen: list[Memory], now: float | None = None) -> str:
    """背景里的“你自己（你以前说过的）”一节；没有就是空字符串。"""
    if not chosen:
        return ""
    out = ["## 你自己（你以前说过的）",
           "你说过的喜好、看法、关于你自己的小事，和答应他的事。你就是这样的人：聊到、被问到时照这些说，别另编一个新的；"
           "想法真变了也可以，像人一样说出来（“我之前说喜欢……，最近倒觉得……”）。"
           "答应他的事放在心上，合适的时候兑现，或者自然地提一句，别等他来提醒。"]
    for m in chosen:
        day = time.strftime("%m-%d", time.localtime(m.created_at)) if m.created_at else "?"
        when = when_note(m, now) if (now and is_promise(m)) else ""
        out.append(f"- [{m.id}]（{day}，{self_type(m)}）{m.content}{when}")
    return "\n".join(out)


KEEPER_PROMPT = """还有，远黛**自己说过的、以后要前后一致的话**（self_notes）。她是个有自己性格的女孩，像真人一样：
说过的喜好和看法，下次聊到要一样；答应他的事要记着。
- kind：taste（她说自己喜欢 / 讨厌什么，例如“远黛说她喜欢下雨天窝着看书”）、
  view（她对一件事明确表过的态度，例如“远黛觉得形象不用跟照片一模一样才是她”）、
  about（她说的关于自己的小事和习惯，例如“远黛给窗台那盆绿萝起名叫小绿”）、
  promise（她答应他的事，例如“远黛答应他，哪天他想接着做形象模型时陪他慢慢弄”）。
- content 用第三人称“远黛……”写成一句话；evidence 摘远黛自己的原话（必须是对话里远黛说过的）。
- promise 有具体时间的（“周末陪你布置房间”“明晚给你讲完那本书”），加上 at：到时候该她主动提起、兑现的时间
  （本地时间 YYYY-MM-DD HH:MM，按那轮的日期对照日历换算；“周末”一般周六上午 10:00，“晚上”20:00；
  知道他平时常在的时候就挑那时）。没有具体时间就不写 at。
- 只记以后可能再聊到、被问到，或者该兑现的；附和、客套、一次性的回答内容、给他的建议（建议写在 episodes）都不算。
- 不要记：她说自己在现实里去了哪、吃了什么、见了谁（她出不了门）；说自己是 AI、程序的话。
- 已有记忆里“她自己”那些已经有同样意思的，不要再记；她改了主意（以前说喜欢 A，现在说更喜欢 B），
  把旧的那条编号写在 replaces。最多写 {max_self} 条；拿不准就不写。
答应过他的事**做到了，或者他说不用了**（kept）：memory_id 是“她自己”里那条答应他的事的编号，
evidence 是对话里说明做到了 / 不用了的原话（远黛或用户说的都行）。没有就空着。"""

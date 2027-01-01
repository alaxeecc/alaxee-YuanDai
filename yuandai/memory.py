"""记忆系统 P1：结构化事实记忆 + 对话日志 + 关键词检索。

P1 保持简单可靠（JSONL 文件），为 P3 接入 ALAXEE Personal Intelligence
预留了 MemoryService 接口 —— 换实现不改 Agent 代码。

设计原则（对应 docs/COGNITION_AND_WORKFLOW.md 与 memory/ 中 PI 的“什么都不删”）：
- 每条记忆带来源（source）和时间戳，可追溯。
- 记忆不删除，只能被否定或纠正：/forget 把记忆标记为“已否定”（negated），
  原文和否定这件事本身都保留，只是不再作为依据注入上下文；/restore 可以撤回否定。
  每次否定/撤回都记在这条记忆的 events 里。
- 每次对话都把有效记忆（放不下时按相关程度挑选）放进系统提示，见 select_for_prompt。
- 与 PI（memory/）的规则对齐，见 docs/MEMORY.md：
  · source 区分“你亲口说的”（user_stated）和“远黛猜的”（agent_inferred），猜的只当参考；
  · 纠正 = 否定旧的 + 新增一条 replaces=旧 id，旧的照样保留；
  · 以新的为准（12-05 他定）：按改动发生的时间，不按哪边（本机 / 云端）先收到；同一条旧记忆被改成几个说法，只留最新的；
  · 你已经说明了正确答案的，远黛不能猜一个把你推翻；你只否定、没说正确的，她有新依据可以再猜；
  · evidence 保留你的原话，记忆可以追溯到来源。
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from . import memory_trial

if TYPE_CHECKING:
    from .turn_memory import TurnMemory

ACTIVE = "active"
NEGATED = "negated"
MEMORY_INTENTS = {"withdraw", "restore", "replace", "merge", "superseded", "retire", "stale"}

# 清掉不是记忆的垃圾（2026-12-05 他说：“不删除的只是记忆……记忆中如果有些无用的垃圾数据也可以清除，比如语音输入转错的，
# 一些误输入的，并非是真的记忆，不要死板”）。真的记忆照旧只能否定 / 纠正；只有这几种理由能清（云端函数也只认 junk 开头的）。
JUNK_REASONS = {"junk:asr": "语音识别转错", "junk:typo": "误输入", "junk:not_memory": "不是记忆", "junk:user": "你删的"}
# 清掉的原文在本机“最近删除”里留 30 天（只在本机、不上云端），过了 30 天彻底删掉。
# 12-05 他定的：“云端他不会去操作”，不要云端回收站；本地删的保留 30 天后彻底删除。30 天里在记忆页“最近删除”能找回。
PURGED_DAYS = 30
PURGED_MAX = 5000            # 30 天里删得再多也只留这么多条（防止文件无限长）


@dataclass
class Memory:
    content: str
    tags: list[str] = field(default_factory=list)
    source: str = "user_stated"   # user_stated（用户说的）/ agent_inferred（远黛推测）/ system
    created_at: float = 0.0
    id: str = ""
    status: str = ACTIVE          # active（可作依据）/ negated（已否定，保留但不作依据）
    events: list[dict] = field(default_factory=list)  # 否定、撤回等经过，按时间追加
    kind: str = ""                # preference（喜好/习惯）/ fact（关于你的事实）/ event（经历）/ plan（计划）/ other
    evidence: str = ""            # 依据：你的原话（自动记住、远黛记下的都有）
    via: str = "manual"           # manual（记忆页手动添加）/ agent（远黛在对话里记下）/ auto（对话结束后自动整理）
    replaces: str = ""            # 纠正了哪条旧记忆（旧记忆已否定，保留）

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "Memory":
        """兼容旧文件：缺少的字段用默认值，未知字段忽略。"""
        return cls._from_dict(json.loads(s))

    @classmethod
    def _from_dict(cls, data: dict) -> "Memory":
        if data.get("source") == "user_confirmed":  # 旧名称
            data["source"] = "user_stated"
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


class MemoryService(Protocol):
    """P3 时 ALAXEE Personal Intelligence 通过实现这个接口接入。"""

    def search(self, query: str, limit: int = 5) -> list[Memory]: ...
    def add(self, memory: Memory) -> None: ...
    def negate(self, memory_id: str, reason: str = "") -> bool: ...
    def restore(self, memory_id: str) -> bool: ...
    def list_all(self) -> list[Memory]: ...
    def list_all_readonly(self) -> list[Memory]: ...
    def get(self, memory_id: str) -> Memory | None: ...
    def add_checked(self, memory: Memory) -> Memory | None: ...
    def purge(self, memory_id: str, reason: str) -> bool: ...


KINDS = {"preference": "喜好习惯", "fact": "关于你", "event": "经历", "plan": "计划", "other": "其他",
         "lesson": "学到的", "episode": "聊过的事", "self": "她自己", "knowledge": "她在网上学会的"}
# lesson：她的结论被用户纠正后，自己总结的“以后遇到类似情况怎么做”（不是关于用户的事实，是她做事的方法）。
# 总是记为她自己总结的（agent_inferred），依据是用户纠正时的原话；学歪了用户否定即可，和其他记忆一样不删除。
LESSON = "lesson"
# episode：某一天聊过什么（她给过的建议、推荐，用户最后怎么决定的）。关于用户的事实记在别的类别里；
# 这里记的是“那次聊天”，用户回头问“你上次推荐的那本书”“我最后选了哪个”时靠它。由自动整理按聊天日期写，
# created_at 是那次聊天的时间（不是整理的时间）。不参与合并（每天一条，合了就分不清哪天了）。
EPISODE = "episode"
# self：她自己说过的喜好、看法、关于自己的小事、答应他的事（selfhood.py）。依据是她自己的原话，由自动整理写，
# 他也可以在记忆页添。不是关于用户的事：不进“关于用户的事”，也不算“远黛猜的”。
SELF = "self"
# knowledge：她自己上网时学会的真实知识（outing.py）。只由上网那一轮写，每条都过了三关（至少两个不同网站、原文对得上、
# 另一次核对），依据是原文摘录和出处网址。不是关于用户的事；学错了他在记忆页否定，和别的记忆一样。
KNOWLEDGE = "knowledge"
# 不是“关于他”的几类：选记忆、记忆考试、“远黛猜的”统计都不算它们
NOT_ABOUT_HIM = (LESSON, EPISODE, SELF, KNOWLEDGE)
# 她自己收起来的“她自己”（不是他否定的）：否定原因以这些开头
SELF_RETIRED = ("做到了或不用了：", "她后来说：")
# 远黛在对话里用 remember 能记的类别（聊过的事、她自己只由自动整理写）
TOOL_KINDS = [k for k in KINDS if k not in (EPISODE, SELF, KNOWLEDGE)]

WEEKDAYS = "一二三四五六日"


def day_label(ts: float, with_time: bool = False) -> str:
    """2026-09-03 周四（with_time 再带上 20:15）。日期都按本机时区。"""
    t = time.localtime(ts)
    s = time.strftime("%Y-%m-%d", t) + f" 周{WEEKDAYS[t.tm_wday]}"
    return s + time.strftime(" %H:%M", t) if with_time else s


def week_calendar(ts: float) -> str:
    """这周、下周每天是几号（周一算一周的开始）。放在“今天”旁边：人说“下周六”时看一眼日历，不用心算。
    记忆大考里，9 月 3 日（周四）说的“下周六”，她两次都算成了 9 月 5 日（这周六）。"""
    d = _dt.date.fromtimestamp(ts)
    monday = d - _dt.timedelta(days=d.weekday())

    def row(start: _dt.date) -> str:
        return "、".join(f"周{WEEKDAYS[i]} {(start + _dt.timedelta(days=i)).strftime('%m-%d')}" for i in range(7))
    return f"这周：{row(monday)}；下周：{row(monday + _dt.timedelta(days=7))}"


# 说法 → 从那天算起的日子。只收没有歧义的（“周六”单说可能指这周也可能指下周，不收）
_REL_DAY = {"今天": 0, "明天": 1, "后天": 2, "大后天": 3}
_REL_WEEK = re.compile(r"(下下|下|这|本)(?:周|个?星期|个?礼拜)([一二三四五六日天])")


def resolve_relative(text: str, ts: float) -> list[tuple[str, str]]:
    """text 里没有歧义的相对日期（明天、后天、下周六、这周三……）按 ts 那天换算：[(原说法, "2026-09-12"), ...]。"""
    d = _dt.date.fromtimestamp(ts)
    out: list[tuple[str, str]] = []
    for m in _REL_WEEK.finditer(text):
        weeks = {"下下": 2, "下": 1}.get(m.group(1), 0)
        day = "一二三四五六日".index(m.group(2).replace("天", "日"))
        target = d - _dt.timedelta(days=d.weekday()) + _dt.timedelta(days=7 * weeks + day)
        out.append((m.group(0), target.isoformat()))
    rest = _REL_WEEK.sub("", text)
    for word in sorted(_REL_DAY, key=len, reverse=True):
        if word in rest:
            out.append((word, (d + _dt.timedelta(days=_REL_DAY[word])).isoformat()))
            rest = rest.replace(word, "")
    return out


# ---------- 说到以前的哪天（“上周三我们聊了什么”“前天我说的那个”）----------
_CN_NUM = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_PAST_DAY = {"大前天": -3, "前天": -2, "昨天": -1, "昨晚": -1, "昨儿": -1, "今天": 0, "今晚": 0, "今早": 0}
_PAST_WEEKDAY = re.compile(r"(上上|上|这|本)(?:周|个?星期|个?礼拜)([一二三四五六日天])")
_PAST_WEEK = re.compile(r"(上上|上|这|本)(?:周|个?星期|个?礼拜)")
_PAST_MONTH = re.compile(r"(上上|上|这|本)个?月")
_DAYS_AGO = re.compile(r"([0-9]{1,2}|[一两二三四五六七八九十])\s*天(?:以)?前")
_MONTH_DAY = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})|(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号]?")
_DAY_ONLY = re.compile(r"(?<![月\d-])(\d{1,2})号(?![线楼房门机位床球码])")


def past_ranges(text: str, ts: float) -> list[tuple[_dt.date, _dt.date, str]]:
    """text 里说到的以前（或今天）的日子 → [(开始, 结束, 原说法)]，都按 ts 那天算。
    认得：今天 / 昨天 / 前天 / 大前天、上周三 / 这周一 / 上上周五、上周 / 这周、上个月 / 这个月、3 天前、9月5号 / 2026-09-05 / 5号。
    没写年份、算出来在今天以后一个月以上的，算去年；单说“5号”在今天以后的，算上个月。"""
    today = _dt.date.fromtimestamp(ts)
    monday = today - _dt.timedelta(days=today.weekday())
    out: list[tuple[_dt.date, _dt.date, str]] = []
    rest = text or ""

    def take(m) -> None:
        nonlocal rest
        rest = rest.replace(m.group(0), " ", 1)

    for m in list(_MONTH_DAY.finditer(rest)):
        year, mo, day = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), m.group(6))
        try:
            d = _dt.date(int(year or today.year), int(mo), int(day))
        except ValueError:
            continue
        if not year and (d - today).days > 31:
            d = d.replace(year=d.year - 1)
        out.append((d, d, m.group(0)))
        take(m)
    for m in list(_PAST_WEEKDAY.finditer(rest)):
        weeks = {"上上": -2, "上": -1}.get(m.group(1), 0)
        d = monday + _dt.timedelta(days=7 * weeks + "一二三四五六日".index(m.group(2).replace("天", "日")))
        out.append((d, d, m.group(0)))
        take(m)
    for m in list(_PAST_WEEK.finditer(rest)):
        weeks = {"上上": -2, "上": -1}.get(m.group(1), 0)
        start = monday + _dt.timedelta(days=7 * weeks)
        out.append((start, min(start + _dt.timedelta(days=6), today), m.group(0)))
        take(m)
    for m in list(_PAST_MONTH.finditer(rest)):
        back = {"上上": 2, "上": 1}.get(m.group(1), 0)
        y, mo = today.year, today.month - back
        while mo < 1:
            y, mo = y - 1, mo + 12
        start = _dt.date(y, mo, 1)
        nxt = _dt.date(y + (mo == 12), mo % 12 + 1, 1)
        out.append((start, min(nxt - _dt.timedelta(days=1), today), m.group(0)))
        take(m)
    for m in list(_DAYS_AGO.finditer(rest)):
        n = int(m.group(1)) if m.group(1).isdigit() else _CN_NUM[m.group(1)]
        d = today - _dt.timedelta(days=n)
        out.append((d, d, m.group(0)))
        take(m)
    for m in list(_DAY_ONLY.finditer(rest)):
        day = int(m.group(1))
        y, mo = today.year, today.month
        if day > today.day:
            y, mo = (y - 1, 12) if mo == 1 else (y, mo - 1)
        try:
            d = _dt.date(y, mo, day)
        except ValueError:
            continue
        out.append((d, d, m.group(0)))
        take(m)
    for word in sorted(_PAST_DAY, key=len, reverse=True):
        if word in rest:
            d = today + _dt.timedelta(days=_PAST_DAY[word])
            out.append((d, d, word))
            rest = rest.replace(word, " ")
    return out


def strip_dates(text: str, ts: float) -> str:
    """去掉日子的说法（找关键词时用：“上周三聊的那本书” → “聊的那本书”）。"""
    for _s, _e, word in past_ranges(text, ts):
        text = text.replace(word, " ", 1)
    return text


def in_ranges(t: float, ranges: list[tuple[_dt.date, _dt.date, str]]) -> bool:
    d = _dt.date.fromtimestamp(t)
    return any(s <= d <= e for s, e, _w in ranges)


_FULL_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})|(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号]")


def fix_relative_dates(content: str, evidence: str, ts: float) -> str:
    """自动整理写下的记忆，日期按用户原话核对一遍：原话里只有一个没有歧义的相对日期（“下周六”），
    记忆里只写了一个日期、却和日历对不上 → 改成对的；记忆里还留着“下周六”这种说法 → 换成具体日期。
    别的情况（原话里有好几个日子、记忆里写了好几个日期）不动，交给模型。"""
    found = {iso for _w, iso in resolve_relative(evidence or "", ts)}
    if len(found) != 1:
        return content
    iso = found.pop()
    y, mo, da = (int(x) for x in iso.split("-"))
    left = resolve_relative(content, ts)
    if left:                                  # 记忆里还是“下周六”：换成具体日期
        for word, _ in left:
            content = content.replace(word, f"{iso}（周{WEEKDAYS[_dt.date(y, mo, da).weekday()]}）", 1)
        return content
    dates = list(_FULL_DATE.finditer(content))
    if len(dates) != 1:
        return content
    m = dates[0]
    if m.group(1):
        if (int(m.group(2)), int(m.group(3))) == (mo, da):
            return content
        new = iso
    else:
        if (int(m.group(5)), int(m.group(6))) == (mo, da):
            return content
        new = (f"{m.group(4)}年" if m.group(4) else "") + f"{mo}月{da}" + m.group(0)[-1]
    wd = f"周{WEEKDAYS[_dt.date(y, mo, da).weekday()]}"
    content = content[:m.start()] + new + content[m.end():]
    return re.sub(r"(?<=" + re.escape(new) + r")([（(]?)周[一二三四五六日]", lambda x: x.group(1) + wd, content, count=1)


# ---------- 一条记忆的“现在是什么情况” ----------
# 存储上只有两种状态（active / negated，和云端 PI 一致）；界面和提示里按来龙去脉分成四种：
#   在用（active）
#   被合并（negated，原因是 MERGE_MARK + 新那条的编号）：几条说的是同一件事，合成了一条更完整的；内容都在新的那条里，
#       不算“你否定的”，可以在新的那条上“拆开”恢复
#   被更正（negated，有一条在用的记忆 replaces 它）：你说过“那条不对，应该是……”，新的说法替代了它
#   你否定的（其他 negated）：你说不对 / 不再适用，远黛不会再这样猜
MERGE_MARK = "合并成了 "
_MERGE_RE = re.compile(r"^合并成了 (\S+?)(?:[：:]|$)")


def merged_into(m: "Memory") -> str:
    """这条被合并进了哪条（没有被合并返回空）。"""
    if m.status == ACTIVE:
        return ""
    last = next((e for e in reversed(m.events) if e.get("action") == "negated"), None)
    hit = _MERGE_RE.match(str((last or {}).get("reason") or ""))
    return hit.group(1) if hit else ""


NEWER_MARK = "被更新的改动替代："
_NEWER_RE = re.compile(r"^被更新的改动替代[：:](\S+?)(?:[，,（(]|$)")


def newer_version(m: "Memory") -> str:
    """同一条旧记忆被改成了几个说法、这条不是最新的：最新的那条的编号（不是返回空）。"""
    if m.status == ACTIVE:
        return ""
    last = next((e for e in reversed(m.events) if e.get("action") == "negated"), None)
    hit = _NEWER_RE.match(str((last or {}).get("reason") or ""))
    return hit.group(1) if hit else ""


def stated_answer(memories: list["Memory"], m: "Memory") -> "Memory | None":
    """这条被否定以后，他有没有说过正确的是什么：顺着“谁替代了它”（更正、合并、更新的说法）往下找，
    找到一条在用的、他亲口说的，就是他的答案。只否定、没说正确的返回 None——她有新依据可以再猜。"""
    by_id = {x.id: x for x in memories}
    children: dict[str, list[str]] = {}
    for x in memories:
        if x.replaces:
            children.setdefault(x.replaces, []).append(x.id)
    seen, todo = {m.id}, [m.id]
    while todo and len(seen) < 500:
        cur = by_id.get(todo.pop(0))
        if cur is None:
            continue
        nxt = list(children.get(cur.id, []))
        nxt += [k for k in (merged_into(cur), newer_version(cur)) if k]
        for k in nxt:
            if k in seen:
                continue
            seen.add(k)
            x = by_id.get(k)
            if x is not None and x.status == ACTIVE and x.source == "user_stated":
                return x
            todo.append(k)
    return None


def event_intent(event: dict) -> str:
    """用户的选择、改写旧句、系统让位和迟到事件是不同的事。旧快照没有 intent。"""
    if 'intent' in event:
        return event['intent']
    if event.get('action') == 'restored':
        return 'restore'
    if event.get('action') != 'negated':
        return ''
    reason = str(event.get('reason') or '')
    if reason.startswith(MERGE_MARK) or reason.startswith("拆开了"):
        return 'merge'
    if reason.startswith(SELF_RETIRED) or reason.startswith((
            "她自己换掉的：", "她自己在实践中发现这条没帮上：",
            "她自己在实践中验证过了，换成了转正的那一条",
            "她自己在实践中发现这条不对：")):
        return 'retire'
    if _NEWER_RE.match(reason) or _MERGE_RE.match(reason):
        return 'superseded'
    return 'withdraw'


def _withdrawn_at(m: Memory) -> float:
    # 旧 PI 只留下 action，没有另存操作类型。更正链上的中间版本可能先被否定再添加后继，
    # 不能用“否定旧句”的时间覆盖后继；它至少能阻止早于该版本的说法重新入选。
    return max((float(e['at']) for e in m.events if event_intent(e) == 'withdraw' and e.get('at')), default=0.)


def _chosen_at(m: Memory) -> float:
    """这个说法最后一次被用户创建或明确恢复的时间；系统让位、旧事件不算用户新选择。"""
    created = float(m.created_at or 0)
    chosen = [float(e.get('at') or 0) for e in m.events if event_intent(e) == 'restore']
    return max([created] + chosen)


def settle_versions(memories: list["Memory"], new: "Memory | None" = None) -> list["Memory"]:
    """在整条更正链上比较新增、明确恢复和撤回；status 只是投影，不能单靠 active 选胜者。"""
    links = {}
    for m in memories:
        if m.id and m.replaces:
            links.setdefault(m.id, set()).add(m.replaces)
            links.setdefault(m.replaces, set()).add(m.id)
    if not links:
        return []
    by_id = {m.id: m for m in memories if m.id in links}
    parents = {m.replaces for m in memories if m.replaces}
    seen, changed = set(), []
    for key in ([new.id] if new is not None else links):
        if key in seen:
            continue
        todo, group = [key], []
        while todo:
            mid = todo.pop()
            if mid in seen:
                continue
            seen.add(mid)
            todo.extend(links.get(mid, ()))
            if mid in by_id:
                group.append(by_id[mid])
        if len(group) < 2:
            continue
        # 只把真正的选择（创建或明确恢复）与明确撤回比较。系统让位 / 旧版更正替换
        # 不是用户撤回，不能把链的另一端复活。没有意图的旧 active 只能在从未出现
        # 明确撤回时作为最新说法参与。
        intents = []
        for m in group:
            # status 是投影；只有当前有效的创建事件算当前选择。NEGATED 项只能由明确 restore 重新选择。
            if m.status == ACTIVE:
                intents.append((_chosen_at(m), 1, m.id, m))
            for e in m.events:
                intent = event_intent(e)
                if intent == 'withdraw' and 'intent' not in e and m.id in parents \
                        and not any(event_intent(prev) == 'restore' for prev in m.events if prev is not e):
                    # 旧版“更正 = 否定旧句 + 新增后继”，以及测试里的旧写法：
                    # 已有后继且从未被明确恢复过的旧句，否定事件属于让位，不是整链撤回。
                    continue
                if intent in ('withdraw', 'restore', 'retire') and e.get('at') is not None:
                    intents.append((float(e['at']), 1 if intent == 'restore' else 0, m.id,
                                    m if intent == 'restore' else None))
        latest = max(intents, key=lambda x: (x[0], x[1], x[2])) if intents else None
        if latest is None:
            continue
        at, is_active, _, winner = latest
        if not is_active:
            # 链被用户撤回了：任何旧的 active 说法都不能自己复活。
            for x in group:
                if x.status == ACTIVE:
                    x.status = NEGATED
                    changed.append(x)
            continue
        # 旧快照里可能出现同时 active 的跨代说法；仍只保留最新的明确选择。
        for x in group:
            if x is not winner and x.status == ACTIVE:
                last = next((e for e in reversed(x.events) if e.get("action") == "negated"), {})
                existing_intent = event_intent(last) if last else ""
                intent = existing_intent if existing_intent in {"replace", "merge", "retire"} else "superseded"
                x.status = NEGATED
                x.events.append({"at": at, "action": "negated", "intent": intent,
                                 "reason": last.get("reason") or NEWER_MARK + winner.id})
                changed.append(x)
    return changed


def restore_rivals(memories: list[Memory], memory_id: str) -> list[Memory]:
    """恢复原文或中间版本时，同一条更正链只能有一个有效说法。合并、相似内容不是更正关系。"""
    links: dict[str, set[str]] = {}
    for m in memories:
        if m.id and m.replaces:
            links.setdefault(m.id, set()).add(m.replaces)
            links.setdefault(m.replaces, set()).add(m.id)
    seen, todo = {memory_id}, [memory_id]
    while todo:
        for other in links.get(todo.pop(), ()):
            if other not in seen:
                seen.add(other)
                todo.append(other)
    return [m for m in memories if m.status == ACTIVE and m.id != memory_id and m.id in seen]


def version_time(m: "Memory") -> float:
    """一个说法“新”到什么时候：说的时间，或他后来把它找回来的时间（取晚的）。和云端 pi.version_time 一样。"""
    restored = [float(e.get("at") or 0) for e in m.events if event_intent(e) == 'restore']
    return max([float(m.created_at or 0)] + restored)


def is_denied(m: "Memory") -> bool:
    """你否定过的（包括被你更正的）：远黛不能再据此回答。被合并的、被更新的说法替代的不算。"""
    return m.status == NEGATED and not merged_into(m) and not newer_version(m)


def _replacement_steps(memories: list[Memory]) -> dict[str, str]:
    """从仍生效的版本回溯，保留 A → B → C 的每一跳。断链、已访问或遇到在用版本即停。"""
    by_id = {m.id: m for m in memories}
    by_replaces = {}
    for current in memories:
        if current.status != ACTIVE:
            continue
        while current.replaces in by_id and current.replaces not in by_replaces:
            previous = by_id[current.replaces]
            if previous.status == ACTIVE:
                break
            by_replaces[previous.id] = current.id
            current = previous
    return by_replaces


def describe(memories: list["Memory"]) -> dict[str, dict]:
    """每条记忆的来龙去脉：{id: {"state": active|merged|corrected|denied, "into": 新的编号, "parts": [合并来的编号]}}。"""
    by_replaces = _replacement_steps(memories)
    out: dict[str, dict] = {m.id: {"state": "active" if m.status == ACTIVE else "denied", "into": "", "parts": []}
                            for m in memories}
    for m in memories:
        if m.status == ACTIVE:
            continue
        into = merged_into(m)
        if into:
            out[m.id].update(state="merged", into=into)
            if into in out:
                out[into]["parts"].append(m.id)
        elif newer_version(m):
            out[m.id].update(state="corrected", into=newer_version(m), newer=True)   # 同一条的几个说法里不是最新的
        elif m.id in by_replaces:
            out[m.id].update(state="corrected", into=by_replaces[m.id])
    return out


def normalize(text: str) -> str:
    """比较两条记忆是不是“一字不差”：忽略空白、标点和大小写。"""
    return re.sub(r"[\s\W_]+", "", text.lower())


class DeniedGuess(ValueError):
    """远黛想猜一条推翻你说过的话的记忆。"""


# Windows 上一边替换文件（os.replace）一边有人打开读，会短暂 PermissionError（12-07 发布前测试在 Windows 上撞到：
# 自动整理正在写记忆，网页同时在读）。稍等重试，不让读记忆、存记忆因为撞上这一瞬间就失败。
def _open_retrying(path: Path, tries: int = 20):
    for attempt in range(tries):
        try:
            return open(path, "r", encoding="utf-8")
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.05)


def _replace_retrying(src: str, dst: Path, tries: int = 20) -> None:
    for attempt in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.05)


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    # 同一行内的重复字段也会使证据有歧义（json.loads 默认只留最后一个）。
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("记忆字段重复")
    return data


def _evidence_row(line: str) -> Memory:
    def timestamp(t) -> bool:
        return type(t) in (int, float) and math.isfinite(t)

    def reject_constant(value: str):
        raise ValueError(f"非标准 JSON 数值：{value}")

    data = json.loads(line, object_pairs_hook=_unique_fields, parse_constant=reject_constant)
    if not isinstance(data, dict) or not {"id", "content", "source", "created_at"} <= data.keys():
        raise ValueError("记忆缺少必要字段")
    if "status" in data and data["status"] not in (ACTIVE, NEGATED):
        raise ValueError("记忆状态无效")
    if "source" in data and data["source"] not in ("user_stated", "user_confirmed", "agent_inferred", "system"):
        raise ValueError("记忆来源无效")
    m = Memory._from_dict(data)  # 兼容旧版 user_confirmed 及后加的可选字段
    if (not isinstance(m.id, str) or not m.id.strip() or not isinstance(m.content, str) or not m.content.strip()
            or m.status not in (ACTIVE, NEGATED) or m.source not in ("user_stated", "agent_inferred", "system")
            or not timestamp(m.created_at) or not isinstance(m.kind, str) or (m.kind and m.kind not in KINDS)
            or not isinstance(m.via, str) or not m.via.strip() or not isinstance(m.evidence, str)
            or not isinstance(m.replaces, str) or not isinstance(m.events, list)
            or not isinstance(m.tags, list) or not all(isinstance(tag, str) for tag in m.tags)):
        raise ValueError("记忆字段无效")
    for event in m.events:
        if (not isinstance(event, dict) or event.get("action") not in ("negated", "restored")
                or not timestamp(event.get("at")) or not isinstance(event.get("reason", ""), str)):
            raise ValueError("记忆经过无效")
        allowed = ('restore', 'stale') if event['action'] == 'restored' else (
            'withdraw', 'replace', 'merge', 'superseded', 'retire', 'stale')
        if 'intent' in event and event['intent'] not in allowed:
            raise ValueError('记忆操作与经过不一致')
    return m


class FileMemoryService:
    """P1 本地实现：JSONL 存储 + 关键词重叠检索。"""

    cues = None      # 什么时候该想起它（memory_cues.CueIndex），Agent 挂上；没挂只按原文找

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()   # 网页、语音、自动整理可能同时写
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()

    def _load(self) -> list[Memory]:
        out = []
        with _open_retrying(self.path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(Memory.from_json(line))
                    except (json.JSONDecodeError, TypeError):
                        continue
        # 兼容已写入的旧镜像。只校正内存视图，不因查询而重写文件。
        settle_versions(out)
        return out

    def _save(self, memories: list[Memory]) -> None:
        """先写临时文件再替换，写到一半出错也不会损坏原文件。"""
        fd, tmp = tempfile.mkstemp(prefix=".facts-", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
                for m in memories:
                    f.write(m.to_json() + "\n")
                f.flush()
                os.fsync(f.fileno())
            _replace_retrying(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def search(self, query: str, limit: int = 5) -> list[Memory]:
        """关键词重叠打分：query 的词（中文按二元组切分）在记忆内容/标签里出现的次数。

        只返回有效（未被否定）的记忆，被否定的不再作为依据。
        """
        words = _tokenize(query)
        if not words:
            return []
        scored = []
        from .memory_cues import annotate
        for m in annotate(warehouse_candidates(self._load(), query), self.cues):
            if m.status != ACTIVE:
                continue
            text = _search_text(m)
            score = sum(text.count(w) for w in words)
            if score > 0:
                scored.append((score, m))
        scored.sort(key=lambda x: -x[0])
        return [m for _, m in scored[:limit]]

    def add(self, memory: Memory) -> None:
        with self._lock:
            memories = self._load()
            if not memory.id:
                memory.id = _new_id({m.id for m in memories})
            memory.created_at = memory.created_at or time.time()
            memories.append(memory)
            settle_versions(memories, memory)
            self._save(memories)

    def add_checked(self, memory: Memory) -> Memory | None:
        """远黛自己记下的（对话里记、自动整理）走这里：
        - 和一条有效记忆一字不差 → 不重复记，返回 None；
        - 远黛猜的，和你否定过的一样、而你已经说过正确的是什么 → 拒绝（DeniedGuess）；
          你只否定、没说正确的 → 可以再猜，记下就以这次猜的为准（12-05 他：“如果我没有给出正确的，只是否定，那她完全可以再猜”）；
        - 远黛猜的想替代你亲口说的那条 → 拒绝（“但如果我已经说明了，她肯定不能自己猜一个把我推翻”）。"""
        key = normalize(memory.content)
        if not key:
            return None
        with self._lock:
            memories = self._load()
            guess = memory.source != "user_stated"
            if guess and memory.replaces:
                old = next((m for m in memories if m.id == memory.replaces), None)
                if old is not None and old.source == "user_stated" and old.kind not in NOT_ABOUT_HIM \
                        and memory.kind not in NOT_ABOUT_HIM:
                    raise DeniedGuess(f"那条（{old.id}）是他亲口说的，远黛不能猜着推翻")
            for m in memories:
                if normalize(m.content) != key:
                    continue
                if m.status == ACTIVE or merged_into(m):
                    return None          # 已经记着（被合并的内容在合并后的那条里）
                if memory.kind == SELF and negation_reason(m).startswith(SELF_RETIRED):
                    continue             # 她自己收起来的（答应的事做完了、改过主意）：又说了一样的，可以再记
                if guess and memory.kind in NOT_ABOUT_HIM:     # 学到的做事方法、她自己的事：否定过的不原样再记
                    raise DeniedGuess(f"你否定过这条（{m.id}），远黛不会再这样记")
                if guess:
                    said = stated_answer(memories, m)
                    if said is not None:
                        raise DeniedGuess(f"他说过正确的是“{said.content}”（{said.id}），远黛不能猜着推翻")
            self.add(memory)
            return memory

    def get(self, memory_id: str) -> Memory | None:
        return next((m for m in self._load() if m.id == memory_id), None)

    def _set_status(self, memory_id: str, status: str, action: str, reason: str = "", *,
                    intent: str = "") -> bool:
        with self._lock:
            return self._set_status_locked(memory_id, status, action, reason, intent=intent)

    def _set_status_locked(self, memory_id: str, status: str, action: str, reason: str = "", *,
                           intent: str = '') -> bool:
        memories = self._load()
        for m in memories:
            if m.id == memory_id:
                if m.status == status and intent != 'withdraw':
                    return True  # 已经是这个状态，不重复记录
                m.status = status
                event = {"at": time.time(), "action": action}
                resolved_intent = intent or ('restore' if status == ACTIVE else '')
                if resolved_intent:
                    event['intent'] = resolved_intent
                if reason:
                    event["reason"] = reason
                m.events.append(event)
                if status == ACTIVE:
                    for x in restore_rivals(memories, m.id):
                        x.status = NEGATED
                        x.events.append({"at": event["at"], "action": "negated", "intent": "superseded", "reason": NEWER_MARK + m.id})
                settle_versions(memories)
                self._save(memories)
                return True
        return False

    def negate(self, memory_id: str, reason: str = "", *, intent: str = "") -> bool:
        """否定一条记忆：保留原文与经过，不再作为依据。找不到返回 False。"""
        return self._set_status(memory_id, NEGATED, "negated", reason, intent=intent)

    def withdraw(self, memory_id: str, reason: str = "") -> bool:
        return self._set_status(memory_id, NEGATED, "negated", reason, intent='withdraw')

    def negate_for_replacement(self, memory_id: str, reason: str) -> bool:
        with self._lock:
            return self._set_status_locked(memory_id, NEGATED, 'negated', reason, intent='replace')

    def negate_for_merge(self, memory_id: str, reason: str) -> bool:
        with self._lock:
            return self._set_status_locked(memory_id, NEGATED, 'negated', reason, intent='merge')

    def retire(self, memory_id: str, reason: str) -> bool:
        with self._lock:
            return self._set_status_locked(memory_id, NEGATED, 'negated', reason, intent='retire')

    def restore(self, memory_id: str) -> bool:
        """撤回否定：这条记忆重新作为依据。找不到返回 False。"""
        return self._set_status(memory_id, ACTIVE, "restored")

    def list_all(self) -> list[Memory]:
        return self._load()

    def list_all_readonly(self) -> list[Memory]:
        """证据查询必须读全，不能像普通读取那样略过可能包含更正或否定的坏行。"""
        out, seen = [], set()
        with self._lock, _open_retrying(self.path) as stream:
            for number, line in enumerate(stream, 1):
                try:
                    m = _evidence_row(line)
                except (ValueError, TypeError, AttributeError, OverflowError) as exc:
                    raise ValueError(f"第 {number} 条记忆损坏，无法核对依据") from exc
                if m.id in seen:
                    raise ValueError(f"第 {number} 条记忆编号重复，无法核对依据")
                seen.add(m.id)
                out.append(m)
        settle_versions(out)
        return out

    def purge(self, memory_id: str, reason: str) -> bool:
        """清掉一条不是记忆的垃圾（语音转错、误输入）：从记忆里拿掉。reason 必须是 JUNK_REASONS 里的。
        原文放进本机“最近删除”（purged.jsonl，留 PURGED_DAYS 天），不再作为记忆。找不到返回 False。"""
        if reason not in JUNK_REASONS:
            raise ValueError(f"只有不是记忆的垃圾能清：{reason}")
        with self._lock:
            memories = self._load()
            gone = next((m for m in memories if m.id == memory_id), None)
            if gone is None:
                return False
            self._save([m for m in memories if m.id != memory_id])
            note_purged(self.path.parent, gone, reason)
            return True


def _purged_path(folder: Path) -> Path:
    return Path(folder) / "purged.jsonl"


def _purged_rows(path: Path) -> list[dict]:
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    except OSError:
        return []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("memory"), dict):
            rows.append(r)
    return rows


def _purged_write(path: Path, rows: list[dict]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp, path)


def prune_purged(folder: Path, now: float | None = None) -> list[dict]:
    """“最近删除”里超过 PURGED_DAYS 天的彻底删掉（文件里也不留）。返回还留着的（旧的在前）。"""
    path = _purged_path(folder)
    rows = _purged_rows(path)
    cutoff = (now or time.time()) - PURGED_DAYS * 86400
    keep = [r for r in rows if float(r.get("at") or 0) >= cutoff][-PURGED_MAX:]
    if len(keep) != len(rows) or (path.exists() and not rows):
        try:
            _purged_write(path, keep)
        except OSError:
            pass
    return keep


def note_purged(folder: Path, m: Memory, reason: str) -> None:
    """清掉的原文放进本机“最近删除”（留 PURGED_DAYS 天）：万一她把真的记忆当成垃圾、或者他删错了，还能找回来。"""
    try:
        rows = prune_purged(folder)
        rows.append({"at": time.time(), "reason": reason, "memory": asdict(m)})
        _purged_write(_purged_path(folder), rows[-PURGED_MAX:])
    except OSError:
        pass


def recently_deleted(folder: Path) -> list[dict]:
    """记忆页“最近删除”：新的在前。每条：什么时候删的、为什么、原文、还剩几天彻底删掉。"""
    now = time.time()
    out = []
    for r in reversed(prune_purged(folder, now)):
        m = r["memory"]
        left = PURGED_DAYS - (now - float(r.get("at") or now)) / 86400
        out.append({"id": str(m.get("id") or ""), "at": float(r.get("at") or 0), "reason": str(r.get("reason") or ""),
                    "why": JUNK_REASONS.get(str(r.get("reason") or ""), ""), "content": str(m.get("content") or ""),
                    "kind": str(m.get("kind") or ""), "days_left": max(0, int(left + 0.999))})
    return out


def take_back(folder: Path, memory_id: str) -> Memory | None:
    """从“最近删除”里拿回一条（拿回来以后就不在“最近删除”里了）。用新 id 重新记下，原来的经过照留，
    再加一条“从最近删除找回”。找不到（或已经过了 30 天）返回 None。"""
    path = _purged_path(folder)
    rows = prune_purged(folder)
    hit = next((r for r in reversed(rows) if str(r["memory"].get("id") or "") == memory_id), None)
    if hit is None:
        return None
    fields = {k: v for k, v in hit["memory"].items() if k in Memory.__dataclass_fields__}
    m = Memory(**fields)
    m.id = ""
    m.status = ACTIVE
    m.events = list(m.events or []) + [{"at": time.time(), "action": "restored", "reason": "从最近删除找回"}]
    rows.remove(hit)
    _purged_write(path, rows)
    return m


def _new_id(existing: set[str]) -> str:
    base = f"m{int(time.time() * 1000)}"
    candidate, n = base, 1
    while candidate in existing:  # 同一毫秒内连续添加时避免重复 id
        candidate = f"{base}-{n}"
        n += 1
    return candidate


def _tokenize(text: str) -> list[str]:
    """粗分词：中文按二元组（bigram）切，英文/数字按整词。足够 P1 关键词检索用。"""
    text = text.lower()
    tokens: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", text):
        if re.fullmatch(r"[a-z0-9]+", run):
            if len(run) >= 2:
                tokens.append(run)
        else:
            if len(run) == 1:
                tokens.append(run)
            else:
                tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    # 去重保序
    seen, out = set(), []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


# 发给她看的文字里，把“用户”换成“他”：她看到的记忆、说明里满是“用户……”，本机的小模型就跟着叫他“用户”了。
# 引号里的（“不要叫‘用户’”）、路径里的（D:\\用户\\…）和“用户名”这类词不换。
_USER = re.compile(r"(?<![“\"'‘/\\])用户(?![”\"'’/\\]|名|协议|界面|体验|量|数|群|端|画像|ID|id|账号|帐号)")


def as_him(text: str) -> str:
    return _USER.sub("他", str(text or ""))


def format_memory_block(memories: list[Memory]) -> str:
    if not memories:
        return ""
    lines = ["[相关长期记忆]"]
    for m in memories:
        lines.append(_memory_line(m))
    lines.append("（以上记忆来自历史记录，引用前如不确定可先向用户核实）")
    return "\n".join(lines)


_YEARLY = re.compile(r"生日|纪念日|每年|周年|忌日")


_RANGE_END_DAY = re.compile(r"\s*(?:到|至|[-—~～])\s*(\d{1,2})[日号]")


def _dates_in(m: Memory) -> list[_dt.date]:
    """记忆里写的具体日期（2026-09-12、9月12日、2026年9月12号）。没写年份的按记下那年算，
    比记下的日子早一个月以上的算下一年（12 月说的“1月5日”）。"""
    made = _dt.date.fromtimestamp(m.created_at) if m.created_at else _dt.date.today()
    out = []
    for x in _FULL_DATE.finditer(m.content or ""):
        try:
            if x.group(1):
                d = _dt.date(int(x.group(1)), int(x.group(2)), int(x.group(3)))
            else:
                d = _dt.date(int(x.group(4) or made.year), int(x.group(5)), int(x.group(6)))
                if not x.group(4) and (made - d).days > 31:
                    d = d.replace(year=d.year + 1)
        except ValueError:
            continue
        out.append(d)
        # 只补紧接范围符的省月尾日；写全的跨月日期由下一次匹配处理。
        end = _RANGE_END_DAY.match(m.content, x.end())
        if end:
            try:
                last = d.replace(day=int(end[1]))
            except ValueError:
                return []  # 尾日无效或疑似跨月时，不能仅凭首日断言计划已过。
            if last < d:
                return []
            out.append(last)
    return out


def plan_date_passed(m: Memory, now: float) -> bool:
    """计划中明示的日期均已过；不代表办完了，也不据此改变长期状态。"""
    if m.kind != 'plan' or _YEARLY.search(m.content) or re.search(r'每天|每周|每月|起长期|开始长期', m.content):
        return False
    dates = _dates_in(m)
    return bool(dates and max(dates) < _dt.date.fromtimestamp(now))


def when_note(m: Memory, now: float) -> str:
    """记忆里的日子离今天多远（程序按日历算，不让模型心算）：“（就是明天）”“（还有 5 天）”“（那天已经过去 3 天）”。
    生日、纪念日这类每年都有的：“（下一次还有 N 天）”。有好几个日子的（9月12日到14日）按最后一个算。没有日子的是空字符串。"""
    if m.kind in (EPISODE, LESSON):
        return ""
    dates = _dates_in(m)
    if not dates:
        return ""
    today = _dt.date.fromtimestamp(now)
    if _YEARLY.search(m.content or "") and len(dates) == 1:
        d = dates[0]
        try:
            nxt = d.replace(year=today.year)
            if nxt < today:
                nxt = d.replace(year=today.year + 1)
        except ValueError:                                  # 2 月 29 日
            return ""
        n = (nxt - today).days
        return "（就是今天）" if n == 0 else ("（就是明天）" if n == 1 else f"（下一次还有 {n} 天）")
    n = (max(dates) - today).days
    if n == 0:
        return "（就是今天）"
    if n == 1:
        return "（就是明天）"
    if n == -1:
        return "（那天是昨天）"
    return f"（还有 {n} 天）" if n > 0 else f"（那天已经过去 {-n} 天）"


def _memory_line(m: Memory, reason: str = "", now: float | None = None) -> str:
    tags = f" #{' #'.join(m.tags)}" if m.tags else ""
    if m.kind == EPISODE:     # 聊过的事：日期带星期，方便算“上周”“那天”
        return f"- ({day_label(m.created_at) if m.created_at else '?'}){tags} {m.content}"
    ts = time.strftime("%Y-%m-%d", time.localtime(m.created_at)) if m.created_at else "?"
    kind = f"，{KINDS[m.kind]}" if m.kind in KINDS and m.kind != LESSON else ""
    origin = "，远黛猜的" if m.source == "agent_inferred" and m.kind not in (LESSON, SELF) else ""
    why = f"（用户说：{reason}）" if reason else ""
    when = when_note(m, now) if now else ""
    return f"- [{m.id}] ({ts}{kind}{origin}){tags} {m.content}{when}{why}"


PROMPT_BUDGET = 3000        # 系统提示里给记忆的字数上限（大约 80 条普通记忆）
DENIED_LIMIT = 8            # 最多列出几条“你否定过的”


# “东仓库存”指东仓，“查看仓库”和“查看持仓”没有点名。
_WAREHOUSE = re.compile(r"([\w-]{1,12}?仓)(?!库(?!存)|储|位|鼠)")
_WAREHOUSE_PREFIX = re.compile(r"^(?:请|帮我|我想|查阅|查询|查看|查|一下|汇总|统计|对比|比较|和|与|在|按)+")
_UNNAMED_WAREHOUSE = re.compile(r"(?:各|所有|全部|本|每|持|建|开|平|加|减|清|补)?仓")


def _warehouse_names(text: str) -> set[str]:
    names = set()
    for label in _WAREHOUSE.findall(text):
        name = _WAREHOUSE_PREFIX.sub("", label.rpartition("项目")[2])
        if not _UNNAMED_WAREHOUSE.fullmatch(name):
            names.add(name)
    return names


def _warehouse_scope_value(value) -> set[str] | None:
    """Normalize persisted warehouse names, rejecting malformed or unknown values."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return set()
        names = _warehouse_names(text)
        return names or None
    if isinstance(value, (list, tuple, set)):
        names: set[str] = set()
        for item in value:
            part = _warehouse_scope_value(item)
            if part is None:
                return None
            names.update(part)
        return names
    return None


def _warehouse_scope_evidence(content: str = "", evidence: str = "", persisted=None) -> set[str] | None:
    """Return one normalized scope from content, evidence, and persisted metadata.

    An empty set means the text is generic or has no warehouse scope.  ``None`` means
    the available evidence is malformed or contradictory and must be rejected.
    """
    scopes: list[set[str]] = []
    content_scope = _warehouse_names(content)
    if content_scope:
        scopes.append(content_scope)
    evidence_scope = _warehouse_names(evidence)
    if evidence_scope:
        scopes.append(evidence_scope)
    if persisted is not None:
        persisted_scope = _warehouse_scope_value(persisted)
        if persisted_scope is None or not persisted_scope:
            return None
        scopes.append(persisted_scope)
    if not scopes:
        return set()
    first = scopes[0]
    return first if all(scope == first for scope in scopes[1:]) else None


def warehouse_candidates(memories: list[Memory], query: str) -> list[Memory]:
    """只按本轮点名的仓筛选。无仓名的通用规则保留，混仓旧记录须整条在范围内。"""
    if "仓" not in query:
        return memories
    requested = _warehouse_names(query)
    if not requested:
        return memories
    return [m for m in memories
            if (scope := _warehouse_scope_evidence(m.content, m.evidence)) is not None
            and scope <= requested]


def _search_text(m: Memory) -> str:
    """按关键词找的时候在哪些字里找：原文、标签，加上后台模型补的“什么时候用得上”（memory_cues.py：
    他说“帮我填这张表”，记忆写的是“身份证号和手机号”，原文一个字不重合，补的那句里有“填表”）。"""
    return (m.content + " " + " ".join(m.tags) + " " + str(getattr(m, "_cue", "") or "")).lower()


BM25_K1 = 1.2
BM25_B = 0.75


def keyword_scores(memories: list[Memory], query: str) -> dict[str, float]:
    """关键词相关程度（BM25）：这句话的词（中文二元组、英文整词）在记忆里出现多少（tf）、
    这个词有多稀有（IDF：到处都有的“什么 / 一个”不值钱）、记忆有多长（长度归一，长记忆不靠堆字数取胜）。
    以前是裸词频——高频但烂大街的词把真正带信息的稀有词压住（12-08 CAPABILITY 缺口“BM25 prefetch”的排名部分）。
    只返回大于 0 的。"""
    words = _tokenize(query)
    if not words or not memories:
        return {}
    n = len(memories)
    # 一遍把每条记忆里各查询词的出现次数数出来（和以前一样的开销），IDF 从这里面算
    tfs: dict[str, dict[str, int]] = {}
    for m in memories:
        text = _search_text(m)
        counts = {}
        for w in words:
            tf = text.count(w)
            if tf:
                counts[w] = tf
        if counts:
            tfs[m.id] = counts
    if not tfs:
        return {}
    df = {w: sum(1 for counts in tfs.values() if w in counts) for w in words}
    avgdl = (sum(len(_search_text(m)) for m in memories) / n) or 1.0
    out: dict[str, float] = {}
    for m in memories:
        counts = tfs.get(m.id)
        if not counts:
            continue
        dl = len(_search_text(m))
        score = 0.0
        for w, tf in counts.items():
            idf = math.log(1.0 + (n - df[w] + 0.5) / (df[w] + 0.5))
            score += idf * tf * (BM25_K1 + 1.0) / (tf + BM25_K1 * (1.0 - BM25_B + BM25_B * dl / avgdl))
        if score > 0:
            out[m.id] = score
    return out


def rank_memories(memories: list[Memory], query: str, meaning=None, *, local_context: str = '',
                  min_similarity: float | None = None) -> tuple[list[tuple[Memory, float]], str]:
    """按和这句话的相关程度排序：[(记忆, 分数)]，以及用的方法（"meaning+keyword" / "keyword"）。

    有向量服务（meaning.MeaningIndex）时，关键词排名和意思排名用 RRF 融合；没有或出错时只按关键词。
    分数相同的：喜好习惯和关于你的事优先，再越新越优先。"""
    # 历史话题只扩展本地 BM25，向量接口只见本轮原话。
    kw = keyword_scores(memories, query + '\n' + local_context if local_context else query)
    sims = None
    if meaning is not None and memories and (query or "").strip():
        sims = meaning.similarities(query, [(m.id, m.content) for m in memories])
        if sims and min_similarity is not None:
            sims = {mid: score for mid, score in sims.items() if score >= min_similarity}
    if sims:
        kw_rank = sorted(kw, key=lambda k: kw[k], reverse=True)
        sem_rank = sorted(sims, key=lambda k: sims[k], reverse=True)
        from .meaning import rrf
        scores = rrf(kw_rank, sem_rank)
        method = "meaning+keyword"
    else:
        scores = {k: float(v) for k, v in kw.items()}
        method = "keyword"

    def key(m: Memory) -> tuple:
        return (scores.get(m.id, 0.0), 1 if m.kind in ("preference", "fact") else 0, m.created_at)

    ordered = sorted(memories, key=key, reverse=True)
    return [(m, scores.get(m.id, 0.0)) for m in ordered], method


def select_for_prompt(memories: list[Memory], query: str, budget: int = PROMPT_BUDGET,
                      meaning=None, core: list[Memory] | None = None, *, local_context: str = '') -> tuple[list[Memory], list[Memory]]:
    """挑出放进系统提示的记忆：(有效的, 你否定过的)。

    记忆不多时全部放进去（不会因为没对上就“想不起来”，也不用调用向量服务）；超过字数上限时，
    先放“常记着的事”（core：memory_core.CoreIndex.pick 挑好的，已经限了字数），
    剩下的字数按“和这句话的相关程度（关键词 + 意思）→ 喜好习惯和关于你的事 → 越新越优先”挑选。
    否定过的只列最近几条，用来提醒“别再这样认为/别再这样猜”；被新说法替代的（以前的情况）另算几条。"""
    trial = memory_trial.enabled("D2")
    if trial:
        memories = memory_trial.scoped(memories, query, local_context)
    active = [m for m in memories if m.status == ACTIVE]
    newer = superseded_ids(memories)
    denied_all = [m for m in memories if is_denied(m)]
    denied = sorted([m for m in denied_all if m.id not in newer][-DENIED_LIMIT:]
                    + [m for m in denied_all if m.id in newer][-DENIED_LIMIT:], key=lambda m: m.created_at)
    if trial and not re.search(r"以前|曾经|历史|旧版|旧表|更正前|原来", query):
        denied = [m for m in denied if m.id not in newer or not memory_trial.project(m.content)]
    if sum(len(m.content) + 30 for m in active) <= budget:
        return sorted(active, key=lambda m: m.created_at), denied
    live = {m.id for m in active}
    chosen = [m for m in core or [] if m.id in live]
    used = sum(len(m.content) + 30 for m in chosen)
    picked = {m.id for m in chosen}
    if trial:
        return memory_trial.pack(active, chosen, query, local_context, meaning, budget, newer), denied
    ranked, _ = rank_memories([m for m in active if m.id not in picked], query, meaning, local_context=local_context)
    for m, _score in ranked:
        cost = len(m.content) + 30
        if used + cost > budget:
            continue
        chosen.append(m)
        used += cost
    chosen.sort(key=lambda m: m.created_at)
    return chosen, denied


def negation_reason(m: Memory) -> str:
    last = next((e for e in reversed(m.events) if e.get("action") == "negated"), None)
    return (last or {}).get("reason", "")


LESSON_BUDGET = 1500        # 系统提示里给“学到的做事方法”的字数上限


def select_lessons(memories: list[Memory], query: str, budget: int = LESSON_BUDGET, meaning=None,
                   stats: dict[str, dict] | None = None, *, local_context: str = '') -> list[Memory]:
    """优先选与当前请求相关的方法。兼容旧调用的 stats 只统计入选，不能证明方法有效。"""
    lessons = [m for m in memories if m.kind == LESSON and m.status == ACTIVE]
    if memory_trial.enabled("D2"):
        lessons = memory_trial.scoped(lessons, query, local_context)
    if sum(len(m.content) + 30 for m in lessons) <= budget:
        return sorted(lessons, key=lambda m: m.created_at)
    ranked, _ = rank_memories(lessons, query, meaning, local_context=local_context)
    chosen, used = [], 0
    for m, _score in ranked:
        cost = len(m.content) + 30
        if used + cost <= budget:
            chosen.append(m)
            used += cost
    return sorted(chosen, key=lambda m: m.created_at)


EPISODE_BUDGET = 1200       # 系统提示里给“以前聊过的事”的字数上限
EPISODE_RECENT = 3          # 最近几次聊过的事总是放进去（接着上次聊）


def select_episodes(memories: list[Memory], query: str, budget: int = EPISODE_BUDGET, meaning=None,
                    now: float | None = None, *, local_context: str = '') -> list[Memory]:
    """放进系统提示的“聊过的事”：最近几次总放；这句话说到的那几天（“上周三聊了什么”，给了 now 才认）的先放；
    其余按和这句话的相关程度挑，放到字数上限为止。按时间排。"""
    eps = [m for m in memories if m.kind == EPISODE and m.status == ACTIVE]
    if memory_trial.enabled("D2"):
        eps = memory_trial.scoped(eps, query, local_context)
    eps.sort(key=lambda m: m.created_at)
    if sum(len(m.content) + 20 for m in eps) <= budget:
        return eps
    chosen = eps[-EPISODE_RECENT:]
    used = sum(len(m.content) + 20 for m in chosen)
    ranges = past_ranges(query, now) if now else []
    if ranges:
        for m in reversed(eps[:-EPISODE_RECENT]):       # 说到的日子：近的先放（“上个月”很多天时放到字数为止）
            cost = len(m.content) + 20
            if m.created_at and in_ranges(m.created_at, ranges) and used + cost <= budget:
                chosen.append(m)
                used += cost
    picked = {m.id for m in chosen}
    rest = [m for m in eps[:-EPISODE_RECENT] if m.id not in picked]
    ranked, _ = rank_memories(rest, query, meaning, local_context=local_context) if rest else ([], "")
    for m, score in ranked:
        if score <= 0:
            break
        cost = len(m.content) + 20
        if used + cost <= budget:
            chosen.append(m)
            used += cost
    return sorted(chosen, key=lambda m: m.created_at)


def superseded_ids(memories: list[Memory]) -> set[str]:
    """被一条在用的新说法替代了的旧记忆（情况变了 / 用户更正过 / 同一件事有了更新的说法）。"""
    steps = _replacement_steps(memories)
    return {m.id for m in memories if newer_version(m) or (m.id in steps and not merged_into(m))}


def stated_near(memories: list[Memory], content: str, meaning=None, limit: int = 3) -> list[Memory]:
    """他亲口说过的、和这句话说的可能是同一件事的（在用的）。远黛记一条猜测前拿来对照：和他说的冲突就不记。
    有向量服务按意思（相近度 STATED_NEAR 以上），没有就按字面重合（这句话一半以上的词在那条里）。"""
    pool = [m for m in memories if m.status == ACTIVE and m.source == "user_stated" and m.kind not in NOT_ABOUT_HIM]
    if not pool or not (content or "").strip():
        return []
    sims = None
    if meaning is not None:
        try:
            sims = meaning.similarities(content, [(m.id, m.content) for m in pool])
        except Exception:  # noqa: BLE001 — 向量服务出错就按字面
            sims = None
    if sims:
        hits = sorted((m for m in pool if sims.get(m.id, 0) >= STATED_NEAR), key=lambda m: -sims[m.id])
        return hits[:limit]
    words = set(_tokenize(content))
    if not words:
        return []
    scored = []
    for m in pool:
        mine = set(_tokenize(m.content))
        overlap = len(words & mine) / len(words)
        if overlap >= 0.5:
            scored.append((overlap, m))
    return [m for _o, m in sorted(scored, key=lambda x: -x[0])[:limit]]


STATED_NEAR = 0.62          # bge-m3：意思相近 0.66、不相干 0.42（docs/MEMORY.md 实测）


def format_memory_prompt(chosen: list[Memory], denied: list[Memory], total_active: int,
                         lessons: list[Memory] | None = None, episodes: list[Memory] | None = None,
                         total_episodes: int = 0, superseded: set[str] | None = None,
                         asks: set[str] | None = None, limits: dict[str, int] | None = None,
                         now: float | None = None, turn: TurnMemory | None = None) -> str:
    """系统提示里的“长期记忆”一节（以及“从用户的纠正里学到的”“以前聊过的事”）。

    denied 里被新说法替代的（superseded）单独列成“以前的情况”：问到以前可以照这个说，回答现在以新的为准，也不能猜着推翻新的；
    其余是用户只否定、没说正确的：不再成立；有新依据可以再猜（记成“远黛猜的”）。
    now：给了就在写了日子的记忆后面标上离今天多远（when_note）。"""
    lessons, episodes, superseded = lessons or [], episodes or [], superseded or set()
    if not chosen and not denied and not lessons and not episodes:
        return ""
    out = []
    if lessons:
        out.append("## 你从用户的纠正里学到的（做事方法）")
        out.append("以前你下的结论或做法被用户纠正后，你自己总结的。遇到类似的情况照这些做，不用提起是“学到的”；"
                   "和用户现在说的矛盾时以现在为准。")
        out += [_memory_line(m) for m in lessons]
        out.append("")
    # 喜好习惯（含对她说话方式的要求）单独放在最后、紧挨着要回答的地方：
    # 第一次真实记忆考试里，她记得“回答简短、先说结论”，开头也写了“结论：”，却还是写了 444 字。
    # asks：后台的模型判断出的“他对你的要求”（memory_core）。知道的话，要求单独放最后，别的喜好（爱吃什么、周末做什么）
    # 和关于他的事放在一起——记忆大考里混进几百条以后，“回答简短”被埋在三十几条“周末常去爬山”这类喜好中间，又写了 261 字。
    asks = asks or set()
    # 分类索引可能过期或误判，不能把推测升级成用户要求。
    stated = [m for m in chosen if m.source == "user_stated"]
    if turn is None:  # 兼容没有本轮问题的历史展示调用
        req = [m for m in stated if m.id in asks]
        prefs = req or [m for m in stated if m.kind == 'preference']
        notes = {}
    else:
        req_ids = {d.memory_id for d in turn.decisions if d.use == 'requirement'}
        pref_ids = {d.memory_id for d in turn.decisions if d.use == 'preference'}
        req = [m for m in stated if m.id in req_ids]
        prefs = req + [m for m in stated if m.id in pref_ids]
        notes = {d.memory_id: d.note() for d in turn.decisions}
        for mid in turn.related_facts:
            notes[mid] += '（原话中也提到本轮所指的名称；仅作背景，不证明已选择或授权）'
    pref_ids = {m.id for m in prefs}
    facts = [m for m in chosen if m.id not in pref_ids]
    if facts or denied:
        out.append("## 你记得的关于用户的事（长期记忆）")
    if facts:
        more = (f"（共 {total_active} 条，这里是和当前话题最相关的 {len(chosen)} 条；"
                "需要其他的用 search_memory 找）") if total_active > len(chosen) else ""
        out.append("下面是以前记下的，跨对话有效，括号里是记下的日期。自然地用上，不用每次都说“根据记忆”。"
                   "标了“远黛猜的”只当参考，不要当成用户说过的话；和用户现在说的矛盾时以现在为准。"
                   + ("后面括号里的“还有几天”“已经过去几天”是按今天算好的：过去了的计划别再说成要去做，可以问问怎么样了。" if now else "")
                   + more)
        out += [_memory_line(m, now=now) + notes.get(m.id, '') for m in facts]
    old = [m for m in denied if m.id in superseded]
    wrong = [m for m in denied if m.id not in superseded]
    if old:
        out.append("以前的情况（后来变了或更正过，上面有新的说法）：回答现在的事以新的为准，他说过的新说法不要猜着推翻；用户问起以前，可以照这些说。")
        out += [_memory_line(m) for m in old]
    if wrong:
        out.append("用户否定过下面这些（原文保留，但不再成立）：不要再据此回答。他没说正确的是什么——"
                   "以后有了新的依据可以再猜（记成“远黛猜的”），没有新依据就别原样再提。")
        out += [_memory_line(m, negation_reason(m)) for m in wrong]
    if episodes:
        if out:
            out.append("")
        more = (f"（共 {total_episodes} 次，这里是最近的和跟当前话题有关的；更早的用 search_memory 或 search_chats 找）"
                if total_episodes > len(episodes) else "")
        out.append("## 你们以前聊过的事（按日期）")
        out.append("自动整理时记下的：那天聊了什么、你给过什么建议、用户最后怎么决定的。用户提起“上次”“那天”时对照日期。"
                   "你的建议用户没说采用的，不要说成是他的打算。" + more)
        out += [_memory_line(m) for m in episodes]
    if prefs:
        if out:
            out.append("")
        out.append("## 他对你的要求（这次回答前逐条对照）" if req else "## 用户的喜好和对你的要求（这次回答前逐条对照）")
        # 12-04 他说：别给她定死规矩、写“必须”，要她自己明白怎么做才对。所以这里讲为什么，不再替他加“不要列表格”这类他没说过的话
        if turn is not None and not req:
            out.append('这些是他亲口说过的偏好。只在对象和场景相符时参考，不是每次都要执行的命令，也不代表操作授权。')
        else:
            out.append('这些是他亲口说过希望你怎么做的。只在相应情境下用，不能据此扩大授权。和这次明确要求不同的，以这次为准；'
                       '要短就真的短，别“先给结论再展开一大段”；要先说结论，就让第一句就是结论。推荐和建议避开他不喜欢、不能吃的。')
        limits = limits or {}
        for m in prefs:
            suffix = notes.get(m.id, '')
            if turn is None and m.id in limits:
                suffix = f'（照这条：这次回答 {limits[m.id]} 字以内，他这次明确要详细的除外）'
            out.append(_memory_line(m, now=now) + suffix)
    while out and out[-1] == "":
        out.pop()
    return as_him("\n".join(out))


KNOWLEDGE_LIMIT = 5
KNOWLEDGE_MIN = 0.5     # BM25 分数下限：对齐以前“出现 ≥2 次”的手紧程度（单条知识库时一次像样的稀有词命中 ≈0.3、两次 ≈0.65）


def select_knowledge(memories: list[Memory], query: str, limit: int = KNOWLEDGE_LIMIT) -> list[Memory]:
    """她在网上学会的（knowledge）：和这句话有关的几条（按关键词），没关系的不带。"""
    known = [m for m in memories if m.kind == KNOWLEDGE and m.status == ACTIVE]
    if memory_trial.enabled("D2"):
        known = memory_trial.scoped(known, query)
    if not known or not query:
        return []
    scores = keyword_scores(known, query)
    picked = sorted((m for m in known if scores.get(m.id, 0) >= KNOWLEDGE_MIN), key=lambda m: (-scores[m.id], -m.created_at))
    return picked[:limit]


def format_knowledge(known: list[Memory]) -> str:
    lines = ["## 你自己上网学会的（真实的知识，带出处）",
             "你上网时看到、至少两个不同网站都这样说、核对过的。用得上就自然地用，可以说是在网上看到的；"
             "说不准是不是过时了的，提一句是什么时候看到的；和他现在说的矛盾时以他说的为准，必要时再查。"]
    for m in known:
        ts = time.strftime("%Y-%m-%d", time.localtime(m.created_at)) if m.created_at else "?"
        src = "、".join(t.split(":", 1)[1] for t in m.tags if t.startswith("出处:"))
        lines.append(f"- [{m.id}] ({ts}{'，出处 ' + src if src else ''}) {m.content}")
    return "\n".join(lines)

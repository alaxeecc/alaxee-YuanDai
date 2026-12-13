"""做着做着该想起的记忆（顶级 Agent 第 4 条：D2 开始一件事 / D3 第一次去某个网站、用某个外部服务 / D6 交差前）。

以前她只在一个时候查记忆：他说话的那一刻（D1，`agent.memory_prompt`），按他的原话挑。可很多记忆是做到一半才用得上的——
他说“帮我把这个发出去”，记忆里是“小红书账号只能用手机号登录”“发帖前先给我看”；原话里没有“小红书”，
D1 挑不到，等她打开 xiaohongshu.com 时才对得上。动手前（D4，`precheck.py`）、出错后（D5，`obstacles.py`）已经有了，
这里补另外三个时候，查的不是他的原话，是此刻的情境：

- D2 开始一件事 / 改计划：用这件事的目标 + 计划里的要求和步骤去找“学到的做事方法”、他立过的规矩、她学会的知识；
  D1 已经放进提示的不再重复。改计划时只拿新的步骤和改的原因去找。
- D3 第一次去某个网站 / 第一次用某个外部服务：网站名（xiaohongshu、页面标题“小红书”）、服务名（cloudflare）
  在记忆里**原样出现**才算——这一步宁可漏也不要乱给（网页上什么词都有）。工具自己的经验已经写在工具说明里，不再给。
- D6 交差前（计划的步骤都做完 / 不做了的那一刻）：他这次的原话（做得久的任务才附，短的就在眼前）+ 和这件事有关的、
  他立过的规矩（按他的原话、要求、步骤、去过的网站找），请她对一遍再交差。这里不管 D1 给没给过——做得久了，开头看到的早被挤到后面去了。

都不另外问模型（零额外花费），想起来的附在那一步工具结果后面，和 D5 一样；每次最多 3 条、600 字。
挑的办法（`situational`）：查询的词在整个记忆库里越少见越算数（“用户”“的时候”这种到处都有的不算），
至少要对上两个这样的词；有向量服务时意思足够近（≥0.62）也算。没对上就什么都不附，只记一笔（没查到也是数据）。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .memory import ACTIVE, EPISODE, LESSON, SELF, STATED_NEAR, _search_text, _tokenize
from .obstacles import recall_text
from .precheck import CAUTION

MAX_ITEMS = 3
MAX_CHARS = 600
COMMON = 0.12          # 在超过这个比例的记忆里都出现的词不算数（“用户”“的时候”……）
MIN_WORDS = 2          # 至少对上几个少见的词才算相关
LONG_TASK = 6          # 做了这么多次工具调用，交差前把他的原话再摆一遍
GOAL_CHARS = 400
PROGRAM_SAID = "（这条不是他发的"     # agent.ASIDE_HEAD 的开头

D2_HEAD = "【开工前想起的】这件事可能用得上你记得的（提示里没放的）：\n{items}\n用得上就照着做；用不上不用管。"
D3_HEAD = "【第一次用到 {where}】你记得的和它有关的：\n{items}"
D6_HEAD = "【交差前对一下】{goal}{rules}\n都对得上再交差；有没做到的，回答里照实说。"

_URL = re.compile(r"https?://([^/\s\"'<>?#]+)", re.I)
_TITLE = re.compile(r"(?:Page Title|页面标题|title)\s*[:：]\s*(.+)", re.I)
_SECOND = {"com", "co", "net", "org", "gov", "edu", "ac", "or", "ne"}
_LOCAL = re.compile(r"^(?:localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|\[|[\d.]+$)")


def site_key(host: str) -> str:
    """网址的主机名 → 认得出是哪个网站的那个词：www.xiaohongshu.com → xiaohongshu；news.bbc.co.uk → bbc。本机地址 → 空。"""
    host = host.lower().split("@")[-1].split(":")[0].strip(".")
    if not host or _LOCAL.match(host):
        return ""
    parts = [p for p in host.split(".") if p]
    if len(parts) < 2:
        return parts[0] if parts and len(parts[0]) >= 3 else ""
    key = parts[-3] if len(parts) >= 3 and parts[-2] in _SECOND else parts[-2]
    return key if len(key) >= 3 else ""


def sites_in(args) -> list[tuple[str, str]]:
    """工具参数里出现的网站：[(主机名, 网站词)]。"""
    text = args if isinstance(args, str) else repr(args)
    out = []
    for host in _URL.findall(text or ""):
        key = site_key(host)
        if key and key not in {k for _h, k in out}:
            out.append((host.lower(), key))
    return out


def page_name(result: str) -> str:
    """网页结果里的页面标题，取最前面那段中文名（“小红书 - 你的生活指南” → “小红书”）。不是中文的不要（英文词太泛）。"""
    m = _TITLE.search(str(result or "")[:3000])
    if not m:
        return ""
    head = re.split(r"\s+[-|_–—]\s+|[|｜_]", m.group(1).strip())[0].strip()
    return head if 2 <= len(head) <= 12 and re.fullmatch(r"[\u4e00-\u9fff·]+", head) else ""


def situational(memories: list, query: str, meaning=None, limit: int = MAX_ITEMS) -> list:
    """按情境挑记忆：少见的词至少对上 MIN_WORDS 个，或者意思足够近。越少见的词对上越靠前。"""
    pool = [m for m in memories if getattr(m, "status", ACTIVE) == ACTIVE and str(getattr(m, "content", "")).strip()]
    words = _tokenize(query or "")
    if not pool or not words:
        return []
    texts = {m.id: _search_text(m) for m in pool}
    n = len(pool)
    weight = {}
    for w in words:
        df = sum(1 for t in texts.values() if w in t)
        if df and (df / n <= COMMON or n < 10):
            weight[w] = math.log(1 + n / df)
    scores = {}
    for m in pool:
        hit = [w for w in weight if w in texts[m.id]]
        if len(hit) >= MIN_WORDS:
            scores[m.id] = sum(weight[w] for w in hit)
    if meaning is not None:
        try:
            sims = meaning.similarities(query, [(m.id, m.content) for m in pool]) or {}
        except Exception:  # noqa: BLE001 — 向量服务不通就只按词
            sims = {}
        top = max(scores.values(), default=1.0)
        for mid, s in sims.items():
            if s >= STATED_NEAR:
                scores[mid] = max(scores.get(mid, 0.0), top * s)
    ranked = sorted((m for m in pool if m.id in scores), key=lambda m: (-scores[m.id], -m.created_at))
    return ranked[:limit]


def _rules(memories: list) -> list:
    return [m for m in memories if CAUTION.search(str(m.content))]


def _rank(m) -> int:
    """D3 一个网站名常对上十几条（cloudflare 在他的记忆里 20 多条，大多是“那天聊了什么”）：
    做事方法 → 他立的规矩 → 关于他的事 → 其余（经历）。"""
    if m.kind == LESSON:
        return 0
    if CAUTION.search(m.content):
        return 1
    return 2 if m.kind in ("fact", "preference", "plan", "knowledge") else 3


def _tool_note(m) -> bool:
    return any(str(t).startswith("tool:") for t in getattr(m, "tags", None) or [])


@dataclass
class Moments:
    """一个任务里的决策点。shown：这个任务里已经给她看过的记忆编号（D1 放进提示的 + 这里想起过的）。"""
    goal: str = ""
    shown: set = field(default_factory=set)
    steps_seen: set = field(default_factory=set)
    places: set = field(default_factory=set)          # 去过的网站、用过的外部服务（D3 只在第一次）
    names: set = field(default_factory=set)           # 去过的网页的中文名（“小红书”）：交差前对规矩时也算进情境
    delivered: bool = False

    # ----- D2：开始一件事 / 改计划
    def on_plan(self, plan, memories: list, meaning=None) -> tuple[str, dict]:
        """返回 (附在 update_plan 结果后面的话, 记账用的数据)。没有新步骤：("", {})。"""
        steps = [s["text"] for s in plan.steps]
        new = [s for s in steps if s not in self.steps_seen]
        first = not self.steps_seen
        self.steps_seen.update(steps)
        if not first and not new:
            return "", {}
        parts = ([self.goal[:GOAL_CHARS]] + list(plan.requirements) if first else [plan.reason]) + new
        query = "\n".join(p for p in parts if p)
        pool = [m for m in memories if m.id not in self.shown and not _tool_note(m)
                and (m.kind in (LESSON, "knowledge") or (m.kind not in (EPISODE, SELF) and CAUTION.search(m.content)))]
        found = situational(pool, query, meaning)
        self.shown.update(m.id for m in found)
        data = {"point": "D2", "first": first, "memories": [m.id for m in found], "query": query[:200]}
        if not found:
            return "", data
        return D2_HEAD.format(items=recall_text(found, MAX_ITEMS, MAX_CHARS)), data

    # ----- D3：第一次去某个网站 / 第一次用某个外部服务
    def on_tool(self, name: str, args, result: str, memories_fn) -> tuple[str, dict]:
        places = [(key, host) for host, key in sites_in(args)]
        if "__" in name:
            server = name.split("__", 1)[0].lower()
            if len(server) >= 3:
                places.append((server, server))
        fresh = [(k, h) for k, h in places if k not in self.places]
        if not fresh:
            return "", {}
        self.places.update(k for k, _h in fresh)
        title = page_name(result)
        if title:
            self.names.add(title)
        words = {k for k, _h in fresh} | ({title} if title else set())
        memories = memories_fn()
        found = [m for m in memories if getattr(m, "status", ACTIVE) == ACTIVE and m.id not in self.shown
                 and m.kind not in (EPISODE, SELF) and not _tool_note(m)
                 and any(w in _search_text(m) for w in words)]
        found = sorted(found, key=lambda m: (_rank(m), -m.created_at))[:MAX_ITEMS]
        self.shown.update(m.id for m in found)
        where = "、".join(sorted(words))
        data = {"point": "D3", "where": where, "memories": [m.id for m in found]}
        if not found:
            return "", data
        return D3_HEAD.format(where=where, items=recall_text(found, MAX_ITEMS, MAX_CHARS)), data

    # ----- D6：交差前
    def on_done(self, plan, memories: list, tool_calls: int, meaning=None) -> tuple[str, dict]:
        """计划的步骤都做完 / 不做了：这个任务只说一次。"""
        if self.delivered or not plan.steps or plan.open_steps():
            return "", {}
        self.delivered = True
        query = "\n".join([self.goal[:GOAL_CHARS], *plan.requirements, *(s["text"] for s in plan.steps),
                           *sorted(self.places | self.names)])
        pool = [m for m in memories if m.source == "user_stated" and m.kind not in (EPISODE, SELF, LESSON)
                and CAUTION.search(m.content)]
        rules = situational(pool, query, meaning)
        # 程序给她的提示（做自己的项目时“这条不是他发的”）不是他的原话，不摆
        long = tool_calls >= LONG_TASK and bool(self.goal.strip()) and not self.goal.startswith(PROGRAM_SAID)
        data = {"point": "D6", "memories": [m.id for m in rules], "goal": long}
        if not rules and not long:
            return "", data
        goal = f"\n他这次的原话：“{self.goal.strip()[:GOAL_CHARS]}”" if long else ""
        listed = f"\n他立过的、和这件事有关的规矩：\n{recall_text(rules, MAX_ITEMS, MAX_CHARS)}" if rules else ""
        return D6_HEAD.format(goal=goal, rules=listed), data


__all__ = ["Moments", "situational", "site_key", "sites_in", "page_name"]

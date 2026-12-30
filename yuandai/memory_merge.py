"""把说的是同一件事的几条记忆合成一条（“整理合并”）。

记忆只增不删，聊得越多条数越多，而且同一件事常常被记成好几条（“用户养了一只猫”“用户的猫叫年糕”
“年糕是英短”）。这里定期让模型把这样的几条合成一句完整的话：

- 合并后的新记忆照常可以被否定、被更正；旧的几条不删除，标记为“合并成了 新编号”（存储上是 negated，
  和云端 PI 的规则一致），不算“你否定的”，记忆页在新的那条下面能看到来历，点“拆开”原样恢复。
- 宁可不合并也不合错：每组 2–6 条、同一类、都在用；合并后的话必须保留原来每条里的数字和英文词；
  不能比原来几条加起来长太多；“你说的”只有原来几条全是你说的才算，有一条是远黛猜的就整条标“远黛猜的”。
- 先写新的再标旧的：中途断电最多多出一条重复的，不会丢内容。
- 自动整理（memory_keeper）在“在用的记忆”比上次合并时多出 AUTO_EVERY 条以后顺便做一次；记忆页也可以点“现在合并”。
"""
from __future__ import annotations

import re
from typing import Callable

from . import memory_trial
from .memory import ACTIVE, EPISODE, KINDS, LESSON, MERGE_MARK, Memory, NEGATED, as_him, merged_into, normalize
from .usage import as_purpose

MIN_GROUP, MAX_GROUP = 2, 6
MIN_KIND_SIZE = 3            # 一类里至少有几条才值得看
MAX_PER_CALL = 80            # 一次交给模型的条数上限（多了分批）
AUTO_EVERY = 12              # 在用的记忆比上次合并时多了这么多条，就自动合并一次

PROMPT = """你是远黛的记忆整理员。下面是远黛记得的关于用户的事，都属于“{kind}”这一类，每条前面方括号里是编号。
记忆多了以后，同一件事常常被分成好几条记下（重复、互相补充、说的是同一个人/物/计划）。
请找出这样的几条，把每组合成**一句**完整、自然的话（第三人称，例如“用户养了一只叫年糕的英短猫，2024 年领养”）。

规则：
- 只合并确实在说同一件事的；不相关的不要硬凑，拿不准就不合并。没有可合并的很正常。
- 合并后的话要保留组里每一条的全部信息：名字、数字、日期、地点都不能丢；不要添加原文没有的内容。
- 互相矛盾的几条（例如以前喜欢、后来说不喜欢了）不要合并。
- 每组 {min_group} 到 {max_group} 条；一条记忆只能出现在一组里。

只输出一个 JSON 对象，不要输出其他文字：
{{"groups": [{{"ids": ["编号", "编号"], "content": "合并后的一句话"}}]}}
没有可合并的就输出 {{"groups": []}}。

## 记忆
{items}"""
PROMPT = as_him(PROMPT)


def _parse(text: str) -> list[dict]:
    from .memory_keeper import _parse_json
    data = _parse_json(text)
    groups = data.get("groups")
    return [g for g in groups if isinstance(g, dict)] if isinstance(groups, list) else []


_HARD = re.compile(r"[0-9]+(?:\.[0-9]+)?|[A-Za-z][A-Za-z0-9_\-]+")


def keeps_details(parts: list[str], merged: str) -> bool:
    """原来几条里的数字、英文词，合并后的话里都要有（防止模型合并时把关键细节丢了）。"""
    low = merged.lower()
    return all(tok.lower() in low for p in parts for tok in _HARD.findall(p))


SPLIT_MARK = "拆开了"


def split_sets(memories: list[Memory]) -> list[set[str]]:
    """你拆开过的几组：这些不要再合到一起。"""
    split_ids = {m.id for m in memories if m.status == NEGATED and str(next(
        (e for e in reversed(m.events) if e.get("action") == "negated"), {}).get("reason") or "").startswith(SPLIT_MARK)}
    groups: dict[str, set[str]] = {}
    for m in memories:
        for e in m.events:
            r = str(e.get("reason") or "") if e.get("action") == "negated" else ""
            if r.startswith(MERGE_MARK):
                target = r[len(MERGE_MARK):].split("：")[0].split(":")[0].strip()
                if target in split_ids:
                    groups.setdefault(target, set()).add(m.id)
    return list(groups.values())


def check_group(group: dict, by_id: dict[str, Memory], used: set[str],
                forbidden: list[set[str]] | None = None) -> tuple[list[Memory], str] | str:
    """模型给的一组 → (要合并的记忆, 合并后的话)，不合格就返回原因。"""
    ids = group.get("ids")
    content = " ".join(str(group.get("content") or "").split())
    if not isinstance(ids, list):
        return "ids 不是列表"
    ids = list(dict.fromkeys(str(i).strip().strip("[]") for i in ids))
    if not MIN_GROUP <= len(ids) <= MAX_GROUP:
        return f"一组 {len(ids)} 条"
    olds = []
    for i in ids:
        if i in used:
            return f"{i} 出现在两组里"
        m = by_id.get(i)
        if m is None or m.status != ACTIVE:
            return f"{i} 不存在或不在用"
        olds.append(m)
    if any(len(f & set(ids)) >= 2 for f in forbidden or []):
        return "你拆开过这几条"
    if len({m.kind or "other" for m in olds}) != 1:
        return "不是同一类"
    if not content or len(content) < 4:
        return "合并后是空的"
    if len(content) > min(400, sum(len(m.content) for m in olds) + 40):
        return "合并后太长"
    if any(normalize(content) == normalize(m.content) for m in olds):
        return "合并后和其中一条一样"       # 其实是“这条包含了其他几条”，交给模型下次再看
    parts = [m.content for m in olds]
    trial = memory_trial.enabled("C3")
    details = memory_trial.without_quantities if trial else str
    if not keeps_details([details(part) for part in parts], details(content)):
        return "合并后丢了数字或名字"
    if trial:
        from .checkup import mark
        projects = {memory_trial.project(part) for part in parts}
        if memory_trial.quantity_conflict(parts, content, merging=True):
            reason = "合并的数量或对应对象有变化"
            mark(None, "memory_merge", "skipped", reason)
            return reason
        if projects != {memory_trial.project(content)} or memory_trial.conflict(parts, content):
            reason = "合并的项目、条件或否定范围冲突"
            mark(None, "memory_merge", "skipped", reason)
            return reason
        mark(None, "memory_merge", "used")
    return olds, content


def apply_group(memory, olds: list[Memory], content: str) -> Memory:
    """写入合并后的一条，再把旧的标记为“合并成了 新编号”。"""
    olds = sorted(olds, key=lambda m: m.created_at)
    tags = list(dict.fromkeys(t for m in olds for t in m.tags))[:20]
    evidence = " / ".join(dict.fromkeys(m.evidence for m in olds if m.evidence))[:800]
    all_user = all(m.source == "user_stated" for m in olds)
    new = Memory(content=content, tags=tags, source="user_stated" if all_user else "agent_inferred",
                 kind=olds[0].kind or "other", evidence=evidence, via="auto",
                 created_at=max(m.created_at for m in olds))
    memory.add(new)
    for m in olds:
        negate = getattr(memory, "negate_for_merge", None) or memory.negate
        negate(m.id, f"{MERGE_MARK}{new.id}：{content[:60]}")
    return new


def merge(memory, llm_getter: Callable[[], object], kinds: list[str] | None = None) -> dict:
    """看一遍每一类在用的记忆，把同一件事的几条合成一条。返回 {"merged": [...], "skipped": [...], "calls": n}。"""
    all_mem = memory.list_all()
    active = [m for m in all_mem if m.status == ACTIVE]
    by_id = {m.id: m for m in active}
    forbidden = split_sets(all_mem)
    out = {"merged": [], "skipped": [], "calls": 0}
    llm = None
    # 聊过的事不合并：每天一条，合了就分不清是哪天聊的。她自己的不合并：喜好、答应他的事各有用处，合了就分不清了
    for kind in kinds or [k for k in KINDS if k not in (EPISODE, "self", "knowledge")]:   # 网上学的各有出处：不合并
        items = [m for m in active if (m.kind or "other") == kind]
        if len(items) < MIN_KIND_SIZE:
            continue
        for start in range(0, len(items), MAX_PER_CALL):
            batch = items[start:start + MAX_PER_CALL]
            if len(batch) < MIN_GROUP:
                continue
            llm = llm or llm_getter()
            prompt = PROMPT.format(kind=KINDS.get(kind, "其他") + ("（远黛做事的方法）" if kind == LESSON else ""),
                                   min_group=MIN_GROUP, max_group=MAX_GROUP,
                                   items="\n".join(f"- [{m.id}] {m.content}" for m in batch))
            resp = as_purpose("整理记忆", lambda: llm.chat([{"role": "user", "content": prompt}], None))
            out["calls"] += 1
            used: set[str] = set()
            for g in _parse(resp.get("content") or ""):
                checked = check_group(g, by_id, used, forbidden)
                if isinstance(checked, str):
                    out["skipped"].append({"ids": g.get("ids"), "why": checked})
                    continue
                olds, content = checked
                new = apply_group(memory, olds, content)
                used.update(m.id for m in olds)
                for m in olds:
                    by_id.pop(m.id, None)
                out["merged"].append({"id": new.id, "content": new.content, "parts": [m.id for m in olds],
                                      "kind": new.kind})
    return out


def split(memory, memory_id: str) -> list[str]:
    """拆开一条合并出来的记忆：原来的几条恢复，合并的这条标记为否定（原因写明是拆开）。返回恢复了哪些。"""
    target = memory.get(memory_id)
    if target is None:
        raise KeyError(memory_id)
    parts = [m for m in memory.list_all() if merged_into(m) == memory_id]
    if not parts:
        raise ValueError("这条不是合并出来的")
    for m in parts:
        restore = getattr(memory, "restore", None)
        restore(m.id)
    if target.status == ACTIVE:
        negate = getattr(memory, "negate_for_merge", None) or memory.negate
        negate(memory_id, f"{SPLIT_MARK}，恢复成原来的几条")
    return [m.id for m in parts]


def due(active_count: int, last_count: int | None) -> bool:
    """要不要自动合并：从来没合并过、条数已经不少；或者比上次合并时多了 AUTO_EVERY 条。"""
    if last_count is None:
        return active_count >= AUTO_EVERY
    return active_count - last_count >= AUTO_EVERY


__all__ = ["merge", "split", "due", "check_group", "keeps_details", "NEGATED"]

"""运行账本 + 每日体检（docs/PLAN_AGENT_CORE.md 第 1、2 步，12-05 他说“做”）。

他说：“之前虽然有记忆系统，远黛根本没有真的用上；这样的漏洞我不知道还有没有，你们也未必查得出来。”
1500 多条测试只查“代码在不在”，查不出“在他电脑上到底跑没跑”。这里补的是后一半：

1. 运行账本：每个本事每次都记一笔 `cap.<名字>`——用了（used）/ 跳过（skipped，原因）/ 失败（failed，原因）。
   在任务里记进任务（跟任务记录一起到云端），任务外的记进程序记录（diagnostics）。原来“出错就悄悄退回”的地方
   （比如记忆读不出来就当没有记忆）从此都留得下痕迹。
2. 每日体检：按账本和已有的任务记录算“该用的时候用了没有”、失败多不多，每项给 正常 / 注意 / 出问题 / 数据太少。
   一天算一次，存在 数据目录/checkup/，也发到云端（checkup.daily）。开工先看它（AGENTS.md）。
   网页“她的进步”里能看到，也能当场重算。

规则里的门槛按 11-28 ~ 12-04 云端真实数据定的（见每项旁边的注释），不是拍脑袋；以后数据多了再调。
IoT-items-of-thoughts 借来的两条：只有记录算证据；数据不够时说“数据太少”，不报“正常”。
"""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable

DAY = 86400.0
OK, WARN, BAD, IDLE = "ok", "warn", "bad", "idle"
LABEL = {OK: "正常", WARN: "注意", BAD: "出问题", IDLE: "数据太少"}
# program.error 里不算错的 kind：wake=叫醒成功（给开发者数次数的），hint=网页里写给他的说明。
# 12-07 每日体检把它们数进去，4 种“新的程序出错”里 3 种是这两类（docs/decisions/0003）
NOT_ERROR_KINDS = {"wake", "hint"}
OUTCOMES = ("used", "skipped", "failed")
EVENT = "checkup.daily"
EVERY = 20 * 3600.0          # 多久体检一次（一天一次，留点余量：每天开远黛的时间不一样）
WARMUP = 120.0               # 远黛开了这么久才体检（刚开时云端同步、记忆都还没就位）


# ---------------------------------------------------------------- 1. 运行账本

def mark(run: Any, cap: str, outcome: str, why: str = "", **data) -> None:
    """记一笔：run 是任务（tasks.TaskRun）就记进任务，None 就记进程序记录。记账本身出错不往外抛。"""
    if outcome not in OUTCOMES:
        outcome = "failed"
    payload = {"outcome": outcome, **({"why": str(why)[:300]} if why else {}), **data}
    payload = {("_" + k if k in ("self", "type_", "actor") else k): v for k, v in payload.items()}   # 和 event() 的参数撞名
    try:
        if run is not None:
            run.event(f"cap.{cap}", **payload)
        else:
            from . import diagnostics
            diagnostics.event(f"cap.{cap}", **payload)
    except Exception as e:  # noqa: BLE001 — 账本坏了也不能影响她做事，但不能悄悄坏（写这个文件时就踩过一次）
        try:
            from . import diagnostics
            diagnostics.report_exc(f"运行账本 cap.{cap}", e, echo=False)
        except Exception:  # noqa: BLE001
            pass


_TOLD: dict[tuple[str, str], float] = {}
TELL_EVERY = 3600.0


def fell_back(cap: str, exc: BaseException | str, clock: Callable[[], float] = time.time) -> None:
    """原来“出错就悄悄当没有”的地方调这个：照样退回，但记一笔失败（同一个本事同一种错一小时只记一次，不刷屏）。"""
    why = exc if isinstance(exc, str) else f"{type(exc).__name__}: {str(exc)[:200]}"
    key, now = (cap, why[:80]), clock()
    if now - _TOLD.get(key, -TELL_EVERY) < TELL_EVERY:
        return
    _TOLD[key] = now
    mark(None, cap, "failed", why)


# ---------------------------------------------------------------- 2. 读记录

class Window:
    """一段时间里的任务：每个任务一组事件。stores = [(任务库, 来源)]，来源 "program" 是程序记录。"""

    def __init__(self, stores: Iterable[tuple[Any, str]], since: float, until: float):
        self.since, self.until = since, until
        self.tasks: list[dict] = []          # {"source", "meta", "events"}
        for store, source in stores:
            if store is None:
                continue
            try:
                metas = store.list(limit=0)
            except Exception:  # noqa: BLE001
                continue
            for meta in metas:
                if float(meta.get("updated") or meta.get("created") or 0) < since:
                    continue
                try:
                    evs = [e for e in store.events(meta["task_id"]) if since <= _ts(e) < until]
                except Exception:  # noqa: BLE001
                    continue
                if evs:
                    self.tasks.append({"source": source, "meta": meta, "events": evs})

    def chats(self) -> list[dict]:
        """他交给她的事（不含程序记录）：这一段里开始的。"""
        return [t for t in self.tasks if t["source"] != "program" and any(e["type"] == "task.started" for e in t["events"])]

    def events(self, type_: str | None = None, prefix: str = "") -> list[dict]:
        out = []
        for t in self.tasks:
            for e in t["events"]:
                if (type_ is None or e["type"] == type_) and e["type"].startswith(prefix):
                    out.append(e)
        return out


def _ts(e: dict) -> float:
    t = e.get("ts")
    if isinstance(t, (int, float)):
        return float(t)
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        return 0.0


def _has(task: dict, type_: str, name: str = "") -> bool:
    return any(e["type"] == type_ and (not name or (e.get("data") or {}).get("name") == name) for e in task["events"])


def _data(e: dict) -> dict:
    return e.get("data") or {}


def _pct(a: int, b: int) -> str:
    return f"{round(100 * a / b)}%" if b else "—"


# ---------------------------------------------------------------- 3. 体检项目

def item(key: str, title: str, status: str, value: str, detail: str = "", why: str = "") -> dict:
    """why：这一项查的是什么（给不常看的人一句话说明）。"""
    return {"key": key, "title": title, "status": status, "label": LABEL[status], "value": value,
            "detail": detail, "why": why}


def rate_item(key, title, bad_n, total, warn_at, bad_at, min_n, why, detail_fn=None, higher_is_bad=True) -> dict:
    if total < min_n:
        return item(key, title, IDLE, f"{bad_n}/{total}", f"不到 {min_n} 件，先不下结论", why)
    r = bad_n / total
    if higher_is_bad:
        status = BAD if r >= bad_at else WARN if r >= warn_at else OK
    else:
        status = BAD if r < bad_at else WARN if r < warn_at else OK
    return item(key, title, status, f"{_pct(bad_n, total)}（{bad_n}/{total}）", detail_fn() if detail_fn else "", why)


def check_memory_used(day: Window, active_memories: int) -> dict:
    why = "每句话开始时，有关的记忆放没放进她看的内容里。12-05 之前没人查，记忆没用上也没人知道"
    chats = day.chats()
    caps = [_data(e) for e in day.events("cap.memory")]
    failed = [c for c in caps if c.get("outcome") == "failed"]
    if failed:
        reasons = Counter(str(c.get("why") or "没写原因") for c in failed).most_common(2)
        return item("memory_used", "记忆放进对话", BAD, f"{len(failed)} 次读不出来",
                    "；".join(f"{r}（{n} 次）" for r, n in reasons), why)
    if active_memories <= 0:
        return item("memory_used", "记忆放进对话", IDLE, "还没有记忆", "", why)
    starts = [_data(e) for t in chats for e in t["events"]
              if e["type"] == "task.started" and not _data(e).get('clarification')]
    if len(starts) < 5:
        return item("memory_used", "记忆放进对话", IDLE, f"{len(starts)} 件", "不到 5 件，先不下结论", why)
    used = sum(1 for d in starts if d.get("memories"))
    avg = sum(len(d.get("memories") or []) for d in starts) / len(starts)
    # 11-29 ~ 12-04：每件都有，平均 45~56 条
    return rate_item("memory_used", "记忆放进对话", used, len(starts), 0.95, 0.8, 5, why,
                     lambda: f"平均每件放进 {avg:.0f} 条（一共 {active_memories} 条）", higher_is_bad=False)


def check_turn_memory(day: Window) -> dict:
    from .turn_semantics import FAILURES
    from .turn_memory import may_review, recorded_references
    from .turn_scope import SCOPE_NOTES

    why = '检查判断失败、范围误升、语义退回与限制依据，不把分类成功或记忆入选当成模型遵循。'
    caps = [_data(e) for e in day.events('cap.memory') if 'turn' in _data(e)]
    scoped = Counter()

    def invalid(cap):
        row = cap['turn']
        if not isinstance(row, dict) or row.get('failure') or type(row.get('limit')) is not int:
            return True
        source, limit = row.get('limit_source'), row['limit']
        if limit < 0 or bool(limit) != (source in ('default', 'current')):
            return True
        if 'reviewable' in row and row['reviewable'] is not may_review(source, row.get('depth_pending', False)):
            return True
        # 最早的账本只有判断；之后先有逐条引用（已有 scope_unknown），再新增范围小计。
        if 'scope' not in row and 'references' not in cap:
            return False
        # 新账本（带 scope）必须能按完整引用复核；缺 outcome 或字段不全不能当作旧格式放过。
        if ('outcome' in cap or 'scope' in row) and recorded_references(cap) is None:
            return True
        refs = cap.get('references')
        if not isinstance(refs, list) or any(not isinstance(ref, dict) or not isinstance(ref.get('reason', ''), str)
                                             or not isinstance(ref.get('use'), str) for ref in refs):
            return True
        tagged = [ref for ref in refs if ref.get('reason') in SCOPE_NOTES]
        if any(ref['use'] != 'verify' for ref in tagged):
            return True
        seen = Counter(ref['reason'] for ref in tagged)
        reasons = row.get('reasons', {})
        if not isinstance(reasons, dict) or {k: n for k, n in reasons.items() if k in SCOPE_NOTES} != dict(seen):
            return True
        if 'scope' in row:
            scope = row['scope']
            if not isinstance(scope, dict):
                return True
            # 新账本不能只看总数：互换两条的用途，或丢失引用，都不应通过。
            for counts, records, key in ((reasons, refs, 'reason'), (row.get('uses'), refs, 'use'),
                                         (scope.get('reasons'), tagged, 'reason'), (scope.get('use'), tagged, 'use')):
                if (not isinstance(counts, dict) or any(type(n) is not int for n in counts.values())
                        or counts != dict(Counter(ref.get(key) for ref in records))):
                    return True
        scoped.update(seen)
        return False

    bad = sum(invalid(cap) for cap in caps)
    exceptions = sum(isinstance(cap['turn'], dict) and cap['turn'].get('limit_source') == 'exception' for cap in caps)
    rows = [cap['turn'] for cap in caps]
    semantic = Counter(r.get('semantic') for r in rows if isinstance(r, dict) and isinstance(r.get('semantic'), str))
    degraded = sum(semantic[key] for key in FAILURES)
    status = BAD if bad else WARN if degraded else IDLE if len(rows) < 5 else OK
    return item('turn_memory', '本轮记忆判断', status, f'{bad}/{len(rows)} 次异常',
                f'临时放宽 {exceptions} 次；范围暂缓 {sum(scoped.values())} 条'
                f'（临时限定 {scoped["scope_temporary"]}、明确排除 {scoped["scope_excluded"]}、'
                f'范围待核 {scoped["scope_unknown"]}）；'
                f'语义采纳 {semantic["applied"]} 次、存疑 {semantic["abstained"]} 次、'
                f'退回 {degraded} 次；少于 5 次不判正常', why)


def _valid_replay(row: dict, focus: dict) -> bool:
    """回查来源按全体消息定位，和原来按角色倒数的序号互相约束。"""
    from .chats import KEEP
    from .conversation import RECENT_HIGH_MAX
    if not isinstance(row, dict):
        return False
    n, visible, proposal, choice = (row.get(k) for k in ('scanned', 'visible', 'proposal_at', 'choice_at'))
    if (not all(type(i) is int for i in (n, visible, proposal, choice))
            or not 0 <= visible <= min(n, RECENT_HIGH_MAX) or not 0 < n <= KEEP):
        return False
    outcome = row.get('outcome')
    identified = focus.get('mode') in ('selected', 'candidate')
    if outcome in ('miss', 'blocked'):
        return (not identified and not (proposal or choice or focus.get('has_label'))
                and (outcome != 'blocked' or focus.get('clarified') is True))
    if (not identified or focus.get('clarified') or not visible or not 0 <= choice < proposal <= n
            or outcome != ('earlier' if proposal > visible else 'window')):
        return False
    p, c = focus.get('proposal_back'), focus.get('choice_back')
    return (type(p) is int and 0 < p <= proposal and type(c) is int and 0 <= c <= choice
            and bool(c) == bool(choice))


def check_dialog_focus(day: Window) -> dict:
    """只检查决策证据及是否真的停下澄清，不把没有歧义当成模型答对。"""
    counts = Counter()
    failures = 0
    for task in day.chats():
        for event in task['events']:
            if event['type'] != 'cap.memory':
                continue
            turn = _data(event).get('turn')
            if not isinstance(turn, dict) or 'focus' not in turn:
                continue
            focus = turn['focus']
            if not isinstance(focus, dict):
                failures += 1
                continue
            mode = str(focus.get('mode'))
            counts[mode] += 1
            linked = turn.get('linked_facts', 0)
            if type(linked) is not int or not 0 <= linked <= 3 or (linked and mode not in ('selected', 'candidate')):
                failures += 1
            if mode in ('selected', 'candidate'):
                offset, choice = focus.get('proposal_back'), focus.get('choice_back')
                if (not focus.get('has_label') or focus.get('proposed_by') not in ('assistant', 'user')
                        or type(offset) is not int or offset < 1 or type(choice) is not int or choice < 0
                        or (mode == 'selected' and not choice and focus.get('reason') != 'explicit')
                        or (mode == 'candidate' and choice)):
                    failures += 1
            if focus.get('reason') == 'other_chat':
                counts['other_chat'] += 1
                if (mode != 'ambiguous' or focus.get('clarified') is not True or focus.get('has_label')
                        or 'replay' in focus or linked or _data(event).get('outcome') != 'skipped'):
                    failures += 1
            if 'replay' in focus:  # 无这个字段的旧记录，不推断是否回查成功。
                row = focus['replay']
                if not _valid_replay(row, focus):
                    failures += 1
                elif row['outcome'] == 'earlier':
                    counts['recovered'] += 1
                    if _has(task, 'tool.called') or not task['meta'].get('reference_only'):
                        failures += 1
                elif row['outcome'] in ('miss', 'blocked'):
                    counts['unresolved'] += 1
            if focus.get('clarified'):
                counts['clarified'] += 1
                if _has(task, 'tool.called') or _has(task, 'model.responded'):
                    failures += 1
    counts['refused'] = len(day.events('dialog_focus.blocked'))
    fallback = counts['failed'] + counts['refused']
    relevant = sum(counts[m] for m in ('selected', 'candidate', 'ambiguous', 'withdrawn', 'continued', 'switch'))
    status = BAD if failures else WARN if fallback else OK if relevant >= 5 else IDLE
    return item('dialog_focus', '跨轮指代', status, f'识别选择 {counts["selected"]} 次，澄清 {counts["clarified"]} 次',
                f'证据或执行异常 {failures} 次，退回 {fallback} 次；窗口外核实 {counts["recovered"]} 次，'
                f'回查未定 {counts["unresolved"]} 次，另段聊天待核 {counts["other_chat"]} 次，'
                f'拦下工具请求 {counts["refused"]} 次',
                '检查来源和澄清时是否动手，不代表理解准确率。')


def check_memory_learned(span: Window) -> dict:
    why = "他说过的新东西，她有没有记下来（remember）。几天一条都没有，多半是“记”这一步坏了"
    chats = span.chats()
    n = sum(1 for e in span.events("tool.called") if _data(e).get("name") == "remember")
    days = round((span.until - span.since) / DAY)
    if len(chats) < 20:
        return item("memory_learned", "新记住的", IDLE, f"{n} 条", f"{days} 天只有 {len(chats)} 件事", why)
    # 11-30 ~ 12-04：每天 4~16 条
    return item("memory_learned", "新记住的", OK if n else WARN, f"{days} 天 {n} 条", f"这几天 {len(chats)} 件事", why)


def check_recall(day: Window) -> dict:
    why = "她自己主动翻记忆、翻以前的聊天（search_memory / task_recall / search_chats）。只记录，不判对错"
    chats = day.chats()
    names = ("search_memory", "task_recall", "search_chats")
    n = sum(1 for t in chats if any(_has(t, "tool.called", x) for x in names))
    return item("recall", "主动翻记忆", OK if chats else IDLE, f"{n}/{len(chats)} 件", "", why)


def check_failed(day: Window) -> dict:
    why = "他交给她的事里，因为出错没做成的。12-02 有 28% 没做成（38/134），当时没人发现"
    chats = day.chats()
    bad = sum(1 for t in chats if _has(t, "task.failed"))
    return rate_item("tasks_failed", "没做成的", bad, len(chats), 0.05, 0.15, 10, why)


def check_abandoned(day: Window) -> dict:
    why = "等模型回答等到超时、只好放弃的。平时 10%~15%，12-02 到了 22%"
    chats = day.chats()
    bad = sum(1 for t in chats if _has(t, "model.abandoned"))
    return rate_item("model_abandoned", "模型等不到回答", bad, len(chats), 0.15, 0.25, 10, why)


def check_fallback(day: Window) -> dict:
    why = "选的模型用不了、换成备用模型的。换了能接着做，但多半说明 Key、额度或网络有问题"
    chats = day.chats()
    bad = sum(1 for t in chats if _has(t, "model.fallback"))
    return rate_item("model_fallback", "换了备用模型", bad, len(chats), 0.2, 0.4, 10, why)


def check_verified(day: Window) -> dict:
    why = "动手做了事（用了工具）的，说“做好了”之前自己检查过没有。平时 75%~86%"
    done = [t for t in day.chats() if _has(t, "tool.called") and _has(t, "task.completed")]
    ok = sum(1 for t in done if _has(t, "verification.finished"))
    return rate_item("verified", "做完自己检查", ok, len(done), 0.7, 0.5, 8, why, higher_is_bad=False)


def check_promises(day: Window) -> dict:
    why = "回答里说“我这就去做”却没动手，被拦下来的次数（answer.promise_check）。多了说明她爱嘴上答应"
    chats = day.chats()
    bad = sum(1 for t in chats if _has(t, "answer.promise_check"))
    return rate_item("promises", "嘴上答应没做", bad, len(chats), 0.08, 0.2, 10, why)


def check_errors(day: Window, before: set[str]) -> dict:
    why = "程序自己出的错（diagnostics）。新出现的错要先看"
    # kind=wake 是叫醒成功给开发者数次数的、kind=hint 是网页里写给他的说明——都不是错。
    # 12-07 体检把这两类算成“新的 4 种程序出错”里的一种，天天误报（docs/decisions/0003）
    errs = [d for d in (_data(e) for e in day.events("program.error"))
            if str(d.get("kind") or "error") not in NOT_ERROR_KINDS]
    sigs = {str(d.get("sig") or "") for d in errs}
    new = [d for d in errs if str(d.get("sig") or "") not in before]
    first = Counter(str(d.get("where") or "") for d in new).most_common(3)
    status = WARN if new else OK
    return item("program_errors", "程序出错", status, f"{len(sigs)} 种（新的 {len({d.get('sig') for d in new})} 种）",
                "；".join(f"{w}（{n}）" for w, n in first), why)


def check_caps(day: Window) -> dict:
    why = "运行账本里所有“失败”的记录（cap.*）。原来这些失败会悄悄退回、谁都看不到"
    caps = day.events(prefix="cap.")
    failed = [e for e in caps if _data(e).get("outcome") == "failed"]
    if not caps:
        return item("caps_failed", "本事失败", IDLE, "还没有记录", "这一版以前没有运行账本", why)
    by = Counter(e["type"][4:] for e in failed).most_common(4)
    status = BAD if len(failed) > max(3, 0.2 * len(caps)) else WARN if failed else OK
    return item("caps_failed", "本事失败", status, f"{len(failed)}/{len(caps)} 次",
                "；".join(f"{k}（{n}）" for k, n in by), why)


def check_evolve(span: Window) -> dict:
    why = "她自己复盘、学东西（evolve.studied）。几天一次都没有，说明“自己进化”没在跑"
    n = len(span.events("evolve.studied"))
    days = round((span.until - span.since) / DAY)
    if not span.chats():
        return item("evolve", "自己进化", IDLE, f"{n} 次", f"{days} 天没有做事", why)
    return item("evolve", "自己进化", OK if n else WARN, f"{days} 天 {n} 次", "", why)


def check_sync(sync: dict | None, now: float) -> dict:
    why = "记忆、任务记录、设置有没有存进他的云端账号。断了的话换电脑就找不回来，开发者也看不到问题"
    sync = sync or {}
    signed_in = sync.get('signed_in')
    pending = int(sync.get("pending") or 0)
    if not signed_in and not sync.get('active') and pending >= 0:
        return item("cloud_sync", "云端同步", IDLE, "没登录", "", why)
    unsent = int(sync.get("tasks_unsent") or 0)
    # 负数是读取失败的哨兵，不是积压量。退出账号不代表本地待发队列已经恢复。
    tasks = f'没发出去的任务 {unsent} 件' if unsent > 0 else ''
    if pending < 0:
        detail = '记忆同步队列不可读，待发数量未知' + (f'；{tasks}' if tasks else '')
        return item('cloud_sync', '云端同步', BAD, '队列不可读' if signed_in else '没登录', detail, why)
    if not signed_in:
        return item('cloud_sync', '云端同步', IDLE, '没登录', tasks, why)
    last = float(sync.get("last_sync") or 0)
    age = now - last if last else None
    err = str(sync.get("last_error") or "")
    if age is None or age > DAY:
        status = BAD
    elif age > 3600 or unsent > 50 or pending > 20:
        status = WARN
    else:
        status = OK
    value = "从没成功过" if age is None else f"{int(age // 60)} 分钟前" if age < 3600 else f"{age / 3600:.0f} 小时前"
    bits = [tasks, f"没发出去的记忆改动 {pending} 条" if pending else "",
            f"上次出错：{err[:120]}" if err else ""]
    return item("cloud_sync", "云端同步", status, value, "；".join(b for b in bits if b), why)


def check_stages(day: Window) -> dict:
    why = ("内核六段（理解 → 取记忆 → 计划 → 执行 → 自检 → 汇报）每个任务一本账（core.stages）。"
           "哪一段常常出错 / 一直没走到，这里先变色")
    rows = [(_data(e).get("stages") or {}) for e in day.events("core.stages")]
    if not rows:
        return item("core_stages", "内核六段", IDLE, "还没有记录", "这一版以前没有分段账", why)
    from .core.stages import ACT, RECALL, REPORT, STAGES, UNDERSTAND, WORD
    failed = Counter(s for r in rows for s in STAGES if (r.get(s) or {}).get("outcome") == "failed")
    missing = Counter(s for r in rows for s in (UNDERSTAND, RECALL, ACT, REPORT) if (r.get(s) or {}).get("outcome") == "none")
    worst = max(failed.values(), default=0)
    if len(rows) >= 10 and (worst >= 0.2 * len(rows) or missing):
        status = BAD
    elif failed or missing:
        status = WARN
    else:
        status = OK
    bits = [f"{WORD[k]}出错 {n}" for k, n in failed.most_common()] + [f"{WORD[k]}没走到 {n}" for k, n in missing.most_common()]
    ms = {s: sorted(int((r.get(s) or {}).get("ms") or 0) for r in rows) for s in STAGES}
    slow = max(STAGES, key=lambda s: ms[s][len(ms[s]) // 2])
    bits.append(f"最花时间：{WORD[slow]}（中位 {ms[slow][len(ms[slow]) // 2] / 1000:.1f} 秒）")
    return item("core_stages", "内核六段", status, f"{len(rows)} 件", "；".join(bits), why)


def check_exam(span: Window) -> dict:
    why = ("记忆考试自己考（exam_auto）：考成了发 exam.memory，没考成发 exam.skipped 说原因。"
           "12-07 查出 30 天一次都没考成、发版关卡一直空放")
    done = span.events("exam.memory")
    skipped = span.events("exam.skipped")
    if done:
        d = _data(done[-1])
        return item("exam", "自己考试", OK, f"{d.get('passed')}/{d.get('valid')}", f"{d.get('release') or d.get('version') or ''}", why)
    if skipped:
        reasons = Counter(str(_data(e).get("reason") or "") for e in skipped).most_common(3)
        return item("exam", "自己考试", WARN, "3 天没考成", "；".join(f"{r}（{n}）" for r, n in reasons), why)
    return item("exam", "自己考试", IDLE, "没有记录", "", why)


def check_core_exam(result: dict | None) -> dict | None:
    why = "内核每段自己的小考（core/exams.py，走真实的循环、模型换成剧本），在他电脑上一天考一次"
    if not result:
        return None
    bad = [f"{v['name']} {v['passed']}/{v['total']}" for v in (result.get("stages") or {}).values() if v["passed"] < v["total"]]
    detail = "；".join(f"{f['title']}：{f['why'][:80]}" for v in (result.get("stages") or {}).values() for f in v["failed"])[:400]
    return item("core_exam", "内核小考", BAD if bad else OK, f"{result.get('passed')}/{result.get('total')}",
                detail or f"{result.get('seconds')} 秒", why)


# ---------------------------------------------------------------- 4. 体检

def run_checks(stores: list[tuple[Any, str]], now: float, active_memories: int = 0,
               sync: dict | None = None, core_exam: dict | None = None) -> dict:
    day = Window(stores, now - DAY, now + 60)
    span = Window(stores, now - 3 * DAY, now + 60)
    before = {str(_data(e).get("sig") or "") for e in Window(stores, now - 8 * DAY, now - DAY).events("program.error")}
    items = [
        check_memory_used(day, active_memories),
        check_turn_memory(day),
        check_dialog_focus(day),
        check_memory_learned(span),
        check_recall(day),
        check_failed(day),
        check_abandoned(day),
        check_fallback(day),
        check_verified(day),
        check_promises(day),
        check_caps(day),
        check_errors(day, before),
        check_evolve(span),
        check_sync(sync, now),
        check_stages(day),
        check_exam(span),
    ]
    extra = check_core_exam(core_exam)
    if extra:
        items.append(extra)
    counts = Counter(i["status"] for i in items)
    overall = BAD if counts[BAD] else WARN if counts[WARN] else OK if counts[OK] else IDLE
    return {"at": now, "overall": overall, "label": LABEL[overall], "counts": dict(counts),
            "tasks": len(day.chats()), "items": items}


def summary(report: dict) -> str:
    """一句话：发云端、给开发者看。"""
    bad = [i for i in report["items"] if i["status"] in (BAD, WARN)]
    if not bad:
        return f"{report['label']}：最近一天 {report['tasks']} 件事"
    return "；".join(f"{i['title']}{i['label']}（{i['value']}）" for i in bad)


class HealthWatch:
    """一天体检一次：存 数据目录/checkup/YYYY-MM-DD.json（留 30 天）+ 发云端。"""

    KEEP = 30

    def __init__(self, root: Path, stores: Callable[[], list[tuple[Any, str]]],
                 memories: Callable[[], int], sync: Callable[[], dict | None], clock: Callable[[], float] = time.time,
                 exam: Callable[[], dict] | None = None):
        self.root = Path(root)
        self.stores, self.memories, self.sync, self.clock = stores, memories, sync, clock
        self.exam = exam
        self.started = clock()
        self._lock = threading.RLock()

    def _last_file(self) -> Path:
        return self.root / "last.json"

    def latest(self) -> dict | None:
        try:
            return json.loads(self._last_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def due(self) -> bool:
        now = self.clock()
        if now - self.started < WARMUP:
            return False
        last = self.latest()
        return not last or now - float(last.get("at") or 0) >= EVERY

    def run(self, ship: bool = True) -> dict:
        with self._lock:
            now = self.clock()
            try:
                mems = int(self.memories() or 0)
            except Exception:  # noqa: BLE001
                mems = 0
            try:
                sync = self.sync()
            except Exception:  # noqa: BLE001
                sync = None
            core_exam = None
            if self.exam is not None:
                try:
                    core_exam = self.exam()
                except Exception as e:  # noqa: BLE001 — 考试本身坏了：记成一道没过，不拖垮体检
                    core_exam = {"passed": 0, "total": 1, "seconds": 0, "stages": {"_": {
                        "name": "小考", "passed": 0, "total": 1,
                        "failed": [{"id": "_", "title": "考不起来", "why": f"{type(e).__name__}: {e}"}]}}}
            report = run_checks(self.stores(), now, mems, sync, core_exam)
            self.root.mkdir(parents=True, exist_ok=True)
            text = json.dumps(report, ensure_ascii=False, indent=1)
            day = time.strftime("%Y-%m-%d", time.localtime(now))
            from .config import _atomic_write
            _atomic_write(self.root / f"{day}.json", lambda f: f.write(text))
            _atomic_write(self._last_file(), lambda f: f.write(text))
            for old in sorted(self.root.glob("20*.json"))[:-self.KEEP]:
                try:
                    old.unlink()
                except OSError:
                    pass
            if ship:
                from . import diagnostics
                diagnostics.event(EVENT, overall=report["overall"], summary=summary(report)[:500],
                                  tasks=report["tasks"],
                                  items=[{k: i[k] for k in ("key", "status", "value", "detail")} for i in report["items"]])
            return report

    def latest_or_run(self) -> dict:
        """只在没有报告时做一次；并发首次读取共享同一份结果。"""
        with self._lock:
            report = self.latest()
            return report if report is not None else self.run(False)

    def tick(self) -> dict | None:
        """后台每隔几秒调一次：在锁内重新判断，避免并发重复上传。"""
        with self._lock:
            if not self.due():
                return None
            return self.run()


def for_state(st, root: Path) -> "HealthWatch":
    """server.AppState 用的：看他交给她的事 + 程序记录（出错、她自己进化、任务外的运行账本）。"""
    def stores():
        return [(st.tasks, ""), (st.problems.store if st.problems is not None else None, "program")]

    def memories():
        from .memory import NOT_ABOUT_HIM
        if st.memory is None:
            return 0
        return sum(1 for m in st.memory.list_all() if m.status == "active" and m.kind not in NOT_ABOUT_HIM)

    def sync():
        return st.pi.status(lambda x: "") if st.pi is not None else None

    def exam():
        from .core import exams
        out = exams.run()
        out.pop("results", None)
        return out
    return HealthWatch(root, stores, memories, sync, exam=exam)


__all__ = ["mark", "fell_back", "run_checks", "summary", "HealthWatch", "for_state", "Window", "OK", "WARN", "BAD", "IDLE", "EVENT"]

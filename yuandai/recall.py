"""翻原文（2026-12-04，他：“原文明明存着，她自己却读不到——千万要杜绝”）。

为什么要有它：任务做长了，发给模型的那一份必须变短（context.py 剪中间、把较早的步骤收成摘要），不然又慢又贵、
最后超出模型能读的长度。变短本身一定有损失；**要做到的是“眼前少了，但原文一个字不丢，而且她一定找得到”**：

- 任务记录（checkpoint.json）里一直是完整的消息；她每一步的工具结果都有一个**步号**（这次任务里第几个工具结果）。
- 剪短、收成摘要的地方都写着步号和原文多长，“用 task_recall 取回原文”——不用重新上网读（网页可能变了、也要花钱）。
- task_recall(step=n)：一字不差取回第 n 步的原文，长的分段读（offset）。
- task_recall(query=…)：在这次任务读过的所有原文里找（几个词用空格分开；中文转述也能对上：按两字片段的重合度）。
  这次任务里没有，会接着找以前做过的任务（她上周读过的 README、网页），给出是哪个任务、第几步，再用 task=… 取回。
- 检查员（verify.py）用同一套“按意思找原文”的办法：回答里的中文转述，能在被截掉的那部分原文里对上的段落，
  一起放进证据；检查员说“看不到依据”的，程序先去原文里找，找到了让它对着原文重判（不再冤枉她）。

这一切都不调用模型、不建索引：一个任务的原文就几万到几十万字，直接扫一遍几毫秒。
"""
from __future__ import annotations

import json
import re
import time
from contextvars import ContextVar
from typing import NamedTuple

from .memory import _warehouse_names, _warehouse_scope_evidence, _warehouse_scope_value

RECALL_TOOL = "task_recall"
CHUNK = 6000            # 一次取回最多多少字
HITS = 8                # 一次找最多给几处
SNIP = 320              # 每处给多少字
EARLIER_TASKS = 80      # 往前最多翻多少个任务
MIN_COVER = 0.5         # 按意思找：问的话里的两字片段至少有这么多出现在同一段里才算对上
PIECE = 420             # 原文切成这么长左右的段（按行切，不切断一行）

_KEEP = re.compile(r"[0-9A-Za-z\u3400-\u9fff]+")


_NUM = str.maketrans("零〇一二两三四五六七八九", "001223456789")


def _norm(s: str) -> str:
    """只留字母、数字、汉字；中文数字和阿拉伯数字当成一样（“七天”对得上“7 天”）。"""
    return "".join(_KEEP.findall(str(s or "").lower())).translate(_NUM)


def grams(s: str) -> set[str]:
    t = _norm(s)
    if len(t) < 2:
        return {t} if t else set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def pieces(text: str, size: int = PIECE) -> list[tuple[int, str]]:
    """原文 → [(起始位置, 一段)]，按行攒到 size 左右。"""
    out: list[tuple[int, str]] = []
    start, buf, pos = 0, [], 0
    for line in str(text or "").splitlines(keepends=True):
        if buf and sum(len(x) for x in buf) + len(line) > size:
            out.append((start, "".join(buf)))
            start, buf = pos, []
        if len(line) > size * 2:                      # 一行特别长（压成一行的网页）：硬切
            for i in range(0, len(line), size):
                out.append((pos + i, line[i:i + size]))
            pos += len(line)
            start = pos
            continue
        buf.append(line)
        pos += len(line)
    if buf:
        out.append((start, "".join(buf)))
    return out


def best_passages(text: str, query: str, limit: int = 2, min_cover: float = MIN_COVER,
                  skip_before: int = 0) -> list[tuple[float, int, str]]:
    """在 text 里找和 query 意思最贴的几段：[(重合度, 起始位置, 那段)]。先看原样出现，再看两字片段重合度。"""
    q = str(query or "").strip()
    if not q:
        return []
    low = str(text or "").lower()
    i = low.find(q.lower(), skip_before)
    if i >= 0 and len(q) >= 2:
        a = max(skip_before, i - SNIP // 3)
        return [(1.0, a, text[a:a + max(SNIP, len(q) + SNIP // 2)])]
    qg = grams(q)
    if len(qg) < 3:
        return []
    scored = []
    for start, piece in pieces(text):
        if start + len(piece) <= skip_before:
            continue
        cover = len(qg & grams(piece)) / len(qg)
        if cover >= min_cover:
            scored.append((round(cover, 2), start, piece))
    scored.sort(key=lambda x: -x[0])
    return scored[:limit]


# ---------- 这次任务里的步号 ----------

def steps(messages: list[dict]) -> list[dict]:
    """这次任务的每个工具结果：[{n, id, name, args, content, index}]，n 从 1 开始，按出现顺序（剪短、收摘要都用同一个号）。"""
    calls: dict[str, tuple[str, dict]] = {}
    out: list[dict] = []
    for i, m in enumerate(messages):
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                raw = fn.get("arguments") if fn else tc.get("arguments")
                try:
                    args = raw if isinstance(raw, dict) else json.loads(raw or "{}")
                except (TypeError, ValueError):
                    args = {}
                calls[str(tc.get("id") or "")] = (str(fn.get("name") or tc.get("name") or ""),
                                                  args if isinstance(args, dict) else {})
        elif m.get("role") == "tool":
            cid = str(m.get("tool_call_id") or "")
            name, args = calls.get(cid, ("", {}))
            item = {"n": len(out) + 1, "id": cid, "name": name, "args": args,
                    "content": str(m.get("content") or ""), "index": i}
            for key in ("_warehouse", "_recall"):
                if key in m:
                    item[key] = m[key]
            out.append(item)
    return out


def step_numbers(messages: list[dict]) -> dict[int, int]:
    """消息下标 → 步号（给 context.py 在剪短、收摘要时写上）。"""
    return {s["index"]: s["n"] for s in steps(messages)}


def _label(s: dict) -> str:
    bits = []
    for k, v in list((s.get("args") or {}).items())[:3]:
        v = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        v = " ".join(v.split())
        bits.append(f"{k}={v[:70]}{'…' if len(v) > 70 else ''}")
    return f"{s.get('name') or '工具'}({', '.join(bits)})"


def _read(s: dict, offset: int, where: str) -> str:
    c = s["content"]
    offset = max(0, min(int(offset or 0), len(c)))
    part = c[offset: offset + CHUNK]
    end = offset + len(part)
    head = f"【{where}第 {s['n']} 步 {_label(s)} 的原文，一字未改；共 {len(c)} 字，这里是第 {offset}–{end} 字】\n"
    more = (f"\n【还有 {len(c) - end} 字没读：task_recall 带上同样的 step"
            f"{'' if where == '这次任务' else ' 和 task'}、offset={end} 接着读】") if end < len(c) else "\n【到头了】"
    return head + part + more


class _Hit(NamedTuple):
    score: float
    line: str
    source: dict


def _hits(items: list[dict], terms: list[str], where: str, task: str, *, current: bool = False) -> list[_Hit]:
    """在一组步骤的原文里找：几个词都在同一段里的排前面；一个都原样找不到时按意思（两字片段）找。"""
    found: list[_Hit] = []
    for s in items:
        if s["name"] == RECALL_TOOL or not s["content"]:
            continue
        scope = _original_scope(s)
        if scope is None:
            continue
        source = {"task": task, "step": s["n"], "warehouses": sorted(scope)}
        ref = f"step={s['n']}" + (f", task={task}" if not current else "")
        c = s["content"]
        low = c.lower()
        exact = [t for t in terms if t.lower() in low]
        if exact:
            for start, piece in pieces(c):
                pl = piece.lower()
                got = [t for t in terms if t.lower() in pl]
                if not got:
                    continue
                k = pl.find(got[0].lower())
                a = max(0, k - SNIP // 3)
                snip = " ".join(piece[a:a + SNIP].split())
                miss = [t for t in terms if t not in got]
                tag = f"（没中：{'、'.join(miss)}）" if miss else ""
                line = f"- {where}第 {s['n']} 步 {_label(s)}，第 {start + a} 字附近{tag}【{ref}】：{snip}"
                found.append(_Hit(len(got) / len(terms), line, source))
        else:
            for cover, start, piece in best_passages(c, " ".join(terms), limit=2):
                line = (f"- {where}第 {s['n']} 步 {_label(s)}，第 {start} 字附近（意思相近，"
                        f"重合 {int(cover * 100)}%）【{ref}】：{' '.join(piece[:SNIP].split())}")
                found.append(_Hit(cover * 0.9, line, source))
    return found


def _terms(query: str) -> list[str]:
    out: list[str] = []
    for t in re.split(r"[\s\u3000]+", str(query or "").strip()):
        if t and t not in out:
            out.append(t)
    return out[:5]


_MISSING = object()


def _source_item(source: dict, items: list[dict], task: str, store):
    source_task = str(source.get("task") or "").strip() or task
    try:
        step = int(source.get("step"))
    except (TypeError, ValueError):
        return None, source_task
    source_items = items
    if source_task != task:
        if store is None:
            return None, source_task
        source_items = steps((store.checkpoint(source_task) or {}).get("messages") or [])
    if not 1 <= step <= len(source_items):
        return None, source_task
    return source_items[step - 1], source_task


def _persisted_scope(metadata: dict, items: list[dict] | None = None, task: str = "", store=None,
                     *, include_sources: bool = False) -> set[str] | None:
    """Normalize a persisted recall decision and verify each persisted source."""
    if metadata.get("scope_known") is False:
        return None
    scope_present = "scope" in metadata
    scope = _warehouse_scope_value(metadata.get("scope")) if scope_present else set()
    if scope is None:
        return None
    source_scopes: list[set[str]] = []
    for source in metadata.get("sources") or []:
        if not isinstance(source, dict):
            return None
        if not str(source.get("task") or "").strip():
            return None
        raw = source.get("warehouses", _MISSING)
        source_scope = _warehouse_scope_value(raw) if raw is not _MISSING else None
        if raw is not _MISSING and (source_scope is None or not source_scope):
            return None
        source_item = None
        if items is not None:
            source_item, source_task = _source_item(source, items, task, store)
            if source_item is None:
                return None
            if raw is _MISSING:
                source_scope = _persisted_step_scope(source_item)
            else:
                actual_items = items if source_task == task else steps(
                    (store.checkpoint(source_task) or {}).get("messages") or [])
                actual = (_source_scope(actual_items, source_item, source_task, store, None)
                          if source_item["name"] == RECALL_TOOL and "_recall" not in source_item
                          else _original_scope(source_item))
                if actual is None or (actual and actual != source_scope):
                    return None
        if source_scope is None:
            return None
        source_scopes.append(source_scope)
        if scope_present and scope and source_scope and not source_scope <= scope:
            return None
    if (include_sources or not scope_present) and source_scopes:
        scope = scope | set().union(*source_scopes)
    return scope


def _warehouse_scope(items: list[dict], query: str, goal: str, task: str = "", store=None) -> set[str] | None:
    """Resolve one scope decision, preserving an explicit generic warehouse query."""
    requested = _warehouse_names(query) if "仓" in query else set()
    for item in items:
        if item["name"] == RECALL_TOOL and "_recall" in item:
            if _persisted_scope(item["_recall"], items, task, store) is None:
                return None
    if "仓" in query:
        return requested
    for item in reversed(items):
        if item["name"] == RECALL_TOOL:
            if "_recall" in item:
                return _persisted_scope(item["_recall"], items, task, store)
            previous = _warehouse_names(str(item["args"].get("query") or ""))
            if "仓" in str(item["args"].get("query") or ""):
                return previous
            if previous:
                return previous
    return _warehouse_names(goal)


def _original_scope(item: dict) -> set[str] | None:
    """Normalize the raw step's persisted and textual warehouse evidence."""
    if item.get("name") == RECALL_TOOL and "_recall" in item:
        return _persisted_scope(item["_recall"])
    content = item.get("content", "")
    if "_warehouse" not in item:
        return set() if not _warehouse_names(content) else None
    persisted = _warehouse_scope_value(item["_warehouse"])
    if not persisted:
        return None
    return _warehouse_scope_evidence(content, persisted=persisted)


def _persisted_step_scope(item: dict) -> set[str] | None:
    """Backfill missing source scope only from scope already persisted on that step."""
    if item.get("name") == RECALL_TOOL and "_recall" in item:
        return _persisted_scope(item["_recall"]) or None
    if "_warehouse" not in item:
        return _original_scope(item)
    persisted = _warehouse_scope_value(item["_warehouse"])
    if not persisted:
        return None
    scope = _original_scope(item)
    return scope if scope else None


def _warehouse_scoped(items: list[dict], query: str | set[str] | None) -> list[dict]:
    if isinstance(query, (set, frozenset)) or query is None:
        return _warehouse_scoped_scope(items, query)
    if "仓" not in query:
        return _warehouse_scoped_scope(items, set())
    requested = _warehouse_names(query)
    if not requested:
        return _warehouse_scoped_scope(items, set())
    return _warehouse_scoped_scope(items, requested)


def _warehouse_scoped_scope(items: list[dict], scope: set[str] | None) -> list[dict]:
    """Filter steps using the already resolved scope decision.

    Unknown scope keeps generic steps available while dropping warehouse-bearing
    or contradictory steps.
    """
    out = []
    for item in items:
        if item["name"] == RECALL_TOOL:
            continue
        source_scope = _original_scope(item)
        if scope == set() and source_scope is not None:
            out.append(item)
        elif scope is None and source_scope == set():
            out.append(item)
        elif scope is not None and source_scope is not None and source_scope <= scope:
            out.append(item)
    return out


def _source_scope(items: list[dict], item: dict, task: str, store, goal: str | None) -> set[str] | None:
    """结果生成时的范围和原步骤的范围都必须满足。旧检查点沿 task + step 追溯。"""
    required = set()
    seen = set()
    while item["name"] == RECALL_TOOL:
        if "_recall" in item:
            resolved = _persisted_scope(item["_recall"], items, task, store, include_sources=True)
            return resolved
        key = (task, item["n"])
        if key in seen:
            return None
        seen.add(key)
        args = item["args"]
        before = items[:item["n"] - 1]
        if goal is None:
            meta = getattr(store, "meta", lambda _: None)(task)
            goal = (meta or {}).get("goal") or ""
        generated = _warehouse_scope(before, str(args.get("query") or ""), goal, task, store)
        if generated is None:
            return None
        required.update(generated)
        if not args.get("step"):
            return required if generated else None
        source = str(args.get("task") or "").strip() or task
        if source == task:
            items = before
        else:
            if store is None:
                return None
            task = source
            items = steps((store.checkpoint(task) or {}).get("messages") or [])
            goal = None
        try:
            n = int(args["step"])
        except (TypeError, ValueError):
            return None
        if not 1 <= n <= len(items):
            return None
        item = items[n - 1]
    leaf = _original_scope(item)
    return None if leaf is None else required | leaf


def tool_message(call_id: str, content: str, metadata: dict | None) -> dict:
    """仓区信息只存检查点，工具协议和原文不变。"""
    message = {"role": "tool", "tool_call_id": call_id, "content": content}
    if metadata is not None:
        normalized = dict(metadata)
        scope = _persisted_scope(normalized)
        normalized["scope"] = sorted(scope) if scope is not None else []
        normalized["scope_known"] = scope is not None
        sources = []
        for source in normalized.get("sources") or []:
            if not isinstance(source, dict):
                continue
            item = dict(source)
            if "warehouses" in item:
                source_scope = _warehouse_scope_value(item["warehouses"])
                item["warehouses"] = sorted(source_scope) if source_scope is not None else None
            sources.append(item)
        normalized["sources"] = sources
        message["_recall"] = normalized
    elif metadata is None and "仓" in content and (names := _warehouse_names(content)):
        message["_warehouse"] = sorted(names)
    return message


def scoped_context(messages: list[dict], task: str, store, goal: str) -> tuple[list[dict], set[str] | None]:
    """压缩前替换越界结果，保留调用配对、步号和完整检查点。"""
    items = steps(messages)
    scope = _warehouse_scope(items, "", goal, task, store)
    has_warehouse_evidence = any(
        "_warehouse" in item or "_recall" in item or _warehouse_names(item.get("content", ""))
        for item in items)
    if not scope and not has_warehouse_evidence:
        return messages, scope
    view = list(messages)
    for item in items:
        index = item["index"]
        message = view[index]
        required = _source_scope(items, item, task, store, goal)
        blocked = required is None or (scope is None and required != set()) or (
            scope is not None and scope and not required <= scope)
        if blocked:
            # 检查员也用这份视图，保留程序判定工具失败或结果不明的前缀。
            status = next((p for p in ("错误", "【结果不明】") if item["content"].startswith(p)), "")
            message = {**message, "content": status + "（此步骤的原文不在当前仓区范围内。）"}
        if "_warehouse" in message or "_recall" in message:
            message = {k: v for k, v in message.items() if k not in ("_warehouse", "_recall")}
        view[index] = message
    return view, scope


def _read_scoped(items: list[dict], step: int, offset: int, task: str, store, goal: str | None,
                 scope: set[str] | None, metadata: dict, *, history: bool) -> str:
    try:
        n = int(step)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= len(items):
        if history:
            return f"错误：任务 {task} 只有 {len(items)} 步。"
        return f"错误：这次任务只有 {len(items)} 步（步号写在摘要和省略处）。"
    item = items[n - 1]
    where = f"以前的任务 {task} " if history else "这次任务"
    required = _source_scope(items, item, task, store, goal)
    if required is None or (scope is None and required != set()):
        return f"错误：{where}第 {n} 步的原文范围不明，不能按当前仓区范围取回。"
    if scope and (required is None or not required <= scope):
        return f"错误：{where}第 {n} 步的原文不在“{'、'.join(metadata['scope'])}”点名的仓区范围内。"
    metadata["sources"].append({"task": task, "step": n,
                                "warehouses": sorted(required) if required is not None else None})
    return _read(item, offset, where)


def _hit_lines(hits: list[_Hit], metadata: dict | None, limit: int = HITS) -> list[str]:
    """只登记实际返回的命中，避免按相同步号误绑到另一任务。"""
    selected = hits[:limit]
    if metadata is not None:
        metadata["sources"].extend(hit.source for hit in selected)
    return [hit.line for hit in selected]


def recall(messages: list[dict], args: dict, store=None, current_task: str = "", *, goal: str = "",
           metadata: dict | None = None) -> str:
    """task_recall 的实现。messages：这次任务完整的消息（不是发给模型的那份）；store：TaskStore（找以前的任务）。"""
    step = args.get("step")
    query = str(args.get("query") or "").strip()
    task = str(args.get("task") or "").strip()
    offset = args.get("offset") or 0
    now = steps(messages)
    if metadata is None:
        metadata = {}
    resolved_scope = _warehouse_scope(now, query, goal, current_task, store)
    metadata.update(scope=sorted(resolved_scope) if resolved_scope is not None else [],
                    scope_known=resolved_scope is not None, sources=[])
    scope = resolved_scope
    if task and task != current_task:
        if store is None:
            return "错误：现在翻不了以前的任务。"
        cp = store.checkpoint(task) or {}
        old = steps(cp.get("messages") or [])
        if not old:
            return f"错误：找不到任务 {task} 的记录（编号对吗？用 query 再找一次）。"
        if step:
            return _read_scoped(old, step, offset, task, store, None, scope, metadata, history=True)
        if query:
            scoped = _warehouse_scoped(old, scope)
            hits = sorted(_hits(scoped, _terms(query), f"任务 {task} ", task), key=lambda x: -x.score)
            return "\n".join(_hit_lines(hits, metadata)) if hits else f"任务 {task} 的原文里没有找到“{query}”。"
        return f"任务 {task} 有 {len(old)} 步：\n" + "\n".join(f"{x['n']}. {_label(x)}（{len(x['content'])} 字）"
                                                         for x in old[:60])
    if step:
        return _read_scoped(now, step, offset, current_task, store, goal, scope, metadata, history=False)
    if not query:
        lines = [f"这次任务做过的 {len(now)} 步（原文都还在；按 step 取回，或用 query 在里面找）："]
        lines += [f"{x['n']}. {_label(x)}（{len(x['content'])} 字）" for x in now if x["name"] != RECALL_TOOL][-80:]
        sent = getattr(store, "children", lambda _p: [])(current_task) if store is not None and current_task else []
        if sent:
            lines.append("派出去查的（原文在子任务里，task_recall 带上 task 看）：")
            lines += [f"- task={m.get('task_id')}：{' '.join(str(m.get('goal') or '').split())[:60]}" for m in sent]
        return "\n".join(lines)
    terms = _terms(query)
    scoped = _warehouse_scoped(now, scope)
    hits = sorted(_hits(scoped, terms, "这次任务", current_task, current=True), key=lambda x: -x.score)
    if hits:
        return f"在这次任务读过的原文里找“{query}”：\n" + "\n".join(_hit_lines(hits, metadata)) + \
            "\n（要整段原文：task_recall 带上 step，长的用 offset 接着读）"
    sent = child_hits(store, current_task, terms, query=scope, metadata=metadata) if store is not None and current_task else []
    if sent:                                   # 派出去查的助手读过的（research.py）：原文存在子任务里
        return (f"在这次任务派出去查时读过的原文里找“{query}”：\n" + "\n".join(sent) +
                "\n（取回整段原文：task_recall 带上 task 和 step）")
    earlier = earlier_hits(store, terms, current_task, query=scope, metadata=metadata) if store is not None else []
    if earlier:
        return (f"这次任务里没有“{query}”；以前做过的任务里有：\n" + "\n".join(earlier) +
                "\n（取回原文：task_recall 带上 task 和 step）")
    return (f"这次任务和以前的任务读过的原文里都没有找到“{query}”。换个说法（原文里可能用的词）再找一次；"
            "确实没有就别说成原文里有的。")


def child_hits(store, parent: str, terms: list[str], limit: int = HITS, query: str = "",
               *, metadata: dict | None = None) -> list[str]:
    """这个任务派出去查的那几次（research.py 的子任务）读过的原文里找。"""
    return _hit_lines(_child_found(store, parent, terms, query), metadata, limit)


def _child_found(store, parent: str, terms: list[str], query: str = "") -> list[_Hit]:
    children = getattr(store, "children", None)
    if children is None:
        return []
    found: list[_Hit] = []
    for meta in children(parent):
        tid = meta.get("task_id") or ""
        items = steps((store.checkpoint(tid) or {}).get("messages") or [])
        goal = " ".join(str(meta.get("goal") or "").split())[:40]
        found += _hits(_warehouse_scoped(items, query), terms, f"任务 {tid}（{goal}）", tid)
    found.sort(key=lambda x: -x.score)
    return found


def earlier_hits(store, terms: list[str], current_task: str = "", limit: int = HITS, query: str = "",
                 *, metadata: dict | None = None) -> list[str]:
    found: list[tuple[float, _Hit]] = []
    for meta in store.list(limit=EARLIER_TASKS):
        tid = meta.get("task_id") or ""
        if not tid or tid == current_task or not int(meta.get("tool_calls") or 0):
            continue
        cp = store.checkpoint(tid) or {}
        items = steps(cp.get("messages") or [])
        if not items:
            continue
        when = time.strftime("%m-%d", time.localtime(float(meta.get("created") or 0)))
        goal = " ".join(str(meta.get("goal") or "").split())[:40]
        hits = _hits(_warehouse_scoped(items, query), terms, f"任务 {tid}（{when}，“{goal}”）", tid)
        hits += _child_found(store, tid, terms, query)
        found.extend((float(meta.get("created") or 0), hit) for hit in hits)
        if len(found) >= limit * 3:
            break
    found.sort(key=lambda x: (-x[1].score, -x[0]))
    return _hit_lines([hit for _, hit in found[:limit]], metadata, limit)


TOOL_DESCRIPTION = (
    "翻原文：这次任务（和以前的任务）里工具读到过的东西，原文一个字都没丢，都能取回来。"
    "什么时候用：要说出前面读过的资料里的具体内容（某句话、数字、名字、规则、配置），而你眼前只有摘要、"
    "省略号或者记不清了——先用它取回原文再说，不要凭印象说，也不用重新上网读一遍。"
    "检查员说你“记录里看不到依据”时，也先用它在原文里找。"
    "用法：step=第几步（摘要和省略处写着步号）一字不差取回，长的用 offset 接着读；"
    "query=要找的话（几个词用空格分开，中文转述也能对上意思）在这次任务读过的所有原文里找，没有会接着找以前的任务；"
    "task=任务编号 配合 step / query 读以前任务的原文。什么都不带：列出这次任务做过的每一步。")

PARAMETERS = {
    "type": "object",
    "properties": {
        "step": {"type": "integer", "description": "这次任务第几步的原文（步号写在摘要、省略处）"},
        "query": {"type": "string", "description": "要找的话：几个词用空格分开；中文转述也能按意思对上"},
        "offset": {"type": "integer", "description": "从第几个字开始读（长原文分段读）"},
        "task": {"type": "string", "description": "以前任务的编号（找到以前任务的原文时会给）"},
    },
}


def register(registry, get_messages, store=None, get_task=lambda: "", get_goal=lambda: "") -> ContextVar:
    from .tools import Tool
    # 仅本次同步派发收集来源，避免在工具参数、返回正文或其他并发任务中暴露内部字段。
    metadata = ContextVar("recall_metadata", default=None)
    registry.register(Tool(
        name=RECALL_TOOL,
        description=TOOL_DESCRIPTION,
        parameters=PARAMETERS,
        fn=lambda **a: recall(get_messages() or [], a, store, get_task() or "",
                              goal=get_goal() or "", metadata=metadata.get()),
        read_only=True,
        bookkeeping=True,      # 只读她自己的任务记录，不改任何东西
    ))
    return metadata

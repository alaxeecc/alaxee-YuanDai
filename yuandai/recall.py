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
            out.append({"n": len(out) + 1, "id": cid, "name": name, "args": args,
                        "content": str(m.get("content") or ""), "index": i})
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


def _hits(items: list[dict], terms: list[str], where: str, task: str = "") -> list[tuple[float, str]]:
    """在一组步骤的原文里找：几个词都在同一段里的排前面；一个都原样找不到时按意思（两字片段）找。"""
    found: list[tuple[float, str]] = []
    for s in items:
        if s["name"] == RECALL_TOOL or not s["content"]:
            continue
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
                ref = f"step={s['n']}" + (f", task={task}" if task else "")
                found.append((len(got) / len(terms), f"- {where}第 {s['n']} 步 {_label(s)}，第 {start + a} 字附近{tag}"
                                                     f"【{ref}】：{snip}"))
        else:
            for cover, start, piece in best_passages(c, " ".join(terms), limit=2):
                ref = f"step={s['n']}" + (f", task={task}" if task else "")
                found.append((cover * 0.9, f"- {where}第 {s['n']} 步 {_label(s)}，第 {start} 字附近（意思相近，"
                                           f"重合 {int(cover * 100)}%）【{ref}】：{' '.join(piece[:SNIP].split())}"))
    return found


def _terms(query: str) -> list[str]:
    out: list[str] = []
    for t in re.split(r"[\s\u3000]+", str(query or "").strip()):
        if t and t not in out:
            out.append(t)
    return out[:5]


def _warehouse_scoped(items: list[dict], query: str) -> list[dict]:
    """按查询里点名的仓筛原文步骤，通用记录保留，混仓记录排除。"""
    if "仓" not in query:
        return items
    from .memory import _warehouse_names

    requested = _warehouse_names(query)
    if not requested:
        return items
    return [item for item in items if _warehouse_names(item.get("content", "")) <= requested]


def _read_scoped(item: dict, offset: int, where: str, query: str) -> str:
    """取回单步原文前沿用查询的仓区范围，避免 step 绕过 query 的隔离。"""
    if not _warehouse_scoped([item], query):
        return f"错误：{where}第 {item['n']} 步的原文不在“{query}”点名的仓区范围内。"
    return _read(item, offset, where)


def recall(messages: list[dict], args: dict, store=None, current_task: str = "") -> str:
    """task_recall 的实现。messages：这次任务完整的消息（不是发给模型的那份）；store：TaskStore（找以前的任务）。"""
    step = args.get("step")
    query = str(args.get("query") or "").strip()
    task = str(args.get("task") or "").strip()
    offset = args.get("offset") or 0
    if task and task != current_task:
        if store is None:
            return "错误：现在翻不了以前的任务。"
        cp = store.checkpoint(task) or {}
        old = steps(cp.get("messages") or [])
        if not old:
            return f"错误：找不到任务 {task} 的记录（编号对吗？用 query 再找一次）。"
        if step:
            s = next((x for x in old if x["n"] == int(step)), None)
            if s is None:
                return f"错误：任务 {task} 只有 {len(old)} 步。"
            return _read_scoped(s, offset, f"以前的任务 {task} ", query)
        if query:
            scoped = _warehouse_scoped(old, query)
            hits = sorted(_hits(scoped, _terms(query), f"任务 {task} ", task), key=lambda x: -x[0])[:HITS]
            return "\n".join(h for _, h in hits) if hits else f"任务 {task} 的原文里没有找到“{query}”。"
        return f"任务 {task} 有 {len(old)} 步：\n" + "\n".join(f"{x['n']}. {_label(x)}（{len(x['content'])} 字）"
                                                         for x in old[:60])
    now = steps(messages)
    if step:
        try:
            s = next((x for x in now if x["n"] == int(step)), None)
        except (TypeError, ValueError):
            s = None
        if s is None:
            return f"错误：这次任务只有 {len(now)} 步（步号写在摘要和省略处）。"
        return _read_scoped(s, offset, "这次任务", query)
    if not query:
        lines = [f"这次任务做过的 {len(now)} 步（原文都还在；按 step 取回，或用 query 在里面找）："]
        lines += [f"{x['n']}. {_label(x)}（{len(x['content'])} 字）" for x in now if x["name"] != RECALL_TOOL][-80:]
        sent = getattr(store, "children", lambda _p: [])(current_task) if store is not None and current_task else []
        if sent:
            lines.append("派出去查的（原文在子任务里，task_recall 带上 task 看）：")
            lines += [f"- task={m.get('task_id')}：{' '.join(str(m.get('goal') or '').split())[:60]}" for m in sent]
        return "\n".join(lines)
    terms = _terms(query)
    scoped = _warehouse_scoped(now, query)
    hits = sorted(_hits(scoped, terms, "这次任务"), key=lambda x: -x[0])[:HITS]
    if hits:
        return f"在这次任务读过的原文里找“{query}”：\n" + "\n".join(h for _, h in hits) + \
            "\n（要整段原文：task_recall 带上 step，长的用 offset 接着读）"
    sent = child_hits(store, current_task, terms, query=query) if store is not None and current_task else []
    if sent:                                   # 派出去查的助手读过的（research.py）：原文存在子任务里
        return (f"在这次任务派出去查时读过的原文里找“{query}”：\n" + "\n".join(sent) +
                "\n（取回整段原文：task_recall 带上 task 和 step）")
    earlier = earlier_hits(store, terms, current_task, query=query) if store is not None else []
    if earlier:
        return (f"这次任务里没有“{query}”；以前做过的任务里有：\n" + "\n".join(earlier) +
                "\n（取回原文：task_recall 带上 task 和 step）")
    return (f"这次任务和以前的任务读过的原文里都没有找到“{query}”。换个说法（原文里可能用的词）再找一次；"
            "确实没有就别说成原文里有的。")


def child_hits(store, parent: str, terms: list[str], limit: int = HITS, query: str = "") -> list[str]:
    """这个任务派出去查的那几次（research.py 的子任务）读过的原文里找。"""
    return [x[1] for x in _child_found(store, parent, terms, query)[:limit]]


def _child_found(store, parent: str, terms: list[str], query: str = "") -> list[tuple[float, str]]:
    children = getattr(store, "children", None)
    if children is None:
        return []
    found: list[tuple[float, str]] = []
    for meta in children(parent):
        tid = meta.get("task_id") or ""
        items = steps((store.checkpoint(tid) or {}).get("messages") or [])
        goal = " ".join(str(meta.get("goal") or "").split())[:40]
        found += _hits(_warehouse_scoped(items, query), terms, f"任务 {tid}（{goal}）", tid)
    found.sort(key=lambda x: -x[0])
    return found


def earlier_hits(store, terms: list[str], current_task: str = "", limit: int = HITS, query: str = "") -> list[str]:
    found: list[tuple[float, float, str]] = []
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
        for score, line in _hits(_warehouse_scoped(items, query), terms, f"任务 {tid}（{when}，“{goal}”）", tid):
            found.append((score, float(meta.get("created") or 0), line))
        for score, line in _child_found(store, tid, terms, query):   # 那次派出去查时读过的
            found.append((score, float(meta.get("created") or 0), line))
        if len(found) >= limit * 3:
            break
    found.sort(key=lambda x: (-x[0], -x[1]))
    return [x[2] for x in found[:limit]]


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


def register(registry, get_messages, store=None, get_task=lambda: "") -> None:
    from .tools import Tool
    registry.register(Tool(
        name=RECALL_TOOL,
        description=TOOL_DESCRIPTION,
        parameters=PARAMETERS,
        fn=lambda **a: recall(get_messages() or [], a, store, get_task() or ""),
        read_only=True,
        bookkeeping=True,      # 只读她自己的任务记录，不改任何东西
    ))

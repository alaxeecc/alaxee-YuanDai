"""任务没做完（出错、停止、卡住）时，说清楚做到了哪一步；继续时只补没做好的部分。

只看任务记录（计划、工具调用和结果），不调用模型——出问题的可能正是模型本身。
"""
from __future__ import annotations

import json
from typing import Callable

from .planning import DONE, DROPPED, IN_PROGRESS, PENDING, TOOL_NAME as PLAN_TOOL
from .verify import UNKNOWN_OUTCOME

DONE_, FAILED_, UNKNOWN_ = "done", "failed", "unknown"


def describe_call(name: str, args: dict) -> str:
    a = args if isinstance(args, dict) else {}
    if name == "write_file":
        return f"写入文件 {a.get('path', '')}"
    if name == "make_document":
        return f"生成文档 {a.get('path', '')}"
    if name == "edit_file":
        return f"修改文件 {a.get('path', '')}"
    if name == "run_command":
        cmd = str(a.get("command", "")).strip().replace("\n", " ")
        return f"运行命令 `{cmd[:80]}{'…' if len(cmd) > 80 else ''}`"
    if name == "start_command":
        cmd = str(a.get("name") or a.get("command", "")).strip().replace("\n", " ")
        return f"在后台开始运行 `{cmd[:80]}{'…' if len(cmd) > 80 else ''}`"
    if name == "stop_command":
        return f"结束后台命令 {a.get('job_id', '')}"
    if name == "save_skill":
        return f"保存技能 {a.get('name', '')}"
    brief = ", ".join(f"{k}={str(v)[:40]}" for k, v in list(a.items())[:2])
    return f"{name}（{brief}）" if brief else name


def outcome_of(result: str | None) -> str:
    if result is None or result.startswith(UNKNOWN_OUTCOME):
        return UNKNOWN_
    if result.startswith("错误"):
        return FAILED_
    if result.startswith("[exit=") and not result.startswith("[exit=0]"):
        return FAILED_
    return DONE_


def _args(tc: dict) -> dict:
    fn = tc.get("function") or {}
    raw = fn.get("arguments") if fn else tc.get("arguments")
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def collect(messages: list[dict], plan: dict | None, is_read_only: Callable[[str], bool],
            is_bookkeeping: Callable[[str], bool]) -> dict:
    """从消息记录和计划里整理进度。同一个改动做了好几次，以最后一次的结果为准。"""
    results = {m.get("tool_call_id"): (m.get("content") or "") for m in messages if m.get("role") == "tool"}
    changes: dict[str, str] = {}
    looked = 0
    for m in messages:
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            name = (tc.get("function") or {}).get("name") or tc.get("name", "")
            if name == PLAN_TOOL or is_bookkeeping(name):
                continue
            if is_read_only(name):
                looked += 1
                continue
            desc = describe_call(name, _args(tc))
            changes.pop(desc, None)
            changes[desc] = outcome_of(results.get(tc.get("id")))
    steps = (plan or {}).get("steps") or []
    return {
        "steps_done": [s["text"] for s in steps if s.get("status") == DONE],
        "steps_open": [s["text"] for s in steps if s.get("status") in (PENDING, IN_PROGRESS)],
        "steps_dropped": [s["text"] for s in steps if s.get("status") == DROPPED],
        "done": [d for d, o in changes.items() if o == DONE_],
        "failed": [d for d, o in changes.items() if o == FAILED_],
        "unknown": [d for d, o in changes.items() if o == UNKNOWN_],
        "looked": looked,
    }


def has_progress(p: dict | None) -> bool:
    return bool(p) and any(p.get(k) for k in ("steps_done", "steps_open", "steps_dropped", "done", "failed",
                                              "unknown", "looked"))


def report(p: dict) -> str:
    """给用户看的进度说明（Markdown 列表）。"""
    lines = []
    if p.get("steps_done"):
        lines.append("- 计划里做完的：" + "；".join(p["steps_done"]))
    if p.get("steps_open"):
        lines.append("- 计划里还没做的：" + "；".join(p["steps_open"]))
    if p.get("steps_dropped"):
        lines.append("- 计划里放弃的：" + "；".join(p["steps_dropped"]))
    if p.get("done"):
        lines.append("- 已经做成的改动：" + "；".join(p["done"]))
    if p.get("failed"):
        lines.append("- 没做成的：" + "；".join(p["failed"]))
    if p.get("unknown"):
        lines.append("- 不确定有没有生效：" + "；".join(p["unknown"]) + "（继续时会先检查，不会直接重做）")
    touched = p.get("done") or p.get("failed") or p.get("unknown")
    if p.get("looked"):
        lines.append(f"- 另外查看了 {p['looked']} 次资料或文件" if touched
                     else f"- 只查看过资料或文件（{p['looked']} 次），没有改动任何东西")
    elif not touched:
        lines.append("- 还没有动手，没有改动任何东西")
    return "**做到哪一步了**（按任务记录整理）\n" + "\n".join(lines)


RESUME_NOTE = """【继续】用户让你接着做这个任务。到目前为止的进度（按工具记录整理）：
{progress}

已经做成的不要重做；“不确定有没有生效”的，先用只读的方式检查当前状态再决定；然后只做剩下的部分。"""

# 和检查员同一轮的 REPAIR_PROMPT（agent.py）说法一致：先核实、做不到就如实说。以前这里只有“只补这些”，
# 12-01 微店那次：她查到基础版没有“无需物流”、说了“除非花钱升级否则走不通”，检查员判“没真替他操作”，他点继续，
# 她就按清单又去上架，最后说“微店差最后一步就能上架”——原因没变，结论悄悄反过来了。
PARTIAL_NOTE = """【继续】用户让你把上次没做好的部分补上。检查员认为还有这些问题：
{problems}

先核实这些问题（检查员只看记录，也会看错）；只补这些，已经做好的部分不要重做。确实做不到的，如实说明原因，
别为了交差把上次说做不到的又说成快成了——要是这次查到了新情况、改了上次的结论，说清楚改在哪、为什么。
补完后给出完整的最终回答（包括之前已经做好的部分）。"""


def resume_note(p: dict) -> str:
    body = report(p).split("\n", 1)[1]
    return RESUME_NOTE.format(progress=body)


def partial_note(problems: list[str], reason: str = "") -> str:
    items = [x for x in problems if str(x).strip()] or [reason or "（检查员没有写明）"]
    return PARTIAL_NOTE.format(problems="\n".join(f"- {x}" for x in items))

"""动手前先对一下（顶级 Agent 方案 B 线 D4：“高影响动作之前查记忆”）。

收不回来的那几类工具——改她自己的程序、把副本合回 / 扔掉、开项目、记钱、断开平台；MCP 里名字带
发送 / 发布 / 付款 / 下单 / 删除的——这个任务里第一次要用时，先翻一下记忆里有没有他立过的规矩
（“别”“不要”“先问我”“必须”……）。有：这一次先不做，把那几条摆给她，让她对一下再用同样的参数调用一次
（程序记得这一次已经对过，第二次直接放行）。没有：直接做，一点不耽误。

一个任务里同一个工具最多拦一次：方案的预算是“决策点多花的调用 ≤ 1 次”。
只读记忆，不写；拦下的那一次记一笔 precheck.held（运行账本）。
"""
from __future__ import annotations

import json
import re

HIGH = "high"

# 内置工具里做了就收不回来的（新加这种工具记得加进来；tests/test_precheck.py 守着这份名单）
HIGH_IMPACT_TOOLS = frozenset({
    "fix_myself",          # 改她自己的程序
    "workbench_finish",    # 副本里的改动合回他的文件
    "workbench_discard",   # 扔掉副本里的改动
    "start_venture",       # 开一个项目（会花钱、花时间）
    "venture_control",     # 暂停 / 结束项目
    "venture_money",       # 记一笔钱
    "disconnect_platform",  # 断开平台登录
})

# MCP 工具（别人写的，没法逐个标）：名字里带这些动作的按高影响处理
HIGH_NAME = re.compile(
    r"(^|[_\-.])(send|post|publish|pay|payment|purchase|buy|order|checkout|transfer|withdraw|refund|"
    r"delete|remove|drop|submit|reply|comment|tweet|merge)([_\-.]|$)", re.I)

# 他立过的规矩：记忆里带这些字的，才在动手前摆出来（不然随便一条沾边的事实都会把她拦下）
CAUTION = re.compile(r"别|不要|不许|不准|禁止|先问|先跟我|先和我|先告诉我|确认|必须|只能|一定要|千万|记得先")

MAX_ITEMS, MAX_CHARS = 3, 600

HOLD = ("【先别动手】{name} 做了就收不回来。动手前对一下你记得的、他立过的规矩：\n{items}\n"
        "都对得上，就用同样的参数再调用一次 {name}（这次直接执行）；对不上就换做法，或者先问他。")


def impact_of(name: str, read_only: bool, declared: str = "") -> str:
    if declared:
        return declared
    if name in HIGH_IMPACT_TOOLS:
        return HIGH
    if read_only:
        return "low"
    return HIGH if HIGH_NAME.search(name or "") else ""


def query_for(name: str, description: str, args: dict) -> str:
    try:
        arg_text = json.dumps(args or {}, ensure_ascii=False)
    except (TypeError, ValueError):
        arg_text = repr(args)
    return f"{name} {(description or '').splitlines()[0][:120] if description else ''} {arg_text[:300]}"


def rules_from(memories: list) -> list:
    """搜出来的记忆里，像规矩的那几条（带“别 / 不要 / 先问 / 必须”……）。"""
    return [m for m in memories if CAUTION.search(str(getattr(m, "content", "") or ""))][:MAX_ITEMS]


def hold_text(name: str, rules: list) -> str:
    from .obstacles import recall_text
    return HOLD.format(name=name, items=recall_text(rules, MAX_ITEMS, MAX_CHARS))

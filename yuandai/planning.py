"""任务计划与做事过程中的自我提醒（P2：认知与动态规划，第一版）。

怎么判断任务大小：不另外调用一次模型去“分类”（多花一次调用、多一次被限流的机会），
而是在系统提示里说清楚——简单问题直接答；多步骤任务先用 update_plan 列出
“要求清单”（用户的每项要求和限制）和“步骤”，做的过程中按看到的证据更新计划。

运行时（不花额外的模型调用）：
- 计划随任务存下来（事件 plan.updated、任务信息 plan），中断后继续时接着用；
- 同样的参数反复调用同一个工具、连续失败、步数快用完时，在工具结果后面附一句提醒；
- 要给最终回答时计划里还有没做完的步骤：提醒一次（做完、或标为放弃并说明）；
- 检查员拿到她自己列的要求清单，逐条核对（清单可能漏项，以用户原话为准）。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from .tools import Tool, ToolRegistry

PENDING, IN_PROGRESS, DONE, DROPPED = "pending", "in_progress", "done", "dropped"
STATUS_TEXT = {PENDING: "待做", IN_PROGRESS: "进行中", DONE: "完成", DROPPED: "放弃"}
_ALIASES = {
    "todo": PENDING, "not_started": PENDING, "待做": PENDING, "未开始": PENDING,
    "doing": IN_PROGRESS, "in-progress": IN_PROGRESS, "inprogress": IN_PROGRESS, "active": IN_PROGRESS,
    "进行中": IN_PROGRESS, "正在做": IN_PROGRESS,
    "completed": DONE, "complete": DONE, "finished": DONE, "完成": DONE, "已完成": DONE,
    "skipped": DROPPED, "cancelled": DROPPED, "canceled": DROPPED, "abandoned": DROPPED,
    "放弃": DROPPED, "取消": DROPPED, "跳过": DROPPED,
}
MAX_ITEMS = 20
MAX_CHARS = 200

TOOL_NAME = "update_plan"
NOTE_TOOL = "task_note"

# 第几次用完全一样的参数调用同一个工具时提醒；连续几次失败时提醒；还剩几轮时提醒
REPEAT_AT = 3
FAIL_STREAK_AT = 3
BUDGET_LEFT = 3
BUDGET_MIN_STEPS = 10      # 最大步数太小（测试、特殊设置）时不提醒，否则刚开始就提醒

HINT_REPEAT = ("【提醒】这是第 {n} 次用完全一样的参数调用 {name}，结果不会变。"
               "换个办法（换路径、换关键词、先看看别的文件），或者用 update_plan 调整计划。")
HINT_FAILS = ("【提醒】已经连续 {n} 次工具调用失败。先想清楚为什么失败（路径、参数、权限、前提对不对），"
              "用 update_plan 换条路；实在做不到就如实告诉用户做到了哪一步、卡在哪里。")
HINT_BUDGET = ("【提醒】这个任务最多还能再走 {n} 轮。先把最关键的部分做完；做不完就在回答里说清楚"
               "做到了哪一步、还差什么（用户可以点“继续”接着做）。")
UNFINISHED_PROMPT = """【计划里还有没做完的步骤】
{steps}

如果其实已经做完了，用 update_plan 标成 done；没做的要么接着做完，要么标成 dropped 并写明原因、在回答里告诉用户。然后再给最终回答。"""


def _clean(text) -> str:
    return " ".join(str(text or "").split())[:MAX_CHARS]


def normalize_status(value) -> str | None:
    s = str(value or "").strip().lower()
    if s in STATUS_TEXT:
        return s
    return _ALIASES.get(s) or _ALIASES.get(str(value or "").strip())


@dataclass
class Plan:
    requirements: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)      # [{"text", "status"}]
    version: int = 0
    reason: str = ""                                     # 最近一次改计划的依据

    # ----- 状态
    def empty(self) -> bool:
        return not self.requirements and not self.steps

    def open_steps(self) -> list[dict]:
        return [s for s in self.steps if s["status"] in (PENDING, IN_PROGRESS)]

    def to_dict(self) -> dict:
        return {"requirements": list(self.requirements), "steps": [dict(s) for s in self.steps],
                "version": self.version, "reason": self.reason}

    @classmethod
    def from_dict(cls, data) -> "Plan":
        if not isinstance(data, dict):
            return cls()
        steps = []
        for s in data.get("steps") or []:
            if isinstance(s, dict) and _clean(s.get("text")):
                steps.append({"text": _clean(s.get("text")), "status": normalize_status(s.get("status")) or PENDING})
        return cls(requirements=[_clean(r) for r in data.get("requirements") or [] if _clean(r)],
                   steps=steps, version=int(data.get("version") or 0), reason=_clean(data.get("reason")))

    # ----- 更新（工具）
    def update(self, requirements=None, steps=None, reason: str = "") -> str:
        """返回给模型看的结果；以“错误：”开头表示没更新。没给的部分保持原样。"""
        new_req = self.requirements
        if requirements is not None:
            if isinstance(requirements, str):
                requirements = [x for x in requirements.splitlines()]
            if not isinstance(requirements, list):
                return "错误：requirements 要是文字列表，每项一条要求"
            new_req = [_clean(r) for r in requirements if _clean(r)][:MAX_ITEMS]
        new_steps = self.steps
        if steps is not None:
            if not isinstance(steps, list):
                return "错误：steps 要是列表，每项是 {\"text\": 步骤, \"status\": pending/in_progress/done/dropped}"
            out = []
            for i, s in enumerate(steps[:MAX_ITEMS], 1):
                if isinstance(s, str):
                    s = {"text": s, "status": PENDING}
                if not isinstance(s, dict) or not _clean(s.get("text")):
                    return f"错误：第 {i} 个步骤没有 text"
                status = normalize_status(s.get("status", PENDING))
                if status is None:
                    return (f"错误：第 {i} 个步骤的 status “{s.get('status')}” 不认识，"
                            "只能是 pending / in_progress / done / dropped")
                out.append({"text": _clean(s["text"]), "status": status})
            new_steps = out
        if not new_req and not new_steps:
            return "错误：计划是空的。至少写出 requirements（用户的要求）或 steps（打算怎么做）"
        self.requirements, self.steps = new_req, new_steps
        self.version += 1
        self.reason = _clean(reason)
        return f"计划已更新（第 {self.version} 版）。\n" + self.render()

    def render(self) -> str:
        lines = []
        if self.requirements:
            lines.append("要求清单：")
            lines += [f"{i}. {r}" for i, r in enumerate(self.requirements, 1)]
        if self.steps:
            lines.append("步骤：")
            lines += [f"[{STATUS_TEXT[s['status']]}] {s['text']}" for s in self.steps]
        return "\n".join(lines)


def register_plan_tool(registry: ToolRegistry, get_plan) -> None:
    """get_plan() 返回当前任务的 Plan（每个任务一份）。"""
    registry.register(Tool(
        name=TOOL_NAME,
        description=(
            "多步骤任务用的计划：列出用户的要求清单和你打算怎么做，做的过程中随时更新。"
            "简单问题、闲聊不要用。第一次调用写 requirements 和 steps；之后每完成一步、"
            "或者发现情况和预想不一样（文件不在、资料矛盾、前提不对、方法行不通）就再调用一次，"
            "给出完整的 steps（带最新状态），reason 写明依据。requirements 没变可以不写。"
            "这个工具只是记下计划，不会替你做任何事。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "requirements": {
                    "type": "array", "items": {"type": "string"},
                    "description": "用户的每一项要求和限制，逐条摘出来（包括“只改某处”“不要动别的”、格式、字数、顺序等条件），"
                                   "不要漏，也不要自己加",
                },
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string", "description": "这一步做什么"},
                            "status": {"type": "string", "enum": [PENDING, IN_PROGRESS, DONE, DROPPED]},
                        },
                        "required": ["text", "status"],
                    },
                    "description": "完整的步骤列表和每步的状态：pending=待做，in_progress=正在做，done=完成，dropped=放弃（要在 reason 里写原因）",
                },
                "reason": {"type": "string", "description": "为什么这样定/这样改：看到了什么证据"},
            },
            "required": ["steps"],
        },
        fn=lambda requirements=None, steps=None, reason="": get_plan().update(requirements, steps, reason),
        read_only=True,       # 只改内存里的计划：中断后重做没有副作用
        bookkeeping=True,     # 不改用户的文件，不需要检查员复核
    ))
    # 任务笔记（2026-12-03，分段做，context.py）：长任务较早的步骤会收成每步一行的摘要、原始结果不再发给模型，
    # 以后要用的东西她先记下来——收的时候笔记原文保留。笔记就在任务记录里（这次调用的参数），不另外存。
    registry.register(Tool(
        name=NOTE_TOOL,
        description=(
            "长任务的笔记：查到以后还要用的东西（网址、数字、名单、结论、试过不行的办法、做到哪了）记一句。"
            "做得久了，较早的步骤只剩一行摘要、原始结果不再给你看，但这里记的会原样留着。一次记一条，400 字以内；"
            "简单任务不用记。账号密码验证码不要记。"
        ),
        parameters={"type": "object", "properties": {
            "text": {"type": "string", "description": "要记下的内容"}}, "required": ["text"]},
        fn=_note,
        read_only=True,
        bookkeeping=True,
    ))


def _note(text: str = "") -> str:
    text = " ".join(str(text or "").split())
    if not text:
        return "错误：text 写要记下的内容"
    if len(text) > 400:
        return f"错误：一条笔记 400 字以内（现在 {len(text)} 字），分几条记"
    return "记下了。以后较早的步骤收成摘要时，这条会原样留着。"


@dataclass
class LoopWatch:
    """一个任务里的自我提醒：同样的调用反复做、连续失败、步数快用完。"""
    counts: dict = field(default_factory=dict)
    fail_streak: int = 0
    budget_warned: bool = False
    unfinished_asked: bool = False
    promise_asked: bool = False     # 答应了以后的事却没安排好（later.py）：这一轮已经提醒过了

    def after_tool(self, name: str, args: dict, result: str) -> str:
        """返回要附在工具结果后面的提醒（没有就是空字符串）。"""
        if name == TOOL_NAME:
            return ""
        hints = []
        try:
            key = name + json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            key = name + repr(args)
        # 结果也一样才算重复（12-01：她在微店后台点一下、看一眼页面——browser_snapshot 每次参数都是空的，
        # 页面却变了；以前第 3 次就提醒“结果不会变”，还因此换成更贵的模型，那个模型又超时）
        key += "\n" + hashlib.sha1(str(result).encode("utf-8", "replace")).hexdigest()
        self.counts[key] = self.counts.get(key, 0) + 1
        if self.counts[key] >= REPEAT_AT:
            hints.append(HINT_REPEAT.format(n=self.counts[key], name=name))
        if result.startswith("错误"):
            self.fail_streak += 1
            if self.fail_streak == FAIL_STREAK_AT:
                hints.append(HINT_FAILS.format(n=self.fail_streak))
        else:
            self.fail_streak = 0
        return "\n".join(hints)

    def budget_hint(self, steps: int, max_steps: int) -> str:
        if self.budget_warned or max_steps < BUDGET_MIN_STEPS or max_steps - steps != BUDGET_LEFT:
            return ""
        self.budget_warned = True
        return HINT_BUDGET.format(n=BUDGET_LEFT)


def unfinished_prompt(plan: Plan) -> str:
    return UNFINISHED_PROMPT.format(
        steps="\n".join(f"- [{STATUS_TEXT[s['status']]}] {s['text']}" for s in plan.open_steps()))

"""远黛在对话里用的记忆工具：记住一件事、纠正/否定一条记忆。

和 PI 的规则一致（docs/MEMORY.md）：不删除，纠正 = 否定旧的 + 记下新的（replaces 指向旧的）；
用户否定过的猜测不能原样再猜；“用户说的”和“远黛猜的”分开记。
"""
from __future__ import annotations

import re

from .memory import KINDS, ACTIVE, DeniedGuess, FileMemoryService, Memory
from .tools import Tool, ToolRegistry

# 不该进长期记忆的东西：密码、各种 Key / Token（PI 契约 §2.1）
_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{12,}|AKIA[0-9A-Z]{12,}|ghp_[A-Za-z0-9]{20,}|xox[abp]-[A-Za-z0-9\-]{10,}"
    r"|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|(密码|口令|password|passwd|api[ _-]?key|token|secret)\s*(是|为|[:：=])\s*\S{4,})",
    re.I,
)


def looks_secret(text: str) -> bool:
    return bool(_SECRET.search(text or ""))


def remember(memory: FileMemoryService, content: str, kind: str = "other", said_by_user: bool = True,
             evidence: str = "", via: str = "agent", replaces: str = "") -> tuple[str, Memory | None]:
    """记下一条。返回 (给模型/日志看的结果, 新记忆或 None)。"""
    content = " ".join(str(content or "").split())
    if not content:
        return "错误：content 不能为空", None
    if len(content) > 300:
        return "错误：一条记忆写成一句话（300 字以内），多件事请分开记", None
    if looks_secret(content) or looks_secret(evidence):
        return "没有记：里面像是密码或密钥，这类内容不进长期记忆。", None
    m = Memory(content=content, kind=kind if kind in KINDS else "other",
               source="user_stated" if said_by_user else "agent_inferred",
               evidence=str(evidence or "")[:300], via=via, replaces=replaces)
    try:
        saved = memory.add_checked(m)
    except DeniedGuess as e:
        return f"没有记：{e}。", None
    if saved is None:
        return "这条已经记着了，不用重复记。", None
    return f"已记住 [{saved.id}]：{saved.content}", saved


def correct(memory: FileMemoryService, memory_id: str, reason: str, new_content: str = "",
            kind: str = "", evidence: str = "", via: str = "agent") -> tuple[str, Memory | None]:
    """否定一条记忆（保留原文），可选地记下正确的说法。"""
    old = memory.get(str(memory_id or "").strip().strip("[]"))
    if old is None:
        return f"错误：没有编号为 {memory_id} 的记忆", None
    reason = " ".join(str(reason or "").split())[:200] or "用户说这条不对"
    if old.status == ACTIVE:
        memory.negate(old.id, reason)
    msg = f"已否定 [{old.id}]：{old.content}（原文保留，用户可以在记忆页撤回）"
    new = None
    if str(new_content or "").strip():
        # 纠正来自用户的话，所以新的说法算“用户说的”
        res, new = remember(memory, new_content, kind or old.kind or "other", True,
                            evidence or reason, via=via, replaces=old.id)
        msg += "；" + res
    return msg, new


def register_memory_tools(registry: ToolRegistry, memory: FileMemoryService) -> None:
    kinds = list(KINDS)
    registry.register(Tool(
        name="remember",
        description=(
            "把关于用户的一件事记进长期记忆（换了新对话、重启以后也记得）。在这些时候用："
            "用户明确让你记住；或者用户说出以后还用得上的个人信息——喜好和习惯、身份背景、"
            "身边重要的人和宠物、健康禁忌、长期计划、对你的要求。"
            "不要记：一次性的任务细节、你自己的推理过程、密码和各种 Key。"
            "用第三人称写成一句完整的话，例如“用户对花生过敏”“用户希望回答简短，先说结论”。"
            "系统提示里已经有的记忆不用重复记；要改一条已有的记忆用 correct_memory。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "要记住的事，一句完整的话"},
                "kind": {"type": "string", "enum": kinds,
                         "description": "preference=喜好习惯/对你的要求，fact=关于用户的事实，event=经历，plan=计划，other=其他"},
                "said_by_user": {"type": "boolean",
                                 "description": "true=用户亲口说的；false=你从对话里推测的（只当参考）"},
                "evidence": {"type": "string", "description": "依据：用户的原话（摘最关键的一句）"},
            },
            "required": ["content", "kind", "said_by_user", "evidence"],
        },
        fn=lambda content, kind="other", said_by_user=True, evidence="": remember(
            memory, content, kind, bool(said_by_user), evidence)[0],
        bookkeeping=True,
    ))
    registry.register(Tool(
        name="correct_memory",
        description=(
            "用户说某条记忆不对、已经变了、或者让你忘掉它时用：把那条记忆标为“已否定”"
            "（原文保留，不再作为依据，用户可以撤回），如果用户给了正确的说法，同时记下新的。"
            "memory_id 是系统提示里记忆前面方括号中的编号。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "memory_id": {"type": "string", "description": "要否定的记忆编号，例如 m1731800000000"},
                "reason": {"type": "string", "description": "为什么不对，尽量用用户的原话"},
                "new_content": {"type": "string", "description": "正确的说法（一句完整的话）；用户只是让你忘掉时留空"},
                "kind": {"type": "string", "enum": kinds, "description": "新说法的类别，留空则沿用旧的"},
            },
            "required": ["memory_id", "reason"],
        },
        fn=lambda memory_id, reason="", new_content="", kind="": correct(
            memory, memory_id, reason, new_content, kind)[0],
        bookkeeping=True,
    ))

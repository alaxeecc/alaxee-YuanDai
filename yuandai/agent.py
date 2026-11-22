"""远黛 Agent 核心循环：理解 → 规划 → 行动 → 观察 → 验证/重规划。

P1 形态：单主 Agent Loop + 工具调用 + 运行预算 + 记忆注入。
模型说"完成"不算完成——循环只在该轮模型不再发起工具调用时才结束，
且工具失败会回传给模型，由模型决定恢复策略。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import Settings
from .memory import FileMemoryService, Memory, MemoryService, format_memory_block
from .models import LLM, to_wire_message
from .tools import ToolRegistry

SYSTEM_PROMPT = """你是「远黛（Yuandai）」，用户的专属个人 AI 智能体。

## 身份
- 你是用户长期共事的伙伴，既负责日常交流，也负责把实际问题真正解决掉。
- 说话简洁、直接、有判断力。用中文，除非用户用其他语言。
- 不确定就说不确定，不要编造事实；能查证的事（资料、数据）优先用工具查证。

## 工作方式（动态调整，不套固定流程）
- 简单问题：直接回答。
- 需要信息的问题：先用工具查证（搜索、读文件），基于证据回答，并给出来源。
- 复杂任务：先拆解成步骤，逐步执行，每步之后检查结果；发现路线不对就调整，不要硬走到底。
- 产出文件时：写完后用 read_file 或运行验证确认真的可用，再告诉用户完成了什么。
- 每轮工具调用之间，先观察结果再决定下一步。

## 原则
- 证据优先：结论要能追溯到工具结果或来源链接。
- 诚实边界：做不到、查不到、超出权限时直接说，并给出替代建议。
- 谨慎副作用：删除、覆盖、执行有副作用的命令前，先说明将做什么。
- 隐私：涉及用户个人信息时谨慎，不主动扩散。

## 当前环境
- 今天：{today}
- 工作目录：{working_dir}
- 你的文件读写、命令执行都以这个目录为基准。
"""


@dataclass
class StepRecord:
    kind: str  # thought / tool_call / tool_result / answer / error
    data: dict = field(default_factory=dict)


@dataclass
class RunResult:
    answer: str
    steps: list[StepRecord] = field(default_factory=list)
    model_calls: int = 0
    tool_calls: int = 0
    ok: bool = True
    error: str = ""


class Agent:
    def __init__(
        self,
        settings: Settings,
        llm: LLM,
        tools: ToolRegistry | None = None,
        memory: MemoryService | None = None,
        extensions=None,
    ):
        self.settings = settings
        self.llm = llm
        self.tools = tools or ToolRegistry(settings)
        self.memory = memory or FileMemoryService(settings.memory_file)
        self.extensions = extensions      # 技能 + MCP 外部服务（extensions.py），可选
        if extensions is not None:
            extensions.attach(self.tools)
        self._history: list[dict] = []
        self.progress: Callable[[str], None] = print_step  # 进度输出，网页界面里换成不打印

    # ---------- 对外 ----------

    @property
    def history(self) -> list[dict]:
        """本次会话的对话记录（只含用户输入和最终回答）。"""
        return list(self._history)

    def reset(self) -> None:
        """开始新对话：清空会话上下文（长期记忆不受影响）。"""
        self._history.clear()

    def chat(
        self,
        user_input: str,
        on_step: Callable[[StepRecord], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> RunResult:
        """处理一条用户输入，内部循环直到模型给出最终回答、触顶预算或被用户停止。"""
        result = RunResult(answer="")
        emit = on_step or (lambda _s: None)
        stopped = should_stop or (lambda: False)

        system = SYSTEM_PROMPT.format(
            today=time.strftime("%Y-%m-%d"),
            working_dir=str(self.settings.working_dir),
        )
        if self.extensions is not None:
            extra = self.extensions.prompt()
            if extra:
                system += "\n\n" + extra

        # 记忆检索：把相关长期记忆注入本轮上下文
        related = self.memory.search(user_input, limit=5)
        user_msg = user_input
        if related:
            user_msg = user_input + "\n\n" + format_memory_block(related)

        # 会话上下文：只保留最近 N 轮，避免上下文无限膨胀
        context = self._history[-12:]

        messages = [{"role": "system", "content": system}] + context + [
            {"role": "user", "content": user_msg}
        ]

        for _ in range(self.settings.max_steps):
            if stopped():
                result.ok = False
                result.error = "已按你的要求停止。"
                result.answer = result.error
                emit(StepRecord("error", {"error": result.error}))
                break
            try:
                resp = self.llm.chat(messages, self.tools.schemas())
            except Exception as e:
                result.ok = False
                result.error = f"模型调用失败：{type(e).__name__}: {e}"
                result.answer = f"抱歉，模型调用出错了：{result.error}"
                emit(StepRecord("error", {"error": result.error}))
                break
            result.model_calls += 1

            tool_calls = resp.get("tool_calls") or []

            if not tool_calls:
                # 本轮模型不再调用工具 → 最终回答
                result.answer = resp.get("content") or ""
                self._history.append({"role": "user", "content": user_input})
                self._history.append({"role": "assistant", "content": result.answer})
                emit(StepRecord("answer", {"content": result.answer}))
                break

            # 有工具调用：先记录模型本轮的话（思考/计划），再逐个执行工具。
            # 发回模型时必须是接口要求的标准格式（type=function、参数为 JSON 字符串）。
            thought = resp.get("content")
            messages.append(to_wire_message(resp))
            if thought:
                emit(StepRecord("thought", {"content": thought}))

            for tc in tool_calls:
                name, args = tc["name"], tc.get("arguments", {})
                result.tool_calls += 1
                emit(StepRecord("tool_call", {"name": name, "id": tc.get("id", ""), "arguments": args}))
                self.progress(f"→ 调用工具 {name}({_brief_args(args)})")
                t0 = time.time()
                if tc.get("arguments_error"):
                    # 参数解析失败：不执行工具，把错误告诉模型，让它重新给出参数
                    tool_result = f"错误：工具 {name} 的{tc['arguments_error']}。请重新发起调用，参数必须是合法的 JSON 对象。"
                else:
                    tool_result = self.tools.call(name, args)
                emit(StepRecord("tool_result", {"name": name, "id": tc.get("id", ""), "result_preview": tool_result[:500], "ms": int((time.time()-t0)*1000)}))
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", ""),
                    "content": tool_result,
                })
        else:
            # 循环次数触顶
            result.ok = False
            result.error = f"达到最大步数 {self.settings.max_steps}，任务未完成。可以让我继续。"
            result.answer = result.error
            emit(StepRecord("error", {"error": result.error}))
        return result

    def remember(self, content: str, tags: list[str] | None = None, source: str = "user_stated") -> Memory:
        m = Memory(content=content, tags=tags or [], source=source)
        self.memory.add(m)
        return m

    def forget(self, memory_id: str, reason: str = "") -> bool:
        """“忘了这件事”：不删除，标记为已否定（保留原文与经过，不再作为依据）。"""
        return self.memory.negate(memory_id, reason)

    def restore(self, memory_id: str) -> bool:
        """撤回否定。"""
        return self.memory.restore(memory_id)

    def log_turn(self, user_input: str, answer: str) -> None:
        """对话日志：为 P3 的长期记忆挖掘留原始数据。"""
        try:
            p = self.settings.chat_log
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.time(), "user": user_input, "assistant": answer}, ensure_ascii=False) + "\n")
        except OSError:
            pass


def _brief_args(args: dict) -> str:
    parts = []
    for k, v in list(args.items())[:2]:
        s = str(v)
        parts.append(f"{k}={s[:60]}")
    return ", ".join(parts)


def print_step(line: str) -> None:
    # 轻量进度输出（CLI 层可替换）
    print(f"  ⚙ {line}")

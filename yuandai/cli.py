"""远黛命令行交互入口：python -m yuandai"""
from __future__ import annotations

import json
import sys
import time

from .agent import Agent
from .config import load_settings
from .memory import Memory
from .models import MockLLM, OpenAICompatibleClient
from .tools import ToolRegistry


BANNER = r"""
╭──────────────────────────────────────────────╮
│  远黛 Yuandai Agent  ·  P1                   │
│  命令: /help 查看指令  /quit 退出            │
╰──────────────────────────────────────────────╯
"""


HELP = """可用指令：
  （直接输入）        和我聊天 / 派任务
  /remember <内容> [标签,标签]   让我记住一件事
  /memories           查看我记住了什么
  /forget <id>        删除一条记忆
  /tools              查看可用工具
  /stats              查看上一条任务的使用情况
  /quit 或 /q         退出
"""


def main() -> None:
    try:
        from rich.console import Console
        from rich.panel import Panel
        console = Console()
    except ImportError:
        console = None

    settings = load_settings()
    if not settings.api_key:
        if console:
            console.print(
                f"[yellow]警告：未检测到 API Key 环境变量 {settings.base_url} 对应的 key。"
                "请设置（PowerShell: $env:YUANDAI_API_KEY='sk-...'），否则模型调用会失败。[/yellow]"
            )
        else:
            print("警告：未检测到 API Key 环境变量。请设置 $env:YUANDAI_API_KEY。")

    llm = OpenAICompatibleClient(settings)
    agent = Agent(settings, llm)
    last_stats = {}

    if console:
        console.print(Panel(BANNER, border_style="cyan", expand=False))
        print("  输入 /help 查看指令。")
    else:
        print(BANNER)

    while True:
        try:
            user_input = input("你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n（再见）")
            break
        if not user_input:
            continue

        # ---------- 指令 ----------
        if user_input in ("/quit", "/q", "/exit"):
            print("（远黛）再见。")
            break
        if user_input == "/help":
            print(HELP)
            continue
        if user_input == "/tools":
            print("\n".join(f"  - {t['function']['name']}: {t['function']['description']}" for t in agent.tools.schemas()))
            continue
        if user_input == "/stats":
            print(json.dumps(last_stats, ensure_ascii=False, indent=2))
            continue
        if user_input == "/memories":
            for m in agent.memory.list_all():
                ts = time.strftime("%Y-%m-%d", time.localtime(m.created_at))
                print(f"  [{m.id}] ({ts}) {'#'.join(m.tags) or '-'} {m.content}")
            continue
        if user_input.startswith("/remember"):
            body = user_input[len("/remember"):].strip()
            if not body:
                print("用法: /remember <内容> [标签,标签]")
                continue
            parts = body.split(" ", 1)
            content = parts[0]
            tags = [t.strip() for t in parts[1].split(",")] if len(parts) > 1 else []
            m = agent.remember(content, tags)
            print(f"（远黛）记住了 [{m.id}]：{content}")
            continue
        if user_input.startswith("/forget"):
            mid = user_input[len("/forget"):].strip()
            if agent.forget(mid):
                print(f"（远黛）已删除记忆 {mid}")
            else:
                print(f"找不到记忆 {mid}")
            continue

        # ---------- 正常对话/任务 ----------
        def on_step(s):
            if s.kind == "thought" and s.data.get("content"):
                _dim(console, f"  💭 {s.data['content'][:200]}")
            elif s.kind == "error":
                _err(console, s.data.get("error", ""))

        t0 = time.time()
        result = agent.chat(user_input, on_step=on_step)
        last_stats = {
            "model_calls": result.model_calls,
            "tool_calls": result.tool_calls,
            "seconds": round(time.time() - t0, 1),
            "ok": result.ok,
        }
        agent.log_turn(user_input, result.answer)

        if console:
            console.print(Panel(result.answer, title="远黛", border_style="green" if result.ok else "red", expand=False))
        else:
            print(f"\n远黛 > {result.answer}\n")

        if not result.ok:
            _err(console, result.error)


def _dim(console, text: str) -> None:
    if console:
        console.print(f"[dim]{text}[/dim]")
    else:
        print(text)


def _err(console, text: str) -> None:
    if console:
        from rich.console import Console
        Console(stderr=True).print(f"[red]{text}[/red]")
    else:
        print(f"[错误] {text}", file=sys.stderr)

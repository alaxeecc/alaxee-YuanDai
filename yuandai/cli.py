"""远黛命令行交互入口：python -m yuandai"""
from __future__ import annotations

import json
import sys
import time

from .agent import Agent
from .config import load_settings
from .extensions import Extensions
from .models import OpenAICompatibleClient


BANNER = r"""
╭──────────────────────────────────────────────╮
│  远黛 Yuandai Agent  ·  P1                   │
│  命令: /help 查看指令  /quit 退出            │
╰──────────────────────────────────────────────╯
"""


HELP = """可用指令：
  （直接输入）        和我聊天 / 派任务
  /remember <内容> [#标签 #标签]  让我记住一件事
  /memories           查看我记住了什么（含已否定的）
  /forget <id> [原因]  否定一条记忆：不删除，保留原文和经过，但不再作为依据
  /restore <id>       撤回否定
  /model              查看当前连接的模型
  /tools              查看可用工具（含外部服务 MCP 的工具）
  /skills             查看已安装的技能
  /stats              查看上一条任务的使用情况
  /tasks              查看最近的任务（没做完的可以继续）
  /resume [任务编号]   继续一个没做完的任务（不写编号就继续最近一个）
  /evals              用固定的日常任务评估远黛（会调用模型几十次）
  /quit 或 /q         退出
"""


def main() -> None:
    ext = None
    try:
        ext = _main()
    finally:
        if ext:
            ext.close()


def _main():
    try:
        from rich.console import Console
        from rich.panel import Panel
        console = Console()
    except ImportError:
        console = None

    settings = load_settings()
    model_line = f"模型：{settings.model}  @ {settings.base_url}"
    if not settings.api_key:
        note = (
            f"提示：没有读到 API Key（{settings.api_key_env}）。本机模型（Ollama / LM Studio / llama.cpp）"
            "通常不需要；云端 API 需要，请写进项目根目录的 .env 文件或设为环境变量。"
        )
        if console:
            console.print(f"[yellow]{note}[/yellow]")
        else:
            print(note)

    llm = OpenAICompatibleClient(settings)
    ext = Extensions.from_settings(settings)
    if ext.mcp.config_path.exists():
        print("  正在连接外部服务（MCP）……", flush=True)
    ext.start(wait=True)
    for srv in ext.mcp.status()["servers"]:
        if srv["status"] == "error":
            _err(console, f"外部服务 {srv['name']} 连接失败：{srv['error']}")
    if ext.mcp.config_error:
        _err(console, f"data/mcp.json 有问题：{ext.mcp.config_error}")
    agent = Agent(settings, llm, extensions=ext)
    interrupted = agent.tasks.recover()
    last_stats = {}

    if console:
        console.print(BANNER, style="cyan", highlight=False)
        print(f"  {model_line}")
        print(f"  工作目录：{settings.working_dir}   执行命令：{'开' if settings.allow_shell else '关'}")
        print("  输入 /help 查看指令。")
    else:
        print(BANNER)
        print(f"  {model_line}")

    if interrupted:
        print(f"  有 {len(interrupted)} 个任务上次没做完，输入 /tasks 查看，/resume 继续。")

    while True:
        try:
            user_input = input("你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n（再见）")
            return ext
        if not user_input:
            continue

        # ---------- 指令 ----------
        if user_input in ("/quit", "/q", "/exit"):
            print("（远黛）再见。")
            return ext
        if user_input == "/help":
            print(HELP)
            continue
        if user_input == "/tools":
            print("\n".join(f"  - {t['function']['name']}: {t['function']['description']}" for t in agent.tools.schemas()))
            continue
        if user_input == "/skills":
            info = ext.status()
            if not info["skills"]:
                print(f"  （还没有技能。把技能文件夹放进 {info['skill_dirs']['user']} 即可）")
            names = {"enabled": "启用", "disabled": "停用", "pending": "待确认"}
            for sk in info["skills"]:
                print(f"  - {sk['name']} [{names.get(sk['status'], sk['status'])}]：{sk['description']}")
            for e in info["skill_errors"]:
                _err(console, f"  无法读取 {e['path']}：{e['error']}")
            continue
        if user_input == "/model":
            print(f"  {model_line}  temperature={settings.temperature}  key={'已设置' if settings.api_key else '未设置'}")
            continue
        if user_input == "/stats":
            print(json.dumps(last_stats, ensure_ascii=False, indent=2))
            continue
        if user_input == "/memories":
            memories = agent.memory.list_all()
            if not memories:
                print("  （还没有记忆）")
            for m in memories:
                ts = time.strftime("%Y-%m-%d", time.localtime(m.created_at)) if m.created_at else "?"
                tags = " ".join(f"#{t}" for t in m.tags)
                mark = "  [已否定]" if m.status != "active" else ""
                print(f"  [{m.id}] ({ts}){mark} {m.content} {tags}".rstrip())
            continue
        if user_input.startswith("/remember"):
            body = user_input[len("/remember"):].strip()
            if not body:
                print("用法: /remember <内容> [标签,标签]")
                continue
            content, tags = parse_remember(body)
            if not content:
                print("用法: /remember <内容> [#标签 #标签]")
                continue
            m = agent.remember(content, tags)
            print(f"（远黛）记住了 [{m.id}]：{content}")
            continue
        if user_input.startswith("/forget"):
            parts = user_input[len("/forget"):].strip().split(None, 1)
            if not parts:
                print("用法: /forget <id> [原因]")
                continue
            mid, reason = parts[0], (parts[1] if len(parts) > 1 else "")
            if agent.forget(mid, reason):
                print(f"（远黛）已否定记忆 {mid}：不会再把它当作依据，原文保留，可用 /restore {mid} 撤回")
            else:
                print(f"找不到记忆 {mid}")
            continue
        if user_input.startswith("/restore"):
            mid = user_input[len("/restore"):].strip()
            if mid and agent.restore(mid):
                print(f"（远黛）已撤回对记忆 {mid} 的否定")
            else:
                print(f"找不到记忆 {mid}" if mid else "用法: /restore <id>")
            continue

        if user_input == "/tasks":
            from .tasks import summarize
            metas = agent.tasks.list(limit=15)
            if not metas:
                print("  （还没有任务）")
            for m in metas:
                t = summarize(m)
                v = f"  检查：{t['verification']['verdict_text']}" if t["verification"] else ""
                more = "  ← 可以 /resume " + t["task_id"] if t["resumable"] else ""
                print(f"  [{t['task_id']}] {t['status_text']}{v}  {t['goal'][:60]}{more}")
            continue
        if user_input == "/evals":
            from . import evals
            evals.main([])
            continue

        # ---------- 正常对话/任务 ----------
        def on_step(s):
            if s.kind == "thought" and s.data.get("content"):
                _dim(console, f"  💭 {s.data['content'][:200]}")
            elif s.kind == "reasoning_end":
                _dim(console, f"  🤔 想了 {s.data.get('chars', 0)} 字（{s.data.get('seconds', 0)} 秒）")
            elif s.kind == "verify":
                text = f"  检查：{s.data.get('verdict_text', '')}"
                if s.data.get("verdict") != "pass":
                    text += "：" + ("；".join(s.data.get("problems") or []) or s.data.get("reason", ""))
                if s.data.get("repairing"):
                    text += "（正在修正）"
                _dim(console, text)

        t0 = time.time()
        if user_input.startswith("/resume"):
            from .tasks import RESUMABLE
            task_id = user_input[len("/resume"):].strip()
            if not task_id:
                task_id = next((m["task_id"] for m in agent.tasks.list(limit=50)
                                if m.get("status") in RESUMABLE), "")
                if not task_id:
                    print("  （没有需要继续的任务）")
                    continue
            try:
                result = agent.resume(task_id, on_step=on_step)
            except (KeyError, ValueError) as e:
                _err(console, str(e).strip("'\""))
                continue
        else:
            result = agent.chat(user_input, on_step=on_step)
        last_stats = {
            "model_calls": result.model_calls,
            "tool_calls": result.tool_calls,
            "seconds": round(time.time() - t0, 1),
            "ok": result.ok,
        }
        agent.log_turn(user_input, result.answer, result)

        if console:
            console.print(Panel(result.answer, title="远黛", border_style="green" if result.ok else "red", expand=False))
        else:
            print(f"\n远黛 > {result.answer}\n")

        if not result.ok and result.status in ("stopped", "paused", "failed"):
            _dim(console, f"  输入 /resume {result.task_id} 可以接着做")


def parse_remember(body: str) -> tuple[str, list[str]]:
    """“/remember 我喜欢 喝茶 #偏好 #饮食” → ("我喜欢 喝茶", ["偏好", "饮食"])。

    以 # 开头的词是标签，其余全部是内容（内容里可以有空格）。
    """
    words, tags = [], []
    for w in body.split():
        if w.startswith("#") and len(w) > 1:
            tags.extend(t for t in w[1:].split("#") if t)
        else:
            words.append(w)
    return " ".join(words), tags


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

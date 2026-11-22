"""记忆系统 P1：结构化事实记忆 + 对话日志 + 关键词检索。

P1 保持简单可靠（JSONL 文件），为 P3 接入 ALAXEE Personal Intelligence
预留了 MemoryService 接口 —— 换实现不改 Agent 代码。

设计原则（对应 docs/COGNITION_AND_WORKFLOW.md）：
- 记忆写入是"提案 → 确认"：Agent 提出记什么，用户点头才落盘。
- 每条记忆带来源（source）和时间戳，可追溯、可删除。
- 每次对话开始时，按用户输入检索相关记忆注入上下文。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Protocol


@dataclass
class Memory:
    content: str
    tags: list[str] = field(default_factory=list)
    source: str = "user_confirmed"   # user_confirmed / agent_inferred / system
    created_at: float = 0.0
    id: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "Memory":
        return cls(**json.loads(s))


class MemoryService(Protocol):
    """P3 时 ALAXEE Personal Intelligence 通过实现这个接口接入。"""

    def search(self, query: str, limit: int = 5) -> list[Memory]: ...
    def add(self, memory: Memory) -> None: ...
    def delete(self, memory_id: str) -> bool: ...
    def list_all(self) -> list[Memory]: ...


class FileMemoryService:
    """P1 本地实现：JSONL 存储 + 关键词重叠检索。"""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()

    def _load(self) -> list[Memory]:
        out = []
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(Memory.from_json(line))
                    except json.JSONDecodeError:
                        continue
        return out

    def _save(self, memories: list[Memory]) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            for m in memories:
                f.write(m.to_json() + "\n")

    def search(self, query: str, limit: int = 5) -> list[Memory]:
        """关键词重叠打分：query 的词（中文按二元组切分）在记忆内容/标签里出现的次数。"""
        words = _tokenize(query)
        if not words:
            return []
        scored = []
        for m in self._load():
            text = (m.content + " " + " ".join(m.tags)).lower()
            score = sum(text.count(w) for w in words)
            if score > 0:
                scored.append((score, m))
        scored.sort(key=lambda x: -x[0])
        return [m for _, m in scored[:limit]]

    def add(self, memory: Memory) -> None:
        memories = self._load()
        if not memory.id:
            memory.id = f"m{int(time.time()*1000)}"
        memory.created_at = memory.created_at or time.time()
        memories.append(memory)
        self._save(memories)

    def delete(self, memory_id: str) -> bool:
        memories = self._load()
        kept = [m for m in memories if m.id != memory_id]
        if len(kept) == len(memories):
            return False
        self._save(kept)
        return True

    def list_all(self) -> list[Memory]:
        return self._load()


def _tokenize(text: str) -> list[str]:
    """粗分词：中文按二元组（bigram）切，英文/数字按整词。足够 P1 关键词检索用。"""
    text = text.lower()
    tokens: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", text):
        if re.fullmatch(r"[a-z0-9]+", run):
            if len(run) >= 2:
                tokens.append(run)
        else:
            if len(run) == 1:
                tokens.append(run)
            else:
                tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    # 去重保序
    seen, out = set(), []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def format_memory_block(memories: list[Memory]) -> str:
    if not memories:
        return ""
    lines = ["[相关长期记忆]"]
    for m in memories:
        tags = f" #{' #'.join(m.tags)}" if m.tags else ""
        ts = time.strftime("%Y-%m-%d", time.localtime(m.created_at)) if m.created_at else "?"
        lines.append(f"- ({ts}, {m.id}){tags} {m.content}")
    lines.append("（以上记忆来自历史记录，引用前如不确定可先向用户核实）")
    return "\n".join(lines)

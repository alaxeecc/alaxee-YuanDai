"""记忆系统 P1：结构化事实记忆 + 对话日志 + 关键词检索。

P1 保持简单可靠（JSONL 文件），为 P3 接入 ALAXEE Personal Intelligence
预留了 MemoryService 接口 —— 换实现不改 Agent 代码。

设计原则（对应 docs/COGNITION_AND_WORKFLOW.md 与 memory/ 中 PI 的“什么都不删”）：
- 每条记忆带来源（source）和时间戳，可追溯。
- 记忆不删除，只能被否定或纠正：/forget 把记忆标记为“已否定”（negated），
  原文和否定这件事本身都保留，只是不再作为依据注入上下文；/restore 可以撤回否定。
  每次否定/撤回都记在这条记忆的 events 里。
- 每次对话开始时，按用户输入检索相关的有效记忆注入上下文。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path
from typing import Protocol

ACTIVE = "active"
NEGATED = "negated"


@dataclass
class Memory:
    content: str
    tags: list[str] = field(default_factory=list)
    source: str = "user_stated"   # user_stated（用户说的）/ agent_inferred（远黛推测）/ system
    created_at: float = 0.0
    id: str = ""
    status: str = ACTIVE          # active（可作依据）/ negated（已否定，保留但不作依据）
    events: list[dict] = field(default_factory=list)  # 否定、撤回等经过，按时间追加

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "Memory":
        """兼容旧文件：缺少的字段用默认值，未知字段忽略。"""
        data = json.loads(s)
        if data.get("source") == "user_confirmed":  # 旧名称
            data["source"] = "user_stated"
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


class MemoryService(Protocol):
    """P3 时 ALAXEE Personal Intelligence 通过实现这个接口接入。"""

    def search(self, query: str, limit: int = 5) -> list[Memory]: ...
    def add(self, memory: Memory) -> None: ...
    def negate(self, memory_id: str, reason: str = "") -> bool: ...
    def restore(self, memory_id: str) -> bool: ...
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
                    except (json.JSONDecodeError, TypeError):
                        continue
        return out

    def _save(self, memories: list[Memory]) -> None:
        """先写临时文件再替换，写到一半出错也不会损坏原文件。"""
        fd, tmp = tempfile.mkstemp(prefix=".facts-", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                for m in memories:
                    f.write(m.to_json() + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def search(self, query: str, limit: int = 5) -> list[Memory]:
        """关键词重叠打分：query 的词（中文按二元组切分）在记忆内容/标签里出现的次数。

        只返回有效（未被否定）的记忆，被否定的不再作为依据。
        """
        words = _tokenize(query)
        if not words:
            return []
        scored = []
        for m in self._load():
            if m.status != ACTIVE:
                continue
            text = (m.content + " " + " ".join(m.tags)).lower()
            score = sum(text.count(w) for w in words)
            if score > 0:
                scored.append((score, m))
        scored.sort(key=lambda x: -x[0])
        return [m for _, m in scored[:limit]]

    def add(self, memory: Memory) -> None:
        memories = self._load()
        if not memory.id:
            memory.id = _new_id({m.id for m in memories})
        memory.created_at = memory.created_at or time.time()
        memories.append(memory)
        self._save(memories)

    def _set_status(self, memory_id: str, status: str, action: str, reason: str = "") -> bool:
        memories = self._load()
        for m in memories:
            if m.id == memory_id:
                if m.status == status:
                    return True  # 已经是这个状态，不重复记录
                m.status = status
                event = {"at": time.time(), "action": action}
                if reason:
                    event["reason"] = reason
                m.events.append(event)
                self._save(memories)
                return True
        return False

    def negate(self, memory_id: str, reason: str = "") -> bool:
        """否定一条记忆：保留原文与经过，不再作为依据。找不到返回 False。"""
        return self._set_status(memory_id, NEGATED, "negated", reason)

    def restore(self, memory_id: str) -> bool:
        """撤回否定：这条记忆重新作为依据。找不到返回 False。"""
        return self._set_status(memory_id, ACTIVE, "restored")

    def list_all(self) -> list[Memory]:
        return self._load()


def _new_id(existing: set[str]) -> str:
    base = f"m{int(time.time() * 1000)}"
    candidate, n = base, 1
    while candidate in existing:  # 同一毫秒内连续添加时避免重复 id
        candidate = f"{base}-{n}"
        n += 1
    return candidate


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
        origin = "，远黛推测的" if m.source == "agent_inferred" else ""
        lines.append(f"- ({ts}, {m.id}{origin}){tags} {m.content}")
    lines.append("（以上记忆来自历史记录，引用前如不确定可先向用户核实）")
    return "\n".join(lines)

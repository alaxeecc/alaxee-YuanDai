"""配置加载。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"


@dataclass
class Settings:
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    api_key: str = ""
    timeout: int = 120
    working_dir: Path = field(default_factory=Path.cwd)
    max_steps: int = 25
    tool_output_limit: int = 20000
    tool_timeout: int = 120
    allow_shell: bool = True
    allow_write_outside_root: bool = False
    search_provider: str = "duckduckgo"
    tavily_api_key: str = ""
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")

    @property
    def memory_file(self) -> Path:
        return self.data_dir / "memory" / "facts.jsonl"

    @property
    def chat_log(self) -> Path:
        return self.data_dir / "memory" / "chat_history.jsonl"


def load_settings(path: Path | None = None) -> Settings:
    path = path or DEFAULT_CONFIG_PATH
    raw: dict[str, Any] = {}
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    m = raw.get("model", {}) or {}
    b = raw.get("budget", {}) or {}
    p = raw.get("permissions", {}) or {}
    s = raw.get("search", {}) or {}

    key_env = m.get("api_key_env", "YUANDAI_API_KEY")
    working_dir = raw.get("working_dir", ".")
    wd = Path(working_dir)
    if not wd.is_absolute():
        wd = PROJECT_ROOT / wd

    return Settings(
        base_url=m.get("base_url", "https://api.deepseek.com/v1").rstrip("/"),
        model=m.get("model", "deepseek-chat"),
        api_key=os.environ.get(key_env, ""),
        timeout=int(m.get("timeout", 120)),
        working_dir=wd,
        max_steps=int(b.get("max_steps", 25)),
        tool_output_limit=int(b.get("tool_output_limit", 20000)),
        tool_timeout=int(b.get("tool_timeout", 120)),
        allow_shell=bool(p.get("allow_shell", True)),
        allow_write_outside_root=bool(p.get("allow_write_outside_root", False)),
        search_provider=s.get("provider", "duckduckgo"),
        tavily_api_key=os.environ.get(s.get("tavily_api_key_env", "TAVILY_API_KEY"), ""),
    )

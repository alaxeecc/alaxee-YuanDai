"""配置加载。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"


@dataclass
class Settings:
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    api_key: str = ""
    api_key_env: str = "YUANDAI_API_KEY"
    timeout: int = 120
    temperature: float = 0.7
    working_dir: Path = field(default_factory=Path.cwd)
    max_steps: int = 25
    tool_output_limit: int = 20000
    tool_timeout: int = 120
    allow_shell: bool = False             # 执行系统命令：默认关闭，需要在 config.yaml 明确开启
    allow_read_outside_root: bool = False # 读取/列出/搜索工作目录以外的文件：默认关闭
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


def read_env_file(path: Path) -> dict[str, str]:
    """读取简单的 .env 文件（KEY=VALUE，# 开头为注释，值两端的引号会去掉）。

    只用于本机放 API Key 等设置；.env 已被 .gitignore 忽略，不会提交。
    """
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_settings(
    path: Path | None = None,
    env_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    path = path or DEFAULT_CONFIG_PATH
    raw: dict[str, Any] = {}
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    # 真实环境变量优先，其次才是 .env 文件
    env: dict[str, str] = read_env_file(env_path or DEFAULT_ENV_PATH)
    env.update(os.environ if environ is None else environ)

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
        api_key=env.get(key_env, ""),
        api_key_env=key_env,
        timeout=int(m.get("timeout", 120)),
        temperature=float(m.get("temperature", 0.7)),
        working_dir=wd,
        max_steps=int(b.get("max_steps", 25)),
        tool_output_limit=int(b.get("tool_output_limit", 20000)),
        tool_timeout=int(b.get("tool_timeout", 120)),
        allow_shell=bool(p.get("allow_shell", False)),
        allow_read_outside_root=bool(p.get("allow_read_outside_root", False)),
        allow_write_outside_root=bool(p.get("allow_write_outside_root", False)),
        search_provider=s.get("provider", "duckduckgo"),
        tavily_api_key=env.get(s.get("tavily_api_key_env", "TAVILY_API_KEY"), ""),
    )

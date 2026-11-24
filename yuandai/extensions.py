"""扩展：技能（skills）+ 外部服务（MCP），统一挂到 Agent 上。

- 技能：data/skills/、项目里的 skills/、给其他 AI 工具装的 ~/.agents/skills 和 ~/.claude/skills，见 skills.py；
- 外部服务：data/mcp.json 里配置的 MCP 服务，见 mcp_client.py。
两者都与所用的模型无关：换模型不用重新配置。
"""
from __future__ import annotations

from pathlib import Path

from . import config as cfg
from . import skills as sk
from .mcp_client import McpManager
from .skills import SkillLibrary, register_skill_tools, skills_prompt


class Extensions:
    def __init__(self, data_dir: Path, env_path: Path | None = None, builtin_skills: Path | None = None,
                 environ=None, external_skills: list[tuple[str, Path]] | None = None):
        self.data_dir = data_dir
        self.skills = SkillLibrary(
            builtin_dir=builtin_skills or (cfg.PROJECT_ROOT / "skills"),
            user_dir=data_dir / "skills",
            state_file=data_dir / "skills-state.json",
            external_dirs=sk.default_external_dirs() if external_skills is None else external_skills,
        )
        self.mcp = McpManager(
            config_path=data_dir / "mcp.json",
            log_dir=data_dir / "logs",
            env_path=env_path or cfg.DEFAULT_ENV_PATH,
            environ=environ,
        )

    @classmethod
    def from_settings(cls, settings: cfg.Settings, env_path: Path | None = None, environ=None) -> "Extensions":
        return cls(settings.data_dir, env_path=env_path, environ=environ)

    def start(self, wait: bool = False) -> None:
        """连接 mcp.json 里的服务。wait=False 时在后台连接，不拖慢启动。"""
        self.mcp.reload(wait=wait)

    def close(self) -> None:
        self.mcp.close()

    # ---------- 给 Agent ----------
    def attach(self, registry) -> None:
        register_skill_tools(registry, self.skills, allow_shell=lambda: bool(registry.settings.allow_shell))
        registry.add_provider(self.mcp.tools)

    def prompt(self) -> str:
        self.skills.reload()          # 每轮重新扫描：新放进去的技能马上能用
        return skills_prompt(self.skills.catalog())

    # ---------- 给界面 ----------
    def status(self) -> dict:
        from .skills_install import read_sources
        self.skills.reload()
        sources = read_sources(self.skills)
        return {
            "skills": [s.to_dict() | {"installed_from": (sources.get(s.name) or {}).get("url", "") if s.source == "user" else ""}
                       for s in self.skills.skills.values()],
            "skill_errors": self.skills.errors,
            "skill_shadowed": self.skills.shadowed,
            "skill_removed": self.skills.removed(),
            "skill_dirs": {"builtin": str(self.skills.builtin_dir), "user": str(self.skills.user_dir),
                           **{src: str(path) for src, path in self.skills.external_dirs}},
            "mcp": self.mcp.status(),
        }


class SkillsOnly:
    """只有技能、没有外部服务：评估一个 Skill 时用（只放这一个技能，或一个都不放）。"""

    def __init__(self, library: SkillLibrary):
        self.skills = library

    def attach(self, registry) -> None:
        register_skill_tools(registry, self.skills, allow_shell=lambda: bool(registry.settings.allow_shell))

    def prompt(self) -> str:
        return skills_prompt(self.skills.catalog())

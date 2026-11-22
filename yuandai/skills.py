"""技能（Skills）：按开放的 Agent Skills 格式组织的“专门任务做法”。

一个技能 = 一个文件夹，里面有 SKILL.md（开头是 YAML 头信息：name、description，后面是
Markdown 说明），可以附带 scripts/、references/、assets/ 等文件。为 Claude、Codex 等
写的技能大多可以直接放进来用。

渐进加载：平时只把每个技能的名字和一句话描述放进系统提示；任务相关时，模型调用
load_skill 读完整说明，需要时再用 read_skill_file 读附带文件。装很多技能也不会占满上下文。

技能放在两个地方：
- 项目里的 skills/：随仓库提供的技能；
- data/skills/：你自己装的、以及远黛自己写的技能（不提交到 git）。同名时这里优先。

启用状态记在 data/skills-state.json，不改动 SKILL.md 本身。远黛自己写的新技能默认是
“待确认”，用户在界面上启用后才会生效（“远黛提出 → 用户确认 → 生效”）。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ENABLED, DISABLED, PENDING = "enabled", "disabled", "pending"
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_FILE_CHARS = 60_000


@dataclass
class Skill:
    name: str
    description: str
    path: Path                     # 技能文件夹
    source: str                    # builtin（项目自带）/ user（data/skills）
    status: str = ENABLED
    meta: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def skill_md(self) -> Path:
        return self.path / "SKILL.md"

    def body(self) -> str:
        return _split_frontmatter(self.skill_md.read_text(encoding="utf-8-sig"))[1].strip()

    def files(self, limit: int = 60) -> list[str]:
        out = []
        for f in sorted(self.path.rglob("*")):
            if f.is_file() and f.name != "SKILL.md" and not any(p.startswith(".") for p in f.relative_to(self.path).parts):
                out.append(f.relative_to(self.path).as_posix())
                if len(out) >= limit:
                    break
        return out

    def to_dict(self) -> dict:
        return {"name": self.name, "description": self.description, "path": str(self.path),
                "source": self.source, "status": self.status, "warnings": self.warnings,
                "created_by": (self.meta.get("metadata") or {}).get("created-by", "")}


def _split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("\n---", 1)
    if len(parts) < 2:
        return {}, text
    head = parts[0][3:]
    rest = parts[1].split("\n", 1)[1] if "\n" in parts[1] else ""
    try:
        data = yaml.safe_load(head) or {}
    except yaml.YAMLError:
        data = {}
    return (data if isinstance(data, dict) else {}), rest


# ---------------------------------------------------------------- 加载

class SkillLibrary:
    def __init__(self, builtin_dir: Path, user_dir: Path, state_file: Path):
        self.builtin_dir = builtin_dir
        self.user_dir = user_dir
        self.state_file = state_file
        self.skills: dict[str, Skill] = {}
        self.errors: list[dict] = []
        self.reload()

    # ---------- 状态 ----------
    def _read_state(self) -> dict[str, str]:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if v in (ENABLED, DISABLED, PENDING)}
        except (OSError, json.JSONDecodeError, AttributeError):
            return {}

    def _write_state(self, state: dict[str, str]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def set_status(self, name: str, status: str) -> bool:
        if name not in self.skills or status not in (ENABLED, DISABLED):
            return False
        state = self._read_state()
        state[name] = status
        self._write_state(state)
        self.skills[name].status = status
        return True

    # ---------- 读取 ----------
    def reload(self) -> None:
        state = self._read_state()
        skills: dict[str, Skill] = {}
        errors: list[dict] = []
        for source, root in (("builtin", self.builtin_dir), ("user", self.user_dir)):
            if not root.is_dir():
                continue
            for md in sorted(root.glob("*/SKILL.md")):
                skill, err = _load_skill(md, source)
                if err:
                    errors.append({"path": str(md.parent), "error": err})
                    continue
                skill.status = state.get(skill.name, ENABLED)
                if skill.name in skills and source == "user":
                    skill.warnings.append("与项目自带的同名技能重复，使用这一份")
                skills[skill.name] = skill
        self.skills = skills
        self.errors = errors

    def enabled(self) -> list[Skill]:
        return [s for s in self.skills.values() if s.status == ENABLED]

    def get(self, name: str) -> Skill | None:
        return self.skills.get(name)

    # ---------- 远黛自己写技能 ----------
    def save_new(self, name: str, description: str, instructions: str) -> Skill:
        name = name.strip()
        if not NAME_RE.fullmatch(name) or len(name) > 64:
            raise ValueError("技能名只能用小写英文字母、数字和连字符（如 weekly-report），最长 64 个字符")
        description = description.strip()
        if not description or len(description) > 1024:
            raise ValueError("描述必填，最长 1024 个字符；要写清楚“做什么、什么时候用”")
        if not instructions.strip():
            raise ValueError("说明内容不能为空")
        if name in self.skills or (self.user_dir / name).exists():
            raise ValueError(f"已经有叫 {name} 的技能了，请换个名字（已有技能请让用户自己修改）")
        folder = self.user_dir / name
        folder.mkdir(parents=True)
        head = yaml.safe_dump({"name": name, "description": description,
                               "metadata": {"created-by": "yuandai"}}, allow_unicode=True, sort_keys=False)
        (folder / "SKILL.md").write_text(f"---\n{head}---\n\n{instructions.strip()}\n", encoding="utf-8")
        state = self._read_state()
        state[name] = PENDING
        self._write_state(state)
        self.reload()
        return self.skills[name]


def _load_skill(md: Path, source: str) -> tuple[Skill | None, str]:
    try:
        meta, _body = _split_frontmatter(md.read_text(encoding="utf-8-sig"))
    except OSError as e:
        return None, f"读取失败：{e}"
    folder = md.parent
    name = str(meta.get("name") or folder.name).strip()
    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        return None, "SKILL.md 开头缺少 description（技能的用途说明）"
    warnings = []
    if not NAME_RE.fullmatch(name) or len(name) > 64:
        warnings.append("技能名不符合规范（应为小写字母、数字、连字符）")
    if name != folder.name:
        warnings.append(f"技能名 {name} 与文件夹名 {folder.name} 不一致")
    return Skill(name=name, description=" ".join(desc.split())[:1024], path=folder,
                 source=source, meta=meta, warnings=warnings), ""


# ---------------------------------------------------------------- 给模型的部分

def skills_prompt(skills: list[Skill]) -> str:
    if not skills:
        return ""
    lines = ["## 可用技能",
             "以下是已安装的技能（某类任务的具体做法）。当用户的任务和某个技能相关时，先调用 load_skill 读取完整说明，"
             "再按说明去做；不相关就不要加载。"]
    lines += [f"- {s.name}：{s.description}" for s in skills]
    return "\n".join(lines)


def register_skill_tools(registry, library: SkillLibrary) -> None:
    from .tools import Tool

    def load_skill(name: str) -> str:
        s = library.get(name)
        if not s or s.status != ENABLED:
            names = ", ".join(x.name for x in library.enabled()) or "（没有）"
            return f"错误：没有可用的技能 {name}。可用技能：{names}"
        files = s.files()
        parts = [f"# 技能：{s.name}", f"技能目录：{s.path}", "", s.body()]
        if files:
            parts += ["", "## 这个技能附带的文件", *[f"- {f}" for f in files],
                      "", "需要时用 read_skill_file 读取上面的文件。说明里要求运行脚本时，用 run_command 执行"
                      "（需要用户在设置里开启“执行系统命令”），脚本路径写成技能目录下的完整路径。"]
        return "\n".join(parts)

    def read_skill_file(name: str, path: str) -> str:
        s = library.get(name)
        if not s or s.status != ENABLED:
            return f"错误：没有可用的技能 {name}"
        root = s.path.resolve()
        target = (root / path).resolve()
        if not (target == root or root in target.parents):
            return "错误：只能读取技能目录里的文件"
        if not target.is_file():
            return f"错误：技能 {name} 里没有文件 {path}"
        text = target.read_text(encoding="utf-8", errors="replace")
        if len(text) > MAX_FILE_CHARS:
            text = text[:MAX_FILE_CHARS] + f"\n…（文件过长已截断，共 {len(text)} 字符）"
        return text

    def save_skill(name: str, description: str, instructions: str) -> str:
        try:
            s = library.save_new(name, description, instructions)
        except ValueError as e:
            return f"错误：{e}"
        return (f"已保存新技能 {s.name}，状态是“待确认”：用户在远黛界面的“Skills / MCP”页启用后才会生效。"
                f"请告诉用户这个技能做什么，并提醒他去确认。文件位置：{s.skill_md}")

    registry.register(Tool(
        name="load_skill",
        description="读取一个已安装技能的完整说明。任务和“可用技能”列表里的某个技能相关时先调用它，再按说明执行。",
        parameters={"type": "object", "properties": {"name": {"type": "string", "description": "技能名"}},
                    "required": ["name"]},
        fn=load_skill,
        read_only=True,
    ))
    registry.register(Tool(
        name="read_skill_file",
        description="读取技能目录里附带的文件（参考资料、模板、脚本源码等）。路径相对于技能目录。",
        parameters={"type": "object", "properties": {
            "name": {"type": "string", "description": "技能名"},
            "path": {"type": "string", "description": "文件路径，相对于技能目录，例如 references/guide.md"}},
            "required": ["name", "path"]},
        fn=read_skill_file,
        read_only=True,
    ))
    registry.register(Tool(
        name="save_skill",
        description=("把一套反复用得上的做法保存成新技能（例如用户纠正过你、或你摸索出了可靠的步骤）。"
                     "只在用户同意或明确要求时调用。保存后是“待确认”状态，用户启用后才生效。"),
        parameters={"type": "object", "properties": {
            "name": {"type": "string", "description": "技能名：小写英文、数字、连字符，如 weekly-report"},
            "description": {"type": "string", "description": "一句话说明做什么、什么时候用（模型据此判断是否加载）"},
            "instructions": {"type": "string", "description": "完整做法，Markdown 格式：步骤、注意事项、例子"}},
            "required": ["name", "description", "instructions"]},
        fn=save_skill,
    ))

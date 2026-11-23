"""技能（Skills）：按开放的 Agent Skills 格式（https://agentskills.io）组织的“专门任务做法”。

一个技能 = 一个文件夹，里面有 SKILL.md（开头是 YAML 头信息：name、description，后面是
Markdown 说明），可以附带 scripts/、references/、assets/、evals/ 等文件。为 Claude、Codex 等
写的技能大多可以直接放进来用。

渐进加载：平时只把每个技能的名字和一句话描述放进系统提示；任务相关时，模型调用
load_skill 读完整说明，需要时再用 read_skill_file 读附带文件。装很多技能也不会占满上下文。
用户也可以在消息开头写 /技能名 直接指定用哪个技能。

技能从这几个地方读（同名时前面的优先，后面的被盖住并在界面上提示）：
- data/skills/：你在界面上装的、你自己放进去的、远黛自己写的（不提交到 git）；
- 项目里的 skills/：随仓库提供的；
- ~/.agents/skills/、~/.claude/skills/：给其他 AI 工具装的技能（跨工具通用的位置），只读。

启用状态记在 data/skills-state.json，不改动 SKILL.md 本身。远黛自己写的技能写好就生效
（和“从纠正里学”一样，用户在 Skills 页看到不对的可以停用或删除）。

版本：每个技能有“版本”（头信息 metadata.version，没写就空）和“指纹”（全部文件内容的哈希）。
data/skills 里的技能被更新、回滚或删除时，旧的一份完整保留在 data/skills-history/，可以恢复。
任务记录里写明用了哪个技能的哪个版本（load_skill 的结果和 skill.loaded 事件）。

远黛自己的扩展字段（都放在 metadata 里，其他工具会忽略）：
- metadata.yuandai-model: strong —— 加载这个技能后换成“复杂任务”模型来做；
正文里的“## 验收标准”（或 Acceptance criteria）一节：用了这个技能的任务，检查员会逐条对照。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ENABLED, DISABLED, PENDING = "enabled", "disabled", "pending"
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_FILE_CHARS = 60_000
MAX_SCAN_DIRS = 2000
SOURCE_ORDER = ("user", "builtin", "agents", "claude")          # 同名时前面的优先
SOURCE_TEXT = {"user": "你装的", "builtin": "项目自带", "agents": "~/.agents/skills",
               "claude": "~/.claude/skills"}
READ_ONLY_SOURCES = {"builtin", "agents", "claude"}           # 不能在远黛里改 / 删
_CRITERIA_HEAD = re.compile(r"^(#{1,4})\s*(验收标准|完成标准|验收条件|acceptance criteria|success criteria)\s*[:：]?\s*$",
                            re.I | re.M)
# allowed-tools（实验字段）里常见的写法 → 远黛的工具
_TOOL_MAP = {"bash": "run_command", "shell": "run_command", "read": "read_file", "write": "write_file",
             "edit": "write_file", "glob": "list_files", "grep": "search_files", "ls": "list_files",
             "webfetch": "web_fetch", "websearch": "web_search"}
SCRIPT_SUFFIXES = {".py", ".sh", ".js", ".mjs", ".ts", ".ps1", ".bat", ".rb", ".pl"}


@dataclass
class Skill:
    name: str
    description: str
    path: Path                     # 技能文件夹
    source: str                    # user / builtin / agents / claude
    status: str = ENABLED
    meta: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    _fingerprint: str = ""

    @property
    def skill_md(self) -> Path:
        return self.path / "SKILL.md"

    @property
    def version(self) -> str:
        md = self.meta.get("metadata") if isinstance(self.meta.get("metadata"), dict) else {}
        v = md.get("version", self.meta.get("version", ""))
        return str(v).strip() if v is not None else ""

    @property
    def created_by(self) -> str:
        md = self.meta.get("metadata") if isinstance(self.meta.get("metadata"), dict) else {}
        return str(md.get("created-by", "") or "")

    @property
    def model(self) -> str:
        md = self.meta.get("metadata") if isinstance(self.meta.get("metadata"), dict) else {}
        return str(md.get("yuandai-model", "") or "").strip().lower()

    @property
    def model_invocable(self) -> bool:
        """disable-model-invocation: true 的技能不放进目录，只能由用户用 /技能名 指定。"""
        return not _truthy(self.meta.get("disable-model-invocation"))

    @property
    def read_only(self) -> bool:
        return self.source in READ_ONLY_SOURCES

    def body(self) -> str:
        return _split_frontmatter(self.skill_md.read_text(encoding="utf-8-sig"))[1].strip()

    def files(self, limit: int = 60) -> list[str]:
        out = []
        for rel in _walk(self.path):
            if rel != "SKILL.md":
                out.append(rel)
                if len(out) >= limit:
                    break
        return out

    def fingerprint(self) -> str:
        """全部文件内容的哈希（前 12 位）：内容一样指纹就一样，改过一个字就不同。"""
        if not self._fingerprint:
            self._fingerprint = folder_fingerprint(self.path)
        return self._fingerprint

    def criteria(self) -> list[str]:
        """正文里“验收标准”一节的每一条。"""
        try:
            return extract_criteria(self.body())
        except OSError:
            return []

    def allowed_tools(self) -> list[str]:
        raw = self.meta.get("allowed-tools") or ""
        items = raw.split() if isinstance(raw, str) else [str(x) for x in raw] if isinstance(raw, list) else []
        return [i for i in items if i]

    def needs_shell(self) -> bool:
        """要运行脚本：有 scripts/ 或脚本文件，或者 allowed-tools 里有 Bash。"""
        if any(t.split("(")[0].lower() in ("bash", "shell") for t in self.allowed_tools()):
            return True
        return any(f.startswith("scripts/") or Path(f).suffix.lower() in SCRIPT_SUFFIXES for f in self.files(200))

    def evals_file(self) -> Path | None:
        p = self.path / "evals" / "evals.json"
        return p if p.is_file() else None

    def to_dict(self) -> dict:
        tools = self.allowed_tools()
        return {"name": self.name, "description": self.description, "path": str(self.path),
                "source": self.source, "source_text": SOURCE_TEXT.get(self.source, self.source),
                "status": self.status, "warnings": self.warnings, "created_by": self.created_by,
                "version": self.version, "fingerprint": self.fingerprint(), "read_only": self.read_only,
                "license": str(self.meta.get("license") or ""),
                "compatibility": str(self.meta.get("compatibility") or ""),
                "allowed_tools": tools, "maps_to": sorted({_TOOL_MAP[t.split("(")[0].lower()] for t in tools
                                                           if t.split("(")[0].lower() in _TOOL_MAP}),
                "needs_shell": self.needs_shell(), "model": self.model, "model_invocable": self.model_invocable,
                "criteria": self.criteria(), "has_evals": self.evals_file() is not None,
                "files": len(self.files(1000))}


def _truthy(v) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() in ("true", "yes", "1"))


SKIP_DIRS = {"node_modules", "__pycache__"}
MAX_WALK_FILES = 5000


def _walk(folder: Path) -> list[str]:
    """技能文件夹里的文件（相对路径，排好序）：跳过 . 开头的、node_modules、__pycache__；最多 5000 个。"""
    out: list[str] = []
    stack = [folder]
    while stack and len(out) < MAX_WALK_FILES:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir(), reverse=True)
        except OSError:
            continue
        for e in entries:
            if e.name.startswith(".") or e.name in SKIP_DIRS:
                continue
            if e.is_dir():
                stack.append(e)
            elif e.is_file():
                out.append(e.relative_to(folder).as_posix())
    return sorted(out)[:MAX_WALK_FILES]


def folder_fingerprint(folder: Path) -> str:
    h = hashlib.sha256()
    for rel in _walk(folder):
        h.update(rel.encode() + b"\0")
        try:
            h.update((folder / rel).read_bytes())
        except OSError:
            pass
        h.update(b"\0")
    return h.hexdigest()[:12]


def extract_criteria(body: str) -> list[str]:
    m = _CRITERIA_HEAD.search(body or "")
    if not m:
        return []
    level = len(m.group(1))
    rest = body[m.end():]
    nxt = re.search(rf"^#{{1,{level}}}\s", rest, re.M)
    section = rest[:nxt.start()] if nxt else rest
    items = []
    for line in section.splitlines():
        t = re.sub(r"^\s*(?:[-*+]|\d+[.)、]|\[[ xX]\])\s*", "", line).strip()
        if t:
            items.append(t[:300])
    return items[:20]


def _quote_colon_values(head: str) -> str:
    """别的工具能接受、但严格来说不合法的 YAML（值里有冒号没加引号）：给这样的值加上引号。"""
    out = []
    for line in head.splitlines():
        m = re.match(r"^(\s*[A-Za-z][\w-]*):\s+(.+)$", line)
        if m and ": " in m.group(2) and m.group(2)[0] not in "\"'|>[{":
            out.append(f"{m.group(1)}: {json.dumps(m.group(2), ensure_ascii=False)}")
        else:
            out.append(line)
    return "\n".join(out)


def _split_frontmatter(text: str) -> tuple[dict, str]:
    meta, body, _err = _parse_frontmatter(text)
    return meta, body


def _parse_frontmatter(text: str) -> tuple[dict, str, str]:
    """返回 (头信息, 正文, 错误)。头信息解析不了时先试着修一下（见 _quote_colon_values）。"""
    text = text.replace("\r\n", "\n")
    if not text.startswith("---"):
        return {}, text, ""
    parts = text.split("\n---", 1)
    if len(parts) < 2:
        return {}, text, "头信息没有结束的 ---"
    head = parts[0][3:]
    rest = parts[1].split("\n", 1)[1] if "\n" in parts[1] else ""
    for attempt in (head, _quote_colon_values(head)):
        try:
            data = yaml.safe_load(attempt) or {}
            return (data if isinstance(data, dict) else {}), rest, ""
        except yaml.YAMLError as e:
            err = str(e).splitlines()[0]
    return {}, rest, f"头信息不是合法的 YAML：{err}"


def default_external_dirs() -> list[tuple[str, Path]]:
    home = Path.home()
    return [("agents", home / ".agents" / "skills"), ("claude", home / ".claude" / "skills")]


# ---------------------------------------------------------------- 加载

class SkillLibrary:
    def __init__(self, builtin_dir: Path | None, user_dir: Path, state_file: Path,
                 external_dirs: list[tuple[str, Path]] | None = None, history_dir: Path | None = None):
        self.builtin_dir = builtin_dir
        self.user_dir = user_dir
        self.state_file = state_file
        self.external_dirs = list(external_dirs or [])
        self.history_dir = history_dir or (state_file.parent / "skills-history")
        self.skills: dict[str, Skill] = {}
        self.shadowed: list[dict] = []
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
    def roots(self) -> list[tuple[str, Path]]:
        out: list[tuple[str, Path]] = [("user", self.user_dir)]
        if self.builtin_dir is not None:
            out.append(("builtin", self.builtin_dir))
        out += self.external_dirs
        return out

    def reload(self) -> None:
        state = self._read_state()
        skills: dict[str, Skill] = {}
        shadowed: list[dict] = []
        errors: list[dict] = []
        for source, root in self.roots():
            for md in _scan(root):
                skill, err = _load_skill(md, source)
                if err:
                    errors.append({"path": str(md.parent), "error": err})
                    continue
                if skill.name in skills:                   # 前面的（优先级高的）已经有了
                    winner = skills[skill.name]
                    winner.warnings.append(f"{SOURCE_TEXT.get(source, source)}里也有同名的 Skill，用的是这一份")
                    shadowed.append({"name": skill.name, "path": str(skill.path), "source": source})
                    continue
                skill.status = state.get(skill.name, ENABLED)
                skills[skill.name] = skill
        self.skills, self.shadowed, self.errors = skills, shadowed, errors

    def enabled(self) -> list[Skill]:
        return [s for s in self.skills.values() if s.status == ENABLED]

    def catalog(self) -> list[Skill]:
        """放进系统提示目录里的：启用的、允许模型自己决定使用的。"""
        return [s for s in self.enabled() if s.model_invocable]

    def get(self, name: str) -> Skill | None:
        return self.skills.get(name)

    # ---------- 用户指定：/技能名 ----------
    def explicit(self, text: str) -> tuple[Skill | None, str]:
        """消息开头是 /技能名：返回 (技能, 去掉指令后的话)；不是或技能不可用返回 (None, 原文)。"""
        m = re.match(r"^\s*/([a-z0-9][a-z0-9-]{0,63})(?:\s+|$)(.*)$", text or "", re.S)
        if not m:
            return None, text
        s = self.get(m.group(1))
        if s is None or s.status != ENABLED:
            return None, text
        return s, m.group(2).strip()

    # ---------- 历史版本（只对 data/skills 里的） ----------
    def archive(self, name: str, reason: str) -> dict | None:
        """把 data/skills/<name> 现在的一份完整复制到历史里。返回这条历史记录。"""
        folder = self.user_dir / name
        if not (folder / "SKILL.md").is_file():
            return None
        s = self.get(name)
        meta, _b = _split_frontmatter((folder / "SKILL.md").read_text(encoding="utf-8-sig"))
        version = s.version if s and s.path == folder else str((meta.get("metadata") or {}).get("version", "") or "")
        entry_id = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
        dest = self.history_dir / name / entry_id
        shutil.copytree(folder, dest / "skill")
        info = {"id": entry_id, "reason": reason, "version": version, "fingerprint": folder_fingerprint(folder),
                "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        (dest / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        return info

    def history(self, name: str) -> list[dict]:
        root = self.history_dir / name
        out = []
        if root.is_dir():
            for d in sorted(root.iterdir(), reverse=True):
                try:
                    out.append(json.loads((d / "info.json").read_text(encoding="utf-8")))
                except (OSError, json.JSONDecodeError):
                    continue
        return out

    def removed(self) -> list[dict]:
        """删掉了、还能恢复的技能（历史里最近一条是“删除前”，并且现在没有同名的）。"""
        out = []
        if self.history_dir.is_dir():
            for d in sorted(self.history_dir.iterdir()):
                if d.is_dir() and d.name not in self.skills:
                    h = self.history(d.name)
                    if h and h[0].get("reason") == "removed":
                        out.append({"name": d.name, **h[0]})
        return out

    def restore(self, name: str, entry_id: str) -> Skill:
        """换回历史里的某个版本；现在这一份先存进历史（随时可以再换回来）。"""
        src = self.history_dir / name / entry_id / "skill"
        if not re.fullmatch(r"[\w-]+", entry_id or "") or not (src / "SKILL.md").is_file():
            raise ValueError("找不到这个历史版本")
        folder = self.user_dir / name          # 别处的同名技能不动；恢复后 data/skills 里的这份优先
        if folder.exists():
            self.archive(name, "rollback")
            shutil.rmtree(folder)
        folder.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, folder)
        self.reload()
        return self.skills[name]

    def remove(self, name: str) -> dict:
        """删除 data/skills 里的技能：先完整存进历史（可以恢复），再从技能列表里拿掉。"""
        s = self.get(name)
        if s is None:
            raise KeyError(name)
        if s.read_only:
            raise ValueError(f"这个 Skill 来自{SOURCE_TEXT.get(s.source, s.source)}，远黛不改动它；不想用可以点“停用”")
        info = self.archive(name, "removed")
        shutil.rmtree(s.path)
        state = self._read_state()
        state.pop(name, None)
        self._write_state(state)
        self.reload()
        return info or {}

    # ---------- 远黛自己写技能 ----------
    def save_new(self, name: str, description: str, instructions: str) -> Skill:
        """远黛写一个新技能，或改进她自己以前写的（旧版本存进历史）。写好就生效。"""
        name = name.strip()
        if not NAME_RE.fullmatch(name) or len(name) > 64:
            raise ValueError("技能名只能用小写英文字母、数字和连字符（如 weekly-report），最长 64 个字符")
        description = description.strip()
        if not description or len(description) > 1024:
            raise ValueError("描述必填，最长 1024 个字符；要写清楚“做什么、什么时候用”")
        if not instructions.strip():
            raise ValueError("说明内容不能为空")
        existing = self.get(name)
        folder = self.user_dir / name
        version = 1
        if existing is not None or folder.exists():
            mine = existing is not None and existing.source == "user" and existing.created_by == "yuandai"
            if not mine:
                raise ValueError(f"已经有叫 {name} 的技能了，而且不是你写的（用户装的或自带的不能改），请换个名字")
            try:
                version = int(existing.version or "1") + 1
            except ValueError:
                version = 2
            self.archive(name, "updated")
        folder.mkdir(parents=True, exist_ok=True)
        head = yaml.safe_dump({"name": name, "description": description,
                               "metadata": {"created-by": "yuandai", "version": str(version)}},
                              allow_unicode=True, sort_keys=False)
        (folder / "SKILL.md").write_text(f"---\n{head}---\n\n{instructions.strip()}\n", encoding="utf-8")
        state = self._read_state()
        if state.get(name) != DISABLED:
            state[name] = ENABLED
        self._write_state(state)
        self.reload()
        return self.skills[name]


def _scan(root: Path) -> list[Path]:
    """root 下面每个含 SKILL.md 的子文件夹（直接子文件夹；跳过 . 开头的）。有上限，防止扫描失控。"""
    if not root or not root.is_dir():
        return []
    out = []
    try:
        for i, d in enumerate(sorted(root.iterdir())):
            if i >= MAX_SCAN_DIRS:
                break
            if d.is_dir() and not d.name.startswith(".") and (d / "SKILL.md").is_file():
                out.append(d / "SKILL.md")
    except OSError:
        return out
    return out


def _load_skill(md: Path, source: str) -> tuple[Skill | None, str]:
    """宽松读取（和开放标准建议的一样）：名字不规范只提示；没有描述或头信息完全读不了才跳过。"""
    try:
        meta, _body, err = _parse_frontmatter(md.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as e:
        return None, f"读取失败：{e}"
    if err:
        return None, err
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

SKILL_TAG = "<skill_content name=\""


def skills_prompt(skills: list[Skill]) -> str:
    if not skills:
        return ""
    lines = ["## 可用技能",
             "以下是已安装的技能（某类任务的具体做法）。当用户的任务和某个技能相关时，先调用 load_skill 读取完整说明，"
             "再按说明去做；不相关就不要加载。用户在消息开头写 /技能名 时，就是指定要用那个技能（说明会直接附在消息里）。"]
    lines += [f"- {s.name}：{s.description}" for s in skills]
    return "\n".join(lines)


def skill_content(s: Skill, allow_shell: bool = True) -> str:
    """技能的完整说明，包在 <skill_content> 里（模型能分清哪些是技能说明；也用来认出“已经加载过”）。"""
    version = f"版本 {s.version}，" if s.version else ""
    parts = [f'{SKILL_TAG}{s.name}">', f"# 技能：{s.name}（{version}指纹 {s.fingerprint()}）", "", s.body(), "",
             f"技能目录：{s.path}", "技能里写的相对路径都相对于这个目录。"]
    if s.meta.get("compatibility"):
        parts.append(f"运行环境要求：{s.meta['compatibility']}")
    files = s.files()
    if files:
        parts += ["", "这个技能附带的文件（需要时用 read_skill_file 读取）：", *[f"- {f}" for f in files]]
    if s.needs_shell():
        parts.append("说明里要求运行脚本时，用 run_command 执行，脚本路径写成技能目录下的完整路径。" if allow_shell else
                     "这个技能要运行脚本，但用户没有开启“执行系统命令”：不能运行时，请告诉用户在“设置”里开启它。")
    crit = s.criteria()
    if crit:
        parts += ["", "做完后会有检查员按上面的“验收标准”逐条核对。"]
    parts.append("</skill_content>")
    return "\n".join(parts)


def loaded_skill_names(messages: list[dict]) -> list[str]:
    """这个任务里已经加载过的技能（按顺序、不重复）。"""
    out: list[str] = []
    for m in messages:
        content = m.get("content")
        if not isinstance(content, str) or SKILL_TAG not in content:
            continue
        for name in re.findall(r'<skill_content name="([^"]+)">', content):
            if name not in out:
                out.append(name)
    return out


def register_skill_tools(registry, library: SkillLibrary, allow_shell=lambda: True) -> None:
    """load_skill / read_skill_file 只在有可用技能时出现（技能名限定在现有的范围里，模型不会编名字）；save_skill 一直在。"""
    from .tools import Tool

    def load_skill(name: str) -> str:
        s = library.get(name)
        if not s or s.status != ENABLED:
            names = ", ".join(x.name for x in library.catalog()) or "（没有）"
            return f"错误：没有可用的技能 {name}。可用技能：{names}"
        return skill_content(s, allow_shell=allow_shell())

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
            before = library.get(name.strip())
            s = library.save_new(name, description, instructions)
        except ValueError as e:
            return f"错误：{e}"
        what = f"已更新你写的技能 {s.name}（第 {s.version} 版，上一版保留在历史里）" if before else f"已保存新技能 {s.name}"
        return (f"{what}，现在就生效。请用一两句话告诉用户这个技能做什么、什么时候会用；"
                f"用户觉得不对可以在“Skills / MCP”页停用或删除。文件位置：{s.skill_md}")

    save_tool = Tool(
        name="save_skill",
        description=("把一套反复用得上的做法保存成技能（例如用户纠正过你几次、或你摸索出了可靠的步骤），"
                     "或改进你自己以前写的技能（同名覆盖，旧版本自动保留）。保存后马上生效。"
                     "写之前先 load_skill skill-writing 看怎么写好。"),
        parameters={"type": "object", "properties": {
            "name": {"type": "string", "description": "技能名：小写英文、数字、连字符，如 weekly-report"},
            "description": {"type": "string", "description": "一句话说明做什么、什么时候用（模型据此判断是否加载）"},
            "instructions": {"type": "string", "description": "完整做法，Markdown 格式：步骤、注意事项、例子；"
                                                             "可以有一节“## 验收标准”，列出做完要满足的条件"}},
            "required": ["name", "description", "instructions"]},
        fn=save_skill,
    )
    registry.register(save_tool)

    def provide() -> list:
        names = [s.name for s in library.catalog()]
        enabled = [s.name for s in library.enabled()]
        if not enabled:
            return []
        name_schema: dict = {"type": "string", "description": "技能名"}
        if names:
            name_schema["enum"] = names
        tools = [Tool(
            name="read_skill_file",
            description="读取技能目录里附带的文件（参考资料、模板、脚本源码等）。路径相对于技能目录。",
            parameters={"type": "object", "properties": {
                "name": {"type": "string", "description": "技能名", "enum": enabled},
                "path": {"type": "string", "description": "文件路径，相对于技能目录，例如 references/guide.md"}},
                "required": ["name", "path"]},
            fn=read_skill_file, read_only=True, bookkeeping=True,
        )]
        if names:
            tools.insert(0, Tool(
                name="load_skill",
                description="读取一个已安装技能的完整说明。任务和“可用技能”列表里的某个技能相关时先调用它，再按说明执行。",
                parameters={"type": "object", "properties": {"name": name_schema}, "required": ["name"]},
                fn=load_skill, read_only=True, bookkeeping=True,
            ))
        return tools

    registry.add_provider(provide)

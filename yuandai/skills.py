"""技能（Skills）：按开放的 Agent Skills 格式（https://agentskills.io）组织的“专门任务做法”。

一个技能 = 一个文件夹，里面有 SKILL.md（开头是 YAML 头信息：name、description，后面是
Markdown 说明），可以附带 scripts/、references/、assets/、evals/ 等文件。为 Claude、Codex 等
写的技能大多可以直接放进来用。

渐进加载：平时只把每个技能的名字和一句话描述放进系统提示；遇到相关的任务，由她自己判断
该用哪个（可以几个一起用），调用 load_skill 读完整说明，需要时再用 read_skill_file 读附带文件。
装很多技能也不会占满上下文。不需要用户指定用哪个技能（用户决定：选技能是她的事）。

技能从这几个地方读（同名时前面的优先，后面的被盖住并在界面上提示）：
- data/skills/：你在界面上装的、你自己放进去的、远黛自己写的（不提交到 git）；
- 项目里的 skills/：随仓库提供的；
- ~/.agents/skills/、~/.claude/skills/：给其他 AI 工具装的技能（跨工具通用的位置），只读。

启用状态记在 data/skills-state.json，不改动 SKILL.md 本身。远黛自己写的技能写好就生效
（和“从纠正里学”一样，用户在 Skills 页看到不对的可以停用或删除）。她自己练习时也会写技能（验证过才保存），
她写的技能在实践里常帮倒忙的，她会自己停用（evolve.py，docs/EVOLVE.md）——用户插手只是加快，不是必须。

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
MAX_NAME = 64
MAX_DESCRIPTION = 1024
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
             "edit": "edit_file", "multiedit": "edit_file", "glob": "find_files", "grep": "search_files", "ls": "list_files",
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
                "needs_shell": self.needs_shell(), "model": self.model,
                "criteria": self.criteria(), "has_evals": self.evals_file() is not None,
                "files": len(self.files(1000))}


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
        """放进系统提示目录里的：所有启用的。

        其他工具的 disable-model-invocation: true（“只能用户用 /命令 调用”）这里不采用：远黛没有手动指定，
        选不选技能由她自己判断；不想让她用的技能，在 Skills 页停用。"""
        return self.enabled()

    def get(self, name: str) -> Skill | None:
        return self.skills.get(name)

    # ---------- 历史版本（只对 data/skills 里的） ----------
    def archive(self, name: str, reason: str, note: str = "") -> dict | None:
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
                "at": time.strftime("%Y-%m-%d %H:%M:%S"), **({"note": note} if note else {})}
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

    def remove(self, name: str, note: str = "") -> dict:
        """删除 data/skills 里的技能：先完整存进历史（可以恢复），再从技能列表里拿掉。note：为什么删（远黛替他删的时候写）。"""
        s = self.get(name)
        if s is None:
            raise KeyError(name)
        if s.read_only:
            raise ValueError(f"这个 Skill 来自{SOURCE_TEXT.get(s.source, s.source)}，远黛不改动它；不想用可以点“停用”")
        info = self.archive(name, "removed", note)
        shutil.rmtree(s.path)
        state = self._read_state()
        state.pop(name, None)
        self._write_state(state)
        self.reload()
        return info or {}

    # ---------- 远黛自己写技能 ----------
    # ⑥-2 带附带文件的技能：准入的顶层文件夹、单文件/总量上限（沙箱自测那套）
    ADMISSION_DIRS = ("scripts/", "evals/", "references/", "assets/")
    ADMISSION_MAX_FILE = 200_000
    ADMISSION_MAX_TOTAL = 1_000_000

    def _admit_files(self, name: str, files: dict) -> dict[str, str]:
        """带附带文件的保存先过沙箱自测（⑥-2，12-09）：路径/大小/后缀合规、.py 编译过、evals/evals.json 结构对，
        全过了才准进 data/skills/。没过：把哪一条不过带回去（ValueError），旧版一个字节不动；
        沙箱里那份（data/sandbox/skill-admit/<名字>）留着，她对着改好了再存。"""
        import py_compile
        if not isinstance(files, dict):
            raise ValueError("files 要是键值对：键 = 技能内相对路径（如 scripts/run.py），值 = 文件内容")
        out: dict[str, str] = {}
        for raw_key, content in files.items():
            key = str(raw_key or "").strip().replace("\\", "/")
            if not key or key.startswith("/") or ".." in key.split("/"):
                raise ValueError(f"附带文件的路径不对（{raw_key}）：要用技能内的相对路径，如 scripts/run.py")
            if not any(key.startswith(p) for p in self.ADMISSION_DIRS) or "/" not in key:
                raise ValueError("附带文件只能放在 "
                                 + "、".join(d.rstrip("/") for d in self.ADMISSION_DIRS) + f" 里（{key}）")
            if key.startswith("scripts/") and Path(key).suffix.lower() not in SCRIPT_SUFFIXES:
                raise ValueError(f"scripts/ 里要放能执行的脚本（{'、'.join(sorted(SCRIPT_SUFFIXES))}）：{key}")
            if key.startswith("evals/") and key != "evals/evals.json":
                raise ValueError("evals/ 只收 evals.json 这一个文件")
            if not isinstance(content, str) or not content.strip():
                raise ValueError(f"{key} 的内容要是非空的文字")
            if len(content) > self.ADMISSION_MAX_FILE:
                raise ValueError(f"{key} 太长（{len(content)} 字符，最多 {self.ADMISSION_MAX_FILE}）")
            out[key] = content
        if not out:
            return {}
        if sum(len(t) for t in out.values()) > self.ADMISSION_MAX_TOTAL:
            raise ValueError(f"附带文件加起来太长（最多 {self.ADMISSION_MAX_TOTAL} 字符）")
        stage = self.user_dir.parent / "sandbox" / "skill-admit" / name
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        for key, text in out.items():
            p = stage / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        problems: list[str] = []
        for key in sorted(out):
            if key.endswith(".py"):
                try:
                    py_compile.compile(str(stage / key), doraise=True)
                except py_compile.PyCompileError as e:
                    problems.append(f"{key} 编译不过：{e.msg}")
        if "evals/evals.json" in out:
            from .skill_evals import load_evals
            try:
                load_evals(stage)
            except ValueError as e:
                problems.append(str(e))
        if problems:
            raise ValueError("沙箱自测没过（" + "；".join(problems) + f"）。改好了再存；没过的那份留在 {stage} 对着改")
        shutil.rmtree(stage, ignore_errors=True)        # 过了：清掉暂存（正式份马上写进技能文件夹）
        return out

    @staticmethod
    def _valid_args(name: str, description: str, instructions: str) -> str:
        name = name.strip()
        if not NAME_RE.fullmatch(name) or len(name) > MAX_NAME:
            raise ValueError("技能名只能用小写英文字母、数字和连字符（如 weekly-report），最长 64 个字符")
        description = description.strip()
        if not description or len(description) > MAX_DESCRIPTION:
            raise ValueError("描述必填，最长 1024 个字符；要写清楚“做什么、什么时候用”")
        if not instructions.strip():
            raise ValueError("说明内容不能为空")
        return name

    def stage_new(self, name: str, description: str, instructions: str, files: dict) -> Path:
        """带脚本的技能：不直接进库，暂存 + 后台真跑自测（⑥-2 第 2 层，skill_admit.tick 负责跑和入库）。
        layer1 检查（_admit_files）先过；带脚本必须自带 evals/evals.json（她自己的题）——没题不收。
        暂存 = 完整技能（能直接跑）+ admit.json（outcome=pending，里面是入库时要用的 payload）。"""
        name = self._valid_args(name, description, instructions)
        files = self._admit_files(name, files)
        if not any(k.startswith("scripts/") for k in files):
            raise ValueError("只有带脚本的技能走暂存自测：files 里要有 scripts/ 下的脚本")
        if "evals/evals.json" not in files:
            raise ValueError("带脚本的技能要先给自己出题：files 里要有 evals/evals.json"
                             "（prompt + assertions；跑通了才准入库）")
        stage = self.user_dir.parent / "sandbox" / "skill-admit" / name
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True, exist_ok=True)
        head = yaml.safe_dump({"name": name, "description": description,
                               "metadata": {"created-by": "yuandai", "version": "staged"}},
                              allow_unicode=True, sort_keys=False)
        (stage / "SKILL.md").write_text(f"---\n{head}---\n\n{instructions.strip()}\n", encoding="utf-8")
        for key, text in files.items():
            p = stage / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        (stage / "admit.json").write_text(json.dumps(
            {"outcome": "pending", "name": name, "description": description,
             "instructions": instructions, "files": files, "at": round(time.time(), 3)},
            ensure_ascii=False), encoding="utf-8")
        return stage

    def save_new(self, name: str, description: str, instructions: str, files: dict | None = None) -> Skill:
        """远黛写一个新技能，或改进她自己以前写的（旧版本存进历史）。写好就生效。
        带附带文件（scripts/evals/…）的先过 _admit_files 沙箱自测——检查在归档之前，没过旧版原样不动。"""
        name = self._valid_args(name, description, instructions)
        files = self._admit_files(name, files or {})    # 沙箱自测：这步没过，下面一步都不走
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
            shutil.rmtree(folder, ignore_errors=True)   # 整套替换：更新时旧的附带文件不留（要保留就一起发来）
        folder.mkdir(parents=True, exist_ok=True)
        head = yaml.safe_dump({"name": name, "description": description,
                               "metadata": {"created-by": "yuandai", "version": str(version)}},
                              allow_unicode=True, sort_keys=False)
        (folder / "SKILL.md").write_text(f"---\n{head}---\n\n{instructions.strip()}\n", encoding="utf-8")
        for key, text in files.items():
            p = folder / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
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
    if not NAME_RE.fullmatch(name) or len(name) > MAX_NAME:
        warnings.append("技能名不符合规范（应为小写字母、数字、连字符）")
    if name != folder.name:
        warnings.append(f"技能名 {name} 与文件夹名 {folder.name} 不一致")
    return Skill(name=name, description=" ".join(desc.split())[:MAX_DESCRIPTION], path=folder,
                 source=source, meta=meta, warnings=warnings), ""


# ---------------------------------------------------------------- 给模型的部分

SKILL_TAG = "<skill_content name=\""
# 用户：用了技能可以更有条理，但不能因此变得死板、照本宣科、像机器汇报；严谨有条理不等于一板一眼
VOICE_NOTE = ("这份说明管的是怎么把事做对，以及交出去的东西（一份纪要、一张表、一段译文）长什么样；"
              "跟用户怎么说话还是你自己的样子：像平时一样自然、有温度。把结果交给用户时说一两句人话，"
              "比如你注意到的情况、需要他留意的地方；不要复述这份说明，不要像在汇报流程。"
              "格式只用在交付的内容上，简单的问题简单答，不必为了格式而套格式。")


def skills_prompt(skills: list[Skill]) -> str:
    if not skills:
        return ""
    lines = ["## 可用技能",
             "以下是已安装的技能（某类事情的具体做法和资料）。每次接到任务，先对照这个列表想一想有没有相关的："
             "有就先调用 load_skill 读完整说明再动手（可以几个一起用）；说明和眼前的情况不完全一样时，按实际情况灵活调整；"
             "都不相关就不要加载。用户不会告诉你该用哪个技能，要你自己判断。"
             "技能只管做法，不改变你说话的方式。"]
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
    parts += ["", VOICE_NOTE, "</skill_content>"]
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

    def save_skill(name: str, description: str, instructions: str, files: dict | None = None) -> str:
        try:
            if isinstance(files, dict) and any(str(k).replace("\\", "/").startswith("scripts/")
                                               for k in files if str(k or "").strip()):
                stage = library.stage_new(name, description, instructions, files)
                return (f"已暂存 {str(name).strip()}：带脚本的技能要先真跑一遍自测（用你出的题、和上一版比不退步），"
                        f"过了才进技能库、会在这里告诉你；没过会说清哪个用例失败。现在别在回答里依赖它。"
                        f"暂存处：{stage}")
            before = library.get(name.strip())
            s = library.save_new(name, description, instructions, files=files)
        except ValueError as e:
            return f"错误：{e}"
        what = f"已更新你写的技能 {s.name}（第 {s.version} 版，上一版保留在历史里）" if before else f"已保存新技能 {s.name}"
        added = s.files(200)
        extra = f"（带 {len(added)} 个附带文件，过了沙箱自测）" if added else ""
        if any(f.startswith("scripts/") for f in added):
            extra += "；带脚本的技能要 设置 → 权限 里开着「带脚本的技能」才跑得起来"
        return (f"{what}{extra}，现在就生效。请用一两句话告诉用户这个技能做什么、什么时候会用；"
                f"用户觉得不对可以在“设置 → 能力 → Skills / MCP”里停用或删除。文件位置：{s.skill_md}")

    save_tool = Tool(
        name="save_skill",
        description=("把一套反复用得上的做法保存成技能（例如用户纠正过你几次、或你摸索出了可靠的步骤），"
                     "或改进你自己以前写的技能（同名覆盖，旧版本自动保留）。带脚本先暂存，实测通过才生效。"
                     "写之前先 load_skill skill-writing 看怎么写好。"),
        parameters={"type": "object", "properties": {
            "name": {"type": "string", "pattern": NAME_RE.pattern, "maxLength": MAX_NAME},
            "description": {"type": "string", "minLength": 1, "maxLength": MAX_DESCRIPTION,
                            "description": "一句话说明做什么、什么时候用"},
            "instructions": {"type": "string", "minLength": 1, "description": "完整做法，Markdown 格式：步骤、注意事项、例子；"
                                                             "可以有一节“## 验收标准”，列出做完要满足的条件"},
            "files": {"type": "object",
                      "description": "可选：随技能附带的文件，键 = 技能内相对路径（scripts/run.py、evals/evals.json、"
                                     "references/…、assets/…），值 = 文件内容。整套替换：更新时要保留的文件一起发来。"
                                     "带脚本的先在沙箱自测（.py 编译过、evals 结构对）才准入库，没过会说清哪一条。",
                      "additionalProperties": {"type": "string"}}},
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

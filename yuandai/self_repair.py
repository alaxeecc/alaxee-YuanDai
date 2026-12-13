"""她自己修程序（2026-12-02）。

他说：“不能总靠你（开发者）缝缝补补，这绝对不行。”她已经会从自己碰壁的事里长经验（detours.py：写进工具说明的一句话），
可有些毛病出在程序本身——文件夹权限没给、提醒判断写错、工具一调用就崩——经验写得再好也绕不过去，以前只能等开发者来改。
现在她自己改：

1. 发现问题（不用模型）：
   - 他在聊天里说程序哪里不对，她用 fix_myself 记下来；她自己觉得是程序的毛病（不是网站、账号、模型的事）也可以记；
   - 远黛自带的工具一调用就崩（AttributeError、KeyError 这类只能是代码写错了的异常）；
   - 她自己摸索出的工具经验，实践里同样的错照出不误、被她改掉了（evolve._recheck_detours）：多半不是用法问题。
   同一个问题不重复记；他不要的修改，同一个问题一周内不再提。自己发现的一天最多修 AUTO_PER_DAY 个。
2. 修（他歇着的时候，像做项目一样在后台；他一开口就停，下次重来）：
   - 在 data/self_repair/<编号>/code 用 git worktree 拿一份程序代码的副本（和正在运行的她是同一个版本），
     她只能读写这个副本——改坏了也不影响正在运行的她；
   - 用复杂任务的模型（没设就用平时的），提示里写清楚问题、依据、项目的规矩：只改必需的地方、要加一个测试；
     运行命令跟着他的“允许执行系统命令”。
3. 程序把关（不靠模型说“我改好了”）：
   - 没改东西、改了不许改的（.env、config.yaml、data/、memory/、AGENTS.md）、改得太多、没加测试：不算；
   - 程序自己在副本里跑全部测试。挂了的再跑一次（按真实时间算的测试偶尔会挂）；还挂的拿到原来的版本上跑——
     原来就挂（他电脑上本来就过不了的）不算这次改坏的；这次改坏的就不算修好。
4. 交给他：修好的变成一个“改动建议”（原因、改了什么、改了哪些文件、测试结果、完整的改动），她会跟他说一声；
   能力页“她自己修程序”里他点“同意”才改进他的程序（git 提交一次，作者是远黛），重启后生效；点“不要”就扔掉。
   改了以后觉得不好可以“撤回”（git revert）。每一步都记进任务记录（会同步到云端），开发者那边也看得到她改了什么。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from functools import wraps
from typing import Any, Callable


def _decision_locked(method):
    """Serialize repair decisions and status transitions within this SelfRepair instance."""
    @wraps(method)
    def call(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return call

AUTO_PER_DAY = 2            # 她自己发现的问题，一天最多修几个（他说的不限）
MAX_ATTEMPTS = 3            # 一个问题最多试几次（被他打断、模型出错……）
SESSION_MINUTES = 40        # 修一次最多用多久（模型那部分；测试另算）
IDLE_BEFORE = 10 * 60       # 他歇了多久才开始修
TEST_TIMEOUT = 45 * 60      # 跑全部测试最多等多久
MAX_FILES = 15
MAX_LINES = 800             # 改动的总行数（加的 + 删的）
NO_REPEAT_DAYS = 7          # 他不要的，同一个问题几天内不再提
FORBIDDEN = (".env", "config.yaml", "data/", "memory/", "AGENTS.md", ".git/", ".venv/")
COMMIT_AUTHOR = "远黛 <yuandai@localhost>"
# 装好的程序（安装包装的，2026-12-03 起）：程序文件夹里没有 git，以前她一个毛病都修不了，只能记下来等开发者（他：“光依赖你不是个好主意”）。
# 现在第一次要修时把程序文件夹本身变成一个 git 仓库（安装包从这一版起带上测试和项目规矩），和从 git 拿下来的一样修、
# 他点同意就改进程序；更新以后（新版安装包盖掉了程序文件）她改过的地方自己再改上一遍，新版已经有了的标成“已经在新版里了”。
# 电脑上没有 git：从 Git for Windows 的发布页下一个免安装的 MinGit（约 50 MB，只下一次，校验 sha256）
MINGIT_URL = "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip"
MINGIT_SIZE = 52686313
MINGIT_SHA256 = "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28"
INSTALL_IGNORE = """# 远黛自己修程序用的仓库（self_repair.py）：自带的 Python、运行时生成的文件不进仓库
/python/
__pycache__/
*.pyc
.pytest_cache/
/installed.json
/spawn-python
/unins*
"""
OLD_INSTALLED_WHY = "这是安装包装的远黛"

QUEUED, WORKING, PROPOSED, APPLIED, DISCARDED, FAILED, UNDONE, MERGED = (
    "queued", "working", "proposed", "applied", "discarded", "failed", "undone", "merged")
OPEN = (QUEUED, WORKING, PROPOSED)

# 只能是代码写错了的异常（网络、文件被占用、权限这类外部原因不算）
BUG_ERRORS = ("AttributeError", "KeyError", "NameError", "IndexError", "UnboundLocalError", "ZeroDivisionError",
              "AssertionError", "RecursionError", "ImportError", "ModuleNotFoundError", "NotImplementedError")
_CRASH = re.compile(r"^错误：工具 (\S+) 执行失败：(\w+)")

PROMPT = """你在修你自己的程序（远黛）。现在的工作目录是程序代码的一个副本（git 工作树），和正在运行的你是同一个版本；
你改的东西不会马上生效，改坏了也不影响正在运行的你。

## 要解决的问题
{problem}

## 依据（{source}）
{evidence}

## 怎么做
1. 先弄清楚为什么会这样：{read_first}用 search_files 找到相关代码，读懂再改。
2. 只改解决这个问题必需的地方，别顺手重构、别改不相关的东西。照项目的习惯写中文注释：哪天、因为什么这样改。
3. 在 tests/ 里加一个测试（或者改现有的）：改之前会失败、改之后能通过，证明真的修好了。
4. {test_hint}
5. 不能改：.env、config.yaml、data/、memory/（另一个模块）、AGENTS.md。不要 git commit，程序会处理。
6. 如果查下来不是程序的问题（是网站、账号、模型服务、网络，或者要他本人去做的事），或者你没把握修好，就什么都别改，
   直接说明原因——不改比改错好。

最后用这个格式回答（程序会读，也会给他看，说人话、别堆术语）：
原因：……
改了什么：……
怎么验证的：……"""


def _now_day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def _bigrams(text: str) -> set[str]:
    t = re.sub(r"\s+", "", str(text or ""))
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def similar(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    return len(x & y) / max(1, min(len(x), len(y))) if x and y else 0.0


def crash_of(tool: str, err: str) -> str:
    """远黛自带的工具崩了（代码写错了才会有的异常）：返回异常名；不是就空。MCP 服务的工具（名字里有 __）不算——那是别人的程序。"""
    m = _CRASH.match(str(err or ""))
    if not m or "__" in str(tool or "") or m.group(1) != tool:
        return ""
    return m.group(2) if m.group(2) in BUG_ERRORS else ""


def forbidden(path: str) -> bool:
    """不许她改的：密钥、他的设置、数据、记忆模块（另一个项目）、项目规矩。"""
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    if p.endswith(".env") or "/.env" in p:
        return True
    return any(p.startswith(f) if f.endswith("/") else p == f for f in FORBIDDEN)


class SelfRepair:
    """data/self_repair/：items.json（每个问题和它的改动建议）、<编号>/code（副本）、<编号>/fix.patch、<编号>/tests.txt。"""

    def __init__(self, data_dir: Path, project_root: Path | Callable[[], Path], clock: Callable[[], float] = time.time,
                 notify: Callable[[str, str], None] | None = None, python: str | None = None, git: str = "git",
                 record: Callable[[dict, str, dict], None] | None = None,
                 pip_env: Callable[[], dict] | None = None, installed: Callable[[], dict] | None = None,
                 fetch_git: Callable[[Path], None] | None = None):
        self.root = Path(data_dir) / "self_repair"
        self._project = project_root    # 程序文件夹；可以是函数（每次用时再取，测试换成临时仓库时不会还指着真的程序）
        self.clock = clock
        self.notify = notify
        exe = Path(python or sys.executable)
        if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
            exe = exe.with_name("python.exe")   # 装好的远黛跑在 pythonw 里：跑测试用同一个 Python 的 python.exe
        self.python = str(exe)
        self.git = git
        self._installed = installed     # 装好的程序的 installed.json（测试换成假的）；不给 = paths.installed()
        self.fetch_git = fetch_git      # 下 MinGit 到这个文件夹（测试换成假的）；不给 = 从 GitHub 下
        self.install_error = ""
        self.record = record            # record(item, 事件类型, 字段)：记进任务记录（会同步到云端）
        self.pip_env = pip_env          # 装 pytest 时用的代理 / 国内源（net.NET.subprocess_env）
        self._lock = threading.RLock()
        self.running = False
        self.progress = ""

    @property
    def project(self) -> Path:
        return Path(self._project() if callable(self._project) else self._project)

    # ---------- 存取 ----------
    @property
    def path(self) -> Path:
        return self.root / "items.json"

    def items(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, rid: str) -> dict | None:
        return next((x for x in self.items() if x["id"] == rid), None)

    def _edit(self, rid: str, fn: Callable[[dict], None]) -> dict | None:
        with self._lock:
            items = self.items()
            for x in items:
                if x["id"] == rid:
                    fn(x)
                    x["updated"] = round(self.clock(), 1)
                    self._save(items)
                    return x
        return None

    def folder(self, rid: str) -> Path:
        return self.root / rid

    # ---------- 能不能修 ----------
    def _run_git(self, *args, cwd: Path | None = None, check: bool = True, timeout: float = 120) -> str:
        r = subprocess.run([self.git, "-c", "core.quotepath=false", *args], cwd=str(cwd or self.project),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if check and r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:2])} 失败：{(r.stderr or r.stdout).strip()[:400]}")
        return r.stdout

    def _git_bytes(self, *args, cwd: Path | None = None, timeout: float = 120) -> bytes:
        """原样拿 git 的输出（改动补丁用）。按文字读会把 \r\n 变成 \n：装好的程序文件是 \r\n 结尾时，
        补丁里的原文就和文件对不上，“改进程序”一直报“这份改动对不上了”（2026-12-05 在 Windows 上测出来）。"""
        r = subprocess.run([self.git, "-c", "core.quotepath=false", *args], cwd=str(cwd or self.project),
                           capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:2])} 失败：{(r.stderr or r.stdout).decode('utf-8', 'replace').strip()[:400]}")
        return r.stdout

    def installed(self) -> dict:
        if self._installed is not None:
            return self._installed() or {}
        from . import paths
        return paths.installed()

    @property
    def mingit(self) -> Path:
        return self.root.parent / "tools" / "mingit"

    def _find_git(self) -> bool:
        """有没有能用的 git（电脑上装的，或者以前下好的 MinGit）。找到了就用它。"""
        if shutil.which(self.git):
            return True
        own = self.mingit / "cmd" / ("git.exe" if os.name == "nt" else "git")
        if own.exists():
            self.git = str(own)
            return True
        return False

    def unavailable(self) -> str:
        """修不了的原因（空 = 能修）：程序不是从 git 拿下来的、电脑上没有 git。
        装好的程序：缺的东西（git、程序文件夹里的仓库）prepare() 会自己准备，这里只说准备不了的。"""
        if self.installed():
            if not (Path(self.project) / "tests").is_dir():
                return "这一版安装包没带测试，她改了也证明不了改好了；更新到新版以后就能自己修"
            if not self._find_git() and os.name != "nt" and self.fetch_git is None:
                return "这台电脑上没有 git，她改不了自己的程序"
            return self.install_error
        if shutil.which(self.git) is None:
            return "这台电脑上没有 git，她改不了自己的程序（装 Git for Windows 以后就可以）"
        try:
            inside = self._run_git("rev-parse", "--is-inside-work-tree", timeout=20).strip()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            inside = ""
        if inside != "true":
            return "程序文件夹不是 git 仓库（不是用 git 拿下来的），她没法安全地改和撤回"
        return ""

    # ---------- 装好的程序：自己准备好修的条件 ----------
    def prepare(self) -> str:
        """装好的程序：没有 git 就下 MinGit；程序文件夹还不是仓库就建一个；更新过就把她改过的地方再改上。
        返回问题（空 = 好了）。不是装好的程序什么都不做。"""
        info = self.installed()
        if not info:
            return ""
        with self._lock:
            try:
                if not self._find_git():
                    self._set("下载 git（MinGit，约 50 MB，只下一次）")
                    self._get_git()
                    if not self._find_git():
                        return "git 下好了却找不到 git.exe"
                if not (self.project / ".git").exists():
                    self._adopt(info)
                else:
                    self._after_update(info)
                self.install_error = ""
                return ""
            except Exception as e:  # noqa: BLE001 — 准备不了：记下原因，下次再试
                self.install_error = f"准备自己修程序的条件没成：{type(e).__name__}: {e}"[:300]
                return self.install_error
            finally:
                self._set("")

    def _get_git(self) -> None:
        target = self.mingit
        if self.fetch_git is not None:
            self.fetch_git(target)
            return
        import zipfile

        from . import net as netmod
        z = target.parent / "mingit.zip"
        netmod.download(netmod.github_sources(MINGIT_URL), z, size=MINGIT_SIZE, sha256=MINGIT_SHA256, name="MinGit")
        tmp = target.with_name("mingit.tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(z) as f:
            f.extractall(tmp)
        shutil.rmtree(target, ignore_errors=True)
        os.replace(tmp, target)
        z.unlink(missing_ok=True)

    @property
    def _install_path(self) -> Path:
        return self.root / "install.json"

    def _seen_install(self) -> dict:
        try:
            d = json.loads(self._install_path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _note_install(self, info: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._install_path.write_text(json.dumps({"version": info.get("version", ""), "sha": info.get("sha", ""),
                                                  "at": round(self.clock(), 1)}, ensure_ascii=False), encoding="utf-8")

    def _commit_all(self, msg: str) -> bool:
        if not self._run_git("status", "--porcelain", timeout=300).strip():
            return False
        self._run_git("add", "-A", timeout=900)
        self._run_git("commit", "-q", f"--author={COMMIT_AUTHOR}", "-m", msg, timeout=900)
        return True

    def _adopt(self, info: dict) -> None:
        """程序文件夹变成一个 git 仓库（自带的 Python 不进去），现在的程序是第一个版本。"""
        self._set("把程序文件夹变成能安全改、能撤回的仓库（第一次要一会儿）")
        proj = self.project
        ignore = proj / ".gitignore"
        if not ignore.exists():
            ignore.write_text(INSTALL_IGNORE, encoding="utf-8")
        self._run_git("init", "-q")
        for k, v in (("user.name", "远黛"), ("user.email", "yuandai@localhost"), ("core.autocrlf", "false"),
                     ("core.quotepath", "false"), ("core.longpaths", "true")):
            self._run_git("config", k, v)
        self._commit_all(f"安装版 v{info.get('version', '?')}（{str(info.get('sha', ''))[:7]}）")
        self._note_install(info)
        revived = []
        with self._lock:
            items = self.items()
            for x in items:      # 以前因为“安装包装的”修不了的：现在能修了，重新排上
                if x["status"] == FAILED and str(x.get("error") or "").startswith(OLD_INSTALLED_WHY):
                    x.update(status=QUEUED, attempts=0, error="", retry_at=0, updated=round(self.clock(), 1))
                    revived.append(x["id"])
            if revived:
                self._save(items)
        self._record({"id": "install", "problem": "装好的程序能自己修了"}, "selfrepair.adopted",
                     {"version": info.get("version", ""), "revived": revived})

    def _after_update(self, info: dict) -> None:
        """他更新过（新版安装包盖掉了程序文件）：新版记成一个版本；她改过、新版还没有的再改上，新版已经有的标出来。"""
        if self._seen_install().get("version") == info.get("version"):
            return
        self._set("更新以后，把她改过的地方再改上")
        self._commit_all(f"更新到 v{info.get('version', '?')}（{str(info.get('sha', ''))[:7]}）")
        for x in [y for y in self.items() if y["status"] == APPLIED]:
            rid = x["id"]
            patch = self.folder(rid) / "fix.patch"
            if not patch.exists():
                continue
            if self.already_in(rid):
                y = self._edit(rid, lambda z: z.update(status=MERGED, merged=round(self.clock(), 1))) or x
                self._record(y, "selfrepair.merged", {"version": info.get("version", "")})
                continue
            r = subprocess.run([self.git, "apply", "--check", "--index", str(patch)], cwd=str(self.project),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                self._run_git("apply", "--index", str(patch))
                self._run_git("commit", "-q", f"--author={COMMIT_AUTHOR}", "-m",
                              f"远黛自己修（更新后再改上）：{x['problem'][:60]}", "--", *x.get("files", []))
                sha = self._run_git("rev-parse", "HEAD").strip()
                y = self._edit(rid, lambda z: z.update(commit=sha)) or x
                self._record(y, "selfrepair.reapplied", {"commit": sha, "version": info.get("version", "")})
            else:
                why = "更新以后这处改动和新版对不上了，按新版重修"
                y = self._edit(rid, lambda z: z.update(status=QUEUED, attempts=0, error=why, retry_at=0)) or x
                self._record(y, "selfrepair.requeued", {"why": why, "version": info.get("version", "")})
        self._note_install(info)

    # ---------- 1. 记下问题 ----------
    def request(self, problem: str, evidence: str = "", source: str = "him", key: str = "") -> str:
        problem = " ".join(str(problem or "").split())[:500]
        evidence = str(evidence or "").strip()[:3000]
        if len(problem) < 6:
            return "错误：problem 要写清楚是什么问题（在什么情况下、出了什么错、应该怎样）"
        now = self.clock()
        with self._lock:
            items = self.items()
            for x in items:
                same = (key and x.get("key") == key) or similar(problem, x["problem"]) >= 0.6
                if not same:
                    continue
                if x["status"] in OPEN:
                    return f"这个问题已经记着了（{x['id']}，{STATUS_TEXT[x['status']]}），不用再记。"
                recent = now - float(x.get("updated") or 0) < NO_REPEAT_DAYS * 86400
                if source != "him" and x["status"] in (DISCARDED, UNDONE) and recent:
                    return f"这个问题前几天修过一次，他没要（{x['id']}）。先别再提，除非他自己又说起。"
            return self._add(items, problem, evidence, source, key, now)

    def _add(self, items: list[dict], problem: str, evidence: str, source: str, key: str, now: float) -> str:
        rid = f"fix{len(items) + 1:03d}"
        items.append({"id": rid, "t": round(now, 1), "updated": round(now, 1), "problem": problem, "evidence": evidence,
                      "source": source, "key": key, "status": QUEUED, "attempts": 0})
        self._save(items)
        why = self.unavailable()
        if why:
            # 装好的程序（没有 git）她改不了自己：记进任务记录（开了云端同步，开发者那边看得到），在新版里修、点“更新”就有
            self._record(items[-1], "selfrepair.reported", {"why": why})
            return (f"记下了（{rid}）。这台电脑上你改不了自己的程序（{why}）；这条记进了任务记录，"
                    "开发者看到会在新版里修，他点“更新”以后就好了。别跟他说已经修好了——还没有。")
        return (f"记下了（{rid}）。等他歇着的时候，你会在程序的副本里改、跑完全部测试，修好了交给他点同意才生效。"
                "别跟他说已经修好了——还没有。")

    # ---------- 2. 修 ----------
    def due(self) -> dict | None:
        if self.running:
            return None
        now = self.clock()
        items = self.items()
        auto_today = sum(1 for x in items if x.get("source") != "him" and x.get("started")
                         and _now_day(float(x["started"])) == _now_day(now))
        for x in items:
            if x["status"] != QUEUED:
                continue
            if x.get("source") != "him" and auto_today >= AUTO_PER_DAY:
                continue
            if float(x.get("retry_at") or 0) > now:
                continue
            return x
        return None

    def run(self, item: dict, make_agent: Callable[[Path], Any], should_stop: Callable[[], bool],
            allow_shell: bool = False, minutes: float = SESSION_MINUTES) -> dict:
        """修一个问题：副本 → 她改 → 程序检查 + 跑测试 → 改动建议。返回这次的结果。"""
        rid = item["id"]
        with self._lock:
            current = self.get(rid)
            if self.running or current is None or current.get("status") != QUEUED:
                return {"id": rid, "outcome": "idle", "reason": "修复已开始或状态已变化"}
            self._edit(rid, lambda x: x.update(status=WORKING, attempts=int(x.get("attempts") or 0) + 1,
                                               started=round(self.clock(), 1)))
            self.running = True
        code = self.folder(rid) / "code"
        try:
            why = self.unavailable()
            if why:
                self._edit(rid, lambda x: x.update(status=FAILED, error=why))
                return {"id": rid, "outcome": "unavailable", "error": why}
            why = self.prepare()             # 安装版先准备 git 和仓库
            if why:
                return self._later(rid, code, why)
            self._set("拿一份程序代码的副本")
            base = self._run_git("rev-parse", "HEAD").strip()
            self._drop_worktree(code)
            code.parent.mkdir(parents=True, exist_ok=True)
            self._run_git("worktree", "add", "--detach", str(code), base, timeout=300)
            self._set("在副本里找原因、改代码")
            answer, status, error = self._fix(item, code, make_agent, should_stop, allow_shell, minutes)
            if status in ("stopped", "paused") and should_stop():
                return self._later(rid, code, "他来找你说话了，下次重新修")
            if error and not answer:
                return self._later(rid, code, error)
            self._run_git("add", "-A", cwd=code)
            files = [f for f in self._run_git("diff", "--cached", "--name-only", base, cwd=code).splitlines() if f]
            if not files:
                return self._end(rid, code, FAILED, "她查过以后没改代码：" + (answer[:600] or "没说原因"), answer=answer)
            stat = self._run_git("diff", "--cached", "--numstat", base, cwd=code)
            lines = sum(int(a) + int(b) for a, b, *_ in (ln.split("\t") for ln in stat.splitlines() if ln)
                        if a.isdigit() and b.isdigit())
            bad = [f for f in files if forbidden(f)]
            problem = ("改了不许改的文件：" + "、".join(bad)) if bad else \
                (f"改得太多（{len(files)} 个文件、{lines} 行），不像只修这一个问题") if len(files) > MAX_FILES or lines > MAX_LINES \
                else "" if any(f.replace("\\", "/").startswith("tests/") for f in files) else "没有加测试，证明不了修好了"
            if problem:
                return self._end(rid, code, FAILED, problem, answer=answer, files=files)
            raw = self._git_bytes("diff", "--cached", "--binary", base, cwd=code)
            # 按字节拿、按字节写：中间转成文字会丢掉 \r（或者 write_text 多加 \r），git apply 就对不上了
            (self.folder(rid) / "fix.patch").write_bytes(raw)
            patch = raw.decode("utf-8", "replace")
            self._set("跑全部测试（几分钟到十几分钟）")
            ok, report = self.check_tests(code, base)
            (self.folder(rid) / "tests.txt").write_text(report, encoding="utf-8")
            if not ok:
                return self._end(rid, code, FAILED, "测试没通过：" + report[-600:], answer=answer, files=files)
            fields = dict(status=PROPOSED, base=base, files=files, lines=lines, answer=answer[:2000],
                          tests=report[-1500:], proposed=round(self.clock(), 1))
            self._edit(rid, lambda x: x.update(**fields))
            self._drop_worktree(code)
            done = self.get(rid) or {}
            self._record(done, "selfrepair.proposed", {"patch": patch[:30000], "files": files, "answer": answer[:2000],
                                                       "tests": report[-1500:], "base": base})
            self._tell(f"我自己改好了程序的一个毛病：{item['problem'][:80]}。测试都过了，要你在 设置 → 能力评估 → 她自己修程序 里看一眼、点同意才生效",
                       answer[:500])
            return {"id": rid, "outcome": "proposed", "files": files}
        except Exception as e:  # noqa: BLE001 — 出错不能拖垮 mind 线程
            return self._later(rid, code, f"{type(e).__name__}: {e}")
        finally:
            with self._lock:
                self.running = False
                self._set("")

    def _fix(self, item: dict, code: Path, make_agent, should_stop, allow_shell: bool, minutes: float):
        agent = make_agent(code)
        deadline = time.time() + minutes * 60
        test_hint = ("改完用 run_command 跑和这次相关的测试（例如 python -m pytest -q tests/test_xxx.py），没过就接着改。"
                     "全部测试程序会在你做完后自己跑。") if allow_shell else \
            "你现在不能运行命令：把测试写好就行，全部测试程序会在你做完后自己跑。"
        # 装好的程序里没有 AGENTS.md / PROJECT_STATE.md（有他的私人信息，安装包公开下载，不带）：看代码里的中文注释和测试
        read_first = "读 AGENTS.md（项目规矩）和 PROJECT_STATE.md 里相关的部分，" if (code / "AGENTS.md").exists() else \
            "读相关代码里的中文注释（写着哪天、因为什么这样做）和 tests/ 里对应的测试，"
        prompt = PROMPT.format(problem=item["problem"], evidence=item.get("evidence") or "（没有）",
                               source="他说的" if item.get("source") == "him" else "你自己发现的", test_hint=test_hint,
                               read_first=read_first)
        try:
            r = agent.chat(prompt, should_stop=lambda: should_stop() or time.time() > deadline)
        except Exception as e:  # noqa: BLE001
            return "", "failed", f"{type(e).__name__}: {e}"
        return str(getattr(r, "answer", "") or ""), str(getattr(r, "status", "") or ""), str(getattr(r, "error", "") or "")

    def _later(self, rid: str, code: Path, why: str) -> dict:
        self._drop_worktree(code)
        x = self.get(rid) or {}
        if int(x.get("attempts") or 0) >= MAX_ATTEMPTS:
            return self._end(rid, code, FAILED, f"试了 {MAX_ATTEMPTS} 次都没修完：{why}")
        self._edit(rid, lambda y: y.update(status=QUEUED, error=why[:500], retry_at=round(self.clock() + 1800, 1)))
        return {"id": rid, "outcome": "retry", "error": why}

    def _end(self, rid: str, code: Path, status: str, why: str, **fields) -> dict:
        self._drop_worktree(code)
        x = self._edit(rid, lambda y: y.update(status=status, error=why[:1500], **fields)) or {}
        self._record(x, "selfrepair.failed", {"why": why[:1500], "answer": str(fields.get("answer") or "")[:1500]})
        return {"id": rid, "outcome": status, "error": why}

    # ---------- 3. 跑测试 ----------
    def _pytest(self, cwd: Path, ids: list[str] | None = None) -> tuple[int, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("YUANDAI_")}
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        cmd = [self.python, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider", *(ids or [])]
        try:
            r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=TEST_TIMEOUT, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            return 124, f"测试超过 {TEST_TIMEOUT // 60} 分钟没跑完"
        return r.returncode, (r.stdout or "") + (r.stderr or "")[-2000:]

    def ensure_pytest(self) -> str:
        """他电脑上的程序环境只装了 requirements.txt，没有 pytest（requirements-dev.txt 里才有）：第一次修时装上。
        返回问题（空 = 有了）。"""
        ok = subprocess.run([self.python, "-m", "pytest", "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if ok.returncode == 0:
            return ""
        env = dict(os.environ)
        try:
            env.update(self.pip_env() if self.pip_env else {})
        except Exception:  # noqa: BLE001
            pass
        r = subprocess.run([self.python, "-m", "pip", "install", "pytest>=8.0"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "" if r.returncode == 0 else "装不上跑测试用的 pytest：" + (r.stderr or r.stdout).strip()[-300:]

    @staticmethod
    def failed_ids(output: str) -> list[str]:
        out = []
        for ln in output.splitlines():
            if ln.startswith(("FAILED ", "ERROR ")):
                nid = ln.split(" ", 1)[1].split(" - ", 1)[0].strip()
                if nid and nid not in out:
                    out.append(nid)
        return out

    @staticmethod
    def _summary(output: str) -> str:
        lines = [ln for ln in output.strip().splitlines() if re.search(r"\d+ (passed|failed|error)", ln)]
        return lines[-1].strip("= ") if lines else output.strip()[-200:]

    def check_tests(self, code: Path, base: str) -> tuple[bool, str]:
        """全部测试：挂了的再跑一次；还挂的拿到原来的版本上跑，原来就挂的不算这次改坏的。返回 (算不算通过, 说明)。"""
        missing = self.ensure_pytest()
        if missing:
            return False, missing
        rc, out = self._pytest(code)
        head = "全部测试：" + self._summary(out)
        if rc == 0:
            return True, head
        if rc == 124:
            return False, out
        failed = self.failed_ids(out)
        if not failed:                         # 收集测试时就出错了（语法错误、导入失败）
            return False, head + "\n" + out[-1500:]
        rc2, out2 = self._pytest(code, failed)
        still = self.failed_ids(out2) if rc2 else []
        if rc2 and not still:
            return False, head + "\n" + out2[-1500:]
        if not still:
            return True, head + f"\n挂了的 {len(failed)} 个再跑一次都过了（按真实时间算的测试偶尔会挂）"
        old = self.folder("_base")
        try:
            self._drop_worktree(old)
            self._run_git("worktree", "add", "--detach", str(old), base, timeout=300)
            _, out3 = self._pytest(old, [i for i in still if (old / i.split("::", 1)[0]).exists()])
            before = set(self.failed_ids(out3))
        finally:
            self._drop_worktree(old)
        mine = [i for i in still if i not in before]
        if mine:
            # 界面只显示最后 600 字，结论放在 pytest 的输出和警告之后。
            return False, head + "\n" + out2[-1200:] + "\n这次改坏的：" + "、".join(mine[:10])
        return True, head + f"\n挂了的 {len(still)} 个在原来的版本上也挂（本来就过不了，不是这次改坏的）：" + "、".join(still[:10])

    def _drop_worktree(self, path: Path) -> None:
        if path.exists():
            try:
                self._run_git("worktree", "remove", "--force", str(path), check=False, timeout=120)
            except (OSError, subprocess.SubprocessError):
                pass
            shutil.rmtree(path, ignore_errors=True)
        try:
            self._run_git("worktree", "prune", check=False, timeout=60)
        except (OSError, subprocess.SubprocessError):
            pass

    # ---------- 4. 他决定 ----------
    @_decision_locked
    def apply(self, rid: str) -> dict:
        if self.running:
            raise ValueError("正在修程序，请等修完再操作")
        x = self.get(rid)
        if x is None:
            raise KeyError(rid)
        if x["status"] != PROPOSED:
            raise ValueError(f"这一条现在是“{STATUS_TEXT[x['status']]}”，不能同意")
        why = self.prepare()             # 装好的程序：更新过的话先把新版记下来
        if why:
            raise ValueError(why)
        patch = self.folder(rid) / "fix.patch"
        r = subprocess.run([self.git, "apply", "--check", "--index", str(patch)], cwd=str(self.project),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 and self.sync_one(rid):
            raise ValueError("这处改动开发者审过、已经合进新版了（你更新程序时就带上了），不用再点同意。")
        if r.returncode != 0:
            raise ValueError("程序在她修好以后变过（更新过或你改过同样的地方），这份改动对不上了。点“不要”，让她照新版本重修。"
                             f"（git：{(r.stderr or '').strip()[:200]}）")
        self._run_git("apply", "--index", str(patch))
        msg = f"远黛自己修：{x['problem'][:60]}\n\n{x.get('answer', '')[:1500]}\n\n测试：{x.get('tests', '')[:300]}"
        self._run_git("-c", "user.name=远黛", "-c", "user.email=yuandai@localhost", "commit", "-q",
                      f"--author={COMMIT_AUTHOR}", "-m", msg, "--", *x.get("files", []))
        sha = self._run_git("rev-parse", "HEAD").strip()
        x = self._edit(rid, lambda y: y.update(status=APPLIED, commit=sha, applied=round(self.clock(), 1))) or x
        self._record(x, "selfrepair.applied", {"commit": sha})
        return x

    @_decision_locked
    def discard(self, rid: str) -> dict:
        x = self.get(rid)
        if x is None:
            raise KeyError(rid)
        if x["status"] not in (QUEUED, PROPOSED, FAILED):
            raise ValueError(f"这一条现在是“{STATUS_TEXT[x['status']]}”，不能扔掉")
        x = self._edit(rid, lambda y: y.update(status=DISCARDED)) or x
        self._record(x, "selfrepair.discarded", {})
        return x

    @_decision_locked
    def undo(self, rid: str) -> dict:
        if self.running:
            raise ValueError("正在修程序，请等修完再操作")
        x = self.get(rid)
        if x is None:
            raise KeyError(rid)
        if x["status"] != APPLIED or not x.get("commit"):
            raise ValueError("只有已经改进程序的才能撤回")
        r = subprocess.run([self.git, "-c", "user.name=远黛", "-c", "user.email=yuandai@localhost", "revert", "--no-edit",
                            x["commit"]], cwd=str(self.project), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            subprocess.run([self.git, "revert", "--abort"], cwd=str(self.project), capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            raise ValueError("撤回不了：后来的改动动过同样的地方。" + (r.stderr or "").strip()[:200])
        x = self._edit(rid, lambda y: y.update(status=UNDONE)) or x
        self._record(x, "selfrepair.undone", {})
        return x

    # ---------- 开发者审过、合进新版的 ----------
    def already_in(self, rid: str) -> bool:
        """这份改动现在的程序里已经有了（开发者审过她的改动、原样合进了新版，他更新以后）：倒着套得上就是有了。"""
        patch = self.folder(rid) / "fix.patch"
        if not patch.exists():
            return False
        try:
            r = subprocess.run([self.git, "apply", "--reverse", "--check", str(patch)], cwd=str(self.project),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            return False
        return r.returncode == 0

    @_decision_locked
    def sync_one(self, rid: str) -> bool:
        x = self.get(rid)
        if x is None or x["status"] != PROPOSED or not self.already_in(rid):
            return False
        x = self._edit(rid, lambda y: y.update(status=MERGED, merged=round(self.clock(), 1))) or x
        self._record(x, "selfrepair.merged", {})
        return True

    def sync(self) -> None:
        """还在等他同意的改动，已经在新版里了：标出来，别再让他点（点了也套不上）。"""
        waiting = [x["id"] for x in self.items() if x["status"] == PROPOSED]
        if not waiting or self.unavailable():
            return
        for rid in waiting:
            self.sync_one(rid)

    # ---------- 给界面 / 给她 ----------
    def brief(self, x: dict, patch: bool = False) -> dict:
        out = {k: x.get(k) for k in ("id", "t", "updated", "problem", "source", "status", "files", "lines", "answer",
                                      "tests", "error", "attempts", "commit")}
        out["status_text"] = STATUS_TEXT.get(x["status"], x["status"])
        if patch:
            try:
                out["patch"] = (self.folder(x["id"]) / "fix.patch").read_text(encoding="utf-8")[:60000]
            except OSError:
                out["patch"] = ""
        return out

    def status(self) -> dict:
        self.sync()
        return {"unavailable": self.unavailable(), "running": self.running, "progress": self.progress,
                "items": [self.brief(x) for x in reversed(self.items()[-30:])]}

    def note(self) -> str:
        """给她看的一句：自己修程序修到哪了（他问起时能说准，别说成已经修好了）。"""
        open_ = [x for x in self.items() if x["status"] in OPEN]
        if not open_:
            return ""
        return "你自己修程序的事：" + "；".join(f"{x['problem'][:40]}（{STATUS_TEXT[x['status']]}）" for x in open_[-4:])

    def _set(self, text: str) -> None:
        self.progress = text

    def _tell(self, what: str, detail: str) -> None:
        if self.notify is None:
            return
        try:
            self.notify(what, detail)
        except Exception:  # noqa: BLE001
            pass

    def _record(self, item: dict, type_: str, data: dict) -> None:
        if self.record is None or not item:
            return
        try:
            self.record(item, type_, data)
        except Exception:  # noqa: BLE001 — 记不下来也不影响修
            pass


STATUS_TEXT = {QUEUED: "等着修", WORKING: "正在修", PROPOSED: "修好了，等你同意", APPLIED: "已经改进程序",
               DISCARDED: "你没要", FAILED: "没修成", UNDONE: "撤回了", MERGED: "已经在新版里了"}


def register_tools(registry, repair: SelfRepair) -> None:
    from .tools import Tool
    registry.register(Tool(
        name="fix_myself",
        description=("记下一个你自己程序（远黛）的毛病，等他歇着时你自己在程序的副本里改、跑测试，修好了交给他点同意。"
                     "他说程序哪里不对、某个功能坏了、你某个工具老是用不了时用；你自己确定是程序本身的问题"
                     "（不是网站、账号、模型服务、网络，也不是要他做的事）也可以用。"
                     "problem 写清楚：什么情况下、出了什么错、应该怎样；evidence 写他的原话或报错。"
                     "记下不等于修好了，别跟他说已经修好。"),
        parameters={"type": "object", "properties": {
            "problem": {"type": "string"}, "evidence": {"type": "string"},
            "from_him": {"type": "boolean", "description": "是他说的（true）还是你自己发现的（false）"}},
            "required": ["problem"]},
        fn=lambda problem, evidence="", from_him=True: repair.request(problem, evidence, "him" if from_him else "self"),
        bookkeeping=True))
    registry.register(Tool(
        name="my_fixes",
        description="看你自己修程序的进度：记下了哪些毛病、修到哪了、哪些修好了在等他同意。他问起时用，别凭印象说。",
        parameters={"type": "object", "properties": {}},
        fn=lambda: "\n".join(f"{x['id']}：{x['problem'][:80]}——{STATUS_TEXT[x['status']]}"
                             + (f"（{x['error'][:120]}）" if x.get("error") and x["status"] in (FAILED, QUEUED) else "")
                             for x in repair.items()[-10:]) or "还没有记下过要修的地方。",
        read_only=True, bookkeeping=True))


__all__ = ["SelfRepair", "register_tools", "crash_of", "forbidden", "STATUS_TEXT"]

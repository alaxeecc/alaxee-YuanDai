"""她的工作台：动他的项目之前先拿一份副本，在副本里改、跑测试，过了才合并回去；改错了能撤回（2026-12-03）。

他说（J）：“就像是沙箱对吧，几乎所有大型 agent 好像都有这个功能，然后还能在里面运行各种环境和测试……这个做吧。”

为什么：云端 12-01～12-03，她在他的项目里直接 `git add -A && git commit && git push origin main`（alaxee-Personal-Site 好几次），
删过远程分支；`pip install` 装进远黛自己的 Python，还往 ComfyUI 自带的 Python 里 `--force-reinstall` 过；
改他的文件之前不留底，改错了只能靠她记得原来是什么样。她自己的程序早就有这一套（self_repair.py：副本里改、程序跑测试、
能撤回），他的项目没有。

三件事：
1. **git 项目 → 副本**。这个任务第一次要写某个 git 项目里的文件时，程序用 `git worktree` 给这次任务拿一份副本
   （data/workbench/tasks/<任务>/<项目名>，新分支 yuandai/<任务>）；之后这个任务里读写这个项目的路径、跑命令的文件夹、
   命令里写的项目路径，都自动换成副本（工具结果里会说）。node_modules、.venv 链接过去，根目录的 .env* 拷一份，
   副本里照样能 build、跑测试。
   做完用 workbench_finish：程序把副本里的改动提交，跑项目的检查（她给的命令；没给就按项目认：npm run build / pytest），
   过了才 `git merge --no-ff` 合并回他的项目（他的项目里有没提交的改动、碰到同一个文件，git 会拒绝——那就不合并，副本留着）。
   没过：把输出给她，在副本里接着改。副本里的东西不推送：合并以后照常在他的项目里 push。
2. **不是 git 项目的文件 → 改之前留底**。每个文件在这个任务里第一次被改之前拷一份（新建的记下“原来没有”）。
3. **她装的 Python 包 → 单独的地方**（data/workbench/pylib）。她的命令里用远黛自己的 Python `pip install`，
   装进这个文件夹，不再改远黛自己的 Python；她跑的脚本先从这里找包，再找远黛已经装好的（pandas、openpyxl 照常 import）。
   远黛自己运行时看不见这里的包（见 install_hook）。她用别的 Python（ComfyUI 自带的、别的项目的 .venv）不受影响。

撤回（他在“她在做的事”里点，或者 API）：合并过的用 `git revert -m 1` 退掉那次合并（新加一次提交，推送过也安全）；
留过底的文件放回原样，新建的删掉。

不管的：远黛自己的程序和数据（另有保护和 self_repair）；数据文件夹里她自己的地方（项目、修程序的副本）；
命令自己改的文件（命令能做的事太多，看不全——命令里写的项目路径会换成副本，这已经盖住了大部分）。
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
from typing import Callable

LINK_DIRS = ("node_modules", ".venv", "venv")      # 副本里也要有、但不进 git 的大文件夹：链接过去
MAX_SAVE = 20 * 1024 * 1024                         # 留底：单个文件超过这个不拷（记一笔“太大没留底”）
CHECK_TIMEOUT = 15 * 60                             # 跑项目检查最多等多久
OPEN, MERGED, DISCARDED, UNDONE = "open", "merged", "discarded", "undone"
BOT = ("远黛", "yuandai@localhost")                 # 他的项目没配 git 用户名时，合并提交用这个名字
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _inside(p: Path, root: Path) -> bool:
    a, b = _norm(p), _norm(root)
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def _tail(text: str, n: int = 2500) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else "…" + text[-n:]



# 临时文件的名字：补丁脚本、tmp_ / scratch 开头的、日志
SCRATCH = re.compile(r"^(_patch|patch_tmp|_tmp|tmp_|_scratch|scratch_|_fix\d*\.py$)|\.(log|bak|orig|rej)$", re.I)

class Workbench:
    def __init__(self, data_dir: Path, protected: Callable[[], list] | None = None, git: str | None = None,
                 clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir).resolve()
        self.root = self.data_dir / "workbench"
        self._protected = protected or (lambda: [])
        self._git = git
        self.clock = clock
        self._lock = threading.RLock()
        self.py_error = ""
        self._events: list[tuple[str, str, dict]] = []

    def _note(self, task: str, type_: str, **data) -> None:
        with self._lock:
            self._events.append((task, type_, data))
            del self._events[:-50]

    def drain(self, task: str) -> list[tuple[str, dict]]:
        """这个任务攒下的事件（Agent 记进任务记录，会同步到云端）。"""
        with self._lock:
            mine = [(t, d) for k, t, d in self._events if k == task]
            self._events = [e for e in self._events if e[0] != task]
        return mine

    # ---------------------------------------------------------------- git
    def git(self) -> str | None:
        if self._git:
            return self._git
        found = shutil.which("git")
        if found:
            return found
        own = self.data_dir / "tools" / "mingit" / "cmd" / ("git.exe" if os.name == "nt" else "git")
        return str(own) if own.exists() else None

    def _run_git(self, cwd: Path, *args, check: bool = True, timeout: float = 120,
                 who: bool = False) -> subprocess.CompletedProcess:
        git = self.git()
        if not git:
            raise RuntimeError("这台电脑上没有 git")
        pre = ["-c", "core.quotepath=false"]
        if who and not self._has_identity(cwd):
            pre += ["-c", f"user.name={BOT[0]}", "-c", f"user.email={BOT[1]}"]
        r = subprocess.run([git, *pre, *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=_NO_WINDOW)
        if check and r.returncode != 0:
            raise RuntimeError(f"git {' '.join(str(a) for a in args[:2])} 失败：{(r.stderr or r.stdout).strip()[:400]}")
        return r

    def _has_identity(self, cwd: Path) -> bool:
        git = self.git()
        r = subprocess.run([git, "config", "user.name"], cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20, creationflags=_NO_WINDOW)
        return bool(r.stdout.strip())

    # ---------------------------------------------------------------- 记录
    def folder(self, task: str) -> Path:
        return self.root / "tasks" / re.sub(r"[^\w.-]", "_", task or "no-task")

    def state(self, task: str) -> dict:
        try:
            d = json.loads((self.folder(task) / "state.json").read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, task: str, st: dict) -> None:
        f = self.folder(task)
        f.mkdir(parents=True, exist_ok=True)
        tmp = f / "state.tmp"
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, f / "state.json")

    # ---------------------------------------------------------------- 哪些算他的 git 项目
    def repo_of(self, p) -> Path | None:
        """p 所在的 git 项目（最外面那层 .git 往上找到的第一个）；远黛自己的程序、数据文件夹里的、副本里的都不算。"""
        p = Path(p)
        try:
            p = p.resolve()
        except OSError:
            return None
        d = p if p.is_dir() else p.parent
        while not d.exists() and d != d.parent:
            d = d.parent
        top = None
        for cand in [d, *d.parents]:
            if (cand / ".git").exists():
                top = cand
                break
        if top is None:
            return None
        if _inside(top, self.data_dir):
            return None
        for prot in self._protected():
            if prot and (_inside(top, Path(prot)) or _inside(Path(prot), top)):
                return None
        return top

    def _copy_of(self, task: str, repo: Path) -> dict | None:
        for c in self.state(task).get("copies", []):
            if c["status"] == OPEN and _norm(c["repo"]) == _norm(repo) and Path(c["copy"]).is_dir():
                return c
        return None

    def open_copies(self, task: str) -> list[dict]:
        return [c for c in self.state(task).get("copies", []) if c["status"] == OPEN and Path(c["copy"]).is_dir()]

    # ---------------------------------------------------------------- 副本
    def copy_for(self, task: str, repo: Path) -> tuple[dict, bool]:
        """这个任务里 repo 的副本（没有就建）。返回 (副本记录, 是不是刚建的)。建不了抛 RuntimeError（说人话）。"""
        with self._lock:
            have = self._copy_of(task, repo)
            if have:
                return have, False
            head = self._run_git(repo, "rev-parse", "--verify", "HEAD", check=False)
            if head.returncode != 0:
                raise RuntimeError(f"{repo.name} 还没有任何提交，拿不了副本")
            st = self.state(task)
            copies = st.setdefault("copies", [])
            n = sum(1 for c in copies if _norm(c["repo"]) == _norm(repo))
            name = repo.name + (f"-{n + 1}" if n else "")
            dest = self.folder(task) / name
            branch = f"yuandai/{task}" + (f"-{n + 1}" if n else "")
            if self._run_git(repo, "rev-parse", "--verify", f"refs/heads/{branch}", check=False).returncode == 0:
                branch += f"-{int(self.clock()) % 100000}"
            shutil.rmtree(dest, ignore_errors=True)
            dest.parent.mkdir(parents=True, exist_ok=True)
            self._run_git(repo, "worktree", "add", "-b", branch, str(dest), "HEAD", timeout=300)
            linked = self._link_extras(repo, dest)
            rec = {"repo": str(repo), "copy": str(dest), "branch": branch, "base": head.stdout.strip(),
                   "status": OPEN, "created": round(self.clock(), 1), "linked": linked}
            copies.append(rec)
            self._save(task, st)
            self._note(task, "copy", repo=repo.name, linked=linked)
            return rec, True

    def _link_extras(self, repo: Path, dest: Path) -> list[str]:
        """node_modules / .venv 链接过去（不用重新装），根目录的 .env* 拷一份（build 要用）。"""
        done = []
        for name in LINK_DIRS:
            src, dst = repo / name, dest / name
            if src.is_dir() and not dst.exists():
                try:
                    if os.name == "nt":
                        import _winapi   # 目录联接（junction）：Windows 上不用管理员权限
                        _winapi.CreateJunction(str(src), str(dst))
                    else:
                        os.symlink(src, dst, target_is_directory=True)
                    done.append(name)
                except OSError:
                    pass
        try:
            for f in repo.iterdir():
                if f.is_file() and f.name.startswith(".env") and not (dest / f.name).exists():
                    shutil.copy2(f, dest / f.name)
                    done.append(f.name)
        except OSError:
            pass
        return done

    def map_path(self, task: str, p) -> tuple[Path, str]:
        """有副本的项目里的路径 → 副本里的同一个路径。返回 (路径, 换过时的说明)。"""
        p = Path(p)
        for c in self.open_copies(task):
            repo = Path(c["repo"])
            if _inside(p, repo):
                rel = os.path.relpath(os.path.abspath(p), os.path.abspath(repo))
                return (Path(c["copy"]) / rel if rel != "." else Path(c["copy"])), c["copy"]
        return p, ""

    def rewrite_command(self, task: str, command: str) -> tuple[str, list[str]]:
        """命令里写的项目路径换成副本的（大小写、斜杠方向都认）。返回 (新命令, 换了哪些项目)。"""
        hit = []
        for c in self.open_copies(task):
            repo, copy = str(Path(c["repo"])), str(Path(c["copy"]))
            for form, to in ((repo, copy), (repo.replace("\\", "/"), copy.replace("\\", "/"))):
                pat = re.compile(re.escape(form) + r"(?=$|[\\/\s\"';&|>)])", re.IGNORECASE if os.name == "nt" else 0)
                command, k = pat.subn(lambda _m, to=to: to, command)
                if k and Path(repo).name not in hit:
                    hit.append(Path(repo).name)
        return command, hit

    def changed_files(self, c: dict) -> list[str]:
        copy = Path(c["copy"])
        out = set()
        r = self._run_git(copy, "status", "--porcelain", check=False)
        for line in r.stdout.splitlines():
            if len(line) > 3:
                out.add(line[3:].split(" -> ")[-1].strip().strip('"'))
        r = self._run_git(copy, "diff", "--name-only", f"{c['base']}..HEAD", check=False)
        out.update(x.strip() for x in r.stdout.splitlines() if x.strip())
        return sorted(x for x in out if x.split("/")[0] not in LINK_DIRS and not x.startswith(".env"))

    def _pick(self, task: str, which: str = "") -> dict | None:
        opened = self.open_copies(task)
        if not which:
            return opened[0] if len(opened) == 1 else None
        w = _norm(which)
        for c in opened:
            if w in (_norm(c["repo"]), _norm(c["copy"])) or which.strip().lower() in (Path(c["repo"]).name.lower(),
                                                                                    Path(c["copy"]).name.lower()):
                return c
        for c in opened:
            if _inside(Path(which), Path(c["repo"])) or _inside(Path(which), Path(c["copy"])):
                return c
        return None

    def detect_check(self, copy: Path) -> str:
        """项目自己的检查：package.json 里的 build（test 常常是交互的监视模式，不默认跑）；Python 项目跑 pytest。"""
        pkg = copy / "package.json"
        if pkg.is_file():
            try:
                scripts = (json.loads(pkg.read_text(encoding="utf-8")) or {}).get("scripts") or {}
            except (OSError, ValueError):
                scripts = {}
            if scripts.get("build"):
                return "npm run build"
        if (copy / "pytest.ini").is_file() or (copy / "tests").is_dir() or (copy / "conftest.py").is_file():
            return "python -m pytest -q -x"
        return ""

    def _run_check(self, copy: Path, command: str) -> tuple[bool, str]:
        from .tools import command_env, decode_output, kill_tree
        kw: dict = {"creationflags": _NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(command, shell=True, cwd=str(copy), env=command_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        try:
            out, _ = proc.communicate(timeout=CHECK_TIMEOUT)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            return False, f"检查跑了 {CHECK_TIMEOUT // 60} 分钟还没完，停掉了"
        return proc.returncode == 0, f"[exit={proc.returncode}]\n" + _tail(decode_output(out))

    def finish(self, task: str, which: str = "", summary: str = "", check: str = "", skip_check: bool = False) -> str:
        """提交副本里的改动 → 跑检查 → 过了合并回他的项目。返回给她看的结果。"""
        with self._lock:
            c = self._pick(task, which)
            if c is None:
                opened = self.open_copies(task)
                if not opened:
                    return "这个任务里没有打开的副本（没改过 git 项目里的文件，或者已经合并 / 扔掉了）。"
                return "有几个副本，which 写项目名：" + "、".join(Path(x["repo"]).name for x in opened)
            copy, repo = Path(c["copy"]), Path(c["repo"])
            summary = (summary or "").strip() or f"远黛的改动（任务 {task}）"
            # 链接过来的 node_modules / .venv、拷过来的 .env* 不能进提交（git 把链接当成普通文件，.gitignore 里的 node_modules/ 管不到它）
            self._run_git(copy, "add", "-A")
            if c.get("linked"):
                self._run_git(copy, "reset", "-q", "--", *c["linked"], check=False)
            scratch = self._scratch_files(copy)
            if scratch:
                self._run_git(copy, "reset", "-q", "--", *scratch, check=False)
            if self._run_git(copy, "diff", "--cached", "--quiet", check=False).returncode != 0:
                self._run_git(copy, "commit", "-q", "-m", summary, who=True)
            files = [f for f in self.changed_files(c) if f not in scratch]
            if not files:
                self._close(task, c, DISCARDED, why="副本里没改东西")
                return f"{repo.name} 的副本里没改东西，副本已经收掉了。"
            cmd = (check or "").strip() or ("" if skip_check else self.detect_check(copy))
            ran = ""
            if cmd and not skip_check:
                ok, out = self._run_check(copy, cmd)
                c2 = self._update(task, c, last_check={"command": cmd, "ok": ok, "output": out[-1500:],
                                                       "at": round(self.clock(), 1)})
                self._note(task, "check", repo=repo.name, command=cmd, ok=ok, output=out[-600:])
                if not ok:
                    return (f"检查没过（{cmd}），没有合并，他的项目没动：\n{out}\n\n"
                            f"在副本 {copy} 里改好再用 workbench_finish；确实改不好，就照实告诉他哪里不行（改动留在副本里）。")
                c = c2 or c
                ran = f"检查 {cmd} 过了。"
            else:
                ran = "这个项目没有能自动跑的检查（没有 build 脚本 / 测试），只能靠你自己验过的。"
            before = self._run_git(repo, "rev-parse", "HEAD").stdout.strip()
            m = self._run_git(repo, "merge", "--no-ff", "--no-edit", "-m", f"远黛：{summary}", c["branch"],
                              check=False, who=True, timeout=300)
            if m.returncode != 0:
                self._run_git(repo, "merge", "--abort", check=False)
                why = _tail(m.stderr or m.stdout, 600)
                self._update(task, c, merge_error=why)
                self._note(task, "merge_failed", repo=repo.name, why=why[:300])
                return (f"{ran}但合并回 {repo.name} 没成，他的项目没动：{why}\n"
                        "多半是他的项目里有没提交的改动碰到了同一个文件，或者他那边后来也改了同一处。"
                        "副本还留着：告诉他是哪几个文件，等他处理，或者在副本里照他那边的改法调整后再试。")
            merged = self._run_git(repo, "rev-parse", "HEAD").stdout.strip()
            self._close(task, c, MERGED, before=before, merge=merged, files=files, summary=summary)
            self._note(task, "merged", repo=repo.name, files=len(files), checked=bool(cmd and not skip_check))
            return (f"{ran}已经合并回 {repo.name}（{len(files)} 个文件：{'、'.join(files[:8])}"
                    f"{'…' if len(files) > 8 else ''}）。他的项目现在就是改好的样子；要推送就在他的项目里 push。"
                    "他觉得不好可以在“任务”里一键撤回。"
                    + (f"\n临时文件没带进去：{'、'.join(scratch[:6])}{'…' if len(scratch) > 6 else ''}"
                       "（随副本一起删了）。" if scratch else ""))

    def _scratch_files(self, copy: Path) -> list[str]:
        """这次新加的、一看就是临时用的文件（_patch*.py、tmp_*、*.log……）：不合并进他的项目。
        12-06 她改自己代码时 edit_file 对不上，写了 _patch_honesty.py、_patch2～6.py 六个补丁脚本去改，
        合并时连这六个一起进了他的项目根目录。"""
        r = self._run_git(copy, "diff", "--cached", "--name-only", "--diff-filter=A", check=False)
        return [f for f in (x.strip().strip('"') for x in r.stdout.splitlines()) if f and SCRATCH.search(f.split("/")[-1])]

    def discard(self, task: str, which: str = "") -> str:
        with self._lock:
            c = self._pick(task, which)
            if c is None:
                return "没有这个副本。"
            self._close(task, c, DISCARDED, why="扔掉了")
            self._note(task, "discarded", repo=Path(c["repo"]).name)
            return f"{Path(c['repo']).name} 的副本扔掉了，他的项目没动。"

    def _update(self, task: str, c: dict, **fields) -> dict | None:
        st = self.state(task)
        for x in st.get("copies", []):
            if x["copy"] == c["copy"] and x["branch"] == c["branch"]:
                x.update(fields)
                self._save(task, st)
                return x
        return None

    def _close(self, task: str, c: dict, status: str, **fields) -> None:
        repo, copy = Path(c["repo"]), Path(c["copy"])
        for name in c.get("linked", []):          # 先拆链接：worktree remove --force 会顺着链接删真的 node_modules
            p = copy / name
            try:
                if p.is_symlink():
                    p.unlink()
                elif os.name == "nt" and p.is_dir() and _is_junction(p):
                    os.rmdir(p)
            except OSError:
                pass
        self._run_git(repo, "worktree", "remove", "--force", str(copy), check=False, timeout=120)
        shutil.rmtree(copy, ignore_errors=True)
        self._run_git(repo, "worktree", "prune", check=False)
        self._run_git(repo, "branch", "-D", c["branch"], check=False)
        self._update(task, c, status=status, closed=round(self.clock(), 1), **fields)

    # ---------------------------------------------------------------- 不是 git 项目的文件：改之前留底
    def before_write(self, task: str, p: Path) -> None:
        if not task:
            return
        p = Path(p)
        if _inside(p, self.data_dir):          # 数据文件夹里她自己的地方（项目、临时文件）：不用留底
            return
        with self._lock:
            st = self.state(task)
            saved = st.setdefault("saved", [])
            if any(_norm(x["path"]) == _norm(p) for x in saved):
                return
            rec = {"path": str(p), "existed": p.exists(), "at": round(self.clock(), 1)}
            if p.is_file():
                if p.stat().st_size > MAX_SAVE:
                    rec["too_big"] = True
                else:
                    box = self.folder(task) / "saved"
                    box.mkdir(parents=True, exist_ok=True)
                    dst = box / f"{len(saved) + 1}-{p.name}"
                    shutil.copy2(p, dst)
                    rec["copy"] = str(dst)
            elif p.exists():
                return                                     # 是个文件夹：不管
            saved.append(rec)
            self._save(task, st)

    def prune(self, days: int = 30) -> int:
        """留底的文件放 days 天就删（撤回也就是当天、过几天的事）；副本不动（里面可能有她没合并的改动）。"""
        n, cutoff = 0, self.clock() - days * 86400
        for box in (self.root / "tasks").glob("*/saved"):
            try:
                if box.stat().st_mtime < cutoff:
                    shutil.rmtree(box, ignore_errors=True)
                    n += 1
            except OSError:
                pass
        return n

    # ---------------------------------------------------------------- 撤回
    def undo(self, task: str) -> dict:
        """合并过的退掉、留过底的放回原样。返回 {ok, done: [...], problems: [...]}。"""
        done, problems = [], []
        with self._lock:
            st = self.state(task)
            for c in st.get("copies", []):
                if c["status"] == OPEN:
                    self._close(task, c, DISCARDED, why="撤回时扔掉")
                    done.append(f"{Path(c['repo']).name} 的副本扔掉了")
                elif c["status"] == MERGED and c.get("merge"):
                    repo = Path(c["repo"])
                    r = self._run_git(repo, "revert", "-m", "1", "--no-edit", c["merge"], check=False, who=True,
                                      timeout=300)
                    if r.returncode == 0:
                        self._update(task, c, status=UNDONE, undone=round(self.clock(), 1))
                        done.append(f"{repo.name}：合并的那次退掉了（新加了一次撤回的提交）")
                    else:
                        self._run_git(repo, "revert", "--abort", check=False)
                        problems.append(f"{repo.name}：退不掉（{_tail(r.stderr or r.stdout, 300)}），多半是后来又改过同一处")
            st = self.state(task)
            for rec in st.get("saved", []):
                if rec.get("restored"):
                    continue
                p = Path(rec["path"])
                try:
                    if rec.get("copy") and Path(rec["copy"]).is_file():
                        p.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(rec["copy"], p)
                        done.append(f"放回原样：{p.name}")
                    elif not rec["existed"]:
                        if p.is_file():
                            p.unlink()
                            done.append(f"删掉了她新建的：{p.name}")
                    else:
                        problems.append(f"{p.name}：" + ("留底放太久已经删了" if rec.get("copy") else "太大，当时没留底") + "，放不回去")
                        continue
                    rec["restored"] = round(self.clock(), 1)
                except OSError as e:
                    problems.append(f"{p.name}：{e}")
            self._save(task, st)
        return {"ok": not problems, "done": done, "problems": problems}

    # ---------------------------------------------------------------- 给网页 / 提醒用
    def brief(self, task: str) -> dict | None:
        st = self.state(task)
        if not st:
            return None
        copies = [{"repo": Path(c["repo"]).name, "status": c["status"], "files": c.get("files") or [],
                   "check": (c.get("last_check") or {}).get("command", ""),
                   "check_ok": (c.get("last_check") or {}).get("ok"),
                   "merge_error": c.get("merge_error", "")} for c in st.get("copies", [])]
        saved = [{"name": Path(x["path"]).name, "new": not x["existed"], "restored": bool(x.get("restored"))}
                 for x in st.get("saved", [])]
        undoable = any(c["status"] in (OPEN, MERGED) for c in st.get("copies", [])) or \
            any(not x.get("restored") and (x.get("copy") or not x["existed"]) for x in st.get("saved", []))
        return {"copies": copies, "saved": saved, "undoable": undoable}

    def unmerged_note(self, task: str) -> str:
        """交差前：副本里还有没合并的改动 → 提醒她一次。"""
        lines = []
        for c in self.open_copies(task):
            try:
                files = self.changed_files(c)
            except (RuntimeError, OSError, subprocess.SubprocessError):
                files = []
            if files:
                lines.append(f"- {Path(c['repo']).name}（副本 {c['copy']}）：改了 {len(files)} 个文件，还没合并回他的项目")
        if not lines:
            return ""
        return ("你在副本里的改动还没合并回他的项目——他的项目现在还是原来的样子：\n" + "\n".join(lines) +
                "\n验过以后用 workbench_finish 合并（程序会先跑检查）；不该合并的用 workbench_discard 扔掉，"
                "并在回答里照实说。")

    # ---------------------------------------------------------------- 她装的 Python 包
    @property
    def py_lib(self) -> Path:
        return self.root / "pylib"

    def install_hook(self, purelib: str | Path | None = None) -> bool:
        """在远黛自己的 Python 里放一个 .pth：只有带着 YUANDAI_WORK_PY 的进程（她跑的命令）才把 data/workbench/pylib
        放到最前面、pip 装进那里；远黛自己运行时没有这个变量，什么都不变。
        为什么不用 venv：安装包里的是精简版 Python（python3x._pth），venv 建出来也认不了自己的 site-packages；
        为什么不直接设 PIP_TARGET：她用别的 Python（ComfyUI 自带的）装包时也会被带走。"""
        try:
            if purelib is None:
                import sysconfig
                purelib = sysconfig.get_paths()["purelib"]
            f = Path(purelib) / "yuandai-workbench.pth"
            # 放在标准库后面、远黛的 site-packages 前面：她装的新版本优先，标准库不会被同名的包盖住
            line = ("import os, sys; p = os.environ.get('YUANDAI_WORK_PY'); "
                    "p and (sys.path.insert(next((i for i, x in enumerate(sys.path) if 'site-packages' in x), "
                    "len(sys.path)), p), os.environ.setdefault('PIP_TARGET', p), "
                    "os.environ.setdefault('PIP_UPGRADE', '1'))\n")
            if not f.is_file() or f.read_text(encoding="utf-8") != line:
                f.write_text(line, encoding="utf-8")
            self.py_lib.mkdir(parents=True, exist_ok=True)
            self.py_ready = True
        except OSError as e:
            self.py_error = str(e)[:300]
            self.py_ready = False
        return self.py_ready

    py_ready = False

    def saw_pip(self, task: str, command: str) -> None:
        """她的命令里有 pip install：记下装到哪了（云端算“怎么算成”④：装进远黛自己的 Python 的 = 0）。
        用别的 Python（写了路径的 python.exe、别的项目的 .venv）装的算 other——那是她有意装给那个程序的。"""
        for part in re.split(r"&&|\|\||[;&|]", command or ""):
            if not _PIP.search(part):
                continue
            where = "other" if _OTHER_PY.search(part) else ("workbench" if self.py_ready else "program")
            self._note(task, "pip", into=where, command=part.strip()[:200])

    def py_env(self) -> dict:
        """她跑命令时加的环境变量（没装好钩子就是空的：照旧）。"""
        if not self.py_ready:
            return {}
        scripts = self.py_lib / "bin"           # pip --target 把 pyinstaller 这类命令放在这里
        return {"YUANDAI_WORK_PY": str(self.py_lib),
                "PATH": str(scripts) + os.pathsep + os.environ.get("PATH", "")}


_PIP = re.compile(r"(?i)\bpip3?(\.exe)?[\"']?\s+install\b")
# 写了路径的 python / pip（ComfyUI 的 python_embeded\python.exe、项目\.venv\Scripts\pip）：装给那个程序，不是远黛的
_OTHER_PY = re.compile(r"(?i)[\\/][^\s\\/\"']*(python[\w.]*|pip3?)(\.exe)?[\"']?\s")


def _is_junction(p: Path) -> bool:
    try:
        return bool(getattr(os.path, "isjunction", lambda _x: False)(p)) or (
            os.lstat(p).st_file_attributes & 0x400 != 0)   # FILE_ATTRIBUTE_REPARSE_POINT
    except (OSError, AttributeError):
        return False


def register_tools(registry, bench: Workbench) -> None:
    from .tools import Tool
    registry.workbench = bench
    registry.register(Tool(
        name="workbench_finish",
        description=("把副本里的改动合并回他的 git 项目。你第一次改某个 git 项目里的文件时，程序已经自动给这次任务拿了副本，"
                     "之后读写、跑命令都在副本里（工具结果里会说）。做完、自己验过以后调用：程序提交副本里的改动，跑项目的检查"
                     "（check 写命令，例如 npm run build、pytest；不写就按项目自己认），过了才合并回去；没过会把输出给你，"
                     "在副本里改好再调用。which：项目名（只有一个副本时不用写）；summary：一句话说改了什么（会写进提交说明）。"),
        parameters={"type": "object", "properties": {
            "summary": {"type": "string"}, "which": {"type": "string"}, "check": {"type": "string"},
            "skip_check": {"type": "boolean", "description": "确实没法自动检查（例如只改了文档）才设 true"}},
            "required": ["summary"]},
        fn=lambda summary="", which="", check="", skip_check=False: bench.finish(
            registry.task_id, which, summary, check, skip_check)))
    registry.register(Tool(
        name="workbench_discard",
        description="扔掉副本里的改动（他的项目不会动）。改错了想从头来、或者这些改动不该进他的项目时用。",
        parameters={"type": "object", "properties": {"which": {"type": "string"}}},
        fn=lambda which="": bench.discard(registry.task_id, which)))


__all__ = ["Workbench", "register_tools", "OPEN", "MERGED", "DISCARDED", "UNDONE"]

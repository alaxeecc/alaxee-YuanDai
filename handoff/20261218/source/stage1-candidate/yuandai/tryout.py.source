"""改了代码、页面以后，真跑一遍（2026-12-03，他说“像 Antigravity 那样能自动测试、反复验证的一整套流程”，选了第 4 项）。

验收单（planning.py）只管“交差前用工具看一眼现在的样子”。读一遍自己刚写的代码不算试过——
这里管“真的去用一遍”：

- 程序数着她改了哪些代码 / 页面文件（write_file、edit_file 成功的）；
- 交差前按这个项目自己的办法找出怎么试：项目自带的测试（pytest、npm test、cargo test、go test、make test）、
  构建（npm run build）；页面就用浏览器打开点一遍、截图；什么测试都没有的，写个小脚本或命令真调用一下改的地方；
- 找到的试法作为验收条件加进计划（标着“程序加的”，他在验收单里看得到），和她自己写的验收条件一起走验收那一套：
  要跑的，上一次改代码以后真跑过（命令成功执行）才能记“过了”，验收单上附着跑了什么命令、退出码几；
  要用浏览器的，上一次改了以后真在浏览器里打开过才能记“过了”；
- 没开“允许运行命令”、没有浏览器的，照实记“验不了”并告诉他（不硬编一个“过了”）。

- 改完以后她已经自己跑过了的（云端 11-20～12-03：改了代码的 36 件事，件件改完都跑过命令——多半是她写来干活的
  小脚本，写完就跑）：程序直接记“过了”，附上跑了什么、退出码几，不再多问一轮；跑了但报错的才让她接着改；
- 临时脚本（tmp / temp 文件夹里、tmp_ 开头的、项目 .gitignore 掉的、做完已经删掉的）不算项目的代码：
  不为它去跑整个项目的测试（12-02 她在远黛代码仓库的 data\\tmp 里写推送脚本——往上找会找到远黛自己的 1400 多个测试）。

不花额外的模型调用：全是看文件夹里有什么（标志文件、package.json 里的 scripts）。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from .verify import UNKNOWN_OUTCOME

# 改了这些才要“真跑一遍”；文档、表格、文字不用
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".html", ".htm",
            ".rs", ".go", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".rb", ".php", ".sh", ".ps1", ".bat", ".cmd",
            ".lua", ".dart", ".swift"}
PAGE_EXT = {".html", ".htm"}
FRONT_EXT = PAGE_EXT | {".css", ".scss", ".jsx", ".tsx", ".vue", ".svelte"}
WRITE_TOOLS = {"write_file", "edit_file"}
RUN_TOOLS = {"run_command", "start_command", "check_command"}
MARKERS = ("package.json", "pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini", "Cargo.toml", "go.mod",
           "Makefile", "makefile", "pom.xml", "build.gradle", "build.gradle.kts")
UP_MOST = 8               # 从改的文件往上最多找几层项目根
MAX_WAYS = 3              # 最多加几条“真跑一遍”的验收条件
NO_TEST = re.compile(r"no test specified", re.I)
SCRATCH_DIRS = {"tmp", "temp", "scratch", ".tmp"}
SCRATCH_NAME = re.compile(r"^(?:tmp|temp|scratch)[_\-.]", re.I)
_EXIT = re.compile(r"\[exit=(-?\d+)\]")
_QUICK_END = "它很快就结束了：\n"

NEED_RUN, NEED_BROWSER = "run", "browser"
NO_SHELL = "（现在没开“允许运行命令”：跑不了就记“验不了”，在回答里请他到设置里打开）"
NO_BROWSER = "（现在没有浏览器工具：能用命令起服务、web_fetch 看页面内容就那样看，实在看不了记“验不了”）"


def is_code(path) -> bool:
    return Path(str(path)).suffix.lower() in CODE_EXT


def is_browser(name: str) -> bool:
    return "browser_" in str(name).split("__")[-1]


def changed_file(name: str, args: dict, top: Path) -> Path | None:
    """这次工具调用改了哪个代码 / 页面文件（成功的才调用这里）；不是改代码返回 None。"""
    if name not in WRITE_TOOLS or not isinstance(args, dict):
        return None
    raw = str(args.get("path") or "").strip()
    if not raw or not is_code(raw):
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = Path(top) / p
    try:
        return p.resolve()
    except OSError:
        return p


def _job_exit(job_id: str, report: str) -> int | None:
    # 只信这一个任务的自然退出码。核对整个标签后的报告头（标签可带换行），
    # 避免查询返回时还在跑、记账时恰好结束，把旧报告也当成退出凭证。
    from .jobs import JOBS
    job = JOBS.get(job_id)
    if job is None or job.running or job.stopped or job.code is None:
        return None
    status = "成功" if job.code == 0 else "出错了"
    if report.startswith(f"{job.id}（{job.label()}）跑完了，退出码 {job.code}（{status}），用了 "):
        return job.code
    return None


def ran(name: str, args: dict, result: str) -> dict | None:
    """这次是不是真把命令跑起来了：{"command", "exit"}（exit 是 None 表示在后台跑着 / 看不出退出码）。"""
    if name not in RUN_TOOLS or str(result).startswith(("错误", UNKNOWN_OUTCOME)):
        return None
    args = args if isinstance(args, dict) else {}
    if name == "check_command":
        jid = str(args.get("job_id") or "").strip()
        code = _job_exit(jid, result) if jid else None
        return {"command": jid, "exit": code} if code is not None else None
    cmd = " ".join(str(args.get("command") or "").split())[:160]
    exit_code = None
    if name == "run_command":
        m = _EXIT.match(str(result)[:200])
        if m:
            exit_code = int(m.group(1))
    elif result.startswith(_QUICK_END):
        report = result[len(_QUICK_END):]
        exit_code = _job_exit(report.partition("（")[0], report)
    return {"command": cmd or name, "exit": exit_code}


def project_root(file: Path, top: Path) -> Path:
    """从改的文件往上找项目根（有 package.json / pyproject.toml / Cargo.toml… 的那层）；找不到就是文件所在的文件夹。"""
    top = Path(top).resolve()
    d = Path(file).parent
    for _ in range(UP_MOST):
        if any((d / m).is_file() for m in MARKERS):
            return d
        if d == top or d.parent == d:
            break
        d = d.parent
    return Path(file).parent


def scratch(file: Path, root: Path) -> bool:
    """临时脚本：不算这个项目的代码（tmp 文件夹里、tmp_ 开头、被项目的 .gitignore 掉的）。"""
    f = Path(file)
    if SCRATCH_NAME.match(f.name):
        return True
    try:
        parts = f.resolve().relative_to(Path(root).resolve()).parts[:-1]
    except (ValueError, OSError):
        parts = f.parent.parts[-3:]
    if any(x.lower() in SCRATCH_DIRS for x in parts):
        return True
    git = shutil.which("git")
    if not git or not (Path(root) / ".git").exists():
        return False
    try:
        r = subprocess.run([git, "check-ignore", "-q", str(f)], cwd=str(root), capture_output=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _read(p: Path, most: int = 200_000) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:most]
    except OSError:
        return ""


def _scripts(root: Path) -> dict:
    try:
        data = json.loads(_read(root / "package.json") or "{}")
    except ValueError:
        return {}
    s = data.get("scripts") if isinstance(data, dict) else None
    return s if isinstance(s, dict) else {}


def _has_pytest(root: Path) -> bool:
    if (root / "pytest.ini").is_file() or (root / "conftest.py").is_file():
        return True
    if "[tool.pytest" in _read(root / "pyproject.toml") or "[tool:pytest]" in _read(root / "setup.cfg"):
        return True
    if "[pytest]" in _read(root / "tox.ini"):
        return True
    for d in (root, root / "tests", root / "test"):
        try:
            if d.is_dir() and (any(d.glob("test_*.py")) or any(d.glob("*_test.py"))):
                return True
        except OSError:
            pass
    return False


def test_commands(root: Path) -> list[str]:
    """这个项目自己的测试 / 检查命令（按项目里有什么）。"""
    out = []
    scripts = _scripts(root)
    if scripts:
        t = str(scripts.get("test") or "")
        if t and not NO_TEST.search(t):
            out.append("npm test")
        for k in ("lint", "typecheck", "build"):
            if k in scripts:
                out.append(f"npm run {k}")
    if _has_pytest(root):
        out.append("python -m pytest -q")
    if (root / "Cargo.toml").is_file():
        out.append("cargo test")
    if (root / "go.mod").is_file():
        out.append("go test ./...")
    mk = _read(root / "Makefile") or _read(root / "makefile")
    if re.search(r"^test\s*:", mk, re.M):
        out.append("make test")
    return out[:3]


def _rel(p: Path, top: Path) -> str:
    try:
        return str(Path(p).relative_to(Path(top).resolve())).replace("\\", "/") or "."
    except ValueError:
        return str(p)


def _single_run(f: Path) -> str:
    """没有测试时，单个文件怎么真跑一下。"""
    ext = f.suffix.lower()
    if ext == ".py":
        return f"python {f.name}" if "__main__" in _read(f) else f"python -m py_compile {f.name}，再写个小脚本 import 它调用改的函数"
    if ext in (".js", ".mjs", ".cjs"):
        return f"node --check {f.name}，能直接跑的 node {f.name}"
    if ext == ".sh":
        return f"bash -n {f.name}，再真跑一次"
    if ext == ".ps1":
        return f"powershell -File {f.name}"
    return "写个小脚本或命令调用改的地方"


def ways(files, top, can_run: bool = True, has_browser: bool = True) -> list[dict]:
    """改了这些代码 / 页面文件：交差前怎么真跑一遍。每条 {"text", "how", "need", "keys"}，最多 MAX_WAYS 条。
    keys：改完以后跑过的命令里有这些字，就算已经跑过了（Plan.add_ways 直接按退出码记）。"""
    top = Path(top)
    files = [Path(f) for f in files if is_code(f) and Path(f).exists()]     # 做完已经删掉的临时脚本不用跑
    if not files:
        return []
    by_root: dict[tuple, list[Path]] = {}
    for f in files:
        root = project_root(f, top)
        loose = scratch(f, root)
        by_root.setdefault((f.parent if loose else root, loose), []).append(f)
    out = []
    for (root, loose), fs in by_root.items():
        where = _rel(root, top)
        at = "" if where == "." else f"（在 {where} 里）"
        cmds = [] if loose else test_commands(root)
        scripts = _scripts(root)
        front = [f for f in fs if f.suffix.lower() in FRONT_EXT]
        pages = [f for f in fs if f.suffix.lower() in PAGE_EXT]
        if cmds:
            how = "；".join(f"`{c}`" for c in cmds) + at + ("" if can_run else NO_SHELL)
            out.append({"text": f"项目自带的测试 / 检查跑一遍，全过{at}", "how": how, "need": NEED_RUN,
                        "keys": ["pytest" if "pytest" in c else c for c in cmds]})
        elif [f for f in fs if f.suffix.lower() not in FRONT_EXT]:
            code = [f for f in fs if f.suffix.lower() not in FRONT_EXT]
            how = "没有现成的测试：" + "；".join(_single_run(f) for f in code[:2]) + at + "，看输出对不对" \
                  + ("" if can_run else NO_SHELL)
            out.append({"text": f"改的代码真跑过一次，输出对{at}", "how": how,
                        "need": NEED_RUN, "keys": [f.name for f in code]})
        if front:
            dev = next((k for k in ("dev", "start", "serve", "preview") if k in scripts), "")
            if dev:
                how = f"start_command `npm run {dev}`{at}，浏览器打开它给的地址，点主要的按钮、看控制台有没有报错，截图"
            elif pages:
                url = Path(pages[0]).resolve().as_uri()
                how = f"浏览器打开 {url}，点主要的按钮、看控制台有没有报错，截图"
            else:
                how = "浏览器打开用到这些文件的页面，点一遍、看控制台有没有报错，截图"
            if not has_browser:
                how += NO_BROWSER
            out.append({"text": f"在浏览器里打开点一遍：该有的都在、点了有反应、没有报错{at}", "how": how,
                        "need": NEED_BROWSER if has_browser else NEED_RUN if dev and can_run else "", "keys": []})
    return out[:MAX_WAYS]

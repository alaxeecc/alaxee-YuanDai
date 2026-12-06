"""她干活的文件夹（工作文件夹）：放在哪、里面怎么放（12-06 他：“工作区是默认的改不了，所有文件都混在一起”）。

以前：装好的程序固定用 %LOCALAPPDATA%\\YuanDai\\workspace，能改的只有“选模型 → 连接信息 → 高级”里一个没人找得到的输入框，
而且只有换模型时才一起存；她写的文件（小游戏、表格、脚本、草稿）全都直接放在最外层，一个月下来几十个散文件混在一起。

现在：
1. 设置 → 能力 → 文件与权限 最上面一张“工作文件夹”卡片：选文件夹（系统的选择框）、打开、恢复默认，单独保存，马上生效。
2. 每件事一个文件夹：她开始一件新的事要写文件时，先在工作文件夹里建一个“日期 + 这件事”的文件夹，东西都放进去；
   往最外层直接写新文件，程序会拦下来，告诉她放进哪个文件夹（最近用过的列给她，接着做以前的事就放回原来的）。
   工作文件夹本身是个 git 项目（开发用的仓库、他自己的项目）时不管：项目有自己的结构。
3. 以前散在外面的文件：卡片上一个按钮，按修改日期收进“之前散放的文件/日期/”，留一份整理记录（哪个文件搬到了哪）。
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

OLD_LOOSE = "之前散放的文件"          # 整理以前散着的文件时收进这里
TIDY_LOG = "整理记录.txt"
RECENT_SHOWN = 5


def _is_project(root: Path) -> bool:
    """工作文件夹本身是不是一个项目（git 仓库 / 远黛程序文件夹）：是的话不按“每件事一个文件夹”管。"""
    from .config import PROJECT_ROOT
    try:
        return (root / ".git").exists() or root.resolve() == PROJECT_ROOT.resolve()
    except OSError:
        return True


def tidy_active(settings) -> bool:
    """这次的她要不要守“每件事一个文件夹”：设置开着（默认开），工作文件夹不是一个项目。"""
    if not getattr(settings, "tidy", False):
        return False
    return not _is_project(Path(settings.working_dir))


def recent_folders(root: Path, n: int = RECENT_SHOWN) -> list[str]:
    """工作文件夹里最近改过的几个文件夹（新的在前），提示她接着做以前的事放回原来的。"""
    try:
        dirs = [d for d in root.iterdir() if d.is_dir() and not d.name.startswith(".") and d.name != OLD_LOOSE]
        dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    except OSError:
        return []
    return [d.name for d in dirs[:n]]


def folder_name(topic: str, today: _dt.date | None = None) -> str:
    """“2026-12-06 霓虹雨城” 这样的文件夹名：日期 + 这件事（去掉文件名里不能用的字符）。"""
    today = today or _dt.date.today()
    topic = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", topic or "").strip(" .")[:40] or "这件事"
    return f"{today.isoformat()} {topic}"


def loose_write(settings, p: Path, today: _dt.date | None = None) -> str:
    """要往工作文件夹最外层写一个新文件：返回拦下来时给她看的话；不用拦返回 \"\"。
    已经有的文件照常能改（他自己放在那儿的、整理以前就有的）；放在子文件夹里的不管。"""
    if not tidy_active(settings):
        return ""
    root = Path(settings.working_dir).resolve()
    try:
        if p.parent.resolve() != root or p.exists():
            return ""
    except OSError:
        return ""
    example = f"{folder_name(p.stem, today)}/{p.name}"
    recent = recent_folders(root)
    tail = (f"最近用过的文件夹：{'、'.join(recent)}——接着做其中哪件事，就放回那个文件夹。" if recent else "")
    return (f"没有写：工作文件夹最外层不直接放新文件（他要求每件事一个文件夹，不要都混在一起）。"
            f"开始一件新的事就建一个“日期 + 这件事”的文件夹放进去，比如 path 写成 {example}；"
            f"这件事以后的文件、脚本、临时文件都放在同一个文件夹，跑命令时 cwd 也设成它。{tail}"
            f"他明确说了要放在最外层，就告诉他设置里“工作文件夹”卡片可以关掉“每件事一个文件夹”。")


PROMPT_RULE = ("- 工作目录里每件事一个文件夹（他要求的，不要都混在一起）：开始一件新的事要写文件时，先想好放进哪个文件夹——"
               "新的事就在工作目录下建一个“日期 + 这件事”的文件夹（如“2026-12-06 霓虹雨城小游戏”），"
               "这件事的文件、脚本、临时文件都放进去，跑命令时 cwd 也设成它；接着做以前的事就用原来那个文件夹；"
               "他指定了位置就照他说的。")


# ---------- 设置页：换文件夹 ----------

def check_choice(raw: str, data_dir: Path) -> Path:
    """他选 / 填的工作文件夹：要完整路径；不存在就建；不能放在远黛的程序文件夹、数据文件夹里。不行就 ValueError（说给他听的话）。"""
    from . import paths as _paths
    from .config import PROJECT_ROOT
    text = str(raw or "").strip().strip('"')
    if not text:
        raise ValueError("没有选文件夹")
    p = Path(os.path.expandvars(text)).expanduser()
    if not p.is_absolute():
        raise ValueError(f"请写完整的路径，比如 D:\\远黛的文件（现在是“{text}”）")
    p = Path(os.path.normpath(str(p)))
    data = Path(data_dir).resolve()
    rp = p.resolve()
    if rp == data or data in rp.parents:
        raise ValueError("不能放在远黛自己的数据文件夹里（记忆、设置都在那儿），换一个文件夹")
    if _paths.installed():
        prog = PROJECT_ROOT.resolve()
        if rp == prog or prog in rp.parents:
            raise ValueError("不能放在远黛的程序文件夹里：每次更新程序文件夹都会被换掉，里面的文件会丢")
    if rp == Path(rp.anchor):
        raise ValueError(f"不要直接用整个磁盘（{rp.anchor}），在里面建一个文件夹再选")
    if p.exists() and not p.is_dir():
        raise ValueError(f"{p} 是一个文件，不是文件夹")
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"建不了这个文件夹：{e}") from e
    return p


def loose_files(root: Path) -> list[Path]:
    """工作文件夹最外层散着的文件（不算隐藏文件和整理记录）。"""
    try:
        return sorted(f for f in root.iterdir() if f.is_file() and not f.name.startswith(".") and f.name != TIDY_LOG)
    except OSError:
        return []


def summary(settings) -> dict:
    """设置页那张卡片要的：现在在哪、是不是默认的、每件事一个文件夹开没开、最外层散着几个文件。"""
    from . import config as cfg
    root = Path(settings.working_dir)
    default = cfg.work_base()            # 装好的：%LOCALAPPDATA%\YuanDai\workspace；git 拿下来的：程序文件夹
    try:
        same = root.resolve() == default.resolve()
    except OSError:
        same = False
    project = _is_project(root)
    loose = [] if project else loose_files(root)
    try:
        folders = sum(1 for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))
    except OSError:
        folders = 0
    return {"path": str(root), "default": str(default), "is_default": same, "exists": root.is_dir(),
            "tidy": bool(getattr(settings, "tidy", False)), "project": project,
            "tidy_active": tidy_active(settings), "loose": len(loose),
            "loose_names": [f.name for f in loose[:8]], "folders": folders}


def tidy_up(root: Path, now: _dt.datetime | None = None) -> dict:
    """把最外层散着的文件按修改日期收进“之前散放的文件/2026-12-05/”，在那里留一份整理记录（原来在哪 → 现在在哪）。
    重名不覆盖（加 (2)）；打不开、被占用的跳过。工作文件夹是个项目时什么都不动。"""
    if _is_project(root):
        return {"moved": 0, "skipped": 0, "folder": "", "why": "这是一个项目文件夹，不动它里面的文件"}
    now = now or _dt.datetime.now()
    box = root / OLD_LOOSE
    moved, skipped, lines = 0, [], []
    for f in loose_files(root):
        try:
            day = _dt.date.fromtimestamp(f.stat().st_mtime).isoformat()
            dest_dir = box / day
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f.name
            n = 2
            while dest.exists():
                dest = dest_dir / f"{f.stem} ({n}){f.suffix}"
                n += 1
            shutil.move(str(f), str(dest))
        except OSError as e:
            skipped.append(f"{f.name}（{e.strerror or e}）")
            continue
        moved += 1
        lines.append(f"{f.name}  →  {dest.relative_to(root)}")
    if lines:
        with open(box / TIDY_LOG, "a", encoding="utf-8") as log:
            log.write(f"\n# {now:%Y-%m-%d %H:%M} 整理了 {moved} 个散放的文件\n" + "\n".join(lines) + "\n")
    return {"moved": moved, "skipped": len(skipped), "skipped_names": skipped[:8],
            "folder": str(box) if moved else ""}


def open_folder(folder: Path) -> bool:
    """在资源管理器（访达）里打开。"""
    try:
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]  # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)],  # noqa: S603
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001 — 打不开就只告诉路径
        return False
    return True


_PS_PICK = r"""
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false}
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = '选择远黛的工作文件夹'
$d.ShowNewFolderButton = $true
if ($env:YD_START -and (Test-Path -LiteralPath $env:YD_START)) { $d.SelectedPath = $env:YD_START }
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  [Console]::Out.Write($d.SelectedPath)
}
"""


def pick_folder(start: str = "", timeout: int = 900) -> tuple[str, str]:
    """弹系统的“选择文件夹”框（页面不在远黛自己的窗口里时用；远黛窗口里走 pywebview 的对话框）。
    返回 (选中的路径, 选不了的原因)；他点了取消就是 ("", "")。"""
    if sys.platform != "win32":
        return "", "这台电脑上弹不出选择框，请直接填路径"
    env = {**os.environ, "YD_START": start or ""}
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", _PS_PICK],  # noqa: S603,S607
                           capture_output=True, timeout=timeout, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        return "", f"弹不出选择框（{e}），请直接填路径"
    return r.stdout.decode("utf-8", "replace").strip(), ""

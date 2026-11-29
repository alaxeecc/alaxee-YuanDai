"""远黛自己的东西（设置、记忆、聊天、表情包……）在项目文件夹外面再存一份；丢了，下次打开自动找回。

为什么（12-27 他说）：在 GitHub 上切换了一下分支，之前的设置全没了，连自定义的端口也没了。
原因：设置、记忆、聊天都存在项目文件夹里的 data/（git 不管它）。可仓库里还留着合并前的老分支
（chore/…、docs/…、fix/…、pi-0.1-…、两个 arena/…），那些分支里没有远黛的程序，data/ 也不在忽略列表里，
还把 data/memory/facts.jsonl 等几个文件提交进去了：
- 切到老分支：git 会直接用老分支的文件盖掉 data/ 里同名的（被忽略的文件 git 不保护）；
- 在老分支上 data/ 里的东西都算“改动”，GitHub Desktop 切走时选“把改动留在这个分支”，就整个收进了那个分支的暂存（stash）里，
  回到 main 时 data/ 是空的。
不管是哪种，都不该让他丢东西。

怎么做：
- 备份放在项目文件夹外面（Windows：%LOCALAPPDATA%\\YuanDai\\backup；也可以用环境变量 YUANDAI_BACKUP_DIR 指定），
  git 怎么切分支、清理、重新下载都碰不到。
- `latest/` 是最新的一份（只增不删：data/ 里的文件不见了，备份里的照样留着）；`days/日期/` 每天一份，留最近 7 天。
  只备份她自己的东西；日志、模型引擎、语音条、任务记录、桌面图标这些大的或能重新生成的不备份；单个文件超过 20 MB 的也不备份。
  项目根目录的 .env（API Key）也备份一份（还在你自己的电脑、你自己的用户文件夹里）。
- data/ 里放一个记号文件（.yuandai-keep）。打开远黛时记号不见了 = data/ 被整个换掉或清空了：
  从备份里把 data/ 里没有的文件拷回来（已经有的一个都不覆盖），再告诉他（网页上弹一句）。
  只删了某一个文件（比如“删掉 settings.local.yaml 恢复默认”）时记号还在，不会给他恢复回去。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

MARK = ".yuandai-keep"
REPORT = "keepsafe.json"          # 刚从备份找回过：找回了什么（网页提示一次）
SKIP_TOP = {"logs", "desktop", "media", "tasks", "files", "evals", "skill-evals", "jobs", "tmp", "cache", "voice",
            "backup", "backups"}
SKIP_PATHS = {("brain", "engine"), ("brain", "downloads"), ("pi", "backup")}
MAX_FILE = 20 * 1024 * 1024
KEEP_DAYS = 7
EVERY = 600.0                     # 远黛开着时多久备份一次（秒）
ENV_NAME = "_env"


def backup_root(environ: dict | None = None) -> Path:
    env = os.environ if environ is None else environ
    if env.get("YUANDAI_BACKUP_DIR"):
        return Path(env["YUANDAI_BACKUP_DIR"]).expanduser()
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "YuanDai" / "backup"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "YuanDai" / "backup"
    return Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "yuandai" / "backup"


def _key(data_dir: Path) -> str:
    try:
        p = str(Path(data_dir).resolve())
    except OSError:
        p = str(data_dir)
    return hashlib.sha1(p.lower().encode("utf-8")).hexdigest()[:10]


def _wanted(data_dir: Path):
    """data_dir 里要备份的文件：(相对路径, 绝对路径)。"""
    data_dir = Path(data_dir)
    for root, dirs, files in os.walk(data_dir):
        rel_root = Path(root).relative_to(data_dir)
        parts = rel_root.parts
        if parts and parts[0] in SKIP_TOP:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if (parts + (d,))[:2] not in SKIP_PATHS and not (not parts and d in SKIP_TOP)]
        for f in files:
            p = Path(root) / f
            if f == REPORT or f.endswith((".tmp", ".lock", ".part")):
                continue
            try:
                if p.stat().st_size > MAX_FILE:
                    continue
            except OSError:
                continue
            yield rel_root / f, p


def _copy(src: Path, dst: Path) -> bool:
    """src → dst（大小、修改时间一样就不拷）。拷了返回 True。"""
    try:
        s = src.stat()
        if dst.exists():
            d = dst.stat()
            if d.st_size == s.st_size and int(d.st_mtime) == int(s.st_mtime):
                return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp")
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        return True
    except OSError:
        return False


def _mark(data_dir: Path) -> None:
    try:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        p = Path(data_dir) / MARK
        if not p.exists():
            p.write_text(json.dumps({"id": uuid.uuid4().hex, "made": time.time()}), encoding="utf-8")
    except OSError:
        pass


def backup(data_dir: Path, env_path: Path | None = None, root: Path | None = None) -> int:
    """备份一次（只拷变了的）。data/ 没有记号（可能刚被清空、还没找回）时不备份，免得拿空的当最新的。返回拷了几个文件。"""
    data_dir = Path(data_dir)
    if not (data_dir / MARK).exists():
        return 0
    base = (root or backup_root()) / _key(data_dir)
    latest = base / "latest"
    n = 0
    files = 0
    for rel, p in _wanted(data_dir):
        files += 1
        n += _copy(p, latest / rel)
    if env_path is not None and Path(env_path).is_file():
        n += _copy(Path(env_path), latest / ENV_NAME / Path(env_path).name)
    try:
        latest.mkdir(parents=True, exist_ok=True)
        (base / "info.json").write_text(json.dumps({"data_dir": str(data_dir), "at": time.time(), "files": files},
                                                   ensure_ascii=False), encoding="utf-8")
        day = base / "days" / time.strftime("%Y-%m-%d")
        if not day.exists():
            shutil.copytree(latest, day)
        days = sorted(p for p in (base / "days").iterdir() if p.is_dir())
        for old in days[:-KEEP_DAYS]:
            shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass
    return n


def _source(data_dir: Path, root: Path) -> Path | None:
    """找回用哪一份：这个文件夹自己的；没有（比如重新下载到了别的文件夹）就用最近备份过的那份。"""
    own = root / _key(data_dir) / "latest"
    if own.is_dir() and any(own.iterdir()):
        return own
    best, at = None, -1.0
    try:
        for d in root.iterdir():
            info = d / "info.json"
            if (d / "latest").is_dir() and info.is_file():
                try:
                    t = float(json.loads(info.read_text(encoding="utf-8")).get("at") or 0)
                except (OSError, ValueError):
                    t = 0.0
                if t > at:
                    best, at = d / "latest", t
    except OSError:
        return None
    return best


def guard(data_dir: Path, env_path: Path | None = None, root: Path | None = None) -> dict | None:
    """打开远黛时：data/ 的记号不见了 → 从备份里把没有的文件拷回来（不覆盖已有的）。找回了东西返回说明，不然 None。"""
    data_dir = Path(data_dir)
    if (data_dir / MARK).exists():
        return None
    root = root or backup_root()
    src = _source(data_dir, root)
    restored: list[str] = []
    if src is not None:
        for p in src.rglob("*"):
            if not p.is_file() or p.name.endswith(".tmp"):
                continue
            rel = p.relative_to(src)
            if rel.parts and rel.parts[0] == ENV_NAME:
                if env_path is not None and not Path(env_path).exists() and p.name == Path(env_path).name:
                    if _copy(p, Path(env_path)):
                        restored.append(".env")
                continue
            dst = data_dir / rel
            if not dst.exists() and _copy(p, dst):
                restored.append(str(rel).replace("\\", "/"))
    _mark(data_dir)
    if not restored:
        return None
    report = {"at": time.time(), "from": str(src), "files": len(restored),
              "settings": "settings.local.yaml" in restored, "env": ".env" in restored,
              "chats": sum(1 for r in restored if r.startswith("chats/")),
              "memory": any(r.startswith(("memory/", "pi/")) for r in restored)}
    try:
        (data_dir / REPORT).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return report


def notice(data_dir: Path) -> str:
    """网页上提示一次：刚从备份找回了东西（看过就删掉记录）。"""
    p = Path(data_dir) / REPORT
    try:
        r = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    try:
        p.unlink()
    except OSError:
        pass
    got = [x for x, ok in (("设置", r.get("settings")), ("API Key", r.get("env")), ("记忆", r.get("memory"))) if ok]
    if r.get("chats"):
        got.append(f"{r['chats']} 段聊天")
    what = "、".join(got) or f"{r.get('files', 0)} 个文件"
    return (f"远黛的资料文件夹（data）刚才是空的或者被换掉了（多半是切换了 git 分支），已经从备份里找回了{what}。"
            "备份在项目文件夹外面，切分支碰不到。")


class Keeper:
    """远黛开着时每 EVERY 秒备份一次（后台线程）；关的时候再备份一次。"""

    def __init__(self, data_dir: Path, env_path: Path | None = None, root: Path | None = None):
        self.data_dir, self.env_path, self.root = Path(data_dir), env_path, root
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="yuandai-keepsafe", daemon=True)
            self._thread.start()

    def _loop(self) -> None:
        while True:
            try:
                backup(self.data_dir, self.env_path, self.root)
            except Exception:  # noqa: BLE001 — 备份不成不能影响远黛
                pass
            if self._stop.wait(EVERY):
                return

    def stop(self) -> None:
        self._stop.set()
        try:
            backup(self.data_dir, self.env_path, self.root)
        except Exception:  # noqa: BLE001
            pass


def on_start(data_dir: Path, env_path: Path | None = None, root: Path | None = None) -> Keeper:
    """真的打开远黛时（不是测试）：先看要不要找回，再开始定时备份。"""
    try:
        r = guard(data_dir, env_path, root)
        if r:
            print(f"  data 文件夹被清空或换掉了：已经从备份找回 {r['files']} 个文件（{r['from']}）", flush=True)
    except Exception:  # noqa: BLE001
        pass
    k = Keeper(data_dir, env_path, root)
    k.start()
    return k

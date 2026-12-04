"""程序版本和更新（2026-12-02）。

以前开发者合进新版的改进（#73 以后几十个），要他自己想起来去拉代码才用得上；拉没拉、他电脑上跑的是哪一版，
开发者也看不到——云端记录里看到她出错，分不清是旧版的老毛病还是新版改出来的，只能当新问题再补一遍。
- 版本：启动时记下程序的 git 版本（`running()`），每个任务开头的记录里带上（task.started 的 version，会同步到云端），
  开发者看得到他电脑上是哪一版。
- 检查（不改任何文件）：后台每 CHECK_HOURS 小时 `git fetch` 一次，看 origin/main 比他的新多少、新的是哪些改进
  （合并 PR 的那一条提交，标题写在说明里）。网连不上、要密码就安静地算了，不打扰他。
- 更新（他点了才做）：`git merge` 新版。他没改过程序、她也没自己改过（apply 过的修复是本地提交）就是快进；
  有她改过的就合并，和新版改到同一处时撤回合并、什么都不动，告诉他原因。他自己改过、和新版冲突的文件 git 会拒绝，照实说。
  合完程序文件变了，顶上的“立即重启”就会出来（server.CodeWatch），新的依赖启动时自动装（launch.py）。
- 跟哪条线：他的程序跟的是开发者的工作分支（12-02：截图里“程序现在在 arena/… 分支上（不是 main）”，以前就不动了）。
  现在 main 和他分支跟着的远端分支谁新跟谁（`_target`）：工作分支上有还没合进 main 的就跟它，main 都有了（换了新的工作分支）就跟 main。
- 只算真正新的（12-02 他说“每次都更新两次”）：开发者把工作分支合进 main 时 GitHub 多出一个“合并提交”，内容他早就有了
  （他已经跟着工作分支更新过），以前也算“1 个改进”，他点了更新又要重启一次。现在合并提交的那条分支他已经有了就不算；
  新版和他这里比文件一点没变也不算（`_fresh`）。数他本地的提交（她的修复）时不数合并提交。
- 能快进就快进，不能（他这里有合并提交、本地修复）就合并，作者记成远黛。
- Windows 上桌面版没有黑窗口，git 每次都得带 CREATE_NO_WINDOW，不然一调用就弹一个黑框（12-02：弹了几百个）。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

CHECK_HOURS = 0.5      # 隔多久 git fetch 一次（只拿版本信息，不改文件；12-02 以前 6 小时，他等不及就自己去 GitHub 拉）
MAX_NEWS = 30
REMOTE, BRANCH = "origin", "main"

_RUNNING = ""


def running() -> str:
    """这个进程启动时的程序版本（短提交号；有没提交的改动加“+改动”）。没记过就是空。"""
    return _RUNNING


def remember_running(updates: "Updates", force: bool = False) -> str:
    """启动时记一次（一个进程只记一次：测试里每开一次网页都会走到这里）。"""
    global _RUNNING
    if _RUNNING and not force:
        return _RUNNING
    try:
        _RUNNING = updates.head_label()
    except Exception:  # noqa: BLE001 — 记不下来就不带版本，不影响别的
        _RUNNING = ""
    return _RUNNING


class Updates:
    def __init__(self, project_root: Path | Callable[[], Path], git: str = "git",
                 env: Callable[[], dict] | None = None, clock: Callable[[], float] = time.time,
                 remote: str = REMOTE, branch: str = BRANCH):
        self._project = project_root
        self.git = git
        self.env = env                    # 代理（net.NET.subprocess_env）
        self.clock = clock
        self.remote, self.branch = remote, branch
        self._lock = threading.Lock()
        self.last: dict = {}              # 上次检查的结果（给界面）
        self.checked = 0.0
        self._last_at = 0.0

    @property
    def project(self) -> Path:
        return Path(self._project() if callable(self._project) else self._project)

    @property
    def upstream(self) -> str:
        return f"{self.remote}/{self.branch}"

    def _ok(self, *args) -> bool:
        try:
            self._git(*args, timeout=20)
            return True
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return False

    def _own(self, branch: str) -> str:
        """他这个分支跟着的远端分支（12-02：他的程序跟的是开发者的工作分支，不是 main）。没有就空。"""
        try:
            up = self._git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", timeout=20).strip()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            up = ""
        if not up and branch != "HEAD" and self._ok("rev-parse", "-q", "--verify", f"refs/remotes/{self.remote}/{branch}"):
            up = f"{self.remote}/{branch}"
        return up

    def _target(self, own: str) -> str:
        """跟哪条线更新：main 和他分支跟着的那条，谁新跟谁。他分支的东西 main 里都有了（开发者合进去了、
        以后换了新的工作分支）就跟 main；他分支上有 main 还没有的（还没合的改进）就跟他的分支。"""
        if not own or own == self.upstream:
            return self.upstream
        if not self._ok("rev-parse", "-q", "--verify", self.upstream):
            return own
        return self.upstream if self._ok("merge-base", "--is-ancestor", own, self.upstream) else own

    def _git(self, *args, check: bool = True, timeout: float = 60) -> str:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", **((self.env() if self.env else {}) or {})}
        r = subprocess.run([self.git, "-c", "core.quotepath=false", *args], cwd=str(self.project), env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if check and r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip()[:500] or f"git {args[0]} 失败")
        return r.stdout

    def unavailable(self) -> str:
        if shutil.which(self.git) is None:
            return "这台电脑上没有 git，没法自动更新（装 Git for Windows 以后就可以）"
        try:
            inside = self._git("rev-parse", "--is-inside-work-tree", timeout=20).strip()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            inside = ""
        if inside != "true":
            return "程序文件夹不是用 git 拿下来的，没法自动更新"
        return ""

    def head_label(self) -> str:
        sha = self._git("rev-parse", "--short=7", "HEAD", timeout=20).strip()
        dirty = self._git("status", "--porcelain", "--untracked-files=no", timeout=20).strip()
        return sha + ("+改动" if dirty else "")

    @staticmethod
    def _title(subject: str, body: str) -> str:
        """合并 PR 的提交：“Merge pull request #136 from …”，PR 标题在说明的第一行。"""
        if subject.startswith("Merge pull request #"):
            num = subject.split()[3]
            first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
            return f"{num} {first}".strip()
        return subject

    def _log(self, rng: str, skip: set | None = None) -> list[dict]:
        out = self._git("log", "--first-parent", f"-n{MAX_NEWS + len(skip or ())}", "--format=%H%x1f%ct%x1f%s%x1f%b%x1e", rng)
        news = []
        for rec in out.split("\x1e"):
            parts = rec.strip("\n").split("\x1f")
            if len(parts) >= 4 and parts[0].strip() and parts[0].strip() not in (skip or ()):
                news.append({"sha": parts[0].strip()[:7], "t": int(parts[1] or 0), "title": self._title(parts[2], parts[3])})
        return news[:MAX_NEWS]

    def _fresh(self, target: str) -> tuple[int, set]:
        """新版里真正新的有几条（第一父链上的提交），和已经有了的那些（skip）。
        合并提交的另一条分支他这里已经有了（他先跟着工作分支更新过，开发者后来才合进 main）→ 不算；
        新版和共同祖先比文件一点没变 → 一条都不算。"""
        try:
            base = self._git("merge-base", "HEAD", target, timeout=20).strip()
            if base and not self._git("diff", "--name-only", base, target, timeout=30).strip():
                return 0, set()
        except (RuntimeError, OSError, subprocess.SubprocessError):
            pass
        rows = self._git("rev-list", "--first-parent", "--parents", f"HEAD..{target}", timeout=20).split("\n")
        rows = [r.split() for r in rows if r.strip()]
        skip = set()
        for r in rows[:MAX_NEWS * 2]:
            if len(r) >= 3 and self._ok("merge-base", "--is-ancestor", r[2], "HEAD"):
                skip.add(r[0])
        return len(rows) - len(skip), skip

    def status(self, fetch: bool = False, max_age: float = 0) -> dict:
        """现在是哪一版、新版多了什么。fetch=False 只看本机已经拿到的；max_age 秒内看过就直接用上次的（网页轮询用）。"""
        if not fetch and max_age and self.last and self.clock() - self._last_at < max_age:
            return self.last
        why = self.unavailable()
        if why:
            return {"ok": False, "why": why}
        with self._lock:
            error = ""
            try:
                branch = self._git("rev-parse", "--abbrev-ref", "HEAD", timeout=20).strip()
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                return {"ok": False, "why": f"看不出版本：{str(e)[:200]}"}
            own = self._own(branch)
            if fetch:
                try:
                    self._git("fetch", "--quiet", self.remote, self.branch, timeout=90)
                except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                    error = f"连不上更新的地方（{str(e)[:200]}）"
                if not error and own.startswith(f"{self.remote}/") and own != self.upstream:
                    try:        # 他跟着的工作分支：开发者那边删了也没关系，跟 main 就是
                        self._git("fetch", "--quiet", self.remote, own[len(self.remote) + 1:], timeout=90)
                    except (RuntimeError, OSError, subprocess.SubprocessError):
                        pass
                self.checked = self.clock()
            target = self._target(own)
            try:
                behind, skip = self._fresh(target)
                ahead = self._git("log", "--no-merges", "--format=%an", f"{target}..HEAD", timeout=20).split("\n")
            except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
                return {"ok": False, "why": f"看不出版本：{str(e)[:200]}"}
            ahead = [a for a in ahead if a.strip()]
            out = {"ok": True, "version": self.head_label(), "running": running(), "branch": branch, "target": target,
                   "behind": behind, "news": self._log(f"HEAD..{target}", skip) if behind else [],
                   "hers": sum(1 for a in ahead if a.strip() == "远黛"), "others": sum(1 for a in ahead if a.strip() != "远黛"),
                   "checked": round(self.checked, 1), "error": error}
            self.last, self._last_at = out, self.clock()
            return out

    def check_due(self) -> bool:
        return self.clock() - self.checked >= CHECK_HOURS * 3600

    def apply(self) -> dict:
        """他点了“更新”：拿新版、合进来。不成就什么都不动，说明原因。"""
        s = self.status(fetch=True)
        if not s.get("ok"):
            raise ValueError(s.get("why") or "没法更新")
        if s["error"]:
            raise ValueError(s["error"])
        if s["branch"] == "HEAD":
            raise ValueError("程序现在没在任何分支上（git 的“分离 HEAD”），自动更新会乱，先不动")
        target = s["target"]
        if not s["behind"]:
            return {"ok": True, "updated": 0, "version": s["version"], "message": "已经是最新的了"}
        before = self._git("rev-parse", "HEAD", timeout=20).strip()
        with self._lock:
            if self._ok("merge-base", "--is-ancestor", "HEAD", target):
                r = subprocess.run([self.git, "merge", "--ff-only", "--quiet", target], cwd=str(self.project),
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:      # 她 apply 过自己的修复（本地提交）：合并，作者记成远黛这台电脑
                r = subprocess.run([self.git, "-c", "user.name=远黛", "-c", "user.email=yuandai@localhost", "merge",
                                    "--no-edit", "--quiet", target], cwd=str(self.project),
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0:
                text = (r.stderr or r.stdout or "").strip()
                if self._ok("rev-parse", "-q", "--verify", "MERGE_HEAD"):
                    subprocess.run([self.git, "merge", "--abort"], cwd=str(self.project), capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    raise ValueError("她自己改过的地方和新版改到了同一处，合不上，已经撤回、什么都没动。"
                                     "可以在“她自己修程序”里撤回她那处改动再更新。")
                if "overwritten" in text or "would be overwritten" in text:
                    raise ValueError("程序文件夹里有些文件被改过（不是她提交的修改），和新版改到同一个文件，git 不肯覆盖，"
                                     f"什么都没动。{text[:300]}")
                raise ValueError(f"更新没成，什么都没动：{text[:300]}")
        after = self._git("rev-parse", "HEAD", timeout=20).strip()
        out = self.status()
        return {"ok": True, "updated": s["behind"], "from": before[:7], "to": after[:7], "news": s["news"],
                "version": out.get("version", after[:7]), "restart": True,
                "message": f"更新好了（{s['behind']} 个改进），重启以后生效"}


# ---------------------------------------------------------------- 装好的程序：从发布仓库更新（2026-12-08）
# 他说用同步 GitHub 仓库的方式跑程序“很奇怪”。装成正式的程序（安装包，见 packaging/）以后没有 git：
# 新版是公开的发布仓库里的一个 Release（只放安装包），这里看有没有比自己新的、下载下来（官方 + 国内加速镜像，核对 sha256），
# 交给启动器：远黛退出后启动器悄悄运行安装包（覆盖程序文件夹，她的东西在 %LOCALAPPDATA%\YuanDai\data 不受影响），装完自己再打开。
PENDING = "pending.json"           # 数据目录/updates/pending.json：下载好、等启动器装的安装包


LEGACY_FROM = 1000       # 第一个数 ≥ 1000 的是老的日期版本号（v2026.1204.2309）


def version_key(v: str) -> tuple:
    """比较版本新旧用。认不出的当最旧。

    12-05 他说日期做版本号“不够高级”，改成 主版本.次版本.修订号（0.9.0、0.9.1、0.10.0、1.0.0，规则见 packaging/version.py）。
    老的日期版本号一律排在新版本号前面：(0, 2026, 1204, 2309) < (1, 0, 9, 0)。
    注意装着老版本的电脑用的是老的比法（所有数字直接比，0.9.0 比 2026… 小），看不到新版本号——
    所以先用日期号发一版带这个比法的（过渡版），他装上以后才开始发 0.9.0（packaging/VERSION 出现时开始）。"""
    import re
    nums = [int(n) for n in re.findall(r"\d+", str(v or ""))]
    if not nums:
        return (0,)
    if nums[0] >= LEGACY_FROM:
        return (0, *nums)
    return (1, *nums[:3], *([0] * (3 - len(nums[:3]))))


class ReleaseUpdates:
    """和 Updates 一样的用法（status / check_due / apply / unavailable / head_label），给装好的程序用。"""

    API = "https://api.github.com/repos/{repo}/releases/latest"

    def __init__(self, info: dict, data_dir: Path | Callable[[], Path], clock: Callable[[], float] = time.time,
                 transport=None):
        self.info = dict(info or {})
        self.repo = str(self.info.get("repo") or "")
        self._data = data_dir
        self.clock = clock
        self.transport = transport        # 测试用的假网络
        self.checked = 0.0
        self.last: dict | None = None
        self._last_at = 0.0
        self._latest: dict = {}
        self._lock = threading.Lock()

    def data_dir(self) -> Path:
        return Path(self._data() if callable(self._data) else self._data)

    def unavailable(self) -> str:
        return "" if self.repo else "这个安装包没写从哪里更新"

    def head_label(self) -> str:
        return str(self.info.get("version") or self.info.get("tag") or "")

    def _get(self, url: str, headers: dict, follow: bool = True):
        import httpx
        from .net import NET, UA
        headers = {"User-Agent": UA, **headers}
        if self.transport is not None:
            with httpx.Client(transport=self.transport, timeout=20, follow_redirects=follow) as c:
                return c.get(url, headers=headers)
        return NET.get(url, headers=headers, timeout=20, follow_redirects=follow)

    def _fetch(self) -> dict:
        r = self._get(self.API.format(repo=self.repo), {"Accept": "application/vnd.github+json"})
        if r.status_code == 404:
            return {}
        if r.status_code in (403, 429):
            # GitHub 的接口不登录一小时只许查 60 次，按出口 IP 算——走 Clash 的话一个节点上很多人共用，
            # 早就被别人用完了，回 403（12-03 他那边“连不上更新的地方（网站返回 403）”）。网页那边没这个限制：改从网页看
            return self._fetch_web()
        r.raise_for_status()
        return r.json()

    WEB = "https://github.com/{repo}/releases/latest"
    ASSETS = "https://github.com/{repo}/releases/expanded_assets/{tag}"

    def _fetch_web(self) -> dict:
        """不走接口：releases/latest 会跳到 releases/tag/<版本>；那个版本的文件列表（expanded_assets）里有安装包和它的
        sha256。拿不到 sha256 时 digest 留空（apply 就只从 GitHub 官方下载，不用加速镜像）。"""
        import re
        from urllib.parse import unquote
        r = self._get(self.WEB.format(repo=self.repo), {}, follow=False)
        where = r.headers.get("location", "") if r.is_redirect else ""
        m = re.search(r"/releases/tag/([^/?#]+)$", where)
        if not m:
            if r.is_redirect or r.status_code == 404:
                return {}                                   # 还没发过版本（跳到 releases 列表）
            r.raise_for_status()
            raise ValueError("GitHub 网页没说最新版本是哪个")
        tag = unquote(m.group(1))
        asset = {"name": f"YuanDai-Setup-{tag.lstrip('vV')}.exe", "size": 0, "digest": "",
                 "browser_download_url": ""}
        try:
            page = self._get(self.ASSETS.format(repo=self.repo, tag=tag), {})
            html = page.text if page.status_code == 200 else ""
        except Exception:  # noqa: BLE001 — 文件列表拿不到：按命名规则猜安装包，只是不能核对
            html = ""
        links = list(re.finditer(r'href="(/[^"]+/releases/download/[^"]+/([^"/]+\.exe))"', html))
        if links:
            hit = links[0]
            end = links[1].start() if len(links) > 1 else len(html)
            sha = re.search(r"sha256:([0-9a-f]{64})", html[hit.end():end])
            asset.update(name=unquote(hit.group(2)), browser_download_url="https://github.com" + hit.group(1),
                         digest=f"sha256:{sha.group(1)}" if sha else "")
        else:
            asset["browser_download_url"] = (f"https://github.com/{self.repo}/releases/download/{tag}/"
                                             f"{asset['name']}")
        return {"tag_name": tag, "body": "", "assets": [asset], "via": "web"}

    @staticmethod
    def _news(body: str) -> list[dict]:
        out = []
        for ln in str(body or "").splitlines():
            ln = ln.strip()
            if ln.startswith(("- ", "* ")):
                out.append({"sha": "", "t": 0, "title": ln[2:].strip()})
        return out[:MAX_NEWS]

    def _asset(self, rel: dict) -> dict | None:
        for a in rel.get("assets") or []:
            if str(a.get("name", "")).lower().endswith(".exe"):
                return a
        return None

    def status(self, fetch: bool = False, max_age: float = 0) -> dict:
        if not fetch and max_age and self.last and self.clock() - self._last_at < max_age:
            return self.last
        why = self.unavailable()
        if why:
            return {"ok": False, "why": why}
        error = ""
        if fetch:
            try:
                self._latest = self._fetch()
            except Exception as e:  # noqa: BLE001 — 连不上就安静地算了
                from .net import explain
                error = f"连不上更新的地方（{explain(e)}）"
            self.checked = self.clock()
        rel = self._latest
        mine = self.head_label()
        newer = bool(rel) and version_key(rel.get("tag_name", "")) > version_key(mine) and self._asset(rel) is not None
        build = str(self.info.get("build") or "")
        out = {"ok": True, "mode": "release", "version": mine, "running": running() or mine, "branch": "",
               "build": build if build and build != mine else "",
               "target": rel.get("tag_name", "") if rel else "", "behind": 1 if newer else 0,
               "news": self._news(rel.get("body", "")) if newer else [], "hers": 0, "others": 0,
               "checked": round(self.checked, 1), "error": error}
        self.last, self._last_at = out, self.clock()
        return out

    def check_due(self) -> bool:
        return self.clock() - self.checked >= CHECK_HOURS * 3600

    def apply(self) -> dict:
        """他点了“更新”：下载新版的安装包，记下来，重启时启动器装上。"""
        import json
        from .net import DownloadError, download, github_sources, sources_for
        s = self.status(fetch=True)
        if not s.get("ok"):
            raise ValueError(s.get("why") or "没法更新")
        if s["error"]:
            raise ValueError(s["error"])
        if not s["behind"]:
            return {"ok": True, "updated": 0, "version": s["version"], "message": "已经是最新的了"}
        rel = self._latest
        asset = self._asset(rel) or {}
        name = str(asset.get("name") or "YuanDai-Setup.exe")
        digest = str(asset.get("digest") or "")
        sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
        folder = self.data_dir() / "updates"
        target = folder / name
        with self._lock:
            try:
                url = asset["browser_download_url"]
                # 没有 sha256 可核对（接口用完了、网页也没给）：只从 GitHub 官方下，第三方加速镜像给的东西没法验
                where = github_sources(url) if sha else sources_for("GitHub", url)
                download(where, target, size=int(asset.get("size") or 0), sha256=sha, transport=self.transport,
                         name="新版安装包")
                if not sha:
                    with open(target, "rb") as f:
                        head = f.read(2)
                    if head != b"MZ":             # 先关上再删：Windows 上开着的文件删不掉（WinError 32）
                        target.unlink()
                        raise DownloadError("下下来的不是安装程序")
            except (DownloadError, KeyError, OSError) as e:
                raise ValueError(f"新版下载没成，什么都没动：{e}") from e
            (folder / PENDING).write_text(json.dumps({"installer": str(target), "version": rel.get("tag_name", ""),
                                                      "at": self.clock()}, ensure_ascii=False), encoding="utf-8")
            for old in folder.glob("*.exe"):          # 以前下的旧安装包
                if old != target:
                    try:
                        old.unlink()
                    except OSError:
                        pass
        return {"ok": True, "updated": 1, "from": s["version"], "to": rel.get("tag_name", ""), "news": s["news"],
                "version": s["version"], "restart": True,
                "message": "新版下载好了。重启时装上：远黛会自己关掉，大约半分钟后自己再打开"}


__all__ = ["Updates", "ReleaseUpdates", "running", "remember_running", "CHECK_HOURS", "PENDING", "version_key", "LEGACY_FROM"]

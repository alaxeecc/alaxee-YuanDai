"""她自己运行本机模型（本机大脑）：不用另开 LocModel / LM Studio，远黛自己启动 llama.cpp 的 llama-server（2026-11-28）。

他说：“调用 API 不太方便控制，如果她自己可以调用模型就方便得多了。”自己运行的好处：
- 每句话想不想（思考开关）由她按情况定（models.thinking：聊天不想、做事想），不用去别的软件里点；
- 参数她自己定：上下文、几路同时（聊天和后台的事各占一路，后台不会挤掉聊天读过的内容）、批次大小、KV 缓存压缩；
- 开 UE5 时她自己把模型停掉、把显存让出来，UE 关了再自己开起来（别的软件做不到这一步）；
- 跟着远黛一起开、一起关，不用记着先开另一个软件。

引擎：llama.cpp 官方构建（GitHub ggml-org/llama.cpp 的 Release）。Windows 默认下 Vulkan 版（AMD / NVIDIA / Intel 都能用）。
也可以指向已经有的 llama-server（比如 LocModel 装好的那个），不用再下。模型文件：任何 GGUF（LocModel / LM Studio 下好的都能直接用）。
新版 llama.cpp 默认按显存自动分配（放不下的专家层放内存），所以不用自己算 -ngl。老版本不认识的参数：自动退回最少的参数再试一次。

设置存在 settings.local.yaml 的 brain 下（BrainConf）。状态：off（没开）/ starting / ready / yielded（给 UE 让出显卡）/ failed。
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

import httpx

PORT = 8091
ALIAS = "yuandai-brain"
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
START_TIMEOUT = 600        # 大模型第一次加载可能要几分钟（从硬盘读 20GB）
RESTART_LIMIT = 3          # 意外退出后 10 分钟内最多自己重开几次
MIN_GGUF = 300 * 1024 ** 2  # 小于这个的 GGUF 多半不是对话模型（mmproj、草稿模型……）
OFF, STARTING, READY, YIELDED, FAILED = "off", "starting", "ready", "yielded", "failed"
STATUS_TEXT = {OFF: "没开", STARTING: "正在启动（第一次加载大模型要一两分钟）", READY: "在运行",
               YIELDED: "UE 开着，先把显卡让给它了", FAILED: "没启动起来"}


@dataclass
class BrainConf:
    enabled: bool = False
    gguf: str = ""                 # 模型文件
    engine: str = ""               # llama-server 的路径（或所在文件夹）；空 = 用远黛自己下载的
    ctx: int = 32768               # 上下文（所有并行路共用）
    parallel: int = 2              # 几路同时：聊天一路、后台的事一路（各自记着读过的内容）
    batch: int = 2048              # 一次读多少（越大读长提示越快，专家层放在内存里时尤其明显）
    kv_q8: bool = True             # KV 缓存压缩成 8 位：省一半显存，几乎不影响效果
    yield_to_heavy: bool = True    # UE 这类吃显卡的程序开着时停掉，让出显存
    port: int = PORT
    extra: str = ""                # 额外参数（高手用），原样加在后面

    @classmethod
    def load(cls, raw) -> "BrainConf":
        raw = raw if isinstance(raw, dict) else {}
        c = cls()
        for k, v in raw.items():
            if not hasattr(c, k):
                continue
            default = getattr(c, k)
            try:
                if isinstance(default, bool):
                    v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "on", "yes")
                else:
                    v = type(default)(v)
            except (TypeError, ValueError):
                continue
            setattr(c, k, v)
        c.ctx = max(4096, min(c.ctx, 262144))
        c.parallel = max(1, min(c.parallel, 4))
        c.batch = max(256, min(c.batch, 8192))
        c.port = max(1024, min(c.port, 65535))
        return c

    def dump(self) -> dict:
        return asdict(self)


def exe_name() -> str:
    return "llama-server.exe" if sys.platform.startswith("win") else "llama-server"


def asset_patterns() -> list[str]:
    """这台电脑该下哪个构建（按顺序试）。"""
    if sys.platform.startswith("win"):
        return ["bin-win-vulkan-x64.zip", "bin-win-cpu-x64.zip"]
    if sys.platform == "darwin":
        return ["bin-macos-arm64.zip", "bin-macos-arm64.tar.gz"]
    return ["bin-ubuntu-vulkan-x64.zip", "bin-ubuntu-vulkan-x64.tar.gz", "bin-ubuntu-x64.zip", "bin-ubuntu-x64.tar.gz"]


def find_server(where: Path, depth: int = 4) -> Path | None:
    """在文件夹里找 llama-server（可执行文件本身也行）。"""
    where = Path(where).expanduser()
    if where.is_file():
        return where if where.name.lower().startswith("llama-server") else None
    if not where.is_dir():
        return None
    name = exe_name().lower()
    stack = [(where, 0)]
    while stack:
        d, n = stack.pop()
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for e in entries:
            if e.is_file() and e.name.lower() == name:
                return e
        if n < depth:
            stack += [(e, n + 1) for e in entries if e.is_dir()]
    return None


def scan_ggufs(roots: list[Path], deadline: float = 8.0, depth: int = 6) -> list[dict]:
    """找电脑上的 GGUF 模型文件（LocModel / LM Studio / 下载文件夹……）。限时，找到多少算多少。"""
    stop = time.monotonic() + deadline
    seen, out = set(), []
    skip = {"windows", "program files", "program files (x86)", "$recycle.bin", "node_modules", ".git", "appdata\\local\\temp"}
    for root in roots:
        stack = [(Path(root).expanduser(), 0)]
        while stack and time.monotonic() < stop:
            d, n = stack.pop()
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            for e in entries:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if n < depth and e.name.lower() not in skip and not e.name.startswith("."):
                            stack.append((Path(e.path), n + 1))
                        elif n < depth and e.name in (".lmstudio", ".cache"):
                            stack.append((Path(e.path), n + 1))
                    elif e.name.lower().endswith(".gguf"):
                        size = e.stat().st_size
                        low = e.name.lower()
                        if size < MIN_GGUF or "mmproj" in low or "-mtp-" in low or "draft" in low:
                            continue
                        if "-of-" in low and "-00001-of-" not in low:      # 分卷：只列第一卷
                            continue
                        real = os.path.realpath(e.path)
                        if real not in seen:
                            seen.add(real)
                            out.append({"path": e.path, "name": e.name, "gb": round(size / 1024 ** 3, 1)})
                except OSError:
                    continue
    return sorted(out, key=lambda x: x["name"].lower())


def default_roots() -> list[Path]:
    home = Path.home()
    roots = [home / "Downloads", home / ".lmstudio", home / ".cache" / "lm-studio", home / "LocModel", home / "Documents", home]
    if sys.platform.startswith("win"):
        for var in ("LOCALAPPDATA", "APPDATA", "ProgramData"):
            v = os.environ.get(var)
            if v:
                roots += [Path(v) / "LocModel", Path(v) / "locmodel"]
        for letter in "CDEFG":
            p = Path(f"{letter}:\\")
            if p.exists():
                roots.append(p)
    return [r for r in dict.fromkeys(roots) if r.exists()]


class LocalBrain:
    def __init__(self, data_dir: Path, conf: Callable[[], BrainConf], heavy=None,
                 transport: httpx.BaseTransport | None = None, popen=subprocess.Popen):
        self.root = Path(data_dir) / "brain"
        self.conf = conf
        self.heavy = heavy                       # usage.HeavyApps：UE 开着没有
        self.transport = transport
        self.popen = popen
        self.proc = None
        self.status = OFF
        self.error = ""
        self.started_at = 0.0
        self.engine_job: dict = {"running": False, "error": "", "done": "", "progress": ""}
        self._restarts: list[float] = []
        self._lock = threading.RLock()
        self._minimal = False                    # 引擎太老、不认识新参数：用最少的参数
        self._args_used: list[str] = []
        self._log = None

    # ---------- 地址 ----------
    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.conf().port}/v1"

    @property
    def log_path(self) -> Path:
        return self.root / "brain.log"

    def log_tail(self, n: int = 30) -> str:
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(lines[-n:])

    # ---------- 引擎 ----------
    def engine_path(self) -> Path | None:
        c = self.conf()
        if c.engine:
            found = find_server(Path(c.engine))
            if found:
                return found
        return find_server(self.root / "engine")

    def download_engine(self, wait: bool = False) -> dict:
        """从 GitHub 下载 llama.cpp 官方构建（Windows：Vulkan 版）到 data/brain/engine。在后台线程里做。"""
        with self._lock:
            if self.engine_job.get("running"):
                return self.engine_job
            self.engine_job = {"running": True, "error": "", "done": "", "progress": "正在查最新版本…"}

        def run() -> None:
            job = self.engine_job
            try:
                with httpx.Client(transport=self.transport, timeout=httpx.Timeout(60, connect=20),
                                  follow_redirects=True, headers={"User-Agent": "yuandai"}) as http:
                    rel = http.get(RELEASES).json()
                    assets = rel.get("assets") or []
                    pick = None
                    for pat in asset_patterns():
                        pick = next((a for a in assets if str(a.get("name", "")).endswith(pat)), None)
                        if pick:
                            break
                    if pick is None:
                        raise RuntimeError("最新版里没有适合这台电脑的构建")
                    job["progress"] = f"正在下载 {pick['name']}（约 {int(pick.get('size', 0)) // 1024 ** 2} MB）…"
                    buf = io.BytesIO()
                    with http.stream("GET", pick["browser_download_url"]) as r:
                        r.raise_for_status()
                        total = int(r.headers.get("content-length") or pick.get("size") or 0)
                        for chunk in r.iter_bytes(1 << 20):
                            buf.write(chunk)
                            if total:
                                job["progress"] = f"正在下载 {pick['name']}：{buf.tell() * 100 // total}%"
                dest = self.root / "engine" / str(rel.get("tag_name") or "latest")
                if dest.exists():
                    shutil.rmtree(dest, ignore_errors=True)
                dest.mkdir(parents=True, exist_ok=True)
                buf.seek(0)
                if pick["name"].endswith(".zip"):
                    with zipfile.ZipFile(buf) as z:
                        z.extractall(dest)
                else:
                    import tarfile
                    with tarfile.open(fileobj=buf, mode="r:gz") as t:
                        t.extractall(dest)
                server = find_server(dest)
                if server is None:
                    raise RuntimeError("下载的包里没找到 llama-server")
                if not sys.platform.startswith("win"):
                    server.chmod(0o755)
                job["done"] = str(server)
                job["progress"] = f"装好了：{rel.get('tag_name', '')}"
                self._minimal = False
            except Exception as e:  # noqa: BLE001
                job["error"] = f"下载引擎没成功：{type(e).__name__}: {e}"[:400]
            finally:
                job["running"] = False
        if wait:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="brain-engine").start()
        return self.engine_job

    # ---------- 启动 / 停止 ----------
    def command(self, minimal: bool = False) -> list[str]:
        c = self.conf()
        server = self.engine_path()
        cmd = [str(server), "-m", c.gguf, "--host", "127.0.0.1", "--port", str(c.port), "--alias", ALIAS,
               "-c", str(c.ctx), "--jinja"]
        if not minimal:
            cmd += ["--parallel", str(c.parallel), "--kv-unified", "-fa", "on", "-b", str(c.batch), "-ub", str(c.batch),
                    "--cache-reuse", "256"]
            if c.kv_q8:
                cmd += ["-ctk", "q8_0", "-ctv", "q8_0"]
        if c.extra.strip():
            import shlex
            cmd += shlex.split(c.extra, posix=not sys.platform.startswith("win"))
        return cmd

    def problem(self) -> str:
        """现在为什么开不了（空 = 可以开）。"""
        c = self.conf()
        if not c.gguf:
            return "还没选模型文件（GGUF）"
        if not Path(c.gguf).expanduser().is_file():
            return f"找不到模型文件：{c.gguf}"
        if self.engine_path() is None:
            return "还没有 llama.cpp 引擎：点“下载引擎”，或者填 LocModel 等已经装好的 llama-server 位置"
        return ""

    def start(self, wait: bool = False) -> str:
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                return ""
            why = self.problem()
            if why:
                self.status, self.error = FAILED, why
                return why
            self.root.mkdir(parents=True, exist_ok=True)
            cmd = self.command(self._minimal)
            self._args_used = cmd
            self._close_log()
            log = self._log = open(self.log_path, "w", encoding="utf-8", errors="replace")  # noqa: SIM115 — 进程活着时一直写
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                # 引擎放在自己的文件夹里运行（Windows 上它旁边的 dll 才找得到）
                self.proc = self.popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       creationflags=flags, cwd=str(Path(cmd[0]).parent))
            except OSError as e:
                self._close_log()
                self.status, self.error = FAILED, f"引擎启动不了：{e}"
                return self.error
            self.status, self.error, self.started_at = STARTING, "", time.time()
        if wait:
            self._wait_ready()
        else:
            threading.Thread(target=self._wait_ready, daemon=True, name="brain-start").start()
        return ""

    def _wait_ready(self) -> None:
        proc = self.proc
        deadline = time.time() + START_TIMEOUT
        base = self.url[:-3]
        while time.time() < deadline:
            if proc is None or proc is not self.proc:
                return
            if proc.poll() is not None:
                tail = self.log_tail(40)
                old_engine = any(w in tail for w in ("unknown argument", "invalid argument", "error: unrecognized",
                                                     "unknown option"))
                if old_engine and not self._minimal:     # 引擎太老：换最少的参数再试一次
                    self._minimal = True
                    self.proc = None
                    self.start()
                    return
                self.status = FAILED
                self.error = "引擎退出了：" + (tail.splitlines()[-1] if tail else f"退出码 {proc.returncode}")
                return
            try:
                with httpx.Client(transport=self.transport, timeout=2, trust_env=False) as http:
                    r = http.get(base + "/health")
                if r.status_code == 200:
                    self.status = READY
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1.0)
        self.status, self.error = FAILED, f"{START_TIMEOUT // 60} 分钟还没加载好（模型太大，或者放到了硬盘上）"

    def _close_log(self) -> None:
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def restart(self) -> str:
        """他点了“重新启动”（或改了设置）：停掉，忘掉之前的失败次数，再开。"""
        self.stop()
        self._restarts.clear()
        self._minimal = False
        if not self.conf().enabled:
            return ""
        return self.start()

    def stop(self, status: str = OFF) -> None:
        with self._lock:
            proc, self.proc = self.proc, None
            self.status = status
        if proc is None or proc.poll() is not None:
            self._close_log()
            return
        try:
            proc.terminate()
            proc.wait(timeout=15)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        self._close_log()

    # ---------- 看着它（server 的 mind 线程隔几秒调一次） ----------
    def tick(self) -> str:
        """开着设置就保持运行；UE 开着时让出显卡；意外退出就重开（10 分钟内最多 RESTART_LIMIT 次）。返回现在的状态。"""
        c = self.conf()
        if not c.enabled:
            if self.proc is not None:
                self.stop()
            self.status, self.error = OFF, ""
            return self.status
        heavy = self.heavy.running() if (self.heavy is not None and c.yield_to_heavy) else ""
        if heavy:
            if self.status != YIELDED:
                self.stop(YIELDED)
                self.error = f"{heavy} 开着"
            return self.status
        if self.status == YIELDED:
            self.status = OFF
        alive = self.proc is not None and self.proc.poll() is None
        if alive or (self.status == STARTING and self.proc is not None):
            return self.status
        if self.status == FAILED and self.problem():
            return self.status
        now = time.time()
        self._restarts = [t for t in self._restarts if now - t < 600]
        if self.status in (READY, FAILED) and self.started_at:
            if len(self._restarts) >= RESTART_LIMIT:
                if self.status != FAILED:
                    self.status, self.error = FAILED, "反复退出，先不重开了（看下面的日志）"
                return self.status
            self._restarts.append(now)
        self.start()
        return self.status

    def info(self) -> dict:
        c = self.conf()
        engine = self.engine_path()
        return {"conf": c.dump(), "status": self.status, "status_text": STATUS_TEXT.get(self.status, self.status),
                "error": self.error, "url": self.url, "model": ALIAS, "engine": str(engine) if engine else "",
                "problem": self.problem(), "engine_job": dict(self.engine_job), "log": self.log_tail(20),
                "minimal": self._minimal, "args": self._args_used}


__all__ = ["LocalBrain", "BrainConf", "ALIAS", "PORT", "scan_ggufs", "default_roots", "find_server"]

"""在网页上安装语音组件（不依赖启动器的版本），进度逐行推给网页。

为什么不只靠启动器：网页上点“重启”时，黑色窗口里的启动器并不会重新加载——如果它是更新之前打开的，
就还是旧版本，不认识语音组件，点多少次“重新安装”都装不上。

安全做法：先让 pip 演练一遍（--dry-run），看要装哪些包。如果要升级远黛正在使用的包（Windows 上
正在使用的文件替换不了，硬装会装坏），就不装，请用户关掉黑色窗口重新双击启动，由启动器在启动前装好。
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .voice import VOICE_REQUIREMENTS, installed

# 和 launch.py 一样：官方源连不上时自动换国内镜像
PACKAGE_INDEXES = [
    ("官方源 PyPI", None),
    ("清华镜像", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("阿里云镜像", "https://mirrors.aliyun.com/pypi/simple/"),
]
PIP_COMMON = ["--disable-pip-version-check", "--prefer-binary", "--timeout", "20", "--retries", "2"]
LOCK = threading.Lock()


def canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def loaded_distributions() -> set[str]:
    """远黛这个进程已经加载了的包（这些包不能在运行中升级）。"""
    tops = {m.split(".", 1)[0] for m in list(sys.modules)}
    try:
        mapping = importlib.metadata.packages_distributions()
    except Exception:  # noqa: BLE001
        return set()
    return {canon(d) for t in tops for d in mapping.get(t, [])}


def installed_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _env() -> dict[str, str]:
    from .net import NET
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    p = NET.proxy()          # 找到了代理（Clash 等）就让 pip 也走它；国内镜像本来就直连得上
    if p and not any(env.get(k) for k in ("HTTPS_PROXY", "https_proxy")):
        env.update(HTTPS_PROXY=p, HTTP_PROXY=p, NO_PROXY="localhost,127.0.0.1,tsinghua.edu.cn,aliyun.com")
    return env


def _indexes() -> list[tuple[str, str | None]]:
    """官方源连不上（国内又没代理）就先用镜像，不在官方源上白等一分钟。"""
    from .net import NET
    if NET.mode == "off" or NET.proxy() or NET.reachable("https://pypi.org/simple/"):
        return list(PACKAGE_INDEXES)
    return [x for x in PACKAGE_INDEXES if x[1]] + [x for x in PACKAGE_INDEXES if not x[1]]


def target_args(target: Path | None) -> list[str]:
    """装到单独的文件夹（装好的程序，见 paths.extras_dir）：--target，同名的包钉成自带的版本（numpy 等，免得两份对不上）。"""
    if target is None:
        return []
    pins = []
    for name in ("numpy",):
        v = installed_version(name)
        if v:
            pins.append(f"{name}=={v}")
    out = ["--target", str(target), "--upgrade"]
    if pins:
        c = Path(tempfile.gettempdir()) / "yuandai-pins.txt"
        try:
            c.write_text("\n".join(pins) + "\n", encoding="utf-8")
            out += ["-c", str(c)]
        except OSError:
            pass
    return out


def dry_run(requirements: Path, index_url: str | None, runner=subprocess.run,
            target: Path | None = None) -> tuple[bool, list[dict], str]:
    """演练安装：返回（成功？，要装的包 [{name, version, current}]，出错信息）。"""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        cmd = [sys.executable, "-m", "pip", "install", *PIP_COMMON, "--dry-run", "--quiet",
               "--report", str(report), "-r", str(requirements), *target_args(target)] + (
                   ["--index-url", index_url] if index_url else [])
        p = runner(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env())
        if p.returncode != 0 or not report.exists():
            return False, [], (p.stderr or p.stdout or "")[-800:]
        data = json.loads(report.read_text(encoding="utf-8"))
    items = []
    for it in data.get("install") or []:
        meta = it.get("metadata") or {}
        name = meta.get("name") or ""
        items.append({"name": name, "version": meta.get("version") or "", "current": installed_version(name)})
    return True, items, ""


def conflicts(items: list[dict], loaded: set[str]) -> list[dict]:
    """要升级（或换版本）的、并且远黛正在用的包。"""
    return [i for i in items if i["current"] and canon(i["name"]) in loaded]


def mark_launcher_done(requirements: Path = VOICE_REQUIREMENTS, marker: str = ".yuandai-voice.sha256") -> None:
    """告诉启动器组件已经装好（下次启动就不再检查）。只在独立环境（.venv）里写。"""
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):
        return
    try:
        digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
        (Path(sys.prefix) / marker).write_text(digest, encoding="utf-8")
    except OSError:
        pass


def install(log: Callable[[str], None], requirements: Path = VOICE_REQUIREMENTS,
            runner=subprocess.run, popen=subprocess.Popen, label: str = "语音组件", check=None,
            done: str = "语音组件装好了，可以回到“对话”页点“语音”了。",
            marker: str = ".yuandai-voice.sha256", target: Path | None = None) -> tuple[bool, str]:
    """安装组件（默认是语音组件；摄像头组件也用这个），每一行进度交给 log。返回（成功？，给用户看的结果）。
    target：装到这个文件夹（装好的程序的摄像头组件，见 paths.extras_dir；更新程序时不会被删）。这时不碰远黛正在用的包，
    也就不用查会不会升级它们。"""
    if not LOCK.acquire(blocking=False):
        return False, "已经在安装了，请等它装完。"
    try:
        loaded = loaded_distributions()
        last_error = ""
        indexes = _indexes()
        for i, (name, url) in enumerate(indexes):
            log(f"正在检查需要下载哪些组件（来源：{name}）……")
            ok, items, err = dry_run(requirements, url, runner=runner, target=target)
            if not ok:
                last_error = err.strip().splitlines()[-1] if err.strip() else ""
                log(f"从{name}没有成功：{last_error}")
                if i + 1 < len(indexes):
                    log("自动换下一个来源再试……")
                continue
            bad = [] if target is not None else conflicts(items, loaded)
            if bad:
                names = "、".join(f"{b['name']} {b['current']} → {b['version']}" for b in bad[:5])
                return False, (f"{label}需要升级远黛正在使用的组件（" + names + "），远黛开着的时候换不了。"
                               "请关掉远黛的黑色窗口，再双击“启动远黛”，它会在打开网页之前自动装好（进度显示在黑色窗口里）。")
            if target is not None:
                # --target 不看已经装了的，演练总是列出全部：已经都找得到就不再装一遍
                target.mkdir(parents=True, exist_ok=True)
                if not ((check or installed)().get("missing") or []):
                    items = []
            if not items:
                log("需要的组件都已经装好了。")
            else:
                log(f"需要下载 {len(items)} 个组件：" + "、".join(it["name"] for it in items))
                cmd = [sys.executable, "-m", "pip", "install", *PIP_COMMON, "--progress-bar", "off",
                       "-r", str(requirements), *target_args(target)] + (["--index-url", url] if url else [])
                proc = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", env=_env())
                tail: list[str] = []
                for line in proc.stdout:
                    line = line.rstrip()
                    if line:
                        tail = (tail + [line])[-5:]
                        log(line)
                if proc.wait() != 0:
                    last_error = tail[-1] if tail else ""
                    log(f"从{name}安装没有成功。")
                    if i + 1 < len(indexes):
                        log("自动换下一个来源再试……")
                    continue
            if target is not None and str(target) not in sys.path:
                sys.path.append(str(target))      # 不用重启就能用
            importlib.invalidate_caches()
            state = (check or installed)()
            if not state["installed"]:
                return False, "安装命令结束了，但还是找不到：" + "、".join(state["missing"]) + "。请把上面的文字发给开发者。"
            mark_launcher_done(requirements, marker)
            return True, done
        return False, ("安装失败：官方源和备用镜像都没装成。请检查网络（用 Clash 的话请开 TUN 模式并选“规则”），"
                       f"然后再点一次“安装{label}”。最后的错误：" + (last_error or "无"))
    finally:
        LOCK.release()

"""Strata：llama.cpp 以外的另一种本机引擎（12-06 他：“得做，要能用多种引擎，不然不知道哪个更快啊，网上好像都是用的
Strata，说是速度快，所以我们要找到最适合的引擎和参数”）。

Strata（github.com/Niko1221/Strata，MIT，5 万多星）是专门给大的 MoE 模型写的引擎：专家放不下显卡时按用到的多少放显卡 /
内存 / 硬盘，自己带 MTP 草稿层。它认的模型（按文件里的架构）：Qwen3.8-Flash-Next 和 Qwen4-35B-A3B（qwen4exp）、
Qwen3.6-35B-A3B 这一类（qwen35moe）、Hy4-Flash、Inkling-2-Mini。稠密的 27B 它不跑。AMD 上 RX 9060 XT（gfx1200）
是它验证过的卡：社区实测同一张卡 llama.cpp HIP 每秒写 20、Strata 27（docs/AMD_HIP.md）。

这里只管 Strata 自己的事，local_brain 里每个模型照样“每个引擎都实测一轮，快的留下”：
- **装**：低风险的开源工具她自己装（self_install 的规则：MIT、星多、发布包有校验和和签名），装完告诉他。
  不用它那行 `irm | iex`：照它的安装脚本做同样几步——读发布里的 install-manifest.txt（版本、文件、sha256），
  下 Terminal 包（约 60 MB，GitHub 连不上走国内加速），核对 sha256，解压到 data/brain/strata/<版本>，
  再让它自己验一遍发布的签名（`strata update --check --no-engine`），验不过就删掉。显卡用的引擎包（AMD 约 520 MB）
  它第一次开模型时自己下、自己验签名。
- **开**：`strata launch --model-path 他的文件 --no-tui --output json`：它把模型准备好、在后台开好服务就返回。
  不让它下模型（只用他电脑上已有的文件）；MTP 草稿层（约 5–6 GB）它会下到模型旁边——起不来就关掉 MTP 再试。
  他不在时第一次开（试速度）加 `--tune quick`：让它自己按这台电脑把它的参数试一遍（约 20 分钟，同样的选择以后直接用）。
- **关**：`strata launch --stop --preset yuandai`。StrataProc 把“后台的服务”包成和 llama-server 的进程一样用法
  （poll / terminate / wait），local_brain 别的地方不用改。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Callable

REPO = "Niko1221/Strata"
FEED = f"https://github.com/{REPO}/releases/latest/download"
ARCHS = {"qwen4exp", "qwen35moe", "hy_v4_flash", "inkling2"}   # 它的引擎认的（docs/MODELS.md）
PRESET = "yuandai"          # 她开的都叫这个名字：关的时候只关她的
DIR = "strata"              # data/brain/strata/<版本>/
START_TIMEOUT = 3 * 3600    # 第一次开：下引擎包、草稿层，自己调参数（--tune quick 约 20 分钟），大模型加载
CHECK_EVERY = 5.0           # 开好以后多久看一次服务还在不在
KV = {"q8_0": "int8", "f16": "fp16", "q4_0": "q4_0"}
_SUPPORTED_GPU = re.compile(r"nvidia|geforce|rtx|\bRX\s*(?:6[89]|7\d|9\d)\d{2}|AI\s*PRO|R9700|PRO\s*W7\d{3}", re.I)


def platform_key() -> str:
    """发布包里这台电脑的那一行叫什么（install-manifest.txt 的第一列）；不支持的 = 空。"""
    import platform
    machine = platform.machine().lower()
    if sys.platform.startswith("win") and machine in ("amd64", "x86_64"):
        return "windows-x86_64"
    if sys.platform.startswith("linux") and machine in ("x86_64", "amd64"):
        return "linux-x86_64"
    return ""


def gpu_ok(gpu: str) -> bool:
    """Strata 的引擎有没有这张卡的：NVIDIA RTX；AMD RX 6800 以上（6000 系实验性）、7000、9000 系、AI PRO。"""
    return bool(_SUPPORTED_GPU.search(gpu or ""))


def supports(arch: str) -> bool:
    return (arch or "").lower() in ARCHS


def is_strata(engine) -> bool:
    return bool(engine) and Path(str(engine)).name.lower() in ("strata.cmd", "strata", "strata.exe")


def version_of(cli) -> str:
    """data/brain/strata/0.2.28/bin/strata.cmd → 0.2.28。"""
    for part in reversed(Path(str(cli)).parts[:-1]):
        if re.fullmatch(r"\d+(?:\.\d+){1,3}", part):
            return part
    return ""


def label(cli) -> str:
    v = version_of(cli)
    return f"Strata {v}" if v else "Strata"


def parse_manifest(text: str, plat: str) -> dict | None:
    """install-manifest.txt 里这台电脑那一行：平台 版本 文件 sha256 大小。"""
    for line in (text or "").splitlines():
        f = line.split()
        if len(f) >= 5 and f[0] == plat and re.fullmatch(r"[0-9a-fA-F]{64}", f[3]):
            try:
                size = int(f[4])
            except ValueError:
                size = 0
            return {"version": f[1], "file": f[2], "sha256": f[3].lower(), "size": size}
    return None


def find_cli(where: Path, depth: int = 3) -> Path | None:
    """装好的 strata 命令（<版本>/bin/strata.cmd；Linux 是 bin/strata）。有几个版本用最新的。"""
    where = Path(where)
    if not where.is_dir():
        return None
    name = "strata.cmd" if sys.platform.startswith("win") else "strata"
    found = []
    stack = [(where, 0)]
    while stack:
        d, n = stack.pop()
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for e in entries:
            if e.is_file() and e.name.lower() == name and e.parent.name.lower() == "bin" and not str(e).endswith(".part"):
                found.append(e)
        if n < depth:
            stack += [(e, n + 1) for e in entries if e.is_dir() and not e.name.startswith(".")]

    def ver(p: Path) -> tuple:
        return tuple(int(x) for x in version_of(p).split(".") if x.isdigit()) or (0,)
    return max(found, key=ver) if found else None


def launch_cmd(cli, model: str, port: int, ctx: int, mtp: bool = True, kv: str = "q8_0", parallel: int = 1,
               vision: bool = False, tune: bool = False) -> list[str]:
    """开一个模型：用他已有的文件，只给这台电脑自己用（不开局域网、不要密钥），开好就返回（服务在后台）。"""
    cmd = [str(cli), "launch", "--model-path", str(model), "--context", str(int(ctx)), "--port", str(int(port)),
           "--access", "local", "--no-api-key", "--kv", KV.get(kv, "int8"), "--mtp", "on" if mtp else "off",
           "--parallel", str(max(1, int(parallel or 1))), "--save-preset", PRESET,
           "--yes", "--no-tui", "--restart", "--output", "json"]
    if not vision:
        cmd += ["--vision", "off"]           # 看图的读取器还要下 0.9 GB；16 GB 以下的卡上它在 CPU 上跑，聊天速度不受影响
    if tune:
        cmd += ["--tune", "quick"]
    return cmd


def stop_cmd(cli) -> list[str]:
    return [str(cli), "launch", "--stop", "--preset", PRESET]


def launch_result(text: str) -> dict | None:
    """`--output json` 最后打印的那一行：{"ok", "serving", "urls", "error": {"message"}, ...}。"""
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("{") and '"schema_version"' in line:
            try:
                data = json.loads(line)
                return data if isinstance(data, dict) else None
            except ValueError:
                continue
    return None


def failure(text: str) -> str:
    """开不起来的原因（给他看、发到云端）：JSON 里说的，不然最后一行。"""
    r = launch_result(text)
    if r:
        err = r.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
        if msg:
            return str(msg)[:300]
        if r.get("serving") is False:
            return str(r.get("engine_problem") or r.get("message") or "没开起来")[:300]
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:300] if lines else ""


def child_env(net=None, hf_ok: bool | None = None) -> dict:
    """给 strata 的环境：有代理告诉它；Hugging Face 连不上（国内）让它从 hf-mirror 下草稿层（它认 HF_ENDPOINT）；
    别动他的 PATH。"""
    env = dict(os.environ)
    if net is not None:
        try:
            env.update(net.subprocess_env())
        except Exception:  # noqa: BLE001
            pass
    if hf_ok is False and not env.get("HF_ENDPOINT"):
        env["HF_ENDPOINT"] = "https://hf-mirror.com"
    env["STRATA_NO_PATH"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def timings_lines(t: dict) -> str:
    """Strata 的 /v1/status 里最近一句的 timings（llama.cpp 的名字）→ llama-server 运行记录里那两行的样子，
    local_brain 记真实聊天速度的那段（_note_live）照样认。"""
    out = []
    pn, pms, pps = t.get("prompt_n"), t.get("prompt_ms"), t.get("prompt_per_second")
    if pn and pms and pps:
        out.append(f"prompt eval time = {float(pms):.2f} ms / {int(pn)} tokens ( {float(pms) / int(pn):.2f} ms per token, "
                   f"{float(pps):.2f} tokens per second)")
    dn, dms, dps = t.get("predicted_n"), t.get("predicted_ms"), t.get("predicted_per_second")
    if dn and dms and dps:
        out.append(f"       eval time = {float(dms):.2f} ms / {int(dn)} tokens ( {float(dms) / int(dn):.2f} ms per token, "
                   f"{float(dps):.2f} tokens per second)")
    return "\n".join(out)


def install(root: Path, net, fetch_text: Callable[[str], str], download: Callable[..., str],
            run: Callable[[list[str]], tuple[int, str]], say: Callable[[str], None] = lambda _t: None) -> Path:
    """装 Strata 的 Terminal 到 root/strata/<版本>（已经是最新的就不动）。返回 strata 命令的位置；失败抛 RuntimeError。
    fetch_text(url) 读一个小文件；download(sources, target, size, sha256) 下大文件并核对；run(cmd) → (退出码, 输出)。"""
    from . import net as netmod
    plat = platform_key()
    if not plat:
        raise RuntimeError("Strata 没有这台电脑（系统 / 处理器）的版本")
    base, entry, errs = "", None, []
    for src in [FEED] + [a + FEED for a in netmod.GH_ACCEL]:
        try:
            entry = parse_manifest(fetch_text(src + "/install-manifest.txt"), plat)
            if entry:
                base = src
                break
            errs.append(f"{netmod.host_of(src)} 没有 {plat}")
        except Exception as e:  # noqa: BLE001
            errs.append(f"{netmod.host_of(src)} {type(e).__name__}")
    if not entry:
        raise RuntimeError("查不到 Strata 的发布（" + "；".join(errs[:3]) + "）")
    home = Path(root) / DIR
    dest = home / entry["version"]
    have = find_cli(dest)
    if have:
        say(f"Strata 已经是最新版：{entry['version']}")
        return have
    say(f"正在下载 Strata {entry['version']}（{entry['size'] / 1024 ** 2:.0f} MB）")
    zpath = home / "downloads" / Path(entry["file"]).name
    url = FEED + "/" + entry["file"]
    download(netmod.github_sources(url, net), zpath, entry["size"], entry["sha256"])
    tmp = home / f".{entry['version']}.part"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zpath) as z:
            for n in z.namelist():                  # 不许解压到外面去（../）
                if n.startswith(("/", "\\")) or ".." in Path(n).parts:
                    raise RuntimeError(f"Strata 的包里有不对劲的路径：{n}")
            z.extractall(tmp)
        cli = find_cli(tmp)
        if cli is None:
            raise RuntimeError("Strata 的包里没找到 strata 命令")
        if not sys.platform.startswith("win"):
            cli.chmod(0o755)
        say("正在核对 Strata 发布的签名")
        code, out = run([str(cli), "update", "--check", "--no-engine", "--feed", base])
        if code != 0:
            raise RuntimeError("Strata 发布的签名没核对上，没装：" + (failure(out) or f"退出码 {code}"))
        shutil.rmtree(dest, ignore_errors=True)
        tmp.rename(dest)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    finally:
        try:
            zpath.unlink()
        except OSError:
            pass
    return find_cli(dest) or dest


class StrataProc:
    """把 `strata launch`（准备好、在后台开好服务就返回）包成和 llama-server 的 Popen 一样用：
    poll() 还在准备 / 服务在 → None；准备失败、服务没了 → 退出码。terminate() / kill() 关掉她开的服务。"""

    def __init__(self, cmd: list[str], log, popen, health: Callable[[], bool], runner: Callable[[list[str]], tuple[int, str]],
                 log_text: Callable[[], str], env: dict | None = None, creationflags: int = 0):
        self.cmd = cmd
        self.cli = cmd[0]
        self.start_timeout = START_TIMEOUT
        self.health = health
        self.runner = runner
        self.log_text = log_text
        cwd = str(Path(self.cli).parent.parent) if os.path.isabs(self.cli) else None
        self.launcher = popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              creationflags=creationflags, cwd=cwd, env=env)
        self.pid = getattr(self.launcher, "pid", None)
        self._handle = getattr(self.launcher, "_handle", None)    # kill_with_us：远黛结束时 Windows 把它开的一起结束
        self.returncode: int | None = None
        self.served = False
        self.why = ""
        self._checked = 0.0
        self._misses = 0
        self._launched_at = 0.0

    def poll(self) -> int | None:
        if self.returncode is not None:
            return self.returncode
        rc = self.launcher.poll()
        if rc is None:
            return None                          # 还在准备（下引擎、调参数、加载模型）
        text = self.log_text()
        res = launch_result(text) or {}
        if rc != 0 or res.get("ok") is False or res.get("serving") is False:
            self.why = failure(text) or f"strata 退出码 {rc}"
            self.returncode = rc or 2
            return self.returncode
        now = time.time()
        if not self._launched_at:
            self._launched_at = now
        if now - self._checked < CHECK_EVERY:
            return None
        self._checked = now
        ok = False
        try:
            ok = bool(self.health())
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            self.served, self._misses = True, 0
            return None
        self._misses += 1
        if self._misses >= 3 and (self.served or now - self._launched_at > 120):
            self.why = "Strata 的服务没了" if self.served else "strata 说开好了，但服务没回应"
            self.returncode = 3
        return self.returncode

    def terminate(self) -> None:
        if self.launcher.poll() is None:
            try:
                self.launcher.terminate()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.runner(stop_cmd(self.cli))
        except Exception:  # noqa: BLE001
            pass
        if self.returncode is None:
            self.returncode = -15

    kill = terminate

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            self.poll()
        return self.returncode if self.returncode is not None else 0


__all__ = ["ARCHS", "FEED", "PRESET", "StrataProc", "install", "launch_cmd", "stop_cmd", "find_cli", "is_strata",
           "supports", "gpu_ok", "parse_manifest", "launch_result", "failure", "label", "timings_lines"]

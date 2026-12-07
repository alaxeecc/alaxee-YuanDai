"""Magnitude：第三种本机引擎（12-07 他：“用这个好像我有机会用 flash next”，github.com/magnitudedev/magnitude）。

Magnitude（Apache-2.0，1 万多星，Rust 写的）专门跑放不下显存 + 内存的大 MoE：显卡放共享层和常用的专家，内存放次常用的，
其余留在硬盘上，写每个字之前先把要用的专家预取上来；装好以后按这台电脑的显卡调自己的算法。AMD / Intel 显卡走 Vulkan
（不用 ROCm）。它跑认得的架构的任何 GGUF（别人的量化、去审查版都行），也会自己找 LM Studio 等程序的模型、原地用。
官方实测：RTX 3060 12 GB + 32 GB 内存 + PCIe 3.0 固态，Flash-Next Q2_0（66 GB）每秒写 29、读 440（llama.cpp 上他的
Flash-Next 只有 5）。没有 AMD 的实测；0.3.19 在 Windows 的 AMD 显卡上开 Flash-Next / Qwen4 报 routed_round、卡在编译 0%
（issue #355 / #371），开发者 12-06 说修好了、下一版发——所以 Windows + AMD 只用比 0.3.19 新的版本（MIN_AMD_WINDOWS）。

和 Strata 一样，这里只管 Magnitude 自己的事；local_brain 里照样“每个引擎都按聊天的长度实测一轮，比现在的快才换”：
- **装**：低风险的开源工具她自己装（self_install 的规则），装完告诉他。不用它那行 `irm | iex`：照它的安装脚本
  （packages/release/resources/install.ps1）做同样几步——从 GitHub 发布里下 CLI-only 包（约 95 MB，GitHub 连不上走
  国内加速），按 GitHub 给的 sha256 核对，只收它该有的那几个文件，Windows 上核对每个程序的数字签名，问一下版本号对不对，
  放进它自己的位置 %USERPROFILE%\\.magnitude\\cli\\<版本>（和官方装法一样，他以后装桌面版会接管）。不改 PATH。
  关掉它自己在后台更新（autoDownloadUpdates）：新版由她一周查一次、装好再实测一轮（不然它悄悄换了版本，测过的成绩就不准了）。
  他装了桌面版就用桌面版带的命令，什么都不装、不改。
- **开**：`magnitude serve`（它的服务在 127.0.0.1:10100）；告诉它模型所在的文件夹（models folders add），等它评估完
  （第一次要量这台电脑，可能很久），按模型文件算出它的 ID（local:<名字>:<内容摘要前 12 位>，和它自己算的一样），
  定上下文、草稿层（MTP 开 = auto，关 = none），再 models load，等它说 Ready。
- **用**：MagProc 在远黛的本机大脑端口上开一个小转发：/health 等模型真加载好了才说好；/v1/... 转给它的
  /inference/v1/...，把 model 换成它的 ID；回答里的 timings 照 llama-server 的样子写进运行记录（_note_live 照样认）。
  这样 local_brain 别的地方（测速、考题、聊天、实时显示）都不用改。它闲一小时会自己卸载模型：她隔 45 分钟没用就轻轻问一句。
- **关**：models stop（显存马上放出来），再结束她开的 serve。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

REPO = "magnitudedev/magnitude"
RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
TAG = "@magnitudedev/cli@"
UPSTREAM = "http://127.0.0.1:10100"
# 它认的架构（inference/catalog/models.json 的 families，0.3.19）
ARCHS = {"qwen35", "qwen35moe", "qwen4exp", "gemma4", "lfm2", "lfm2moe", "lfm3", "nemotron_h_moe", "muse-glimmer",
         "inkling2", "inkling2_loop", "deepseek41", "glm5-next"}
MIN_AMD_WINDOWS = (0, 3, 20)      # 0.3.19 在 Windows AMD 上开不了 Flash-Next / Qwen4（#355 #371），修好的在下一版
START_TIMEOUT = 3 * 3600          # 第一次：量这台电脑、评估所有找到的模型、调显卡算法、加载大模型
SERVE_WAIT = 600                  # serve 开起来要多久
ASSESS_WAIT = 2 * 3600            # 等它评估完这个模型
LOAD_WAIT = 2 * 3600              # 等它加载好
DRAFTER_WAIT = 900                # 草稿层下不来（Hugging Face 连不上）就不用它
CHECK_EVERY = 15.0
LIST_EVERY = 60.0
KEEPALIVE = 45 * 60               # 它闲 1 小时卸载模型（residency/controller.rs MODEL_IDLE_TIMEOUT，改不了）
CTX_RUNGS = (32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024)   # 它的上下文档位（K），至少 32K
CONTENT_SAMPLE = 1024 * 1024
FILES = {"magnitude", "magnitude-service", "desktop-host.node", "update-configuration.json", "update-trust.json",
         "magnitude-launcher.exe", "magnitude-command", "LICENSE", "magnitude.exe", "magnitude-service.exe"}
_NVIDIA = re.compile(r"\b(?:RTX\s*(?:[3-9]\d{3}|A\d{3,4}|PRO)|A\d{3,4}\b|L4\b|L40|H100|H200|B200|GB10)", re.I)
_VULKAN = re.compile(r"\bRX\s*(?:[6-9]\d{3})|Radeon\s*(?:8[0-9]0M|7[0-9]0M|AI|PRO|Graphics)|\bArc\b|\bR9700\b|\bW7\d{3}", re.I)


class NotYet(RuntimeError):
    """这台电脑能用的版本还没发布（Windows + AMD：等比 0.3.19 新的）。不是出错，过一天再看。"""


def platform_key() -> str:
    """发布包里这台电脑的那一种（magnitude-cli-only-<这个>.tar.gz）；不支持的 = 空。"""
    import platform
    machine = platform.machine().lower()
    if sys.platform.startswith("win") and machine in ("amd64", "x86_64"):
        return "windows-x64-msvc"
    if sys.platform.startswith("linux") and machine in ("x86_64", "amd64"):
        return "linux-x64-gnu"
    return ""


def gpu_ok(gpu: str) -> bool:
    """它有这张卡的引擎：NVIDIA Ampere 以后（RTX 30 系起），AMD / Intel 走 Vulkan（RX 6000 起、新的核显、Arc）。只有一张卡用。"""
    return bool(_NVIDIA.search(gpu or "") or _VULKAN.search(gpu or ""))


def amd_windows(gpu: str) -> bool:
    return sys.platform.startswith("win") and bool(re.search(r"\b(amd|radeon)\b", gpu or "", re.I))


def supports(arch: str) -> bool:
    return (arch or "").lower() in ARCHS


def is_magnitude(engine) -> bool:
    return bool(engine) and Path(str(engine)).name.lower() in ("magnitude.exe", "magnitude")


def vtuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", (v or "").split("-")[0].split("+")[0])[:3]) or (0,)


def home() -> Path:
    """它自己的文件夹（~/.magnitude）。测试里用 YUANDAI_MAGNITUDE_HOME 换掉。"""
    return Path(os.environ.get("YUANDAI_MAGNITUDE_HOME") or (Path.home() / ".magnitude"))


def _exe(name: str) -> str:
    return name + ".exe" if sys.platform.startswith("win") else name


def desktop_cli() -> Path | None:
    """他装了桌面版：桌面版带的 magnitude 命令（%LOCALAPPDATA%\\Programs\\Magnitude CLI\\magnitude.exe）。"""
    if not sys.platform.startswith("win") or os.environ.get("YUANDAI_MAGNITUDE_HOME"):
        return None
    local = os.environ.get("LOCALAPPDATA") or ""
    if not local or not (Path(local) / "Programs" / "Magnitude" / "Magnitude.exe").is_file():
        return None
    cli = Path(local) / "Programs" / "Magnitude CLI" / "magnitude.exe"
    return cli if cli.is_file() else None


def find_cli() -> Path | None:
    """装好的 magnitude 命令：桌面版带的 → ~/.magnitude/cli/<current 写的版本>/ → 那里最新的版本。"""
    d = desktop_cli()
    if d is not None:
        return d
    root = home() / "cli"
    try:
        cur = (root / "current").read_text(encoding="utf-8").strip() if (root / "current").is_file() else ""
    except OSError:
        cur = ""
    if cur and (root / cur / _exe("magnitude")).is_file():
        return root / cur / _exe("magnitude")
    try:
        vers = [p for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d+\.\d+\.\d+\S*", p.name)
                and (p / _exe("magnitude")).is_file()]
    except OSError:
        return None
    return max(vers, key=lambda p: vtuple(p.name)) / _exe("magnitude") if vers else None


def version_of(cli) -> str:
    """~/.magnitude/cli/0.3.20/magnitude.exe → 0.3.20（桌面版带的看不出 = 空）。"""
    name = Path(str(cli)).parent.name
    return name if re.fullmatch(r"\d+\.\d+\.\d+\S*", name) else ""


def label(cli) -> str:
    v = version_of(cli)
    return f"Magnitude {v}" if v else "Magnitude"


def pick_release(releases, plat: str) -> dict | None:
    """GitHub 发布列表里最新的正式版 CLI（不要预览版）里这台电脑的 CLI-only 包：{version, url, size, sha256, name}。"""
    best = None
    for rel in releases if isinstance(releases, list) else []:
        tag = str(rel.get("tag_name") or "")
        if not tag.startswith(TAG) or rel.get("draft") or rel.get("prerelease"):
            continue
        ver = tag[len(TAG):]
        if "-" in ver or not re.fullmatch(r"\d+\.\d+\.\d+", ver):
            continue
        name = f"magnitude-cli-only-{plat}.tar.gz"
        a = next((x for x in rel.get("assets") or [] if x.get("name") == name), None)
        if not a:
            continue
        digest = str(a.get("digest") or "")
        sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
        cand = {"version": ver, "url": str(a.get("browser_download_url") or ""), "size": int(a.get("size") or 0),
                "sha256": sha.lower(), "name": name}
        if best is None or vtuple(ver) > vtuple(best["version"]):
            best = cand
    return best


def _extract(archive: Path, dest: Path) -> None:
    """只收 CLI-only 包里该有的那几个文件（install.ps1 的 Assert-CliFiles）：都是最上层的普通文件。"""
    with tarfile.open(archive, mode="r:gz") as t:
        members = t.getmembers()
        for m in members:
            name = m.name[2:] if m.name.startswith("./") else m.name
            if not name or name == ".":
                continue
            if "/" in name.strip("/") or "\\" in name or name.startswith("/") or ".." in name:
                raise RuntimeError(f"Magnitude 的包里有不对劲的路径：{m.name}")
            if not m.isfile():
                raise RuntimeError(f"Magnitude 的包里 {m.name} 不是普通文件")
            if name not in FILES:
                raise RuntimeError(f"Magnitude 的包里有多出来的文件：{name}")
            src = t.extractfile(m)
            if src is None:
                continue
            with src, open(dest / name, "wb") as out:
                shutil.copyfileobj(src, out)
    for need in (_exe("magnitude"), _exe("magnitude-service")):
        if not (dest / need).is_file():
            raise RuntimeError(f"Magnitude 的包里缺 {need}")


def _signed(run: Callable[..., tuple[int, str]], files: list[Path]) -> str:
    """Windows：每个程序的数字签名都有效、是 Magnitude 发的（install.ps1 的 Assert-Publisher）。返回空 = 对；不然是原因。"""
    for f in files:
        ps = (f"$s = Get-AuthenticodeSignature -LiteralPath '{str(f)}'; "
              "Write-Output ($s.Status.ToString() + '|' + $s.SignerCertificate.Subject)")
        code, out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=60)
        line = (out or "").strip().splitlines()[-1] if (out or "").strip() else ""
        status, _, subject = line.partition("|")
        if code != 0 or status.strip() != "Valid" or "magnitude" not in subject.lower():
            return f"{f.name} 的签名不对（{line[:120] or f'退出码 {code}'}）"
    return ""


def _no_auto_update() -> None:
    """关掉它自己在后台更新（官方的 autoDownloadUpdates 设置；别的设置原样留着）。"""
    cfg = home() / "config.json"
    data: dict = {}
    try:
        if cfg.is_file():
            loaded = json.loads(cfg.read_text(encoding="utf-8") or "{}")
            if not isinstance(loaded, dict):
                return                             # 不是我们认识的样子：别动他的设置
            data = loaded
    except (OSError, ValueError):
        return
    if data.get("autoDownloadUpdates") is False:
        return
    data["autoDownloadUpdates"] = False
    try:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        tmp = cfg.with_name(f".config-yuandai-{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, cfg)
    except OSError:
        pass


def install(releases, download: Callable[..., str], run: Callable[..., tuple[int, str]], gpu: str = "",
            say: Callable[[str], None] = lambda _t: None, sources: Callable[[str], list] | None = None) -> Path:
    """装 Magnitude 的 CLI 到 ~/.magnitude/cli/<版本>（已经是最新的就不动）。返回 magnitude 命令的位置。
    releases：GitHub 发布列表（JSON）；download(sources, target, size, sha256) 下载并核对；run(cmd, timeout) → (退出码, 输出)。
    Windows + AMD 还没有修好的版本时抛 NotYet；别的失败抛 RuntimeError。"""
    d = desktop_cli()
    if d is not None:
        say("他装了 Magnitude 桌面版：用它带的命令")
        return d
    plat = platform_key()
    if not plat:
        raise RuntimeError("Magnitude 没有这台电脑（系统 / 处理器）的版本")
    rel = pick_release(releases, plat)
    if not rel or not rel["url"]:
        raise RuntimeError("查不到 Magnitude 的发布")
    if not rel["sha256"] or not rel["size"]:
        raise RuntimeError("Magnitude 的发布没有校验和，没装")
    if amd_windows(gpu) and vtuple(rel["version"]) < MIN_AMD_WINDOWS:
        raise NotYet(f"Magnitude 最新是 {rel['version']}，在 Windows 的 AMD 显卡上开不了 Flash-Next / Qwen4"
                     f"（开发者说修好了、下一版发），等 {'.'.join(map(str, MIN_AMD_WINDOWS))} 以后再装")
    root = home() / "cli"
    dest = root / rel["version"]
    have = find_cli()
    if have is not None and version_of(have) == rel["version"]:
        say(f"Magnitude 已经是最新版：{rel['version']}")
        return have
    say(f"正在下载 Magnitude {rel['version']}（{rel['size'] / 1024 ** 2:.0f} MB）")
    archive = root / ".downloads" / rel["name"]
    from . import net as netmod
    download(sources(rel["url"]) if sources else netmod.github_sources(rel["url"]), archive, rel["size"], rel["sha256"])
    stage = root / f".staging-{rel['version']}"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)
    try:
        _extract(archive, stage)
        exe = stage / _exe("magnitude")
        if not sys.platform.startswith("win"):
            for n in ("magnitude", "magnitude-service", "magnitude-command"):
                if (stage / n).is_file():
                    (stage / n).chmod(0o755)
        else:
            say("正在核对 Magnitude 程序的数字签名")
            bad = _signed(run, [stage / n for n in ("magnitude.exe", "magnitude-service.exe", "desktop-host.node",
                                                     "magnitude-launcher.exe") if (stage / n).is_file()])
            if bad:
                raise RuntimeError("Magnitude 的签名没核对上，没装：" + bad)
        code, out = run([str(exe), "--version"], timeout=60)
        got = (out or "").strip().splitlines()[-1].strip() if (out or "").strip() else ""
        if code != 0 or got.lstrip("v") != rel["version"]:
            raise RuntimeError(f"下下来的 Magnitude 说自己的版本是“{got[:60] or f'退出码 {code}'}”，不是 {rel['version']}，没装")
        prev = version_of(have) if have is not None else ""
        shutil.rmtree(dest, ignore_errors=True)
        stage.rename(dest)
        tmp = root / f".current-{os.getpid()}"
        tmp.write_text(rel["version"] + "\n", encoding="utf-8")
        os.replace(tmp, root / "current")
        for p in root.iterdir():                      # 留着这一版和上一版（上一版可能还在用），别的删掉
            if p.is_dir() and p.name not in (rel["version"], prev) and re.fullmatch(r"\d+\.\d+\.\d+\S*", p.name):
                shutil.rmtree(p, ignore_errors=True)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    finally:
        try:
            archive.unlink()
        except OSError:
            pass
    _no_auto_update()
    return dest / _exe("magnitude")


# ---------------------------------------------------------------- 模型在它那里叫什么
def _data_offset(f) -> int:
    """GGUF 文件头到哪里结束（张量数据从哪开始，按 general.alignment 对齐）。"""
    def rd(fmt: str):
        n = struct.calcsize(fmt)
        b = f.read(n)
        if len(b) != n:
            raise ValueError("GGUF 文件头不完整")
        return struct.unpack(fmt, b)

    def rstr() -> bytes:
        (n,) = rd("<Q")
        b = f.read(n)
        if len(b) != n:
            raise ValueError("GGUF 文件头不完整")
        return b
    sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

    def skip(t: int) -> object:
        if t in sizes:
            b = f.read(sizes[t])
            if len(b) != sizes[t]:
                raise ValueError("GGUF 文件头不完整")
            return int.from_bytes(b, "little") if t in (4, 10) else None
        if t == 8:
            rstr()
            return None
        if t == 9:
            (et, n) = rd("<IQ")
            if et in sizes:
                f.seek(sizes[et] * n, 1)
            else:
                for _ in range(n):
                    skip(et)
            return None
        raise ValueError(f"GGUF 里有不认识的类型 {t}")
    if f.read(4) != b"GGUF":
        raise ValueError("不是 GGUF 文件")
    (ver,) = rd("<I")
    if ver < 2:
        raise ValueError("GGUF 版本太老")
    n_t, n_kv = rd("<QQ")
    align = 32
    for _ in range(n_kv):
        key = rstr()
        (t,) = rd("<I")
        v = skip(t)
        if key == b"general.alignment" and isinstance(v, int) and v > 0:
            align = v
    for _ in range(n_t):
        rstr()
        (nd,) = rd("<I")
        f.seek(8 * nd + 4 + 8, 1)
    pos = f.tell()
    return (pos + align - 1) // align * align


def content_sample(path: Path) -> str:
    """一个文件的“内容摘要”：文件头 + 张量数据开头、结尾各 1 MB + 文件长度的 sha256（它的 gguf.rs content_sample_digest）。"""
    length = Path(path).stat().st_size
    h = hashlib.sha256()
    with open(path, "rb") as f:
        header = min(_data_offset(f), length)

        def copy(start: int, n: int) -> None:
            f.seek(start)
            while n > 0:
                b = f.read(min(n, 1 << 20))
                if not b:
                    raise ValueError("文件比它说的短")
                h.update(b)
                n -= len(b)
        copy(0, header)
        first = min(length - header, CONTENT_SAMPLE)
        copy(header, first)
        last = max(length - CONTENT_SAMPLE, header + first)
        copy(last, length - last)
    h.update(length.to_bytes(8, "little"))
    return h.hexdigest()


def local_hash(shards: list[Path]) -> str:
    """模型在它那里的 ID 里认的那一段：local:<名字>-<量化>:<这 12 位>（各卷的内容摘要连起来再 sha256）。"""
    h = hashlib.sha256()
    for p in shards:
        h.update(content_sample(Path(p)).encode() + b"\n")
    return h.hexdigest()[:12]


def ctx_rung(n: int) -> str:
    """要的上下文 → 它的档位（不小于要的那一档；至少 32K）。"""
    k = max(1, (int(n or 0) + 1023) // 1024)
    for r in CTX_RUNGS:
        if r >= k:
            return f"{r}k" if r < 1024 else "1m"
    return "1m"


def parse_json(text: str) -> dict:
    """CLI 加 --json 打印的那一个 JSON（前面可能有别的字）。"""
    text = text or ""
    i = text.find("{")
    while i >= 0:
        try:
            data = json.loads(text[i:])
            return data if isinstance(data, dict) else {}
        except ValueError:
            pass
        try:
            data, _end = json.JSONDecoder().raw_decode(text[i:])
            return data if isinstance(data, dict) else {}
        except ValueError:
            i = text.find("{", i + 1)
    return {}


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(str(p or "")))


def find_entry(listing: dict, mhash: str = "", path: str = "", size: int = 0, mid: str = "") -> tuple[str, dict]:
    """在 models list --all --json 里找这个模型：("ok"|"hidden"|"unsupported"|"", 那一条)。按 ID 里的摘要认；
    认不出就按文件大小（只有一个一样大的才算）；它说不能跑的按路径认。"""
    def hit(e: dict) -> bool:
        m = str(e.get("modelId") or "")
        return (bool(mid) and m == mid) or (bool(mhash) and m.endswith(":" + mhash))
    for kind, key in (("ok", "models"), ("hidden", "hidden")):
        for e in listing.get(key) or []:
            if isinstance(e, dict) and hit(e):
                return kind, e
    for e in listing.get("unsupported") or []:
        if isinstance(e, dict) and (hit(e) or (path and _norm(e.get("path")) == _norm(path))):
            return "unsupported", e
    if size:
        same = [e for e in listing.get("models") or [] if isinstance(e, dict) and int(e.get("storageBytes") or 0) == size
                and str(e.get("modelId") or "").startswith("local:")]
        if len(same) == 1:
            return "ok", same[0]
    return "", {}


def residency(entry: dict) -> dict:
    a = entry.get("acquisitionState") or {}
    r = a.get("residencyState") if isinstance(a, dict) else None
    return r if isinstance(r, dict) else {}


def _fail_text(f) -> str:
    if isinstance(f, dict):
        if f.get("message"):
            return str(f["message"])
        if f.get("_tag") or f.get("requiredBytes"):
            need, have = f.get("requiredBytes"), f.get("availableBytes")
            if need and have is not None:
                return f"内存不够：要 {int(need) / 1024 ** 3:.1f} GB，能用的只有 {int(have) / 1024 ** 3:.1f} GB"
            return json.dumps(f, ensure_ascii=False)[:200]
    return str(f or "")


def serving_problem(entry: dict) -> str:
    """它评估完说这个模型跑不了：原因（空 = 能跑或还在评估）。"""
    s = entry.get("servingState") or {}
    if s.get("_tag") == "Failed":
        return _fail_text(s.get("failure")) or "评估失败"
    a = s.get("assessment") or {}
    if s.get("_tag") == "Assessed" and a.get("_tag") == "Unsupported":
        return "Magnitude 不支持这个模型：" + json.dumps(a.get("reasons") or a.get("reason") or "", ensure_ascii=False)[:200]
    if s.get("_tag") == "Assessed" and a.get("_tag") == "DoesNotFit":
        gb = int(a.get("deficitBytes") or 0) / 1024 ** 3
        return f"Magnitude 说这台电脑放不下（还差 {gb:.1f} GB）" if gb else "Magnitude 说这台电脑放不下"
    return ""


def unsupported_text(e: dict) -> str:
    reasons = e.get("reasons") or []
    words = []
    for r in reasons if isinstance(reasons, list) else []:
        words.append(str(r.get("message") or r.get("_tag") or r) if isinstance(r, dict) else str(r))
    return ("Magnitude 跑不了这个文件：" + "；".join(w for w in words if w)[:200] + (f"（{str(e.get('detail'))[:120]}）"
            if e.get("detail") else "")).strip()


def timings_lines(t: dict) -> str:
    from .strata_engine import timings_lines as tl
    return tl(t)


# ---------------------------------------------------------------- 开着的时候：服务 + 小转发
class MagProc:
    """把“magnitude serve + 让它加载这个模型 + 转发”包成和 llama-server 的 Popen 一样用：
    poll() 还在准备 / 开着 → None；开不起来、服务没了 → 退出码（why 是原因）。terminate() 卸载模型、关掉她开的 serve。"""

    def __init__(self, cli, model: str, port: int, ctx: int, mtp: bool, log, popen, runner: Callable[..., tuple[int, str]],
                 env: dict | None = None, creationflags: int = 0, upstream: str = UPSTREAM, shards: list | None = None,
                 size: int = 0, killer: Callable[[int], None] | None = None, http_factory=None, start: bool = True):
        self.cli = str(cli)
        self.cmd = [self.cli, "serve"]
        self.model, self.port, self.ctx, self.mtp = str(model), int(port), int(ctx or 0), bool(mtp)
        self.shards = [Path(p) for p in (shards or [model])]
        self.size = int(size or 0)
        self.log, self.runner, self.env, self.upstream = log, runner, env, upstream.rstrip("/")
        self.killer = killer
        self.start_timeout = START_TIMEOUT
        self.returncode: int | None = None
        self.why = ""
        self.stage = "正在开 Magnitude 的服务"
        self.served = False
        self.ready = False
        self.mid = ""
        self.ctx_used = 0
        self.mtp_used = False
        self.launcher = None
        self.pid = None
        self._handle = None
        self._stop = threading.Event()
        self._last_req = time.time()
        self._active = 0
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._http = http_factory or self._default_http
        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), self._handler())
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True, name="magnitude-proxy").start()
        if not self._up(2):
            cwd = str(Path(self.cli).parent) if os.path.isabs(self.cli) else None
            try:
                self.launcher = popen(self.cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                      creationflags=creationflags, cwd=cwd, env=env)
            except OSError:
                self._server.shutdown()
                self._server.server_close()
                raise
            self.pid = getattr(self.launcher, "pid", None)
            self._handle = getattr(self.launcher, "_handle", None)
        else:
            self._say("Magnitude 的服务已经开着（桌面版或上次的），直接用")
        if start:
            threading.Thread(target=self._run, daemon=True, name="magnitude-prepare").start()

    # ---- 小工具
    @staticmethod
    def _default_http(timeout: float):
        import httpx
        return httpx.Client(timeout=timeout, trust_env=False)

    def _say(self, text: str) -> None:
        with self._log_lock:
            try:
                self.log.write(f"[yuandai] {text}\n")
                self.log.flush()
            except (OSError, ValueError, AttributeError):
                pass

    def _up(self, timeout: float = 3) -> bool:
        try:
            with self._http(timeout) as h:
                return h.get(self.upstream + "/health").status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def _cli(self, *args: str, timeout: float = 120) -> tuple[int, str]:
        try:
            return self.runner([self.cli, *args], timeout=timeout)
        except Exception as e:  # noqa: BLE001
            return 1, str(e)

    def _listing(self) -> dict:
        code, out = self._cli("models", "list", "--all", "--json", timeout=120)
        data = parse_json(out)
        if code != 0 and not data.get("models"):
            err = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else ""
            return {"_error": err or (out or "").strip()[-200:]}
        return data

    def _fail(self, why: str, rc: int = 2) -> None:
        if self.returncode is None:
            self.why = (why or "没开起来")[:400]
            self._say("没开起来：" + self.why)
            self.returncode = rc

    def _launcher_dead(self) -> bool:
        return self.launcher is not None and self.launcher.poll() is not None

    def _sleep(self, s: float) -> bool:
        return self._stop.wait(s)

    # ---- 准备：等服务、找到模型、定设置、加载
    def _run(self) -> None:
        try:
            self._prepare()
            if self.returncode is None and not self._stop.is_set():
                self._watch()
        except Exception as e:  # noqa: BLE001
            self._fail(f"{type(e).__name__}: {e}")

    def _prepare(self) -> None:
        t0 = time.time()
        while not self._up():
            if self._stop.is_set():
                return
            if self._launcher_dead():
                self._fail(f"magnitude serve 退出了（退出码 {self.launcher.returncode}）")
                return
            if time.time() - t0 > SERVE_WAIT:
                self._fail(f"Magnitude 的服务 {SERVE_WAIT // 60} 分钟还没开起来")
                return
            self._sleep(2)
        self.stage = "Magnitude 在找模型、评估这台电脑（第一次要很久）"
        try:
            mhash = local_hash(self.shards)
        except Exception as e:  # noqa: BLE001
            self._fail(f"读不了模型文件的开头（{e}）")
            return
        self._cli("models", "folders", "add", str(Path(self.model).parent), timeout=120)   # 已经加过也没关系
        t0, unhid = time.time(), False
        entry: dict = {}
        while True:
            if self._stop.is_set():
                return
            if self._launcher_dead():
                self._fail(f"magnitude serve 退出了（退出码 {self.launcher.returncode}）")
                return
            listing = self._listing()
            kind, entry = find_entry(listing, mhash, self.model, self.size)
            if kind == "unsupported":
                self._fail(unsupported_text(entry))
                return
            if kind == "hidden" and not unhid:
                self._cli("models", "unhide", str(entry.get("modelId")), timeout=60)
                unhid = True
            if kind == "ok":
                bad = serving_problem(entry)
                if bad:
                    self._fail(bad)
                    return
                if (entry.get("servingState") or {}).get("_tag") == "Assessed":
                    break
                self.stage = "Magnitude 在评估这个模型（第一次要量这台电脑，可能很久）"
            prep = listing.get("preparation") or {}
            ass = prep.get("assessment") or {}
            if ass.get("totalModels"):
                self.stage = (f"Magnitude 在评估电脑上找到的模型（{ass.get('settledModels', 0)}/{ass.get('totalModels')}），"
                              "第一次要很久")
            if time.time() - t0 > ASSESS_WAIT:
                self._fail("Magnitude 两个小时还没评估完这个模型" if kind else
                           "Magnitude 没找到这个模型文件（加了它的文件夹也没有）")
                return
            self._sleep(5 if not kind else 10)
        self.mid = str(entry.get("modelId"))
        self._say(f"它那里的模型 ID：{self.mid}")
        code, out = self._cli("models", "drafter", self.mid, "auto" if self.mtp else "none", timeout=120)
        self.mtp_used = self.mtp and code == 0
        if self.mtp and code != 0:
            self._say("草稿层用不上：" + (out or "").strip()[-200:])
        rung = ctx_rung(self.ctx)
        code, out = self._cli("models", "context", self.mid, rung, timeout=120)
        if code != 0:
            self._say(f"上下文定不成 {rung}（{(out or '').strip()[-160:]}），用它自己挑的")
        self._load()

    def _load(self) -> None:
        self.ready = False
        self.stage = "Magnitude 在加载模型（第一次要按这台电脑调算法）"
        code, out = self._cli("models", "load", self.mid, timeout=300)
        if code != 0:
            data = parse_json(out)
            err = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else ""
            self._fail(err or (out or "").strip()[-300:] or f"models load 退出码 {code}")
            return
        t0, drafter_since = time.time(), 0.0
        while not self._stop.is_set():
            if self._launcher_dead():
                self._fail(f"magnitude serve 退出了（退出码 {self.launcher.returncode}）")
                return
            listing = self._listing()
            _kind, entry = find_entry(listing, mid=self.mid)
            r = residency(entry) if entry else {}
            tag = r.get("_tag")
            if tag == "Ready":
                alloc = r.get("allocation") or {}
                self.ctx_used = int(alloc.get("contextWindowTokens") or 0)
                self.ready = self.served = True
                self.stage = ""
                self._last_req = time.time()
                self._say(f"模型加载好了（上下文 {self.ctx_used or '?'}，草稿层{'开' if self.mtp_used else '关'}）")
                return
            if tag == "Failed":
                self._fail(_fail_text(r.get("failure")) or "加载失败")
                return
            if tag == "Loading":
                frac = float(r.get("fraction") or 0)
                self.stage = f"Magnitude 在加载模型（{frac * 100:.0f}%，第一次要按这台电脑调算法）"
            if entry and entry.get("drafterPending") and self.mtp_used:
                drafter_since = drafter_since or time.time()
                if time.time() - drafter_since > DRAFTER_WAIT:
                    self._say("草稿层一直下不来（Hugging Face 连不上？），这次不用它")
                    self._cli("models", "drafter", self.mid, "none", timeout=120)
                    self.mtp_used = False
                    self._cli("models", "load", self.mid, timeout=300)
            if tag in ("Unloaded", "Stopped") and time.time() - t0 > 60:
                self._cli("models", "load", self.mid, timeout=300)
                t0 = time.time()
            if time.time() - t0 > LOAD_WAIT:
                self._fail("Magnitude 两个小时还没加载好这个模型")
                return
            self._sleep(5)

    # ---- 开着：服务还在不在、模型被卸载了就再加载、太久没用轻轻问一句
    def _watch(self) -> None:
        last_list = time.time()
        misses = 0
        while not self._sleep(CHECK_EVERY):
            if self._launcher_dead():
                self._fail("Magnitude 的服务没了", 3)
                return
            if not self._up():
                misses += 1
                if misses >= 3:
                    self._fail("Magnitude 的服务没回应", 3)
                    return
                continue
            misses = 0
            now = time.time()
            if now - last_list > LIST_EVERY and self._active == 0:
                last_list = now
                _k, entry = find_entry(self._listing(), mid=self.mid)
                tag = residency(entry).get("_tag") if entry else ""
                if tag in ("Unloaded", "Stopped", "Failed"):
                    self._say(f"模型被它卸载了（{tag}），重新加载")
                    self._load()
                    if self.returncode is not None:
                        return
            if now - self._last_req > KEEPALIVE and self._active == 0 and self.ready:
                self._keepalive()

    def _keepalive(self) -> None:
        self._last_req = time.time()
        try:
            with self._http(120) as h:
                h.post(self.upstream + "/inference/v1/chat/completions",
                       json={"model": self.mid, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1,
                             "chat_template_kwargs": {"enable_thinking": False}})
        except Exception:  # noqa: BLE001
            pass

    def _note(self, t: dict) -> None:
        lines = timings_lines(t) if isinstance(t, dict) else ""
        if lines:
            with self._log_lock:
                try:
                    self.log.write(lines + "\n")
                    self.log.flush()
                except (OSError, ValueError, AttributeError):
                    pass

    # ---- 转发
    def _handler(self):
        proc = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *_a) -> None:  # noqa: D401
                return

            def _json(self, code: int, data: dict) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                if self.path.split("?")[0] == "/health":
                    if proc.ready:
                        self._json(200, {"status": "ok"})
                    else:
                        self._json(503, {"error": {"code": 503, "message": proc.stage or proc.why or "Loading model",
                                                   "type": "unavailable_error"}})
                    return
                if self.path.split("?")[0] in ("/v1/models", "/models"):
                    self._json(200, {"object": "list", "data": [{"id": "yuandai-brain", "object": "model",
                                                                 "owned_by": "magnitude"}]})
                    return
                self._json(404, {"error": {"message": "not found"}})

            def do_POST(self) -> None:  # noqa: N802
                path = self.path
                if not path.startswith("/v1/"):
                    self._json(404, {"error": {"message": "not found"}})
                    return
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                if not proc.ready or not proc.mid:
                    self._json(503, {"error": {"code": 503, "message": proc.stage or "Loading model",
                                               "type": "unavailable_error"}})
                    return
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except ValueError:
                    self._json(400, {"error": {"message": "请求不是 JSON"}})
                    return
                if isinstance(body, dict):
                    body["model"] = proc.mid
                with proc._lock:
                    proc._active += 1
                proc._last_req = time.time()
                try:
                    self._forward(path, body)
                finally:
                    with proc._lock:
                        proc._active -= 1
                    proc._last_req = time.time()

            def _forward(self, path: str, body) -> None:
                url = proc.upstream + "/inference" + path
                try:
                    with proc._http(None) as h, h.stream("POST", url, json=body) as r:
                        self.send_response(r.status_code)
                        ctype = r.headers.get("content-type", "application/json")
                        self.send_header("Content-Type", ctype)
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        sse = "event-stream" in ctype
                        buf, whole = b"", b""
                        for chunk in r.iter_bytes():
                            if not chunk:
                                continue
                            try:
                                self.wfile.write(chunk)
                                self.wfile.flush()
                            except (BrokenPipeError, ConnectionResetError):
                                return                      # 这边断开了（她点了停）：上游一起断
                            if sse:
                                buf += chunk
                                while b"\n" in buf:
                                    line, buf = buf.split(b"\n", 1)
                                    if b'"timings"' in line and line.startswith(b"data:"):
                                        try:
                                            t = json.loads(line[5:].decode("utf-8", "replace")).get("timings")
                                            if isinstance(t, dict) and t.get("predicted_n"):
                                                proc._note(t)
                                        except ValueError:
                                            pass
                            elif len(whole) < 8 * 1024 ** 2:
                                whole += chunk
                        if not sse and whole and r.status_code == 200:
                            try:
                                t = json.loads(whole.decode("utf-8", "replace")).get("timings")
                                if isinstance(t, dict):
                                    proc._note(t)
                            except ValueError:
                                pass
                except Exception as e:  # noqa: BLE001
                    try:
                        self._json(502, {"error": {"message": f"Magnitude 没回应：{type(e).__name__}: {e}"}})
                    except Exception:  # noqa: BLE001
                        pass
        return H

    # ---- 和 Popen 一样的用法
    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self._stop.set()
        self.ready = False
        if self.mid:
            self._cli("models", "stop", self.mid, timeout=60)      # 显存马上放出来（别的 Magnitude 模型不碰）
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:  # noqa: BLE001
            pass
        if self.launcher is not None and self.launcher.poll() is None:
            try:
                if self.killer is not None and self.pid:
                    self.killer(int(self.pid))                       # 连它开的服务进程一起结束
                else:
                    self.launcher.terminate()
            except Exception:  # noqa: BLE001
                pass
        if self.returncode is None:
            self.returncode = -15

    kill = terminate

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode if self.returncode is not None else 0


__all__ = ["ARCHS", "MagProc", "NotYet", "install", "find_cli", "is_magnitude", "supports", "gpu_ok", "pick_release",
           "local_hash", "content_sample", "ctx_rung", "find_entry", "label", "version_of", "platform_key"]

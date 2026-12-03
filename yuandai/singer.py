"""她会唱歌（12-03 他说“她不会唱歌”）：在这台电脑上用开源的 ACE-Step 1.5 真的唱出来，不是把歌词打出来。

以前：他问“你会唱邓紫棋的《唯一》吗”，她回一段歌词、说“那我唱了哦”——其实什么声音都没有。

怎么唱：
- 引擎：audio.cpp（github.com/0xShug0/audio.cpp，纯 C++ 的音频模型引擎，Windows 有 Vulkan 版，AMD 显卡能用），
  只用它的命令行 audiocpp_cli，唱一首开一次、唱完就退出，不常驻、不占显存。
- 模型：ACE-Step 1.5 Turbo（MIT 许可，写歌词 + 一句风格描述 → 48 kHz 立体声的歌，带伴奏），
  audio.cpp 官方打包的 bf16 一个文件约 10 GB（q8_0 那个 audio.cpp 自己标了“planner sampling can fail”，不用）。
  曲子的“作曲”部分（planner）保持 bf16，生成部分（DiT）载入时转成 q8_0，省一半显存。
- 声音像她：把她现在用的声音的参考录音（local_tts 的 voices/*.wav）当 reference_audio 给 ACE-Step，
  它照着这个音色唱（ACE-Step 文档说这是“音色参考”，不保证和说话时一模一样）。
- 曲子是现编的：只有歌词，原曲的调它不知道。唱别人的歌 = 原歌词配新曲子，要如实告诉他。
- 显卡：空着 ≥ GPU_NEED_GB 才用显卡（一首一分钟上下）；本机大脑占着显卡时用 CPU 慢慢唱（几分钟，低优先级，
  不卡他用电脑），不去关本机大脑（她正靠它说话）。
- 第一次唱要先下载引擎（约 84 MB）和模型（约 10 GB）：在后台下，她先告诉他，下好了再唱。
唱好的歌存进 data/media（文件名和语音条一样，聊天里就是一条能播放的语音），她写【歌：文件名】发给他。
"""
from __future__ import annotations

import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable

import httpx

from . import net as netmod

ENGINE_TAG = "v0.9.7"
ENGINE_RELEASE = f"https://api.github.com/repos/0xShug0/audio.cpp/releases/tags/{ENGINE_TAG}"
HF_HOSTS = ("https://hf-mirror.com", "https://huggingface.co")
MODEL_REPO = "audio-cpp/audio.cpp-gguf"
MODEL_DIR = "ACE-Step1.5-GGUF/turbo"
MODEL_FILE = "ace-step-1.5-turbo-bf16.gguf"
MODEL_GB = 10.1
GPU_NEED_GB = 10.5            # 显卡空着这么多才用显卡（bf16 作曲 3.4 GB + q8 生成 2.2 GB + 文字编码 1.2 GB + 计算）
GPU_TIMEOUT, CPU_TIMEOUT = 600, 1500
SECONDS_DEFAULT, SECONDS_MIN, SECONDS_MAX = 45, 15, 120
LYRICS_MAX, STYLE_MAX = 1200, 200
# 她唱歌的声音（他 12-03 要的：温柔、甜、害羞、干净、黏人、有点撩）；她写的风格接在后面
VOICE_CAPTION = ("female solo vocal, sweet soft young woman voice, shy and tender, breathy intimate singing, "
                 "clean clear vocals, gentle and a little flirtatious, close-mic")
DEFAULT_STYLE = "温柔的中文流行情歌，钢琴和木吉他，慢一点"


def asset_name(platform: str | None = None) -> str:
    """这台电脑该下哪个 audio.cpp 构建（Vulkan：AMD / NVIDIA / Intel 显卡都能用，没显卡也能用 CPU 跑）。"""
    p = platform or sys.platform
    if p.startswith("win"):
        return f"audio-{ENGINE_TAG}-bin-windows-x64-vulkan.zip"
    if p == "darwin":
        return f"audio-{ENGINE_TAG}-bin-macos-arm64-metal.tar.gz"
    return f"audio-{ENGINE_TAG}-bin-ubuntu-x64-vulkan.tar.gz"


def find_cli(where: Path, depth: int = 5) -> Path | None:
    where = Path(where)
    if not where.is_dir():
        return None
    names = ("audiocpp_cli.exe", "audiocpp_cli")
    for p in sorted(where.rglob("audiocpp_cli*")):
        if p.name in names and p.is_file() and len(p.relative_to(where).parts) <= depth:
            return p
    return None


def is_chinese(text: str) -> bool:
    return len(re.findall(r"[\u4e00-\u9fff]", text or "")) >= 4


def clean_lyrics(text: str) -> str:
    """她写的歌词：去掉 markdown、空行压一压；没写段落标记就当一段主歌。"""
    t = str(text or "").replace("\r", "")
    t = re.sub(r"[*_`#>]+", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()[:LYRICS_MAX]
    if t and not re.search(r"^\s*\[[a-zA-Z][\w -]*\]", t, re.M):
        t = "[verse]\n" + t
    return t


def caption(style: str) -> str:
    s = " ".join(str(style or "").split())[:STYLE_MAX] or DEFAULT_STYLE
    return f"{VOICE_CAPTION}, {s}"


class SingError(RuntimeError):
    pass


class Singer:
    def __init__(self, data_dir: Path, ref: Callable[[], Path | None] | None = None,
                 gpu: Callable[[], tuple[float, str]] | None = None, transport: httpx.BaseTransport | None = None,
                 runner: Callable = subprocess.run, net: netmod.Net | None = None):
        self.root = Path(data_dir) / "singer"
        self.media_dir = Path(data_dir) / "media"
        self.ref = ref or (lambda: None)
        self.gpu = gpu                 # () → (显卡空着多少 GB, 显卡名字)；看不了 = (0, "")
        self.transport = transport
        self.runner = runner
        self.net = net or netmod.NET
        self.job: dict = {}            # 下载进度：{"running", "progress", "error", "done"}
        self.count = 0                 # 唱了几首（agent 看这一句话里唱没唱）
        self.sung: list[str] = []
        self.singing = False
        self._lock = threading.Lock()

    # ---------- 东西在不在 ----------
    @property
    def model_path(self) -> Path:
        return self.root / "models" / MODEL_FILE

    def engine_path(self) -> Path | None:
        return find_cli(self.root / "engine" / ENGINE_TAG)

    def ready(self) -> bool:
        return self.engine_path() is not None and self.model_path.is_file()

    def status(self) -> str:
        """给她看的一句话：能不能唱、不能的话在干嘛。"""
        if self.ready():
            return "能唱"
        j = self.job
        if j.get("running"):
            return "正在准备唱歌要用的东西：" + (j.get("progress") or "开始下载")
        if j.get("error"):
            return "上次准备没成功：" + j["error"]
        return f"还没准备：第一次唱要先下载引擎和唱歌模型（约 {MODEL_GB:.0f} GB，只下一次）"

    # ---------- 准备（后台下载） ----------
    def prepare(self, wait: bool = False) -> None:
        with self._lock:
            if self.job.get("running") or self.ready():
                return
            self.job = {"running": True, "progress": "开始准备", "error": "", "started": time.time()}

        def run() -> None:
            try:
                self._prepare()
                self.job.update(running=False, done=True, progress="准备好了")
            except Exception as e:  # noqa: BLE001
                self.job.update(running=False, error=netmod.explain(e) if isinstance(e, httpx.HTTPError) else str(e)[:300])
                try:
                    from . import diagnostics
                    diagnostics.report("唱歌", "准备没成功：" + self.job["error"], kind="voice")
                except Exception:  # noqa: BLE001
                    pass
        if wait:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="singer-prepare").start()

    def _say(self, text: str) -> None:
        self.job["progress"] = text

    def _github_json(self, url: str) -> dict:
        errs = []
        for u in [url] + [a + url for a in netmod.GH_ACCEL]:
            try:
                r = self.net.get(u, transport=self.transport, timeout=httpx.Timeout(20, connect=8))
                if r.status_code == 200:
                    return r.json()
                errs.append(f"{netmod.host_of(u)} 返回 {r.status_code}")
            except Exception as e:  # noqa: BLE001
                errs.append(f"{netmod.host_of(u)} {type(e).__name__}")
        raise SingError("GitHub 连不上（" + "；".join(errs[:3]) + "）。开着 Clash 就行，不用 TUN")

    def _prepare(self) -> None:
        if self.engine_path() is None:
            self._say("正在查唱歌引擎（audio.cpp）…")
            rel = self._github_json(ENGINE_RELEASE)
            want = asset_name()
            a = next((x for x in rel.get("assets") or [] if x.get("name") == want), None)
            if a is None:
                raise SingError(f"audio.cpp {ENGINE_TAG} 里没有 {want}")
            digest = str(a.get("digest") or "")
            file = self.root / "downloads" / want
            netmod.download(netmod.github_sources(a["browser_download_url"], self.net), file,
                            size=int(a.get("size") or 0), sha256=digest.split(":", 1)[1] if digest.startswith("sha256:") else "",
                            transport=self.transport, progress=lambda t: self._say(t.replace("正在下载", "正在下载唱歌引擎")),
                            name=want)
            tmp = self.root / "engine" / f".{ENGINE_TAG}.part"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True, exist_ok=True)
            if want.endswith(".zip"):
                with zipfile.ZipFile(file) as z:
                    z.extractall(tmp)
            else:
                import tarfile
                with tarfile.open(file, mode="r:gz") as t:
                    t.extractall(tmp)
            file.unlink(missing_ok=True)
            cli = find_cli(tmp)
            if cli is None:
                raise SingError("下载的 audio.cpp 包里没找到 audiocpp_cli")
            if not sys.platform.startswith("win"):
                cli.chmod(0o755)
            dest = self.root / "engine" / ENGINE_TAG
            shutil.rmtree(dest, ignore_errors=True)
            tmp.rename(dest)
        if not self.model_path.is_file():
            size, sha = self._model_info()
            path = f"{MODEL_DIR}/{MODEL_FILE}"
            sources = [netmod.Source("HF 国内镜像", f"{HF_HOSTS[0]}/{MODEL_REPO}/resolve/main/{path}")]
            sources += netmod.sources_for("Hugging Face", f"{HF_HOSTS[1]}/{MODEL_REPO}/resolve/main/{path}", self.net)
            netmod.download(sources, self.model_path, size=size, sha256=sha, transport=self.transport,
                            progress=lambda t: self._say(t.replace("正在下载", "正在下载唱歌模型")), name="ACE-Step 1.5")

    def _model_info(self) -> tuple[int, str]:
        """模型文件多大、sha256（从 Hugging Face 的接口查；查不到就只靠下载时的大小）。"""
        for host in HF_HOSTS:
            try:
                r = self.net.get(f"{host}/api/models/{MODEL_REPO}/tree/main/{MODEL_DIR}", transport=self.transport,
                                 timeout=httpx.Timeout(20, connect=8))
                if r.status_code != 200:
                    continue
                for e in r.json():
                    if str(e.get("path", "")).endswith(MODEL_FILE):
                        lfs = e.get("lfs") or {}
                        return int(lfs.get("size") or e.get("size") or 0), str(lfs.get("oid") or "")
            except Exception:  # noqa: BLE001
                continue
        return 0, ""

    # ---------- 唱 ----------
    def backend(self) -> tuple[str, str]:
        """(后端, 显卡名字)：显卡空着够就用显卡，不够（本机大脑占着）用 CPU。
        按名字选显卡：带核显的电脑 Vulkan 第一个设备可能是核显。"""
        try:
            free, name = self.gpu() if self.gpu is not None else (0.0, "")
        except Exception:  # noqa: BLE001
            free, name = 0.0, ""
        return ("vulkan", str(name or "")) if float(free or 0) >= GPU_NEED_GB else ("cpu", "")

    def command(self, lyrics: str, style: str, seconds: int, seed: int, backend: str, out: Path,
                ref: Path | None, device: str = "") -> list[str]:
        cli = self.engine_path()
        cmd = [str(cli), "--task", "gen", "--family", "ace_step", "--model", str(self.model_path),
               "--backend", backend, "--task-route", "text2music",
               "--text", caption(style), "--lyrics", lyrics, "--language", "zh" if is_chinese(lyrics) else "en",
               "--duration-seconds", str(int(seconds)), "--seed", str(int(seed)),
               "--request-option", "use_cot_caption=false",          # 别让作曲的模型改写风格描述（改成纯音乐就没人声了）
               "--session-option", "ace_step.dit_weight_type=q8_0",
               "--session-option", "ace_step.text_encoder_weight_type=q8_0",
               "--session-option", "ace_step.mem_saver=true",
               "--out", str(out)]
        if ref is not None:
            cmd[-2:-2] = ["--request-option", f"reference_audio={ref}"]
        if backend == "cpu":
            cmd[-2:-2] = ["--threads", str(max(2, (os.cpu_count() or 4) - 2))]
        elif device:
            cmd[-2:-2] = ["--device-name", device]
        return cmd

    def sing(self, lyrics: str, style: str = "", seconds: int | float = SECONDS_DEFAULT) -> dict:
        """唱一首：返回 {"file", "seconds", "backend", "took"}；唱不了抛 SingError（话是给她看的）。"""
        from . import expressive as ex
        words = clean_lyrics(lyrics)
        if len(re.sub(r"\[[^\]]*\]|\s", "", words)) < 4:
            raise SingError("先写歌词（至少一两句）")
        if not self.ready():
            raise SingError(self.status())
        if self.singing:
            raise SingError("正在唱上一首，唱完再唱")
        seconds = max(SECONDS_MIN, min(SECONDS_MAX, int(seconds or SECONDS_DEFAULT)))
        ref = self.ref()
        ref = ref if ref is not None and Path(ref).is_file() else None
        self.media_dir.mkdir(parents=True, exist_ok=True)
        name = ex.new_voice_name()
        out = self.media_dir / (name + ".part.wav")
        log = self.root / "sing.log"
        self.singing = True
        t0 = time.time()
        try:
            first, device = self.backend()
            tried: list[str] = []
            for backend in [first] + (["cpu"] if first != "cpu" else []):
                tried.append(backend)
                cmd = self.command(words, style, seconds, random.randint(1, 2 ** 31 - 1), backend, out, ref,
                                   device if backend != "cpu" else "")
                kw: dict = {}
                if sys.platform.startswith("win"):
                    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if backend == "cpu":
                        flags |= getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)   # 用 CPU 唱时不卡他用电脑
                    kw["creationflags"] = flags
                try:
                    r = self.runner(cmd, capture_output=True, text=True, errors="replace",
                                    timeout=GPU_TIMEOUT if backend != "cpu" else CPU_TIMEOUT, **kw)
                    code, text = r.returncode, (r.stdout or "") + (r.stderr or "")
                except subprocess.TimeoutExpired:
                    code, text = -1, f"{GPU_TIMEOUT if backend != 'cpu' else CPU_TIMEOUT} 秒还没唱完"
                try:
                    log.parent.mkdir(parents=True, exist_ok=True)
                    log.write_text(" ".join(cmd[:4]) + f" … backend={backend}\n" + text[-20000:], encoding="utf-8")
                except OSError:
                    pass
                if code == 0 and out.is_file() and out.stat().st_size > 48000:
                    break
                out.unlink(missing_ok=True)
            else:
                tail = " ".join(text.strip().splitlines()[-3:])[-300:]
                try:
                    from . import diagnostics
                    diagnostics.report("唱歌", f"没唱成（{'、'.join(tried)}）：{tail}", kind="voice")
                except Exception:  # noqa: BLE001
                    pass
                raise SingError(f"没唱成：{tail or '引擎没说原因'}")
            final = self.media_dir / name
            out.replace(final)
            ex.prune_voices(self.media_dir)
            self.count += 1
            self.sung.append(name)
            return {"file": name, "seconds": ex.wav_seconds(final.read_bytes()), "backend": backend,
                    "took": round(time.time() - t0), "same_voice": ref is not None}
        finally:
            self.singing = False


def sing_tool(get: Callable[[], Singer | None]):
    from .tools import Tool

    def run(lyrics: str = "", style: str = "", seconds: int = SECONDS_DEFAULT) -> str:
        s = get()
        if s is None:
            return "现在不能唱（唱歌没设好）"
        if not s.ready():
            s.prepare()
            return (s.status() + "。现在唱不了：照实告诉他在准备、下好了就能唱（别把歌词打出来假装在唱）；"
                    "他之后再让你唱时再调 sing。")
        try:
            got = s.sing(lyrics, style, seconds)
        except SingError as e:
            return str(e)
        how = "显卡" if got["backend"] != "cpu" else "CPU（显卡被本机大脑占着，所以慢）"
        voice = "照着你现在的声音唱的" if got["same_voice"] else "没找到你声音的参考录音，用的是模型自己的女声"
        return (f"唱好了：{got['file']}（{got['seconds']} 秒，用{how}唱了 {got['took']} 秒，{voice}）。"
                f"在回答里单独写一行【歌：{got['file']}】发给他（不用再把歌词打一遍）。"
                "曲子是现编的：唱的是别人的歌就照实说是原歌词配新曲子，不是原唱的调。")

    return Tool(
        name="sing",
        description=(
            "真的唱一首歌（本机的 ACE-Step 模型按歌词作曲、用你的声音唱，带伴奏）。他让你唱歌、点歌、哄他睡觉想唱给他听时用；"
            "别把歌词打出来假装在唱。lyrics 写要唱的歌词（中文英文都行，一行一句；可以用 [verse] [chorus] 标主歌、副歌），"
            "唱别人的歌就写那首的歌词——但曲子是模型现编的，不是原唱的调，要照实告诉他。"
            "style 用一句话写曲风和情绪（例如“慢一点的钢琴情歌，甜甜的、有点害羞”），不用写声音。"
            "唱一首显卡空着时一分钟上下，显卡被占着用 CPU 要几分钟。第一次用要先在后台下载约 10 GB 的模型。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "lyrics": {"type": "string", "description": "歌词，一行一句"},
                "style": {"type": "string", "description": "曲风和情绪，一句话（可以不填）"},
                "seconds": {"type": "integer", "description": f"唱多长（秒），{SECONDS_MIN}～{SECONDS_MAX}，默认 {SECONDS_DEFAULT}"},
            },
            "required": ["lyrics"],
        },
        fn=run,
        read_only=True,
        timeout=CPU_TIMEOUT * 2 + 60,
    )

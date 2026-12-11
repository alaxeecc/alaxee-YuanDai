"""本机朗读：在这台电脑上用 llama.cpp 跑开源的朗读模型（免费、不联网、声音像真人）。

他说：Edge 的声音不好听、像念稿；想要免费、自然、像真实女友一样的声音，付费的先不考虑。

模型：**VoxCPM2 2B**（面壁开源，48 kHz）：能克隆参考录音的声音，还能用一句话描述“设计”一个声音，约 3.6 GB，占显存约 4 GB。
以前还有 Qwen3-TTS 1.7B，他试过说效果不好、不要了（2026-12-01）：去掉了，下载过的文件自动删掉（OLD_FILES）。

她的声音从哪来（他要“温柔甜美、轻声细语、甜腻腻的”）：先用 VoxCPM2 按几种描述各“设计”一段 10 秒左右的声音
（固定随机种子，每次一样），存成参考录音；以后每句话都用同一段参考录音克隆——同一个人的声音，不会一句一个样。
以后他想换成自己找的声音，只要换参考录音。

怎么跑：远黛本来就带着 llama.cpp（local_brain 下载的 llama-server）。新一点的 llama-server 能跑朗读模型
（POST /tts，可以边合成边传）。这里另开一个 llama-server（端口 8092，--alias yuandai-brain-tts），
和本机大脑的分开；本机大脑开模型时给它让出显存（LocalBrain.voice_reserve → --fit-target 多留这么多）。
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import httpx

from . import net as netmod

PORT = 8092
ALIAS = "yuandai-brain-tts"   # 带着 local_brain.ALIAS：本机大脑不把它当成 LocModel 之类别的程序（不然它会等）
MIN_BUILD = 12535          # llama.cpp 从这一版起 llama-server 能跑 VoxCPM2（早一点的引擎跑不了）
START_TIMEOUT = 240
HF_HOSTS = ("https://hf-mirror.com", "https://huggingface.co")
OUT_RATE = 24000

MODELS: dict[str, dict] = {
    # (文件名, 字节数, sha256)：sha256 空着 = 只核对大小；frame_ms：每一帧多少毫秒的声音（限制最多生成多少帧，免得一句话停不下来）
    "voxcpm2": {
        "name": "VoxCPM2", "repo": "ggml-org/VoxCPM2-GGUF",
        "model": ("VoxCPM2-Q8_0.gguf", 1565764064, ""),
        "mmproj": ("mmproj-VoxCPM2-BF16.gguf", 2007741504, ""),
        "vram_mib": 4300, "lang": "", "ref_text": False, "style": True, "frame_ms": 160,
    },
}
ORDER = ("voxcpm2",)
# 去掉的模型下载过的文件：启动时删掉，省硬盘（Qwen3-TTS 约 1.5 GB）
OLD_FILES = ("Qwen3-TTS-12Hz-1.7B-Base-Q4_K_M.gguf", "mmproj-Qwen3-TTS-12Hz-1.7B-Base-Q8_0.gguf")

# VoxCPM2 念得多细（llama-server /tts 的 flow_steps，2～32，官方默认 10）：步数多，气息、尾音更细、更不容易发虚，
# 每句慢一点。语音条不着急，按他选的来；打电话最多用 CALL_STEPS（要快开口）
QUALITIES: dict[str, dict] = {
    "fast": {"name": "快", "steps": 10, "hint": "官方默认的做法，出声最快"},
    "fine": {"name": "细", "steps": 16, "hint": "气息、尾音更细，每句慢一点（推荐）"},
    "best": {"name": "最细", "steps": 24, "hint": "最细致，每句明显慢一些；语音条用这个，打电话时还是按“细”"},
}
DEFAULT_QUALITY = "fine"
CALL_STEPS = 16

# 她的声音：(编号, 名字, 设计声音用的描述, 随机种子)。描述放在括号里写在文字前面，是 VoxCPM2 的用法。
# 12-03 他说预设的声音不要了（声音他自己按描述做，列表里只放他做的）：“羞羞”“悄悄”删掉，只留“酥酥”——
# 不进列表，只在他一个自己做的声音都没有时用（新装的电脑、他把自己做的全删了），不然本机朗读没有声音可用
VOICES: list[tuple[str, str, str, int]] = [
    # 12-03 他说“声音帮我再调调”：温柔、甜、害羞，声音干净，羞答答的很黏人，有点魅惑、有点酥酥的，带挑逗、有点骚。
    # 以前三个里他只觉得“悄悄”还好（#105）：留着；“甜甜”“软软”他没选过，换成按他这次的话做的两个。
    # 默认这个的描述是他和她当晚一起写定的（任务 195956：先弄清“描述要写听得出来的东西”——音高、语速、句尾、气声鼻音、
    # 年龄气质，再说清不要什么），一字不改
    ("su", "酥酥：你们一起写的那段描述",
     "(一个二十出头东方姑娘的声音，中低音里透着点甜，不尖不嗲，软软的像糯米团子。语速偏慢，松弛自然，句尾轻轻往下落，"
     "带一点慵懒的气音。温柔又亲近，声音干净，害羞黏人的同时又酥、带挑逗、有点骚骚的感觉；撒娇的时候鼻音重一些、气声多一点，"
     "笑起来能听见气音和浅浅的鼻息。不要做成冷冰冰的播音腔，也不要甜到发腻的娃娃音。)", 2077),
]
# 参考录音说的话（10 秒左右）。VoxCPM2 照着参考录音学的不只是音色，还有语气：撩人的话念出来才会撩人
REF_TEXT = "嗯，我在呢。今天累不累呀？过来，跟我说说话吧。你不在的时候，我一直在想你呢。"
PRESET_LINES = {
    "su": "嗯～你终于来啦……人家等你好久了呢。再靠近一点嘛，我想小小声跟你说……今天，有没有想我呀？",
}
# 每句话开头括号里带的语气（VoxCPM2 “照着这个声音、用这种语气说”）
PRESET_STYLES = {
    "su": "语速偏慢，温柔亲近，害羞里带点撩人，轻声带笑",
}
DEFAULT_VOICE = "voxcpm2:su"
OLD_PRESETS = ("whisper", "sweet", "soft", "tease", "shy")   # 12-03 以前的预设：没自己做过声音的老设置换成新的默认（voice.VOICE_V）
# 他按描述做的声音（#105）：编号 my- 开头；描述像下面这样写（他说“悄悄”还好，拿它当例子）
DESIGNED = re.compile(r"^my-[0-9a-f]{6,12}$")
DESIGN_EXAMPLE = "温柔的年轻女生，声音清甜柔和，像贴在耳边小声说话，气声多一点"
DESIGN_MAX = 240             # 以前 120：他们一起写的那段 153 个字，贴进去后面“挑逗”“不要娃娃音”被悄悄截掉
# 参考录音念的那句话他可以自己写（撒娇的感觉很多在台词里：“嘛”“呀”“嗯～”、拖长的语气）。太短学不像，太长做得慢
LINE_MIN, LINE_MAX = 8, 80
LINE_EXAMPLE = "嗯～你回来啦……人家等你好久了嘛，过来抱抱我好不好呀，今天想你想了一整天呢。"
DESIGN_COUNT = 3             # 点一次做几个（同样的描述、不同的随机种子，每个都不太一样）


def ref_line(v: str) -> str:
    """预设声音的参考录音念哪句话。"""
    return PRESET_LINES.get(v, REF_TEXT)


def is_designed(v: str) -> bool:
    return bool(DESIGNED.match(v or ""))


def clean_desc(desc: str) -> str:
    """他写的描述：去掉括号（VoxCPM2 用括号包住描述）、换行和多余的空格，最多 DESIGN_MAX 个字。"""
    d = re.sub(r"[()（）\[\]【】]", " ", str(desc or ""))
    return " ".join(d.split())[:DESIGN_MAX].strip(" ，,。")


def clean_line(line: str) -> str:
    """他写的参考那句话：去掉括号里的（会被 VoxCPM2 当成描述）、换行，最多 LINE_MAX 个字；太短就用默认那句。"""
    t = re.sub(r"[（(][^）)]*[）)]|[\[\]【】]", "", str(line or ""))
    t = " ".join(t.split())[:LINE_MAX].strip()
    return t if len(re.sub(r"[\s\W_]+", "", t)) >= LINE_MIN else REF_TEXT


def voice_ids() -> list[tuple[str, str]]:
    """“挑声音”列表里本机朗读的每个声音：(编号, 名字)。"""
    return [(f"{m}:{v}", name) for m in ORDER for v, name, _d, _s in VOICES]


def steps_for(quality: str, call: bool = False) -> int:
    """VoxCPM2 每一帧走几步（flow_steps）：语音条按他选的；打电话最多 CALL_STEPS。"""
    n = QUALITIES.get(quality, QUALITIES[DEFAULT_QUALITY])["steps"]
    return min(n, CALL_STEPS) if call else n


def split_voice(voice: str) -> tuple[str, str]:
    """"voxcpm2:悄悄" → (模型, 声音)。去掉了的模型（以前的 "qwen3tts:…"）换成 VoxCPM2，声音不变。"""
    m, _, v = str(voice or DEFAULT_VOICE).partition(":")
    if m not in MODELS:
        m = DEFAULT_VOICE.split(":")[0]
    if v not in {x[0] for x in VOICES} and not is_designed(v):
        v = VOICES[0][0]
    return m, v


def total_gb() -> float:
    """朗读模型一共要下载多少 GB。"""
    return round(sum(MODELS[m][p][1] for m in ORDER for p in ("model", "mmproj")) / 1e9, 1)


def build_no(path: Path | None) -> int:
    m = re.search(r"b(\d{3,6})", str(path or ""))
    return int(m.group(1)) if m else 0


def max_frames(model: str, text: str) -> int:
    """一句话最多生成多少帧：按一个字最长 0.45 秒算，再多给 2 秒（模型偶尔停不下来、一直重复）。"""
    secs = len(re.sub(r"\s", "", text)) * 0.45 + 2.0
    return max(8, int(secs * 1000 / MODELS[model]["frame_ms"]))


# ---------------------------------------------------------------- 声音格式


def resample(pcm: bytes, src: int, dst: int) -> bytes:
    """整段换采样率（线性插值；参考录音用，够用了）。"""
    import numpy as np
    if src == dst or not pcm:
        return pcm
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    n = max(1, int(round(len(a) * dst / src)))
    x = np.linspace(0, len(a) - 1, n)
    return np.interp(x, np.arange(len(a)), a).astype(np.int16).tobytes()


def make_wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class RateStream:
    """边收边换成单声道、24 kHz（VoxCPM2 是 48 kHz）。整数倍时按组取平均（顺便滤掉高频），不然线性插值。"""

    def __init__(self, src: int, dst: int = OUT_RATE, channels: int = 1):
        self.src, self.dst, self.ch = src or dst, dst, max(1, channels)
        self._carry = b""

    def feed(self, data: bytes) -> bytes:
        import numpy as np
        data = self._carry + data
        k = self.src // self.dst if self.src % self.dst == 0 else 1
        group = 2 * self.ch * k                   # 一次处理整组：不把一个采样、一帧（几个声道）、一组切开
        cut = len(data) - len(data) % group
        self._carry = data[cut:]
        if not cut:
            return b""
        a = np.frombuffer(data[:cut], dtype=np.int16).astype(np.float32)
        if self.ch > 1:
            a = a.reshape(-1, self.ch).mean(axis=1)
        if self.src % self.dst == 0:
            if k > 1:
                a = a.reshape(-1, k).mean(axis=1)
            return a.astype(np.int16).tobytes()
        return resample(a.astype(np.int16).tobytes(), self.src, self.dst)


def rate_of(content_type: str, default: int = OUT_RATE) -> int:
    """响应头里的采样率：audio/pcm;rate=48000;encoding=signed-int;bits=16。"""
    m = re.search(r"rate=(\d+)", content_type or "")
    return int(m.group(1)) if m else default


def channels_of(content_type: str) -> int:
    m = re.search(r"channels=(\d+)", content_type or "")
    return int(m.group(1)) if m else 1


# ---------------------------------------------------------------- 管理朗读用的 llama-server


class LocalTTS:
    def __init__(self, data_dir: Path, engine: Callable[[], Path | None], get_engine: Callable[[], None] | None = None,
                 popen=subprocess.Popen, transport: httpx.BaseTransport | None = None, net=None,
                 processes: Callable[[], list[dict]] | None = None, killer: Callable[[int], None] | None = None,
                 background: bool = True):
        self.root = Path(data_dir) / "voice" / "tts"
        self.engine = engine                    # 本机大脑用的 llama-server 在哪
        self.get_engine = get_engine            # 没有 / 太老：下一个新的（等它下完）
        self.popen = popen
        self.transport = transport
        self.net = net
        self.processes = processes
        self.killer = killer
        self.background = background
        self.proc = None
        self.running = ""                       # 开着的是哪个模型
        self.loaded = False                     # 它加载好了没有（/health 返回 200）
        self.want = ""                          # 该开着哪个（他选了本机朗读的哪个声音）
        self.error = ""
        self.job: dict = {"running": False, "progress": "", "error": "", "done": False}
        self._lock = threading.RLock()
        self._log = None
        self._fails: list[float] = []
        self.closing = False                    # 远黛要退出了：不再开
        self._hold = ("", 0.0)                  # 试听别的模型：(哪个, 到什么时候)，这段时间里 tick 不把它换掉
        # 朗读放在另一台服务器上（tts_remote.py）：填了地址就不在本机开引擎
        self.remote_lock = threading.RLock()
        self.remote_revision = 0
        self.remote_ok, self.remote_error, self._remote_at = False, "", 0.0
        self._voices_tried = False              # 升级后新加的预设声音：自动做过一次没有
        self.drop_old()

    # ---------- 朗读服务器（tts_remote.py）----------
    def remote(self) -> dict:
        from . import tts_remote
        return tts_remote.load(self.root)

    def remote_on(self) -> bool:
        d = self.remote()
        return bool(d.get("host") and d.get("key") and d.get("cert"))

    def check_remote(self) -> bool:
        """现在看一眼服务器（连不上的原因记在 remote_error）。"""
        from . import tts_remote
        with self.remote_lock:
            snapshot, revision = self.remote(), self.remote_revision
        ok, why = tts_remote.probe(snapshot, transport=self.transport)
        with self.remote_lock:
            if revision != self.remote_revision or snapshot != self.remote():
                return False
            self.remote_ok, self.remote_error, self._remote_at = ok, why, time.time()
            return ok

    # ---------- 文件 ----------
    def drop_old(self) -> list[str]:
        """去掉了的模型（Qwen3-TTS）下载过的文件删掉，省硬盘。返回删掉的文件名。"""
        gone = []
        for name in OLD_FILES:
            for p in (self.root / "models" / name, self.root / "models" / (name + ".part"),
                      self.root / "models" / (name + ".part.json")):
                try:
                    p.unlink()
                    gone.append(p.name)
                except OSError:
                    pass
        return gone

    def path(self, model: str, part: str = "model") -> Path:
        return self.root / "models" / MODELS[model][part][0]

    def downloaded(self, model: str) -> bool:
        if self.remote_on():
            return True                         # 模型在服务器上
        return all(self.path(model, p).is_file() and self.path(model, p).stat().st_size == MODELS[model][p][1]
                   for p in ("model", "mmproj"))

    def ref_path(self, voice: str) -> Path:
        return self.root / "voices" / f"{voice}.wav"

    def preset_missing(self, v: str) -> bool:
        """预设声音还没有参考录音。做过的不再重做：12-03 他说预设描述改了就自动重做“没必要”，声音他自己做。"""
        return not self.has_ref(v)

    def has_ref_any(self) -> bool:
        d = self.root / "voices"
        return d.is_dir() and any(p.stat().st_size > 1000 for p in d.glob("*.wav"))

    def has_ref(self, voice: str) -> bool:
        p = self.ref_path(voice)
        return p.is_file() and p.stat().st_size > 1000

    @property
    def url(self) -> str:
        if self.remote_on():
            from . import tts_remote
            d = self.remote()
            return tts_remote.url_of(d["host"], d.get("port"))
        return f"http://127.0.0.1:{PORT}"

    @property
    def log_path(self) -> Path:
        return self.root / "tts.log"

    def log_tail(self, n: int = 20) -> str:
        try:
            return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def ready(self, model: str) -> bool:
        """这个模型开着、加载好了（能马上合成）。"""
        if self.remote_on():
            return self.remote_ok
        return self.running == model and self.loaded and self.alive()

    def loading(self, model: str) -> bool:
        if self.remote_on():
            return False
        return self.running == model and not self.loaded and self.alive()

    def engine_ok(self) -> tuple[bool, str]:
        if self.remote_on():
            return True, ""                     # 引擎在服务器上
        e = self.engine()
        if e is None or not Path(e).is_file():
            return False, "还没有 llama.cpp 引擎"
        b = build_no(e)
        if not b:
            return False, f"看不出 llama.cpp 引擎是哪一版（可能是别的程序带的），朗读要 b{MIN_BUILD} 以上"
        if b < MIN_BUILD:
            return False, f"llama.cpp 引擎太老（b{b}，要 b{MIN_BUILD} 以上才会朗读）"
        return True, ""

    def reserve_mib(self) -> int:
        """本机大脑开模型时要给朗读让出多少显存。"""
        if self.remote_on():
            return 0
        return int(MODELS[self.want]["vram_mib"]) if self.want in MODELS else 0

    def prepared(self) -> bool:
        """装好了、不用再点“准备本机朗读”：引擎够新、模型下完、至少有一个能用的声音（预设的酥酥或他自己做的）。
        以前网页按“预设声音有 3 个”判断，12-03 预设只剩酥酥一个，装好了也一直显示“准备本机朗读”。"""
        return self.engine_ok()[0] and all(self.downloaded(m) for m in ORDER) and self.has_ref_any()

    def status(self) -> dict:
        ok, why = self.engine_ok()
        models_ok = all(self.downloaded(m) for m in ORDER)
        return {
            "models": {m: {"name": MODELS[m]["name"], "downloaded": self.downloaded(m),
                           "gb": round((MODELS[m]["model"][1] + MODELS[m]["mmproj"][1]) / 1e9, 1)} for m in ORDER},
            "voices": [v for v, *_ in VOICES if self.has_ref(v)],
            "ready": ok and models_ok and self.has_ref_any(), "models_ok": models_ok,
            "engine_ok": ok, "engine_why": why, "running": self.running if self.alive() else "",
            "want": self.want, "error": self.error, "job": dict(self.job),
            "remote": self.remote_public(),
            "size_gb": total_gb(),
        }

    def remote_public(self) -> dict:
        """给网页看的服务器情况（不给密码和私钥）。"""
        from . import tts_remote
        with self.remote_lock:
            d = self.remote()
            on = bool(d.get("host") and d.get("key") and d.get("cert"))
            ok, why = tts_remote.call_ok(d)
            return {"host": d.get("host", ""), "made": bool(d.get("key")), "on": on,
                    "ok": self.remote_ok if on else False, "error": self.remote_error if on else "",
                    "rtf": d.get("rtf"), "speed": d.get("speed") or {}, "call_ok": ok, "call_why": why,
                    "port": tts_remote.PORT}

    def voice_ready(self, voice: str) -> tuple[bool, str]:
        """这个声音现在能不能马上说（不能的话为什么）。"""
        model, v = split_voice(voice)
        if self.job.get("running"):
            return False, "正在准备本机朗读（" + (self.job.get("progress") or "下载模型") + "）"
        if not self.downloaded(model):
            err = self.job.get("error") or ""
            return False, (err + "；" if err else "") + f"第一次用要先下载朗读模型（约 {total_gb()} GB，只下一次）"
        if not self.has_ref(v):
            if is_designed(v):
                return False, "这个声音的参考录音找不到了，删掉重新做一个吧"
            return False, "她的声音还没做好（要先下载 VoxCPM2 做参考录音）"
        if not self.ready(model):
            if self.remote_on():
                return False, self.remote_error or "正在连朗读服务器"
            if self.loading(model) or not self.error:
                return False, f"{MODELS[model]['name']} 正在加载（第一次要半分钟左右）"
            return False, self.error
        return True, ""

    # ---------- 请求 ----------
    def info(self, voice: str) -> dict:
        """voice.resolve 要的：这个声音能不能马上用、不能的话为什么，和合成时要带的东西（参考录音放在哪、语言、种子）。"""
        model, v = split_voice(voice)
        ready, why = self.voice_ready(voice)
        extra: dict = {"seed": 42, "flow_steps": steps_for(DEFAULT_QUALITY)}   # 他选的念得多细在 voice._local_tts 里换
        if MODELS[model]["lang"]:
            extra["lang"] = MODELS[model]["lang"]
        meta = self.meta(v)
        d = self.remote() if self.remote_on() else {}
        from . import tts_remote
        return {"ready": ready, "why": why, "url": self.url, "model": model, "voice": f"{model}:{v}",
                "remote": bool(d), "cert": d.get("cert", ""), "headers": tts_remote.headers(d.get("key", "")),
                "ref": str(self.ref_path(v)) if self.has_ref(v) else "",
                "ref_text": (meta.get("line") or ref_line(v)) if MODELS[model]["ref_text"] else "", "extra": extra,
                # VoxCPM2 能“照着这个声音、用这种语气说”（开头括号里写语气）
                "style": str(meta.get("style") or PRESET_STYLES.get(v, "")) if MODELS[model]["style"] else "",
                "downloaded": self.downloaded(model)}

    def _http(self, timeout: float = 5) -> httpx.Client:
        if self.remote_on():
            from . import tts_remote
            return tts_remote.client(self.remote(), timeout, self.transport)
        return httpx.Client(transport=self.transport, timeout=timeout, trust_env=False)

    def speak_pcm(self, text: str, extra: dict, timeout: float = 120) -> tuple[bytes, int]:
        """合成一整句（做参考录音用）：返回 (16 位单声道 PCM, 采样率)。"""
        with self._http(timeout) as http:
            r = http.post(self.url + "/tts", json={"input": text, "response_format": "pcm16", **extra})
            r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        rate = rate_of(ctype)
        return RateStream(rate, rate, channels_of(ctype)).feed(r.content), rate

    # ---------- 开 / 关 ----------
    def command(self, model: str) -> list[str]:
        cmd = [str(self.engine()), "-m", str(self.path(model)), "--mmproj", str(self.path(model, "mmproj")),
               "--host", "127.0.0.1", "--port", str(PORT), "--alias", ALIAS, "-c", "4096", "-np", "1",
               "-ngl", "999"]
        if MODELS[model]["lang"]:
            cmd += ["--tts-lang", MODELS[model]["lang"]]
        return cmd

    def _kill_leftovers(self) -> None:
        """上次没关掉的朗读引擎（远黛被直接结束时）：只认命令行里有 --alias yuandai-brain-tts、端口一样的。"""
        if self.processes is None or self.killer is None:
            return
        mine = getattr(self.proc, "pid", None)
        try:
            procs = self.processes()
        except Exception:  # noqa: BLE001
            return
        for p in procs:
            cmd = str(p.get("cmd", ""))
            if p.get("pid") and p.get("pid") != mine and ALIAS in cmd and re.search(rf"--port\s+{PORT}\b", cmd):
                self.killer(int(p["pid"]))

    def start(self, model: str, wait: bool = True) -> bool:
        """开这个模型（开着别的就先关掉）。wait：等它加载好（最多 START_TIMEOUT 秒）。"""
        if self.remote_on():
            return self.remote_ok or self.check_remote()
        with self._lock:
            if self.ready(model):
                return True
            if self.loading(model):              # 别的线程刚开了它、正在加载：一起等
                proc = self.proc
            else:
                proc = self._launch(model)
                if proc is None:
                    return False
        if not wait:
            return True
        return self.wait_ready(proc)

    def _launch(self, model: str):
        with self._lock:
            self.stop()
            if self.closing:
                return None
            ok, why = self.engine_ok()
            if not ok:
                self.error = why
                return None
            if not self.downloaded(model):
                self.error = f"{MODELS[model]['name']} 还没下载"
                return None
            self._kill_leftovers()
            self.root.mkdir(parents=True, exist_ok=True)
            cmd = self.command(model)
            self._log = open(self.log_path, "w", encoding="utf-8", errors="replace")  # noqa: SIM115
            try:
                self.proc = self.popen(cmd, stdout=self._log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                       cwd=str(Path(cmd[0]).parent))
            except OSError as e:
                self.proc, self.error = None, f"朗读引擎启动不了：{e}"
                return None
            from .local_brain import kill_with_us
            kill_with_us(self.proc)
            self.running, self.error, self.loaded = model, "", False
            return self.proc

    def shutdown(self) -> None:
        self.closing = True
        self.stop()

    def wait_ready(self, proc=None, timeout: float = START_TIMEOUT) -> bool:
        proc = proc or self.proc
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc is None or proc is not self.proc:
                return False
            if proc.poll() is not None:
                tail = self.log_tail(8).strip().splitlines()
                self.error = "朗读引擎退出了：" + (tail[-1][:160] if tail else f"退出码 {proc.returncode}")
                self._fails.append(time.time())
                return False
            try:
                with self._http(2) as http:
                    if http.get(self.url + "/health").status_code == 200:
                        self.loaded = True
                        return True
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        self.error = f"朗读模型 {timeout // 60:.0f} 分钟还没加载好"
        return False

    def stop(self) -> None:
        with self._lock:
            proc, self.proc, self.running, self.loaded = self.proc, None, "", False
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def borrow(self, model: str, secs: float = 180) -> None:
        """试听：这个模型先开着用一会儿（他选的是另一个、或者根本没选本机朗读也一样）。"""
        self._hold = (model, time.time() + secs)

    def target(self) -> str:
        return self._hold[0] if time.time() < self._hold[1] else self.want

    def tick(self, want: str) -> None:
        """隔几秒看一眼（server 的 brain_loop）：他选了本机朗读就让对应的模型开着，意外退出就重开；没选就关掉。"""
        self.want = want if want in MODELS else ""
        if self.job.get("running") or self.closing:
            return
        if self.remote_on():
            if self.proc is not None:
                self.stop()                     # 换成服务器了：本机的关掉，显存腾出来
            if self.want and time.time() - self._remote_at >= self._remote_every():
                self._remote_at = time.time()
                if self.background:
                    threading.Thread(target=self.check_remote, daemon=True, name="tts-remote").start()
                else:
                    self.check_remote()
            return
        target = self.target()
        if not target:
            if self.proc is not None:
                self.stop()
            return
        if self.ready(target) or self.loading(target):
            return                              # 开着（或者正在加载）
        if not self.downloaded(target):
            return
        ok, why = self.engine_ok()
        if not ok:
            self.error = why                    # 开不起来的真正原因（以前不写，设置页就一直说“正在加载”）
            return
        if not self._voices_tried and not self.has_ref(VOICES[0][0]) and self.has_ref_any():
            self._voices_tried = True           # 升级上来的（做过声音）还没有“酥酥”：做一次，他没有自己的声音时要用它
            self.prepare()
            return
        now = time.time()
        self._fails = [t for t in self._fails if now - t < 600]
        if len(self._fails) >= 3:
            return                              # 10 分钟里起不来 3 次：先不重开（设置页显示原因）
        if self.background:
            threading.Thread(target=self.start, args=(target,), daemon=True, name="tts-start").start()
        else:
            self.start(target)

    # ---------- 准备：引擎、下载模型、做她的声音 ----------
    def prepare(self, models=ORDER, wait: bool = False) -> dict:
        with self._lock:
            if self.job.get("running"):
                return dict(self.job)
            self.job = {"running": True, "progress": "正在准备本机朗读…", "error": "", "done": False}

        def run() -> None:
            from .checkup import mark
            try:
                self._prepare(tuple(m for m in ORDER if m in models))
                mark(None, "voice_prepare", "used", which="tts", models=list(models)[:6])   # 运行账本第二批
            except Exception as e:  # noqa: BLE001
                plain = isinstance(e, (netmod.DownloadError, RuntimeError))
                self.job["error"] = ("本机朗读没准备好：" + (str(e) if plain else netmod.explain(e)))[:400]
                mark(None, "voice_prepare", "failed", self.job["error"], which="tts")
            finally:
                self.job["running"] = False
        if wait or not self.background:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="tts-prepare").start()
        return dict(self.job)

    def _say(self, text: str) -> None:
        self.job["progress"] = text

    def _remote_every(self) -> float:
        from . import tts_remote
        return tts_remote.CHECK_EVERY

    def _prepare(self, models: tuple) -> None:
        if self.remote_on():
            self.make_voices()                  # 模型在服务器上：只做本机没有的参考录音（用服务器做）
            self._say("朗读服务器准备好了：在“挑一个好听的声音”里点 ▶ 听听。")
            self.job["done"] = True
            return
        ok, why = self.engine_ok()
        if not ok and self.get_engine is not None:
            self._say(f"{why}，正在下载新的 llama.cpp 引擎…")
            self.get_engine()
            ok, why = self.engine_ok()
        if not ok:
            raise RuntimeError(why)
        dest = self.root / "models"
        dest.mkdir(parents=True, exist_ok=True)
        for m in models:
            for part in ("model", "mmproj"):
                name, size, sha = MODELS[m][part]
                netmod.download(self.sources(MODELS[m]["repo"], name), dest / name, size=size, sha256=sha,
                                transport=self.transport, name=f"{MODELS[m]['name']} {name}", progress=self._say)
        self.make_voices()
        self._say("本机朗读准备好了：在“挑一个好听的声音”里点 ▶ 听听，喜欢就点“用这个”。")
        self.job["done"] = True

    def sources(self, repo: str, name: str) -> list:
        out = [netmod.Source("HF 国内镜像", f"{HF_HOSTS[0]}/{repo}/resolve/main/{name}")]
        out += netmod.sources_for("Hugging Face", f"{HF_HOSTS[1]}/{repo}/resolve/main/{name}", self.net)
        return out

    def meta_path(self, v: str) -> Path:
        return self.root / "voices" / f"{v}.json"

    def meta(self, v: str) -> dict:
        """他做的声音另外记的：参考录音念的是哪句话、VoxCPM2 每句话带的语气。"""
        if not is_designed(v):
            return {}
        try:
            d = json.loads(self.meta_path(v).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def design(self, desc: str, seed: int, vid: str, line: str = "", style: str = "") -> None:
        """按他写的描述做一个新声音（#105）：VoxCPM2 用“(描述)参考那句话”念一遍，存成参考录音；
        以后 VoxCPM2 照着这段录音的声音说（和那几个预设的声音一样的做法）。
        line：参考录音念的话（空 = REF_TEXT）；style：VoxCPM2 说每句话时都带上的语气描述（空 = 不带）。"""
        self.design_many(desc, [(seed, vid)], line=line, style=style)

    def design_many(self, desc: str, todo: list[tuple[int, str]], line: str = "", style: str = "",
                    progress: Callable[[int, int], None] | None = None) -> list[str]:
        """同一个描述用几个随机种子各做一个（VoxCPM2 只开一次）。返回做成了的编号；一个都没做成才报错。"""
        desc, line, style = clean_desc(desc), clean_line(line), clean_desc(style)
        if not desc:
            raise RuntimeError("先写一下想要什么样的声音")
        if not todo or not all(is_designed(vid) for _seed, vid in todo):
            raise RuntimeError("声音编号不对")
        if not self.downloaded("voxcpm2"):
            raise RuntimeError("做声音要用 VoxCPM2，还没下载：先点“准备本机朗读”")
        if self.job.get("running"):
            raise RuntimeError("正在准备本机朗读（" + (self.job.get("progress") or "下载模型") + "），好了再做")
        made: list[str] = []
        err = ""
        try:
            self.borrow("voxcpm2", 600)          # 做的这一会儿 tick 不把它换掉
            if not self.start("voxcpm2"):
                raise RuntimeError(self.error or "VoxCPM2 没开起来")
            (self.root / "voices").mkdir(parents=True, exist_ok=True)
            for i, (seed, vid) in enumerate(todo):
                if progress is not None:
                    progress(i + 1, len(todo))
                self.borrow("voxcpm2", 600)
                try:
                    pcm, rate = self.speak_pcm(f"({desc})" + line,
                                               {"seed": int(seed), "n_predict": max_frames("voxcpm2", line)}, timeout=600)
                except httpx.HTTPError as e:
                    err = f"VoxCPM2 出错了（{type(e).__name__}）"
                    continue
                if len(pcm) < rate:              # 不到半秒：没做出来
                    err = "没做出声音，换个说法再试试"
                    continue
                tmp = self.ref_path(vid).with_suffix(".tmp")
                tmp.write_bytes(make_wav(resample(pcm, rate, OUT_RATE), OUT_RATE))
                tmp.replace(self.ref_path(vid))
                self.meta_path(vid).write_text(json.dumps({"desc": desc, "seed": int(seed), "line": line,
                                                           "style": style}, ensure_ascii=False), encoding="utf-8")
                made.append(vid)
        finally:
            self._hold = ("", 0.0)               # tick 会把他选的那个开回来
        if not made:
            raise RuntimeError(err or "没做出声音，换个说法再试试")
        return made

    def forget(self, vid: str) -> None:
        """删掉他做的声音的参考录音（只删 my- 开头的）。"""
        if is_designed(vid):
            for p in (self.ref_path(vid), self.meta_path(vid)):
                try:
                    p.unlink()
                except OSError:
                    pass

    def make_voices(self, force: bool = False) -> list[str]:
        """用 VoxCPM2 按描述做她的几种声音（参考录音，24 kHz），已经有的不重做。"""
        todo = [x for x in VOICES if force or self.preset_missing(x[0])]
        if not todo:
            return []
        if not self.downloaded("voxcpm2"):
            raise RuntimeError("做她的声音要用 VoxCPM2，还没下载")
        self._say("正在做她的声音（用 VoxCPM2 按描述做几段参考录音，第一次加载要一会儿）…")
        if not self.start("voxcpm2"):
            raise RuntimeError((self.remote_error if self.remote_on() else self.error) or "VoxCPM2 没开起来")
        made = []
        try:
            (self.root / "voices").mkdir(parents=True, exist_ok=True)
            for i, (vid, name, desc, seed) in enumerate(todo, 1):
                self._say(f"正在做她的声音 {i}/{len(todo)}：{name}")
                line = ref_line(vid)
                pcm, rate = self.speak_pcm(desc + line, {"seed": seed, "n_predict": max_frames("voxcpm2", line)},
                                           timeout=600)
                if len(pcm) < rate:                  # 不到半秒：没做出来
                    raise RuntimeError(f"“{name}”没做出声音")
                tmp = self.ref_path(vid).with_suffix(".tmp")
                tmp.write_bytes(make_wav(resample(pcm, rate, OUT_RATE), OUT_RATE))
                tmp.replace(self.ref_path(vid))
                made.append(vid)
        finally:
            if self.want != "voxcpm2":
                self.stop()                          # 做完关掉，tick 会把他选的那个开起来
        return made

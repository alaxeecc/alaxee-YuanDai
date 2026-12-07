"""本机语音识别：SenseVoice-Small（阿里开源，中文、英文、粤语、日语、韩语），用 sherpa-onnx 在 CPU 上跑。

为什么用它：
- 免费、不联网、不要 Key；声音不出这台电脑。
- 快：SenseVoice 是“非自回归”模型，一段话一次算完（不像 Whisper 一个字一个字往外吐），
  普通电脑 CPU 上识别 5 秒的话大约几十到一两百毫秒——比把录音传到云端再等结果回来还快。
- 不占显卡：显卡留给本地大模型。

模型文件（int8 量化，约 240 MB）第一次用的时候下载到 data/voice/sensevoice/（不进自动备份，丢了重新下就行）。
下载地址：HF 国内镜像、Hugging Face 官方（直连 / 走代理），一起比速度，下完核对 sha256。
"""
from __future__ import annotations

import importlib.util
import io
import os
import tempfile
import threading
import wave
from pathlib import Path
from typing import Callable

from . import net as netmod

REPO = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
MODEL = "model.int8.onnx"
TOKENS = "tokens.txt"
# 文件名 → （大小，sha256；tokens.txt 只核对大小）
FILES = {
    MODEL: (239233841, "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51"),
    TOKENS: (315894, ""),
}
SIZE_MB = round(sum(v[0] for v in FILES.values()) / 1e6)
PACKAGE = "sherpa-onnx==2.0.3"      # 和 requirements-voice.txt 里的一样
HF_HOSTS = ("https://hf-mirror.com", "https://huggingface.co")
RATE = 16000                         # SenseVoice 要 16 kHz


def model_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "voice" / "sensevoice"


def available() -> bool:
    """sherpa-onnx 装了没有（只查找，不导入）。"""
    return importlib.util.find_spec("sherpa_onnx") is not None


def ready(data_dir: Path) -> bool:
    d = model_dir(data_dir)
    return all((d / n).is_file() and (d / n).stat().st_size == size for n, (size, _sha) in FILES.items())


def sources(name: str, net=None) -> list:
    out = [netmod.Source("HF 国内镜像", f"{HF_HOSTS[0]}/{REPO}/resolve/main/{name}")]
    out += netmod.sources_for("Hugging Face", f"{HF_HOSTS[1]}/{REPO}/resolve/main/{name}", net)
    return out


# ---------------------------------------------------------------- 准备（装 sherpa-onnx + 下模型）

_job: dict = {"running": False, "progress": "", "error": "", "done": False}
_job_lock = threading.Lock()


def job() -> dict:
    return dict(_job)


def status(data_dir: Path) -> dict:
    """给设置页和通话用：能不能用、在不在准备、准备到哪了。"""
    ok = available() and ready(data_dir)
    return {"ready": ok, "installed": available(), "downloaded": ready(data_dir), "size_mb": SIZE_MB,
            "running": bool(_job.get("running")), "progress": _job.get("progress", ""),
            "error": "" if ok else _job.get("error", "")}


def _install_package(say: Callable[[str], None], installer=None) -> None:
    """sherpa-onnx 没装（老用户：启动器下次启动也会自动装）：现在就装进远黛自己的 Python 环境。"""
    if available():
        return
    if installer is None:
        from . import voice_install
        installer = voice_install.install
    with tempfile.TemporaryDirectory() as tmp:
        req = Path(tmp) / "requirements-local-stt.txt"
        req.write_text(PACKAGE + "\n", encoding="utf-8")
        ok, msg = installer(say, requirements=req, label="本机语音识别组件",
                            check=lambda: {"installed": available(), "missing": [] if available() else ["sherpa-onnx"]},
                            done="本机语音识别组件装好了。", marker=".yuandai-local-stt.sha256")
    importlib.invalidate_caches()
    if not ok or not available():
        raise RuntimeError(msg or "本机语音识别组件没装上")


def _prepare(data_dir: Path, net=None, transport=None, installer=None) -> None:
    say = lambda t: _job.__setitem__("progress", t)  # noqa: E731
    _install_package(say, installer)
    d = model_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    for name, (size, sha) in FILES.items():
        netmod.download(sources(name, net), d / name, size=size, sha256=sha, transport=transport,
                        name=f"语音识别模型 {name}", progress=say)
    _job["progress"] = "本机语音识别准备好了：以后说话就在这台电脑上识别，不联网、不要钱。"
    _job["done"] = True


def prepare(data_dir: Path, net=None, transport=None, wait: bool = False, installer=None) -> dict:
    """在后台把本机识别准备好（已经在准备 / 已经好了就什么都不做）。"""
    with _job_lock:
        if _job.get("running") or (available() and ready(data_dir)):
            return job()
        _job.update(running=True, progress="正在准备本机语音识别…", error="", done=False)

    def run() -> None:
        from .checkup import mark
        try:
            _prepare(data_dir, net, transport, installer)
            mark(None, "voice_prepare", "used", which="stt")         # 运行账本第二批：本机识别准备成没有
        except Exception as e:  # noqa: BLE001
            plain = isinstance(e, (netmod.DownloadError, RuntimeError))
            _job["error"] = ("本机语音识别没准备好：" + (str(e) if plain else netmod.explain(e)))[:400]
            mark(None, "voice_prepare", "failed", _job["error"], which="stt")
        finally:
            _job["running"] = False
    if wait:
        run()
    else:
        threading.Thread(target=run, daemon=True, name="local-stt-prepare").start()
    return job()


# ---------------------------------------------------------------- 识别

_rec: dict = {}
_rec_lock = threading.Lock()


def threads() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def recognizer(data_dir: Path, factory=None):
    """加载一次（一两秒），以后一直用同一个。"""
    d = model_dir(data_dir)
    key = str(d)
    with _rec_lock:
        if key not in _rec:
            if factory is None:
                import sherpa_onnx
                factory = sherpa_onnx.OfflineRecognizer.from_sense_voice
            # use_itn：加标点、把“一百二十三”写成 123；language=auto：中英文夹着说也行
            _rec[key] = factory(model=str(d / MODEL), tokens=str(d / TOKENS), num_threads=threads(),
                                sample_rate=RATE, use_itn=True, language="auto", provider="cpu")
        return _rec[key]


def loaded(data_dir: Path) -> bool:
    """模型已经在内存里了没有（voice_ready：随时待命 / 释放内存）。"""
    return str(model_dir(data_dir)) in _rec


def release(data_dir: Path) -> bool:
    """把模型从内存里卸掉（释放内存模式下很久没用语音）。下次识别时 recognizer() 会重新加载。"""
    with _rec_lock:
        return _rec.pop(str(model_dir(data_dir)), None) is not None


def wav_samples(wav: bytes):
    """WAV（16 位 PCM）→ [-1, 1] 的 float32 采样和采样率（多声道取平均）。"""
    import numpy as np
    with wave.open(io.BytesIO(wav), "rb") as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"只认 16 位的 WAV（这段是 {width * 8} 位）")
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, rate


def transcribe(data_dir: Path, wav: bytes, factory=None) -> str:
    samples, rate = wav_samples(wav)
    return _decode(data_dir, samples, rate, factory)


def transcribe_pcm(data_dir: Path, pcm: bytes, rate: int = RATE, factory=None) -> str:
    """边说边认用：收音缓冲里的 16 位单声道 PCM，不用先包成 WAV。"""
    import numpy as np
    pcm = pcm[: len(pcm) - len(pcm) % 2]
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    return _decode(data_dir, samples, rate, factory)


def _decode(data_dir: Path, samples, rate: int, factory=None) -> str:
    """认一段声音。SenseVoice 一次算完整段，几秒的话几十毫秒；同一个识别器可以几个线程同时用（每次一个新的 stream）。"""
    if not len(samples):
        return ""
    rec = recognizer(data_dir, factory)
    s = rec.create_stream()
    s.accept_waveform(rate, samples)      # 不是 16 kHz 的，sherpa-onnx 自己会重采样
    rec.decode_stream(s)
    return str(getattr(s.result, "text", "") or "").strip()

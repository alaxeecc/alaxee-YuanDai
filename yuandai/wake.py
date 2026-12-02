"""喊名字叫醒她（远黛 / 阿黛 / 停云 / 云宝）：不点“语音”，直接开口叫她，就开始语音通话。

网页开着时（远黛自己的窗口或浏览器），设置里打开“喊名字叫醒她”后，网页一直听着麦克风；
听到一小段人声（0.3～6 秒）就交给这里，认出是在叫她，网页就开始语音通话。全在这台电脑上，声音不出这台电脑。

怎么认名字（2026-12-05 换了做法）：
- 以前：本机语音识别先把这段话转成字，再在字里找名字。识别常把名字写成别的字（“田云”“丁云”“云豹”），
  只好加同音字表、让他手动记“识别写成的样子”。他说这是治标不治本（12-04），停云、云宝还是常叫不醒。
- 现在：用专门认关键词的小模型（sherpa-onnx 关键词识别，zipformer 中英 3M，约 5 MB）直接从声音里按拼音
  （声母 + 带声调的韵母）认这四个名字，不经过“转成字”这一步——没有同音字表，也不用他记叫法。
- 只算在叫她：名字在这段话开头（前面最多一声“喂”“嗯”，LEAD_S 秒内），或者整段话很短（SHORT_S 秒内，“在吗远黛”）。
  “今天跟朋友聊到远黛这个名字”这种名字在中间的长话不算。
- 名字后面接着说的话（“阿黛，明天会下雨吗”）：本机语音识别准备好了，就把名字后面那段声音转成字，当成通话里的第一句；
  没准备好就只叫醒她（她接起来，他再说一遍）。
- 每个名字各有一个门槛（KEYWORDS）：用合成语音一句一句试过（2026-12-05），叫她的 10 句认出 9 句
  （远黛 3/3、阿黛 2/2、云宝 2/2、停云 2/3，漏的是连着叫的“停云停云”）；平常说话 6 句 0 次误叫；
  故意挑的只差声调的词 17 句里误叫 3 次（“云豹”两次、一次“远”开头的话），“元代”“停运”“阿呆”没叫醒。
  照实说的局限：这个小模型分不太清只差声调的词；误叫了就是她接起电话，代价是一句“嗯，我在”。
  每次叫醒都记进程序记录（diagnostics，跟任务一起发云端），开发者从云端看叫醒次数，误叫多了再调门槛。

模型文件来自 npm 上的 ptmaker-kws-zh-en@1.0.1（Apache-2.0，里面是 k2-fsa 官方的
sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20，打成了一个 .data 包）：国内镜像（npmmirror）、jsDelivr、unpkg 比速度，
下完核对 sha256，再按位置切成 4 个文件放在 data/voice/kws/（不进自动备份，丢了重新下就行）。
"""
from __future__ import annotations

import importlib.util
import tarfile
import threading
from pathlib import Path
from typing import Callable

from . import net as netmod

NAMES = ("远黛", "阿黛", "停云", "云宝")      # 他叫她的名字（12-01）
RATE = 16000                                   # 网页送来的声音：16 kHz、16 位单声道
MIN_BYTES = int(RATE * 2 * 0.3)                # 太短（不到 0.3 秒）：咳嗽、敲桌子
MAX_BYTES = int(RATE * 2 * 6)                  # 太长（超过 6 秒）：在跟别人说话、电视，不认
LEAD_S = 1.0                                   # 名字在这么多秒以内开始，算“在开头”（前面能有一声“喂”）
SHORT_S = 2.0                                  # 整段话不超过这么多秒：名字在哪都算叫她
REST_MIN_S = 0.4                               # 名字后面还有这么长的声音，才去认“接着说的话”

# 名字 → （拼音：声母和带声调的韵母分开写，门槛：越大越难叫醒）。门槛的来历见上面。
KEYWORDS = {
    "远黛": ("y uǎn d ài", 0.5),
    "阿黛": ("ā d ài", 0.45),
    "停云": ("t íng y ún", 0.3),
    "云宝": ("y ún b ǎo", 0.35),
}

PACKAGE = "ptmaker-kws-zh-en"
VERSION = "1.0.1"
DATA = "sherpa-onnx-wasm-kws-main.data"
DATA_SIZE, DATA_SHA = 5449043, "d45c3154d06b4fb579018803acf60394b33e6663172d182e7dc4b1af58d7b23f"
TGZ_SIZE, TGZ_SHA = 19207424, "91007f463cd150a2711944f4c7071a6b9f61308bb678297f8edcb9914a344384"
# .data 包里的文件：名字 → （开始，结束，sha256）
PARTS = {
    "decoder.onnx": (0, 759829, "63a22dd60f40fff082ac3e09afa507f6787da36df76ded2fbe145fa233e22c21"),
    "encoder.int8.onnx": (759829, 5360486, "2ca84d6bfe73e1ea3c9c49f600f7cad1c9ddd423c53c906b8bfe802444dd78d5"),
    "joiner.int8.onnx": (5360486, 5447115, "190d4067b4cc20b72a42a1916e69d92052000fb7051a427ebb1bc72a69207dc1"),
    "tokens.txt": (5447115, 5449043, "2d3f32311f9b692b964da3c90e830258d3e78e013cb0c992dbfb15cd5a1a71b0"),
}
SIZE_MB = round(DATA_SIZE / 1e6)


def model_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "voice" / "kws"


def available() -> bool:
    """sherpa-onnx 装了没有（只查找，不导入）。"""
    return importlib.util.find_spec("sherpa_onnx") is not None


def ready(data_dir: Path) -> bool:
    d = model_dir(data_dir)
    return all((d / n).is_file() and (d / n).stat().st_size == b - a for n, (a, b, _sha) in PARTS.items())


def data_sources(net=None) -> list:
    path = f"{PACKAGE}@{VERSION}/{DATA}"
    out = [netmod.Source("npm 国内镜像", f"https://registry.npmmirror.com/{PACKAGE}/{VERSION}/files/{DATA}")]
    out += netmod.sources_for("jsDelivr", f"https://cdn.jsdelivr.net/npm/{path}", net)
    out += netmod.sources_for("jsDelivr（fastly）", f"https://fastly.jsdelivr.net/npm/{path}", net)
    out += netmod.sources_for("unpkg", f"https://unpkg.com/{path}", net)
    return out


def tgz_sources(net=None) -> list:
    """上面几个都不通时：整个 npm 包（约 19 MB）。"""
    name = f"{PACKAGE}-{VERSION}.tgz"
    out = [netmod.Source("npm 国内镜像（整包）", f"https://registry.npmmirror.com/{PACKAGE}/-/{name}")]
    out += netmod.sources_for("npm（整包）", f"https://registry.npmjs.org/{PACKAGE}/-/{name}", net)
    return out


# ---------------------------------------------------------------- 准备（下模型，约 5 MB）

_job: dict = {"running": False, "progress": "", "error": "", "done": False}
_job_lock = threading.Lock()


def job() -> dict:
    return dict(_job)


def _split(blob: Path, d: Path) -> None:
    import hashlib
    raw = blob.read_bytes()
    for name, (a, b, sha) in PARTS.items():
        part = raw[a:b]
        if len(part) != b - a or hashlib.sha256(part).hexdigest() != sha:
            raise netmod.DownloadError(f"听名字用的模型文件 {name} 核对不上，删掉重新下")
        tmp = d / (name + ".tmp")
        tmp.write_bytes(part)
        tmp.replace(d / name)


def _prepare(data_dir: Path, net=None, transport=None) -> None:
    say = lambda t: _job.__setitem__("progress", t)  # noqa: E731
    d = model_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    blob = d / DATA
    try:
        netmod.download(data_sources(net), blob, size=DATA_SIZE, sha256=DATA_SHA, transport=transport,
                        name="听名字用的模型", progress=say)
    except netmod.DownloadError:
        tgz = d / f"{PACKAGE}.tgz"
        netmod.download(tgz_sources(net), tgz, size=TGZ_SIZE, sha256=TGZ_SHA, transport=transport,
                        name="听名字用的模型（整包）", progress=say)
        with tarfile.open(tgz, "r:gz") as tf:
            f = tf.extractfile(f"package/{DATA}")
            if f is None:
                raise netmod.DownloadError("npm 包里没有模型文件")
            blob.write_bytes(f.read())
        tgz.unlink(missing_ok=True)
    _split(blob, d)
    blob.unlink(missing_ok=True)
    _job["progress"] = "听名字用的模型准备好了。"
    _job["done"] = True


def prepare(data_dir: Path, net=None, transport=None, wait: bool = False) -> dict:
    """在后台把模型下好（已经在下 / 已经好了就什么都不做）。"""
    with _job_lock:
        if _job.get("running") or ready(data_dir):
            return job()
        _job.update(running=True, progress=f"正在下载听名字用的小模型（约 {SIZE_MB} MB）…", error="", done=False)

    def run() -> None:
        try:
            _prepare(data_dir, net, transport)
        except Exception as e:  # noqa: BLE001
            plain = isinstance(e, (netmod.DownloadError, RuntimeError))
            _job["error"] = ("听名字用的模型没下好：" + (str(e) if plain else netmod.explain(e)))[:400]
        finally:
            _job["running"] = False
    if wait:
        run()
    else:
        threading.Thread(target=run, daemon=True, name="wake-kws-prepare").start()
    return job()


# ---------------------------------------------------------------- 认名字

_kws: dict = {}
_kws_lock = threading.Lock()


def keywords_text() -> str:
    return "".join(f"{tokens} #{thr} @{name}\n" for name, (tokens, thr) in KEYWORDS.items())


def spotter(data_dir: Path, factory: Callable | None = None):
    """加载一次（不到一秒），以后一直用同一个。"""
    d = model_dir(data_dir)
    key = str(d)
    with _kws_lock:
        if key not in _kws:
            kw = d / "keywords.txt"
            if not kw.is_file() or kw.read_text(encoding="utf-8") != keywords_text():
                d.mkdir(parents=True, exist_ok=True)
                kw.write_text(keywords_text(), encoding="utf-8")
            if factory is None:
                import sherpa_onnx
                factory = sherpa_onnx.KeywordSpotter
            _kws[key] = factory(tokens=str(d / "tokens.txt"), encoder=str(d / "encoder.int8.onnx"),
                                decoder=str(d / "decoder.onnx"), joiner=str(d / "joiner.int8.onnx"),
                                keywords_file=str(kw), num_threads=1, provider="cpu")
        return _kws[key]


def spot(data_dir: Path, pcm: bytes, rate: int = RATE, factory: Callable | None = None) -> dict | None:
    """一段 16 位单声道 PCM → 是不是在叫她：{"name", "start", "end"（名字在这段话里的秒数）}；不是返回 None。"""
    import numpy as np
    pcm = pcm[: len(pcm) - len(pcm) % 2]
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if not len(samples):
        return None
    dur = len(samples) / rate
    k = spotter(data_dir, factory)
    s = k.create_stream()
    # 后面补半秒静音：名字在最后（“在吗远黛”）也有“说完了”的停顿可认
    s.accept_waveform(rate, np.concatenate([samples, np.zeros(rate // 2, dtype=np.float32)]))
    s.input_finished()
    while k.is_ready(s):
        k.decode_stream(s)
        r = k.keyword_spotter.get_result(s) if hasattr(k, "keyword_spotter") else k.get_result(s)
        name = (getattr(r, "keyword", r) or "").strip()
        if not name:
            continue
        times = list(getattr(r, "timestamps", None) or [])
        start = float(times[0]) if times else 0.0
        end = min(dur, float(times[-1]) + 0.25) if times else dur
        if name in KEYWORDS and (start <= LEAD_S or dur <= SHORT_S):
            return {"name": name, "start": round(start, 2), "end": round(end, 2)}
        return None                        # 名字在长话中间：在说她，不是叫她
    return None


def rest_pcm(pcm: bytes, end_s: float, rate: int = RATE) -> bytes:
    """名字后面的那段声音（太短就当没有）。"""
    cut = int(end_s * rate) * 2
    tail = pcm[cut:]
    return tail if len(tail) >= int(REST_MIN_S * rate) * 2 else b""

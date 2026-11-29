"""用他喜欢的一段声音做远黛的声音（硅基流动 CosyVoice2 的“用户预置音色”）。

他在设置页选一段音频（一个人说话、8～30 秒、没有背景音乐最好），这里：
1. 解码成单声道 WAV，超过 MAX_SECS 的只留前面（硅基流动要求参考音频短于 30 秒）；
2. 他没写这段话说的是什么：用语音识别（硅基流动 SenseVoice，同一个 Key）听写出来——参考音频要配上它说的文字；
3. 上传到硅基流动 /uploads/audio/voice，拿回音色编号（speech:…），以后合成时当 voice 用。

硅基流动要求账户先实名认证才能用自己的音色，没认证会报错：说清楚去哪里认证。
"""
from __future__ import annotations

import base64
import io
import re
import time
import wave

import httpx

from .net import NET

BASE_URL = "https://api.siliconflow.cn/v1"
MODEL = "FunAudioLLM/CosyVoice2-0.5B"
STT_MODEL = "FunAudioLLM/SenseVoiceSmall"
MAX_SECS = 25.0          # 硅基流动要求短于 30 秒；留点余量
MIN_SECS = 3.0           # 太短学不出声音的样子（建议 8～10 秒）
MAX_BYTES = 20 * 1024 * 1024
RATE = 24000


class CloneError(Exception):
    """给他看的白话原因。"""


def decode_data_url(data_url: str) -> bytes:
    m = re.match(r"^data:[^;,]*(;base64)?,(.*)$", data_url or "", re.S)
    raw = m.group(2) if m else (data_url or "")
    try:
        data = base64.b64decode(raw, validate=False)
    except Exception as e:  # noqa: BLE001
        raise CloneError("读不出这个文件，请换一个音频文件（mp3、wav、m4a 都可以）。") from e
    if not data:
        raise CloneError("没收到音频，请重新选一下文件。")
    if len(data) > MAX_BYTES:
        raise CloneError("文件太大了（超过 20 MB）。只要一段 8～30 秒的人声就够了。")
    return data


def to_wav(data: bytes) -> tuple[bytes, float, bool]:
    """任意音频 → 单声道 24 kHz 16 位 WAV，最长 MAX_SECS。返回 (wav, 秒数, 是否截短了)。"""
    try:
        import av
    except ImportError as e:
        raise CloneError("语音组件还没装好：请先在“设置 → 语音对话”里点“安装语音组件”。") from e
    pcm = bytearray()
    limit = int(MAX_SECS * RATE) * 2
    cut = False
    try:
        with av.open(io.BytesIO(data)) as container:
            if not container.streams.audio:
                raise CloneError("这个文件里没有声音。")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for frame in container.decode(audio=0):
                for f in resampler.resample(frame):
                    pcm += f.to_ndarray().tobytes()
                if len(pcm) >= limit:
                    cut = True
                    break
            if not cut:
                for f in resampler.resample(None):
                    pcm += f.to_ndarray().tobytes()
    except CloneError:
        raise
    except Exception as e:  # noqa: BLE001
        raise CloneError("这个文件解不开，请换一个音频文件（mp3、wav、m4a 都可以）。") from e
    del pcm[limit:]
    secs = len(pcm) / 2 / RATE
    if secs < MIN_SECS:
        raise CloneError(f"这段声音太短了（{secs:.1f} 秒）。要一段 8～30 秒、一个人清楚说话的。")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(pcm))
    return buf.getvalue(), round(secs, 1), cut


def explain(e: Exception) -> str:
    if isinstance(e, CloneError):
        return str(e)
    if isinstance(e, httpx.HTTPStatusError):
        code, body = e.response.status_code, e.response.text[:300]
        if code == 401:
            return "硅基流动的 Key 不对：请在“设置 → 语音对话”里重新填一下。"
        if "实名" in body or ("real" in body.lower() and "name" in body.lower()) or code == 403:
            return ("硅基流动要求账户先实名认证，才能用自己找的声音：登录硅基流动网站，在“账户 → 实名认证”里认证一下（几分钟），"
                    "然后回来再点一次。原始信息：" + body)
        if "balance" in body.lower() or "余额" in body:
            return "硅基流动账户余额不够了：充一点钱再试（做一个声音不要钱，用它说话按字收一点点）。原始信息：" + body
        return f"硅基流动没收下这段声音（{code}）：{body}"
    if isinstance(e, httpx.TimeoutException):
        return "连硅基流动超时了，请稍后再试。"
    if isinstance(e, httpx.HTTPError):
        return "连不上硅基流动，请检查网络（例如代理是不是开着）。原始信息：" + str(e)[:200]
    return f"出错了：{type(e).__name__}: {e}"


def _client(transport: httpx.AsyncBaseTransport | None, timeout: float = 60) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10), transport=transport, trust_env=False,
                             proxy=None if transport else NET.route(BASE_URL))


async def transcribe(wav: bytes, key: str, transport=None) -> str:
    async with _client(transport) as http:
        r = await http.post(BASE_URL + "/audio/transcriptions", headers={"Authorization": f"Bearer {key}"},
                            files={"file": ("voice.wav", wav, "audio/wav")}, data={"model": STT_MODEL})
        r.raise_for_status()
    text = str((r.json() or {}).get("text") or "")
    return re.sub(r"<\|[^|]*\|>", "", text).strip()


async def upload(wav: bytes, text: str, key: str, transport=None) -> str:
    """上传参考音频，返回音色编号（speech:…）。"""
    body = {"model": MODEL, "customName": f"yuandai-{int(time.time())}",
            "audio": "data:audio/wav;base64," + base64.b64encode(wav).decode(), "text": text}
    async with _client(transport) as http:
        r = await http.post(BASE_URL + "/uploads/audio/voice", headers={"Authorization": f"Bearer {key}"}, json=body)
        r.raise_for_status()
    uri = str((r.json() or {}).get("uri") or "")
    if not uri:
        raise CloneError("硅基流动收下了，但没给音色编号：" + r.text[:200])
    return uri


async def delete(uri: str, key: str, transport=None) -> None:
    """尽量在硅基流动那边也删掉（删不掉也不要紧，本地已经不用了）。"""
    try:
        async with _client(transport, 20) as http:
            await http.post(BASE_URL + "/audio/voice/deletions", headers={"Authorization": f"Bearer {key}"},
                            json={"uri": uri})
    except Exception:  # noqa: BLE001
        pass


async def make_voice(data_url: str, text: str, key: str, transport=None) -> dict:
    """整个流程：解码 → （听写）→ 上传。返回 {"id", "secs", "cut", "text"}。"""
    if not key:
        raise CloneError("要先填硅基流动的 Key（和语音识别用的是同一个）：在“设置 → 语音对话”里填。")
    wav, secs, cut = to_wav(decode_data_url(data_url))
    text = " ".join((text or "").split())
    if not text or cut:
        # 他没写说的是什么，或者声音太长截短了（他写的字对不上了）：听写一遍
        text = await transcribe(wav, key, transport)
        if not text:
            raise CloneError("这段声音里没听出说了什么。要一段一个人清楚说话的声音（不要只有音乐）。")
    uri = await upload(wav, text, key, transport)
    return {"id": uri, "secs": secs, "cut": cut, "text": text}

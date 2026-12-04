"""语音对话的设置、预设和组件检查（不导入语音组件本身，没装语音组件时远黛照常能用）。

整体结构（真正干活的在 voice_pipeline.py，只有开始语音对话时才导入）：

    浏览器麦克风 ──WebRTC──▶ 说话检测（Silero VAD）+ 说完判断（Smart Turn v3，本机 CPU）
        ──▶ 语音识别（默认本机 SenseVoice，见 local_stt.py；也可换云端 OpenAI 兼容接口）──▶ 远黛（和打字聊天是同一个对话）
        ──▶ 语音合成（默认本机朗读 VoxCPM2，见 local_tts.py；没准备好时先用免费的微软 Edge 朗读；
            也可换 OpenAI 兼容 /audio/speech）
        ──WebRTC──▶ 浏览器扬声器

为什么用 WebRTC 而不是 WebSocket 传声音：浏览器只对 WebRTC 播放的声音做回声消除，
用外放时远黛自己的声音才不会被麦克风收进去、把自己打断。

语音识别默认在本机 CPU 上跑（免费、不联网、比传到云端再等结果快）；合成默认在本机显卡上跑开源朗读模型
（免费、像真人；第一次要下载约 5 GB），没准备好时用免费的 Edge 朗读顶着。
说话检测和说完判断也是很小的模型，在本机 CPU 上跑，不依赖显卡品牌。Key 和模型服务一样存在 .env 里，
同一家服务（比如硅基流动）的 Key 只需要填一次，聊天和语音共用。
"""
from __future__ import annotations

import importlib.util
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import local_tts as lt

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VOICE_REQUIREMENTS = PROJECT_ROOT / "requirements-voice.txt"

# 语音识别：第一个在本机跑（local_stt.py），别的都是 OpenAI 兼容的 /audio/transcriptions 接口
STT_PROVIDERS: list[dict] = [
    {"id": "local", "name": "本机识别 SenseVoice（免费、不联网、最快）", "base_url": "", "model": "SenseVoice-Small",
     "key_env": "", "needs_key": False, "key_url": "", "extra": {}},
    {"id": "siliconflow", "name": "硅基流动 SenseVoice（免费，中文最好）", "base_url": "https://api.siliconflow.cn/v1",
     "model": "FunAudioLLM/SenseVoiceSmall", "key_env": "SILICONFLOW_API_KEY", "needs_key": True,
     "key_url": "https://cloud.siliconflow.cn/account/ak", "extra": {}},
    {"id": "groq", "name": "Groq Whisper（有免费额度）", "base_url": "https://api.groq.com/openai/v1",
     "model": "whisper-large-v3-turbo", "key_env": "GROQ_API_KEY", "needs_key": True,
     "key_url": "https://console.groq.com/keys",
     # 不加提示的话 Whisper 常把普通话写成繁体字
     "extra": {"prompt": "以下是普通话的句子，使用简体中文。"}},
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1",
     "model": "gpt-4o-mini-transcribe", "key_env": "OPENAI_API_KEY", "needs_key": True,
     "key_url": "https://platform.openai.com/api-keys", "extra": {"prompt": "以下是普通话的句子，使用简体中文。"}},
    {"id": "custom", "name": "其他（OpenAI 兼容接口）", "base_url": "", "model": "",
     "key_env": "VOICE_STT_API_KEY", "needs_key": False, "key_url": "", "extra": {}},
]

# 语音合成
TTS_PROVIDERS: list[dict] = [
    {"id": "local", "name": "本机 VoxCPM2（免费、不联网、最像真人）", "base_url": "", "model": "",
     "key_env": "", "needs_key": False, "key_url": "", "voice": lt.DEFAULT_VOICE, "extra": {}},
    {"id": "edge", "name": "微软 Edge 朗读（免费，不需要 Key）", "base_url": "", "model": "",
     "key_env": "", "needs_key": False, "key_url": "", "voice": "zh-CN-XiaoxiaoNeural", "extra": {}},
    {"id": "siliconflow", "name": "硅基流动 CosyVoice2（更像真人）", "base_url": "https://api.siliconflow.cn/v1",
     "model": "FunAudioLLM/CosyVoice2-0.5B", "key_env": "SILICONFLOW_API_KEY", "needs_key": True,
     "key_url": "https://cloud.siliconflow.cn/account/ak", "voice": "FunAudioLLM/CosyVoice2-0.5B:anna",
     "extra": {"sample_rate": 24000}},
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini-tts",
     "key_env": "OPENAI_API_KEY", "needs_key": True, "key_url": "https://platform.openai.com/api-keys",
     "voice": "alloy", "extra": {}},
    {"id": "custom", "name": "其他（OpenAI 兼容接口）", "base_url": "", "model": "",
     "key_env": "VOICE_TTS_API_KEY", "needs_key": False, "key_url": "", "voice": "", "extra": {}},
]

# 每家可选的声音（第一个是默认）
TTS_VOICES: dict[str, list[tuple[str, str]]] = {
    "local": lt.voice_ids(),
    "edge": [
        ("zh-CN-XiaoxiaoNeural", "晓晓（女声，温暖）"),
        ("zh-CN-XiaoyiNeural", "晓伊（女声，活泼）"),
        ("zh-TW-HsiaoYuNeural", "曉雨（女声，台湾腔，软一些）"),
        ("zh-TW-HsiaoChenNeural", "曉臻（女声，台湾腔）"),
        ("zh-CN-YunxiNeural", "云希（男声，阳光）"),
        ("zh-CN-YunjianNeural", "云健（男声，沉稳）"),
        ("zh-CN-YunyangNeural", "云扬（男声，播音腔）"),
        ("zh-CN-YunxiaNeural", "云夏（男孩）"),
        ("zh-CN-liaoning-XiaobeiNeural", "晓北（女声，东北话）"),
        ("zh-CN-shaanxi-XiaoniNeural", "晓妮（女声，陕西话）"),
        ("zh-HK-HiuMaanNeural", "曉曼（女声，粤语）"),
        ("zh-HK-HiuGaaiNeural", "曉佳（女声，粤语）"),
    ],
    "siliconflow": [
        ("FunAudioLLM/CosyVoice2-0.5B:anna", "anna（女声，沉稳）"),
        ("FunAudioLLM/CosyVoice2-0.5B:bella", "bella（女声，激情）"),
        ("FunAudioLLM/CosyVoice2-0.5B:claire", "claire（女声，温柔）"),
        ("FunAudioLLM/CosyVoice2-0.5B:diana", "diana（女声，欢快）"),
        ("FunAudioLLM/CosyVoice2-0.5B:alex", "alex（男声，沉稳）"),
        ("FunAudioLLM/CosyVoice2-0.5B:benjamin", "benjamin（男声，低沉）"),
        ("FunAudioLLM/CosyVoice2-0.5B:charles", "charles（男声，磁性）"),
        ("FunAudioLLM/CosyVoice2-0.5B:david", "david（男声，欢快）"),
    ],
    "openai": [(v, v) for v in ("alloy", "nova", "shimmer", "coral", "sage", "echo", "onyx")],
}

# 挑声音时每家的一句话说明（设置页“挑一个好听的声音”）
TTS_NOTES: dict[str, str] = {
    "local": "在你电脑的显卡上跑开源的 VoxCPM2：免费、不联网、有气息有语气（约 3.6 GB，占显存约 4 GB）。"
             "能用一句话描述做她的声音，还能让她每句话都带着你要的语气。",
    "edge": "免费，不要 Key。吐字清楚，但语气偏平、像在念稿。",
    "siliconflow": "更像真人说话，有轻重、有语气；还能用你喜欢的一段声音做她的声音。用硅基流动的 Key（和语音识别同一个），"
                   "按字收费，很便宜（按硅基流动公布的价格，她说一千个字大约一两毛钱）。",
    "openai": "要 OpenAI 的 Key，国内连不上要代理；中文带一点外国口音。",
}
# 试听时说的话：像她平时打电话那样说，听得出语气
SAMPLE_LINE = "嗯，我在呢。今天过得怎么样？要是累了，就跟我说说话吧，我陪着你。"
# 用自己找的声音做她的声音（硅基流动 CosyVoice2 的“用户预置音色”）
CLONE_PROVIDER = "siliconflow"
CLONE_MAX = 8                # 最多存几个

STT_V = 2                    # 语音识别设置的版本：2 = 有了本机识别（见 VoiceSettings.from_local）
TTS_V = 2                    # 语音合成设置的版本：2 = 有了本机朗读（还在用 Edge 的老设置换成本机朗读）
VOICE_V = 2                  # 本机朗读声音的版本：2 = 12-03 按他的话重做的预设（还在用老预设的换成新默认）
_STT_BY_ID = {p["id"]: p for p in STT_PROVIDERS}
_TTS_BY_ID = {p["id"]: p for p in TTS_PROVIDERS}

# 语音组件：Python 包名 → 导入名
_VOICE_MODULES = {"pipecat-ai": "pipecat", "aiortc": "aiortc", "edge-tts": "edge_tts", "av": "av"}


# 打电话时他停下来多久算说完了（#105：他说“稍微一停她就开始回答，一段话总被拆成几小段”）。
# pause：安静多久说话检测才认为他停了、才去判断说完没有（Pipecat 默认 0.2 秒，太急）；
# more：说完判断（Smart Turn）觉得话还没说完时，再多等多久安静。
TURN_WAITS: dict[str, dict] = {
    "quick": {"name": "快", "pause": 0.5, "more": 1.5, "hint": "停半秒左右她就接话，适合一问一答"},
    "normal": {"name": "适中", "pause": 1.0, "more": 1.5, "hint": "停一秒左右才接话；想一想再说也不会被抢"},
    "patient": {"name": "耐心", "pause": 1.6, "more": 2.0, "hint": "停一秒半以上才接话，适合边想边说、慢慢讲"},
}
DEFAULT_TURN_WAIT = "normal"

# 打字聊天时她用声音回的多少（#111：他说“我打字的时候她也可以用声音回复，不是非得打电话”）
CHAT_VOICES: dict[str, dict] = {
    "sometimes": {"name": "偶尔", "hint": "大多数时候打字；哄你、撒娇、道晚安这种时候她自己挑着发语音条"},
    "often": {"name": "经常", "hint": "闲聊时多半用语音条回你；办正事、清单、代码、网址还是打字"},
    "always": {"name": "每句都用声音", "hint": "每句回答都用她的声音发（点“转文字”能看）；太长的、有代码清单网址的才只打字"},
}
DEFAULT_CHAT_VOICE = "often"
# 怎么叫她接电话（12-03 他说启动方式要能选、能换）。“语音”按钮和快捷键哪种都能用；这里选的是“不动手”的那种
# 挂电话的口令（12-04 他说：按挂断才能停麦克风，不挂又怕她一直听着误收；想要一句话就能挂）。
# 他自己能改（设置里，逗号隔开）；空 = 不用口令。口令只挂电话、不停她手上的事，她也不出声应（回应要克制）
DEFAULT_HANGUP_WORDS = ["先挂了", "挂了吧"]
HANGUP_WORDS_MAX = 6
HANGUP_WORD_LEN = 12


def clean_hangup_words(raw) -> list[str]:
    """设置里填的口令：去空白、去标点、去重，最多 6 个，每个最多 12 个字。"""
    if isinstance(raw, str):
        raw = raw.replace("，", ",").replace("、", ",").replace(";", ",").replace("；", ",").split(",")
    out: list[str] = []
    for w in raw if isinstance(raw, list) else []:
        w = "".join(ch for ch in str(w) if ch.isalnum())[:HANGUP_WORD_LEN]
        if len(w) >= 2 and w not in out:
            out.append(w)
    return out[:HANGUP_WORDS_MAX]


START_MODES: dict[str, dict] = {
    "wake": {"name": "喊她的名字", "hint": "叫“远黛”“阿黛”“停云”或“云宝”她就接；名字后面接着说事，她直接回答。只在这台电脑上听名字，声音不往外传"},
    "always": {"name": "一直在线", "hint": "窗口开着时电话一直通着，想说就说，不用叫。适合一个人安静的时候——电视声、别人说话她也会当成在跟她说，每句都要花模型的钱"},
    "hotkey": {"name": "只用快捷键", "hint": "不听麦克风：按 Ctrl+Alt+空格（窗口收起来也行）或点“语音”才接，再按一次挂断"},
}
DEFAULT_START = "wake"
HOTKEY_TEXT = "Ctrl+Alt+空格"
LOCAL_VOICES_MAX = 12        # 他按描述做的本机声音最多留几个


def turn_params(wait: str) -> dict:
    w = wait if wait in TURN_WAITS else DEFAULT_TURN_WAIT
    return {"wait": w, "pause": TURN_WAITS[w]["pause"], "more": TURN_WAITS[w]["more"]}


@dataclass
class VoiceSettings:
    stt: str = "local"
    stt_base_url: str = ""      # 只有“其他”时需要；预设用预设的地址
    stt_model: str = ""         # 空 = 用预设的模型
    tts: str = "local"
    tts_voice: str = ""         # 空 = 这家的默认声音
    tts_base_url: str = ""
    tts_model: str = ""
    # 他用自己找的声音做的（硅基流动）：[{"id": "speech:…", "name": "…"}]
    custom_voices: list = field(default_factory=list)
    # 他按描述在本机做的声音（local_tts.design）：[{"id": "my-1a2b3c", "name": "…", "desc": "…", "seed": 123,
    #  "line": 参考录音念的话, "style": VoxCPM2 每句话带的语气}]
    # （以前两个模型各显示一个、可以只删一个，记在 hidden 里；Qwen3-TTS 去掉以后一个声音就一行，hidden 不用了）
    local_voices: list = field(default_factory=list)
    tts_quality: str = lt.DEFAULT_QUALITY  # 本机朗读念得多细（local_tts.QUALITIES）
    turn_wait: str = DEFAULT_TURN_WAIT
    chat_voice: str = DEFAULT_CHAT_VOICE   # 打字聊天时用声音回的多少（CHAT_VOICES）
    autoplay: bool = True                  # 她发来的语音条自动放（网页开着时）
    wake: bool = False                     # 喊她的名字叫醒她（wake.py）：网页一直听着麦克风，默认不开
    start: str = "hotkey"                  # 怎么叫她接电话（START_MODES）；wake 跟着它（start == "wake"），老版本只认 wake
    ready: str = "warm"                    # 随时待命 / 释放内存（voice_ready.py）
    hangup_words: list = field(default_factory=lambda: list(DEFAULT_HANGUP_WORDS))   # 挂电话的口令（空 = 不用）
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_local(cls, local: dict) -> VoiceSettings:
        raw = local.get("voice") if isinstance(local.get("voice"), dict) else {}
        s = cls()
        for k in ("stt", "stt_base_url", "stt_model", "tts", "tts_voice", "tts_base_url", "tts_model"):
            v = raw.get(k)
            if isinstance(v, str):
                setattr(s, k, v.strip())
        cv = raw.get("custom_voices")
        if isinstance(cv, list):
            s.custom_voices = [{"id": str(v["id"]).strip(), "name": str(v.get("name") or "我的声音").strip()[:30]}
                               for v in cv if isinstance(v, dict) and str(v.get("id") or "").strip()][:CLONE_MAX]
        lv = raw.get("local_voices")
        if isinstance(lv, list):
            s.local_voices = [{"id": str(v["id"]), "name": str(v.get("name") or "我描述的声音").strip()[:30],
                               "desc": str(v.get("desc") or "")[:lt.DESIGN_MAX], "seed": int(v.get("seed") or 0),
                               "line": str(v.get("line") or "")[:120], "style": str(v.get("style") or "")[:200]}
                              for v in lv if isinstance(v, dict) and lt.is_designed(str(v.get("id") or ""))
                              ][-LOCAL_VOICES_MAX:]
        if raw.get("tts_quality") in lt.QUALITIES:
            s.tts_quality = raw["tts_quality"]
        # Qwen3-TTS 去掉了（他说效果不好）：选的是 Qwen3-TTS 的某个声音 → 同一个声音换成 VoxCPM2 念
        if s.tts == "local" and s.tts_voice and ":" in s.tts_voice and s.tts_voice.split(":")[0] not in lt.MODELS:
            m, v = lt.split_voice(s.tts_voice)
            s.tts_voice = f"{m}:{v}"
        if raw.get("turn_wait") in TURN_WAITS:
            s.turn_wait = raw["turn_wait"]
        if raw.get("chat_voice") in CHAT_VOICES:
            s.chat_voice = raw["chat_voice"]
        if isinstance(raw.get("autoplay"), bool):
            s.autoplay = raw["autoplay"]
        if isinstance(raw.get("wake"), bool):
            s.wake = raw["wake"]
        if raw.get("start") in START_MODES:
            s.start = raw["start"]
        else:                              # 老设置只有“喊名字”开关：开着 = 喊名字，关着 = 只用快捷键 / 按钮
            s.start = "wake" if s.wake else "hotkey"
        s.wake = s.start == "wake"
        from .voice_ready import READY_IDS
        if raw.get("ready") in READY_IDS:
            s.ready = raw["ready"]
        if isinstance(raw.get("hangup_words"), list):
            s.hangup_words = clean_hangup_words(raw["hangup_words"])
        # 以前默认是硅基流动（那时还没有本机识别）：没换过的老设置换成本机识别（v2 起记下来，他再选回云端就不动了）
        if raw.get("stt_v", 1) < STT_V and s.stt == "siliconflow":
            s.stt = "local"
        # 他嫌 Edge 的声音不好听、要免费又像真人的：还在用 Edge 的老设置换成本机朗读（没准备好时照样先用 Edge）
        if raw.get("tts_v", 1) < TTS_V and s.tts == "edge":
            s.tts, s.tts_voice = "local", ""
        # 12-03 他说“声音帮我再调调”：还在用以前预设（悄悄 / 甜甜 / 软软）的换成新的默认（酥酥）；
        # 记下 voice_v，他之后再选回“悄悄”就不动了
        if (raw.get("voice_v", 1) < VOICE_V and s.tts == "local"
                and (not s.tts_voice or s.tts_voice.partition(":")[2] in lt.OLD_PRESETS)):
            s.tts_voice = ""
        # 预设不再列出来（voices_for）：选着预设（或者选的那个他已经删了）、他自己又做过声音的，换成他最新做的那个
        if s.tts == "local" and s.local_voices:
            ids = {v["id"] for v in s.local_voices}
            if s.tts_voice.partition(":")[2] not in ids:
                s.tts_voice = f"{lt.ORDER[0]}:{s.local_voices[-1]['id']}"
        if s.stt not in _STT_BY_ID:
            s.stt = "local"
        if s.tts not in _TTS_BY_ID:
            s.tts = "local"
        return s

    def to_local(self) -> dict:
        d = asdict(self)
        d.pop("extra", None)
        d["stt_v"] = STT_V
        d["tts_v"] = TTS_V
        d["voice_v"] = VOICE_V
        return d


def _ready_modes():
    from .voice_ready import READY_MODES
    return READY_MODES


def stt_provider(pid: str) -> dict:
    return _STT_BY_ID.get(pid) or _STT_BY_ID["local"]


def tts_provider(pid: str) -> dict:
    return _TTS_BY_ID.get(pid) or _TTS_BY_ID["local"]


def _stt(sp: dict, s: VoiceSettings, env: dict[str, str]) -> dict:
    return {"id": sp["id"], "name": sp["name"],
            "base_url": (s.stt_base_url if sp["id"] == "custom" else sp["base_url"]).rstrip("/"),
            "model": (s.stt_model if sp["id"] == s.stt else "") or sp["model"],
            "api_key": env.get(sp["key_env"], "").strip() if sp["key_env"] else "",
            "key_env": sp["key_env"], "needs_key": sp["needs_key"], "extra": dict(sp["extra"])}


def _local_stt(sp: dict, s: VoiceSettings, env: dict[str, str], local: dict | None) -> dict:
    """本机识别：准备好了就用；还没好（第一次要下约 240 MB 的模型）时，有硅基流动的 Key 就先用它顶着。"""
    local = local or {}
    out = {**_stt(sp, s, env), "dir": local.get("dir", ""), "ready": bool(local.get("ready"))}
    if out["ready"]:
        return out
    why = local.get("error") or local.get("progress") or ""
    if local.get("running"):
        why = "正在准备（" + (local.get("progress") or "下载模型") + "）"
    elif not why:
        why = f"第一次用要先下载识别模型（约 {local.get('size_mb', 240)} MB）"
    cloud = _stt(_STT_BY_ID["siliconflow"], s, env)
    if cloud["api_key"]:
        return {**cloud, "instead_of": "local", "why": why}
    return {**out, "why": why}


def _tts(tp: dict, s: VoiceSettings, env: dict[str, str]) -> dict:
    voices = TTS_VOICES.get(tp["id"]) or []
    mine = tp["id"] == s.tts
    return {"id": tp["id"], "name": tp["name"],
            "base_url": (s.tts_base_url if tp["id"] == "custom" else tp["base_url"]).rstrip("/"),
            "model": (s.tts_model if mine else "") or tp["model"],
            "voice": (s.tts_voice if mine else "") or tp["voice"] or (voices[0][0] if voices else ""),
            "api_key": env.get(tp["key_env"], "").strip() if tp["key_env"] else "",
            "key_env": tp["key_env"], "needs_key": tp["needs_key"], "extra": dict(tp["extra"])}


def _local_tts(tp: dict, s: VoiceSettings, env: dict[str, str], tts_state) -> dict:
    """本机朗读：模型加载好了就用；还没好（要先下载、正在加载）时先用 Edge 朗读顶着，告诉他为什么。
    tts_state：local_tts.LocalTTS（不给 = 当它还没准备好）。"""
    out = _tts(tp, s, env)
    voice = out["voice"] if out["voice"] in {v["id"] for v in voices_for(s)["local"]} else lt.DEFAULT_VOICE
    info = tts_state.info(voice) if tts_state is not None else {"ready": False, "why": "", "downloaded": False}
    if info.get("ready"):
        extra = {**info["extra"], "flow_steps": lt.steps_for(s.tts_quality)} if "flow_steps" in info["extra"] else info["extra"]
        return {**out, "voice": info["voice"], "base_url": info["url"], "model": info["model"], "ref": info["ref"],
                "ref_text": info["ref_text"], "extra": extra, "style": info.get("style", ""), "ready": True,
                **({"remote": True, "cert": info["cert"], "headers": info["headers"]} if info.get("remote") else {})}
    why = info.get("why") or f"第一次用要先下载朗读模型（约 {lt.total_gb()} GB）"
    edge = _tts(_TTS_BY_ID["edge"], s, env)
    return {**edge, "instead_of": "local", "why": why, "local_voice": voice}


def for_call(r: dict, s: VoiceSettings, env: dict[str, str], tts_state=None) -> dict:
    """打电话用的设置：朗读放在服务器上、但服务器太慢（或还没测过速度）时，这次电话用 Edge 的声音（语音条照样用服务器）。"""
    tts = r.get("tts") or {}
    if not tts.get("remote") or tts_state is None:
        return r
    from . import tts_remote
    ok, why = tts_remote.call_ok(tts_state.remote())
    if ok:
        return r
    edge = _tts(_TTS_BY_ID["edge"], s, env)
    return {**r, "tts": {**edge, "instead_of": "local", "why": why, "local_voice": tts.get("voice", "")}}


def resolve(s: VoiceSettings, env: dict[str, str], local: dict | None = None, tts_state=None) -> dict:
    """把设置展开成真正要用的地址、模型、Key（Key 从 .env/环境变量里按服务取）。
    local：本机识别的状态（local_stt.status + dir）；不给 = 当它还没准备好。
    tts_state：本机朗读（local_tts.LocalTTS）；不给 = 当它还没准备好（先用 Edge）。"""
    sp, tp = stt_provider(s.stt), tts_provider(s.tts)
    return {
        "stt": _local_stt(sp, s, env, local) if sp["id"] == "local" else _stt(sp, s, env),
        "tts": _local_tts(tp, s, env, tts_state) if tp["id"] == "local" else _tts(tp, s, env),
        "turn": turn_params(s.turn_wait),
        "hangup": list(s.hangup_words),
    }


def voices_for(s: VoiceSettings) -> dict:
    """每家可选的声音；硅基流动的后面跟着他自己做的（custom: True）。"""
    out = {k: [{"id": a, "name": b} for a, b in v] for k, v in TTS_VOICES.items()}
    out[CLONE_PROVIDER] = out.get(CLONE_PROVIDER, []) + [{"id": v["id"], "name": v["name"], "custom": True}
                                                         for v in s.custom_voices]
    # 他按描述做的，新做的在最上面。预设（酥酥 / 羞羞 / 悄悄）不再列出来（2026-12-03 他：“预设的声音还在，你不是说取消了吗”）：
    # 只有他自己做的；一个都还没做时只留默认那一个（总得有个声音能念），做了第一个以后默认的也不显示
    mine = [
        {"id": f"{m}:{v['id']}", "name": v["name"], "designed": True, "desc": v["desc"],
         "line": "" if v.get("line", "") == lt.REF_TEXT else v.get("line", ""), "style": v.get("style", "") if lt.MODELS[m]["style"] else ""}
        for v in reversed(s.local_voices) for m in lt.ORDER]
    out["local"] = mine or [x for x in out.get("local", []) if x["id"] == lt.DEFAULT_VOICE]
    return out


def problems(r: dict) -> list[str]:
    """开始语音对话前要先解决的问题（给用户看的话，空列表表示可以开始）。"""
    out = []
    stt, tts = r["stt"], r["tts"]
    if stt["id"] == "local":
        if not stt.get("ready"):
            out.append(f"本机语音识别还没准备好：{stt.get('why') or '要先下载识别模型'}。"
                       "请在“设置 → 语音对话”里点“准备本机识别”，或者先填硅基流动的 Key 用云端识别。")
    elif not stt["base_url"] or not stt["model"]:
        out.append("语音识别还没设置好：请在“设置 → 语音对话”里填写接口地址和模型名。")
    elif stt["needs_key"] and not stt["api_key"]:
        out.append(f"语音识别用的是「{stt['name']}」，还没有填它的 Key：请在“设置 → 语音对话”里填写。")
    if tts["id"] not in ("edge", "local"):
        if not tts["base_url"] or not tts["model"]:
            out.append("语音合成还没设置好：请在“设置 → 语音对话”里填写接口地址和模型名。")
        elif tts["needs_key"] and not tts["api_key"]:
            out.append(f"语音合成用的是「{tts['name']}」，还没有填它的 Key：请在“设置 → 语音对话”里填写。")
    return out


def installed() -> dict:
    """语音组件装好了没有（只查找，不导入，很快）。"""
    missing = [pkg for pkg, mod in _VOICE_MODULES.items() if importlib.util.find_spec(mod) is None]
    return {"installed": not missing, "missing": missing}


def public_info(s: VoiceSettings, env: dict[str, str], mask, local: dict | None = None, tts_state=None) -> dict:
    """给网页的语音设置（Key 只给打码后的样子）。"""
    r = resolve(s, env, local, tts_state)
    keys = {}
    for p in STT_PROVIDERS + TTS_PROVIDERS:
        if p["key_env"]:
            keys[p["key_env"]] = mask(env.get(p["key_env"], "").strip())
    strip = lambda p: {k: v for k, v in p.items() if k != "extra"}  # noqa: E731
    return {
        **installed(),
        "settings": s.to_local(),
        "stt_providers": [strip(p) for p in STT_PROVIDERS],
        "tts_providers": [strip(p) for p in TTS_PROVIDERS],
        "voices": voices_for(s),
        "notes": TTS_NOTES,
        "sample": SAMPLE_LINE,
        "voice_now": r["tts"].get("local_voice") or r["tts"]["voice"],
        "tts_now": r["tts"]["name"],
        "tts_instead": r["tts"].get("why", "") if r["tts"].get("instead_of") else "",
        "local_tts": tts_state.status() if tts_state is not None else {},
        "keys": keys,
        "problems": problems(r),
        "local_stt": {k: v for k, v in (local or {}).items() if k != "dir"},
        "stt_now": r["stt"]["name"],
        "turn_waits": [{"id": k, **v} for k, v in TURN_WAITS.items()],
        "chat_voices": [{"id": k, **v} for k, v in CHAT_VOICES.items()],
        "start_modes": [{"id": k, **v} for k, v in START_MODES.items()],
        "ready_modes": list(_ready_modes()),
        "hotkey": HOTKEY_TEXT,
        "design_example": lt.DESIGN_EXAMPLE,
        "design_line_example": lt.LINE_EXAMPLE,
        "design_count": lt.DESIGN_COUNT,
        "qualities": [{"id": k, **v} for k, v in lt.QUALITIES.items()],
    }


# ---------------------------------------------------------------- 出问题时给开发者看的（diagnostics，跟任务一起发云端）
# 2026-12-02：装成安装包以后他说“声音模型加载不了”，云端只有网页上一句“声音通道没连上”，看不出是哪一步坏的。
# 以后语音哪一步出错，都把这些一起记下来：开发者在云端直接看到原因，不用他描述、也不用他去翻日志。

RUNTIME_PACKAGES = ("pipecat-ai", "aiortc", "aioice", "av", "onnxruntime", "sherpa-onnx", "sherpa-onnx-core", "numpy")


def runtime_versions() -> str:
    """这个远黛用的是哪个 Python、哪些语音组件的哪一版（安装包和 git 版不一样时，一眼看出差在哪）。"""
    import platform
    import sys
    from importlib import metadata

    parts = [f"Python {platform.python_version()} ({sys.executable})"]
    for name in RUNTIME_PACKAGES:
        try:
            parts.append(f"{name} {metadata.version(name)}")
        except Exception:  # noqa: BLE001 — 没装
            parts.append(f"{name} 没装")
    return "；".join(parts)


def _addr_kind(addr: str) -> str:
    import ipaddress

    if addr.endswith(".local"):
        return "mdns"
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return "?"
    if ip.is_loopback:
        return "本机回环"
    if ip.is_link_local:
        return "链路本地"
    if ip.is_private or (ip.version == 4 and ip in ipaddress.ip_network("198.18.0.0/15")):
        return "局域网"
    return "公网"


def sdp_candidates(sdp: str) -> list[str]:
    """SDP 里的 ICE 候选地址，写成“udp 192.168.1.5 host（局域网）”。公网地址不写出来（只写“公网”）。"""
    out = []
    for line in (sdp or "").splitlines():
        line = line.strip()
        if not line.startswith("a=candidate:"):
            continue
        f = line[len("a=candidate:"):].split()
        if len(f) < 8:
            continue
        proto, addr, typ = f[2].lower(), f[4], f[7]
        kind = _addr_kind(addr)
        out.append(f"{proto} {addr if kind != '公网' else '公网地址'} {typ}（{kind}）")
    return out


# 远黛这边找网络地址的经过（aioice 开通话时找本机地址、一个个绑上去）：
# 2026-12-02 装好的版本里浏览器那边“一对也没试”、远黛这边一直没报错——远黛这边一个地址也没拿到，通话就一直干等。
ICE_NOTES: dict = {"found": [], "fallback": [], "bind": [], "error": ""}


def _mask(addr: str) -> str:
    kind = _addr_kind(addr)
    return f"{addr if kind != '公网' else '公网地址'}（{kind}）"


def route_addresses(use_ipv4: bool = True, use_ipv6: bool = True) -> list[str]:
    """不靠列网卡、换个办法找本机地址：问系统“去外网走哪个地址”（UDP 的 connect 不发任何包），再加上本机名对应的地址。"""
    import socket

    out: list[str] = []

    def add(a: str) -> None:
        a = (a or "").split("%")[0]
        kind = _addr_kind(a)            # 和 aioice 一样：IPv4 只去掉回环，IPv6 再去掉链路本地
        if a and a not in out and kind not in ("本机回环", "?") and \
                ((":" in a and use_ipv6 and kind != "链路本地") or (":" not in a and use_ipv4)):
            out.append(a)

    for fam, target in ((socket.AF_INET, ("8.8.8.8", 80)), (socket.AF_INET6, ("2001:4860:4860::8888", 80))):
        try:
            with socket.socket(fam, socket.SOCK_DGRAM) as s:
                s.connect(target)
                add(s.getsockname()[0])
        except OSError:
            pass
    try:
        for a in socket.gethostbyname_ex(socket.gethostname())[2]:
            add(a)
    except OSError:
        pass
    return out


def patch_ice(ice_module=None) -> None:
    """让 aioice 找本机地址更稳、出了问题有记录：
    列网卡（ifaddr）出错或一个都没找到时换 route_addresses() 再找；绑不上的地址和原因记进 ICE_NOTES。装一次就行。"""
    import logging

    if ice_module is None:
        import aioice.ice as ice_module
    if getattr(ice_module.get_host_addresses, "_yuandai", False):
        return
    orig = ice_module.get_host_addresses

    def get_host_addresses(use_ipv4: bool, use_ipv6: bool) -> list[str]:
        ICE_NOTES.update(found=[], fallback=[], bind=[], error="")
        try:
            found = list(orig(use_ipv4=use_ipv4, use_ipv6=use_ipv6))
        except Exception as e:  # noqa: BLE001
            found, ICE_NOTES["error"] = [], f"{type(e).__name__}: {e}"[:300]
        ICE_NOTES["found"] = found
        if not found:
            found = ICE_NOTES["fallback"] = route_addresses(use_ipv4, use_ipv6)
        return found

    get_host_addresses._yuandai = True  # type: ignore[attr-defined]
    ice_module.get_host_addresses = get_host_addresses

    class _BindNotes(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            try:
                msg = record.getMessage()
            except Exception:  # noqa: BLE001
                return
            if "Could not bind to" in msg:
                ICE_NOTES["bind"] = (ICE_NOTES["bind"] + [msg.split("Could not bind to", 1)[1].strip()[:200]])[-8:]

    lg = logging.getLogger(ice_module.__name__)
    lg.addHandler(_BindNotes(level=logging.INFO))
    if lg.getEffectiveLevel() > logging.INFO:
        lg.setLevel(logging.INFO)
        lg.propagate = False           # 只是为了记“绑不上”：别的 INFO 不往窗口里打


def ice_notes_text() -> str:
    """ICE_NOTES 写成一段话（公网地址只写“公网”）。"""
    n = ICE_NOTES
    lines = ["列网卡找到的地址：" + ("；".join(_mask(a) for a in n["found"]) or "一个也没有")
             + (f"（列网卡出错：{n['error']}）" if n["error"] else "")]
    if n["fallback"] or not n["found"]:
        lines.append("换办法找到的地址：" + ("；".join(_mask(a) for a in n["fallback"]) or "一个也没有"))
    if n["bind"]:
        bind = [re.sub(r"[0-9a-fA-F:.]{7,}", lambda m: _mask(m.group(0)).split("（")[0], b) for b in n["bind"]]
        lines.append("绑不上的：" + "；".join(bind))
    return "\n".join(lines)


def no_address_reason() -> str:
    """远黛这边一个地址都没拿到时，给他看的原因和办法。"""
    n = ICE_NOTES
    bind = " ".join(n["bind"])
    if n["bind"] and ("10013" in bind or "ermission" in bind or "拒绝" in bind or "权限" in bind):
        return ("远黛这边的网络被拦住了（系统不让它开通话用的网络端口）。常见原因是安全软件（火绒、360、电脑管家等）"
                "拦了远黛联网：在安全软件里把远黛（或它带的 python）放行，再点一次“语音”。")
    if n["bind"]:
        return "远黛这边开不了通话用的网络端口（" + n["bind"][0][:120] + "）。"
    return "远黛这边一个网络地址也没找到（电脑没联网，或网卡信息读不出来）。"


def ice_summary(local_sdp: str, remote_sdp: str, pairs: list[str] | None = None) -> str:
    """一次语音连接两边各给了哪些地址、试连的结果：判断是防火墙、虚拟网卡还是别的原因。"""
    mine, theirs = sdp_candidates(local_sdp), sdp_candidates(remote_sdp)
    lines = [f"远黛这边的地址（{len(mine)} 个）：" + ("；".join(mine) or "一个也没有"),
             f"浏览器那边的地址（{len(theirs)} 个）：" + ("；".join(theirs) or "一个也没有")]
    if pairs is not None:
        lines.append(f"试连（{len(pairs)} 对）：" + ("；".join(pairs) or "一对也没试"))
    lines.append(ice_notes_text())
    return "\n".join(lines)

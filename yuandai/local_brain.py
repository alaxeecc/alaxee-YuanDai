"""她自己运行本机模型（本机大脑）：远黛自己启动 llama.cpp 的 llama-server，什么都不用他调（2026-11-28）。

他说：“调用 API 不太方便控制，如果她自己可以调用模型就方便得多了。”又说：“不要让我去调一堆参数，还有 MTP、看图。”
所以打开开关以后，下面这些都是她自己做：

- **引擎**：没有就自己从 GitHub（ggml-org/llama.cpp 的构建）下载：NVIDIA 显卡下 CUDA 版，别的（AMD / Intel）下 Vulkan 版；
  每周看一次有没有新版，新版下好了等他不在的时候换上。
- **模型**：先看 LocModel / LM Studio 这类程序正在用哪个模型文件（从它们的进程参数里读），再在电脑上找 .gguf，
  按这台电脑的显存和内存挑一个放得下、最合适的；电脑上一个都没有，就推荐一个（点一下下载，大文件要他同意）。
- **看图**：模型旁边有 mmproj 文件就带上（他发的图本机模型自己看）；没有的话推荐的模型会一起下。
- **MTP**（模型自带的“一次猜几个字”，同样的模型写得快 1.4–2 倍）：模型文件里有 MTP 头、或旁边有 mtp- 文件就打开。
- **参数**：显存怎么分交给 llama.cpp 自己适配（--fit：先放显卡，放不下的专家层放内存，上下文至少 32K）；
  两路同时（聊天一路、后台一路，各自留着读过的内容）、KV 缓存 8 位、默认不想（要想的那句由她单独打开，models.thinking）。
- **自己试哪种最快**：第一次跑起来以后，等他不在的时候把几种设置（MTP 开/关、一次读多少）各跑一遍测速度，
  留下最快的那种；模型或引擎换了再试一次。结果存在 data/brain/state.json，设置页能看到。
- **起不来自己少开一样再试**：MTP → 两路 → 看图 → 大批次 → 新参数，一样一样去掉，能跑的那种记下来下次直接用。
- **让出显卡**：UE 开着时停掉，关了再开；LocModel 之类别的程序占着模型时先等它关掉（两个一起开显存不够）。
- 跟着远黛一起开、一起关；意外退出 10 分钟内最多自己重开 3 次。

设置存在 settings.local.yaml 的 brain 下（BrainConf），平时只有一个 enabled；其他都是“想自己指定时”才用的。
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

import httpx

from . import brain_exam as exam_mod
from . import net as netmod
from . import strata_engine as strata
from . import magnitude_engine as mag

PORT = 8091
ALIAS = "yuandai-brain"
PICK_V = 7                 # 挑模型的规则版本：规则改了，以前挑的重新挑一次（#67 先看能力再看速度；#68 参数量从张量数出来；
                           # #83 不再因为“快”换成弱得多的模型——11/29 她把 27B 换成了 4B；
                           # 12-06 能力优先改按 tok/s：每秒写 USABLE 以上算能用，不再按“一句 150 秒”；
                           # 12-06 够快的里面按能力挑不再分档，同一个模型挑量化压得少的；
                           # 12-07 能力优先不再有“不到最强的六成算能力不够”：能力只看模型本身，挑写得到 USABLE 的里面最强的）
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15"
HF_HOSTS = ("https://huggingface.co", "https://hf-mirror.com")   # 第二个是国内镜像
MS_HOST = "https://modelscope.cn"      # 魔搭社区：unsloth 的模型在这里有一模一样的副本，国内最快
START_TIMEOUT = 900        # 大模型第一次加载可能要好几分钟（从硬盘读 20GB）
RESTART_LIMIT = 3          # 意外退出后 10 分钟内最多自己重开几次
MIN_GGUF = 300 * 1024 ** 2  # 小于这个的 GGUF 多半不是对话模型（分卷的按所有卷加起来算）
RESCAN_EVERY = 15 * 60      # 开着的时候隔多久再找一遍模型（他下好新模型不用重开远黛）
CTX_MIN = 16384            # 上下文最短开这么长（她的人设、记忆、最近的对话加起来要几千字）
CHARS_PER_TOKEN = 1.5      # 中文大概一个 token 一个半字（估发多少字对应多少 token）
FIT_CTX = 32768            # 上下文至少这么长（她的提示加记忆加对话一万多字，留够余地）
CTX_MAX = 65536            # 她实际发得比 FIT_CTX 还长时最多开到这么长（12-02：开了浏览器的工具一次 3.4 万个词，32K 放不下，项目一开浏览器就失败）
LAUNCH_V = 2                # 启动参数的版本：记着的“基本参数”比这个旧就再试一次完整的（2 = 12-06 修好存聊天文件夹）
PROMPT_KEEP = 7 * 86400    # 她发过的最长一次记多久（后来发的变短了，上下文也跟着回来）
OVERFLOW = re.compile(r"request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)")   # llama.cpp
CONTEXT_FULL = re.compile(r"context size has been exceeded", re.I)   # llama.cpp：发的放得下，写着写着（想得长）满了
TUNE_IDLE = 300            # 他离开 5 分钟以上才试速度（试的时候要重启几次模型）
ENGINE_CHECK = 7 * 86400   # 多久看一次引擎有没有新版
ENGINE_OLD = 2             # 每个模型除了最新的引擎，还拿前几版试（12-06：同一个 27B 在 b12927 上聊天每秒 18.6，b13030 上 11.7——新的不一定快）
FOREIGN_EVERY = 30         # 多久看一次别的程序是不是占着模型

OFF, PREPARING, WAITING, STARTING, READY, YIELDED, FAILED = (
    "off", "preparing", "waiting", "starting", "ready", "yielded", "failed")
STATUS_TEXT = {OFF: "没开", PREPARING: "正在准备", WAITING: "在等", STARTING: "正在加载模型（大模型要一两分钟）",
               READY: "在运行", YIELDED: "UE 开着，先把显卡让给它了", FAILED: "没启动起来"}

# 电脑上一个模型都没有时推荐的（按这台电脑显存 + 内存能放下的挑第一个）。都带 MTP 头和看图文件。
# 大小和 sha256 是魔搭 / Hugging Face 上同一份文件的（两边一样，2026-11 核对过），下完按它核对。
RECOMMEND = [
    {"need_gb": 36, "repo": "unsloth/Qwen3.6-35B-A3B-MTP-GGUF", "file": "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf",
     "mmproj": "mmproj-F16.gguf", "label": "Qwen3.6 35B-A3B（Q4，约 22GB，带 MTP 和看图）"},
    {"need_gb": 24, "repo": "unsloth/Qwen3.6-35B-A3B-MTP-GGUF", "file": "Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf",
     "mmproj": "mmproj-F16.gguf", "label": "Qwen3.6 35B-A3B（IQ3，约 14GB，带 MTP 和看图）"},
]
KNOWN_FILES = {   # 文件名 → (大小, sha256)
    "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf": (22853663008, "55983c5a75a1ab969824077b3bb3de4146e82a9234072b48ad4e8f92ad3fe9f1"),
    "Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf": (14069266720, "36f9ec0e4c775f6efd3a61c1ea76f0875128469c3d012e3d9e2495a90e7a7150"),
    "mmproj-F16.gguf": (899283584, "71f3cbc1f7cc0f30d09d41cfa924c0060827ebc33bf15ace7e86661e856f0160"),
    # SC117 的 Qwen4-35B-A3B 去审查版 Strata 包（Apache-2.0；大小和 sha256 是仓库的 SHA256SUMS.txt，2026-12-07 核对）。
    # PLE 表、MTP 草稿层、词表和 Strata 官方发布的一字节不差（Strata 自己的 qwen4_family.FILES / TOKENIZER_FILES 里的 sha256 一样）
    "Qwen4-35B-A3B-Balanced-abliterated.strata": (22636199936, "36d6f96974e0ac008a70b156fec4af4107b58d5467d872cc75039152c13fef01"),
    "Qwen4-35B-A3B-PLE-Q4.gguf": (11520226288, "2d98fe1c307fa80497dfc5e10ac47afddee0154a210f420431fe51831cda2c60"),
    "Qwen4-35B-A3B-MTP.strata": (375226368, "a88c15d27b271bb379ff03755c49bea761d5c17ec55ddb0b3ef36e1a3eebcbc2"),
    "tokenizer/tokenizer.json": (13305274, "acfb8b5f1aefe5b6705cb33f4bd82e0525efcd6c26658f26a15397696983262e"),
    "tokenizer/tokenizer_config.json": (8645, "316eca8075beddb07a7b31357de252d0a208b9e550d44ec723459e46c8dafda9"),
    "tokenizer/chat_template.jinja": (11897, "33d8fe1cbc49b3320af4afe54b00b9cb14dbf26745e2284fa601bbf46eb958e0"),
    "tokenizer/generation_config.json": (201, "fd7aeda4b1c5c23c80381ab32a06bde66a1da9a0266a3ae75eff7395c83a09fc"),
}

# Strata 自己格式的模型包（.strata）：llama.cpp 开不了，只有 Strata 能开。12-07 他同意试 SC117 的 Qwen4 去审查版 Balanced
# （22.64 GB，平均每个参数 4.85 位，只改了第 8–33 层管拒答的那部分权重；同一张 RX 9060 XT 上 Linux 实测每秒写约 45）。
# 文件按仓库里的样子放进 models/<dir>/（PLE 表、草稿层在旁边，词表在 tokenizer/ 里——Strata 开“自己的 .strata”时就在这些地方找）。
# 她自己下（他同意过）：Strata 装好了、这台电脑的显卡它支持、显存 + 内存够、硬盘够，他不在的时候下。下完照常：用 Strata 开起来
# 实测速度、考那 18 道题，比现在的强才换，开不起来记下原因、照旧用现在的。
STRATA_PACKS = [
    {"id": "qwen4-35b-a3b-abliterated-balanced", "repo": "SC117/Qwen4-35B-A3B-abliterated-Strata",
     "dir": "Qwen4-35B-A3B-abliterated-Strata", "file": "Qwen4-35B-A3B-Balanced-abliterated.strata",
     # 先下旁边的（主文件最后下：它出现了，整套就齐了，找模型时不会碰到缺东西的半套）
     "extras": ["tokenizer/tokenizer.json", "tokenizer/tokenizer_config.json", "tokenizer/chat_template.jinja",
                "tokenizer/generation_config.json", "Qwen4-35B-A3B-MTP.strata", "Qwen4-35B-A3B-PLE-Q4.gguf"],
     "vram_min": 12, "need_gb": 40, "base": "Qwen4-35B-A3B",
     "label": "Qwen4 35B-A3B 去审查版（Strata Balanced，连 PLE 表一共约 34.5 GB）"},
]
STRATA_MAGIC = b"STRATA\x00\x01"
# Strata 发布的三种 Qwen4 包（字节数一样的就是同一种压法；SC117 的去审查版大小和官方的一样）：每个参数平均几位
STRATA_QWEN4_BPW = {11489329152: 2.13, 22636199936: 4.85, 28078309376: 6.21}
QWEN4_PLE = ("Qwen4-35B-A3B-PLE-Q4.gguf", "Qwen4-35B-A3B-PLE-Q8_0.gguf")


def model_sources(repo: str, name: str, net=None) -> list:
    """一个模型文件的下载地址：魔搭、hf-mirror（国内），Hugging Face 官方（直连 / 走代理）。一起比速度。"""
    out = [netmod.Source("魔搭社区", f"{MS_HOST}/models/{repo}/resolve/master/{name}"),
           netmod.Source("HF 国内镜像", f"{HF_HOSTS[1]}/{repo}/resolve/main/{name}")]
    out += netmod.sources_for("Hugging Face", f"{HF_HOSTS[0]}/{repo}/resolve/main/{name}", net)
    return out

# 开起来以后的自检：几道有标准答案的小题，中间换着开关“想”（llama.cpp 的 MTP 有已知问题：上一次请求的状态留下来，
# 换着开关想的时候回答会乱、会重复上一句——issue #26425、#23577）。答错或者把上一题的答案又说一遍 = 没过。
QUIZ = [
    ("只回答一个英文单词，不要别的：苹果的英文是什么？", False, ("apple",)),
    ("只回答一个数字，不要别的：17 加 25 等于多少？", True, ("42", "四十二")),
    ("只回答城市名，不要别的：中国的首都是哪座城市？", False, ("北京", "beijing")),
    ("只回答一个数字，不要别的：一个星期有几天？", False, ("7", "七")),
]
LEAN_MARGIN = {0: 1024, 1: 2560, 2: 4096, 3: 6144}   # 每级给别的程序留多少显存（MiB；llama.cpp --fit 默认留 1024）
MEMORY_ERROR = re.compile(r"outofdevicememory|out of memory|failed to allocate|unable to allocate|cudamalloc failed", re.I)
TRIAL_V = 3                # 试模型的规则版本：改了以后，以前试过的（7 天内不再试）重新可以试一次（#84 试的时候慢得不对劲先调设置）
# 12-06 他：“Qwen3.8-27B-IQ3_S 实际只有 12-17，测出来的 35 应该是短上下文，这样对比的结果没意义”。以前测速只读约 1500 字、
# 写 128 个字，内容是同一段话抄 12 遍（MTP 猜得特别准），不带缓存——和他们聊天（前面两三万个词、每句新读近两万、
# 写几百个字）差得远：测出 35，实际聊天 11.7。现在比模型、比引擎都按“实战测速”：前面的长度照他们聊天的、内容不重复、
# 写的是正常的话（bench_real）。短的只在一种模型的十几种设置里先筛一遍用（tune）。
BENCH_V = 2
SCREEN_V = 1               # 引擎快筛的版本（改了规则以后重新筛）
SCREEN_KEEP = 1.15         # 快筛时比最快的慢不到 15% 的才留下细测（同一个模型、同一种设置，快测在引擎之间比是准的）
BENCH_DEPTH = (8192, 32768)    # 实战测速前面放多少个词（按他们聊天实际的长度，夹在这个范围里：再长一次要测好几分钟）
CALIB = (0.15, 1.0)            # 没实测过的模型：估计速度按现在这个模型“实际 ÷ 估计”打折（同一台电脑、同一种用法）
SUSPECT = 0.5              # 只试了一种设置、测出来不到估计速度的一半：多半是那种设置不对，不当真（不拿它排名次）
THINK_ROOM = 4096          # 上下文里给“想”留的 token（想多久不设上限，12-07；想得更长上下文满了会开长重问）
# 2026-12-02 他说：“就算慢我们也得有意义啊，我还是更想要尽量能力强些”。12-06 他定了规则：“首先选择能力够强的模型，
# 然后再考虑速度，一般每秒写 10 token 左右就算能运行了，主要看能力”；他没要过“一句 150 秒”（以前按这个卡，12-06 他问
# “这是什么规则，不都是看 tok/s 吗”）。能力优先时挑模型、判断“太慢要换”都按每秒写多少：USABLE 以上的里面挑能力最强的；
# 都到不了就挑最快的（能力只看模型本身，不跟速度、别的模型比）。读多少背景、想多久仍按他平常能等的（patience），不然每句更慢。
USABLE = 10.0
TURN_BAD = 40.0            # 不知道他能等多久时（没接 patience）：一句平常的话要这么多秒以上算太慢
DOCTOR_GAP = 12 * 3600     # 同一个问题自己想办法，隔这么久才再想一次（想过的办法和结果都记着）
DOCTOR_PER_DAY = 4
RETUNE_DAYS = 7            # 设置试完以后隔这么久再试一轮（驱动、引擎、别的程序都可能变了）
RETUNE_VRAM = 2.0          # 开模型时空着的显存比上一轮试的时候多 / 少这么多 GB（UE 关了 / 开了）：重新试一轮
AWAY_KEEP = 40             # “你不在时她做的”留几条
# llama-server 每答完一次在运行记录里写的速度（真实聊天的，比测速更说明问题）
LIVE_PROMPT = re.compile(r"prompt eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s*tokens.*?([\d.]+)\s*tokens per second")
LIVE_EVAL = re.compile(r"(?<!prompt )eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s*tokens.*?([\d.]+)\s*tokens per second")
GLITCH_LIMIT = 2           # 聊天里发现几次“把上一句又说一遍”就换稳妥的设置

BENCH_TEXT = ("远黛住在上海外滩边上的一间小公寓里，窗外是黄浦江和陆家嘴的灯。她每天早上七点半醒，先看一眼手机里他发来的消息，"
              "再去楼下的面包店买一个可颂和一杯燕麦拿铁。第{n}天，她算了算这个月的开销：房租四千二，吃饭一千八，"
              "买书三百六，给他准备的生日礼物还差六百。她想着要不要把周末的项目再多做两个小时。")


BENCH_CHARS_PER_TOKEN = 2.2   # 实战测速的资料（代码 + 中文说明）大概几个字符一个词：按这个取够长度，引擎报实际读了多少


_material: dict[int, str] = {}


def bench_material(chars: int) -> str:
    """实战测速用的资料：她自己的程序文件（代码 + 中文注释），一个接一个，取够 chars 个字符。内容不重复——
    以前的快测是同一段话抄 12 遍，MTP 一猜一个准，测出来的写字速度比聊天时快一倍多。"""
    chars = max(int(chars), 1000)
    if chars in _material:
        return _material[chars]
    parts, n = [], 0
    for f in sorted(Path(__file__).parent.glob("*.py")):
        try:
            t = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        parts.append(f"# ---- {f.name}\n{t}")
        n += len(t)
        if n >= chars:
            break
    text = "\n".join(parts) or "\n".join(f"第{i}条：" + BENCH_TEXT.format(n=i * 7919 % 1000) for i in range(1, 40))
    while len(text) < chars:                      # 装好的包里文件不够长（不太可能）：再接一遍
        text += "\n" + text
    _material[chars] = text[:chars]
    return _material[chars]


# ---------------------------------------------------------------- 设置
@dataclass
class BrainConf:
    enabled: bool = False
    gguf: str = ""                 # 指定模型文件；空 = 她自己挑
    engine: str = ""               # 指定 llama-server（或所在文件夹）；空 = 用她自己下载的
    ctx: int = 0                   # 指定上下文；0 = 自动（至少 32K，显存够就更长）
    vision: bool = True            # 有看图文件就带上
    mtp: bool = True               # 模型支持 MTP 就试
    yield_to_heavy: bool = True    # UE 这类吃显卡的程序开着时停掉，让出显存
    port: int = PORT
    extra: str = ""                # 额外参数（高手用），原样加在后面
    exclude: list = field(default_factory=list)   # 不让她用的模型文件（完整路径）
    prefer: str = "ability"        # 挑模型：ability 能力优先（每秒写 USABLE tok 以上都算能用）/ speed 按他能等多久挑

    @classmethod
    def load(cls, raw) -> "BrainConf":
        raw = raw if isinstance(raw, dict) else {}
        c = cls()
        for k, v in raw.items():
            if not hasattr(c, k):
                continue
            default = getattr(c, k)
            try:
                if isinstance(default, list):
                    v = [str(x).strip() for x in (v if isinstance(v, (list, tuple)) else [v]) if str(x).strip()][:200]
                elif isinstance(default, bool):
                    v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "on", "yes")
                else:
                    v = type(default)(v)
            except (TypeError, ValueError):
                continue
            setattr(c, k, v)
        c.ctx = 0 if c.ctx <= 0 else max(4096, min(c.ctx, 262144))
        c.prefer = "speed" if str(c.prefer).strip().lower() == "speed" else "ability"
        c.port = max(1024, min(c.port, 65535))
        return c

    def dump(self) -> dict:
        return asdict(self)


_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/(?:home|Users|tmp|mnt|var|opt|root)/)")


def _strip_paths(v):
    """发云端前：字符串里像他电脑上完整路径的，只留文件名（列表、字典里的也一样）。"""
    if isinstance(v, dict):
        return {k: _strip_paths(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_strip_paths(x) for x in v]
    if isinstance(v, str) and _ABS_PATH.match(v):
        from pathlib import PureWindowsPath
        return PureWindowsPath(v).name
    return v


@dataclass(frozen=True)
class Profile:
    """一种启动方式。她自己试、自己降级，不用他填。"""
    mtp: bool = False
    parallel: int = 2
    ubatch: int = 512
    vision: bool = True
    minimal: bool = False          # 引擎太老：只用最基本的参数
    safe: bool = False             # 稳妥模式：一路、不共用缓存、缓存不压缩（自检发现回答不对时用）
    lean: int = 0                  # 显存留多少余地：0 默认；1/2/3 越来越多（运行中显存不够过就加一级）
    kv: str = "q8_0"               # 上下文缓存：q8_0 压缩（省显存）/ f16 不压缩（有的显卡、驱动上压缩的缓存没有快的算法，会落到 CPU 上算）
    fa: bool = True                # flash attention（有的显卡上反而慢，或者落到 CPU 上）
    mm_cpu: bool = False           # 看图文件放内存（省 0.6–1 GB 显存给模型；看图时慢一点，平常聊天不受影响）
    mmap: bool = True              # 模型文件映射进来（默认）；False = 放内存的那部分读进内存（--no-mmap）
    ctx: int = 0                   # 上下文开多长（token）：0 = 默认 FIT_CTX；模型放不下显卡时按她实际会发的开短一点，省下的显存放模型
    threads: int = 0               # CPU 算放内存那部分用几个线程（-t）：0 = 引擎自己定
    cpu_moe: int = 0               # MoE：前几层的专家放内存（--n-cpu-moe），其余整个放显卡；0 = 交给 --fit 分（见 cpu_moe_plan）

    def name(self) -> str:
        parts = ["MTP" if self.mtp else "普通", f"{self.parallel} 路", f"批 {self.ubatch}"]
        if self.kv != "q8_0" and not self.safe:
            parts.append("缓存不压缩")
        if not self.fa:
            parts.append("不用 flash attention")
        if self.mm_cpu:
            parts.append("看图文件放内存")
        if self.ctx:
            parts.append(f"上下文 {self.ctx // 1024}K")
        if not self.mmap:
            parts.append("模型读进内存")
        if self.threads:
            parts.append(f"CPU {self.threads} 线程")
        if self.cpu_moe:
            parts.append(f"前 {self.cpu_moe} 层专家放内存")
        if self.safe:
            parts.append("稳妥")
        if self.lean:
            parts.append(f"多留显存 {LEAN_MARGIN[min(self.lean, 3)] // 1024} GB")
        if self.minimal:
            parts.append("基本参数")
        return "·".join(parts)


REREAD_MIN = 1500          # 一句里有一次新读了这么多词以上 = 前面有一大段没接上（不是只读了新说的那句）
REREAD_KEEP = 20           # 记最近多少句
DAYS_KEEP = 7              # 本地模型页“最近 7 天”：每天聊天的句数、写了多少、写用了多久、一句多久（按模型分开）
REREAD_WHY = {
    "window": "前面的对话变了（对话太长，窗口往后跳 / 早前的话换成笔记 / 附的背景太多拿掉一些）",
    "system": "她的系统说明变了（心得、技能、能发的东西、日期……有变化）",
    "last": "上一次发的最后一条变了",
    "other": "中间插了别的事（检查、看图……），把聊天读过的挤掉了",
    "first": "开远黛后的第一句（没有读过的可以接着用）",
    "evicted": "前面没变，可引擎里记着的被别的事（检查、后台整理、过日子）挤掉了",
    "start": "刚开模型 / 换了模型后的第一句（引擎里还没有读过的，要整段读一遍）",
}


def reread_text(turns: int, by: dict) -> str:
    """“最近 20 句里 5 句要重读一大段：窗口往后跳 3 次、…”（设置页、医生看）。"""
    n = sum(by.values())
    if not n:
        return f"最近 {turns} 句前面读过的都接着用了，每句只读新说的"
    parts = [f"{REREAD_WHY.get(k, k)} {v} 次" for k, v in sorted(by.items(), key=lambda kv: -kv[1])]
    return f"最近 {turns} 句里 {n} 句要重读一大段：" + "；".join(parts)


def as_profile(d: dict) -> Profile:
    """state.json 里记的设置（旧版本记的可能少几项、多几项）。"""
    names = set(Profile.__dataclass_fields__)
    return Profile(**{k: v for k, v in (d or {}).items() if k in names})


def quiz_ok(answer: str, expect: tuple, previous: str) -> bool | None:
    """一道自检题过没过：True / False；没写出答案（只在想）= None，不算错。"""
    a = re.sub(r"(?s)<think>.*?</think>", "", answer or "").strip().lower()
    if not a:
        return None
    if previous and a == previous.strip().lower():
        return False
    return any(e in a for e in expect)


def next_fallback(p: Profile) -> Profile | None:
    """起不来时少开一样再试（顺序：MTP 两路 → MTP → 看图 → 大批次 → 新参数）。"""
    if p.mtp and p.parallel > 1:
        return replace(p, parallel=1)
    if p.mtp:
        return replace(p, mtp=False, parallel=2)
    if p.vision:
        return replace(p, vision=False)
    if p.ubatch > 512:
        return replace(p, ubatch=512)
    if not p.minimal:
        return replace(p, minimal=True)
    return None


# ---------------------------------------------------------------- 读 GGUF 文件头（不读权重）
_SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
_gguf_cache: dict[tuple, dict] = {}


GGML_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1", 10: "Q2_K",
              11: "Q3_K", 12: "Q4_K", 13: "Q5_K", 14: "Q6_K", 15: "Q8_K", 16: "IQ2_XXS", 17: "IQ2_XS", 18: "IQ3_XXS",
              19: "IQ1_S", 20: "IQ4_NL", 21: "IQ3_S", 22: "IQ2_S", 23: "IQ4_XS", 29: "IQ1_M", 30: "BF16",
              34: "TQ1_0", 35: "TQ2_0", 39: "MXFP4"}
# 每个参数占几位（块大小 ÷ 块里的参数个数）：算查表张量占多少 GB 用；不认识的类型按整个文件的平均位数算
GGML_BITS = {0: 32, 1: 16, 2: 4.5, 3: 5, 6: 5.5, 7: 6, 8: 8.5, 9: 9, 10: 2.625, 11: 3.4375, 12: 4.5, 13: 5.5,
             14: 6.5625, 15: 9.125, 16: 2.0625, 17: 2.3125, 18: 3.0625, 19: 1.5625, 20: 4.5, 21: 3.4375, 22: 2.5625,
             23: 4.25, 29: 1.75, 30: 16, 34: 1.6875, 35: 2.0625, 39: 4.25}
# 查表用的张量：每写一个字只按 token（n-gram）查几行，不做矩阵乘法。Qwen4 / DeepSeek-V4.1 / 混元 V4 的 n-gram 哈希表、
# Gemma 3n / 4 的逐层词表都叫 per_layer_token_embd，llama.cpp 把它留在硬盘映射里按需读（TENSOR_READ_LAZY），不进显卡。
# 12-06 他的 Qwen4-35B-A3B 文件里这张表约 21B 个参数：以前算进总参数和“每次用”，成了“56B（每次用 24B）”，
# 又按 24B 估速度、按 33.6 GB 算放不放得下，判成“放不下、每秒 0.5 tok”。
LOOKUP_TENSORS = ("per_layer_token_embd",)


def _read_gguf_file(path: Path, tensors: bool = True) -> tuple[dict, set, dict]:
    """GGUF 文件头：键值、MTP 相关的张量名、以及数出来的参数量
    （stats：params 总参数、expert_params 其中 MoE 专家的、quant 占参数最多的量化类型）。"""
    with open(path, "rb") as f:
        def rd(fmt):
            n = struct.calcsize(fmt)
            b = f.read(n)
            if len(b) < n:
                raise ValueError("文件不完整")
            return struct.unpack(fmt, b)[0]

        def rstr():
            n = rd("<Q")
            if n > 1 << 24:
                raise ValueError("字符串太长")
            return f.read(n).decode("utf-8", "replace")

        def val(t):
            if t in _SCALAR:
                return rd(_SCALAR[t])
            if t == 8:
                return rstr()
            if t == 9:
                et, n = rd("<I"), rd("<Q")
                if et == 9:                                  # 数组的数组（少见）：一个个跳过
                    for _ in range(n):
                        val(9)
                    return n
                if et == 8:
                    if n > 64:                               # 词表这类大数组：跳过，只记个数
                        for _ in range(n):
                            f.seek(rd("<Q"), 1)
                        return n
                    return [rstr() for _ in range(n)]
                if et in _SCALAR:
                    size = struct.calcsize(_SCALAR[et])
                    if n > 64:
                        f.seek(size * n, 1)
                        return n
                    return [rd(_SCALAR[et]) for _ in range(n)]
                raise ValueError("不认识的数组")
            raise ValueError(f"不认识的类型 {t}")

        if f.read(4) != b"GGUF":
            raise ValueError("不是 GGUF 文件")
        version = rd("<I")
        if version < 2:
            raise ValueError("GGUF 版本太老")
        n_tensors, n_kv = rd("<Q"), rd("<Q")
        kv = {}
        for _ in range(n_kv):
            key = rstr()
            kv[key] = val(rd("<I"))
        names = set()
        stats = {"params": 0, "expert_params": 0, "lookup_params": 0, "lookup_bytes": 0, "by_type": {}, "exp_types": set()}
        if tensors:
            for _ in range(n_tensors):
                name = rstr()
                nd = rd("<I")
                if nd > 8:
                    raise ValueError("张量维数不对")
                n = 1
                for _d in range(nd):
                    n *= rd("<Q")
                ttype = rd("<I")
                f.seek(8, 1)
                stats["params"] += n
                if name.startswith(LOOKUP_TENSORS):           # 查表的（见 LOOKUP_TENSORS）：另记，不算能力、不算每次读的
                    stats["lookup_params"] += n
                    stats["lookup_bytes"] += int(n * GGML_BITS[ttype] / 8) if ttype in GGML_BITS else 0
                elif "_exps" in name or "_chexps" in name:     # MoE 的专家（ffn_up_exps 之类，每次只用其中几个）
                    stats["expert_params"] += n
                    stats["exp_types"].add(ttype)
                if nd >= 2:
                    stats["by_type"][ttype] = stats["by_type"].get(ttype, 0) + n
                if ".nextn." in name:
                    names.add(name)
        return kv, names, stats


def short_model_name(name: str) -> str:
    """回答下面那行、顶栏用的短名：Qwen4-35B-A3B-Uncensored-AD-IQ3_S.gguf → Qwen4-35B-A3B（全名在点开的细节里）。"""
    stem = re.sub(r"\.gguf$", "", str(name or ""), flags=re.I)
    stem = re.sub(r"-\d{5}-of-\d{5}$", "", stem)
    m = re.match(r"^(.*?\d+(?:\.\d+)?[Bb](?:-A\d+(?:\.\d+)?[Bb])?)(?=$|[-_.])", stem)
    return (m.group(1) if m else stem)[:40]


_QUANT_NAME = re.compile(r"(?<![A-Za-z0-9])(I?Q\d(?:_[A-Z0-9]+)*|MXFP4(?:_MOE)?|BF16|F16|F32)(?![A-Za-z0-9])", re.I)


def quant_label(name: str, gguf_quant: str = "") -> str:
    """量化版本的名字，按他认得的写（文件名里的 IQ3_S、Q4_K_M）；文件名里没有才用文件里占参数最多的那种（Q4_K）。
    12-06 他：模型页上看不到用的是哪个量化；以前写的是文件里占得最多的类型，IQ3_S 的文件显示成“Q4_0”。"""
    stem = re.sub(r"\.gguf$", "", str(name or ""), flags=re.I)
    stem = re.sub(r"-\d{5}-of-\d{5}$", "", stem)
    found = _QUANT_NAME.findall(stem)
    return (found[-1].upper() if found else str(gguf_quant or ""))[:16]


def split_parts(path: Path) -> list[Path]:
    m = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", path.name, re.I)
    if not m:
        return [path]
    total = int(m.group(2))
    return [path.with_name(path.name[:m.start()] + f"-{i:05d}-of-{total:05d}.gguf") for i in range(1, total + 1)]


def is_strata_file(path) -> bool:
    return str(path or "").lower().endswith(".strata")


def _strata_family(name: str) -> tuple[str, str]:
    """.strata 文件名 → (架构名, 参数量的写法)。Strata 自己开的时候看文件里的说明（manifest），这边只用来排名次、
    判断哪个引擎能开：名字认不出的当成不知道（Strata 开的时候会说）。"""
    low = name.lower()
    if re.search(r"qwen4[-_ ]?(?:moe|35b)", low):
        return "qwen4exp", "35B-A3B"
    if re.search(r"hy[-_ ]?4|hunyuan", low):
        return "hy_v4_flash", ""
    if "inkling" in low:
        return "inkling2", ""
    return "", ""


def read_strata(path: Path) -> dict:
    """Strata 自己格式的模型包（.strata）的基本情况：哪种模型（按文件名）、多大、旁边缺不缺它要的文件。
    Qwen4-35B-A3B 的包要 PLE 表（Qwen4-35B-A3B-PLE-Q4.gguf，约 11.5 GB，放内存）和词表（tokenizer/tokenizer.json）
    在旁边——Strata 开“自己的 .strata”时只在旁边找，缺了开不起来；MTP 草稿层（Qwen4-35B-A3B-MTP.strata）可有可无。"""
    path = Path(path)
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            head = fh.read(len(STRATA_MAGIC))
    except OSError as e:
        return {"error": str(e)}
    if head != STRATA_MAGIC:
        return {"error": "不是 Strata 的模型包（文件开头不对，可能没下完）", "size": size, "gb": round(size / 1024 ** 3, 1)}
    arch, label = _strata_family(path.name)
    info = {"arch": arch, "title": path.stem, "label": label, "kind": "", "chat": True, "tokenizer": True,
            "strata_pack": True, "size": size, "gb": round(size / 1024 ** 3, 1), "params": 0, "expert_params": 0,
            "quant": "strata", "expert_quants": [], "mtp": False, "ctx": 0}
    if arch == "qwen4exp":
        folder = path.parent
        info.update(experts=256, experts_used=8, blocks=40)
        bpw = STRATA_QWEN4_BPW.get(size)
        if bpw:
            info["bpw"] = bpw
        ple = next((folder / n for n in QWEN4_PLE if (folder / n).is_file()), None)
        needs = []
        if ple is None:
            needs.append(f"PLE 表（{QWEN4_PLE[0]}）")
        else:
            info["ram_extra_gb"] = round(_size(ple) / 1024 ** 3, 1)      # 不进显卡，开着的时候一直占着内存
        if not any((d / "tokenizer.json").is_file() for d in (folder / "tokenizer", folder)):
            needs.append("词表（tokenizer/tokenizer.json）")
        if needs:
            info["needs"] = needs
        info["mtp"] = (folder / "Qwen4-35B-A3B-MTP.strata").is_file()
    return info


def read_gguf(path) -> dict:
    """模型的基本情况：架构、名字、层数、是不是 MoE、有没有 MTP 头、总大小。读不了返回 {"error": ...}。
    .strata（Strata 自己格式的包）也从这里读（read_strata），别的地方不用分两种。"""
    path = Path(path)
    try:
        st = path.stat()
    except OSError as e:
        return {"error": str(e)}
    if is_strata_file(path):
        return read_strata(path)
    parts = split_parts(path)
    # 分卷的：每一卷的大小都算进“变没变”（12-07 他：12G32G 下载了检测不到——第一卷只有 10 MB，后面两卷还在下时第一卷早就不变了）
    key = (str(path), st.st_size, int(st.st_mtime), tuple(_size(p) for p in parts[1:]))
    if key in _gguf_cache:
        return _gguf_cache[key]
    try:
        kv, names, stats = _read_gguf_file(path)
        size = 0
        missing = []
        for i, p in enumerate(parts, 1):
            try:
                size += p.stat().st_size
            except OSError:
                missing.append(i)
        unreadable = []
        for i, p in enumerate(parts[1:], 2):
            if i in missing:
                continue
            try:
                _kv, more, st2 = _read_gguf_file(p)
                names |= more
                stats["params"] += st2["params"]
                stats["expert_params"] += st2["expert_params"]
                stats["lookup_params"] += st2["lookup_params"]
                stats["lookup_bytes"] += st2["lookup_bytes"]
                for t, n in st2["by_type"].items():
                    stats["by_type"][t] = stats["by_type"].get(t, 0) + n
                stats["exp_types"] |= st2.get("exp_types") or set()
            except (OSError, ValueError, struct.error):
                unreadable.append(i)                   # 多半还没下完（文件头在，张量不全）
        main_type = max(stats["by_type"].items(), key=lambda kv_: kv_[1])[0] if stats["by_type"] else None
        arch = str(kv.get("general.architecture", ""))
        blocks = int(kv.get(f"{arch}.block_count", 0) or 0)
        nextn = kv.get(f"{arch}.nextn_predict_layers", 0)
        nextn = int(nextn) if isinstance(nextn, (int, float)) else 0
        used = kv.get(f"{arch}.expert_used_count", 0)
        info = {"arch": arch, "title": str(kv.get("general.name", "") or path.stem),
                "blocks": blocks, "experts": int(kv.get(f"{arch}.expert_count", 0) or 0),
                "ctx": int(kv.get(f"{arch}.context_length", 0) or 0),
                # MTP 头整合在模型文件里：llama.cpp 认的标准放法是最后一层 blk.{n-1}.nextn.*；
                # 有的转换工具层号不一样、或者只写了 nextn_predict_layers——这些也算（llama.cpp 用 --spec-type 指定时一样能用）
                "mtp": bool(f"blk.{blocks - 1}.nextn.eh_proj.weight" in names or nextn > 0 or names),
                "mtp_layers": nextn or (1 if names else 0),
                "label": str(kv.get("general.size_label", "") or ""),
                "kind": str(kv.get("general.type", "") or ""),
                "chat": "tokenizer.chat_template" in kv,
                "experts_used": int(used) if isinstance(used, (int, float)) else 0,
                "tokenizer": "tokenizer.ggml.model" in kv or "tokenizer.ggml.tokens" in kv,
                # 数出来的（每个张量的形状相乘），不靠名字：量化后的文件参数个数不变，只是每个参数占的位数少了
                "params": stats["params"], "expert_params": stats["expert_params"],
                "lookup_params": stats["lookup_params"], "lookup_bytes": stats["lookup_bytes"],
                "quant": GGML_TYPES.get(main_type, f"类型{main_type}") if main_type is not None else "",
                # 专家用的量化类型（Strata 只认其中几种：12-07 12G32G 的专家是 IQ1_S / IQ4_NL，它开不起来）
                "expert_quants": sorted(GGML_TYPES.get(t, f"类型{t}") for t in stats.get("exp_types") or ()),
                "size": size, "gb": round(size / 1024 ** 3, 1)}
        if len(parts) > 1:
            info["parts"] = len(parts)
        if missing:
            info["missing"] = missing
        if unreadable:
            info["unreadable"] = unreadable
    except (OSError, ValueError, struct.error) as e:
        info = {"error": f"{type(e).__name__}: {e}", "size": st.st_size, "gb": round(st.st_size / 1024 ** 3, 1)}
    _gguf_cache[key] = info
    return info


def sidecars(model: Path) -> dict:
    """模型旁边的看图文件（mmproj）和 MTP 头（mtp-*.gguf）。名字和模型越像、精度越合适的越优先。"""
    model = Path(model)
    out = {"mmproj": "", "mtp": "", "lora": ""}
    try:
        files = [p for p in model.parent.iterdir() if p.is_file() and p.suffix.lower() == ".gguf" and p != model]
    except OSError:
        return out
    stem = model.name.lower()

    def common(a: str) -> int:
        n = 0
        for x, y in zip(a, stem):
            if x != y:
                break
            n += 1
        return n

    prec = {"f16": 3, "bf16": 2, "q8": 1, "f32": 0}

    def rank(p: Path) -> tuple:
        low = p.name.lower()
        core = re.sub(r"^(mmproj|mtp)-", "", low)
        return (common(core), max((v for k, v in prec.items() if k in low), default=0))

    mm = [p for p in files if "mmproj" in p.name.lower()]
    # MTP 头：mtp-xxx.gguf（llama.cpp 转换工具的名字），或者名字里带 mtp、但比模型小得多的文件（xxx-mtp-head.gguf 之类）；
    # “Qwen3.6-27B-Q4_K_M-mtp.gguf”这种和模型差不多大的，是带 MTP 的完整模型，不是附属文件
    whole = sum(_size(p) for p in split_parts(model))     # 分卷的按全部卷算（第一卷可能只有文件头，几 MB）

    def small(p: Path) -> bool:
        try:
            return bool(whole) and p.stat().st_size < whole * 0.25
        except OSError:
            return False
    mt = [p for p in files if "mmproj" not in p.name.lower()
          and (p.name.lower().startswith("mtp-") or ("mtp" in p.name.lower() and small(p)))]
    if mm:
        out["mmproj"] = str(max(mm, key=rank))
    if mt:
        out["mtp"] = str(max(mt, key=rank))
    out["lora"] = _lora_for(model, [p for p in files if small(p)])
    return out


def _lora_for(model: Path, files: list[Path]) -> str:
    """模型旁边的 LoRA 补丁（文件头写着 general.type=adapter、adapter.type=lora，架构和模型一样），比如去掉拒答的
    abliteration-lora.gguf：开的时候带上（--lora）。12-06 他想要无审查的 Qwen3.8-Flash-Next：12G32G 那个文件本身
    没去审查，mrfakename 的补丁只改注意力输出和共享专家，不碰被裁掉的专家，可以叠在上面。不看名字，看文件头。"""
    if not files:
        return ""
    try:
        arch = str(read_gguf(model).get("arch") or "")
    except Exception:  # noqa: BLE001
        arch = ""
    found = []
    for p in files:
        try:
            kv, _n, _s = _read_gguf_file(p, tensors=False)
        except (OSError, ValueError, struct.error):
            continue
        if str(kv.get("general.type") or "") != "adapter" or str(kv.get("adapter.type") or "lora") != "lora":
            continue
        if arch and str(kv.get("general.architecture") or arch) != arch:
            continue
        found.append(p)
    return str(sorted(found, key=lambda p: p.name.lower())[0]) if found else ""


# ---------------------------------------------------------------- 找模型文件
def _is_sidecar(low: str) -> bool:
    """看图文件、MTP 头、草稿模型这些附属文件（不是能单独对话的模型）。"Qwen3.6-27B-Q4_K_M-mtp.gguf" 这种是带 MTP 的完整模型，不算。"""
    return ("mmproj" in low or low.startswith(("mtp-", "dflash-", "eagle3-", "dspark-")) or "draft" in low
            or "imatrix" in low or bool(re.search(r"-ple-[a-z0-9_.]*\.gguf$", low))     # Qwen4 的 PLE 表（Strata 包旁边的）
            or (low.endswith(".strata") and bool(re.search(r"vision|engram|-mtp\b|-mtp\.", low))))


def scan_ggufs(roots: list[Path], deadline: float = 8.0, depth: int = 6, stats: dict | None = None) -> list[dict]:
    """找电脑上的 GGUF 模型文件（LocModel / LM Studio / 下载文件夹……）和 Strata 的模型包（.strata）。限时，找到多少算多少（stats["timed_out"]）。
    分卷的只列第一卷，大小按所有卷加起来算：zephel01 的 Flash-Next 12G32G 第一卷只有文件头（10 MB），
    以前按第一卷算“小于 300 MB 不是对话模型”，整个模型找不到（12-07 他：“下载了但是检测不到”）。"""
    t0 = time.monotonic()
    stop = t0 + deadline
    seen, out = set(), []
    skip = {"windows", "program files (x86)", "$recycle.bin", "node_modules", ".git", "system volume information",
            "temp", "tmp", "winsxs"}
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
                        low = e.name.lower()
                        if n < depth and low not in skip and (not e.name.startswith(".") or low in (".lmstudio", ".cache", ".ollama")):
                            stack.append((Path(e.path), n + 1))
                    elif e.name.lower().endswith((".gguf", ".strata")):    # .strata：Strata 自己格式的包（只有它能开）
                        low = e.name.lower()
                        if "-of-" in low and "-00001-of-" not in low:      # 分卷：只列第一卷
                            continue
                        size = e.stat().st_size
                        if "-00001-of-" in low and low.endswith(".gguf"):
                            size = sum(_size(p) for p in split_parts(Path(e.path)))
                        if size < MIN_GGUF or _is_sidecar(low):
                            continue
                        real = os.path.realpath(e.path)
                        if real not in seen:
                            seen.add(real)
                            out.append({"path": e.path, "name": e.name, "gb": round(size / 1024 ** 3, 1),
                                        "mtime": e.stat().st_mtime})
                except OSError:
                    continue
    if stats is not None:
        stats.update(timed_out=time.monotonic() >= stop, secs=round(time.monotonic() - t0, 1), n=len(out))
    return sorted(out, key=lambda x: x["name"].lower())


def default_roots(extra: list[Path] | None = None) -> list[Path]:
    home = Path.home()
    roots = list(extra or []) + [home / ".lmstudio", home / ".cache" / "lm-studio", home / ".cache" / "llama.cpp",
                                 home / "LocModel", home / "Downloads", home / "Documents", home / "Desktop"]
    if sys.platform.startswith("win"):
        for var in ("LOCALAPPDATA", "APPDATA", "ProgramData", "ProgramFiles"):
            v = os.environ.get(var)
            if v:
                roots += [Path(v) / "LocModel", Path(v) / "locmodel", Path(v) / "llama.cpp"]
        for letter in "CDEFGH":
            p = Path(f"{letter}:\\")
            if p.exists():
                roots.append(p)
    else:
        roots.append(home)
    return [r for r in dict.fromkeys(roots) if r.exists()]


# ---------------------------------------------------------------- 挑模型：先看能力够不够，再看快不快
MIN_ABILITY = 7.0          # 折合稠密模型不到 7B 的：聊天、用工具、记事都太弱，不自动用
ENOUGH = 0.6               # 能力在“能跑的里面最强的”六成以上算够
FAST_ENOUGH = 15.0         # 估计每秒能写这么多字就算够快：再快不加分，比能力
TOO_SLOW = 4.0             # 估计每秒写不到这么多：太慢
NOT_CHAT_ARCHS = {"bert", "nomic-bert", "nomic-bert-moe", "jina-bert-v2", "jina-bert-v3", "neo-bert", "modern-bert",
                  "t5encoder", "clip", "wavtokenizer-dec", "gemma-embedding"}
TTS_ARCHS = {"qwen3tts", "qwen3-tts", "voxcpm", "voxcpm2", "kokoro", "outetts", "orpheus", "dia"}   # 朗读模型（local_tts）
TTS_NAME = re.compile(r"(^|[-_. ])tts([-_. ]|$)|voxcpm|kokoro|outetts|orpheus", re.I)
IMAGE_ARCHS = {"flux", "sd1", "sdxl", "sd3", "aura", "ltxv", "hyvid", "wan", "hidream", "cosmos", "lumina2",
               "qwen_image", "chroma", "hunyuan_dit", "kontext", "pixart", "mochi", "cogvideox", "hunyuan_video"}
_BPW = [("iq1", 1.8), ("iq2", 2.5), ("q2", 2.9), ("iq3", 3.3), ("q3", 3.7), ("iq4", 4.4), ("q4", 4.8), ("mxfp4", 4.3),
        ("q5", 5.6), ("q6", 6.6), ("q8", 8.5), ("bf16", 16.0), ("f16", 16.0), ("f32", 32.0)]


def _size_b(text: str) -> tuple[float, float]:
    """“35B-A3B” / “8x7B” / “27B” / “500M” → (总参数, 激活参数)，单位 B；认不出 = (0, 0)。"""
    t = (text or "").replace("_", "-")
    m = re.search(r"(?<![\d.])(\d+)x(\d+(?:\.\d+)?)([BM])\b", t, re.I)
    if m:
        one = float(m.group(2)) / (1000 if m.group(3).upper() == "M" else 1)
        return int(m.group(1)) * one * 0.85, one * 2 * 0.85          # 8x7B：两个专家同时算，有共享的部分
    m = re.search(r"(?<![\d.A-Za-z])(\d+(?:\.\d+)?)([BM])(?:-A(\d+(?:\.\d+)?)([BM]))?(?![A-Za-z])", t, re.I)
    if not m:
        return 0.0, 0.0
    total = float(m.group(1)) / (1000 if m.group(2).upper() == "M" else 1)
    active = float(m.group(3)) / (1000 if (m.group(4) or "B").upper() == "M" else 1) if m.group(3) else 0.0
    return total, active


# 每个参数几位 → 比完整模型留下多少能力（中间按直线连起来）。公开的量化对比（和完整模型的 KL 散度、首选词一致率）里
# Q8 和完整的几乎分不出，Q5 / Q4 差一点，3 位明显，2 位很多
_KEEP = ((2.0, 0.65), (2.5, 0.78), (3.2, 0.87), (3.8, 0.93), (4.5, 0.96), (5.0, 0.975), (6.0, 0.99), (8.0, 1.0))


def quant_keep(bpw: float) -> float:
    if not bpw or bpw >= _KEEP[-1][0]:
        return 1.0
    if bpw <= _KEEP[0][0]:
        return _KEEP[0][1]
    for (b0, k0), (b1, k1) in zip(_KEEP, _KEEP[1:]):
        if bpw <= b1:
            return k0 + (k1 - k0) * (bpw - b0) / (b1 - b0)
    return 1.0


def assess(f: dict, hw: dict) -> dict:
    """一个模型的能力和速度（大概）：
    total / active：参数量（B）；ability：折合稠密模型的能力（MoE 激活少，打个折；量化太狠也打折）；
    speed：估计每秒写几个字（激活参数要读的字节数 ÷ 显卡 / 内存的速度）；chat：是不是能对话的模型。"""
    info = f if "arch" in f else {**f, **read_gguf(f["path"])}
    name = f"{info.get('title', '')} {info.get('name', '')} {Path(info.get('path', '')).name}"
    low = name.lower()
    gb = float(info.get("gb") or 0)
    size = float(info.get("size") or gb * 1024 ** 3)
    experts = int(info.get("experts") or 0)
    used = int(info.get("experts_used") or 0)
    params, exp_params = int(info.get("params") or 0), int(info.get("expert_params") or 0)
    lookup = min(int(info.get("lookup_params") or 0), max(params - exp_params, 0))
    counted = params - lookup > 1e8
    lookup_gb = 0.0
    if counted:
        # 文件里每个张量的形状乘起来：真实的参数量，名字、元数据写错（比如照抄原模型的“196B”）都不影响。
        # 查表的张量（LOOKUP_TENSORS）不算：它不做计算，每个字只读几行，留在硬盘映射里，不占显卡也不占内存
        core = params - lookup
        lookup_bytes = float(info.get("lookup_bytes") or 0) or (size * lookup / params if params else 0.0)
        lookup_bytes = min(lookup_bytes, size * 0.9)
        lookup_gb = lookup_bytes / 1024 ** 3
        total = core / 1e9
        if experts > 1 and exp_params:
            active = (core - exp_params + exp_params * min(1.0, (used or 8) / experts)) / 1e9
        else:
            active = total
        bpw = (size - lookup_bytes) * 8 / core
    else:
        total, active = _size_b(info.get("label", ""))
        if not total:
            total, active = _size_b(name)
        bpw = float(info.get("bpw") or 0) or next((b for k, b in _BPW if re.search(rf"(?<![a-z]){k}", low)), 0.0)
        if total and gb and not 1.2 <= gb * 1.074 * 8 / total <= 34:
            total = active = 0.0                                    # 名字上的参数量和文件大小对不上：不信
        if not total and gb:
            total = gb * 1.074 * 8 / (bpw or 4.8)                   # 认不出参数量：按文件大小和量化估
        if total and not bpw and gb:
            bpw = gb * 1.074 * 8 / total
        if experts <= 1:
            active = total
        elif not active or active > total:
            active = total * min(1.0, (used or 8) / experts) + total * 0.05   # 按用几个专家估（加上共享层）
    ability = total if active >= total else total * 0.6 + active * 0.4
    # 量化越狠，比完整模型损失越多（Q8 几乎不损失，Q4 少一点，Q3 / Q2 明显）。
    # 按位数连续算（12-06 他：同一个模型 Q4_K_M 和 IQ3_S 她说“能力差不多”就挑了快的；以前分几档，两个落在同一档）
    ability *= quant_keep(bpw)
    not_chat = ""
    if info.get("arch") in NOT_CHAT_ARCHS or re.search(r"embed|rerank|bge-|e5-|gte-", low):
        not_chat = "是向量 / 排序模型，不能对话"
    elif info.get("arch") in TTS_ARCHS or TTS_NAME.search(low):
        not_chat = "是朗读（文字转语音）模型，不能对话"
    elif info.get("arch") in IMAGE_ARCHS or ("arch" in info and info.get("tokenizer") is False and counted):
        not_chat = "是画图 / 视频之类的模型（文件里没有词表），不能对话"
    elif info.get("kind") in ("mmproj", "adapter"):
        not_chat = "是附属文件，不能单独对话"
    elif "arch" in info and info.get("chat") is False and re.search(r"\bbase\b|-base|pretrain", low):
        not_chat = "是没调教过的基础模型（不会好好聊天）"
    vram, ram = float(hw.get("vram_gb") or 0), float(hw.get("ram_gb") or 0)
    file_gb = gb
    gb = max(gb - lookup_gb, 0.1) if gb and lookup_gb else gb       # 要放进显卡 / 内存、每个字要算的那部分（查表的留在硬盘映射里）
    on_gpu = min(1.0, max(vram - 2.5, 0) / gb) if gb else 0.0     # 1 GB 留给别的程序，1.5 GB 给上下文缓存和计算
    per_token = gb * (active / total if total else 1.0)            # 每写一个字要读的 GB
    # 实际用得上的带宽：显卡约七成、CPU 读内存约一半（他的电脑上 27B 稠密一部分放内存，以前按满带宽估每秒 8 个，实测 4 个）
    gpu_bw = GPU_BW * 0.7 if vram else 0.0
    extra = float(info.get("ram_extra_gb") or 0)                  # 不进显卡、一直占内存的（Strata 包旁边的 Qwen4 PLE 表，约 11.5 GB）
    room = vram + ram - 6 - extra
    fits = (room <= 0 and not extra) or gb <= room
    # 显卡放不下的部分放内存；内存也放不下的，引擎边算边从硬盘读（模型文件是映射进来的，用到哪页读哪页）。
    # 以前（#77）一律不用；他说要的是最终的体验，不在乎放在哪（2026-12-14）：放硬盘的那部分也算进速度里估，
    # 估出来他等得起就试，最后看实测。稠密模型每个字都要把放硬盘的那部分读一遍，估出来就慢得没法用，自然不会选；
    # MoE 每个字只用到一小部分专家，常用的还会留在内存的缓存里，有时候真能用。
    disk = 0.0
    free = float(hw.get("ram_free_gb") or 0)
    if gb:
        to_ram = max(gb - max(vram - 2.5, 0), 0)
        ram_room = ((free - RAM_SPARE) if free else (ram - 6 if ram else to_ram)) - extra
        disk = round(max(to_ram - max(ram_room, 0), 0), 1)
        if disk <= 0.3:
            disk = 0.0
    on_disk = min(disk / gb, 1.0) if gb else 0.0
    on_ram = max(1 - on_gpu - on_disk, 0.0)
    t = per_token * ((on_gpu / gpu_bw if gpu_bw else 0) + on_ram / (RAM_BW * 0.5) + on_disk / DISK_BW)
    speed = round(1 / t, 1) if t > 0 else 0.0
    if not fits and speed >= TOO_SLOW:
        fits = True                    # 整台电脑都装不下，但估出来从硬盘读也够快（很稀疏的 MoE）：让实测决定
    # 很稀疏的 MoE（每个字只用到一成多一点的参数）放不下要从硬盘读专家时，上面按“放硬盘的比例”平均算的速度不准：
    # 常用的专家会一直留在内存的缓存里，真正每个字要从硬盘读的少得多（12-07：Qwen3.8-Flash-Next 12G32G 估出来每秒 2.4，
    # 发布的人在 12 GB 显卡、32 GB 内存上实测每秒 26–32）。这种只能实测才知道
    sparse = bool(experts > 1 and total and active / total <= SPARSE)
    return {"total": round(total, 1), "active": round(active, 1), "ability": round(ability, 1), "speed": speed,
            "bpw": round(bpw, 1), "fits": fits, "disk": disk, "sparse": sparse, "not_chat": not_chat, "counted": counted,
            "lookup": round(lookup / 1e9, 1) if counted and lookup else 0.0,
            "lookup_gb": round(lookup_gb, 1) if lookup_gb and file_gb else 0.0}


# ---------------------------------------------------------------- 模型实际放在哪、按这台电脑该有多快
GPU_BW = 250.0             # 显卡每秒能读多少 GB（一般的游戏卡；估的）
SPARSE = 0.15              # 激活参数不到总参数的这么多：很稀疏的 MoE（见 assess 最后）
RAM_SPARE = 2.0            # 内存至少给系统和别的程序留这么多 GB（再挤就要往硬盘换页，整台电脑都卡）
RAM_BW = 45.0              # 内存每秒能读多少 GB（双通道 DDR4 / DDR5 实际能用到的）
DISK_BW = 3.0              # 放在硬盘上的那部分，算的时候每秒大概能读多少 GB（NVMe 固态，常用的页会留在内存缓存里；估的，最后看实测）
BASELINE_V = 3             # 测显卡本身的规则版本：改了以后重新测（#88 挑小模型留足余地；#95 认不出放在哪时按 Windows 显存估）
BASELINE_OK = 0.4          # 放得进显卡的小模型也跑不到理论的四成：显卡本身（驱动、省电、引擎）有问题，不是模型的事
GPU_CHECK_EVERY = 60.0     # 多久看一次“谁占着显存、模型有没有被挤出显卡”（秒）
UNDER = 0.3                # 实测写字速度不到“按模型放的位置算出来的理论速度”的三成：多半是设置的问题，不是电脑不行
READ_PER_WRITE = 12.0      # 没测过时：读提示大概比写快这么多倍（他的电脑实测读 128、写 7）

# 不要求在行首：新一点的引擎可能在前面加时间、级别、颜色（11/29 他那里 b12843 一行都没认出来）
_BUF = re.compile(r"(?:^|[\s:])(\S+) model buffer size\s*=\s*([\d.]+) MiB", re.M)
_KV = re.compile(r"(?:^|[\s:])(\S+) KV buffer size\s*=\s*([\d.]+) MiB", re.M)
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _on_cpu(buf: str) -> bool:
    b = buf.lower()
    return b.startswith("cpu") or "host" in b


def load_report(text: str) -> dict:
    """llama-server 加载时自己写的：模型放在哪（显卡多少、内存多少）、上下文缓存放哪、算的时候拆成几段（拆得多 =
    有的计算显卡做不了、落到了 CPU 上）、用了几个 CPU 线程。认不出 = 空 dict。"""
    t = _ANSI.sub("", text or "")
    out: dict = {}
    gpu = cpu = kv_gpu = kv_cpu = 0.0
    for m in _BUF.finditer(t):
        if _on_cpu(m.group(1)):
            cpu += float(m.group(2))
        else:
            gpu += float(m.group(2))
    for m in _KV.finditer(t):
        if _on_cpu(m.group(1)):
            kv_cpu += float(m.group(2))
        else:
            kv_gpu += float(m.group(2))
    if gpu or cpu:
        out.update(gpu_gb=round(gpu / 1024, 2), cpu_gb=round(cpu / 1024, 2))
    if kv_gpu or kv_cpu:
        out.update(kv_gpu_gb=round(kv_gpu / 1024, 2), kv_cpu_gb=round(kv_cpu / 1024, 2))
    m = re.search(r"offloaded (\d+)/(\d+) layers to GPU", t)
    if m:
        out.update(layers=int(m.group(1)), layers_all=int(m.group(2)))
    m = re.search(r"graph splits\s*=\s*(\d+)", t)                       # 旧版：graph splits = 2
    if m:
        out["splits"] = int(m.group(1))
    m = re.search(r"graph[^\n]*?splits\s*=\s*(\d+)(?:\s*/\s*(\d+))?", t)  # 新版：splits = 34 / 2（读 / 写）
    if m:
        out["splits"] = int(m.group(2) or m.group(1))
    m = re.search(r"llama_context:\s*n_ctx\s*=\s*(\d+)", t)
    if m:
        out["ctx"] = int(m.group(1))
    m = re.search(r"n_threads\s*=\s*(\d+)", t)
    if m:
        out["threads"] = int(m.group(1))
    m = re.search(r"using device \S+ \(([^)]+)\)[^\n]*?(\d+) MiB free", t)
    if m:
        out.update(device=m.group(1).strip(), free_gb=round(int(m.group(2)) / 1024, 1))
    return out


_VK_DEV = re.compile(r"ggml_vulkan:\s*(\d+)\s*=\s*(.+?)\s*\(([^)]*)\)\s*\|\s*uma:\s*(\d)([^\n]*)")


def parse_vulkan(text: str) -> list[dict]:
    """llama-server 开头写的 Vulkan 显卡：[{"idx", "name", "driver", "uma"(集成显卡), "coopmat"(有没有矩阵加速), "used"}]。"""
    t = text or ""
    used = {int(m.group(1)) for m in re.finditer(r"using device Vulkan(\d+)", t)}
    out = []
    for m in _VK_DEV.finditer(t):
        rest = m.group(5)
        mc = re.search(r"matrix cores:\s*([^|\n]+)", rest)
        out.append({"idx": int(m.group(1)), "name": m.group(2).strip(), "driver": m.group(3).strip(),
                    "uma": m.group(4) == "1", "coopmat": bool(mc and mc.group(1).strip().lower() not in ("none", "0", "")),
                    "used": int(m.group(1)) in used})
    return out


# Windows 自己记的“每个程序占了多少显存”（任务管理器用的同一份数据）。类名不随系统语言变（Get-Counter 的中文系统叫法不一样）
GPU_MEM_PS = r"""$ErrorActionPreference='SilentlyContinue'
$n=@{}; Get-Process | ForEach-Object { $n[[int]$_.Id]=$_.ProcessName }
$p = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | ForEach-Object {
  if ($_.Name -match '^pid_(\d+)_luid_(0x[0-9A-Fa-f]+_0x[0-9A-Fa-f]+)') {
    [pscustomobject]@{pid=[int]$matches[1]; luid=$matches[2]; name=$n[[int]$matches[1]]; ded=[int64]$_.DedicatedUsage; sh=[int64]$_.SharedUsage} } }
$a = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory | ForEach-Object {
  if ($_.Name -match 'luid_(0x[0-9A-Fa-f]+_0x[0-9A-Fa-f]+)') { [pscustomobject]@{luid=$matches[1]; ded=[int64]$_.DedicatedUsage; sh=[int64]$_.SharedUsage} } }
$m = Get-Process | Sort-Object PrivateMemorySize64 -Descending | Select-Object -First 8 | ForEach-Object {
  [pscustomobject]@{pid=[int]$_.Id; name=$_.ProcessName; mem=[int64]$_.PrivateMemorySize64} }
$w = Get-Process -Name llama-server | ForEach-Object { [pscustomobject]@{pid=[int]$_.Id; ws=[int64]$_.WorkingSet64} }
@{procs=@($p); adapters=@($a); mem=@($m); ws=@($w)} | ConvertTo-Json -Compress -Depth 3"""

FRIENDLY = {"dwm": "Windows 桌面显示", "explorer": "资源管理器", "chrome": "Chrome 浏览器", "msedge": "Edge 浏览器",
            "msedgewebview2": "Edge 网页组件（很多程序都用）", "firefox": "Firefox 浏览器", "code": "VS Code",
            "wallpaper32": "Wallpaper Engine", "wallpaper64": "Wallpaper Engine", "obs64": "OBS", "steamwebhelper": "Steam",
            "discord": "Discord", "unrealeditor": "UE 编辑器", "ue4editor": "UE 编辑器", "radeonsoftware": "AMD 驱动面板",
            "amdrsserv": "AMD 驱动服务", "wechat": "微信", "weixin": "微信", "qq": "QQ", "clash-verge": "Clash",
            "llama-server": "llama.cpp（别的程序开的模型）", "lm studio": "LM Studio", "python": "Python 程序"}


def gpu_memory_raw() -> str:
    """Windows：每个程序占多少显存的原始数据（JSON）；别的系统 / 查不了 = 空。"""
    if not sys.platform.startswith("win"):
        return ""
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", GPU_MEM_PS], capture_output=True,
                           text=True, timeout=25, errors="replace", creationflags=flags)
        return r.stdout or ""
    except Exception:  # noqa: BLE001
        return ""


def parse_gpu_memory(raw: str, own_pid: int | None = None, known: dict[int, str] | None = None) -> dict:
    """→ {"used_gb", "shared_gb"(整块卡), "own": {"gb", "shared_gb"}（她自己的模型）, "others": [{"name", "pid", "gb"}...]（大的在前）}。
    known：她自己开的别的程序（例如本机朗读的 llama-server）{pid: 名字}：照这个名字列、标上 ours，不当成“别的程序开的模型”。
    只算独立显卡（她的模型在哪块卡上就是哪块；没开模型时取用得最多的那块）。认不出 = {}。"""
    try:
        data = json.loads(raw or "")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    procs = [x for x in (data.get("procs") or []) if isinstance(x, dict)]
    adapters = [x for x in (data.get("adapters") or []) if isinstance(x, dict)]
    gb = lambda b: round(float(b or 0) / 1024 ** 3, 2)   # noqa: E731
    mine = [x for x in procs if own_pid and x.get("pid") == own_pid]
    if mine:
        luid = max(mine, key=lambda x: float(x.get("ded") or 0)).get("luid")
    elif adapters:
        luid = max(adapters, key=lambda x: float(x.get("ded") or 0)).get("luid")
    else:
        return {}
    ad = [x for x in adapters if x.get("luid") == luid]
    per: dict[int, dict] = {}
    for x in procs:
        if x.get("luid") != luid:
            continue
        d = per.setdefault(int(x.get("pid") or 0), {"pid": int(x.get("pid") or 0), "name": str(x.get("name") or ""),
                                                   "ded": 0.0, "sh": 0.0})
        d["ded"] += float(x.get("ded") or 0)
        d["sh"] += float(x.get("sh") or 0)
    own = per.pop(own_pid, None) if own_pid else None
    others = sorted(per.values(), key=lambda d: -d["ded"])
    out = {"used_gb": gb(sum(float(x.get("ded") or 0) for x in ad)) if ad else gb(sum(d["ded"] for d in per.values())),
           "shared_gb": gb(sum(float(x.get("sh") or 0) for x in ad)),
           "others": [{"pid": d["pid"], "gb": gb(d["ded"]),
                       **({"name": known[d["pid"]], "ours": True} if known and d["pid"] in known else
                          {"name": FRIENDLY.get(d["name"].lower(), d["name"] or f"进程 {d['pid']}")})}
                      for d in others if d["ded"] >= 0.15 * 1024 ** 3]}
    if own:
        out["own"] = {"gb": gb(own["ded"]), "shared_gb": gb(own["sh"])}
    out["ram_top"] = [{"pid": int(x.get("pid") or 0),
                       "name": "她的模型（llama.cpp）" if own_pid and x.get("pid") == own_pid
                       else FRIENDLY.get(str(x.get("name") or "").lower(), str(x.get("name") or "")),
                       "gb": gb(x.get("mem"))}
                      for x in (data.get("mem") or []) if isinstance(x, dict) and float(x.get("mem") or 0) >= 0.3 * 1024 ** 3]
    # 她的模型此刻真在内存里的有多少（工作集）：比该放内存的少，差的那些就不在内存里了，用到时再从硬盘读（12-06 他问“多出来的放到哪去了”）
    ws = [x for x in (data.get("ws") or []) if isinstance(x, dict) and own_pid and x.get("pid") == own_pid]
    if ws:
        out["own_ws_gb"] = gb(ws[0].get("ws"))
    return out


def ideal_speed(model: dict, rep: dict) -> float:
    """按模型实际放的位置（显卡里多少、内存里多少），这台电脑理论上每秒能写几个字：每写一个字，显卡里的那部分
    要被显卡读一遍，内存里的那部分要被 CPU 读一遍（MoE 只读用到的那几个专家）。0 = 不知道。"""
    gpu, cpu = float(rep.get("gpu_gb") or 0), float(rep.get("cpu_gb") or 0)
    # 查表的大张量（LOOKUP_TENSORS）记在引擎的 CPU 那块里，但每个字只读几行：不算进要读的
    cpu = max(cpu - float(model.get("lookup_gb") or 0), 0.0)
    if gpu + cpu <= 0:
        return 0.0
    params, exp = float(model.get("params") or 0), float(model.get("expert_params") or 0)
    params = max(params - float(model.get("lookup_params") or 0), exp)
    experts, used = int(model.get("experts") or 0), int(model.get("experts_used") or 0)
    if experts > 1 and params and exp:
        ef, k = exp / params, min(1.0, (used or 8) / experts)
    else:
        ef, k = 0.0, 1.0
    full = rep.get("layers") is not None and rep.get("layers") == rep.get("layers_all")
    exp_b = (gpu + cpu) * ef
    if full:
        # 层都在显卡上：内存里的是 --fit 挪出去的专家（再加上词表，每个字只读一行，不算）
        exp_cpu = min(cpu, exp_b)
        dense_cpu = 0.0
    else:
        exp_cpu = cpu * ef                       # 整层放在内存里（旧引擎按层分）：专家和别的按比例
        dense_cpu = cpu - exp_cpu
    exp_gpu = max(exp_b - exp_cpu, 0.0)
    dense_gpu = max(gpu - exp_gpu, 0.0)
    on_cpu = dense_cpu + exp_cpu * k
    # 放内存的里面有一部分其实在硬盘上（开之前空着的内存不够，_read_placement 算的 disk_gb）：那部分按硬盘的速度算
    fd = min(float(rep.get("disk_gb") or 0) / cpu, 1.0) if cpu else 0.0
    t = (dense_gpu + exp_gpu * k) / GPU_BW + on_cpu * (1 - fd) / RAM_BW + on_cpu * fd / DISK_BW
    return round(1 / t, 1) if t > 0 else 0.0


def gb_fits_total(info: dict, hw: dict) -> bool:
    """按整台电脑（显存 + 全部内存）放得下：现在放不下只是别的程序占着。"""
    room = float(hw.get("vram_gb") or 0) + float(hw.get("ram_gb") or 0) - 6
    return room <= 0 or float(info.get("gb") or 0) <= room


WORK = (1500, 150)         # 没学到时，一句平常的话按“新读 1500 个词、写 150 个词”算


def est_turn(write: float, read: float | None = None, work: tuple | None = None) -> float:
    """一句话大概几秒：新读 work[0] 个词 + 写 work[1] 个词（work 是从他们真实聊天里学的；没学到按 WORK）。"""
    rn, wn = work or WORK
    w = max(float(write or 0), 0.1)
    r = max(float(read or w * READ_PER_WRITE), 0.1)
    return round(rn / r + wn / w, 1)


def tok_s(x: float) -> str:
    """每秒几个 tok 的写法：20 以下留一位小数（12-06 截图：实测 9.6 写成“每秒只写 10 tok，不到 10”）。"""
    x = float(x or 0)
    return f"{x:.0f}" if x >= 20 else f"{x:.1f}".rstrip("0").rstrip(".")


def same_model(a: dict, b: dict) -> bool:
    """两个文件是不是同一个模型的不同量化（参数量一样）。"""
    ta, tb = float(a.get("total") or 0), float(b.get("total") or 0)
    aa, ab = float(a.get("active") or ta), float(b.get("active") or tb)
    return bool(ta and tb and abs(ta - tb) <= max(ta, tb) * 0.02 and abs(aa - ab) <= max(aa, ab, 0.1) * 0.05)


def _skills(rows: list[dict], exam: Callable[[str], dict | None]) -> None:
    """能力考试（brain_exam）的成绩写进每一行：r["exam"]（考过的）、r["skill"]（0–1：考过的按考的，同一个模型别的量化考过的
    按那个折算，没考过的按考过的那几个“参数 → 分数”的关系估）、r["skill_src"]（exam / sibling / est）。一个都没考过就不写。"""
    import math
    chat = [r for r in rows if r.get("ability") and r.get("verdict") != "bad" and not r.get("not_chat")]
    for r in chat:
        rec = exam(r["path"])
        if rec and rec.get("valid"):
            r["exam"] = {k: rec.get(k) for k in ("score", "right", "n", "at")}
    pts = [(math.log(max(float(r["ability"]), 0.5)), float(r["exam"]["score"])) for r in chat if r.get("exam")]
    line = exam_mod.fit(pts)
    if not line:
        return
    a, b = line
    for r in chat:
        x = math.log(max(float(r["ability"]), 0.5))
        sibs = [s for s in chat if s.get("exam") and (s is r or same_model(s, r))]
        if sibs:
            # 同一个模型的几种量化：考题分不出它们（差一两道是误差），按考过的那个的分数、再按量化留下的能力折算
            val = sum(float(s["exam"]["score"]) + b * (x - math.log(max(float(s["ability"]), 0.5))) for s in sibs) / len(sibs)
            src = "exam" if r.get("exam") else "sibling"
        else:
            val, src = a + b * x, "est"
        r["skill"], r["skill_src"] = round(min(max(val, 0.0), 1.0), 3), src


def rank_models(found: list[dict], hw: dict, exclude=(), bad: Callable[[dict], str] | None = None,
                measured: Callable[[str], dict | None] | None = None, wait: float | None = None,
                work: tuple | None = None, usable: float | None = None, calib: float | None = None,
                exam: Callable[[str], dict | None] | None = None) -> list[dict]:
    """找到的模型各打个分、写上为什么用 / 不用，最好的排第一（verdict == "best"）。
    wait（他聊天时能等几秒，patience.py）知道的话，就是“最优解”的定义：一句话能在他等得起的时间里答完的模型里，
    挑能力最强的；都答不完就挑最快的。不知道就按老规则（够快就不再比速度，比能力）。
    usable（每秒写几个 token 算能用，能力优先时给 USABLE）给了就按它：能用的里面挑能力最强的，都不能用就挑最快的；不看一句几秒。
    规则：能对话、放得下、不太慢的里面，先要能力够（不小于 MIN_ABILITY、不低于最强的那个的六成），
    再看够不够快（够快就不再比速度），最后比能力；MTP 只在前面都差不多时加分。
    exam（模型文件 → 能力考试的成绩，brain_exam）给了：比能力先比考的分数（差不到 MARGIN 当作一样），一样再按参数和量化。"""
    ex = {str(Path(x)).lower() for x in exclude or ()}
    rows = []
    for f in found:
        info = {**f, **read_gguf(f["path"])}
        if info.get("error"):
            rows.append({**f, "verdict": "bad", "why": "读不了（可能没下完或损坏）"})
            continue
        if info.get("missing") or info.get("unreadable"):
            n = info.get("parts")
            if info.get("missing"):
                why = f"分卷没下全：缺第 {'、'.join(map(str, info['missing']))} 卷（一共 {n} 卷），下完她会自己发现"
            else:
                why = f"第 {'、'.join(map(str, info['unreadable']))} 卷读不了（一共 {n} 卷）：可能还没下完或下坏了"
            rows.append({**f, **{k: info.get(k) for k in ("gb", "arch", "parts")}, "verdict": "bad", "why": why})
            continue
        a = assess(info, hw)
        real = measured(f["path"]) if measured else None
        if real and real.get("write"):
            a = {**a, "speed": float(real["write"]), "measured": True, "turn": real.get("turn")}   # 实测的比估的准
        elif calib and a.get("speed"):
            # 没实测过：估的是“短短一句、全速读显卡”的理论值。按现在这个模型实际聊天时只到估计的几成打同样的折，
            # 和实测过的放在一起比才公平（不然没测过的都显得快）
            a = {**a, "speed": round(float(a["speed"]) * calib, 1), "calibrated": round(calib, 2)}
        row = {**info, **a}
        broken = bad(row) if bad else ""
        if str(Path(f["path"])).lower() in ex:
            row.update(verdict="excluded", why="你设了不让她用")
        elif a["not_chat"]:
            row.update(verdict="no", why=a["not_chat"])
        elif broken:
            row.update(verdict="broken", why=broken)
        elif (a.get("sparse") and a.get("disk") and not a.get("measured") and a["speed"] < float(usable or TOO_SLOW)
              and float(a["disk"]) <= float(info.get("gb") or 0) * 0.6):
            # 一大半都要放硬盘（内存被别的程序占满了）的不算：那样整台电脑都会卡
            # 很稀疏的 MoE 要从硬盘读一部分专家：估的速度不准（assess），不当“用不了”，让她实测一次（trial_target 会挑它）
            row.update(verdict="ok", unsure=True,
                       why=f"还没实测：估计每秒写 {tok_s(a['speed'])} tok，但这种很稀疏的 MoE 有约 {a['disk']:g} GB 要从硬盘读专家，"
                           f"常用的专家会留在内存里，估不准；她会实测一次再定")
        elif not a["fits"] and not a.get("measured"):    # 实测过（比如用 Strata 把专家放在硬盘上也够快）：按实测的
            row.update(verdict="no", why=f"太大，这台电脑放不下（{info.get('gb')} GB）：大部分要从硬盘读，"
                                         f"估计每秒只能写 {a['speed']:.1f} tok")
        elif a["speed"] and a["speed"] < TOO_SLOW and a.get("disk") and not a.get("measured"):
            # 要从硬盘读、估出来又太慢：不拿它“慢也比没有强”地顶上（内存也挤，整台电脑都会卡）
            row.update(verdict="no", why=f"现在用不了：有约 {a['disk']:g} GB 显存和空着的内存放不下，要从硬盘读，"
                                         f"估计每秒只能写 {a['speed']:.1f} tok（内存被别的程序占着；空出来了她会再看）")
        elif a["speed"] and a["speed"] < TOO_SLOW:
            row.update(verdict="slow", why=f"太慢（{'实测' if a.get('measured') else '估计'}每秒只能写 {tok_s(a['speed'])} tok）")
        else:
            row.update(verdict="ok", why="")
        rows.append(row)
    # 还没实测、估不准的（unsure）不拿来挑“她会用这个”，也不拿来比谁强（不然别的都成了“能力太弱”）：
    # 先用估得到能用速度的，他不在时实测它（trial_target），实测够快再换。别的都用不了时才轮到它
    ok = [r for r in rows if r["verdict"] == "ok" and not r.get("unsure")]
    pool = ok or [r for r in rows if r["verdict"] == "slow"] or [r for r in rows if r.get("unsure")]   # 都太慢：慢也比没有强
    if pool:
        strongest = max(r["ability"] for r in pool)
        floor = MIN_ABILITY if strongest >= MIN_ABILITY else 0
        # 能力优先（usable）：能力就是模型本身的能力，不拿别的模型比、不受速度影响（12-07 他：“能力强弱就是模型能力强弱，
        # 跟 token 速度有什么关系”）。只有小于 MIN_ABILITY 的小模型算“能力太弱”；挑哪个由 key 决定：
        # 写得到每秒 usable tok 的里面能力最强的。以前还有一条“不到最强的那个的六成算能力不够”：他下了 Flash-Next（70.6，
        # 每秒 4.5 tok）以后别的模型全成了“能力不够”，硬用了一句 15 分钟的它。老的“按他能等多久”规则照旧留着这条线
        need = floor if usable else max(floor, strongest * ENOUGH)
        if exam:
            _skills(rows, exam)
        best_exam = max((float(r["exam"]["score"]) for r in pool if r.get("exam")), default=None)
        for r in pool:
            if r["ability"] < need:
                if r.get("exam") and best_exam is not None and float(r["exam"]["score"]) >= best_exam - exam_mod.MARGIN:
                    continue                        # 按参数算弱很多，实际考得不比最好的差：不当它“能力不够”
                r.update(verdict="weak", why=f"能力太弱（约 {r.get('total') or '?'}B 的小模型）" if usable
                         else "能力不够，比电脑上最强的那个弱太多")
        good = [r for r in pool if r["verdict"] in ("ok", "slow")]

        for r in good:
            r["turn_est"] = float(r["turn"]) if r.get("measured") and r.get("turn") else est_turn(r["speed"], work=work)
        top_skill = max((float(r["skill"]) for r in good if r.get("skill") is not None
                         and (not usable or r["speed"] >= usable)), default=None)

        def tier(r) -> int:
            """考的分数离最好的那个差几个 MARGIN（0 = 和最好的分不出高下）；没有成绩 = 0（只按参数和量化比）。"""
            if top_skill is None or r.get("skill") is None:
                return 0
            return -int(max(top_skill - float(r["skill"]), 0.0) / exam_mod.MARGIN + 1e-9)

        def key(r):
            ab = (tier(r), round(r["ability"] / max(strongest * 0.08, 0.5)))
            if usable:
                # 能力优先：够快（每秒 usable tok 以上）的里面按能力挑，不再分档——分档时同一个模型的 Q4_K_M 和 IQ3_S
                # 落在一档，就比谁快，挑了压得更狠的那个（12-06 他）。能力一样才看 MTP、速度。
                # 考过题的先比考的分数（差不到 MARGIN 算一样），一样再按参数和量化
                fast = r["speed"] >= usable
                return (r["verdict"] == "ok", fast, (tier(r), round(r["ability"], 1)) if fast else (0, 0),
                        0 if fast else r["speed"], bool(r.get("mtp")), r["speed"], r.get("mtime", 0))
            if wait:
                fast = r["turn_est"] <= wait
                return (r["verdict"] == "ok", fast, ab if fast else (0, 0), 0 if fast else -r["turn_est"],
                        bool(r.get("mtp")), r["speed"], r.get("mtime", 0))
            return (r["verdict"] == "ok", round(min(r["speed"], FAST_ENOUGH) / 3),
                    ab, bool(r.get("mtp")), r["speed"], r.get("mtime", 0))
        good.sort(key=key, reverse=True)
        if good:
            good[0]["verdict"] = "best"
            g = good[0]
            if usable and g["speed"] >= usable:
                g["why"] = f"能力优先：每秒能写 {usable:.0f} tok 以上的里面能力最强的"        # 速度那一行另外写着，这里不重复
            elif usable:
                g["why"] = f"哪个都写不到每秒 {usable:.0f} tok：它最快"
            elif wait and g["turn_est"] <= wait:
                g["why"] = (f"你等得起的里面能力最强的（{'实测' if g.get('measured') else '估计'}一句约 {g['turn_est']:.0f} 秒，"
                            f"你大概能等 {wait:.0f} 秒）")
            elif wait:
                g["why"] = f"哪个都比你能等的慢，它最快（{'实测' if g.get('measured') else '估计'}一句约 {g['turn_est']:.0f} 秒）"
            else:
                g["why"] = "能力够、速度也够"
            g["why"] += "（带 MTP）" if g.get("mtp") else ""
            if g.get("exam"):
                g["why"] += f"（{exam_mod.label(g['exam'])}）"
            if g.get("disk") and not g.get("measured"):
                g["why"] += f"（有约 {g['disk']:g} GB 要从硬盘读：估的不准，开起来看实测，慢了她会换）"
            if strongest < MIN_ABILITY:
                good[0]["why"] = f"电脑上只有小模型（约 {good[0]['total']:g}B），能力偏弱，建议下载推荐的模型"
            for r in good[1:]:
                if usable and r["speed"] < usable:
                    slow_why = f"备选：每秒只写 {tok_s(r['speed'])} tok，不到 {usable:.0f}"
                elif usable and same_model(r, good[0]) and float(r.get("bpw") or 0) < float(good[0].get("bpw") or 0):
                    slow_why = "备选：同一个模型压得更狠，能力弱一点"     # 哪个量化那一行已经写着，这里不重复
                elif usable and key(r)[2] == key(good[0])[2] and r["speed"] < good[0]["speed"]:
                    slow_why = "备选：能力一样，写得比她用的那个慢一点"
                elif usable:
                    slow_why = ""
                elif wait and r["turn_est"] > wait:
                    slow_why = f"备选：一句约 {r['turn_est']:.0f} 秒，比你能等的久"
                else:
                    slow_why = "备选：比她用的那个慢" if key(r)[1] < key(good[0])[1] else ""
                r["why"] = r["why"] or slow_why or weaker_why(r, good[0])
    order = {"best": 0, "ok": 1, "slow": 2, "weak": 3, "broken": 4, "excluded": 5, "no": 6, "bad": 7}
    return sorted(rows, key=lambda r: (order.get(r["verdict"], 9), -float(r.get("ability") or 0)))


# ---------------------------------------------------------------- 引擎认不认这种模型、加载失败是为什么
_engine_cache: dict[tuple, bytes | None] = {}


def _engine_blob(server: Path) -> bytes | None:
    """引擎的程序文件（llama.dll / libllama.so，静态编译的就是 llama-server 本身）的内容，用来查它认识哪些模型架构。"""
    try:
        d = Path(server).parent
        libs = [p for p in d.iterdir() if p.is_file() and re.fullmatch(r"(lib)?llama\.(dll|so(\.\d+)*|dylib)", p.name.lower())]
        files = libs + [Path(server)]
        key = tuple((str(p), p.stat().st_size, int(p.stat().st_mtime)) for p in files)
    except OSError:
        return None
    if key in _engine_cache:
        return _engine_cache[key]
    blob = b""
    for p in files:
        try:
            if p.stat().st_size < 200 * 1024 ** 2:
                blob += p.read_bytes()
        except OSError:
            pass
    # 确认真的是 llama.cpp：常见架构名都在里面才算数，不然“不知道”
    ok = all(b"\0" + a + b"\0" in blob for a in (b"llama", b"qwen2"))
    _engine_cache[key] = blob if ok else None
    return _engine_cache[key]


def is_alt(engine) -> bool:
    """不是 llama-server 的引擎（Strata、Magnitude）：参数、测速、查显卡的办法都不一样。"""
    return strata.is_strata(engine) or mag.is_magnitude(engine)


def engine_knows(server: Path | None, arch: str) -> bool | None:
    """这个引擎认不认识这种模型架构（llama.cpp 把认识的架构名写在程序里）。None = 看不出来（照常试）。"""
    if not server or not arch:
        return None
    if strata.is_strata(server):
        return strata.supports(arch)
    if mag.is_magnitude(server):
        return mag.supports(arch)
    blob = _engine_blob(Path(server))
    if blob is None:
        return None
    # 只要求“名字 + 结尾的 0”：编译器可能把短字符串合并进长字符串的末尾，前面不一定是 0——宁可当成认识，也不误判
    return (arch.encode() + b"\0") in blob


def load_error(tail: str) -> tuple[str, str]:
    """引擎退出时的运行记录 → (哪一类, 大白话)。类别：arch 引擎不认这种模型 / oom 内存不够 / corrupt 文件坏了或格式对不上 /
    load 别的加载失败 / "" 看不出是模型的问题。"""
    low = (tail or "").lower()
    m = re.search(r"unknown (?:model )?architecture:? *'([^']+)'", tail or "", re.I)
    if m and re.search(r"mtp|nextn|draft|eagle", m.group(1), re.I):
        # 不认的是 MTP 头 / 草稿模型（qwen4exp-mtp），模型本身没问题：关掉 MTP 再开（next_fallback），不当成模型坏了。
        # 12-07 他截图：Flash-Next 写着“上次加载失败：现在的引擎不认这种模型（qwen4exp-mtp）”，可它在 b12927 上跑得好好的
        return "", f"这个引擎不认模型的 MTP 头（{m.group(1)}），关掉 MTP 再开"
    if m:
        return "arch", f"现在的引擎不认这种模型（{m.group(1)}），要更新的引擎"
    side = "mmproj" in low or "clip" in low or "spec" in low or "draft" in low
    if re.search(r"outofdevicememory|out of memory|failed to allocate|unable to allocate|cudamalloc failed|"
                 r"not enough memory|erroroutofhostmemory", low):
        return "oom", "显存 / 内存不够放这个模型"
    if re.search(r"missing tensor|wrong number of tensors|tensor data is not within|invalid magic|"
                 r"failed to read|unexpectedly reached end of file|tensor '.*' has wrong shape", low) and not side:
        return "corrupt", "模型文件不完整，或者格式和引擎对不上"
    if re.search(r"error loading model|failed to load model|llama_model_load: error", low) and not side:
        return "load", "引擎加载不了这个模型"
    return "", ""


def weaker_why(r: dict, best: dict) -> str:
    """“为什么不用它”：能力弱一点——有考试成绩的写成绩，没有的说清楚是估的（12-06 他：判断强弱可能不靠谱）。"""
    mine, theirs = r.get("exam"), best.get("exam")
    if mine and theirs:
        if abs(float(mine["score"]) - float(theirs["score"])) < exam_mod.MARGIN:
            return (f"备选：考题对了 {mine['right']}/{mine['n']}，和她用的那个（{theirs['right']}/{theirs['n']}）分不出高下，"
                    "按参数和量化算弱一点")
        return f"备选：考题对了 {mine['right']}/{mine['n']}，她用的那个对了 {theirs['right']}/{theirs['n']}"
    if r.get("skill_src") == "sibling" or (same_model(r, best) and float(r.get("bpw") or 0) < float(best.get("bpw") or 0)):
        return "备选：同一个模型压得更狠，能力弱一点"
    if mine:
        return (f"备选：考题对了 {mine['right']}/{mine['n']}；她用的那个还没考过，按参数估计强一点"
                "（他不在时她会考一下再比）")
    if theirs:
        return (f"备选：还没考过，按参数估计弱一点（她用的那个考题对了 {theirs['right']}/{theirs['n']}；"
                "他不在时她会考一下再比）")
    return "备选：估计能力弱一点（按参数量和量化估的，还没实际考过）"


def pick_model(found: list[dict], hw: dict, exclude=(), bad: Callable[[dict], str] | None = None,
               measured: Callable[[str], dict | None] | None = None, wait: float | None = None,
               work: tuple | None = None, usable: float | None = None, calib: float | None = None,
               exam: Callable[[str], dict | None] | None = None) -> dict | None:
    """在找到的模型里挑一个：能力够的里面挑够快的（不是光挑最快的——小模型快但弱）。"""
    best = next((r for r in rank_models(found, hw, exclude, bad, measured, wait, work, usable, calib, exam)
                 if r["verdict"] == "best"), None)
    return best


def recommend(hw: dict) -> dict | None:
    room = hw.get("vram_gb", 0) + hw.get("ram_gb", 0)
    return next((r for r in RECOMMEND if room >= r["need_gb"]), None)


# ---------------------------------------------------------------- 这台电脑
def exe_name() -> str:
    return "llama-server.exe" if sys.platform.startswith("win") else "llama-server"


def ram_gb() -> float:
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.ullTotalPhys / 1024 ** 3, 1)
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            return round(int(out.strip()) / 1024 ** 3, 1)
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1024 ** 2, 1)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def ram_free_gb() -> float:
    """现在空着的内存（GB；别的程序、系统用掉的不算；Windows 的“可用”含待命缓存）。0 = 不知道。"""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.ullAvailPhys / 1024 ** 3, 1)
        if sys.platform == "darwin":
            return 0.0
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return round(int(line.split()[1]) / 1024 ** 2, 1)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def parse_devices(text: str) -> list[dict]:
    """llama-server --list-devices 的输出 → [{"id", "name", "mib", "free"}]。"""
    out = []
    for m in re.finditer(r"^\s*(\S+):\s*(.+?)\s*\((\d+) MiB,\s*(\d+) MiB free\)", text or "", re.M):
        out.append({"id": m.group(1), "name": m.group(2), "mib": int(m.group(3)), "free": int(m.group(4))})
    return out


def has_nvidia() -> bool:
    return bool(shutil.which("nvidia-smi"))


def asset_patterns(nvidia: bool | None = None) -> list[tuple[str, str]]:
    """这台电脑该下哪个构建（按顺序试）：[(主包结尾, 运行库包结尾或空)]。"""
    nvidia = has_nvidia() if nvidia is None else nvidia
    if sys.platform.startswith("win"):
        out = [("bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip")] if nvidia else []
        return out + [("bin-win-vulkan-x64.zip", ""), ("bin-win-cpu-x64.zip", "")]
    if sys.platform == "darwin":
        return [("bin-macos-arm64.tar.gz", ""), ("bin-macos-arm64.zip", "")]
    return [("bin-ubuntu-vulkan-x64.tar.gz", ""), ("bin-ubuntu-x64.tar.gz", "")]


def alt_patterns(gpu: str = "", nvidia: bool | None = None) -> list[tuple[str, str, str]]:
    """除了主要的那个构建，这台电脑还值得试的另一种引擎：[(种类, 主包名的样子（fnmatch）, 运行库包)]。
    AMD 显卡：官方的 Vulkan 版之外还有 ROCm（HIP）版，不同模型谁快不一定；NVIDIA：CUDA 之外试 Vulkan。"""
    nvidia = has_nvidia() if nvidia is None else nvidia
    amd = bool(re.search(r"\b(amd|radeon)\b", gpu or "", re.I))
    if sys.platform.startswith("win"):
        if nvidia:
            return [("vulkan", "*bin-win-vulkan-x64.zip", "")]
        if amd:
            return [("rocm", "*bin-win-rocm-*x64.zip", ""), ("rocm", "*bin-win-hip-*x64.zip", "")]
        return []
    if sys.platform.startswith("linux") and amd:
        return [("rocm", "*bin-ubuntu-rocm-*x64.tar.gz", "")]
    return []


def engine_kind(server: Path | str | None) -> str:
    """引擎是哪一种：主要的那种 = ""；另下的 = 文件夹名 b13032-rocm 里的 rocm。借用别的程序的 = "borrowed"。"""
    if not server:
        return ""
    if strata.is_strata(server):
        return "strata"                        # 另一种引擎（strata_engine.py）
    if mag.is_magnitude(server):
        return "magnitude"                     # 第三种（magnitude_engine.py）
    for part in Path(server).parts:
        m = re.fullmatch(r"b\d{3,6}-([a-z0-9]+)", part)
        if m:
            return m.group(1)
    return ""


def engine_label(server: Path | str | None) -> str:
    """给他看的引擎名字：b13032 / b13032 ROCm / 别的程序带的。"""
    if not server:
        return "?"
    if strata.is_strata(server):
        return strata.label(server)
    if mag.is_magnitude(server):
        return mag.label(server)
    b = _build_no(Path(server))
    kind = engine_kind(server)
    name = f"b{b}" if b else Path(server).parent.name
    nice = {"rocm": "ROCm", "cuda": "CUDA", "vulkan": "Vulkan", "sycl": "SYCL"}
    return name + (f" {nice.get(kind, kind)}" if kind else "")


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


def _build_no(p: Path) -> int:
    m = re.search(r"b(\d{3,6})", str(p))
    return int(m.group(1)) if m else 0


def parse_caps(help_text: str) -> dict:
    """从 llama-server --help 看这个引擎认哪些参数。"""
    h = help_text or ""
    return {"fit": "--fit-ctx" in h, "fit_target": "--fit-target" in h, "kv_unified": "--kv-unified" in h, "mtp": "draft-mtp" in h,
            "mmproj": "--mmproj" in h, "cache_reuse": "--cache-reuse" in h, "flash": "--flash-attn" in h,
            "template_kwargs": "--chat-template-kwargs" in h, "mmproj_offload": "--no-mmproj-offload" in h,
            "device": "--device" in h, "no_mmap": "--no-mmap" in h, "lazy": "--lazy-mode" in h,
            "slot_save": "--slot-save-path" in h, "cache_ram": "--cache-ram" in h, "lora": "--lora" in h,
            "n_cpu_moe": "--n-cpu-moe" in h,
            "known": bool(h.strip())}


def parse_cmdline(cmd: str) -> dict:
    """别的程序启动 llama.cpp 的命令行 → 它用的模型、看图文件、引擎。"""
    import shlex
    try:
        args = shlex.split(cmd, posix=not sys.platform.startswith("win"))
    except ValueError:
        args = cmd.split()
    args = [a.strip('"') for a in args]
    out = {"exe": args[0] if args else "", "model": "", "mmproj": ""}
    for i, a in enumerate(args[:-1]):
        if a in ("-m", "--model"):
            out["model"] = args[i + 1]
        elif a in ("-mm", "--mmproj"):
            out["mmproj"] = args[i + 1]
    if not out["model"]:
        out["model"] = next((a for a in args if a.lower().endswith(".gguf") and "mmproj" not in a.lower()), "")
    return out


def _run(cmd: list[str], timeout: float = 20) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace", creationflags=flags,
                       cwd=str(Path(cmd[0]).parent) if os.path.isabs(cmd[0]) else None)
    return (r.stdout or "") + (r.stderr or "")


def _run_rc(cmd: list[str], timeout: float = 300, env: dict | None = None, encoding: str | None = None) -> tuple[int, str]:
    """跑一个命令，要退出码（Strata 的安装核对签名、关服务）。encoding：输出是 UTF-8 的（Magnitude 的 --json）。"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace", creationflags=flags,
                           env=env, stdin=subprocess.DEVNULL, encoding=encoding)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        return 124, f"{e}"
    except OSError as e:
        return 127, f"{e}"


def model_processes() -> list[dict]:
    """正在运行、命令行里带 .gguf 的进程（LocModel、LM Studio 的 llama.cpp……）：[{pid, exe, cmd}]。"""
    try:
        if sys.platform.startswith("win"):
            ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*.gguf*' } | "
                  "Select-Object ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
            text = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=20).strip()
            if not text:
                return []
            data = json.loads(text)
            data = data if isinstance(data, list) else [data]
            return [{"pid": int(d.get("ProcessId") or 0), "exe": d.get("ExecutablePath") or "",
                     "cmd": d.get("CommandLine") or ""} for d in data]
        text = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        out = []
        for line in text.splitlines():
            line = line.strip()
            if ".gguf" in line:
                pid, _, cmd = line.partition(" ")
                out.append({"pid": int(pid), "exe": cmd.split()[0] if cmd else "", "cmd": cmd})
        return out
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------- 引擎跟着远黛一起结束
_JOB = None


def kill_with_us(proc) -> bool:
    """Windows：把引擎放进一个“远黛一结束就全部结束”的作业对象（Job Object）里。远黛不管怎么退出——正常关、
    更新重启、退出时超时被直接结束、崩溃、任务管理器结束——Windows 都会把引擎一起结束，模型占的显存和内存马上释放。
    以前只在正常退出的最后一步关引擎：退出时等网页的连接断开、等别的东西收尾，超过 15 秒就被直接结束，引擎留了下来。"""
    global _JOB
    handle = getattr(proc, "_handle", None)
    if not sys.platform.startswith("win") or not handle:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if _JOB is None:
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            job = k32.CreateJobObjectW(None, None)
            if not job:
                return False

            class IoCounters(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

            class Basic(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class Extended(ctypes.Structure):
                _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", IoCounters),
                            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
            info = Extended()
            info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
                k32.CloseHandle(wintypes.HANDLE(job))
                return False
            _JOB = job                                              # 一直开着；远黛结束时 Windows 关掉它
        return bool(k32.AssignProcessToJobObject(wintypes.HANDLE(_JOB), wintypes.HANDLE(int(handle))))
    except Exception:  # noqa: BLE001
        return False


def kill_pid(pid: int) -> None:
    """结束一个进程（上次没关掉的引擎）。"""
    try:
        if sys.platform.startswith("win"):
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/F", "/T"], capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            import signal
            os.kill(int(pid), signal.SIGTERM)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- 本机大脑
CURRENT = None             # server 里正在用的那个（agent 发现回答不对劲时告诉它）


class LocalBrain:
    def __init__(self, data_dir: Path, conf: Callable[[], BrainConf], heavy=None,
                 transport: httpx.BaseTransport | None = None, popen=subprocess.Popen,
                 runner: Callable[[list[str]], str] | None = None, idle: Callable[[], bool] | None = None,
                 processes: Callable[[], list[dict]] | None = None, hardware: Callable[[], dict] | None = None,
                 roots: Callable[[], list[Path]] | None = None, background: bool = True, net=None,
                 busy: Callable[[], bool] | None = None):
        self.root = Path(data_dir) / "brain"
        self.conf = conf
        self.heavy = heavy                       # usage.HeavyApps：UE 开着没有
        self.transport = transport
        self.net = net or netmod.NET
        self.popen = popen
        self.runner = runner or _run
        self.idle = idle or (lambda: False)      # 他不在（可以试速度、换新引擎）
        self.busy = busy or (lambda: False)      # 她正在回答（这时候不重启）
        self.glitches: list[dict] = []           # 聊天里发现的“把上一句又说一遍”
        self._pending_fix = ""                   # 等她说完这句再换的设置
        self.voice_reserve: Callable[[], int] | None = None   # 本机朗读要占多少显存（MiB；server 接上 local_tts）
        self.voice_engine: Callable[[], tuple[int | None, str]] | None = None   # 本机朗读的引擎（进程号, 模型名）：体检时认出来
        self._voice_mib = 0                      # 这次开模型时给朗读留了多少
        self.selftest: dict = {}                 # 最近一次自检
        self.switched = ""                       # 上一个模型为什么用不了、换成了哪个（设置页看）
        self.repick_why = ""                     # 这次开模型没接着用上次那个的原因（_repick_why）
        self.memory_note = ""                    # 运行中显存不够过（设置页看）
        self.vram: dict = {}                     # 上次开的时候显卡总共 / 空着多少 GB
        self.placement: dict = {}                # 这次开的模型实际放在哪（引擎自己写的，load_report）
        self._oom_at = 0.0
        self._log_pos = 0
        self.processes = processes or model_processes
        self.hardware_fn = hardware
        self.ram_free_fn: Callable[[], float] | None = None if hardware is not None else ram_free_gb   # 测试里换掉
        self.ram_free_at = 0.0                   # 开模型前内存空着多少 GB
        self.roots = roots or (lambda: default_roots([self.root / "models"]))
        self.background = background             # 测试里关掉：准备、试速度都在当前线程做
        self.proc = None
        self.status = OFF
        self.error = ""
        self.note = ""                           # 正在做什么（给设置页看）
        self.started_at = 0.0
        self.profile: Profile | None = None
        self.model: dict = {}
        self.extras: dict = {"mmproj": "", "mtp": "", "lora": ""}
        self.job: dict = {"running": False, "what": "", "progress": "", "error": ""}   # 下载引擎 / 模型
        self.tuning = False
        # 她现在在做的（12-07 他：“工作的过程看不到，好像卡住一样，只能看到 tok/s”）：做哪件事、第几步 / 共几步、
        # 这一步在干嘛（开引擎 / 读资料 / 考第几题）、各用了多久、估计还要多久。页面“她正在做”一栏两秒刷新一次
        self.doing: dict | None = None
        self.done_last: dict | None = None
        # 她和模型的这一问一答（12-07 他：“是把模型的思考和输出的内容显示出来滚动，进度条还是看不见具体的进度”）：
        # 问了什么、读到第几个词、想的、写的，一个字一个字进来；做完的留几段，页面里接着往下滚
        self.feed: dict | None = None
        self.feeds: list[dict] = []
        self.found: list[dict] = []
        self._restarts: list[float] = []
        self._lock = threading.RLock()
        self._log = None
        self._args_used: list[str] = []
        self._caps: dict[str, dict] = {}
        self._hw: dict | None = None
        self._foreign_at = 0.0
        self._foreign: list[dict] = []
        self._preparing = False
        self.closing = False                     # 远黛要退出 / 重启了：不再开模型（后台还在试速度的线程也不行）
        self.killer = kill_pid                   # 测试里换掉
        self.leftover = ""                       # 开之前发现、结束掉的上次留下的引擎（设置页看）
        self.away_for: Callable[[], float] | None = None   # 他多久没说话了（秒；server 接上），设置页说还要等多久
        self.idle_why = ""                       # 他不在、她却什么都没试的原因（设置页看）
        self._scan_done = False
        self._scan_at = 0.0                      # 上次找模型是什么时候（RESCAN_EVERY 以后再找一遍）
        self._rescanning = False
        self.scan_info: dict = {}                # 上次找模型：找到几个、用了几秒、是不是超时了（云端看）
        self._retry_at = 0.0
        self.patience_fn: Callable[[], float] | None = None   # 他聊天时能等多少秒（patience.py，从他的反应学的）
        self.advisor: Callable[[str], str] | None = None      # 规则解决不了时，问谁想办法（brain_doctor.py）
        self.advice: dict = {}                                # 最近一次自己想的办法（设置页看）
        self.gpu_mem_fn: Callable[[], str] | None = None if hardware is not None else gpu_memory_raw   # 测试里换掉
        self.gpu_mem: dict = {}                  # 最近一次看的：谁占着显存、她的模型在显卡里实际多少（parse_gpu_memory）
        self._gpu_at = 0.0
        self.vulkan: list[dict] = []             # 引擎看到的显卡（驱动、是不是集成显卡、有没有矩阵加速）
        self.strata_run: Callable[..., tuple[int, str]] = lambda cmd, timeout=300: _run_rc(cmd, timeout, self._strata_env())
        self._strata_notune = ""                 # 这个模型带 --tune 开不起来：这次先不让 Strata 调参数（模型路径）
        self._strata_live_at = 0.0
        self._strata_seen = 0.0
        self.mag_run: Callable[..., tuple[int, str]] = lambda cmd, timeout=300: _run_rc(
            cmd, timeout, self._mag_env(), encoding=None if str(cmd[0]).lower() == "powershell" else "utf-8")
        self._mag_spec: dict = {}                # 用 Magnitude 开的这次：模型、上下文、草稿层（mag_command 定，_launch 用）
        self._state = self._load_state()
        if self._state.pop("engine_try", None) is not None:   # 上次试引擎试到一半远黛就关了（更新）：别一直用试的那个
            self._save_state()

    # ---------- 记下来的东西（选了哪个模型、哪种设置最快、引擎多久查过） ----------
    @property
    def state_path(self) -> Path:
        return self.root / "state.json"

    def _load_state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.state_path)
        except OSError:
            pass

    # ---------- 地址、日志 ----------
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

    def _http(self, timeout: float = 5) -> httpx.Client:
        return httpx.Client(transport=self.transport, timeout=timeout, trust_env=False, follow_redirects=True,
                            headers={"User-Agent": "yuandai"})

    # ---------- 引擎 ----------
    def strata_cli(self) -> Path | None:
        """装好的 Strata（strata_engine.py；她自己装在 data/brain/strata/<版本>）。"""
        return strata.find_cli(self.root / strata.DIR)

    def _strata_env(self) -> dict:
        st = self._state.setdefault("strata", {})
        if time.time() - float(st.get("hf_at") or 0) > 6 * 3600:
            try:
                st["hf_ok"] = bool(self.net.reachable("https://huggingface.co"))
            except Exception:  # noqa: BLE001
                st["hf_ok"] = False
            st["hf_at"] = time.time()
        return strata.child_env(self.net, st.get("hf_ok"))

    def mag_cli(self) -> Path | None:
        """装好的 Magnitude（magnitude_engine.py；她自己装在 ~/.magnitude/cli/<版本>，或者他装的桌面版带的）。
        Windows + AMD 上 0.3.19 及以前的开不了 Flash-Next / Qwen4（#355 #371）：当没有。"""
        cli = mag.find_cli()
        if cli is not None and mag.version_of(cli) and mag.amd_windows(str(self.hardware().get("gpu") or "")) \
                and mag.vtuple(mag.version_of(cli)) < mag.MIN_AMD_WINDOWS:
            return None
        return cli

    def _mag_env(self) -> dict:
        """给 magnitude 的环境：有代理告诉它（草稿层从 Hugging Face 下）；本机 127.0.0.1 不走代理（net 已经写进 NO_PROXY）。"""
        env = dict(os.environ)
        try:
            env.update(self.net.subprocess_env())
        except Exception:  # noqa: BLE001
            pass
        return env

    def own_engines(self) -> list[Path]:
        found = []
        base = self.root / "engine"
        try:
            for d in base.iterdir():
                s = find_server(d) if d.is_dir() else None
                if s:
                    found.append(s)
        except OSError:
            pass
        return sorted(found, key=lambda e: (_build_no(e), engine_kind(e) == ""), reverse=True)

    def _arch_of(self, path: str) -> str:
        f = next((m for m in self.found if str(m.get("path")) == str(path)), None)
        if f and f.get("arch"):
            return str(f["arch"])
        if self.model and str(self.model.get("path")) == str(path) and self.model.get("arch"):
            return str(self.model["arch"])
        try:
            return str(read_gguf(Path(path)).get("arch") or "")
        except Exception:  # noqa: BLE001
            return ""

    def engine_candidates(self, path: str = "") -> list[Path]:
        """这个模型可以用哪些引擎（都试过才知道哪个快）：自己下的最新版和前 ENGINE_OLD 版、另一种（AMD 的 ROCm 版等）、
        借用别的程序的。认不出这种模型的不算。他指定了引擎就只有那一个。"""
        c = self.conf()
        if c.engine:
            found = find_server(Path(c.engine))
            return [found] if found else []
        if path and is_strata_file(path):
            cli = self.strata_cli()                      # Strata 自己格式的包：只有它能开
            return [cli] if cli is not None else []
        own = self.own_engines()
        main = [e for e in own if engine_kind(e) == ""]
        out = main[:1 + ENGINE_OLD]
        kinds: set[str] = set()
        for e in own:
            k = engine_kind(e)
            if k and k not in kinds:
                kinds.add(k)
                out.append(e)
        borrowed = self._state.get("borrowed_engine")      # LocModel 等程序自带的
        if borrowed and Path(borrowed).is_file() and Path(borrowed) not in out:
            out.append(Path(borrowed))
        arch = self._arch_of(path) if path else ""
        if arch:
            out = [e for e in out if engine_knows(e, arch) is not False] or out
        cli = self.strata_cli()
        if cli is not None and path and self.strata_can(path, arch):
            out.append(cli)                              # 另一种引擎：大的 MoE 模型（Qwen4、Flash-Next……）它也许快得多
        mc = self.mag_cli()
        if mc is not None and path and self.mag_can(path, arch):
            out.append(mc)                               # 第三种：专家放硬盘也快的 Magnitude（Flash-Next 这种放不下的）
        return out

    def engine_path(self, path: str | None = None, *, quick: bool = True) -> Path | None:
        """模型 path（默认现在这个）用哪个引擎：他指定的 → 正在试的 → 试出来这个模型最快的（engine_for → 实测 → 快筛）→
        别的模型试出来最快的那种（ROCm…）→ 这台电脑上别的模型比出来最快的（没测过的不默认最新版）→
        自己下的最新版（认得这种模型的）→ 借用别的程序的。
        quick=False：不把快筛和别的模型的比试当默认（只按已经定下的：他指定 / 试出来的 / 实测 / 换过的种类）——
        快筛判定“要不要换引擎”时用：那批成绩正在定，不能自己跟自己比。"""
        c = self.conf()
        if c.engine:
            found = find_server(Path(c.engine))
            if found:
                return found
        if path is None:
            path = str(self.model.get("path") or "") if self.model else ""
        if path and is_strata_file(path):
            return self.strata_cli()                     # .strata 只有 Strata 能开（没装 = None，why_bad 说要先装）
        if path:
            t = self._state.get("engine_try") or {}
            if t.get("path") == path and t.get("engine") and Path(t["engine"]).is_file():
                return Path(t["engine"])
            chosen = ((self._state.get("engine_for") or {}).get(path) or {}).get("engine")
            if chosen and Path(chosen).is_file():
                return Path(chosen)
            proven = self._measured_engine(path)
            if proven is not None:
                return proven
            if quick:
                screened = self._screen_engine(path)   # 没实测的：这个模型快筛完过，按快筛最快的选（不落到没筛过的最新版）
                if screened is not None:
                    return screened
        own = self.own_engines()
        main = [e for e in own if engine_kind(e) == ""]
        arch = self._arch_of(path) if path else ""
        hint = self._state.get("engine_kind")              # 别的模型试出来 ROCm 版快：没试过的模型也先用最新的 ROCm 版
        if hint:
            pref = [e for e in own if engine_kind(e) == hint]
            if pref and (not arch or engine_knows(pref[0], arch) is not False):
                return pref[0]
        if path and quick:
            best = self._proven_engine(arch)               # 没测过的模型：这台电脑上别的模型比出来最快的，不默认最新版
            if best is not None:
                return best
        if main:
            if arch:
                knows = [e for e in main if engine_knows(e, arch) is not False]
                if knows:
                    return knows[0]
            return main[0]
        if own:
            return own[0]
        borrowed = self._state.get("borrowed_engine")      # LocModel 等程序自带的（自己的还没下好时先借用）
        if borrowed and Path(borrowed).is_file():
            return Path(borrowed)
        return None

    def _trial_failed(self, path: str, engine: str) -> bool:
        """这个模型在这个引擎上细测时开不起来（engine_trials 记着 failed）：那里记下的成绩不是它的（见 _still_tuning）。"""
        for k, t in (self._state.get("engine_trials") or {}).items():
            p, _, e = k.partition("|")
            if t.get("failed") and _same_path(p, path) and _same_path(e, engine):
                return True
        return False

    def _measured_engine(self, path: str) -> Path | None:
        """这个模型实测（按聊天的长度）最快的那个引擎（还在电脑上的）。12-07 他截图：Qwen4-35B Q4_K_M 在 b13030 上实测
        每秒 22.7，页面却写“估计每秒写 7.8”——后来下了 b13034 / b13035，没指定引擎的模型默认用最新版，最新版上没测过，
        测过的成绩就“没了”，按估的排，挑错了。新版本快不快由 engine_trial 实测了再换（engine_for）。"""
        best, best_t = None, None
        for key, rec in (self._state.get("tune") or {}).items():
            parts = key.split("|")
            if len(parts) < 3 or not parts[2] or not _same_path(parts[0], path) or self._trial_failed(parts[0], parts[2]):
                continue
            for r in rec.get("results", []) if isinstance(rec, dict) else []:
                if r.get("failed") or not r.get("turn") or r.get("real") != BENCH_V:
                    continue
                t = self._turn_of(r)
                if best_t is None or t < best_t:
                    best, best_t = parts[2], t
        if best and Path(best).is_file():
            return Path(best)
        return None

    def _screen_row(self, path: str) -> dict[Path, float] | None:
        """这个模型这一轮快筛完整后的 {引擎: 快筛耗时}（只算候选窗口里、还在盘上、成绩新鲜的）；
        没筛完整 / 一个数都没有 → None。筛到一半不认：半截成绩换引擎，下一个快测结果一出来又得换回去。"""
        screens = self._state.get("engine_screen") or {}
        cands = [e for e in self.engine_candidates(path) if not is_alt(e)]
        if not cands or not all(self._screened(screens.get(f"{path}|{e}"), e) for e in cands):
            return None
        row = {}
        for e in cands:
            rec = screens.get(f"{path}|{e}") or {}
            if not rec.get("failed") and rec.get("turn"):
                row[e] = float(rec["turn"])
        return row or None

    def _screen_engine(self, path: str) -> Path | None:
        """这个模型快筛过、引擎还在盘上的：没有实测时按快筛最快的选。快测在同一个模型的引擎之间比是准的
        （SCREEN_KEEP 的注释）。以前快筛只在“比现在这个慢 15% 以上”时才写进 engine_for，没写（现在这个本来就是
        最快的那档）就落回“最新版”——12-07 他电脑上 27B 快筛出 b13030 最快，b13034 / b13035 都慢一点，
        可新版本一来，没 engine_for 的模型全默认用上了最新版：有证据却不按证据选。
        只认“这一轮筛完整了”的成绩（_screen_row 同一个门槛）。"""
        row = self._screen_row(path)
        if not row:
            return None
        best = min(row, key=lambda e: row[e])
        return best if best.is_file() else None

    def _proven_engine(self, arch: str = "") -> Path | None:
        """这台电脑上“别的模型比出来”最快的引擎：同一个模型至少两个引擎有过证据才算，按名次算分
        （最快的耗时 ÷ 它的耗时，加起来），赢分相同用更新的版。没测过的模型用它——
        12-07 云端：b13030 在 14B / 27B 上都最快，b13034 / b13035 都慢一点，可没证据的模型全默认落到最新版上
        （新的不一定快：同一个 27B 实聊 b12927 每秒 18.6、b13030 11.7，见 ENGINE_OLD）。
        **同一种尺子才比**（12-08 自查的最优解）：实测是聊天长度、快筛是短基准，两种数放进同一个名次里，
        只被快筛测过的会虚高、只被实测测过的被冤枉——每个模型优先用实测（≥2 个引擎），没有就用筛完整的
        快筛（≥2 个）；只算那个模型的合法候选（窗口外的证据不给它上位）。"""
        real: dict[str, dict[Path, float]] = {}
        for key, t in (self._state.get("engine_trials") or {}).items():
            p, _, e = key.partition("|")
            if not e or t.get("failed") or not t.get("turn"):
                continue
            eng = Path(e)
            if t.get("v") != BENCH_V or t.get("mtime") != _mtime(eng):
                continue
            real.setdefault(p, {})[eng] = float(t["turn"])
        screen_paths = {k.partition("|")[0] for k in (self._state.get("engine_screen") or {}) if "|" in k}
        rows: dict[str, dict[Path, float]] = {}
        for p in set(real) | screen_paths:
            ok = {e for e in self.engine_candidates(p) if not is_alt(e)}
            r = {e: t for e, t in (real.get(p) or {}).items() if e in ok}
            s = {e: t for e, t in (self._screen_row(p) or {}).items() if e in ok}
            row = r if len(r) >= 2 else (s if len(s) >= 2 else None)
            if row is not None:                     # 一个引擎有数、或尺子不够两个：比不出来，不算证据
                rows[p] = row
        scores: dict[Path, float] = {}
        for row in rows.values():
            fastest = min(row.values())
            for eng, t in row.items():
                if eng.is_file() and (not arch or engine_knows(eng, arch) is not False):
                    scores[eng] = scores.get(eng, 0.0) + fastest / t
        if not scores:
            return None
        return max(scores, key=lambda e: (scores[e], _build_no(e)))

    def caps(self, engine: Path | None = None) -> dict:
        engine = engine or self.engine_path()
        if engine is None:
            return parse_caps("")
        if is_alt(engine):
            # Strata / Magnitude 不是 llama-server：参数是它们自己的（strata_engine / magnitude_engine）。草稿层它们自己下
            return {**parse_caps(""), "mtp": True, "known": True}
        key = f"{engine}|{_mtime(engine)}"
        if key not in self._caps:
            try:
                self._caps[key] = parse_caps(self.runner([str(engine), "--help"]))
            except Exception:  # noqa: BLE001
                self._caps[key] = parse_caps("")
        return self._caps[key]

    def hardware(self) -> dict:
        """显卡（显存）和内存。显卡用引擎自己的 --list-devices 查（AMD / NVIDIA / Intel 都准）。"""
        if self.hardware_fn is not None:
            return self.hardware_fn()
        if self._hw is not None:
            return self._hw
        devices = []
        engine = self.engine_path()
        if engine is not None:
            try:
                devices = parse_devices(self.runner([str(engine), "--list-devices"]))
            except Exception:  # noqa: BLE001
                devices = []
        gpu = max(devices, key=lambda d: d["mib"], default=None)
        hw = {"gpu": gpu["name"] if gpu else "", "vram_gb": round(gpu["mib"] / 1024, 1) if gpu else 0.0,
              "ram_gb": ram_gb(), "devices": devices}
        if engine is not None:
            self._hw = hw
        return hw

    def download_engine(self, wait: bool = False) -> dict:
        """从 GitHub 下载 llama.cpp 官方构建到 data/brain/engine/<版本>。在后台线程里做。"""
        return self._job("engine", self._download_engine, wait)

    def _github_json(self, url: str):
        """GitHub 的接口：直连 / 走代理 / 国内加速，哪个通用哪个。"""
        errs = []
        for u in [url] + [a + url for a in netmod.GH_ACCEL]:
            try:
                r = self.net.get(u, transport=self.transport, timeout=httpx.Timeout(20, connect=8))
                if r.status_code == 200:
                    return r.json()
                errs.append(f"{netmod.host_of(u)} 返回 {r.status_code}")
            except Exception as e:  # noqa: BLE001
                errs.append(f"{netmod.host_of(u)} {type(e).__name__}")
        raise RuntimeError("查不到引擎的最新版本（GitHub 连不上：" + "；".join(errs[:3]) + "）。开着 Clash 就行，不用 TUN")

    def download_alt_engine(self, wait: bool = False) -> dict:
        """另下一种引擎（AMD 显卡：ROCm 版；NVIDIA：Vulkan 版）到 data/brain/engine/<版本>-<种类>，每个模型两种都试，用快的。"""
        return self._job("engine", lambda job: self._download_engine(job, alt=True), wait)

    def _download_engine(self, job: dict, alt: bool = False) -> None:
        import fnmatch
        job["progress"] = "正在查最新版本…"
        releases = self._github_json(RELEASES)
        if alt:
            pats = [(k, m, rt) for k, m, rt in alt_patterns(str((self._hw or {}).get("gpu") or self.hardware().get("gpu") or ""))]
            if not pats:
                raise RuntimeError("这台电脑没有别的引擎可试")
        else:
            pats = [("", "*" + m, rt) for m, rt in asset_patterns()]
        pick = None
        for rel in releases if isinstance(releases, list) else []:
            assets = rel.get("assets") or []
            for kind, main, rt in pats:
                a = next((x for x in assets if fnmatch.fnmatch(str(x.get("name", "")), main)
                          and not str(x.get("name", "")).startswith("cudart")), None)
                if a:
                    r = next((x for x in assets if x.get("name") == rt), None) if rt else None
                    if rt and r is None:
                        continue
                    pick = (rel, a, r, kind)
                    break
            if pick:
                break
        if pick is None:
            raise RuntimeError("最近的版本里没有适合这台电脑的构建")
        rel, asset, runtime, kind = pick
        tag = str(rel.get("tag_name") or "latest") + (f"-{kind}" if kind else "")
        dest = self.root / "engine" / tag
        if find_server(dest):
            job["progress"] = f"已经是最新版：{tag}"
            job["done"] = str(find_server(dest))
            return
        tmp = self.root / "engine" / f".{tag}.part"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        dl = self.root / "downloads"
        for a in [asset] + ([runtime] if runtime else []):
            digest = str(a.get("digest") or "")
            sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
            file = dl / a["name"]
            netmod.download(netmod.github_sources(a["browser_download_url"], self.net), file,
                            size=int(a.get("size") or 0), sha256=sha, transport=self.transport,
                            progress=lambda t: job.__setitem__("progress", t.replace("正在下载", "正在下载引擎")),
                            name=a["name"])
            if a["name"].endswith(".zip"):
                with zipfile.ZipFile(file) as z:
                    z.extractall(tmp)
            else:
                import tarfile
                with tarfile.open(file, mode="r:gz") as t:
                    t.extractall(tmp)
            file.unlink(missing_ok=True)
        server = find_server(tmp)
        if server is None:
            raise RuntimeError("下载的包里没找到 llama-server")
        if runtime:          # CUDA 运行库要和 llama-server 在同一个文件夹
            for dll in tmp.rglob("*.dll"):
                if dll.parent != server.parent and not (server.parent / dll.name).exists():
                    shutil.copy2(dll, server.parent / dll.name)
        if not sys.platform.startswith("win"):
            server.chmod(0o755)
        shutil.rmtree(dest, ignore_errors=True)
        tmp.rename(dest)
        job["done"] = str(find_server(dest))
        job["progress"] = f"引擎装好了：{tag}"
        if not kind:
            self._state["engine_checked"] = time.time()
        self._save_state()
        self._hw = None

    # ---------- 模型 ----------
    def download_model(self, choice: dict | None = None, wait: bool = False) -> dict:
        """下载推荐的模型（和它的看图文件）到 data/brain/models。大文件，要他点一下才下。"""
        choice = choice or recommend(self.hardware())
        if not choice:
            self.job = {"running": False, "what": "model", "progress": "",
                        "error": "这台电脑的显存加内存不够放推荐的模型，建议用免费的云端模型"}
            return self.job
        return self._job("model", lambda job: self._download_model(job, choice), wait)

    def _download_model(self, job: dict, choice: dict) -> None:
        """魔搭、hf-mirror、Hugging Face（直连 / 走代理）一起比速度，分块几路同时下，能接着下，下完核对。"""
        dest = self.root / "models"
        dest.mkdir(parents=True, exist_ok=True)
        files = [choice["file"]] + ([choice["mmproj"]] if choice.get("mmproj") else [])
        used = []
        for name in files:
            size, sha = KNOWN_FILES.get(name, (0, ""))
            used.append(netmod.download(model_sources(choice["repo"], name, self.net), dest / name, size=size,
                                        sha256=sha, transport=self.transport, name=name,
                                        progress=lambda t: job.__setitem__("progress", t)))
        self._state["model"] = str(dest / choice["file"])
        self._save_state()
        job["progress"] = f"模型下好了：{choice['label']}（从{used[0]}）"
        job["done"] = str(dest / choice["file"])

    def _job(self, what: str, fn: Callable[[dict], None], wait: bool) -> dict:
        with self._lock:
            if self.job.get("running"):
                return self.job
            job = self.job = {"running": True, "what": what, "progress": "", "error": "", "done": ""}

        def run() -> None:
            try:
                fn(job)
            except Exception as e:  # noqa: BLE001
                word = "下载引擎" if what == "engine" else "下载模型"
                plain = isinstance(e, (netmod.DownloadError, RuntimeError))     # 这两种的话本来就是给他看的
                job["error"] = (f"{word}没成功：{e}" if plain else f"{word}没成功：{netmod.explain(e)}")[:400]
            finally:
                job["running"] = False
        if wait or not self.background:
            run()
        else:
            threading.Thread(target=run, daemon=True, name=f"brain-{what}").start()
        return job

    def foreign(self, force: bool = False) -> list[dict]:
        """别的程序（LocModel、LM Studio……）正在跑的模型。隔 30 秒才真查一次（查进程要一两秒）。"""
        now = time.time()
        if force or now - self._foreign_at > FOREIGN_EVERY:
            self._foreign_at = now
            mine = self.proc.pid if self.proc is not None and hasattr(self.proc, "pid") else None
            try:
                procs = self.processes()
            except Exception:  # noqa: BLE001
                procs = []
            out = []
            for p in procs:
                if p.get("pid") == mine or ALIAS in str(p.get("cmd", "")):
                    continue
                if "strata" in (str(p.get("exe") or "") + " " + str(p.get("cmd") or "")[:300]).lower() \
                        and (self._state.get("strata") or {}).get("up"):
                    continue                             # 她用 Strata 开的模型（引擎是它在后台开的）
                if "magnitude" in (str(p.get("exe") or "") + " " + str(p.get("cmd") or "")[:300]).lower() \
                        and isinstance(self.proc, mag.MagProc):
                    continue                             # 她用 Magnitude 开的模型
                info = parse_cmdline(str(p.get("cmd", "")))
                if info["model"]:
                    info["exe"] = p.get("exe") or info["exe"]
                    info["pid"] = p.get("pid")
                    info["app"] = _app_name(info["exe"])
                    out.append(info)
            self._foreign = out
        return self._foreign

    def choose_model(self) -> dict:
        """用哪个模型文件：他指定的 → 别的程序正在用的 → 上次挑的 → 电脑上找到的里面最合适的。"""
        c = self.conf()
        if c.gguf:
            p = Path(c.gguf).expanduser()
            return {"path": str(p), "name": p.name, "source": "你指定的", **read_gguf(p)} if p.is_file() else {}
        ex = {str(Path(x)).lower() for x in c.exclude}
        for f in self.foreign():
            p = Path(f["model"])
            if p.is_file() and str(p).lower() not in ex and self._strong_enough(p) \
                    and not self.why_bad({"path": str(p), **read_gguf(p)}):
                self._state["model"] = str(p)
                self._state["pick_v"] = PICK_V
                if f.get("exe") and find_server(Path(f["exe"])):
                    self._state["borrowed_engine"] = str(find_server(Path(f["exe"])))
                self._save_state()
                return {"path": str(p), "name": p.name, "source": f"{f['app']} 正在用的", **read_gguf(p)}
        last = self._state.get("model")
        self.repick_why = self._repick_why(last, ex)
        if last and not self.repick_why:            # 能接着用（_repick_why 里一条条看过了）
            self._scan_bg()                          # 设置页要列出电脑上所有模型：后台找
            return {"path": last, "name": Path(last).name, "source": "她挑的", **read_gguf(Path(last))}
        self._scan()
        best = pick_model(self.found, self.hw_now(), c.exclude, self.why_bad, self.measured, **self.rule())
        self._maybe_newer_engine()
        if best:
            self._state["model"] = best["path"]
            self._state["pick_v"] = PICK_V
            self._save_state()
            return {**best, "source": "她在电脑上找到的（" + ("每秒能写 10 tok 以上的里面能力最强的" if self.ability_first()
                                                            else "你等得起的里面能力最强的") + "）"}
        return {}

    def _repick_why(self, last: str | None, ex: set) -> str:
        """上次用的模型这次为什么不接着用（换了要在“你不在时她做的”里说一声，不然那里最后一条还是“换成它了”，
        他看到的却是别的模型——11/29 设置页写着“试了模型 Qwen3-4B… 换成它了”，其实早就换回 27B 了）。空 = 接着用。"""
        if not last:
            return ""
        p = Path(last)
        if not p.is_file():
            return "文件找不到了"
        if str(p).lower() in ex:
            return "你把它排除了"
        if self._state.get("pick_v") != PICK_V:
            return "挑模型的规则改了，重新挑了一次（比如不再为了快换成弱得多的模型）"
        try:
            bad = self.why_bad({"path": last, **read_gguf(p)})
        except Exception:  # noqa: BLE001
            bad = "读不了"
        if bad:
            return f"它用不了（{bad}）"
        if self._slow_and_replaceable(last):
            return "实测太慢，有更合适的"
        if self._no_room(last):
            return "现在内存放不下它（别的程序占着），会慢得没法用"
        return ""

    def _note_repick(self, before: str | None) -> None:
        """开模型时用的不是上次那个：记一条（说清楚换回了哪个、为什么）。"""
        now = self.model.get("path")
        if not before or not now or str(Path(before)).lower() == str(Path(now)).lower():
            return
        why = self.repick_why or self.model.get("source") or ""
        self.away(f"没接着用 {Path(before).name}，现在用的是 {self.model.get('name') or Path(now).name}" + (f"：{why}" if why else ""))

    def _no_room(self, path: str) -> float:
        """上次挑的现在放不下内存（别的程序占着），一部分要从硬盘读，而且按现在的情况估一句要比他能等的久得多：
        还差多少 GB（该重新挑）；还行 = 0。放不放硬盘本身不要紧，要紧的是快不快（实测过的以实测为准，见 too_slow）。"""
        if self.proc is not None and self.proc.poll() is None:
            return 0.0
        try:
            a = assess({"path": path, **read_gguf(Path(path))}, self.hw_now())
        except Exception:  # noqa: BLE001
            return 0.0
        disk = float(a.get("disk") or 0)
        if disk and a.get("speed") and self.slow({"write": float(a["speed"]) * 1.5,
                                                  "turn": est_turn(a["speed"], work=self.work()) / 1.5}):
            return disk
        return 0.0

    def _slow_and_replaceable(self, path: str) -> bool:
        """上次挑的实测太慢（slow），而且按实测重新排有别的能力够的模型排在前面。"""
        real = self.live(path) or self.measured(path)
        if not self.slow(real):
            return False
        self._scan()
        best = pick_model(self.found, self.hw_now(), self.conf().exclude, self.why_bad, self.measured, **self.rule())
        return bool(best and str(Path(best["path"])).lower() != str(Path(path)).lower())

    def _scan(self) -> None:
        if not self._scan_done:
            self._scan_now()
            self._scan_done = True

    def _dedupe(self, got: list[dict]) -> list[dict]:
        """同一个文件复制了好几份（文件名一样、大小一样，在不同文件夹）只列一份。12-07 他截图：Qwen3-4B-Instruct 列了三遍。
        留哪一份：正在用的 → 试过 / 测过速的 → 先找到的（上次找到模型的文件夹先找）。"""
        cur = str(self.model.get("path") or "") if self.model else ""
        used = {p.split("|")[0] for p in (self._state.get("tune") or {})} | set(self._state.get("tried") or {})

        def rank(f: dict) -> int:
            p = str(f["path"])
            return 0 if cur and _same_path(p, cur) else 1 if any(_same_path(p, u) for u in used) else 2
        keep: dict[tuple, dict] = {}
        for f in got:
            k = (str(f.get("name") or "").lower(), f.get("gb"))
            if k not in keep or rank(f) < rank(keep[k]):
                keep[k] = f
        chosen = {id(f) for f in keep.values()}
        return [f for f in got if id(f) in chosen]

    def _scan_now(self) -> list[dict]:
        """找一遍电脑上的模型。上次找到过模型的文件夹先找（整盘找限时 60 秒，开着 78 GB 的模型读硬盘时，
        C 盘没找完时间就到了，后面的盘都没找——12-07 云端从 0.23.5 起 models 一直是空的）；
        超时了，上次找到的、文件还在的照旧留着。返回新找到的（以前没有的）。"""
        known = [Path(d) for d in (self._state.get("model_dirs") or []) if d] + self._tried_dirs()
        roots = list(dict.fromkeys([d for d in known if d.exists()] + list(self.roots())))
        st: dict = {}
        got = scan_ggufs(roots, deadline=60, stats=st)
        old = list(self.found or [])
        have = {os.path.normcase(os.path.realpath(f["path"])) for f in got}
        if st.get("timed_out"):
            for f in old:
                k = os.path.normcase(os.path.realpath(f["path"]))
                if k not in have and Path(f["path"]).is_file():
                    got.append(f)
                    have.add(k)
            got.sort(key=lambda x: x["name"].lower())
        got = self._dedupe(got)
        before = {os.path.normcase(os.path.realpath(f["path"])) for f in old}
        new = [f for f in got if os.path.normcase(os.path.realpath(f["path"])) not in before]
        self.found = got
        self._scan_at = time.time()
        self.scan_info = {"n": len(got), "secs": st.get("secs"), "timed_out": bool(st.get("timed_out")), "at": self._scan_at}
        dirs = list(dict.fromkeys(str(Path(f["path"]).parent) for f in got))[:20]
        if dirs and dirs != self._state.get("model_dirs"):
            self._state["model_dirs"] = dirs
            self._save_state()
        if old and new:
            self._plan_cache = None
            self.away("找到新的模型：" + "、".join(f.get("name") or Path(f["path"]).name for f in new[:3])
                      + ("等" if len(new) > 3 else "") + "（他不在时会试一下、考一下）")
        return new

    def _tried_dirs(self) -> list[Path]:
        """她开过、试过、考过的模型所在的文件夹（记录里有完整路径）：更新以后第一次找，model_dirs 还没有时也先找这些。"""
        st = self._state
        paths = [str(st.get("model") or "")]
        for k in ("tune", "engine_trials", "engine_screen", "exam", "bad", "engine_for"):
            paths += [str(x).split("|")[0] for x in (st.get(k) or {})]
        out = []
        for p in paths:
            if p and p.lower().endswith((".gguf", ".strata")):
                out.append(Path(p).parent)
        return list(dict.fromkeys(out))[:20]

    def _rescan_maybe(self) -> None:
        """隔一阵子再找一遍（以前只在开远黛时找一次：开着的时候下好的模型，要重开远黛才看得到）。"""
        if not self._scan_done or self._rescanning or time.time() - self._scan_at < RESCAN_EVERY:
            return
        self._rescanning = True

        def run() -> None:
            try:
                self._scan_now()
            except Exception:  # noqa: BLE001 — 找不到就下次再找
                self._scan_at = time.time()
            finally:
                self._rescanning = False
        if self.background:
            threading.Thread(target=run, daemon=True, name="brain-rescan").start()
        else:
            run()

    def _scan_bg(self) -> None:
        if self._scan_done:
            return
        if not self.background:
            self._scan()
            return
        threading.Thread(target=self._scan, daemon=True, name="brain-scan").start()

    # ---------- 用不了的模型：引擎不认、加载失败、自检答不对（记下来，换下一个；换了引擎 / 文件再试） ----------
    def why_bad(self, row: dict) -> str:
        """这个模型现在为什么用不了（空 = 可以试）。"""
        path = str(row.get("path", ""))
        if is_strata_file(path):
            needs = row.get("needs") if "needs" in row else read_gguf(Path(path)).get("needs")
            if needs:
                return "Strata 的模型包旁边缺 " + "、".join(needs) + "，开不起来（她下的会一起下齐）"
            if self.strata_cli() is None:
                hw_gpu = str(self.hardware().get("gpu") or "")
                if not strata.platform_key() or not strata.gpu_ok(hw_gpu):
                    return "这是 Strata 格式的模型包，只有 Strata 能开，可这台电脑的系统 / 显卡它没有引擎"
                return "这是 Strata 格式的模型包，要先装 Strata（开源的本机引擎，她会自己装）"
        engine = self.engine_path(path)
        knows = engine_knows(engine, str(row.get("arch") or "")) if row.get("arch") else None
        if knows is False:
            return f"现在的引擎{self._engine_label()}不认这种模型（{row.get('arch')}），要更新的引擎"
        rec = (self._state.get("bad") or {}).get(path)
        if not rec:
            return ""
        if re.search(r"（[^）]*(mtp|nextn|draft|eagle)[^）]*）", str(rec.get("why") or ""), re.I):
            return ""                                  # 以前把“不认 MTP 头”记成了模型坏了（见 load_error）
        same_file = rec.get("size") == _size(path)
        same_engine = rec.get("engine") == str(engine or "") and rec.get("engine_mtime") == _mtime(engine)
        if rec.get("kind") == "corrupt" and same_file:
            return f"上次加载失败：{rec.get('why')}"
        if not (same_file and same_engine):
            return ""                                  # 换了引擎 / 文件：再试一次
        if rec.get("kind") == "start" and time.time() - float(rec.get("at", 0)) > 6 * 3600:
            return ""                                  # “怎么都起不来”可能是一时的（显卡被占着）：过几个小时再试
        return f"上次自检答不对：{rec.get('why')}" if rec.get("kind") == "quiz" else f"上次加载失败：{rec.get('why')}"

    def _engine_label(self) -> str:
        e = self.engine_path()
        b = _build_no(e) if e else 0
        return f"（{engine_label(e)}）" if b else ""

    def _maybe_newer_engine(self) -> None:
        """有模型因为引擎太老用不了：自己下新引擎（一天最多一次；他指定了引擎就不动）。"""
        if self.conf().engine or self.job.get("running"):
            return
        if not any(engine_knows(self.engine_path(f["path"]), str(read_gguf(Path(f["path"])).get("arch") or "")) is False
                   for f in self.found[:50]):
            return
        if time.time() - float(self._state.get("arch_engine_at", 0)) < 86400:
            return
        self._state["arch_engine_at"] = time.time()
        self._save_state()
        self.download_engine()

    def _model_failed(self, kind: str, why: str) -> bool:
        """这个模型用不了：记下来，换下一个能用的开起来（返回 True = 已经换了、正在开）。"""
        path = str(self.model.get("path", ""))
        engine = self.engine_path()
        if path:
            self._state.setdefault("bad", {})[path] = {"kind": kind, "why": why, "size": _size(path), "at": time.time(),
                                                       "engine": str(engine or ""), "engine_mtime": _mtime(engine)}
            if self._state.get("model") == path:
                self._state.pop("model", None)
            self._save_state()
        if kind == "arch" and not self.conf().engine and not self.job.get("running"):
            self._state["arch_engine_at"] = time.time()
            self.download_engine()                    # 引擎太老：下新的（下好了这个模型会再试）
        name = self.model.get("name") or Path(path).name
        if self.conf().gguf:
            self.status = FAILED
            self.error = f"你指定的 {name} 加载不了：{why}。可以在“自己指定”里清空模型文件，让她挑别的"
            return False
        self._switches = getattr(self, "_switches", 0) + 1
        if self._switches > 3:
            self.status = FAILED
            self.error = f"连着换了几个模型都加载不了（最后是 {name}：{why}），可能是引擎或显卡驱动的问题，看下面的运行记录"
            return False
        self.model = {}
        self._scan_done = bool(self.found)
        if not self.prepare():
            if kind in ("start", "quiz", "oom") and path:
                self._state.get("bad", {}).pop(path, None)     # 没有别的可换：不拉黑它，下次还试
                self._state["model"] = path
                self._save_state()
            self.status = FAILED
            self.error = f"{name} 加载不了（{why}），电脑上也没有别的能用的模型"
            return False
        self.note = self.switched = f"{name} 加载不了（{why}），换用了 {self.model.get('name')}"
        self.profile = self.initial_profile()
        self._launch()
        return self.proc is not None

    def _strong_enough(self, p: Path) -> bool:
        """别的程序正在用的模型：能力够才接手它（LocModel 里开着个小模型时，她用电脑上更强的那个）。"""
        self._scan()
        ranked = rank_models(self.found + ([] if any(f["path"] == str(p) for f in self.found)
                                           else [{"path": str(p), "name": p.name}]), self.hardware(), self.conf().exclude)
        mine = next((r for r in ranked if r["path"] == str(p)), None)
        return mine is None or mine["verdict"] not in ("weak", "no", "excluded")

    def models(self) -> list[dict]:
        """设置页的模型列表：每个找到的模型，她用不用、为什么。"""
        if not self.found:
            return []
        rows = rank_models(self.found, self.hw_now(), self.conf().exclude, self.why_bad, self.measured, **self.rule())
        using = self.model.get("path", "")
        out = []
        for r in rows:
            out.append({"path": r["path"], "name": r.get("name") or Path(r["path"]).name, "gb": r.get("gb"),
                    "measured": bool(r.get("measured")), "turn": r.get("turn"),
                        "total": r.get("total"), "active": r.get("active"), "mtp": bool(r.get("mtp")),
                        "quant": quant_label(r.get("name") or Path(r["path"]).name, r.get("quant", "")),
                        "bpw": r.get("bpw"), "counted": bool(r.get("counted")), "lookup": r.get("lookup") or 0,
                        # 不能对话的（画图、朗读……）不写“每秒写几个字”（12-06 截图上画图模型也写着“估计每秒写 4.2 tok”）
                        "speed": None if r.get("not_chat") else r.get("speed"),
                        "verdict": r["verdict"], "why": r.get("why", ""),
                        "ability": r.get("ability"), "exam": r.get("exam"), "skill": r.get("skill"),
                        "skill_src": r.get("skill_src", ""), "unsure": bool(r.get("unsure")),
                        "using": bool(using) and str(Path(r["path"])).lower() == str(Path(using)).lower()})
        return out

    # ---------- 启动参数 ----------
    def tune_key(self) -> str:
        """试过的设置记在哪：模型文件|大小|引擎|引擎文件的时间。12-07 他：重开以后“她试过的设置”是空的——
        记录其实在，只是这四样有一样对不上（引擎文件时间变了、路径大小写 / 斜杠写法不一样）就找不到。
        现在先找完全一样的，没有就找同一个模型文件（同样大小）、同一个引擎的最近那条。"""
        m, e = self.model.get("path", ""), self.engine_path()
        exact = f"{m}|{self.model.get('size', 0)}|{e}|{_mtime(e) if e else 0}"
        tune = self._state.get("tune") or {}
        if exact in tune or not m:
            return exact
        size, found, when = str(self.model.get("size", 0)), None, -1.0
        for k, rec in tune.items():
            parts = k.split("|")
            if len(parts) < 4 or parts[1] != size or not _same_path(parts[0], m) or not _same_path(parts[2], str(e or "")):
                continue
            t = _rec_time(rec)
            if t > when:
                found, when = k, t
        return found or exact

    def initial_profile(self) -> Profile:
        rec = (self._state.get("tune") or {}).get(self.tune_key()) or {}
        c = self.conf()
        if rec.get("best"):
            prof = as_profile(rec["best"])
        elif rec.get("works"):
            prof = as_profile(rec["works"])
        else:
            mtp = bool(c.mtp and self.can_mtp())
            # MTP 只开一路：多路共用缓存时 MTP 的状态坏了会传给所有路（llama.cpp #23577），多路也不会更快
            prof = Profile(mtp=mtp, parallel=1 if mtp else 2, vision=bool(c.vision and self.extras.get("mmproj")))
        if prof.minimal and int(rec.get("launch_v") or 0) < LAUNCH_V:
            # 记着的是“基本参数”，但那是旧版本的毛病逼出来的（存聊天的文件夹没建）：完整的设置再试一次，起不来照样会退
            prof = replace(prof, minimal=False)
        if prof.mtp and not (c.mtp and self.can_mtp()):          # 后来发现 MTP 不稳 / 关掉了
            prof = replace(prof, mtp=False, parallel=2)
        if rec.get("safe") and not prof.safe:
            prof = replace(prof, safe=True)
        lean = int(rec.get("lean") or 0)
        if lean and time.time() - float(rec.get("oom_at") or 0) > 86400:
            lean -= 1                                       # 一天没再显存不够：少留一级（多留显存会变慢）
            rec["lean"], rec["oom_at"] = lean, time.time()
            self._save_state()
        if rec.get("best"):
            lean = max(lean, int(rec["best"].get("lean") or 0))   # 试出来多留显存反而快（显存满了驱动会往内存挪）
        if prof.lean != lean:
            prof = replace(prof, lean=lean)
        if prof.ctx:
            need = self.ctx_need()
            if need > prof.ctx:                  # 后来他等得起更久了（她会发更多）：上下文跟着放长，不按试的时候的
                prof = replace(prof, ctx=0 if need == FIT_CTX else need)
        return prof

    def _rec(self) -> dict:
        return self._state.setdefault("tune", {}).setdefault(self.tune_key(), {})

    def has_mtp(self) -> bool:
        """模型带 MTP 头（整合在模型文件里，或者旁边有 mtp- 文件）。"""
        return bool(self.model.get("mtp") or self.extras.get("mtp"))

    def can_mtp(self) -> bool:
        if is_alt(self.engine_path()):
            return bool(self.conf().mtp and not self._rec().get("mtp_unstable"))   # 草稿层 Strata / Magnitude 自己下
        return bool(self.has_mtp() and self.caps().get("mtp") and not self._rec().get("mtp_unstable"))

    def mtp_reason(self) -> str:
        """MTP 现在开没开、为什么（给设置页看，大白话）。"""
        if not self.model:
            return ""
        where = "旁边的 MTP 文件" if self.extras.get("mtp") and not self.model.get("mtp") else "整合在模型文件里"
        if self.profile and self.profile.mtp:
            return f"MTP 开着（{where}）"
        if not self.has_mtp():
            return "这个模型文件里没有 MTP 头，旁边也没有 mtp- 文件（换成带 MTP 的模型才能开，比如推荐的那个）"
        if not self.conf().mtp:
            return f"模型带 MTP（{where}），你在“自己指定”里关掉了"
        if not self.caps().get("mtp"):
            mine = self.engine_path() in self.own_engines()
            return (f"模型带 MTP（{where}），但现在用的引擎{'' if mine else '（借用别的程序的）'}版本太老，不支持 MTP"
                    + ("，她在下新的" if self.job.get("running") else "，她会自己下新引擎"))
        rec = self._rec()
        if rec.get("mtp_unstable"):
            return f"模型带 MTP（{where}），但自检发现开着 MTP 回答会乱（{rec['mtp_unstable']}），先关着"
        if rec.get("best") and not rec["best"].get("mtp"):
            return f"模型带 MTP（{where}），实测关着更快"
        return f"模型带 MTP（{where}），这次没开起来，用的普通模式"

    def gpu_layers(self, prof: Profile) -> int:
        """引擎太老没有 --fit 时，自己算放多少层进显卡：整个放得下就全放，放不下按比例（以前一律 999，大模型必定撑爆显存）。"""
        hw = self.hardware()
        vram, gb = float(hw.get("vram_gb") or 0), float(self.model.get("gb") or 0)
        blocks = int(self.model.get("blocks") or 0)
        room = vram - self.margin_mib(prof) / 1024 - 1.5          # 1.5 GB 给上下文缓存和计算
        if not vram or not gb or not blocks or gb <= room:
            return 999
        return max(0, int(blocks * room / gb))

    def want_parallel(self, prof: Profile) -> int:
        """开几路。慢的时候只开一路：两路时后台的事（整理记忆、过日子）会和聊天抢着算，
        而且一路空着时另一路来活会把它记着的提示清掉（--kv-unified），她每走一步都要从头再读一遍。"""
        if prof.safe or prof.lean >= 2 or self.too_slow():
            return 1
        return prof.parallel

    def spills(self) -> bool:
        """模型放不下显卡（有一部分在内存 / 硬盘上）：看上次开起来的实际情况，没开过按文件大小和显存猜。"""
        p = self.placement or self._rec().get("placement") or {}
        if p.get("gpu_gb") or p.get("cpu_gb"):
            return float(p.get("cpu_gb") or 0) >= 0.5
        vram, gb = float(self.hardware().get("vram_gb") or 0), float(self.model.get("gb") or 0)
        return bool(vram and gb and gb > vram - 1.5)

    def slot_dir(self) -> Path:
        return self.root / "slots"

    def _slot_dir_ready(self) -> bool:
        """存聊天的文件夹先建好：引擎要求 --slot-save-path 是已有的文件夹，不在就直接退出（“not a directory”）。
        以前没建：一路的设置全起不来，退到“基本参数”，上下文只有 16K（12-06 他的事全失败）。建不了就不存。"""
        try:
            self.slot_dir().mkdir(parents=True, exist_ok=True)
            return True
        except OSError:
            return False

    def keep_slot(self, payload: dict, chat: bool) -> str:
        """每次发给本机大脑之前（models.slot_keeper）：聊天那段要被挤掉就先存，下一句聊天来时读回来（brain_slot.py）。"""
        k = getattr(self, "_keeper", None)
        if k is None or self.status != READY:
            return ""
        try:
            return k.before(payload, chat)
        except Exception:  # noqa: BLE001 — 存档出什么错都不能影响她回答
            return ""

    def _new_keeper(self) -> None:
        """引擎开好了：只开一路、引擎认 --slot-save-path 时，给这次启动配一个聊天存档。"""
        self._keeper = None
        if "--slot-save-path" not in (getattr(self, "_args_used", None) or []):
            return
        from .brain_slot import SlotKeeper
        tag = {"model": str(self.model.get("path") or ""), "ctx": int(self.ctx_now() or 0),
               "kv": self.profile.kv if self.profile else "", "mtp": bool(self.profile and self.profile.mtp)}
        self._keeper = SlotKeeper(self.url[:-3], self.slot_dir(), self._http, tag)

    def _keep_chat_before_stop(self) -> None:
        """引擎要关了（远黛更新 / 重开、试设置、上下文开大、让显存……）：引擎里记着的聊天那段先存到硬盘，
        开回来第一句读回来（几秒），不用把三四万个词从头读一遍（他的电脑上约 5 分钟）。她正在回答时不存（引擎忙着）。"""
        k, proc = getattr(self, "_keeper", None), self.proc
        if k is None or self.status != READY or proc is None or proc.poll() is not None:
            return
        try:
            if not self.busy():
                k.before_stop()
        except Exception:  # noqa: BLE001 — 存不了就照旧从头读，不能挡着关引擎
            pass

    def slot_info(self) -> dict:
        k = getattr(self, "_keeper", None)
        return k.status() if k is not None else {"on": False}

    def voice_mib(self) -> int:
        """本机朗读要占多少显存（MiB；没用本机朗读 = 0）。"""
        try:
            return max(0, int(self.voice_reserve())) if self.voice_reserve is not None else 0
        except Exception:  # noqa: BLE001
            return 0

    def margin_mib(self, prof: Profile) -> int:
        """开模型时给别的程序留多少显存：多留的那几级 + 本机朗读占的（开这次模型时算好的）。"""
        return LEAN_MARGIN[min(prof.lean, 3)] + self._voice_mib

    def command(self, prof: Profile) -> list[str]:
        self._voice_mib = self.voice_mib()
        c = self.conf()
        server = self.engine_path()
        if strata.is_strata(server):
            return self.strata_command(prof, server)
        if mag.is_magnitude(server):
            return self.mag_command(prof, server)
        caps = self.caps()
        cmd = [str(server), "-m", self.model.get("path", c.gguf), "--host", "127.0.0.1", "--port", str(c.port),
               "--alias", ALIAS, "--jinja"]
        if prof.minimal:
            # 基本参数也要按她要带的量开上下文：以前写死 16384，起不来退到这一档以后她一次 3 万多个词的事全被拒（12-06）
            cmd += ["-c", str(c.ctx or max(prof.ctx or FIT_CTX, self.ctx_floor()))]
        else:
            if prof.cpu_moe and caps.get("n_cpu_moe"):
                # 发布者给 12G32G 的开法（-ngl 99 --n-cpu-moe 41）：注意力、共享层和后面几层的专家都在显卡，
                # 前 N 层的专家放内存、CPU 算。自己定了怎么分，--fit 就关掉（不然它会再改）
                cmd += ["-c", str(c.ctx or max(prof.ctx or FIT_CTX, self.ctx_floor())), "-ngl", "999",
                        "--n-cpu-moe", str(prof.cpu_moe)]
                if caps.get("fit"):
                    cmd += ["--fit", "off"]
            elif c.ctx:
                cmd += ["-c", str(c.ctx)]
            elif caps.get("fit"):
                cmd += ["--fit", "on", "--fit-ctx", str(max(prof.ctx or FIT_CTX, self.ctx_floor()))]   # 显存怎么分交给它；上下文至少这么长
                if (prof.lean or self._voice_mib) and caps.get("fit_target"):
                    cmd += ["--fit-target", str(self.margin_mib(prof))]   # 给别的程序（和她的声音）多留点显存
            else:
                cmd += ["-c", str(max(prof.ctx or FIT_CTX, self.ctx_floor())), "-ngl", str(self.gpu_layers(prof))]
            parallel = self.want_parallel(prof)
            self._launched_np = parallel
            cmd += ["-np", str(parallel)]
            if parallel > 1 and caps.get("kv_unified"):
                cmd += ["--kv-unified"]
            if caps.get("flash", True):
                cmd += ["-fa", "on" if prof.fa else "off"]
            cmd += ["-b", "2048", "-ub", str(512 if prof.lean >= 3 else prof.ubatch)]
            if not prof.safe:                  # 稳妥模式：缓存不压缩、不挪用
                if prof.kv == "q8_0":
                    cmd += ["-ctk", "q8_0", "-ctv", "q8_0"]
                if caps.get("cache_reuse", True):
                    cmd += ["--cache-reuse", "256"]
            if parallel == 1 and caps.get("slot_save") and self._slot_dir_ready():
                # 只开一路：聊天那段要被检查、后台的事挤掉前存到硬盘，下一句读回来，不用从头读（brain_slot.py）
                cmd += ["--slot-save-path", str(self.slot_dir())]
                if caps.get("cache_ram") and self.spills():
                    # 模型有一部分放在内存 / 硬盘上：引擎默认还要拿最多 8 GB 内存记读过的提示，把模型挤到硬盘上；
                    # 聊天那段已经存在硬盘上了，内存留给模型
                    cmd += ["--cache-ram", "0"]
            if caps.get("template_kwargs", True):
                # 默认不想：整理记忆、过日子这些后台的事不用想；要想的那句她单独打开（models.thinking）
                cmd += ["--chat-template-kwargs", '{"enable_thinking":false}']
            if prof.mtp:
                if self.extras.get("mtp") and not self.model.get("mtp"):
                    cmd += ["--spec-draft-model", self.extras["mtp"]]
                cmd += ["--spec-type", "draft-mtp", "--spec-draft-n-max", "2"]
        lora = self.lora_now()
        if lora:
            cmd += ["--lora", lora]            # 模型旁边的 LoRA 补丁（比如去审查的）：带不上的话 _wait_ready 记下来、不带它再开
        if prof.vision and self.extras.get("mmproj"):
            cmd += ["--mmproj", self.extras["mmproj"]]
            if prof.mm_cpu and caps.get("mmproj_offload"):
                cmd += ["--no-mmproj-offload"]
        if not prof.mmap and caps.get("no_mmap"):
            cmd += ["--no-mmap"]               # 放内存的那部分真读进内存：Windows 内存紧时不会把它挤回硬盘、用到再读
        if int(self.model.get("lookup_params") or 0) and caps.get("lazy"):
            # 有查表的大张量（LOOKUP_TENSORS，Qwen4 的 n-gram 表约 11 GB）：一定按需读。引擎默认 auto，
            # 但关了映射（--no-mmap）时有的显卡会退回“整个读进内存”，内存就不够了
            cmd += ["--lazy-mode", "on"]
        if prof.threads:
            cmd += ["-t", str(prof.threads)]   # 放内存那部分 CPU 用几个线程算（见 tune_candidates）
        dev = self._rec().get("device") if self.model.get("path") else ""
        if dev and caps.get("device"):
            cmd += ["--device", dev]           # 引擎把集成显卡也用上了（模型被分到很慢的核显上）：只用独立显卡
        if c.extra.strip():
            import shlex
            cmd += shlex.split(c.extra, posix=not sys.platform.startswith("win"))
        return cmd

    def lora_now(self) -> str:
        """这次开要带的 LoRA 补丁：模型旁边有、引擎认 --lora、这个模型带它没失败过。"""
        lora = str(self.extras.get("lora") or "")
        if not lora or not self.caps().get("lora", True):
            return ""
        if str(self.model.get("path") or "") in self._state.get("lora_bad", {}):
            return ""
        return lora

    def _lora_failed(self, tail: str) -> bool:
        """带着 LoRA 补丁没起来：记下这个模型带不上它，不带再开一次（他要的是能用；补丁对不上不该把模型也判成坏的）。"""
        if "--lora" not in (self._args_used or []):
            return False
        path = str(self.model.get("path") or "")
        last = tail.strip().splitlines()[-1][:160] if tail.strip() else ""
        self._state.setdefault("lora_bad", {})[path] = {"lora": Path(str(self.extras.get("lora") or "")).name,
                                                         "why": last, "at": time.time()}
        self._save_state()
        self.note = f"补丁 {Path(str(self.extras.get('lora') or '')).name} 带不上（{last[:60]}），先不带它开"
        self.away(f"{short_model_name(str(self.model.get('name') or ''))} 旁边的补丁 "
                  f"{Path(str(self.extras.get('lora') or '')).name} 引擎带不上，先不带它用；"
                  "要去审查的话得换已经去过审查的模型文件")
        self._launch()
        return True

    def strata_command(self, prof: Profile, cli: Path) -> list[str]:
        """用 Strata 开（strata_engine.py）：上下文和 llama.cpp 一样按她要带的量；他不在、第一次试的时候让它自己调参数
        （--tune quick，约 20 分钟，同样的选择以后直接用；只在缓存 8 位的两种上调，压到 4 位那种不再调一遍）。"""
        c = self.conf()
        path = str(self.model.get("path", c.gguf))
        np_ = max(1, min(prof.parallel, self.want_parallel(prof), 2))
        self._launched_np = np_
        tune = bool(self.tuning and prof.kv == "q8_0" and self._strata_notune != path)
        return strata.launch_cmd(cli, path, c.port, c.ctx or max(prof.ctx or FIT_CTX, self.ctx_floor()), mtp=prof.mtp,
                                 kv=prof.kv if not prof.safe else "f16", parallel=np_, vision=False, tune=tune)

    def mag_command(self, prof: Profile, cli: Path) -> list[str]:
        """用 Magnitude 开（magnitude_engine.py）：命令只是 `magnitude serve`；模型、上下文（和 llama.cpp 一样按她要带的量）、
        草稿层开不开记在 _mag_spec，MagProc 等服务开好了再告诉它。放显卡 / 内存 / 硬盘它自己按这台电脑定。"""
        c = self.conf()
        path = str(self.model.get("path", c.gguf))
        self._launched_np = 1
        self._mag_spec = {"path": path, "ctx": c.ctx or max(prof.ctx or FIT_CTX, self.ctx_floor()), "mtp": bool(prof.mtp),
                          "shards": [str(x) for x in split_parts(Path(path))], "size": int(self.model.get("size") or 0)}
        return [str(cli), "serve"]

    # ---------- 准备（引擎、模型）----------
    def problem(self) -> str:
        """现在为什么开不了（空 = 可以开）。"""
        c = self.conf()
        if c.gguf and not Path(c.gguf).expanduser().is_file():
            return f"找不到你指定的模型文件：{c.gguf}"
        if c.engine and find_server(Path(c.engine)) is None:
            return f"你指定的位置没有 llama-server：{c.engine}"
        if self.engine_path() is None:
            return "还没有引擎（正在自己下载）" if self.job.get("running") and self.job.get("what") == "engine" \
                else "还没有引擎"
        if not self.model.get("path"):
            return "电脑上没找到能用的模型文件"
        return ""

    def prepare(self) -> bool:
        """开之前把引擎和模型准备好（缺什么自己去弄）。准备好了返回 True。"""
        if self.engine_path() is None:
            if not self.job.get("running"):
                self.note = "正在下载引擎（llama.cpp，约 40MB）"
                self.download_engine(wait=not self.background)
            if self.engine_path() is None:
                if self.job.get("error") and not self.job.get("running"):
                    self.status, self.error = FAILED, self.job["error"]
                else:
                    self.status = PREPARING
                return False
        if not self.model.get("path") or (self.conf().gguf and self.model.get("path") != self.conf().gguf):
            self.note = "正在找模型文件"
            before = self._state.get("model")
            self.repick_why = ""
            self.model = self.choose_model()
            self._note_repick(before)
            if not self.model.get("path"):
                rec = recommend(self.hardware())
                self.status, self.note = FAILED, ""
                tight = [r for r in (rank_models(self.found, self.hw_now(), self.conf().exclude) if self.found else [])
                         if r.get("disk") and r["verdict"] == "no" and gb_fits_total(r, self.hardware())]
                if tight:
                    free = self.hw_now().get("ram_free_gb", 0)
                    self.error = (f"现在内存只空着 {free:g} GB（别的程序占着），能力够的模型放不下，"
                                  "从硬盘读估计慢得没法用。先用云端模型，内存空出来了她会自己开起来")
                    return False
                self.error = ("电脑上没找到能用的模型文件。" + (f"可以点“下载推荐的模型”：{rec['label']}" if rec
                              else "这台电脑显存加内存不够放推荐的模型，建议用免费的云端模型"))
                return False
        self.extras = sidecars(Path(self.model["path"]))      # 看图文件、MTP 头（也许刚下好）
        self.note = ""
        return True

    # ---------- 启动 / 停止 ----------
    def start(self, wait: bool = False, prof: Profile | None = None) -> str:
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                return ""
            if not self.prepare():
                return self.error or STATUS_TEXT[self.status]
            why = self.problem()
            if why:
                self.status, self.error = FAILED, why
                return why
            self.profile = prof or self.initial_profile()
            self._check_vram()
            self._launch()
        if wait or not self.background:
            self._wait_ready()
        else:
            threading.Thread(target=self._wait_ready, daemon=True, name="brain-start").start()
        return ""

    def _launch(self) -> None:
        if self.closing:
            self.proc, self.status = None, OFF
            return
        self._kill_leftovers()
        self.root.mkdir(parents=True, exist_ok=True)
        cmd = self.command(self.profile)
        self._args_used = cmd
        self._close_log()
        log = self._log = open(self.log_path, "w", encoding="utf-8", errors="replace")  # noqa: SIM115
        self._log_pos = 0
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            if strata.is_strata(cmd[0]):
                # Strata：准备好、在后台开好服务就返回；包成和 llama-server 一样用（strata_engine.StrataProc）
                self._state.setdefault("strata", {})["up"] = time.time()
                self._save_state()
                self.proc = strata.StrataProc(cmd, log, self.popen, self._health_ok, self.strata_run,
                                              lambda: self.log_tail(80), env=self._strata_env(), creationflags=flags)
                kill_with_us(self.proc.launcher)
                self.status, self.error, self.started_at = STARTING, "", time.time()
                return
            if mag.is_magnitude(cmd[0]):
                # Magnitude：开它的服务、让它加载模型；这个端口上开一个小转发，用起来和 llama-server 一样（magnitude_engine.MagProc）
                self._state.setdefault("magnitude", {})["up"] = time.time()
                self._save_state()
                sp = self._mag_spec or {}
                self.proc = mag.MagProc(cmd[0], sp.get("path") or str(self.model.get("path") or ""), self.conf().port,
                                        int(sp.get("ctx") or FIT_CTX), bool(sp.get("mtp")), log, self.popen, self.mag_run,
                                        env=self._mag_env(), creationflags=flags, shards=sp.get("shards"),
                                        size=int(sp.get("size") or 0), killer=self.killer)
                if self.proc.launcher is not None:
                    kill_with_us(self.proc.launcher)
                self.status, self.error, self.started_at = STARTING, "", time.time()
                return
            # 引擎放在自己的文件夹里运行（Windows 上它旁边的 dll 才找得到）
            self.proc = self.popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   creationflags=flags, cwd=str(Path(cmd[0]).parent))
            kill_with_us(self.proc)
        except OSError as e:
            self._close_log()
            self.proc = None
            self.status, self.error = FAILED, f"引擎启动不了：{e}"
            return
        self.status, self.error, self.started_at = STARTING, "", time.time()

    def _health_ok(self) -> bool:
        try:
            with self._http(3) as http:
                return http.get(self.url[:-3] + "/health").status_code == 200
        except httpx.HTTPError:
            return False

    def _wait_ready(self) -> None:
        """等模型开好。壳：循环里任何意外错误都停下来说原因，绝不让设置页永远停在“正在加载模型”。"""
        try:
            self._wait_ready_impl()
        except Exception as e:  # noqa: BLE001
            import traceback
            try:
                with open(self.log_path, "a", encoding="utf-8", errors="replace") as f:
                    f.write("\n[ycm] 打开本地模型时等模型里出错了：\n" + traceback.format_exc())
            except OSError:
                pass
            with self._lock:
                self.status, self.error = FAILED, f"加载模型时出错了：{type(e).__name__}: {str(e)[:160]}（看下面的运行记录）"

    def _wait_ready_impl(self) -> None:
        proc = self.proc
        deadline = time.time() + float(getattr(proc, "start_timeout", START_TIMEOUT) or START_TIMEOUT)
        while time.time() < deadline:
            if proc is None or proc is not self.proc:
                return
            if isinstance(proc, strata.StrataProc) and proc.poll() is not None:
                if self._strata_failed(proc):
                    proc = self.proc
                    deadline = time.time() + float(getattr(proc, "start_timeout", START_TIMEOUT) or START_TIMEOUT)
                    continue
                return
            if isinstance(proc, mag.MagProc):
                if proc.poll() is not None:
                    if self._mag_failed(proc):
                        proc = self.proc
                        deadline = time.time() + float(getattr(proc, "start_timeout", START_TIMEOUT) or START_TIMEOUT)
                        continue
                    return
                if proc.stage and not self.tuning:
                    self.note = proc.stage                # 它在做什么（评估、调算法、加载 37%……），设置页看得到
            if proc.poll() is not None:
                tail = self.log_tail(60)
                kind, why = load_error(tail)
                with self._lock:
                    if self._lora_failed(tail):
                        proc = self.proc
                        continue
                if kind in ("arch", "corrupt", "load"):     # 模型本身的问题：少开几样也没用，换模型
                    with self._lock:
                        if self._model_failed(kind, why):
                            proc = self.proc
                            deadline = time.time() + START_TIMEOUT
                            continue
                    return
                nxt = next_fallback(self.profile) if self.profile else None
                if nxt is not None:                       # 起不来：少开一样再试
                    self.note = f"“{self.profile.name()}”没起来，换“{nxt.name()}”再试"
                    with self._lock:
                        self.profile = nxt
                        self._launch()
                    proc = self.proc
                    continue
                with self._lock:                              # 什么设置都起不来：换个模型试试
                    if self._model_failed(kind or "start", why or "怎么设置都起不来：" + (
                            tail.strip().splitlines()[-1][:120] if tail.strip() else f"退出码 {proc.returncode}")):
                        proc = self.proc
                        deadline = time.time() + START_TIMEOUT
                        continue
                return
            try:
                with self._http(2) as http:
                    r = http.get(self.url[:-3] + "/health")
                if r.status_code == 200:
                    if not self._check_answers():
                        proc = self.proc                  # 自检没过：已经换了设置重新开，接着等
                        deadline = time.time() + START_TIMEOUT
                        continue
                    self.status, self.note = READY, ""
                    self._cold = True              # 刚开：引擎里什么都没读过，下一句聊天要整段读（不拿它学一句的量）
                    self._switches = 0
                    self._read_placement()
                    if isinstance(proc, mag.MagProc) and proc.ctx_used:
                        self.placement["ctx"] = proc.ctx_used     # 它真开的上下文（运行记录里没有 llama-server 那几行）
                    self._new_keeper()
                    self._state.setdefault("good", {})[self.model.get("path", "")] = time.time()
                    self._remember_works()
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1.0)
        self.status, self.error = FAILED, f"{START_TIMEOUT // 60} 分钟还没加载好（模型太大，或者放到了硬盘上）"

    def _strata_failed(self, proc) -> bool:
        """Strata 没开起来 / 服务没了。返回 True = 换了个开法正在重开。
        先不让它调参数，再关掉 MTP（草稿层下不来）；正在试 Strata 就记失败（engine_trial 换回去）；
        平常用的就是它：这个模型先回到 llama.cpp，不能让她没得用。不当成模型坏了（模型在 llama.cpp 上好好的）。"""
        why = proc.why or "没开起来"
        path = str(self.model.get("path", ""))
        name = self.model.get("name") or Path(path).name
        st = self._state.setdefault("strata", {})
        self._strata_learn(why)
        st["last"] = {"at": time.time(), "why": why[:300], "model": Path(path).name,
                      "args": [a for a in proc.cmd[1:] if not re.search(r"[\\/]", a)][:40]}
        st.pop("up", None)
        self._save_state()
        with self._lock:
            if "--tune" in proc.cmd and not proc.served:
                self._strata_notune = path
                self.note = f"Strata 调参数时没开起来（{why[:80]}），先不调参数再开"
                self._launch()
                return self.proc is not None
            if self.profile and self.profile.mtp and not proc.served:
                self.note = f"Strata 开着 MTP 没起来（{why[:80]}），关掉 MTP 再开"
                self.profile = replace(self.profile, mtp=False, parallel=1)
                self._launch()
                return self.proc is not None
            if is_strata_file(path):
                # Strata 格式的包没有 llama.cpp 可退：记下原因（换了 Strata 版本或文件再试；内存 / 显存不够过几个小时再试），
                # 她照旧用别的模型（试的时候 strata_trial / exam_trial 会换回原来的）
                kind = "start" if MEMORY_ERROR.search(why) else "strata"
                t = self._state.get("engine_try") or {}
                if not (t.get("path") == path and t.get("engine") == str(proc.cli)) and not self.tuning:
                    # 平常用的就是它：记下、换下一个能用的模型开起来（不能让她没得用）
                    self.away(f"Strata 开 {name} 没起来（{why[:120]}），换用别的模型；Strata 有新版时再试")
                    return self._model_failed(kind, f"Strata 没开起来：{why[:200]}")
                self._state.setdefault("bad", {})[path] = {"kind": kind, "why": f"Strata 没开起来：{why[:200]}", "size": _size(path),
                                                           "at": time.time(), "engine": str(proc.cli), "engine_mtime": _mtime(proc.cli)}
                if self._state.get("model") == path:
                    self._state.pop("model", None)
                self._save_state()
                self.status, self.error = FAILED, f"Strata 没开起来：{why}"
                return False
            t = self._state.get("engine_try") or {}
            if t.get("path") == path and t.get("engine") == str(proc.cli):
                self.status, self.error = FAILED, f"Strata 没开起来：{why}"
                return False
            chosen = (self._state.get("engine_for") or {}).get(path) or {}
            if chosen.get("engine") == str(proc.cli):
                self._state["engine_for"].pop(path, None)
                self.away(f"Strata 开 {name} 没起来（{why[:120]}），这个模型先换回 llama.cpp；下次他不在时再试 Strata")
                self._save_state()
            if strata.is_strata(self.engine_path()):
                self.status, self.error = FAILED, f"Strata 没开起来：{why}"
                return False
            self.profile = self.initial_profile()
            self._launch()
            return self.proc is not None

    def _mag_failed(self, proc) -> bool:
        """Magnitude 没开起来 / 服务没了。返回 True = 换了个开法正在重开。开着草稿层没起来先关掉再开；正在试 Magnitude 就记失败
        （engine_trial / mag_trial 换回去）；平常用的就是它：这个模型先回到 llama.cpp，不能让她没得用。不当成模型坏了。"""
        why = proc.why or "没开起来"
        path = str(self.model.get("path", ""))
        name = self.model.get("name") or Path(path).name
        st = self._state.setdefault("magnitude", {})
        st["last"] = {"at": time.time(), "why": why[:300], "model": Path(path).name, "served": bool(proc.served)}
        st.pop("up", None)
        self._save_state()
        with self._lock:
            if self.profile and self.profile.mtp and not proc.served and proc.mid:
                self.note = f"Magnitude 开着草稿层没起来（{why[:80]}），关掉草稿层再开"
                self.profile = replace(self.profile, mtp=False, parallel=1)
                self._launch()
                return self.proc is not None
            t = self._state.get("engine_try") or {}
            if t.get("path") == path and _same_path(str(t.get("engine") or ""), proc.cli):
                self.status, self.error = FAILED, f"Magnitude 没开起来：{why}"
                return False
            chosen = (self._state.get("engine_for") or {}).get(path) or {}
            if _same_path(str(chosen.get("engine") or ""), proc.cli):
                self._state["engine_for"].pop(path, None)
                self.away(f"Magnitude 开 {name} 没起来（{why[:120]}），这个模型先换回 llama.cpp；下次他不在时再试 Magnitude")
                self._save_state()
            if mag.is_magnitude(self.engine_path()):
                self.status, self.error = FAILED, f"Magnitude 没开起来：{why}"
                return False
            self.profile = self.initial_profile()
            self._launch()
            return self.proc is not None

    # ---------- 自检：开起来以后答几道小题，答错就换稳妥的设置 ----------
    def quiz(self) -> dict:
        """答 QUIZ 里的题（中间换着开关“想”）。返回 {"ok": bool, "wrong": [...], "answers": [...]}。"""
        answers, wrong, prev = [], [], ""
        with self._http(240) as http:
            for q, think, expect in QUIZ:
                body = {"model": ALIAS, "temperature": 0, "max_tokens": 160 if think else 24,
                        "messages": [{"role": "system", "content": "你是远黛。照要求简短回答。"},
                                     {"role": "user", "content": q}],
                        "chat_template_kwargs": {"enable_thinking": think}}
                if think:
                    body["thinking_budget_tokens"] = 48
                data = self._ask_live(http, body, f"开起来自检：第 {len(answers) + 1}/{len(QUIZ)} 题" + ("（先想一下）" if think else ""), q)
                msg = ((data.get("choices") or [{}])[0].get("message") or {})
                a = str(msg.get("content") or "").strip()
                ok = quiz_ok(a, expect, prev)
                answers.append(a[:60])
                if ok is False:
                    wrong.append(f"问“{q.split('：')[-1]}”答了“{a[:30]}”")
                if a:
                    prev = a
        return {"ok": not wrong, "wrong": wrong, "answers": answers, "at": time.time()}

    def _check_answers(self) -> bool:
        """这种设置第一次开起来时自检一次。没过：MTP 开着就关掉 MTP；不然换稳妥模式；都试过了就照常用、说明情况。
        返回 False = 换了设置正在重开。"""
        rec = self._rec()
        # 只是多留了显存（lean）不算新设置：不用再自检一遍
        name = json.dumps({k: v for k, v in asdict(self.profile).items() if k != "lean"}, sort_keys=True) \
            if self.profile else ""
        checked = rec.setdefault("checked", {})
        if not self.profile or name in checked:
            return True
        self.note = "开起来了，答几道小题自检一下回答对不对"
        try:
            res = self.quiz()
        except Exception as e:  # noqa: BLE001 — 自检本身出错（超时之类）：不算没过
            res = {"ok": True, "wrong": [], "error": f"{type(e).__name__}: {e}"[:200], "at": time.time()}
        self.selftest = {**res, "profile": self.profile.name()}
        checked[name] = res["ok"]
        if res["ok"]:
            self._save_state()
            return True
        why = "；".join(res["wrong"][:2])
        nxt = None
        if self.profile.mtp:
            rec["mtp_unstable"] = why
            nxt = replace(self.profile, mtp=False, parallel=2)
        elif not self.profile.safe:
            rec["safe"] = True
            nxt = replace(self.profile, safe=True)
        self._save_state()
        if nxt is None:
            rec["broken"] = why                     # 都试过了还答不对：换别的模型；没别的就照常用，设置页说清楚
            self._save_state()
            if not self.conf().gguf:
                keep = dict(self.model)
                with self._lock:
                    self.stop(STARTING)
                    if self._model_failed("quiz", why):
                        return False
                    if self.proc is None:               # 没有别的模型：重新开回这个，照常用
                        self.model, self.status, self.error, self.note = keep, STARTING, "", ""
                        self.extras = sidecars(Path(keep["path"]))
                        self._launch()
                        return False
            return True
        self.note = f"自检没过（{why}），换“{nxt.name()}”再开"
        with self._lock:
            self.stop(STARTING)
            self.profile = nxt
            self._launch()
        return False

    # ---------- 运行中显存不够（别的程序后来占了显卡）：多留余地重开 ----------
    def _check_vram(self) -> None:
        """开之前看一眼显卡现在空着多少（别的程序占了多少）：设置页告诉他，慢的时候知道为什么。"""
        try:
            self.ram_free_at = float(self.ram_free_fn() or 0) if self.ram_free_fn else 0.0
        except Exception:  # noqa: BLE001
            self.ram_free_at = 0.0
        engine = self.engine_path()
        if is_alt(engine):
            engine = next(iter(self.own_engines()), None)   # 看显卡空着多少：借 llama-server 问（Strata / Magnitude 没有这个命令）
        if engine is None:
            return
        try:
            devs = parse_devices(self.runner([str(engine), "--list-devices"]))
        except Exception:  # noqa: BLE001
            return
        gpu = max(devs, key=lambda d: d["mib"], default=None)
        if gpu:
            self.vram = {"total": round(gpu["mib"] / 1024, 1), "free": round(gpu["free"] / 1024, 1), "at": time.time()}

    def _read_placement(self) -> None:
        """开好了：从运行记录开头读引擎自己写的“模型放在哪”（显卡多少、内存多少、拆成几段）。"""
        try:
            with open(self.log_path, "rb") as f:
                text = f.read(4 * 1024 ** 2).decode("utf-8", "replace")
        except OSError:
            text = ""
        self.placement = load_report(text)
        if not (self.placement.get("gpu_gb") or self.placement.get("cpu_gb")):
            # 认不出：留几行相关的原文，下次好对着改；先按 Windows 的显存数估
            hint = [ln.strip()[:160] for ln in text.splitlines() if re.search(r"buffer size|offload", ln)][:6]
            self._state["placement_miss"] = {"at": time.time(), "lines": hint, "chars": len(text)}
            self.placement.update(self._placement_from_windows())
        self.vulkan = parse_vulkan(text)
        self._check_devices()
        if self.placement and self.ram_free_at:
            # 放在内存里的比开之前空着的内存还多：多出来的系统只能放到硬盘上，每写一个字都要从硬盘读
            need = float(self.placement.get("cpu_gb") or 0) + float(self.placement.get("kv_cpu_gb") or 0)
            disk = round(need - (self.ram_free_at - RAM_SPARE / 2), 1)
            if disk > 0.3:
                self.placement["disk_gb"] = disk
        if self.placement and self.model.get("path"):
            self._rec()["placement"] = {**self.placement, "profile": asdict(self.profile) if self.profile else None}
            self._save_state()

    def _placement_from_windows(self) -> dict:
        """运行记录里认不出“模型放在哪”：按 Windows 记的、模型程序实际占的显存估（任务管理器那份数据）。
        占的显存比模型文件还多 = 整个在显卡里；少 = 差的那部分在内存里（显存里还有上下文缓存和计算用的，约 1 GB）。"""
        try:
            g = self.gpu_check()
        except Exception:  # noqa: BLE001
            g = {}
        own, size = float(((g or {}).get("own") or {}).get("gb") or 0), float(self.model.get("gb") or 0)
        if not own or not size:
            return {}
        if own >= size * 0.97:
            return {"gpu_gb": round(size, 2), "cpu_gb": 0.0, "guessed": True}
        gpu = max(own - 1.0, 0.0)
        return {"gpu_gb": round(gpu, 2), "cpu_gb": round(max(size - gpu, 0.0), 2), "guessed": True}

    def lag(self) -> dict | None:
        """实测的写字速度和“按模型放的位置这台电脑该有的”差多少：{"ideal", "real", "ratio"}；不知道 = None。"""
        rep = self.placement or (self._rec().get("placement") if self.model.get("path") else None) or {}
        real = self.speed_now()
        if not rep or not real or not real.get("write"):
            return None
        ideal = ideal_speed(self.model, rep)
        if not ideal:
            return None
        return {"ideal": ideal, "real": float(real["write"]), "ratio": round(float(real["write"]) / ideal, 2)}

    def underperforming(self) -> bool:
        """比这台电脑该有的慢太多（不到三成）：多半是设置的问题（某种计算落到了 CPU 上、显存被挤到共享内存里……），
        不是模型太大——值得试别的设置。"""
        lag = self.lag()
        return bool(lag and lag["ratio"] < UNDER)

    def _new_log(self) -> str:
        """运行记录里上次看过之后新写的部分。"""
        try:
            with open(self.log_path, "rb") as f:
                f.seek(0, 2)
                end = f.tell()
                if end < self._log_pos:
                    self._log_pos = 0
                f.seek(self._log_pos)
                data = f.read(min(end - self._log_pos, 2 * 1024 ** 2))
                self._log_pos = end
            return data.decode("utf-8", "replace")
        except OSError:
            return ""

    def out_of_memory(self, detail: str = "") -> bool:
        """显存不够了：记下来（下次开也多留），多留一级显存马上重开（模型这时已经什么都答不了，不用等她说完）。
        返回 False = 刚处理过（几十秒内又报一次，是同一次的）。"""
        if time.time() - self._oom_at < 45:
            return False
        self._oom_at = time.time()
        rec = self._rec()
        lean = min(int(rec.get("lean") or 0) + 1, 3)
        rec["lean"] = lean
        rec["oom"] = int(rec.get("oom") or 0) + 1
        rec["oom_at"] = time.time()
        self._save_state()
        self.glitches = (self.glitches + [{"kind": "oom", "detail": detail[:80], "at": time.time()}])[-10:]
        self.memory_note = (f"运行中显存不够了（{rec['oom']} 次；多半是别的程序后来占了显卡），"
                            f"现在给别的程序多留 {LEAN_MARGIN[lean] // 1024} GB 显存")
        self.note = "显存不够了，多留点显存重新开"
        self.stop()
        self._restarts.clear()
        self._start_bg()
        return True

    def handle_trouble(self, url: str, text: str) -> bool:
        """models.py 收到本机大脑的报错时问一下：显存不够 → 多留显存重开；这次发的超过了上下文 → 上下文开长一点重开。
        等它好了返回 True（她会再问一次）。"""
        if (url or "").rstrip("/") != self.url:
            return False
        over = OVERFLOW.search(text or "")
        if over:
            if not self.grow_ctx(int(over.group(1)), int(over.group(2))):
                return False
        elif CONTEXT_FULL.search(text or ""):
            now = int((self.placement or {}).get("ctx") or 0) or max(FIT_CTX, self.ctx_floor())
            if not self.grow_ctx(now, now):              # 读的加写的占满了整个上下文：按占满算，再开长一档
                return False
        elif MEMORY_ERROR.search(text or ""):
            self.out_of_memory(text)
        else:
            return False
        deadline = time.time() + START_TIMEOUT
        while time.time() < deadline:
            if self.status == READY and self.proc is not None and self.proc.poll() is None:
                return True
            if self.status in (FAILED, OFF, YIELDED):
                return False
            time.sleep(0.5)
        return False

    def glitch(self, kind: str, detail: str = "") -> None:
        """聊天里发现回答不对劲（把上一句又说一遍）：记下来，等她说完这句换稳妥的设置重开。"""
        self.glitches = (self.glitches + [{"kind": kind, "detail": detail[:80], "at": time.time()}])[-10:]
        recent = [g for g in self.glitches if time.time() - g["at"] < 3600]
        rec = self._rec()
        if self.profile and self.profile.mtp:
            rec["mtp_unstable"] = "聊天时把上一句又说了一遍"
            self._pending_fix = "关掉 MTP"
        elif len(recent) >= GLITCH_LIMIT and self.profile and not self.profile.safe:
            rec["safe"] = True
            self._pending_fix = "换稳妥模式"
        else:
            self._pending_fix = self._pending_fix or "重新开一下（清掉模型里留着的状态）"
        self._save_state()

    def _remember_works(self) -> None:
        tune = self._state.setdefault("tune", {})
        rec = tune.setdefault(self.tune_key(), {})
        rec["works"] = asdict(self.profile)
        if not self.profile.minimal and (rec.get("best") or {}).get("minimal"):
            rec["best"] = {**rec["best"], "minimal": False}   # 完整的设置起来了：试出来的那套也不用再只开基本参数
        rec["launch_v"] = LAUNCH_V
        self._save_state()

    def _close_log(self) -> None:
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def restart(self) -> str:
        """他点了“重新启动”（或改了设置）：停掉，忘掉之前的失败次数，重新挑模型，再开。"""
        self.stop()
        self._restarts.clear()
        self._retry_at = 0.0
        self._switches = 0
        self.model = {}
        self._scan_done = False
        self._hw = None
        if not self.conf().enabled:
            return ""
        return self.start()

    def _kill_leftovers(self) -> None:
        """上次的远黛没把引擎关掉（退出时被直接结束、崩溃……）：它还占着显存、内存和端口。开新的之前先结束它。
        只认她自己开的（命令行里有 --alias yuandai-brain、端口一样），不碰 LocModel 之类别的程序的。"""
        mine = self.proc.pid if self.proc is not None and hasattr(self.proc, "pid") else None
        try:
            procs = self.processes()
        except Exception:  # noqa: BLE001
            procs = []
        port = str(self.conf().port)
        killed = []
        for p in procs:
            cmd = str(p.get("cmd", ""))
            if p.get("pid") and p.get("pid") != mine and ALIAS in cmd and re.search(rf"--port\s+{port}\b", cmd):
                self.killer(int(p["pid"]))
                killed.append(Path(parse_cmdline(cmd).get("model") or "").name or str(p["pid"]))
        st = self._state.get("strata") or {}
        cli = self.strata_cli() if st.get("up") else None
        if cli is not None and not isinstance(self.proc, strata.StrataProc):
            # 上次用 Strata 开的（它的服务在后台）：关掉她开的那个（--preset yuandai），别的 Strata 不碰
            try:
                self.strata_run(strata.stop_cmd(cli), timeout=120)
            except Exception:  # noqa: BLE001
                pass
            st.pop("up", None)
            self._save_state()
        mst = self._state.get("magnitude") or {}
        if mst.get("up") and not isinstance(self.proc, mag.MagProc):
            mst.pop("up", None)                          # 上次用 Magnitude 开的：它的服务跟着远黛一起结束了（kill_with_us）
            self._save_state()
        if killed:
            self.leftover = f"上次没关掉的模型还开着（{'、'.join(killed)}），已经结束它，显存放出来了"
            self._foreign_at = 0.0
            time.sleep(1.0 if self.background else 0)        # 等系统把显存收回去

    def shutdown(self) -> None:
        """远黛要退出 / 重启：关掉引擎，以后也不再开（正在试速度的后台线程想再开也开不了）。"""
        self.closing = True
        self.stop()

    def stop(self, status: str = OFF) -> None:
        self._keep_chat_before_stop()
        with self._lock:
            proc, self.proc = self.proc, None
            self.status, self._keeper = status, None
        if isinstance(proc, strata.StrataProc):
            (self._state.get("strata") or {}).pop("up", None)
        if isinstance(proc, mag.MagProc):
            (self._state.get("magnitude") or {}).pop("up", None)
            if proc.poll() is None:
                proc.terminate()                         # 卸载模型、关掉转发和她开的服务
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

    # ---------- 自己试哪种设置最快 ----------
    def bench_shape(self) -> tuple[int, int]:
        """实战测速前面放多少个词、写多少个词：照他们真实聊天的（一句新读多少、最近一周最长发过多少的一半；一句写多少），
        夹在 BENCH_DEPTH 里，也不超过这次开的上下文。没聊过按 1.6 万 / 300。"""
        rn, wn = self.work()
        learned = int((self._state.get("work") or {}).get("n") or 0) >= 2
        deep = max(rn if learned else 16000, self.prompt_max() * 0.5)
        write = int(min(max(wn if learned else 300, 128), 400))
        ctx = int((self.placement or {}).get("ctx") or 0) or self.ctx_need()
        np_ = int(getattr(self, "_launched_np", 1) or 1)
        if np_ > 1 and not self.caps().get("kv_unified"):
            ctx //= np_                                # 几路分着用上下文：一路只有几分之一
        hi = min(BENCH_DEPTH[1], max(ctx - write - 1024, BENCH_DEPTH[0]))
        return int(min(max(deep, BENCH_DEPTH[0]), hi)), write

    def bench_real(self) -> dict:
        """实战测速：前面放和他们聊天一样长、内容不重复的资料（她自己的程序和说明，有代码有中文，像她平时带的工具说明 +
        记忆 + 对话），让她正常写一段读后总结。读的速度是读这么长的平均，写的速度是在这么长后面写的——和聊天时一样。
        只测一次（一次就要读上万个词）。{"read", "write", "turn", "depth", "real": BENCH_V}"""
        depth, write = self.bench_shape()
        cpt = float(self._state.get("bench_cpt") or BENCH_CHARS_PER_TOKEN)   # 上次引擎数出来的：几个字符一个词
        # 开头加一行这次独有的：Strata 不管 cache_prompt，同一段资料第二次会直接用缓存（读的速度就不真了）
        text = f"（第 {time.time_ns() % 10 ** 9} 份资料）\n" + bench_material(int(depth * cpt))
        body = {"model": ALIAS, "max_tokens": write, "temperature": 0.7, "seed": 7, "cache_prompt": False, "ignore_eos": True,
                "messages": [{"role": "user", "content": text + "\n\n上面是一些资料。请用中文写一段读后总结：它们大概在做什么，"
                                                                 "哪些地方值得注意，有什么可以改进的。"}],
                "chat_template_kwargs": {"enable_thinking": False}}
        if getattr(self, "_keeper", None) is not None:
            self._keeper.forget()
        self._phase(f"读 {depth // 1000} 千 token 的资料（和你们聊天一样长），再写 {write} token——一次要几分钟")
        t0 = time.time()
        with self._http(1800) as http:
            data = self._ask_live(http, body, f"按聊天的长度实测：先读约 {depth // 1000} 千 token 的资料，再写 {write} token",
                                  f"（前面是约 {depth // 1000} 千 token 的资料：她自己的程序和说明）\n上面是一些资料。请用中文写一段读后总结："
                                  "它们大概在做什么，哪些地方值得注意，有什么可以改进的。")
        t = data.get("timings") or self._engine_timings()
        n_out = (data.get("usage") or {}).get("completion_tokens") or write
        n_in = int(t.get("prompt_n") or (data.get("usage") or {}).get("prompt_tokens") or 0)
        if n_in > 1000:
            self._state["bench_cpt"] = round(min(max(len(text) / n_in, 1.2), 5.0), 2)
        n_in = n_in or depth
        pp = float(t.get("prompt_per_second") or 0) or n_in / max(time.time() - t0, 0.1)
        tg = float(t.get("predicted_per_second") or 0) or n_out / max(time.time() - t0, 0.1)
        one = {"read": round(pp, 1), "write": round(tg, 1), "depth": n_in, "real": BENCH_V}
        one["turn"] = self._turn_of(one)
        return one

    def _tune_now(self) -> dict:
        """云端看：现在这个模型找没找到试过的记录（12-07 页面“她试过的设置”空白）。"""
        if not self.model:
            return {}
        m, e = self.model.get("path", ""), self.engine_path()
        key = self.tune_key()
        rec = (self._state.get("tune") or {}).get(key) or {}
        res = rec.get("results") or []
        same = [k for k in (self._state.get("tune") or {}) if _same_path(k.split("|")[0], m)]
        return {"exact": key == f"{m}|{self.model.get('size', 0)}|{e}|{_mtime(e) if e else 0}", "found": bool(rec),
                "results": len(res), "ok": len([r for r in res if not r.get("failed")]),
                "real": len([r for r in res if r.get("real") == BENCH_V]), "done": bool(rec.get("done")),
                "same_model_keys": len(same)}

    def _engine_timings(self) -> dict:
        """回答里没带 timings 时（Strata 的不流式回答可能不带）：问它最近一句的（/v1/status 的 last_timings）。"""
        if not isinstance(self.proc, strata.StrataProc):
            return {}
        try:
            with self._http(5) as http:
                r = http.get(self.url[:-3] + "/v1/status")
            t = (r.json() or {}).get("last_timings") if r.status_code == 200 else None
            return t if isinstance(t, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def _strata_live(self) -> str:
        """Strata 的运行记录里没有 llama-server 那两行“读 / 写多快”：隔一会儿问它最近一句的，写成那两行的样子（_note_live 照样认）。"""
        if time.time() - self._strata_live_at < 10 or self.busy() or self.tuning:
            return ""
        self._strata_live_at = time.time()
        t = self._engine_timings()
        at = float(t.get("at") or 0)
        if not t or at <= self._strata_seen:
            return ""
        self._strata_seen = at
        return "\n" + strata.timings_lines(t)

    def bench(self) -> dict:
        """快测：读一段约 1500 字的提示、写 128 个字，各多快（llama-server 返回的 timings）。
        只拿来在同一个模型的十几种设置里先筛一遍（tune）；比模型、比引擎用 bench_real（短的会把 27B 测成 35，实际 12）。"""
        text = "\n".join(BENCH_TEXT.format(n=i) for i in range(1, 13))
        body = {"model": ALIAS, "messages": [{"role": "user", "content": text + "\n\n照这个口吻接着写一段。"}],
                "max_tokens": 128, "temperature": 0, "cache_prompt": False, "ignore_eos": True,
                "chat_template_kwargs": {"enable_thinking": False}}
        best: dict = {}
        if getattr(self, "_keeper", None) is not None:
            self._keeper.forget()               # 测速直接发给引擎：聊天存档不知道引擎里现在是什么了
        for i in range(2):                      # 第一次可能还在预热：取好的那次
            if i and not self.idle():
                break                           # 他回来了：测一次就够，别跟他抢显卡
            t0 = time.time()
            with self._http(600) as http:
                data = self._ask_live(http, body, f"快测{'（第二次，取快的）' if i else ''}：读约 1500 字、接着写 128 个 token",
                                      "照这个口吻接着写一段。（前面约 1500 字的示例文字）")
            t = data.get("timings") or {}
            n_out = (data.get("usage") or {}).get("completion_tokens") or 128
            pp = float(t.get("prompt_per_second") or 0) or 1500 / max(time.time() - t0, 0.1)
            tg = float(t.get("predicted_per_second") or 0) or n_out / max(time.time() - t0, 0.1)
            one = {"read": round(pp, 1), "write": round(tg, 1),
                   "turn": round(1500 / max(pp, 0.1) + 150 / max(tg, 0.1), 1)}   # 一句平常的话大概要几秒
            if not best or one["turn"] < best["turn"]:
                best = one
        return best

    def sparse_spill(self, path: str = "") -> bool:
        """这个模型（默认现在这个）是很稀疏、显存 + 内存放不下要从硬盘读专家的大 MoE（assess 的 sparse + disk）。"""
        path = path or str(self.model.get("path") or "")
        try:
            a = assess({"path": path, **read_gguf(Path(path))}, self.hw_now())
        except Exception:  # noqa: BLE001
            return False
        return bool(a.get("sparse") and a.get("disk"))

    def cpu_moe_plan(self) -> list[int]:
        """MoE 模型放不下显卡时，--n-cpu-moe 试哪几个数：注意力、共享层、上下文缓存先放显卡，剩下的显存能放几层的专家，
        其余几层的专家放内存（再多放几层到内存的也试一个，留余地）。不是 MoE、整个放得下、引擎不认这个参数 = []。
        12-07 他：Strata 开不了 12G32G，那就按发布者的办法（-ngl 99 --n-cpu-moe 41，12 GB 显卡）在 llama.cpp 上试。"""
        path = str(self.model.get("path") or "")
        if not path or not self.caps().get("n_cpu_moe"):
            return []
        info = read_gguf(Path(path))
        blocks, params, exp = int(info.get("blocks") or 0), int(info.get("params") or 0), int(info.get("expert_params") or 0)
        if int(info.get("experts") or 0) <= 1 or not blocks or not exp or not params:
            return []
        lookup = int(info.get("lookup_params") or 0)
        core_gb = max(float(info.get("size") or 0) - float(info.get("lookup_bytes") or 0), 0) / 1024 ** 3
        exp_gb = core_gb * exp / max(params - lookup, 1)
        dense_gb = core_gb - exp_gb
        vram = float(self.hw_now().get("vram_gb") or 0)
        room = vram - LEAN_MARGIN[0] / 1024 - 2.5 - dense_gb      # 给别的程序、上下文缓存和计算留 3.5 GB
        if exp_gb <= room:
            return []
        per = exp_gb / blocks
        n = min(blocks, blocks - max(int(room / per), 0))
        return sorted({n, min(blocks, n + max(2, blocks // 12))})

    def tune_candidates(self, base: Profile) -> list[Profile]:
        if mag.is_magnitude(self.engine_path()):
            # Magnitude：放显卡 / 内存 / 硬盘、算法它自己按这台电脑定；这边只比草稿层开 / 关（最后都按聊天的长度实测）
            out = [replace(base, mtp=False, parallel=1)]
            return ([replace(base, mtp=True, parallel=1)] if self.can_mtp() else []) + out
        if strata.is_strata(self.engine_path()):
            # Strata：它的引擎参数它自己调（--tune quick）；这边只比 MTP 开 / 关、缓存 8 位 / 4 位（省显存，多放专家）
            out = [replace(base, mtp=False, parallel=1, kv="q8_0")]
            if is_strata_file(self.model.get("path")):
                # Strata 格式的包：缓存它只用 16 位（它的 qwen4_family.KV_CHOICES，给别的它换回默认），8 位 / 4 位不用各试一轮
                return ([replace(base, mtp=True, parallel=1, kv="q8_0")] if self.can_mtp() else []) + out
            if self.can_mtp():
                out = [replace(base, mtp=True, parallel=1, kv="q8_0")] + out + [replace(base, mtp=True, parallel=1, kv="q4_0")]
            else:
                out.append(replace(base, mtp=False, parallel=1, kv="q4_0"))
            return list(dict.fromkeys(out))
        out = [replace(base, mtp=False, parallel=2)]
        if self.too_slow():
            out.append(replace(base, mtp=False, parallel=1))   # 太慢：少开一路，省下的显存多放几层进显卡
        if self.conf().mtp and self.can_mtp():
            out.append(replace(base, mtp=True, parallel=1))
        out += [replace(p, ubatch=2048) for p in list(out)]
        if self.underperforming() or self.too_slow():
            # 比这台电脑该有的慢很多 / 比他能等的慢：一样一样排除——哪种计算落到了 CPU 上、显存是不是被挤到了共享内存里
            one = replace(base, mtp=False, parallel=1)
            if not base.safe and base.kv == "q8_0":
                out.append(replace(one, kv="f16"))         # 压缩的缓存在有的显卡上没有快的算法
            if base.fa:
                out.append(replace(one, fa=False))         # flash attention 在有的显卡上落到 CPU
            if base.vision and self.extras.get("mmproj") and self.caps().get("mmproj_offload") and not base.mm_cpu:
                out.append(replace(one, mm_cpu=True))      # 看图文件让出显存，多放模型
            if base.lean < 3:
                out.append(replace(one, lean=base.lean + 1))   # Windows 上显存快满时驱动会悄悄挪到内存里，慢好几倍
        p = self.placement or self._rec().get("placement") or {}
        need = self.ctx_need()
        spills = float(p.get("cpu_gb") or 0) >= 0.5 and not base.minimal
        if spills and need < (base.ctx or FIT_CTX):
            # 模型放不下显卡：上下文按她实际会发的开（他等不了她读太长，发多了也没用），省下的显存多放几层模型
            out.append(replace(base, ctx=need))
        if spills and base.mmap and self.caps().get("no_mmap"):
            # 模型有一部分在内存里：默认是把整个文件映射进来（Windows 上加载完也不放掉，15 GB 的文件就占着 15 GB 的“内存”），
            # 内存紧时系统会把 CPU 要算的那部分挤掉、用到时再从硬盘读，一会儿快一会儿慢。真读进内存试试
            out.append(replace(base, mmap=False))
        threads = int(p.get("threads") or 0) or (os.cpu_count() or 0) // 2
        if spills and not base.threads and threads >= 6:
            # 放内存的那部分每写一个字 CPU 都要把它从内存里读一遍：快慢看内存带宽，不是线程越多越快。
            # 引擎默认按 CPU 核数开，Windows 上大小核的 CPU 会把慢的小核也算进去（一个慢的拖着所有的等），
            # 线程太多还和她开着的 UE、浏览器抢 CPU。少一半试试——实测哪个快用哪个
            out.append(replace(base, threads=max(4, threads // 2)))
        moe = [replace(base, mtp=False, parallel=1, cpu_moe=n, ctx=0) for n in self.cpu_moe_plan()] if not base.minimal else []
        if moe and self.spills():
            # 专家放内存的几种排在最前面：很稀疏的大 MoE（12G32G）开一次要几分钟，先试最可能快的
            out = moe + out if self.sparse_spill() else out + moe
        seen, uniq = set(), []
        for p in out:
            if p not in seen:
                seen.add(p)
                uniq.append(p)
        return uniq

    # ---------- 她和模型的一问一答，边出边给页面看 ----------
    def _ask_live(self, http: httpx.Client, body: dict, title: str, show: str = "") -> dict:
        """发给引擎，回答一个字一个字收（stream），收的同时记进 self.feed（页面“她正在做”下面滚动）。
        返回和不流式时一样的样子（choices[0].message、usage、timings）。Strata 照旧不流式（它流式时不一定带 timings）。"""
        feed = {"id": uuid.uuid4().hex, "title": title, "ask": show[-400:], "read": 0, "read_total": 0, "think": "", "out": "",
                "n_out": 0, "at": time.time(), "first_at": 0.0, "done": False, "error": ""}
        self.feed = feed
        url = self.url + "/chat/completions"
        try:
            if isinstance(self.proc, strata.StrataProc):
                r = http.post(url, json=body)
                r.raise_for_status()
                data = r.json()
            else:
                data = self._stream(http, url, {**body, "stream": True, "return_progress": True,
                                                "stream_options": {"include_usage": True}}, feed)
            msg = ((data.get("choices") or [{}])[0].get("message") or {})
            if not feed["out"] and not feed["think"]:
                feed["think"], feed["out"] = str(msg.get("reasoning_content") or ""), str(msg.get("content") or "")
            t = data.get("timings") or {}
            feed.update(n_out=int((data.get("usage") or {}).get("completion_tokens") or feed["n_out"] or 0),
                        read_total=int(t.get("prompt_n") or (data.get("usage") or {}).get("prompt_tokens") or feed["read_total"] or 0),
                        read_tps=float(t.get("prompt_per_second") or 0), write_tps=float(t.get("predicted_per_second") or 0))
            feed["read"] = feed["read_total"]
            return data
        except Exception as e:  # noqa: BLE001
            feed["error"] = str(e)[:160]
            raise
        finally:
            feed["done"], feed["end"] = True, time.time()
            self.feeds = (self.feeds + [feed])[-6:]

    @staticmethod
    def _stream(http: httpx.Client, url: str, body: dict, feed: dict) -> dict:
        """收 llama-server 的流式回答（OpenAI 的 SSE）：读提示时有 prompt_progress（读到第几个词），写的时候一段段 delta。
        引擎不流式（老版本 / 测试里的假引擎）就按整段的回答读。"""
        content, reasoning, last, usage = [], [], {}, {}
        with http.stream("POST", url, json=body) as r:
            r.raise_for_status()
            if "event-stream" not in r.headers.get("content-type", ""):
                r.read()
                return r.json()
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if raw == "[DONE]":
                    break
                try:
                    ch = json.loads(raw)
                except ValueError:
                    continue
                pg = ch.get("prompt_progress")
                if isinstance(pg, dict) and pg.get("total"):
                    feed["read_total"], feed["read"] = int(pg["total"]), int(pg.get("processed") or 0)
                d = ((ch.get("choices") or [{}])[0] or {}).get("delta") or {}
                piece_r, piece_c = d.get("reasoning_content") or "", d.get("content") or ""
                if piece_r or piece_c:
                    if not feed["first_at"]:
                        feed["first_at"] = time.time()
                        feed["read"] = feed["read_total"] or feed["read"]
                    reasoning.append(piece_r)
                    content.append(piece_c)
                    feed["n_out"] += 1
                    if piece_r:
                        feed["think"] = (feed["think"] + piece_r)[-4000:]
                    if piece_c:
                        feed["out"] = (feed["out"] + piece_c)[-6000:]
                if ch.get("timings"):
                    last = ch["timings"]
                if ch.get("usage"):
                    usage = ch["usage"]
        return {"choices": [{"message": {"role": "assistant", "content": "".join(content),
                                         "reasoning_content": "".join(reasoning)}}],
                "usage": usage, "timings": last}

    def live_info(self) -> dict:
        """页面“她正在做”一秒问一次：在做哪件事、这一问一答（问的、读到哪、想的、写的）、前面几段做完的；开引擎时是运行记录。"""
        now = time.time()

        def one(f: dict) -> dict:
            out = {k: f.get(k) for k in ("id", "title", "ask", "read", "read_total", "think", "out", "n_out", "done", "error")}
            if f.get("first_at") and f.get("n_out"):
                span = (f.get("end") or now) - f["first_at"]
                out["write_tps"] = round(f.get("write_tps") or (f["n_out"] / span if span > 0.5 else 0), 1)
            out["read_tps"] = round(f.get("read_tps") or 0, 1)
            out["secs"] = round((f.get("end") or now) - f["at"])
            return out
        cur = self.feed
        recent = [one(f) for f in self.feeds[-5:] if (f is not cur or f.get("done")) and now - float(f.get("end") or 0) < 3600]
        info = {"doing": self.doing_info(), "feed": one(cur) if cur and not cur.get("done") else None, "recent": recent}
        if self.status == STARTING or (self.doing and not info["feed"] and self.proc is not None
                                       and now - float(self.started_at or 0) < 300):
            info["log"] = "\n".join(line[-200:] for line in self.log_tail(14).splitlines())
        return info

    # ---------- 她正在做的（页面“她正在做”） ----------
    def _begin(self, what: str, n: int = 0, eta_s: float | None = None) -> bool:
        """开始一件事。已经在做别的（比如试模型里面要考题）：只换“这一步在干嘛”，返回 False（结束时不清掉外面那件）。"""
        now = time.time()
        if self.doing:
            self._phase(what)
            return False
        self.doing = {"what": what, "n": int(n or 0), "i": 0, "step": "", "phase": "", "at": now, "step_at": now,
                      "phase_at": now, "eta_s": eta_s}
        return True

    def _step(self, i: int, step: str, n: int | None = None) -> None:
        d = self.doing
        if not d:
            return
        d.update(i=int(i), step=step, step_at=time.time(), phase="", phase_at=time.time())
        if n is not None:
            d["n"] = int(n)

    def _phase(self, phase: str) -> None:
        d = self.doing
        if d is not None and d.get("phase") != phase:
            d.update(phase=phase, phase_at=time.time())

    def _end(self, began: bool, result: str = "") -> None:
        if not began or not self.doing:
            return
        d, self.doing = self.doing, None
        self.done_last = {"what": d["what"], "secs": round(time.time() - d["at"]), "result": result, "at": time.time()}

    def doing_info(self) -> dict | None:
        """页面用：做哪件事、第几步、这一步在干嘛、各用了多久、估计还要多久（按前面几步的平均算；第一步按事先估的）。"""
        d = self.doing
        now = time.time()
        if not d:
            if self.status == STARTING and self.started_at:
                el = round(now - self.started_at)
                return {"what": "开模型", "i": 0, "n": 0, "step": short_model_name(str(self.model.get("name") or "")),
                        "phase": self._start_phase(), "secs": el, "step_secs": el, "phase_secs": el, "eta_s": None}
            return None
        i, n = int(d.get("i") or 0), int(d.get("n") or 0)
        eta = d.get("eta_s")
        if n and i > 1:
            per = (d["step_at"] - d["at"]) / (i - 1)
            eta = per * (n - i + 1) - (now - d["step_at"]) if per > 0 else eta
        elif eta is not None:
            eta = float(eta) - (now - d["at"])
        phase = d.get("phase") or ""
        if self.status == STARTING and (not phase or phase.startswith("换设置")):
            phase = self._start_phase()
        return {"what": d["what"], "i": i, "n": n, "step": d.get("step") or "", "phase": phase,
                "secs": round(now - d["at"]), "step_secs": round(now - d["step_at"]),
                "phase_secs": round(now - (d.get("phase_at") or d["step_at"])),
                "eta_s": round(max(eta, 0)) if eta is not None else None}

    def _start_phase(self) -> str:
        """开引擎时在干嘛：从运行记录看到哪一步了（读模型文件 → 放进显卡 → 准备上下文 → 自检）。"""
        try:
            low = (self.log_tail(15) if self.proc is not None else "").lower()
        except Exception:  # noqa: BLE001
            low = ""
        gb = float(self.model.get("gb") or 0)
        size = f"（{gb:g} GB）" if gb else ""
        if "server is listening" in low or "all slots are idle" in low:
            return "开好了，正在自检（答几道小题看回答对不对）"
        if "kv" in low and ("buffer size" in low or "self size" in low):
            return "模型放好了，正在准备上下文缓存"
        if "load_tensors" in low or "offload" in low:
            return f"正在把模型{size}读进显卡和内存"
        return f"正在启动引擎、读模型文件{size}"

    def tune(self) -> dict:
        """把几种设置各跑一遍、测速度，留下最快的（他回来了就停，用目前最好的）。"""
        key = self.tune_key()
        rec = self._state.setdefault("tune", {}).setdefault(key, {})
        stale = self._round_stale(rec)
        if stale:
            self._new_round(rec, stale)
        rec.setdefault("vram_free", (self.vram or {}).get("free"))
        since = float(rec.get("round") or 0)
        base = self.profile or self.initial_profile()
        results = rec.setdefault("results", [])
        self.tuning = True
        cands = self.tune_candidates(base)
        self._tuning_for = (str(self.model.get("path") or ""), str(self.engine_path() or ""))
        todo = [p for p in cands if not any(r.get("profile") == asdict(p) and float(r.get("at") or 0) >= since for r in results)]
        began = self._begin("试现在这个模型的几种设置", n=len(todo) + 2, eta_s=len(todo) * 90 + 2 * 240)
        step = 0
        try:
            for prof in cands:
                if any(r.get("profile") == asdict(prof) and float(r.get("at") or 0) >= since for r in results):
                    continue
                if not self.idle() or not self.conf().enabled:
                    self.note = "他回来了，先不试了"
                    break
                self.note = f"正在试“{prof.name()}”有多快"
                step += 1
                self._step(step, f"快测“{prof.name()}”")
                if self.profile != prof or self.status != READY:
                    self._phase("换设置要重开引擎")
                    self.stop()
                    self.start(wait=True, prof=prof)
                self._phase("快测：读一段约 1500 字、写 128 个字")
                if not self._still_tuning():
                    break
                if self.status != READY or self.profile != prof:
                    results.append({"profile": asdict(prof), "failed": True, "at": time.time()})
                    self.away(f"试了设置“{prof.name()}”：开不起来")
                    continue
                try:
                    one = self.bench()
                    results.append({"profile": asdict(prof), **one, "at": time.time()})
                    self.away(f"试了设置“{prof.name()}”：每秒写 {tok_s(one['write'])} tok，一句约 {one['turn']:.0f} 秒")
                except Exception as e:  # noqa: BLE001
                    results.append({"profile": asdict(prof), "failed": True, "error": str(e)[:200], "at": time.time()})
                self._save_state()
            if not self._still_tuning():
                return rec                         # 换成别的模型了：不拿这一轮的设置去开它
            real_done = self._tune_real(results, since, step)
            if not self._still_tuning():
                return rec
            # 先按实战测速挑（短的快测会把 MTP、压缩缓存这类在长对话里不灵的设置测得特别快）；没测到才按快测
            ok = [r for r in results if r.get("real") == BENCH_V and r.get("turn") and float(r.get("at") or 0) >= since]
            ok = ok or [r for r in results if not r.get("failed") and r.get("turn") and float(r.get("at") or 0) >= since]
            ok = ok or [r for r in results if not r.get("failed") and r.get("turn")]
            if ok:
                rec["best"] = min(ok, key=self._turn_of)["profile"]
            tried = {json.dumps(r.get("profile"), sort_keys=True) for r in results if float(r.get("at") or 0) >= since}
            if real_done and all(json.dumps(asdict(p), sort_keys=True) in tried for p in self.tune_candidates(base)):
                rec["done"] = time.time()          # 都试过了（没试完的下次他不在时接着试）
            self._save_state()
            want = as_profile(rec["best"]) if rec.get("best") else base
            back = not self.idle()                 # 他回来了：开着能用就先别换（换要重开，他得等）
            if self.conf().enabled and (self.status != READY or (self.profile != want and not back)):
                self.stop()
                self._phase("换回最快的设置")
                self.start(wait=True, prof=want)
            self.note = ""
            best = min(ok, key=self._turn_of) if ok else None
            self._end(began, f"最快的是“{as_profile(best['profile']).name()}”，按你们聊天一句约 {self._turn_of(best):.0f} 秒"
                      if best else "")
            return rec
        finally:
            self.tuning = False
            self._tuning_for = None
            self._end(began)

    def _still_tuning(self) -> bool:
        """试设置的中途模型 / 引擎还是开始时那个：重开时起不来，_model_failed 会换成别的模型（或换回别的引擎）开着，
        这时再测，测的是另一个模型，成绩却记在原来这个名下。12-07：Flash-Next 在 b13030 上开不起来，记下的“最快每秒 25.2、
        一句 12 秒”其实是换上来的 Qwen4-35B 的成绩。"""
        want = getattr(self, "_tuning_for", None)
        if not want:
            return True
        ok = _same_path(str(self.model.get("path") or ""), want[0]) and _same_path(str(self.engine_path() or ""), want[1])
        if not ok:
            self.note = "试设置的中途换了模型 / 引擎（原来那个开不起来），这一轮不算"
        return ok

    def _tune_real(self, results: list, since: float, step: int = 0) -> bool:
        """快测筛完以后：开 MTP 的和不开的各拿快测最快的那种，按实战测速（bench_real）再测一次——
        MTP 在短短一段重复的话上猜得准，聊天时没那么准；压缩缓存在前面很长时才看得出慢。返回都测完了没有。"""
        quick = [r for r in results if not r.get("failed") and r.get("turn") and not r.get("real")
                 and float(r.get("at") or 0) >= since]
        done = {json.dumps(r.get("profile"), sort_keys=True) for r in results
                if (r.get("real") == BENCH_V or r.get("real_failed")) and float(r.get("at") or 0) >= since}
        picks: dict[bool, dict] = {}
        for r in sorted(quick, key=self._turn_of):
            picks.setdefault(bool((r.get("profile") or {}).get("mtp")), r["profile"])
        for prof_d in picks.values():
            if json.dumps(prof_d, sort_keys=True) in done:
                continue
            if not self.idle() or not self.conf().enabled:
                self.note = "他回来了，先不试了"
                return False
            prof = as_profile(prof_d)
            self.note = f"按聊天的长度实测“{prof.name()}”（要读上万个词，几分钟）"
            step += 1
            self._step(step, f"按聊天的长度实测“{prof.name()}”", n=max(step, int((self.doing or {}).get("n") or 0)))
            if self.profile != prof or self.status != READY:
                self._phase("换设置要重开引擎")
                self.stop()
                self.start(wait=True, prof=prof)
            if not self._still_tuning():
                return False
            if self.status != READY or self.profile != prof:
                results.append({"profile": prof_d, "failed": True, "real_failed": True, "at": time.time()})
                continue
            try:
                one = self.bench_real()
                results.append({"profile": prof_d, **one, "at": time.time()})
                self.away(f"按聊天的长度（前面 {one['depth'] // 1000} 千词）实测“{prof.name()}”：每秒写 {tok_s(one['write'])} tok、"
                          f"读 {one['read']:.0f} tok，一句约 {one['turn']:.0f} 秒")
            except Exception as e:  # noqa: BLE001
                results.append({"profile": prof_d, "failed": True, "real_failed": True, "error": str(e)[:200], "at": time.time()})
            self._save_state()
        return True

    # ---------- 每个模型试哪个引擎最快（12-06：同一个模型换个引擎版本快慢差一半；AMD 的 Vulkan 和 ROCm 谁快看模型）----------
    def engine_trial_target(self) -> Path | None:
        """现在这个模型还有哪个引擎没试过（每个引擎都按设置试一轮、按聊天的长度实测，才知道它在这台电脑上最快能多快）。"""
        if self.conf().engine or not self.model.get("path"):
            return None
        path, cur = str(self.model["path"]), self.engine_path()
        trials = self._state.get("engine_trials") or {}
        screens = self._state.get("engine_screen") or {}

        def quick(e: Path) -> float:                   # 快筛过的按快筛的快慢排（快的先细测）；没筛过的按原来的顺序
            r = screens.get(f"{path}|{e}") or {}
            return float(r["turn"]) if self._screened(r, e) and r.get("turn") else 1e9
        for e in sorted(self.engine_candidates(path), key=quick):
            if cur is not None and str(e) == str(cur):
                continue
            t = trials.get(f"{path}|{e}") or {}
            if t.get("v") == BENCH_V and t.get("mtime") == _mtime(e) and (t.get("done") or int(t.get("n") or 0) >= 3):
                continue
            return e
        return None

    def engine_trial(self, eng: Path) -> bool:
        """他不在：现在这个模型换成引擎 eng 开起来，各种设置试一轮（tune，最后按聊天的长度实测），
        比现在用的引擎上最好的成绩快一成以上就以后都用它（engine_for），不然换回来。返回换没换。"""
        path, cur = str(self.model["path"]), self.engine_path()
        name = self.model.get("name") or Path(path).name
        trials = self._state.setdefault("engine_trials", {})
        key = f"{path}|{eng}"
        old = trials.get(key) or {}
        n = int(old.get("n") or 0) if old.get("v") == BENCH_V and old.get("mtime") == _mtime(eng) else 0
        t = trials[key] = {"v": BENCH_V, "mtime": _mtime(eng), "at": time.time(), "n": n + 1}
        mine = self.measured(path, raw=True, engine=cur)
        if cur is not None:                           # 现在这个引擎上的设置已经试完了（engine_trial 排在 tune 后面）：也算试过
            trials[f"{path}|{cur}"] = {"v": BENCH_V, "mtime": _mtime(cur), "at": time.time(), "done": True,
                                       **({"write": mine.get("write"), "turn": mine.get("turn")} if mine else {})}
        switched = False
        self.tuning = True
        began = self._begin(f"细测引擎 {engine_label(eng)}", eta_s=900)
        try:
            if not self.idle():
                return False
            self.note = f"试试 {name} 用引擎 {engine_label(eng)} 会不会更快（要试好几种设置，十几二十分钟）"
            self._state["engine_try"] = {"path": path, "engine": str(eng)}
            self._save_state()
            self.stop()
            self.start(wait=True)
            if self.status != READY or str(self.model.get("path")) != path:
                why = ""
                if strata.is_strata(eng):
                    why = str(((self._state.get("strata") or {}).get("last") or {}).get("why") or self.error or "")[:200]
                elif mag.is_magnitude(eng):
                    why = str(((self._state.get("magnitude") or {}).get("last") or {}).get("why") or self.error or "")[:200]
                t.update(done=True, failed=True, **({"why": why} if why else {}))
                self.away(f"试了用引擎 {engine_label(eng)} 跑 {name}：开不起来" + (f"（{why[:120]}）" if why else "")
                          + f"，还用 {engine_label(cur)}")
                return False
            self.tune()
            if str(self.model.get("path")) != path or not _same_path(str(self.engine_path() or ""), str(eng)):
                t.update(done=True, failed=True, why="试设置时重开没起来，换成了别的模型 / 引擎")
                self.away(f"试了用引擎 {engine_label(eng)} 跑 {name}：换设置重开时没起来，还用 {engine_label(cur)}")
                return False
            rec = (self._state.get("tune") or {}).get(self.tune_key()) or {}
            theirs = self.measured(path, raw=True, engine=eng)
            if not rec.get("done"):
                return False                          # 他回来了：下次他不在接着试（试过的设置都记着）
            t["done"] = True
            if theirs:
                t.update(write=theirs.get("write"), turn=theirs.get("turn"))
            was = (f"每秒写 {tok_s(float(mine['write']))} tok、一句约 {float(mine['turn']):.0f} 秒"
                   if mine and mine.get("write") and mine.get("turn") else "没测过")
            if theirs and theirs.get("turn") and (not mine or not mine.get("turn")
                                                  or float(theirs["turn"]) < float(mine["turn"]) * 0.9):
                self._state.setdefault("engine_for", {})[path] = {"engine": str(eng), "at": time.time(),
                                                                  "write": theirs.get("write"), "turn": theirs.get("turn")}
                if engine_kind(eng) != engine_kind(cur) and engine_kind(eng) not in ("borrowed", "strata", "magnitude"):
                    self._state["engine_kind"] = engine_kind(eng)   # 别的模型没试过时也先用这一种
                switched = True
                self.away(f"{name} 以后用引擎 {engine_label(eng)}：按聊天的长度实测每秒写 {tok_s(float(theirs['write']))} tok、"
                          f"一句约 {float(theirs['turn']):.0f} 秒（{engine_label(cur)} 上 {was}）")
            else:
                self.away(f"试了用引擎 {engine_label(eng)} 跑 {name}：" + (
                    f"每秒写 {tok_s(float(theirs['write']))} tok、一句约 {float(theirs['turn']):.0f} 秒，"
                    f"不比 {engine_label(cur)} 快（{was}），还用原来的" if theirs and theirs.get("write") else "没测出速度，还用原来的"))
            return switched
        finally:
            self._end(began)
            self._state.pop("engine_try", None)
            self._save_state()
            if not switched and str(self.model.get("path")) == path and self.idle():
                self.stop()
                self.start(wait=True)                 # 换回原来的引擎（他回来了的话等他再离开时换：tick 里会看出引擎不对）
            self.tuning = False
            self.note = ""

    # ---------- Strata：另一种引擎（strata_engine.py）。装好以后它认的模型都拿它实测一轮，和 llama.cpp 比 ----------
    def strata_can(self, path: str, arch: str = "") -> bool:
        """Strata 能不能开这个模型：认这种架构，专家的量化类型也没有它说过不认的。12-07：Strata 开 12G32G 报
        “layer 0's experts are IQ1_S/IQ4_NL”——记下这几种（strata.bad_quants），同样量化的模型不再白试一轮。"""
        if not strata.supports(arch or self._arch_of(path)):
            return False
        bad = set((self._state.get("strata") or {}).get("bad_quants") or [])
        if not bad:
            return True
        try:
            mine = set(read_gguf(Path(path)).get("expert_quants") or [])
        except Exception:  # noqa: BLE001
            return True
        return not (mine & bad)

    def _strata_learn(self, why: str) -> None:
        """Strata 说专家的量化它不认：记下是哪几种。"""
        m = re.search(r"experts? (?:are|is|use[sd]?)\s+([A-Za-z0-9_/, ]+?)(?:\s*[(（.;:]|\s+(?:which|but|and|not)\b|$)", why or "", re.I)
        if not m:
            return
        got = {q.strip().upper() for q in re.split(r"[/,\s]+", m.group(1)) if re.fullmatch(r"(?:I?Q\d\w*|TQ\d_\d|MXFP4|BF16|F16|F32)", q.strip(), re.I)}
        if got:
            st = self._state.setdefault("strata", {})
            st["bad_quants"] = sorted(set(st.get("bad_quants") or []) | got)

    def strata_due(self) -> bool:
        """该不该装 / 更新 Strata：这台电脑的系统和显卡它有引擎、电脑上有它认的模型（Qwen4、Flash-Next、Qwen3.6-35B-A3B……），
        一周没查过。低风险的开源工具（MIT、5 万多星、发布有校验和和签名）：她自己装，装完告诉他（12-06 他定的规则）。"""
        if self.conf().engine or self.job.get("running") or not strata.platform_key():
            return False
        if not strata.gpu_ok(str(self.hardware().get("gpu") or "")):
            return False
        if not any(strata.supports(self._arch_of(str(f.get("path") or ""))) for f in self.found):
            return False
        return time.time() - float((self._state.get("strata") or {}).get("checked") or 0) > ENGINE_CHECK

    def _fetch_text(self, url: str) -> str:
        r = self.net.get(url, transport=self.transport, timeout=httpx.Timeout(20, connect=8))
        if r.status_code != 200:
            raise RuntimeError(f"{netmod.host_of(url)} 返回 {r.status_code}")
        return r.text

    def install_strata(self, job: dict) -> None:
        st = self._state.setdefault("strata", {})
        st["checked"] = time.time()
        self._save_state()
        before = self.strata_cli()

        def dl(sources, target, size, sha):
            return netmod.download(sources, target, size=size, sha256=sha, transport=self.transport, name=Path(target).name,
                                   progress=lambda t: job.__setitem__("progress", t.replace("正在下载", "正在下载 Strata")))
        try:
            cli = strata.install(self.root, self.net, self._fetch_text, dl, self.strata_run,
                                 say=lambda t: job.__setitem__("progress", t))
        except Exception as e:  # noqa: BLE001
            st["error"] = str(e)[:300]
            self._save_state()
            raise
        st.update(version=strata.version_of(cli), error="")
        self._save_state()
        job["done"] = str(cli)
        job["progress"] = f"Strata 装好了：{strata.version_of(cli)}"
        if before is None:
            self.away(f"自己装了 Strata {strata.version_of(cli)}（开源的本机引擎，MIT 许可，GitHub 上 5 万多星；发布包核对了"
                      "校验和和签名）。他不在时用它把 Qwen4、Flash-Next 这类大的 MoE 模型各实测一轮，和 llama.cpp 比哪个快")
        elif str(cli) != str(before):
            self.away(f"Strata 有新版，更新到了 {strata.version_of(cli)}：它认的模型会再实测一轮")

    # ---------- Strata 格式的模型包：她自己下（12-07 他同意试 SC117 的 Qwen4 去审查版） ----------
    PACK_RETRY = 86400          # 没下成（断网、地址都不通）隔多久再接着下（下了的部分留着，接着下）
    PACK_DISK_RETRY = 7 * 86400  # 硬盘不够：隔这么久再看一次（他可能清出了地方）

    def _pack_dir(self, pack: dict) -> Path:
        return self.root / "models" / pack["dir"]

    def pack_have(self, pack: dict) -> bool:
        """这套包已经在电脑上了（她下的那个文件夹里，或者他自己放在别处、找模型时找到了）。"""
        main = self._pack_dir(pack) / pack["file"]
        if main.is_file() and _size(main) == KNOWN_FILES[pack["file"]][0]:
            return True
        return any(Path(str(f.get("path") or "")).name.lower() == pack["file"].lower() for f in self.found)

    def strata_pack_target(self) -> dict | None:
        """该下的 Strata 包：Strata 装好了（它认这台电脑的显卡）、显存 + 内存够、还没有、上次没下成的隔一天再接着下。
        他指定了模型 / 引擎就不动。下多大事先算好（硬盘不够就记下、告诉他一次，一周后再看）。"""
        c = self.conf()
        if c.engine or c.gguf or self.job.get("running") or self.strata_cli() is None:
            return None
        hw = self.hardware()
        vram, ram = float(hw.get("vram_gb") or 0), float(hw.get("ram_gb") or 0)
        packs = (self._state.get("strata") or {}).get("packs") or {}
        for pack in STRATA_PACKS:
            if vram < pack["vram_min"] or vram + ram < pack["need_gb"] or self.pack_have(pack):
                continue
            rec = packs.get(pack["id"]) or {}
            wait = self.PACK_DISK_RETRY if rec.get("disk") else self.PACK_RETRY
            if rec.get("at") and time.time() - float(rec["at"]) < wait:
                continue
            return pack
        return None

    def pack_left(self, pack: dict) -> int:
        """这套包还要下多少字节（下了一半的 .part 算下好的那部分）。"""
        d = self._pack_dir(pack)
        left = 0
        for name in pack["extras"] + [pack["file"]]:
            size = KNOWN_FILES[name][0]
            f = d / name
            if f.is_file() and _size(f) == size:
                continue
            part = f.with_name(f.name + ".part")
            left += max(size - (_size(part) if part.is_file() else 0), 0)
        return left

    def download_pack(self, job: dict, pack: dict) -> None:
        """下一套 Strata 包到 models/<dir>/（按仓库里的样子放：PLE 表、草稿层在旁边，词表在 tokenizer/ 里），每个文件按大小和
        sha256 核对；主文件最后下。下完重新找一遍模型，之后照常：Strata 开起来实测速度、考 18 道题，比现在的强才换。"""
        import shutil
        st = self._state.setdefault("strata", {})
        rec = st.setdefault("packs", {}).setdefault(pack["id"], {})
        rec.update(at=time.time(), error="", disk=False)
        self._save_state()
        d = self._pack_dir(pack)
        d.mkdir(parents=True, exist_ok=True)
        left = self.pack_left(pack)
        free = shutil.disk_usage(d).free
        if free < left + (10 << 30):
            rec.update(disk=True, error=f"硬盘空间不够：要 {left / 1024 ** 3:.0f} GB（再留 10 GB），只剩 {free / 1024 ** 3:.0f} GB")
            self._save_state()
            if not rec.get("told_disk"):
                rec["told_disk"] = True
                self._save_state()
                self.away(f"想下 {pack['label']} 用 Strata 试试，可放模型的盘（{d.anchor or d}）只剩 {free / 1024 ** 3:.0f} GB，"
                          f"要 {left / 1024 ** 3:.0f} GB：先没下。设置里可以把工作区换到大一点的盘")
            raise RuntimeError(rec["error"])
        used = ""
        try:
            for name in pack["extras"] + [pack["file"]]:
                size, sha = KNOWN_FILES[name]
                got = netmod.download(model_sources(pack["repo"], name, self.net), d / name, size=size, sha256=sha,
                                      transport=self.transport, name=Path(name).name,
                                      progress=lambda t: job.__setitem__("progress", f"{pack['label']}：{t}"))
                if name == pack["file"]:
                    used = got
        except Exception as e:  # noqa: BLE001
            rec["error"] = str(e)[:300]
            self._save_state()
            raise
        rec.update(done=time.time(), error="")
        self._save_state()
        job["done"] = str(d / pack["file"])
        job["progress"] = f"下好了：{pack['label']}" + (f"（从{used}）" if used and used != "已经有了" else "")
        dirs = [x for x in (self._state.get("model_dirs") or []) if x != str(d)]
        self._state["model_dirs"] = [str(d)] + dirs[:19]                 # 下好的文件夹先找（找模型限时，别漏了它）
        self._save_state()
        try:
            self._scan_now()
        except Exception:  # noqa: BLE001 — 下次找模型时也会找到
            pass
        self.away(f"下好了 {pack['label']}。他不在时用 Strata 开起来实测速度、考一下那 18 道题，比现在用的强才换；"
                  "开不起来会记下原因，照旧用现在的")

    def _alt_of(self, which: str):
        """另外两种引擎的几样东西：(程序, 认不认这个模型, 模块, 名字)。"""
        if which == "magnitude":
            return self.mag_cli(), self.mag_can, mag, "Magnitude"
        return self.strata_cli(), self.strata_can, strata, "Strata"

    def mag_can(self, path: str, arch: str = "") -> bool:
        """Magnitude 能不能开这个模型：普通的 GGUF（不是 .strata 包）、架构它认、这台电脑的系统和显卡它有引擎。"""
        if not path or is_strata_file(path) or not mag.platform_key():
            return False
        if not mag.gpu_ok(str(self.hardware().get("gpu") or "")):
            return False
        return mag.supports(arch or self._arch_of(path))

    def mag_due(self) -> bool:
        """该不该装 / 更新 Magnitude：这台电脑它有引擎、电脑上有它认的模型（Flash-Next、Qwen4……），一周没查过
        （Windows + AMD 还在等修好的版本时一天查一次）。开源（Apache-2.0，1 万多星），发布包有校验和、Windows 上有签名：
        低风险，她自己装、装完告诉他（12-06 他定的规则；12-07 他同意试）。"""
        if self.conf().engine or self.job.get("running") or not mag.platform_key():
            return False
        if not mag.gpu_ok(str(self.hardware().get("gpu") or "")):
            return False
        if not any(self.mag_can(str(f.get("path") or "")) for f in self.found):
            return False
        st = self._state.get("magnitude") or {}
        wait = 86400 if st.get("waiting") else ENGINE_CHECK
        return time.time() - float(st.get("checked") or 0) > wait

    def install_magnitude(self, job: dict) -> None:
        st = self._state.setdefault("magnitude", {})
        st["checked"] = time.time()
        self._save_state()
        before = mag.find_cli()

        def dl(sources, target, size, sha):
            return netmod.download(sources, target, size=size, sha256=sha, transport=self.transport, name=Path(target).name,
                                   progress=lambda t: job.__setitem__("progress", t.replace("正在下载", "正在下载 Magnitude")))
        try:
            releases = self._github_json(mag.RELEASES)
            cli = mag.install(releases, dl, self.mag_run, str(self.hardware().get("gpu") or ""),
                              say=lambda t: job.__setitem__("progress", t),
                              sources=lambda url: netmod.github_sources(url, self.net))
        except mag.NotYet as e:
            first = not st.get("waiting")
            st.update(waiting=str(e)[:300], error="")
            self._save_state()
            job["done"] = ""
            job["progress"] = str(e)
            if first:
                self.away(f"想装 Magnitude 试 Flash-Next：{e}。每天看一次，出了就自己装上试")
            return
        except Exception as e:  # noqa: BLE001
            st["error"] = str(e)[:300]
            self._save_state()
            raise
        ver = mag.version_of(cli)
        st.update(version=ver or "桌面版", error="", waiting="", desktop=mag.desktop_cli() is not None)
        self._save_state()
        job["done"] = str(cli)
        job["progress"] = f"Magnitude 装好了：{ver or '用他装的桌面版'}"
        if before is None and ver:
            self.away(f"自己装了 Magnitude {ver}（开源的本机引擎，Apache-2.0，GitHub 上 1 万多星；发布包核对了校验和"
                      + ("和签名" if sys.platform.startswith("win") else "") + "，装在它自己的文件夹，没改系统设置、没开自动更新）。"
                      "它能把放不下的大 MoE（Flash-Next）的专家放在硬盘上读。他不在时先停掉 llama.cpp / Strata，用它实测一轮，"
                      "按聊天的长度比速度、考 18 道题，比现在的强才换；开不起来照旧用现在的")
        elif before is not None and str(cli) != str(before):
            self.away(f"Magnitude 有新版，更新到了 {ver}：它认的模型会再实测一轮")

    def strata_first(self, which: str = "strata") -> tuple[bool, Path | None]:
        """现在这个模型该不该先用 Strata 试（12-07 他：“Flash-Next 引擎试的都是 llama，没有试过 strata”）。
        以前 Strata 排在所有 llama.cpp 版本后面（每个版本快筛 + 细测，还不断有新版本），模型太慢时又先换了别的模型，
        Strata 一次都轮不到。Strata 正是为这种显存 + 内存放不下、要从硬盘读专家的大 MoE（Flash-Next）做的：
        它认这种模型、还没用它实测过、而且模型放不下（或在 llama.cpp 上实测不到能用的速度）就先试它。
        返回 (该先试, Strata 的程序)：该先试但还没装时程序是 None（先装）。"""
        cli, can, mod, _n = self._alt_of(which)
        c = self.conf()
        path = str(self.model.get("path") or "")
        if c.engine or not path or not can(path):
            return False, None
        if not mod.platform_key() or not mod.gpu_ok(str(self.hardware().get("gpu") or "")):
            return False, None
        hw = self.hardware()
        room = float(hw.get("vram_gb") or 0) + float(hw.get("ram_gb") or 0) - 6
        big = room > 0 and float(self.model.get("gb") or 0) > room
        llama = self.engine_path(path)
        got = self.measured(path, raw=True, engine=llama) if llama is not None and not is_alt(llama) else None
        if got is None and llama is not None and is_alt(llama) and not _same_path(str(llama), str(cli or "")):
            got = self.measured(path, raw=True, engine=llama)   # 现在用的是另一种（Strata）：它实测能用就不急着试这个
        slow = self.too_slow() or bool(got and float(got.get("write") or 0) < USABLE)
        if not (big or slow) or (got and float(got.get("write") or 0) >= USABLE and not self.too_slow()):
            return False, None
        if cli is None:
            return True, None
        if engine_kind(llama) == engine_kind(cli):
            return False, cli                            # 已经在用它了
        t = (self._state.get("engine_trials") or {}).get(f"{path}|{cli}") or {}
        if t.get("v") == BENCH_V and t.get("mtime") == _mtime(cli) and (t.get("done") or int(t.get("n") or 0) >= 3):
            return False, cli
        return True, cli

    def strata_trial_target(self, stronger: bool = False, which: str = "strata") -> dict | None:
        """还没用 Strata（which：或 Magnitude）实测过的、它认的模型（现在用的这个走 engine_trial_target）。比现在这个弱太多的不试；
        在 llama.cpp 上放不下 / 写不到每秒 USABLE tok 的先试（Strata 就是为这种做的），同样的里面能力强的先试。
        stronger：只要比现在这个强、而且放不下或太慢的（_idle_work 把它排在别的事前面）。"""
        cli, can, _m, _n = self._alt_of(which)
        c = self.conf()
        if cli is None or c.engine or c.gguf or not self.found or not self.model.get("path"):
            return None
        here = str(Path(self.model["path"])).lower()
        trials = self._state.get("engine_trials") or {}
        rows = rank_models(self.found, self.hw_now(), c.exclude, self.why_bad, self.measured, **self.rule())
        mine = next((r for r in rows if str(Path(r["path"])).lower() == here), None)
        floor = float((mine or {}).get("ability") or 0) * ENOUGH
        hw = self.hardware()
        room = float(hw.get("vram_gb") or 0) + float(hw.get("ram_gb") or 0) - 6
        out = []
        for r in rows:
            p = str(r["path"])
            if r.get("verdict") in ("excluded", "bad") or r.get("not_chat") or str(Path(p)).lower() == here:
                continue
            if not can(p, str(r.get("arch") or "")) or float(r.get("ability") or 0) < floor:
                continue
            if which == "magnitude" and r.get("verdict") == "broken":
                continue                                 # llama.cpp 开过没起来的坏文件
            if is_strata_file(p) and r.get("verdict") == "broken":
                continue                                 # Strata 的包缺旁边的文件 / Strata 开过没起来（换了版本才再试）
            t = trials.get(f"{p}|{cli}") or {}
            if t.get("v") == BENCH_V and t.get("mtime") == _mtime(cli) and (t.get("done") or int(t.get("n") or 0) >= 3):
                continue
            out.append(r)
        # 在 llama.cpp 上放不下或写不到每秒 USABLE tok 的先试（Strata 就是为它们做的，12-07 Flash-Next 排在 Qwen3.6 后面一直没轮到），
        # 同样的里面能力强的先试；都能用的放后面（快一点而已）
        def needs(r: dict) -> bool:
            return (room > 0 and float(r.get("gb") or 0) > room) or float(r.get("speed") or 0) < USABLE

        if stronger:
            have = float((mine or {}).get("ability") or 0)
            out = [r for r in out if needs(r) and float(r.get("ability") or 0) > have]
        out.sort(key=lambda r: (not needs(r), -float(r.get("ability") or 0)))
        return out[0] if out else None

    def mag_first(self) -> tuple[bool, Path | None]:
        return self.strata_first("magnitude")

    def mag_trial_target(self, stronger: bool = False) -> dict | None:
        return self.strata_trial_target(stronger, "magnitude")

    def mag_trial(self, cand: dict) -> bool:
        return self.strata_trial(cand, "magnitude")

    def strata_trial(self, cand: dict, which: str = "strata") -> bool:
        """他不在：别的模型（cand）用 Strata 开起来，设置试一轮（tune：它自己调参数 + MTP 开 / 关 + 缓存 8 / 4 位，最后按聊天的
        长度实测），比这个模型在 llama.cpp 上最好的快一成以上（或者 llama.cpp 根本跑不动）就以后用 Strata 开它（engine_for）。
        然后换回现在这个。模型排名次用的是它最快的引擎上的实测，Strata 让它够快了，trial_target 会换过去。"""
        cli, _can, _m, ename = self._alt_of(which)
        if cli is None:
            return False
        path, prev = str(cand["path"]), dict(self.model)
        name = cand.get("name") or Path(path).name
        llama = self.engine_path(path)
        mine = self.measured(path, raw=True, engine=llama) if llama is not None and not _same_path(str(llama), str(cli)) else None
        trials = self._state.setdefault("engine_trials", {})
        key = f"{path}|{cli}"
        old = trials.get(key) or {}
        n = int(old.get("n") or 0) if old.get("v") == BENCH_V and old.get("mtime") == _mtime(cli) else 0
        t = trials[key] = {"v": BENCH_V, "mtime": _mtime(cli), "at": time.time(), "n": n + 1}
        switched = False
        self.tuning = True
        began = self._begin(f"用 {ename} 试 {short_model_name(str(cand.get('name') or ''))}", eta_s=1200)
        try:
            if not self.idle():
                return False
            self.note = (f"试试 {name} 用 {ename} 能多快（第一次要下它的显卡引擎、让它自己调参数，可能要半小时以上）"
                         if which == "strata" else
                         f"试试 {name} 用 Magnitude 能多快（第一次它要量这台电脑、评估模型、调显卡算法，可能要一小时以上）")
            self._state["engine_try"] = {"path": path, "engine": str(cli)}
            self._save_state()
            self.stop()
            self.model = {k: v for k, v in cand.items() if k not in ("verdict", "why")}
            self.start(wait=True)
            if self.status != READY or str(self.model.get("path")) != path:
                why = ((self._state.get(which) or {}).get("last") or {}).get("why") or self.error
                if which == "strata":
                    self._strata_learn(str(why))
                t.update(done=True, failed=True, why=str(why)[:200])
                self.away(f"试了用 {ename} 跑 {name}：开不起来（{str(why)[:120]}）")
                return False
            self.tune()
            rec = (self._state.get("tune") or {}).get(self.tune_key()) or {}
            theirs = self.measured(path, raw=True, engine=cli)
            if not rec.get("done"):
                return False
            t["done"] = True
            if theirs:
                t.update(write=theirs.get("write"), turn=theirs.get("turn"))
            was = (f"{engine_label(llama)} 上每秒写 {tok_s(float(mine['write']))} tok、一句约 {float(mine['turn']):.0f} 秒"
                   if mine and mine.get("write") and mine.get("turn") else "别的引擎上没实测过")
            if theirs and theirs.get("turn") and (not mine or not mine.get("turn")
                                                  or float(theirs["turn"]) < float(mine["turn"]) * 0.9):
                self._state.setdefault("engine_for", {})[path] = {"engine": str(cli), "at": time.time(),
                                                                  "write": theirs.get("write"), "turn": theirs.get("turn")}
                switched = True
                self.away(f"{name} 以后用 {ename} 开：按聊天的长度实测每秒写 {tok_s(float(theirs['write']))} tok、"
                          f"一句约 {float(theirs['turn']):.0f} 秒（{was}）")
            else:
                self.away(f"试了用 {ename} 跑 {name}：" + (
                    f"每秒写 {tok_s(float(theirs['write']))} tok、一句约 {float(theirs['turn']):.0f} 秒，不比原来的快（{was}）"
                    if theirs and theirs.get("write") else "没测出速度"))
            return switched
        finally:
            self._end(began)
            self._state.pop("engine_try", None)
            self._save_state()
            if prev.get("path") and (str(self.model.get("path")) != str(prev.get("path")) or self.status != READY):
                self.stop()
                self.model = prev
                if self.conf().enabled and not self.closing:
                    self.start(wait=True)
            self.tuning = False
            self.note = ""

    def alt_engine_due(self) -> bool:
        """该不该另下一种引擎来试（AMD：ROCm 版）：这台电脑有另一种可试、自己还没有（或比主要的旧）、一周没下过。"""
        if self.conf().engine or self.job.get("running"):
            return False
        gpu = str(self.hardware().get("gpu") or "")
        kinds = {k for k, _, _ in alt_patterns(gpu)}
        if not kinds:
            return False
        own = self.own_engines()
        main = max((_build_no(e) for e in own if engine_kind(e) == ""), default=0)
        alt = max((_build_no(e) for e in own if engine_kind(e) in kinds), default=0)
        if alt and alt >= main:
            return False
        return time.time() - float(self._state.get("alt_checked", 0)) > ENGINE_CHECK

    # ---------- 换模型试试：估的速度不准（显存被占、新架构……），他不在时把能力够的几个实际跑一下 ----------
    def hw_now(self) -> dict:
        """挑模型用的电脑情况：显存按上次开模型时实际空着的算（别的程序占着的那部分模型用不上）。"""
        hw = dict(self.hardware())
        v = self.vram or {}
        if v.get("free") and hw.get("vram_gb"):
            hw["vram_gb"] = round(min(float(hw["vram_gb"]), float(v["free"]) + 1.0), 1)   # +1：估的时候本来就给别的程序留了 1 GB
        free = self.ram_free_now()
        if free:
            hw["ram_free_gb"] = free
        return hw

    def machine(self, fresh: bool = False) -> dict:
        """显卡、内存分开（12-06 他：显存一共多少用了多少，内存也一样）：各自 一共 / 用了 / 模型占 / 别的程序占 / 空着（GB），
        再列出占得多的程序。fresh：显卡占用超过 4 秒没看就重新看一眼（小面板、本地模型页开着时每 5 秒问一次）。认不出的一块是 None。"""
        hw = self._hw or (self.hardware_fn() if self.hardware_fn else {}) or {}
        alive = self.proc is not None and self.proc.poll() is None
        pl = (self.placement or {}) if alive else {}
        g = self.gpu_mem or {}
        if fresh and self.gpu_mem_fn is not None and time.time() - float(g.get("at") or 0) > 4:
            g = self.gpu_check() or g
        r1 = lambda x: round(max(0.0, float(x)), 1)   # noqa: E731
        out: dict = {"gpu": None, "ram": None, "ctx": int(pl.get("ctx") or 0) or None, "at": round(time.time())}
        total = float((self.vram or {}).get("total") or hw.get("vram_gb") or 0)
        if total:
            own = (g.get("own") or {}).get("gb") if alive else None
            model = float(own) if own is not None else float(pl.get("gpu_gb") or 0) + float(pl.get("kv_gpu_gb") or 0)
            if g.get("used_gb") is not None:
                used = float(g["used_gb"])
            else:   # 没有 Windows 的显存数据：开模型时空着多少 → 别的程序占多少
                free0 = (self.vram or {}).get("free")
                used = model + (total - float(free0) if free0 is not None else 0.0)
            used = min(used, total)
            model = min(model, used)
            out["gpu"] = {"name": hw.get("gpu") or "", "total": r1(total), "used": r1(used), "model": r1(model),
                          "others": r1(used - model), "free": r1(total - used),
                          "apps": [{"name": a.get("name"), "gb": a.get("gb")} for a in (g.get("others") or [])[:5]]}
        rtotal = float(hw.get("ram_gb") or 0) or (ram_gb() if self.hardware_fn is None else 0.0)   # 引擎还没查过显卡时也知道内存
        free = 0.0
        if rtotal and self.ram_free_fn is not None:
            try:
                free = float(self.ram_free_fn() or 0)
            except Exception:  # noqa: BLE001
                free = 0.0
        if rtotal and free:
            used = min(rtotal, rtotal - free)
            model = min(used, float(pl.get("cpu_gb") or 0) + float(pl.get("kv_cpu_gb") or 0))
            want = float(pl.get("cpu_gb") or 0) + float(pl.get("kv_cpu_gb") or 0)
            ws = g.get("own_ws_gb") if alive else None
            # 内存不够时 Windows 把模型放内存的那部分挤出去（映射的直接丢、用到时从模型文件重读；读进来的挤到页面文件），
            # 不会“爆”，但每写一个字都可能要等硬盘，一会儿快一会儿慢
            disk = max(0.0, want - float(ws)) if ws is not None and want else 0.0
            out["ram"] = {"total": r1(rtotal), "used": r1(used), "model": r1(model), "others": r1(used - model),
                          "free": r1(rtotal - used), "disk": r1(disk) if disk >= 0.5 else 0.0,
                          "apps": [{"name": a.get("name"), "gb": a.get("gb")} for a in (g.get("ram_top") or [])
                                   if not str(a.get("name") or "").startswith("她的模型")][:5]}
        return out

    def ram_free_now(self) -> float:
        """内存现在空着多少 GB；她自己的模型开着时，它占的那部分也算空的（换模型时会让出来）。0 = 不知道。"""
        if self.ram_free_fn is None:
            return 0.0
        try:
            free = float(self.ram_free_fn() or 0)
        except Exception:  # noqa: BLE001
            return 0.0
        if free and self.proc is not None and self.proc.poll() is None and self.placement:
            free += float(self.placement.get("cpu_gb") or 0) + float(self.placement.get("kv_cpu_gb") or 0)
        return round(free, 1)

    def _live_key(self, path: str) -> str:
        return f"{path}|{self.engine_path(path) or ''}"

    def _note_live(self, text: str) -> None:
        """从运行记录里记下真实聊天时读、写各多快（每次答完 llama-server 都会写一行）。"""
        if not text or not self.model.get("path") or "eval time" not in text:
            return
        rec = self._state.setdefault("live", {}).setdefault(self._live_key(self.model["path"]), {})
        changed = False
        for rx, field, least in ((LIVE_PROMPT, "read", 200), (LIVE_EVAL, "write", 16)):
            for m in rx.finditer(text):
                n, speed = int(m.group(1)), float(m.group(2))
                if n < least or speed <= 0:
                    continue                       # 太短的不准（读的大多在缓存里、只写了几个字）
                old = rec.get(field)
                rec[field] = round(speed if old is None else old * 0.5 + speed * 0.5, 1)
                changed = True
        if changed:
            rec["at"] = time.time()
            self._save_state()

    def live(self, path: str) -> dict | None:
        """真实聊天时的速度 {"write", "read", "turn"}（没记到写的速度 = None）。"""
        rec = (self._state.get("live") or {}).get(self._live_key(path)) or {}
        if not rec.get("write"):
            return None
        return {"write": rec["write"], "read": rec.get("read"),
                "turn": est_turn(float(rec["write"]), float(rec.get("read") or 300), self.work())}

    def speed_now(self) -> dict | None:
        """现在这个模型用起来多快：有真实聊天的就按聊天的（显存可能后来被别的程序占了），没有就按测速的。"""
        path = self.model.get("path", "") if self.model else ""
        return (self.live(path) or self.measured(path)) if path else None

    def patience(self) -> float:
        """他聊天时大概愿意等多少秒（从他的反应学的，patience.py）；没接上就按 TURN_BAD。"""
        try:
            return float(self.patience_fn()) if self.patience_fn else TURN_BAD
        except Exception:  # noqa: BLE001
            return TURN_BAD

    def wait_ok(self) -> float:
        """按“他能等多久”挑模型时（prefer=speed）一句最多算多少秒。能力优先（默认）不看这个，看 slow()。"""
        return self.patience()

    def ability_first(self) -> bool:
        return self.conf().prefer != "speed"

    def rule(self) -> dict:
        """rank_models / pick_model 用哪条规则：能力优先按每秒写多少（USABLE），按速度挑按他能等多久。"""
        out = {"usable": USABLE, "work": self.work()} if self.ability_first() else {"wait": self.patience(), "work": self.work()}
        k = self.calib()
        if k:
            out["calib"] = k
        if self._state.get("exam"):
            out["exam"] = self.exam_of                 # 考过题的：比能力先看考的分数（brain_exam）
        return out

    def calib(self) -> float | None:
        """现在这个模型实际（真实聊天 / 实战测速）写字的速度 ÷ 按电脑估的：没实测过的模型的估计按这个打折。不知道 = None。"""
        path = self.model.get("path") if self.model else ""
        if not path:
            return None
        real = self.live(path) or self.measured(path)
        if not real or not real.get("write"):
            return None
        f = next((m for m in self.found if str(Path(m["path"])).lower() == str(Path(path)).lower()), None) or self.model
        try:
            est = float(assess({**f, **read_gguf(f["path"])}, self.hw_now()).get("speed") or 0)
        except Exception:  # noqa: BLE001
            return None
        if est <= 0:
            return None
        return round(min(max(float(real["write"]) / est, CALIB[0]), CALIB[1]), 2)

    def slow(self, real: dict | None) -> bool:
        """这个速度（{"write", "turn"}，实测或估的）算不算慢得没法用：能力优先时每秒写不到 USABLE，不然一句超过他能等的。"""
        if not real:
            return False
        if self.ability_first():
            w = float(real.get("write") or 0)
            return 0 < w < USABLE
        return float(real.get("turn") or 0) > self.patience()

    def context_chars(self) -> int | None:
        """发给模型的内容最多多少字：万一要整段重读（换了话题、缓存被挤掉），也不超过他能等的两倍时间。
        None = 不知道多快，按默认。"""
        by_speed = self._chars_by_speed()
        ctx = int((self.placement or {}).get("ctx") or 0) if self.status == READY else 0
        # 上下文开了多长：发的内容加上要想、要写的，不能超过它（超了引擎直接报错，这句就答不出来）
        by_ctx = int(max(ctx - self._reserve(), 2048) * CHARS_PER_TOKEN) if ctx else None
        if by_speed and by_ctx:
            return min(by_speed, by_ctx)
        return by_speed or by_ctx

    def _chars_by_speed(self) -> int | None:
        real = self.speed_now()
        if not real or not real.get("read"):
            return None
        return max(16000, min(48000, int(float(real["read"]) * self.patience() * 2 * CHARS_PER_TOKEN)))

    def _reserve(self) -> int:
        """上下文里给想和写留的 token：想（THINK_ROOM）+ 一句回答 + 工具的来回。"""
        return THINK_ROOM + 1536

    def ctx_need(self) -> int:
        """她实际会用到多长的上下文（token）：按读的速度她最多发多少字（他等不了太久，发多了也没用）+ 想和写的余量，
        按 4K 取整，最短 CTX_MIN、最长 FIT_CTX；但不比她实际发过的最长一次短（ctx_floor：短了那次就发不出去）。"""
        chars = self._chars_by_speed() or 48000
        need = int(chars / CHARS_PER_TOKEN) + self._reserve()
        need = -(-need // 4096) * 4096
        return max(CTX_MIN, min(FIT_CTX, need), self.ctx_floor())

    def prompt_max(self) -> int:
        """最近一周她一次发给本机大脑最多多少个词（人设 + 记忆 + 对话 + 工具说明，引擎数的）。没记过 = 0。"""
        rec = self._state.get("prompt_max") or {}
        if time.time() - float(rec.get("at") or 0) > PROMPT_KEEP:
            return 0
        return int(rec.get("n") or 0)

    def note_prompt(self, n: int, shape: dict | None = None) -> bool:
        """她这次发了 n 个词：比记着的最长一次还长就记下（过了一周的不算），连同由什么组成（models.prompt_shape）。返回记没记。"""
        if n <= self.prompt_max():
            return False
        self._state["prompt_max"] = {"n": int(n), "at": round(time.time(), 1), **({"shape": shape} if shape else {})}
        self._save_state()
        return True

    def ctx_floor(self) -> int:
        """上下文最短开多长才放得下她实际发过的最长一次（+ 想和写的余量，按 4K 取整，最长 CTX_MAX）。没记过 = 0。
        以前上下文最长只开 FIT_CTX：她开了浏览器的工具（26 个）一次要发 3.4 万个词，引擎直接拒绝，
        项目一开浏览器就失败（12-02 一小时 7 件失败 6 件）。"""
        n = self.prompt_max()
        if n <= 0:
            return 0
        return min(CTX_MAX, -(-(n + self._reserve()) // 4096) * 4096)

    def grow_ctx(self, used: int, ctx: int) -> bool:
        """引擎说这次发的（used 个词）超过了上下文（ctx）：记下来，开长一点马上重开。返回 False = 开不长了
        （已经最长 / 他自己指定了上下文长度 / 刚为同一件事重开过）。"""
        self.note_prompt(used)
        if self.conf().ctx or self.ctx_floor() <= ctx or time.time() - getattr(self, "_grow_at", 0.0) < 45:
            return False
        self._grow_at = time.time()
        self.note = f"她这次要带的内容有 {used} 个词，放不下：上下文开到 {self.ctx_floor() // 1024}K 重新开"
        self.stop()
        self._restarts.clear()
        self._start_bg()
        return True

    def turn_typical(self) -> float:
        """不想的时候一句大概几秒：真实聊天记下的（含读新内容、写得长）和测速的，取大的。"""
        real = self.speed_now() or {}
        est = float(real.get("turn") or 0)
        chat = self.chat_turns()
        if chat and chat.get("plain"):
            est = max(est, float(chat["plain"]))
        return est

    def chat_turns(self) -> dict | None:
        """真实聊天一句花了多久（他从发出到看到回答）：{"avg", "plain"（没想的那些）, "n"}；没记到 = None。"""
        if not self.model.get("path"):
            return None
        rec = (self._state.get("live") or {}).get(self._live_key(self.model["path"])) or {}
        if not rec.get("chat_n") and not rec.get("cold"):
            return None
        out = {"avg": rec.get("chat_avg"), "plain": rec.get("chat_plain"), "n": rec.get("chat_n") or 0,
               "longest": rec.get("chat_max"), **({"cold": rec["cold"]} if rec.get("cold") else {})}
        if rec.get("chat_read_s") is not None:
            out.update({k: rec.get(f"chat_{k}") for k in ("read_s", "write_s", "other_s", "read_n", "cache_n", "write_n")})
        rr = rec.get("rereads") or []
        if rr:
            big = [r for r in rr if r[0]]
            by: dict = {}
            for r in big:
                by[r[0]] = by.get(r[0], 0) + 1
            out["reread"] = {"turns": len(rr), "big": len(big), "by": by,
                             "big_read": round(sum(r[1] for r in big) / len(big)) if big else 0,
                             "say": reread_text(len(rr), by)}
        return out

    day_clock = staticmethod(time.time)    # 测试换成假的钟

    def _note_day(self, secs: float, acc: dict | None) -> None:
        """记进今天（本机日期）的账：{日期: {短名: [句数, 写的 token, 写用的毫秒, 一句共几秒]}}，只留最近 DAYS_KEEP 天。
        刚开模型后的第一句也算：那句他也真等了。存盘交给 note_turn。"""
        days = self._state.setdefault("days", {})
        today = time.strftime("%Y-%m-%d", time.localtime(self.day_clock()))
        row = days.setdefault(today, {}).setdefault(self.short_label() or "?", [0, 0, 0.0, 0.0])
        row[0] += 1
        if acc and acc.get("calls"):
            row[1] += int(acc.get("write_n") or 0)
            row[2] = round(row[2] + float(acc.get("write_ms") or 0), 1)
        row[3] = round(row[3] + float(secs), 1)
        first = time.strftime("%Y-%m-%d", time.localtime(self.day_clock() - (DAYS_KEEP - 1) * 86400))
        for old in [k for k in days if k < first]:
            del days[old]

    def speed_days(self) -> list[dict]:
        """最近 7 天每天一格（最早的在前，没聊的那天 n=0）：句数、写 tok/s、一句平均几秒、那天用的模型（句数多的在前）、
        是不是那天换了模型（和前一个有记录的日子主力不一样）。"""
        days = self._state.get("days") or {}
        out, prev = [], ""
        now = self.day_clock()
        for i in range(DAYS_KEEP - 1, -1, -1):
            key = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            per = days.get(key) or {}
            n = sum(int(r[0]) for r in per.values())
            wn = sum(int(r[1]) for r in per.values())
            wms = sum(float(r[2]) for r in per.values())
            secs = sum(float(r[3]) for r in per.values())
            models = [k for k, _ in sorted(per.items(), key=lambda kv: -int(kv[1][0]))]
            main = models[0] if models else ""
            out.append({"day": key, "n": n, "w": wn, "ws": round(wms / 1000, 1), "secs": round(secs, 1),
                        "tps": round(wn / wms * 1000, 1) if wms > 0 else None,
                        "turn": round(secs / n, 1) if n else None, "models": models,
                        "switched": bool(main and prev and main != prev) or len(models) > 1})
            prev = main or prev
        return out

    def turn_begin(self) -> None:
        """他发了一句：从这里开始记模型这一句新读了多少、写了多少（note_timings 一次次加上）。"""
        self._acc = {"read_n": 0, "read_ms": 0.0, "write_n": 0, "write_ms": 0.0, "cache_n": 0, "calls": 0, "big": None}

    def quant_info(self) -> dict:
        """现在用的模型是哪个量化、每个参数约几位（本地模型页顶上那一行；12-06 他：看不到用的是哪个量化）。"""
        m = self.model or {}
        if not m.get("name"):
            return {}
        out = {"quant": quant_label(m["name"], m.get("quant", ""))}
        try:
            params, size = float(m.get("params") or 0), float(m.get("size") or 0)
            if m.get("bpw"):
                out["bpw"] = float(m["bpw"])             # assess 算的（不含查表的张量）
            elif params > 1e8 and size:
                out["bpw"] = round(size * 8 / params, 1)
        except (TypeError, ValueError):
            pass
        return {k: v for k, v in out.items() if v}

    def model_label(self) -> str:
        """对话中区分同一模型的不同版本，只用文件名。"""
        return Path((self.model or {}).get("name") or "").name

    def short_label(self) -> str:
        """按模型系列汇总测速记录时使用。"""
        return short_model_name(self.model_label())

    def now(self) -> dict:
        """顶栏模型按钮用的“现在”：实际开着的是哪个模型（短名、全名）、状态、这个模型按聊天 / 试速度记的写字速度。
        12-06 他：顶栏写的是几个小时前那句回答带来的 Qwen4-35B-A3B（186 tok/s），后台早换成 Qwen3.8-27B 了。
        顶栏以这里为准，回答下面那行只说那一句是谁答的。"""
        if not self.model or self.status == OFF:
            return {"status": self.status}
        sp = self.speed_now() or {}
        return {"model": self.short_label(), "name": self.model_label(), "status": self.status,
                "write": round(float(sp["write"]), 1) if sp.get("write") else None}

    def ctx_now(self) -> int:
        """引擎这次实际开的上下文长度（它自己的日志里写的；没认出来 = 0）。"""
        return int((self.placement or {}).get("ctx") or 0)

    def note_timings(self, t: dict) -> None:
        """本机大脑答完一次（models 交来的 llama.cpp timings）。只记聊天这一句的（后台的事在她回答时会等着，不混进来）。"""
        if isinstance(t, dict):
            try:                                 # 每次都记（后台的事也算）：上下文要放得下她发过的最长一次
                shape = t.get("shape") if isinstance(t.get("shape"), dict) else None
                self.note_prompt(int(t.get("prompt_n") or 0) + int(t.get("cache_n") or 0), shape)
            except (TypeError, ValueError):
                pass
        acc = getattr(self, "_acc", None)
        if acc is None or not isinstance(t, dict):
            return
        try:
            acc["read_n"] += int(t.get("prompt_n") or 0)
            acc["read_ms"] += float(t.get("prompt_ms") or 0)
            acc["write_n"] += int(t.get("predicted_n") or 0)
            acc["write_ms"] += float(t.get("predicted_ms") or 0)
            acc["cache_n"] = max(acc["cache_n"], int(t.get("cache_n") or 0))
            acc["calls"] += 1
            n = int(t.get("prompt_n") or 0)
            if "changed" in t and (acc.get("big") is None or n > acc["big"][1]):
                acc["big"] = [str(t.get("changed") or ""), n]   # 这一句里新读得最多的那次：前面为什么接不上
        except (TypeError, ValueError):
            pass

    def work(self) -> tuple:
        """他们聊天一句，模型实际要新读多少词、写多少词（学了两句以上才用；没学到按 WORK）。
        以前一律按“读 1500、写 150”算一句多久，测速说 27 秒，他实际每句等 130 秒——挑模型、判断慢不慢都按错的数。"""
        w = self._state.get("work") or {}
        if int(w.get("n") or 0) < 2:
            return WORK
        return (int(min(max(float(w.get("read") or WORK[0]), 300), 40000)),
                int(min(max(float(w.get("write") or WORK[1]), 30), 4000)))

    def _turn_of(self, r: dict) -> float:
        """测速记录 r（读、写各多快）按他们聊天一句的真实工作量算要几秒。"""
        if r.get("write") and r.get("read"):
            return est_turn(float(r["write"]), float(r["read"]), self.work())
        return float(r.get("turn") or 0)

    def note_turn(self, secs: float, thought: bool = False) -> None:
        """聊天答完一句：记下他实际等了多久（按这个模型分开记），和模型这一句新读 / 写了多少（学一句的工作量）。"""
        acc, self._acc = getattr(self, "_acc", None), None
        if not self.model.get("path") or secs <= 0:
            return
        self._note_day(secs, acc)
        rec = self._state.setdefault("live", {}).setdefault(self._live_key(self.model["path"]), {})
        cold, self._cold = getattr(self, "_cold", False), False
        if cold and acc and acc["calls"] and acc["read_n"] >= REREAD_MIN and acc["cache_n"] < acc["read_n"]:
            # 刚开模型后的第一句：引擎里没有读过的，整段对话 + 说明都要新读（11/29 换了模型后一句 213 秒、新读 1.9 万个词）。
            # 只此一次，不算进平均、也不拿来学“一句要读多少”：以前算进去，学到的量被抬高，每个模型都显得慢 →
            # 觉得太慢就换模型 → 换了又是冷的第一句 → 更慢……几分钟里连换了 4 个模型。
            rec["cold"] = {"secs": round(secs, 1), "read_n": int(acc["read_n"]), "at": round(time.time(), 1)}
            rr = rec.setdefault("rereads", [])
            rr.append(["start", int(acc["read_n"]), int(acc["cache_n"])])
            del rr[:-REREAD_KEEP]
            self._save_state()
            return
        n = int(rec.get("chat_n") or 0)
        ema = lambda old, new: round(new if old is None else old * 0.7 + new * 0.3, 1)   # noqa: E731
        rec["chat_avg"] = ema(rec.get("chat_avg"), secs)
        if not thought:
            rec["chat_plain"] = ema(rec.get("chat_plain"), secs)
        rec["chat_max"] = round(max(float(rec.get("chat_max") or 0) * 0.95, secs), 1)
        rec["chat_n"] = n + 1
        if acc and acc["calls"]:
            # 这一句花的时间分到哪了：读新内容、写字、别的（排队、等后台的事、网络……）
            read_s, write_s = acc["read_ms"] / 1000, acc["write_ms"] / 1000
            rec["chat_read_s"] = ema(rec.get("chat_read_s"), read_s)
            rec["chat_write_s"] = ema(rec.get("chat_write_s"), write_s)
            rec["chat_other_s"] = ema(rec.get("chat_other_s"), max(secs - read_s - write_s, 0.0))
            rec["chat_read_n"] = ema(rec.get("chat_read_n"), acc["read_n"])
            rec["chat_cache_n"] = ema(rec.get("chat_cache_n"), acc["cache_n"])
            rec["chat_write_n"] = ema(rec.get("chat_write_n"), acc["write_n"])
            big = acc.get("big")
            if big is not None:
                # 新读了一大段：记下为什么（前面哪里变了）；读得不多 = 接着用了
                why = (big[0] or "evicted") if big[1] >= REREAD_MIN else ""   # 前面没变还要读一大段 = 被挤掉了
                rr = rec.setdefault("rereads", [])
                rr.append([why, int(big[1]), int(acc["cache_n"])])
                del rr[:-REREAD_KEEP]
            w = self._state.setdefault("work", {})
            w["read"] = ema(w.get("read"), acc["read_n"])
            if not thought:                     # 先想的那句写得多：思考另有上限，这里只学不想时一句写多少
                w["write"] = ema(w.get("write"), acc["write_n"])
            w["n"] = int(w.get("n") or 0) + 1
        self._save_state()

    def slow_info(self) -> dict:
        """设置页“太慢”那一行：一句多少秒、还有没有能换的、别的程序占了多少显存。"""
        real = self.speed_now() or {}
        try:
            cand = self.trial_target()
        except Exception:  # noqa: BLE001
            cand = None
        v = self.vram or {}
        used = round(float(v.get("total") or 0) - float(v.get("free") or 0), 1) if v.get("total") else 0.0
        return {"turn": real.get("turn"), "write": real.get("write"), "read": real.get("read"),
                "next": (cand.get("name") or Path(cand["path"]).name) if cand else "", "others_gb": used}

    def too_slow(self) -> bool:
        # 一部分放在硬盘上（placement.disk_gb）不算慢：看实测（2026-12-14 他说在意的是体验，不是放在哪）
        return self.slow(self.speed_now())

    def measured(self, path: str, raw: bool = False, engine: Path | str | None = None) -> dict | None:
        """这个模型在现在的引擎上按聊天的长度实测过的最好成绩 {"write", "read", "turn"}（没测过 = 真实聊天记下的 / None）。
        raw=False：只试过一种设置、又慢得不对劲的（suspect）不当真，当作没测过（排名次按估的，你不在时会重新试）。
        engine：在哪个引擎上的（默认这个模型现在用的）。"""
        engine = str(engine or self.engine_path(path) or "")
        best, done, n = None, False, 0
        for key, rec in (self._state.get("tune") or {}).items():
            parts = key.split("|")
            if not _same_path(parts[0], path) or (len(parts) > 2 and not _same_path(parts[2], engine)):
                continue
            if len(parts) > 2 and self._trial_failed(parts[0], parts[2]):
                continue
            done = done or bool(rec.get("done"))
            for r in rec.get("results", []):
                # 只认实战测速的：快测（短短一段、不带缓存）只在同一个模型的设置之间比，拿来比模型不公平（35 vs 实际 12）
                if not r.get("failed") and r.get("turn") and r.get("real") == BENCH_V:
                    n += 1
                    t = self._turn_of(r)
                    if best is None or t < best["turn"]:
                        best = {"write": r.get("write"), "read": r.get("read"), "turn": t}
        if (best and not raw and not done and n < 2 and self.model.get("path") != path
                and self.suspect(path, float(best.get("write") or 0))):
            best = None
        if best is None and engine == str(self.engine_path(path) or ""):
            return self.live(path)                 # 没测过速：用真实聊天时记下的
        return best

    def suspect(self, path: str, write: float) -> bool:
        """只测过一次、比按电脑算出来的估计慢一半以上：多半是那次的设置不对（或者那时别的程序占着显卡）。"""
        if write <= 0:
            return False
        f = next((m for m in self.found if str(Path(m["path"])).lower() == str(Path(path)).lower()), None)
        if not f:
            return False
        try:
            est = float(assess(f, self.hw_now()).get("speed") or 0)
        except Exception:  # noqa: BLE001
            return False
        return bool(est and write < est * SUSPECT)

    def trial_target(self) -> dict | None:
        """该不该换个模型试试：按“能力够 → 够快（实测优先）→ 能力”排第一的不是现在这个，而且还没在这个引擎上试过。"""
        if self.conf().gguf or not self.model.get("path") or not self.found:
            return None
        rows = rank_models(self.found, self.hw_now(), self.conf().exclude, self.why_bad, self.measured, **self.rule())
        here = str(Path(self.model["path"])).lower()

        def fresh(r: dict) -> bool:
            tried = (self._state.get("tried") or {}).get(r["path"]) or {}
            return not (tried.get("engine") == str(self.engine_path(r["path"]) or "") and int(tried.get("v") or 1) == TRIAL_V
                        and time.time() - float(tried.get("at", 0)) < 7 * 86400)

        top = next((r for r in rows if r["verdict"] == "best"), None)
        if top and str(Path(top["path"])).lower() != here and fresh(top) and not self.downgrade(top):
            return top
        if top and str(Path(top["path"])).lower() != here and not self.downgrade(top) and self.worth_going_back(top):
            return top
        if self.too_slow():
            # 现在这个慢得没法用：排第一的试过了也不行，就按顺序试别的能力够的（没实测过的）
            return next((r for r in rows if r["verdict"] in ("best", "ok") and str(Path(r["path"])).lower() != here
                         and fresh(r) and not self.measured(r["path"])), None)
        # 找最优解：比现在这个聪明、估计也许他等得起的（估的不准，实际跑一下才知道）
        mine = next((r for r in rows if str(Path(r["path"])).lower() == here), None)
        if mine is not None and mine.get("ability"):
            def room(r: dict) -> float:
                # 估的速度偏保守：很稀疏的大 MoE（Qwen3.8-Flash-Next 12G32G）按 12 GB 显卡实测每秒 26-32，估出来只有十几。
                # 强得多（1.5 倍以上）的给两倍余地，值得实际跑一次看看
                return 2.0 if float(r.get("ability") or 0) > float(mine["ability"]) * 1.5 else 1.5
            return next((r for r in rows if r["verdict"] in ("best", "ok", "slow") and str(Path(r["path"])).lower() != here
                         and float(r.get("ability") or 0) > float(mine["ability"]) * 1.05
                         and (r.get("unsure") or not self.slow({"write": float(r.get("speed") or 0) * room(r),
                                                                "turn": float(r.get("turn_est") or 1e9) / room(r)}))
                         and fresh(r) and not self.measured(r["path"])), None)
        return None

    def worth_going_back(self, top: dict) -> bool:
        """排第一的已经试过（7 天内不再“试”）、也实测过，按同样的一句（他们聊天的量）比现在这个快得多，或者现在这个等不起
        而它等得起：换回去。11/29 比错了（见 try_model）换到了更慢的 Q4_K_M，又因为 IQ3_S“试过了”一直回不去。
        同一个模型一小时最多回去一次，免得来回换。"""
        best = self.measured(top["path"])
        now = self.speed_now()
        if not best or not best.get("turn") or not now or not now.get("turn"):
            return False
        tried = (self._state.get("tried") or {}).get(top["path"]) or {}
        if time.time() - float(tried.get("at", 0)) < 3600:
            return False
        if self.ability_first() and not self.slow(best) and self.model.get("path") \
                and self.ability_of(top["path"]) > self.ability_of(self.model["path"]):
            return True                         # 能力优先：它实测够快、又比现在这个强（比如同一个模型压得少的量化）
        theirs, mine = float(best["turn"]), float(now["turn"])
        return theirs < mine * 0.8 or (self.slow(now) and not self.slow(best))

    def ability_of(self, path: str) -> float:
        try:
            return float(assess({"path": path, **read_gguf(Path(path))}, self.hw_now()).get("ability") or 0)
        except Exception:  # noqa: BLE001
            return 0.0

    def downgrade(self, cand: dict, now: dict | None = None) -> bool:
        """换成 cand 是不是“为了快把她换笨”：cand 的能力不到现在这个的六成，而现在这个他等得起（一句没超过他能等的）。
        现在这个慢得等不起时可以换（慢得没法用比笨一点更糟），最优解本来就是“他等得起的里面最聪明的”。"""
        now = now if now is not None else self.model
        path = (now or {}).get("path")
        if not path or str(Path(path)).lower() == str(Path(cand.get("path", ""))).lower():
            return False
        real = self.live(path) or self.measured(path)
        if not (real and real.get("turn")):     # 还没测过：按估的
            try:
                sp = float(assess({"path": path, **read_gguf(Path(path))}, self.hw_now()).get("speed") or 0)
            except Exception:  # noqa: BLE001
                return False
            real = {"write": sp, "turn": est_turn(sp, work=self.work())}
        if self.slow(real):
            return False
        mine = self.ability_of(path)
        theirs = float(cand.get("ability") or 0) or self.ability_of(cand.get("path", ""))
        return bool(mine and theirs < mine * ENOUGH)

    def try_model(self, cand: dict, urgent: bool = False) -> bool:
        """他不在：换成 cand 开起来、测一次速度。比现在的快就换过去（以后再细调设置），不然换回来。返回换没换。"""
        prev, prev_real = dict(self.model), self.speed_now() or {}
        name = cand.get("name") or Path(cand["path"]).name
        self.tuning = True
        began = self._begin(f"试模型 {short_model_name(str(cand.get('name') or ''))}", eta_s=420)
        try:
            if not urgent and not self.idle():
                return False                      # 他回来了：这次不算试过，下次他不在再试
            self._state.setdefault("tried", {})[cand["path"]] = {"engine": str(self.engine_path(cand["path"]) or ""), "at": time.time(),
                                                                 "v": TRIAL_V}
            self._save_state()
            now = self.speed_now() or {}
            self.note = (f"现在这个太慢（一句约 {now.get('turn', 0):.0f} 秒），换 {name} 试试" if urgent
                         else f"试试 {name} 在这台电脑上有多快")
            self.stop()
            self.model = {k: v for k, v in cand.items() if k not in ("verdict", "why")}
            self.start(wait=True)
            real = None
            if self.status == READY and self.model.get("path") == cand["path"] and self.profile:
                try:
                    one = self.bench_real()        # 按他们聊天的长度测（短的会把 27B 测成 35，实际 12）
                    rec = self._rec()
                    rec.setdefault("results", []).append({"profile": asdict(self.profile), **one, "at": time.time()})
                    self._save_state()
                    real = one
                except Exception:  # noqa: BLE001
                    real = None
            if real and self.idle() and not self.exam_of(cand["path"]) and self.status == READY:
                self.run_exam()                    # 开着正好考一套题：强弱按实际考的比（不光按参数估）
            if real and self.idle() and not self.underperforming() and self.slow(real) and self.sparse_spill(cand["path"]):
                # 很稀疏的大 MoE 第一次按默认（--fit）开，没到能用的速度：估的本来就不准，按发布者那种“专家放内存”的开法
                # 和别的设置都试一遍再下结论（12-07：12G32G 估 2.4、发布者实测 26–32）
                self.away(f"{name} 按默认开每秒写 {tok_s(real['write'])} tok，不到 {USABLE}：试试把专家放内存（--n-cpu-moe）等几种开法")
                self.tune()
                tuned = self.measured(cand["path"], raw=True)
                if tuned and tuned.get("turn") and float(tuned["turn"]) < self._turn_of(real):
                    real = {**real, **tuned}
            elif real and self.underperforming() and self.idle():
                # 比按放的位置算出来的慢好几倍：多半是这一种设置不对（MTP、缓存压缩、看图文件占显存……），不是模型不行。
                # 11/29：她的 27B IQ3_S 只试了一种设置测出每秒 4 个字，从此被当成“太慢”；同样的显卡、同样的内存，
                # 别人用 llama.cpp 跑同一个模型每秒 20–29 个字。先把几种设置都试一遍，用最好的那个来比
                self.away(f"{name} 测出来每秒才 {real['write']:.0f} 字，比这台电脑该有的慢很多，多半是设置不对：换几种设置再测")
                self.tune()
                tuned = self.measured(cand["path"], raw=True)
                if tuned and tuned.get("turn") and float(tuned["turn"]) < self._turn_of(real):     # measured 已按聊天的量算
                    real = {**real, **tuned}
            # 拿同一句比：测速只读约 1500 个词，现在这个的速度按他们聊天一句实际的量算（读上万个词）——
            # 以前直接比，测速的“一句 29 秒”当然比聊天的“一句 79 秒”快，于是每秒 9 字的换掉了每秒 25 字的（11/29）。
            # 两边都按聊天一句的量（work）算
            if real:
                real = {**real, "turn": self._turn_of(real)}
            was_t = self._turn_of(prev_real) if prev_real.get("turn") else 0.0
            # 按速度挑时：快 20% 以上就换——只在不是换成弱得多的模型时（现在这个他等得起，就不为了快把她换笨）。
            # 能力优先时不因为快就换（快的往往弱一点）：只看实测以后按规则排第一的是不是它
            better = bool(not self.ability_first() and real and (not was_t or real["turn"] < was_t * 0.8)
                          and not self.downgrade(cand, prev))
            if real and not better and self.found:
                # 实测以后按规则（能力优先：每秒 10 tok 以上的里面最强的）排第一的就是它：也留下
                top = pick_model(self.found, self.hw_now(), self.conf().exclude, self.why_bad, self.measured, **self.rule())
                better = bool(top and str(Path(top["path"])).lower() == str(Path(cand["path"])).lower()
                              and (self.ability_first() or real["turn"] <= self.wait_ok()))
            was = prev.get("name") or Path(prev.get("path") or "?").name
            was_turn = f"一句约 {was_t:.0f} 秒" if was_t else ""
            self.away(f"试了模型 {name}：" + (f"每秒写 {tok_s(real['write'])} tok，一句约 {real['turn']:.0f} 秒，"
                                            + (f"换成它了（原来的 {was}" + (f" {was_turn}" if was_turn else "") + "）" if better
                                               else f"不如原来的，换回 {was} 了") if real else f"开不起来，换回 {was} 了"))
            if better:
                self._state["model"], self._state["pick_v"] = cand["path"], PICK_V
                self._save_state()
                old = f"原来的 {prev.get('name')} 每秒 {prev_real.get('write', '?')} tok" if prev_real else ""
                self.switched = f"换用了 {name}：实测每秒写 {tok_s(real['write'])} tok、一句约 {real['turn']:.0f} 秒" + (f"（{old}）" if old else "")
                self.note = ""
                return True
            if self.model.get("path") != prev.get("path") or self.status != READY:
                self.stop()
                self.model = prev
                self.start(wait=True)
            self.note = ""
            return False
        finally:
            self._end(began)
            self.tuning = False

    # ---------- 能力考试（brain_exam）：强弱不只按参数算，在这台电脑上实际考一遍（12-06 他：判断强弱可能不靠谱）----------
    def _exam_key(self, path: str) -> str:
        return f"{path}|{_size(path)}"

    def _exam_rec(self, path: str) -> dict | None:
        size = str(_size(path))
        for k, rec in (self._state.get("exam") or {}).items():
            p, _, s = k.rpartition("|")
            if isinstance(rec, dict) and s == size and _same_path(p, path):
                return rec
        return None

    def exam_of(self, path: str) -> dict | None:
        """这个模型文件考过的、算数的成绩（题目是这一版的、不是引擎坏了答不出来的）。没有 = None。"""
        rec = self._exam_rec(path)
        return rec if rec and rec.get("v") == exam_mod.EXAM_V and rec.get("valid") else None

    def exam_due(self) -> bool:
        """现在开着的这个模型该不该考：这一版的题没考过；上次答不出来（引擎坏了之类）的过一天再考。"""
        if self.status != READY or not self.model.get("path") or self.busy():
            return False
        rec = self._exam_rec(str(self.model["path"]))
        if not rec or rec.get("v") != exam_mod.EXAM_V:
            return True
        return not rec.get("valid") and time.time() - float(rec.get("at") or 0) > 86400

    def run_exam(self) -> dict | None:
        """给现在开着的模型考一套题（brain_exam.ITEMS：一题一个短回答、不先想、程序判分）。他回来了就停（返回 None，下次接着考）。"""
        if self.status != READY or not self.model.get("path"):
            return None
        path = str(self.model["path"])
        name = self.model.get("name") or Path(path).name
        was_tuning, self.tuning = self.tuning, True
        self.note = f"给 {name} 考一套题（{len(exam_mod.ITEMS)} 道，程序判分），看它实际有多聪明"
        if getattr(self, "_keeper", None) is not None:
            self._keeper.forget()
        total = len(exam_mod.ITEMS)
        began = self._begin(f"给 {short_model_name(name)} 考一套题", n=total, eta_s=total * 8)
        asked = [0]

        def ask(q: str, n: int) -> str:
            asked[0] += 1
            if began:
                self._step(asked[0], f"第 {asked[0]}/{total} 题")
            else:
                self._phase(f"考题：第 {asked[0]}/{total} 题")
            body = {"model": ALIAS, "temperature": 0, "max_tokens": n, "cache_prompt": False,
                    "messages": [{"role": "system", "content": "你是远黛。照要求简短回答，不要解释。"},
                                 {"role": "user", "content": q}],
                    "chat_template_kwargs": {"enable_thinking": False}}
            with self._http(300) as http:
                data = self._ask_live(http, body, f"考题 第 {asked[0]}/{total} 题", q)
            msg = ((data.get("choices") or [{}])[0].get("message") or {})
            return str(msg.get("content") or "")
        res = None
        try:
            res = exam_mod.run(ask, stop=lambda: not self.idle() or self.status != READY or self.closing)
        finally:
            self.tuning = was_tuning
            self.note = ""
            self._end(began, f"对了 {res['right']}/{res['n']}" if res else "他回来了，下次接着考")
        if res is None:
            return None
        rec = {**res, "at": time.time(), "engine": engine_label(self.engine_path()) if self.engine_path() else ""}
        self._state.setdefault("exam", {})[self._exam_key(path)] = rec
        self._save_state()
        if rec["valid"]:
            self.away(f"给 {name} 考了一套题（算数、逻辑、读代码、按格式、填工具参数、在记忆里找东西……程序判分）："
                      f"对了 {rec['right']}/{rec['n']}。以后比模型强弱先看这个，再看参数和量化")
        else:
            self.away(f"给 {name} 考了一套题，几乎都答不出来（对了 {rec['right']}/{rec['n']}）：多半是引擎或设置的问题，"
                      "不算它的成绩，过一天再考")
        return rec

    def exam_target(self) -> dict | None:
        """没考过、但也许比现在这个强的模型（够快、按参数估的能力不比现在这个差太多）：他不在时开起来考一下。
        已经实测过速度的也要考（以前只比参数，Qwen4 这类“估计弱一点”从来没实际比过）。一天最多试一次同一个。"""
        c = self.conf()
        if c.gguf or not self.found or not self.model.get("path") or not self.exam_of(str(self.model["path"])):
            return None
        rows = rank_models(self.found, self.hw_now(), c.exclude, self.why_bad, self.measured, **self.rule())
        here = str(Path(self.model["path"])).lower()
        mine = next((r for r in rows if str(Path(r["path"])).lower() == here), None)
        floor = float((mine or {}).get("ability") or 0) * ENOUGH
        tried = self._state.get("exam_try") or {}
        out = []
        for r in rows:
            p = str(r["path"])
            if str(Path(p)).lower() == here or r.get("verdict") not in ("best", "ok") or self.exam_of(p):
                continue
            if float(r.get("ability") or 0) < floor or (self.ability_first() and float(r.get("speed") or 0) < USABLE):
                continue
            if time.time() - float(tried.get(p) or 0) < 86400:
                continue
            out.append(r)
        out.sort(key=lambda r: (-float(r.get("skill") if r.get("skill") is not None else 0), -float(r.get("ability") or 0)))
        return out[0] if out else None

    def exam_trial(self, cand: dict) -> bool:
        """他不在：换成 cand 开起来考一套题；考完按规则（考的分数 → 参数和量化 → 速度）排第一的是它就留下，不然换回来。返回换没换。"""
        prev = dict(self.model)
        path = str(cand["path"])
        name = cand.get("name") or Path(path).name
        self._state.setdefault("exam_try", {})[path] = time.time()
        self._save_state()
        self.tuning = True
        began = self._begin(f"换成 {short_model_name(str(cand.get('name') or ''))} 考一套题", eta_s=420)
        keep = False
        try:
            if not self.idle():
                return False
            self.note = f"换成 {name} 考一套题，看它是不是比现在这个聪明"
            self.stop()
            self.model = {k: v for k, v in cand.items() if k not in ("verdict", "why")}
            self.start(wait=True)
            if self.status != READY or str(self.model.get("path")) != path:
                self.away(f"想给 {name} 考一套题：开不起来，换回原来的")
                return False
            rec = self.run_exam()
            if rec is None:
                return False
            if not self.measured(path) and self.idle():
                try:                                   # 顺便按聊天的长度测一次速度（排名次要用）
                    one = self.bench_real()
                    r2 = self._rec()
                    r2.setdefault("results", []).append({"profile": asdict(self.profile), **one, "at": time.time()})
                    self._save_state()
                except Exception:  # noqa: BLE001
                    pass
            top = pick_model(self.found, self.hw_now(), self.conf().exclude, self.why_bad, self.measured, **self.rule())
            keep = bool(top and _same_path(str(top["path"]), path))
            if keep:
                self._state["model"], self._state["pick_v"] = path, PICK_V
                self._save_state()
                self.switched = f"换用了 {name}：{exam_mod.label(rec)}，比原来的 {prev.get('name') or ''} 强"
                self.away(f"考完以后 {name} 排第一（{exam_mod.label(rec)}），换成它了")
            return keep
        finally:
            self._end(began)
            if not keep and prev.get("path") and (str(self.model.get("path")) != str(prev["path"]) or self.status != READY):
                self.stop()
                self.model = prev
                if self.conf().enabled and not self.closing:
                    self.start(wait=True)
            self.tuning = False
            self.note = ""

    # ---------- 引擎先快筛、再细测（12-06 他：一种一种、一版一版地试太慢，“实用性太差”）----------
    def engine_screen_target(self) -> list[Path]:
        """现在这个模型还没快筛过的 llama.cpp 引擎（三个以上才筛：两个直接细测更省事）。Strata 自己调参数，不筛。"""
        if self.conf().engine or not self.model.get("path"):
            return []
        path = str(self.model["path"])
        cands = [e for e in self.engine_candidates(path) if not is_alt(e)]
        if len(cands) < 3:
            return []
        screens = self._state.get("engine_screen") or {}
        return [e for e in cands if not self._screened(screens.get(f"{path}|{e}"), e)]

    @staticmethod
    def _screened(rec: dict | None, e: Path) -> bool:
        return bool(rec) and rec.get("v") == SCREEN_V and rec.get("mtime") == _mtime(e)

    def engine_screen(self, todo: list[Path]) -> None:
        """他不在：同一种设置（不开 MTP、一路）把每个引擎各开一次、快测一次（一个约一两分钟）。比最快的慢 15% 以上的
        不再细测（以前每个引擎都要把设置试一轮、再按聊天的长度实测两次，一个十几二十分钟）；留下的按快慢排着细测。"""
        path = str(self.model["path"])
        name = self.model.get("name") or Path(path).name
        screens = self._state.setdefault("engine_screen", {})
        common = replace(self.profile or self.initial_profile(), mtp=False, parallel=1)
        self.tuning = True
        began = self._begin(f"快筛 {len(todo)} 个引擎（每个开一次、快测一次）", n=len(todo), eta_s=len(todo) * 90)
        try:
            for e in todo:
                if not self.idle() or not self.conf().enabled or self.closing:
                    return
                self.note = f"快筛引擎：{name} 用 {engine_label(e)} 开一次、快测一次（一个约一两分钟）"
                self._step(todo.index(e) + 1, f"用 {engine_label(e)} 开一次、快测一次")
                self._state["engine_try"] = {"path": path, "engine": str(e)}
                self.stop()
                self.start(wait=True, prof=common)
                rec: dict = {"v": SCREEN_V, "mtime": _mtime(e), "at": time.time()}
                if self.status != READY or self.profile != common or str(self.model.get("path")) != path:
                    rec["failed"] = True
                else:
                    try:
                        self._phase("快测：读一段约 1500 字、写 128 个字")
                        rec.update(self.bench())
                    except Exception as ex:  # noqa: BLE001
                        rec.update(failed=True, error=str(ex)[:200])
                screens[f"{path}|{e}"] = rec
                self._save_state()
            self._state.pop("engine_try", None)        # 下面按“这个模型平常用哪个引擎”比
            self._screen_verdict(path, name)
        finally:
            self._end(began)
            self._state.pop("engine_try", None)
            self._save_state()
            if str(self.model.get("path")) == path and self.idle() and self.conf().enabled and not self.closing:
                self.stop()
                self.start(wait=True)                 # 回到原来的引擎和设置（细测的时候再一个个换）
            self.tuning = False
            self.note = ""

    def _screen_verdict(self, path: str, name: str) -> None:
        """都快筛完了：慢 15% 以上的、开不起来的记成“试过了”（engine_trial_target 跳过），告诉他筛掉了哪些。"""
        cands = [e for e in self.engine_candidates(path) if not is_alt(e)]
        screens = self._state.get("engine_screen") or {}
        recs = {e: screens.get(f"{path}|{e}") for e in cands}
        if not all(self._screened(r, e) for e, r in recs.items()):
            return
        ok = {e: r for e, r in recs.items() if r and not r.get("failed") and r.get("turn")}
        if not ok:
            return
        best_e = min(ok, key=lambda e: float(ok[e]["turn"]))
        best_t = float(ok[best_e]["turn"])
        cur = self.engine_path(path, quick=False)      # 现状按“已经定下的”算：这批快筛还没定，不能拿它跟它自己比
        trials = self._state.setdefault("engine_trials", {})
        out, bad = [], []
        moved = ""
        cur_r = ok.get(next((e for e in ok if cur is not None and str(e) == str(cur)), None)) if cur is not None else None
        if cur is not None and str(best_e) != str(cur) and (not cur_r or float(cur_r["turn"]) > best_t * SCREEN_KEEP):
            # 现在用的这个比最快的慢 15% 以上（或者开不起来）：设置就在快的那个上试，原来的不再细测
            self._state.setdefault("engine_for", {})[path] = {"engine": str(best_e), "at": time.time(), "screen": True,
                                                              "quick": ok[best_e].get("write")}
            moved = engine_label(cur)
            cur = best_e
        for e, r in recs.items():
            if cur is not None and str(e) == str(cur):
                continue
            t = trials.get(f"{path}|{e}") or {}
            if t.get("v") == BENCH_V and t.get("mtime") == _mtime(e) and t.get("done"):
                continue                               # 早就细测过了
            if r.get("failed") or not r.get("turn"):
                trials[f"{path}|{e}"] = {"v": BENCH_V, "mtime": _mtime(e), "at": time.time(), "done": True, "failed": True,
                                         "screened": True}
                bad.append(f"{engine_label(e)}（开不起来）")
            elif float(r["turn"]) > best_t * SCREEN_KEEP:
                trials[f"{path}|{e}"] = {"v": BENCH_V, "mtime": _mtime(e), "at": time.time(), "done": True,
                                         "screened_out": True, "quick": r.get("write")}
                out.append(f"{engine_label(e)}（每秒 {tok_s(float(r.get('write') or 0))}）")
        self._save_state()
        keep = [engine_label(e) for e in sorted(ok, key=lambda e: float(ok[e]["turn"]))
                if f"{path}|{e}" not in trials or not trials[f"{path}|{e}"].get("screened_out")]
        self.away(f"{name} 把 {len(recs)} 个引擎各快测了一次：{engine_label(best_e)} 最快（每秒写 {tok_s(float(ok[best_e].get('write') or 0))}）"
                  + (f"，先换成它（原来的 {moved} 慢 15% 以上）" if moved else "")
                  + (f"；慢 15% 以上的不再细测：{'、'.join(out)}" if out else "")
                  + (f"；{'、'.join(bad)}" if bad else "")
                  + (f"。留下细测（按聊天的长度）：{'、'.join(keep)}" if keep else ""))

    def search_plan(self) -> dict:
        """他不在时还要试什么、大概多久（设置页“还要试的”）。30 秒算一次。"""
        cached = getattr(self, "_plan_cache", None)
        if cached and time.time() - cached[0] < 30:
            return cached[1]
        steps: list[dict] = []
        try:
            if self.model.get("path") and self.status == READY:
                real = self.measured(str(self.model["path"])) or {}
                real_min = max(1.0, float(real.get("turn") or 150) / 60)
                first, cli = self.strata_first()
                if first:
                    steps.append({"what": "先用 Strata 试现在这个模型（它专门跑放不下的大 MoE）" if cli is not None
                                  else "装 Strata，再用它试现在这个模型", "min": 30})
                else:
                    big = self.strata_trial_target(stronger=True)
                    if big is not None:
                        steps.append({"what": f"先用 Strata 试更强的 {big.get('name')}（llama.cpp 上放不下或太慢）", "min": 30})
                mfirst, mcli = self.mag_first()
                if mfirst and (mcli is not None or self.mag_due()):
                    steps.append({"what": "用 Magnitude 试现在这个模型（专家放硬盘也快）" if mcli is not None
                                  else "装 Magnitude，再用它试现在这个模型", "min": 60})
                elif not first:
                    mbig = self.mag_trial_target(stronger=True)
                    if mbig is not None:
                        steps.append({"what": f"用 Magnitude 试更强的 {mbig.get('name')}（放不下或太慢）", "min": 60})
                if not self.tuned():
                    steps.append({"what": "试现在这个模型的几种设置", "min": round(len(self.tune_candidates(self.profile or self.initial_profile())) * 1.5 + 2 * real_min)})
                if self.exam_due():
                    steps.append({"what": "给现在这个模型考一套题", "min": 3})
                cand = self.trial_target()
                if cand is not None:
                    steps.append({"what": f"试模型 {cand.get('name')}", "min": round(2 + real_min + 3)})
                ex = self.exam_target()
                if ex is not None:
                    steps.append({"what": f"给 {ex.get('name')} 考一套题", "min": 5})
                scr = self.engine_screen_target()
                if scr:
                    steps.append({"what": f"快筛 {len(scr)} 个引擎", "min": round(len(scr) * 1.5)})
                eng = self.engine_trial_target()
                if eng is not None:
                    steps.append({"what": f"细测引擎 {engine_label(eng)}", "min": round(6 + 2 * real_min)})
                pack = self.strata_pack_target()
                if pack is not None:
                    gb = self.pack_left(pack) / 1024 ** 3
                    steps.append({"what": f"下 {pack['label']}：还要下约 {gb:.0f} GB，下完用 Strata 实测速度、考题",
                                  "min": round(gb * 1024 / 8 / 60 + 30)})       # 按每秒 8 MB 估，再加实测、考题
        except Exception:  # noqa: BLE001 — 只是给他看的估计，算不出来就不写
            steps = []
        plan = {"steps": steps, "min": sum(int(s["min"]) for s in steps)}
        self._plan_cache = (time.time(), plan)
        return plan

    # ---------- 速度体检（#85）：慢在哪——显存被谁占了、模型有没有被挤出显卡、显卡本身正不正常 ----------
    def gpu_check(self) -> dict:
        """看一眼 Windows 记的每个程序占多少显存（任务管理器用的同一份数据）。模型实际在显卡里的比引擎放进去的少很多 =
        被别的程序挤出去了（Windows 不报错，悄悄挪到共享内存，慢好几倍）：多留显存，等她说完这句重开。"""
        if self.gpu_mem_fn is None:
            return {}
        try:
            raw = self.gpu_mem_fn()
        except Exception:  # noqa: BLE001
            raw = ""
        alive = self.proc is not None and self.proc.poll() is None
        known: dict[int, str] = {}
        if self.voice_engine is not None:
            try:
                pid, name = self.voice_engine()
                if pid:
                    known[int(pid)] = f"她的声音（本机朗读 {name}）" if name else "她的声音（本机朗读）"
            except Exception:  # noqa: BLE001
                pass
        g = parse_gpu_memory(raw, getattr(self.proc, "pid", None) if alive else None, known)
        if not g:
            return {}
        g["at"] = time.time()
        self.gpu_mem = g
        self._check_spill(g)
        return g

    def spill_gb(self, g: dict | None = None) -> float:
        """模型有多少 GB 被挤出了显卡（引擎放进显卡的 − Windows 说它实际在显卡里的）；0 = 没有 / 不知道。"""
        g = g if g is not None else self.gpu_mem
        p = self.placement or {}
        own = (g or {}).get("own")
        if not own or not p.get("gpu_gb") or p.get("guessed"):     # 本来就是按 Windows 的数估的：比不出被挤出去多少
            return 0.0
        expect = float(p.get("gpu_gb") or 0) + float(p.get("kv_gpu_gb") or 0)
        short = expect - float(own.get("gb") or 0)
        return round(short, 1) if short >= max(0.5, expect * 0.08) else 0.0

    def _check_spill(self, g: dict) -> None:
        if self.status != READY or self.tuning or time.time() - self.started_at < 30 or not self.model.get("path"):
            return
        sp = self.spill_gb(g)
        if not sp:
            return
        rec = self._rec()
        if time.time() - float(rec.get("spill_at") or 0) < 600:
            return                                     # 刚处理过
        rec["spill_at"] = time.time()
        rec["spill"] = int(rec.get("spill") or 0) + 1
        who = "、".join(f"{o['name']} {o['gb']:g} GB" for o in (g.get("others") or [])[:3])
        msg = (f"模型有约 {sp:g} GB 被挤出了显卡（Windows 不报错，悄悄挪到共享内存里，会慢好几倍）"
               + (f"；现在占显存的别的程序：{who}" if who else ""))
        lean = int(rec.get("lean") or 0)
        if lean < 3:
            rec["lean"], rec["oom_at"] = lean + 1, time.time()
            self._pending_fix = "模型被挤出了显卡：多留点显存重开"
            msg += "。她多留了显存，说完这句重开"
        self.memory_note = msg
        self._save_state()
        self.away(msg)

    def _check_devices(self) -> None:
        """引擎把集成显卡（核显）也用上了：模型有一部分分到了很慢的核显上。记下只用独立显卡，等她说完这句重开。"""
        used = [d for d in self.vulkan if d.get("used")]
        if not self.model.get("path") or not self.caps().get("device") or not any(d["uma"] for d in used):
            return
        main = next((d for d in self.vulkan if not d["uma"]), None)
        rec = self._rec()
        if main is None or rec.get("device"):
            return
        rec["device"] = f"Vulkan{main['idx']}"
        self._save_state()
        self._pending_fix = f"引擎把核显也用上了：改成只用 {main['name']}"
        self.away(f"发现模型有一部分分到了核显上（很慢）：改成只用 {main['name']}")

    def baseline_model(self) -> dict | None:
        """测显卡本身用的模型：整个放得进显卡的稠密小模型里最大的那个（太小的测不准）。"""
        hw = self.hw_now()
        room = float(hw.get("vram_gb") or 0) - 2.5
        g = self.gpu_mem or {}
        if g.get("others") is not None and float((self.hardware() or {}).get("vram_gb") or 0):
            # 按 Windows 说的别的程序实际占了多少算（开模型时空着的数不一定准）
            room = min(room, float(self.hardware()["vram_gb"]) - sum(o["gb"] for o in g["others"]) - 2.0)
        room *= 0.75             # 留足余地：测的是“整个在显卡里”的速度，差一点放不下就测不准（11/29 按旧算法会挑上 12.4 GB 的 27B）
        here = str(Path(self.model.get("path", ""))).lower()
        best = None
        for f in self.found:
            if str(Path(f["path"])).lower() == here or f["path"] in self.conf().exclude:
                continue
            gb = float(f.get("gb") or 0)
            if not 1.0 <= gb <= room:
                continue
            info = {**f, **read_gguf(Path(f["path"]))} if "params" not in f else dict(f)
            a = assess(info, hw)
            if a.get("not_chat") or int(info.get("experts") or 0) > 1:
                continue
            if best is None or gb > float(best.get("gb") or 0):
                best = info
        return best

    def baseline_due(self) -> bool:
        b = self._state.get("baseline") or {}
        days = 1 if b.get("error") else RETUNE_DAYS          # 没测成：一天后再试
        return not (b.get("engine") == str(self.engine_path() or "") and int(b.get("v") or 1) == BASELINE_V
                    and time.time() - float(b.get("at") or 0) < days * 86400)

    def baseline(self) -> dict:
        """他不在：开一个整个放得进显卡的小模型测一次，看显卡本身能不能跑到该有的速度——
        能 = 显卡正常，大模型慢是因为放不下显卡（显存被别的程序占了 / 模型太大）；
        不能 = 显卡本身有问题（驱动、省电模式、引擎），换哪个模型都一样慢。"""
        cand = self.baseline_model()
        res: dict = {"engine": str(self.engine_path() or ""), "at": time.time(), "v": BASELINE_V}
        if cand is None:
            res["none"] = True
            self._state["baseline"] = res
            self._save_state()
            return res
        prev = dict(self.model)
        name = cand.get("name") or Path(cand["path"]).name
        res["name"] = name
        self.tuning = True
        began = self._begin("测一下显卡本身（开一个放得进显卡的小模型）", eta_s=180)
        try:
            self.note = f"测一下显卡本身：开一个整个放得进显卡的小模型（{name}），看能不能跑到该有的速度"
            self.stop()
            self.model = {k: v for k, v in cand.items() if k not in ("verdict", "why")}
            self.start(wait=True, prof=Profile(mtp=False, parallel=1, vision=False))
            if self.status == READY and self.model.get("path") == cand["path"]:
                pl = self.placement or {}
                try:
                    one = self.bench()
                    ideal = ideal_speed(self.model, pl)
                    res.update(write=one["write"], ideal=ideal, ratio=round(one["write"] / ideal, 2) if ideal else None,
                               gpu_gb=pl.get("gpu_gb"), cpu_gb=pl.get("cpu_gb"))
                    if float(pl.get("cpu_gb") or 0) > max(0.3, float(cand.get("gb") or 0) * 0.08):
                        res["error"] = f"小模型也没整个放进显卡（{pl['cpu_gb']:g} GB 在内存里），测不准"
                        res.pop("ratio", None)
                    elif not ideal:
                        miss = self._state.get("placement_miss") or {}
                        res["error"] = ("运行记录里没认出模型放在哪，Windows 的显存数据也没读到，算不出该有多快"
                                        + (f"（记录里相关的一行：{miss['lines'][0][:80]}）" if miss.get("lines") else
                                           "（运行记录里一行相关的都没有）" if miss else ""))
                except Exception as e:  # noqa: BLE001
                    res["error"] = f"测速出错：{str(e)[:100]}"
            else:
                res["error"] = "小模型开不起来" + (f"（{self.error[:80]}）" if self.error else "")
            self._state["baseline"] = res
            self._save_state()
            if res.get("error"):
                self.away(f"想用 {name} 测显卡本身，没测成：{res['error']}；明天再试")
            if res.get("ratio") is not None:
                ok = res["ratio"] >= BASELINE_OK
                self.away(f"测了显卡本身（{name}，整个放在显卡里）：每秒 {res['write']:.0f} 字，该有约 {res['ideal']:.0f} 字——"
                          + ("显卡正常，大模型慢是因为放不下显卡" if ok else "显卡本身就慢，多半是驱动 / 省电模式的问题，换模型没用"))
        finally:
            self._end(began)
            self.stop()
            self.model = prev
            self.start(wait=True)
            self.tuning = False
            self.note = ""
        return res

    def checkup(self) -> dict:
        """速度体检的结论（大白话，设置页和“医生”看）：{"found": [发现了什么], "todo": [他能做的]}。"""
        found, todo = [], []
        g, v = self.gpu_mem or {}, self.vram or {}
        ours = [o for o in (g.get("others") or []) if o.get("ours")]
        others = [o for o in (g.get("others") or []) if not o.get("ours")]
        for o in ours:                        # 她自己开的朗读引擎：不是“别的程序”，关不关由他选的声音决定
            found.append(f"{o['name']} 占着显存 {o['gb']:g} GB：这是她自己的，选了本机朗读就一直开着，说话才接得快")
        if others:
            total = round(sum(o["gb"] for o in others), 1)
            found.append(f"别的程序占着显存约 {total:g} GB：" + "、".join(f"{o['name']} {o['gb']:g} GB" for o in others[:5]))
        elif v.get("total") and float(v["total"]) - float(v.get("free") or 0) >= 1.5:
            found.append(f"开模型时别的程序占了 {float(v['total']) - float(v['free']):.1f} GB 显存（是哪些程序只有 Windows 上能查）")
        free = self.ram_free_now() if self.ram_free_fn is not None else 0.0
        if free and free < RAM_SPARE * 2:
            top = [o for o in (g.get("ram_top") or []) if "她的模型" not in o["name"]][:5]
            found.append(f"内存只空着约 {free:g} GB（她的模型占的那部分已经算成空的）"
                         + ("：占得多的有 " + "、".join(f"{o['name']} {o['gb']:g} GB" for o in top) if top else "")
                         + ("；她的模型是映射进来的，加载时读过的整个文件也可能算在“已用”里" if self.profile and self.profile.mmap else "")
                         + "。内存紧时，模型放在内存里的那部分会被系统挤回硬盘、用到时再读，一会儿快一会儿慢")
        sp = self.spill_gb()
        if sp:
            found.append(f"模型有约 {sp:g} GB 被挤出了显卡（Windows 悄悄挪到共享内存里，慢好几倍）")
        elif g.get("own"):
            found.append(f"模型实际在显卡里 {g['own']['gb']:g} GB，没有被挤出去")
        if self._rec().get("device"):
            found.append(f"引擎原来把核显也用上了（模型分到核显上的部分很慢），已改成只用 {self._rec()['device']}")
        for d in self.vulkan:
            if d.get("used") and d.get("uma") and not self._rec().get("device"):
                found.append(f"引擎用到了核显 {d['name']}（很慢）")
            if d.get("used") and not d.get("uma") and not d.get("coopmat") and re.search(r"RX\s*[79]\d{3}", d["name"]):
                found.append(f"{d['name']} 的驱动（{d['driver']}）没有提供矩阵加速，读长提示会慢很多")
                todo.append("看一下 AMD 驱动是不是最新的（AMD Software 里“检查更新”），不是就更新：新驱动才给这块卡开矩阵加速")
        b = self._state.get("baseline") or {}
        if b.get("ratio") is not None:
            if b["ratio"] >= BASELINE_OK:
                found.append(f"显卡本身正常：放得进显卡的 {b['name']} 每秒 {b['write']:.0f} 字（该有约 {b['ideal']:.0f}）")
                p = self.placement or {}
                if float(p.get("cpu_gb") or 0) >= 1 and ours:
                    big = max(ours, key=lambda o: o["gb"])
                    todo.append(f"{big['name']}占着 {big['gb']:g} GB 显存，大模型就少放这么多进显卡。"
                                + "不用本机朗读（改用 Edge 朗读，不占显存）能全部让给大脑。在“设置 → 语音”里换，她会自己重新试")
                if float(p.get("cpu_gb") or 0) >= 1 and others:
                    todo.append(f"大模型有 {p['cpu_gb']:g} GB 放不进显卡、只能用 CPU 算，这是慢的主要原因；"
                                f"显存空出来时她会自己发现、重新试")
            else:
                found.append(f"显卡本身就慢：放得进显卡的 {b['name']} 每秒才 {b['write']:.0f} 字（该有约 {b['ideal']:.0f}），换哪个模型都一样")
                todo.append("更新 AMD 显卡驱动（Adrenalin，装最新的），重启电脑")
                todo.append("Windows 设置 → 电源：选“最佳性能”；AMD 驱动面板里不要开省电 / 静音模式")
        elif b.get("none"):
            found.append("电脑上没有整个放得进显卡的小模型，没法单独测显卡本身")
        elif b.get("error"):
            found.append(f"想用 {b.get('name')} 单独测显卡本身，没测成（{b['error']}），明天再试")
        elif self.model.get("path"):
            found.append("显卡本身正不正常还没测：你 5 分钟以上不跟她说话、别的都试完以后，她会开一个小模型测一次（一两分钟）")
        return {"found": found, "todo": list(dict.fromkeys(todo))}

    # ---------- 规则解决不了：自己想办法（brain_doctor.py） ----------
    def problem_now(self) -> str:
        """现在有没有规则管不了的问题（大白话；空 = 没有）。"""
        if self.status == FAILED and self.error:
            return f"本机大脑开不起来：{self.error}"
        if not self.model.get("path"):
            return ""
        if self.status == READY and self.too_slow() and self.trial_target() is None:
            real = self.speed_now() or {}
            return (f"太慢：写每秒 {real.get('write')} 个 token（读每秒 {real.get('read')}，一句平常的话约 {real.get('turn', 0):.0f} 秒），"
                    + (f"不到每秒 {USABLE:.0f}" if self.ability_first() else f"他大概只能等 {self.wait_ok():.0f} 秒")
                    + "；能换的模型都试过了 / 没有能力够的")
        if self.status == READY and self.tuned() and self.underperforming():
            lag = self.lag() or {}
            return (f"比该有的慢很多：按模型放的位置（{self._where()}），这台电脑每秒应该能写约 {lag.get('ideal')} 个 token，"
                    f"实际只有 {lag.get('real')}；能想到的设置都试过了")
        rec = self._rec()
        if int(rec.get("lean") or 0) >= 3 and time.time() - float(rec.get("oom_at") or 0) < 3600:
            return "显存不够：已经给别的程序留到最多（6 GB），一小时内还是报显存不够"
        if len([g for g in self.glitches if time.time() - g["at"] < 3600]) >= 3:
            return "回答不对劲：一小时内三次以上把上一句又说一遍（换了稳妥模式也没好）"
        return ""

    def _where(self) -> str:
        p = self.placement or {}
        if not p:
            return "不知道"
        bits = [f"显卡里 {p.get('gpu_gb', 0):g} GB", f"内存里 {p.get('cpu_gb', 0):g} GB"]
        if p.get("layers_all"):
            bits.append(f"{p.get('layers')}/{p.get('layers_all')} 层在显卡")
        if p.get("splits"):
            bits.append(f"计算拆成 {p['splits']} 段")
        return "，".join(bits)

    def _doctor_due(self, problem: str) -> bool:
        if self.advisor is None or not problem:
            return False
        sig = problem.split("：", 1)[0]
        past = self._state.get("doctor") or []
        day = [p for p in past if time.time() - float(p.get("at", 0)) < 86400]
        if len(day) >= DOCTOR_PER_DAY:
            return False
        return not any(p.get("sig") == sig and time.time() - float(p.get("at", 0)) < DOCTOR_GAP for p in past)

    def consult(self, problem: str) -> dict:
        """把情况写清楚交给 advisor，按它的判断一件件试（试了量、不好就撤回），结果记下来。"""
        from . import brain_doctor
        entry = {"at": time.time(), "sig": problem.split("：", 1)[0], "problem": problem[:200],
                 "diagnosis": "", "results": [], "tell_him": ""}
        self._state.setdefault("doctor", []).append(entry)
        self._state["doctor"] = self._state["doctor"][-10:]
        self._save_state()
        self.tuning = True
        began = self._begin("遇到规则解决不了的问题，自己在想办法", eta_s=300)
        try:
            self.note = "遇到规则解决不了的问题，自己在想办法"
            try:
                plan = brain_doctor.parse(self.advisor(brain_doctor.ask_prompt(self, problem)))
            except Exception as e:  # noqa: BLE001
                plan = {"diagnosis": "", "actions": [], "tell_him": ""}
                entry["results"].append(f"想办法时出错：{str(e)[:80]}")
            entry["diagnosis"], entry["tell_him"] = plan["diagnosis"], plan["tell_him"]
            for act in plan["actions"]:
                try:
                    entry["results"].append(self._apply(act))
                except Exception as e:  # noqa: BLE001
                    entry["results"].append(f"{act.get('do')} 出错：{str(e)[:80]}")
                self._save_state()
            self.advice = dict(entry)
            self._save_state()
            return entry
        finally:
            self._end(began)
            self.note = ""
            self.tuning = False

    def _apply(self, act: dict) -> str:
        """做一件 advisor 挑的事；都是能撤回的：试了量速度，比原来好才留下。返回一句结果。"""
        do = act.get("do")
        if do == "switch_model":
            want = str(Path(str(act.get("path") or ""))).lower()
            rows = rank_models(self.found, self.hw_now(), self.conf().exclude, self.why_bad, self.measured, **self.rule())
            row = next((r for r in rows if str(Path(r["path"])).lower() == want), None)
            if row is None or row["verdict"] in ("no", "bad", "excluded", "broken", "weak"):
                return f"没换：{Path(want).name or '?'} 不能用（{(row or {}).get('why') or '列表里没有'}）"
            if self.downgrade(row):
                return f"没换：{Path(want).name} 比现在这个弱得多，现在这个够快，不为了快把她换笨"
            if self.model.get("path") and str(Path(self.model["path"])).lower() == want:
                return "没换：就是现在这个"
            ok = self.try_model(row, urgent=True)
            return f"换成 {row.get('name') or Path(row['path']).name}" + ("：更快，留下了" if ok else "：没更快，换回来了")
        if do == "try_settings":
            if self.profile is None:
                return "没试：模型没开着"
            ch = {}
            if act.get("parallel") in (1, 2):
                ch["parallel"] = int(act["parallel"])
            if isinstance(act.get("vision"), bool):
                ch["vision"] = act["vision"] and bool(self.extras.get("mmproj"))
            if act.get("ubatch") in (256, 512, 1024, 2048, 4096):
                ch["ubatch"] = int(act["ubatch"])
            if isinstance(act.get("mtp"), bool):
                ch["mtp"] = act["mtp"] and self.can_mtp()
            if act.get("lean") in (0, 1, 2, 3):
                ch["lean"] = int(act["lean"])
            if act.get("kv") in ("q8_0", "f16"):
                ch["kv"] = act["kv"]
            if isinstance(act.get("fa"), bool):
                ch["fa"] = act["fa"]
            if isinstance(act.get("mm_cpu"), bool):
                ch["mm_cpu"] = act["mm_cpu"] and bool(self.caps().get("mmproj_offload"))
            prof = replace(self.profile, **ch)
            if prof == self.profile:
                return "没试：和现在的设置一样"
            return self._try_profile(prof)
        if do == "update_engine":
            if self.conf().engine:
                return "没下：引擎是他指定的"
            self.download_engine()
            return "开始下载最新的引擎（下好了他不在时换上）"
        return "这次先不改"

    def _try_profile(self, prof: Profile) -> str:
        base = self.profile
        # 拿同一种测法比：现在这种设置没测过就先测一次（真实聊天的速度和测速的提示长短不一样，不能直接比）
        before = next((r for r in reversed(self._rec().get("results") or [])
                       if r.get("profile") == asdict(base) and not r.get("failed") and r.get("turn")
                       and r.get("real") == BENCH_V), None)
        if before is None and self.status == READY:
            try:
                before = self.bench_real()
                self._rec().setdefault("results", []).append({"profile": asdict(base), **before})
            except Exception:  # noqa: BLE001
                before = None
        before = before or {}
        self.stop()
        self.start(wait=True, prof=prof)
        one = None
        if self.status == READY and self.profile == prof:
            try:
                one = self.bench_real()
                self._rec().setdefault("results", []).append({"profile": asdict(prof), **one})
            except Exception:  # noqa: BLE001
                one = None
        if one and (not before.get("turn") or one["turn"] < float(before["turn"]) * 0.9):
            self._rec()["best"] = asdict(prof)
            self._save_state()
            return f"试了“{prof.name()}”：一句约 {one['turn']:.0f} 秒（原来约 {before.get('turn', 0):.0f} 秒），留下了"
        self.stop()
        self.start(wait=True, prof=base)
        self._save_state()
        return f"试了“{prof.name()}”：" + (f"一句约 {one['turn']:.0f} 秒，没更快，改回去了" if one else "开不起来，改回去了")

    def away(self, what: str) -> None:
        """记一条“你不在时她做的”（设置页看；他回来能知道她试了什么、结果怎样）。"""
        log = self._state.setdefault("away", [])
        log.append({"at": time.time(), "what": what})
        del log[:-AWAY_KEEP]
        self._save_state()

    def _round_stale(self, rec: dict) -> str:
        """这个模型的设置该重新试一轮的原因（空 = 不用）。"""
        if not rec.get("done"):
            return ""
        if not any(r.get("real") == BENCH_V or r.get("real_failed") for r in rec.get("results") or []):
            return "上一轮只用短短一段测的，没按聊天的长度实测（短的会把 27B 测成每秒 35，实际 12）"
        if time.time() - float(rec["done"]) > RETUNE_DAYS * 86400:
            return f"上一轮是 {RETUNE_DAYS} 天前试的"
        v, then = (self.vram or {}).get("free"), rec.get("vram_free")
        if v is not None and then is not None and abs(float(v) - float(then)) >= RETUNE_VRAM:
            return f"空着的显存变了（上次 {float(then):g} GB，现在 {float(v):g} GB）"
        return ""

    def _new_round(self, rec: dict, why: str) -> None:
        rec.pop("done", None)
        rec["round"] = time.time()
        rec["vram_free"] = (self.vram or {}).get("free")
        self.away(f"重新试一轮设置：{why}")

    def tuned(self) -> bool:
        rec = (self._state.get("tune") or {}).get(self.tune_key()) or {}
        if not rec.get("done"):
            return False
        if self._round_stale(rec):
            return False
        if (self.underperforming() or self.too_slow()) and self.profile is not None:
            # 试完以后才发现比该有的慢很多：多出来的那几种（缓存不压缩、不用 flash attention……）还没试过就接着试
            since = float(rec.get("round") or 0)
            tried = {json.dumps(r.get("profile"), sort_keys=True) for r in rec.get("results", [])
                     if float(r.get("at") or 0) >= since}
            return all(json.dumps(asdict(p), sort_keys=True) in tried for p in self.tune_candidates(self.profile))
        return True

    # ---------- 看着它（server 的线程隔几秒调一次） ----------
    def tick(self) -> str:
        """开着设置就保持运行；UE 开着时让出显卡；别的程序占着模型时等它；意外退出就重开；他不在时试速度、换新引擎。"""
        c = self.conf()
        if self.closing:
            return self.status
        if not c.enabled:
            if self.proc is not None:
                self.stop()
            self.status, self.error, self.note = OFF, "", ""
            return self.status
        self._rescan_maybe()
        if self.tuning or self._preparing:
            return self.status
        heavy = self.heavy.running() if (self.heavy is not None and c.yield_to_heavy) else ""
        if heavy:
            self.idle_why = f"{heavy} 开着：模型让出了显卡，这时候没法试"
            if self.status != YIELDED:
                self.stop(YIELDED)
                self.error = f"{heavy} 开着"
            return self.status
        if self.status == YIELDED:
            self.status = OFF
        alive = self.proc is not None and self.proc.poll() is None
        if alive:
            fresh_log = self._new_log() if self.status == READY else ""
            if self.status == READY and isinstance(self.proc, strata.StrataProc):
                fresh_log += self._strata_live()
            if isinstance(self.proc, mag.MagProc) and self.status == STARTING and self.proc.stage and not self.tuning:
                self.note = self.proc.stage
            self._note_live(fresh_log)
            if self.status == READY and MEMORY_ERROR.search(fresh_log):
                self.out_of_memory("运行记录里有 ErrorOutOfDeviceMemory")
                return self.status
            if self.status == READY and self.gpu_mem_fn is not None and time.time() - self._gpu_at > GPU_CHECK_EVERY \
                    and not self.tuning:
                self._gpu_at = time.time()
                if self.background:
                    threading.Thread(target=self.gpu_check, daemon=True, name="brain-gpu").start()
                else:
                    self.gpu_check()
            if self.status == READY and not self.busy() and not self.tuning and self.too_slow():
                cand = self.trial_target()
                if cand is not None:                  # 实测没法用：不等他走开，现在就换个模型试
                    self._bg(lambda: self.try_model(cand, urgent=True))
                    return self.status
            if self.status == READY and not self.busy() and not self.tuning and self.advisor is not None:
                problem = self.problem_now()
                if self._doctor_due(problem):         # 规则管不了：自己想办法
                    self._bg(lambda: self.consult(problem))
                    return self.status
            if (self.status == READY and not self.busy() and not self.tuning and self.profile
                    and getattr(self, "_launched_np", 1) > self.want_parallel(self.profile)):
                self.note = "这个模型在这台电脑上慢：只开一路，聊天不和后台的事抢，读过的也不会被清掉"
                self.stop()
                self._restarts.clear()
                self._start_bg()
                return self.status
            if self.status == READY and not self._pending_fix and abs(self.voice_mib() - self._voice_mib) >= 512:
                more = self.voice_mib() > self._voice_mib
                self._pending_fix = ("给她的声音（本机朗读）让出显存" if more else "她不用本机朗读了，显存收回来") + "，重开一下"
            if self.status == READY and self._pending_fix and not self.busy():
                self.note = (self._pending_fix if "朗读" in self._pending_fix else f"刚才回答不对劲，{self._pending_fix}")
                self._pending_fix = ""
                self.stop()
                self._restarts.clear()
                self._start_bg()
                return self.status
            if self.status == READY and self._want_new_engine() and not self.job.get("running"):
                self._state["mtp_engine_at"] = time.time()
                self._save_state()
                self.download_engine()               # 模型带 MTP、引擎太老：下新的（下好了他不在时换上）
            if self.status == READY and not self.idle():
                gone = self.away_for() if self.away_for else None
                self.idle_why = ("她正在回答" if self.busy() else
                                 f"你 {gone / 60:.0f} 分钟前还在说话：离开 {TUNE_IDLE // 60} 分钟以上她才试（试的时候要重开模型）"
                                 if gone is not None else "")
            if self.status == READY and self.idle():
                if self._args_used and self.engine_path() and str(self.engine_path()) != self._args_used[0] \
                        and not self.busy():
                    self.restart()                   # 新引擎下好了：换上
                    return self.status
                self._idle_work()
            return self.status
        if self.status == STARTING and self.proc is not None:
            return self.status
        if self.status == FAILED and self.advisor is not None and not self.busy():
            problem = self.problem_now()
            if self._doctor_due(problem):             # 开不起来、规则都试过了：自己想办法
                self._bg(lambda: self.consult(problem))
                return self.status
        others = self.foreign()
        if others:                                   # LocModel 之类还开着：两个一起开显存不够，等它关
            names = "、".join(dict.fromkeys(f["app"] for f in others))
            self.status, self.error = WAITING, f"{names} 还开着（占着显卡），关掉它我就接手"
            if not self.model.get("path"):
                self.choose_model()                  # 顺便记下它用的模型和引擎，接手时直接用
            return self.status
        if self.status == FAILED and (self.job.get("running") or time.time() < self._retry_at):
            return self.status                      # 没准备好（没模型、下载中）：隔一分钟再看，不来回闪
        now = time.time()
        self._restarts = [t for t in self._restarts if now - t < 600]
        if self.status in (READY, FAILED) and self.started_at:
            if len(self._restarts) >= RESTART_LIMIT:
                if "反复" not in self.error:
                    self.status, self.error = FAILED, "反复退出，先不重开了（看下面的运行记录）"
                return self.status
            self._restarts.append(now)
        self._start_bg()
        return self.status

    def _want_new_engine(self) -> bool:
        """模型带 MTP，可现在的引擎不认 MTP（多半是借用的 LocModel 的旧引擎）：该自己下一个新的了（一天最多试一次）。"""
        if self.conf().engine or not self.conf().mtp or not self.has_mtp() or self.caps().get("mtp"):
            return False
        return time.time() - float(self._state.get("mtp_engine_at", 0)) > 86400

    def _start_bg(self) -> None:
        if not self.background:
            self.start()
            if self.status == FAILED:
                self._retry_at = time.time() + 60
            return
        self._preparing = True
        if self.status not in (STARTING,):
            self.status = PREPARING

        def run() -> None:
            try:
                self.start()
            finally:
                self._preparing = False
                if self.status == FAILED:
                    self._retry_at = time.time() + 60
        threading.Thread(target=run, daemon=True, name="brain-prepare").start()

    def _idle_work(self) -> None:
        """他不在：没试过速度就试；有更合适的模型没试过就试一下；引擎一周没查就查一下新版，下好了换上（换了引擎会再试一次速度）。"""
        self.idle_why = ""
        first, cli = self.strata_first()
        if first and cli is not None:
            self._bg(lambda: self.engine_trial(cli))   # 放不下 / 太慢的大 MoE：先用 Strata 试（它就是为这种模型做的）
            return
        if first and self.strata_due():
            self._job("engine", self.install_strata, wait=False)
            return
        # 比现在这个强、在 llama.cpp 上放不下 / 太慢的（12-07：Flash-Next 不再被当成“最好的”硬用以后，就是它）：
        # 也先用 Strata 试，别排在现在这个模型的一个个 llama.cpp 版本后面（那样又是一直轮不到）
        big = self.strata_trial_target(stronger=True)
        if big is not None:
            self._bg(lambda: self.strata_trial(big))
            return
        # 第三种引擎 Magnitude（12-07 他同意）：Flash-Next 这种显存 + 内存放不下的，专家放硬盘也快。Strata 试过了还不行的接着试它
        mfirst, mcli = self.mag_first()
        if mfirst and mcli is not None:
            self._bg(lambda: self.engine_trial(mcli))
            return
        if mfirst and self.mag_due():
            self._job("engine", self.install_magnitude, wait=False)
            return
        mbig = self.mag_trial_target(stronger=True)
        if mbig is not None:
            self._bg(lambda: self.mag_trial(mbig))
            return
        if mbig is None and self.mag_due() and self.mag_cli() is None:
            hw = self.hardware()
            room = float(hw.get("vram_gb") or 0) + float(hw.get("ram_gb") or 0) - 6
            if any(self.mag_can(str(f.get("path") or "")) and room > 0 and float(f.get("gb") or 0) > room for f in self.found):
                self._job("engine", self.install_magnitude, wait=False)   # 有放不下的大模型：先装上它（装好下一轮就试）
                return
        cand = self.trial_target()
        if cand is not None and self.too_slow():       # 现在这个慢得没法用：先换模型，别在它身上细调（一轮要好几分钟）
            self._bg(lambda: self.try_model(cand))
            return
        scr = self.engine_screen_target() if not self.tuned() else []
        if scr:
            self._bg(lambda: self.engine_screen(scr))   # 先把几个引擎各快测一次，慢的不再细测（省掉十几二十分钟一个）
            return
        if not self.tuned():
            self._bg(self.tune)
            return
        if self.exam_due():
            self._bg(self.run_exam)                    # 现在这个没考过：考一套题（强弱按实际考的，不光按参数估）
            return
        if cand is not None:
            self._bg(lambda: self.try_model(cand))
            return
        ex = self.exam_target()
        if ex is not None:
            self._bg(lambda: self.exam_trial(ex))      # 也许比现在这个聪明、还没考过的：开起来考一下
            return
        scr = self.engine_screen_target()
        if scr:
            self._bg(lambda: self.engine_screen(scr))
            return
        eng = self.engine_trial_target()
        if eng is not None:
            self._bg(lambda: self.engine_trial(eng))  # 这个模型换个引擎会不会更快（设置都按那个引擎重新试一轮）
            return
        if self.strata_due():
            self._job("engine", self.install_strata, wait=False)   # 另一种引擎（12-06 他：要能用多种引擎比哪个快）
            return
        pack = self.strata_pack_target()
        if pack is not None:
            self._job("model", lambda job: self.download_pack(job, pack), wait=False)   # Strata 格式的模型包（12-07 他同意试）
            return
        other = self.strata_trial_target()
        if other is not None:
            self._bg(lambda: self.strata_trial(other))   # 别的模型用 Strata 会不会快得能用（Flash-Next、Qwen4……）
            return
        if self.mag_due():
            self._job("engine", self.install_magnitude, wait=False)   # 第三种引擎（也比一比放得下的 Qwen4 这类）
            return
        mother = self.mag_trial_target()
        if mother is not None:
            self._bg(lambda: self.mag_trial(mother))
            return
        if self.alt_engine_due():
            self._state["alt_checked"] = time.time()
            self._save_state()

            def alt(job: dict) -> None:
                self._download_engine(job, alt=True)
                got = next((e for e in self.own_engines() if engine_kind(e)), None)
                if got:
                    self.away(f"下好了另一种引擎（{engine_label(got)}），他不在时每个模型都用它试一轮，哪个快用哪个")
            self._job("engine", alt, wait=False)
            return
        if self.baseline_due():
            if self.baseline_model() is not None:
                self._bg(self.baseline)                # 测一下显卡本身正不正常（一周一次，换了引擎再测）
                return
            self._state["baseline"] = {"engine": str(self.engine_path() or ""), "at": time.time(), "none": True}
            self._save_state()
        rec = self._rec()
        self.idle_why = ("现在这个模型的设置都试过了" + (f"（最快的是“{as_profile(rec['best']).name()}”）" if rec.get("best") else "")
                         + "，别的能力够的模型也都试过了，或者不会比现在的好；"
                         + f"{RETUNE_DAYS} 天后或者空着的显存变了（比如关了 UE）她会再试一轮")
        if self.conf().engine or self.job.get("running"):
            return
        if time.time() - float(self._state.get("engine_checked", 0)) > ENGINE_CHECK:
            self._state["engine_checked"] = time.time()
            self._save_state()
            before = self.engine_path()

            def update(job: dict) -> None:
                self._download_engine(job)
                if self.engine_path() != before:
                    self.away(f"下好了新的引擎（{self._engine_label()}），换上后会重新试速度")
                if self.engine_path() != before and self.idle():
                    self.restart()
            self._job("engine", update, wait=False)

    def _bg(self, fn: Callable[[], Any]) -> None:
        if not self.background:
            fn()
        else:
            self.tuning = True
            threading.Thread(target=fn, daemon=True, name="brain-tune").start()

    def _snapshot_history(self, name) -> tuple[dict, dict]:
        """每个模型真实聊天一句花在哪（读新内容 / 写字 / 别的、新读多少、接着用了多少、为什么重读），
        和你不在时试过的设置里各自最好的几种。键只用“文件名 @ 引擎版本”（不带路径）。"""
        from pathlib import PureWindowsPath

        def label(key: str) -> str:
            parts = key.split("|")
            eng = parts[-1] if len(parts) == 2 else (parts[2] if len(parts) > 2 else "")
            return f"{name(parts[0])} @ {PureWindowsPath(eng).parent.name if eng else '?'}"

        keep = ("chat_n", "chat_avg", "chat_plain", "chat_max", "chat_read_s", "chat_write_s", "chat_other_s",
                "chat_read_n", "chat_cache_n", "chat_write_n", "write", "read", "cold")
        live = {}
        for k, rec in list((self._state.get("live") or {}).items())[-8:]:
            if isinstance(rec, dict):
                live[label(k)] = {**{x: rec.get(x) for x in keep if rec.get(x) is not None},
                                  "rereads": (rec.get("rereads") or [])[-10:]}
        tune = {}
        for k, rec in list((self._state.get("tune") or {}).items())[-8:]:
            res = [r for r in (rec.get("results") or []) if isinstance(r, dict) and r.get("write")] if isinstance(rec, dict) else []
            res.sort(key=lambda r: -float(r.get("write") or 0))
            rows = []
            for r in res[:3]:
                try:
                    prof = as_profile(r.get("profile") or {}).name()
                except Exception:  # noqa: BLE001
                    prof = ""
                rows.append({"profile": prof, **{x: r.get(x) for x in ("read", "write", "turn", "gpu_gb", "cpu_gb")
                                                 if r.get(x) is not None}})
            if rows:
                tune[label(k)] = {"tried": len(rec.get("results") or []), "best": rows}
        return live, tune

    def snapshot(self) -> tuple[dict, str]:
        """发到云端的“本机大脑现在怎么样”（diagnostics.snapshot，开发者自己看，不用他截设置页）：
        电脑、谁占着显存和内存、模型放在哪、试过的设置和速度、真实聊天一句多久、找到的模型。
        不带文件路径（只要文件名）、不带运行记录。返回 (数据, 判断“变了没有”的摘要)。"""
        i = self.info()
        from pathlib import PureWindowsPath
        name = lambda p: PureWindowsPath(str(p)).name if p else ""       # noqa: E731 — Windows 路径的反斜杠也认
        model = dict(i.get("model") or {})
        model["path"] = name(model.get("path"))
        g = i.get("gpu_mem") or {}
        gpu = {"others": [{"name": o.get("name"), "gb": o.get("gb"), "ours": bool(o.get("ours"))}
                          for o in (g.get("others") or [])][:8],
               "own_gb": (g.get("own") or {}).get("gb"),
               "ram_top": [{"name": o.get("name"), "gb": o.get("gb")} for o in (g.get("ram_top") or [])][:8]}
        models = [{k: m.get(k) for k in ("name", "gb", "quant", "total", "active", "lookup", "mtp", "measured", "turn", "speed",
                                         "verdict", "why", "ability", "exam", "skill", "skill_src", "using", "unsure")}
                  for m in (i.get("models") or [])][:15]
        plan = i.get("plan") or {}
        engine = i.get("engine") or ""
        data = {"enabled": bool(i["conf"].get("enabled")), "status": i.get("status"), "error": i.get("error") or "",
                "note": i.get("note") or "", "hardware": i.get("hardware") or {}, "ram_free": i.get("ram_free"),
                "vram": i.get("vram"), "vulkan": [{k: d.get(k) for k in ("name", "driver", "uma", "coopmat", "used")}
                                                 for d in self.vulkan][:4],
                "engine": name(engine), "engine_dir": PureWindowsPath(engine).parent.name if engine else "",
                "engine_build": i.get("engine_build"), "model": model, "vision": i.get("vision"), "lora": i.get("lora") or None,
                "lora_bad": i.get("lora_bad") or None,
                "has_mtp": i.get("has_mtp"), "profile": i.get("profile_name"), "lean": i.get("lean"),
                "placement": i.get("placement"), "gpu": gpu, "speed": self.speed_now() if self.model else None,
                "chat_turns": i.get("chat_turns"), "prompt_max": i.get("prompt_max"), "prompt_shape": i.get("prompt_shape"), "ctx_floor": i.get("ctx_floor"), "wait_ok": i.get("wait_ok"), "patience_s": i.get("patience_s"), "prefer": i.get("prefer"), "too_slow": i.get("too_slow"),
                "lag": i.get("lag"), "under": i.get("under"), "tuned": i.get("tuned"), "tuning": i.get("tuning"),
                "doing": i.get("doing"), "done_last": i.get("done_last"),
                "results": [{k: r.get(k) for k in ("name", "read", "write", "turn", "turn_work", "gpu_gb", "cpu_gb", "real", "depth")}
                            | {"profile": (r.get("profile") or {})}
                            for r in (i.get("results") or [])][:12],
                "checkup": i.get("checkup"), "baseline": self._state.get("baseline") or None,
                "glitches": i.get("glitches"), "idle_why": i.get("idle_why") or "", "models": models,
                "args": [a if not re.search(r"[\\/]", str(a)) else name(a) for a in (i.get("args") or [])]}
        data["work"] = self._state.get("work") or None
        data["live"], data["tune"] = self._snapshot_history(name)
        data["engines"] = {
            "for": {name(p): {"engine": engine_label(r.get("engine")), "write": r.get("write"), "turn": r.get("turn")}
                    | ({k: r[k] for k in ("screen", "quick") if r.get(k) is not None})   # screen：快筛选的（还没有实测数）
                    for p, r in list((self._state.get("engine_for") or {}).items())[-8:] if isinstance(r, dict)},
            "trials": {f"{name(k.split('|')[0])} @ {engine_label(k.split('|', 1)[1])}":
                       {x: (_no_paths(t.get(x))[:160] if x == "why" else t.get(x))
                        for x in ("done", "failed", "write", "turn", "n", "screened_out", "quick", "why")
                        if t.get(x) is not None}
                       for k, t in list((self._state.get("engine_trials") or {}).items())[-12:] if "|" in k},
            "kind": self._state.get("engine_kind") or "", "have": [engine_label(e) for e in self.own_engines()][:6],
            "tune_now": self._tune_now(),
            "strata": {k: (_no_paths(v) if k in ("error", "last") else v) for k, v in (self._state.get("strata") or {}).items()
                       if k in ("version", "error", "last", "checked", "hf_ok", "packs")},
            "magnitude": {**{k: (_no_paths(v) if k in ("error", "last", "waiting") else v)
                             for k, v in (self._state.get("magnitude") or {}).items()
                             if k in ("version", "error", "last", "checked", "waiting", "desktop")},
                          **({"stage": self.proc.stage, "ready": self.proc.ready, "ctx": self.proc.ctx_used,
                              "mtp": self.proc.mtp_used, "reused": self.proc.launcher is None}
                             if isinstance(self.proc, mag.MagProc) else {})},
            "calib": self.calib() if self.model else None,
            "screen": {f"{name(k.split('|')[0])} @ {engine_label(k.split('|', 1)[1])}":
                       {x: t.get(x) for x in ("write", "turn", "failed") if t.get(x) is not None}
                       for k, t in list((self._state.get("engine_screen") or {}).items())[-12:] if "|" in k}}
        # 能力考试的成绩（brain_exam）和还要试的（search_plan）：云端看她比模型强弱、找最优解是不是快了
        data["exams"] = {name(k.rpartition("|")[0]): {x: r.get(x) for x in ("right", "n", "valid", "v", "wrong", "engine", "at")}
                         for k, r in list((self._state.get("exam") or {}).items())[-12:] if isinstance(r, dict)}
        data["plan"] = plan or None
        data["scan"] = dict(self.scan_info) or None      # 找模型：找到几个、几秒、超没超时（models 空的时候看原因）
        data = _strip_paths(data)          # 别处带出来的完整路径（比如 baseline 里的引擎位置）也只留文件名
        p = data["placement"] or {}
        key = json.dumps([data["enabled"], data["status"], data["error"], model.get("path"), data["profile"],
                          round(float(p.get("gpu_gb") or 0)), round(float(p.get("cpu_gb") or 0)), data["tuned"],
                          len(data["results"]), len(models), round(float(data["ram_free"] or 0) / 2),
                          sum(int(v.get("chat_n") or 0) for v in data["live"].values()) // 5], ensure_ascii=False)
        return data, key

    def info(self) -> dict:
        c = self.conf()
        engine = self.engine_path()
        rec = ((self._state.get("tune") or {}).get(self.tune_key()) or {}) if self.model else {}
        hw = self._hw or (self.hardware_fn() if self.hardware_fn else {})
        return {"conf": c.dump(), "status": self.status, "status_text": STATUS_TEXT.get(self.status, self.status),
                "error": self.error, "note": self.note, "url": self.url, "alias": ALIAS,
                "engine": str(engine) if engine else "", "engine_build": _build_no(engine) if engine else 0,
                "engine_label": engine_label(engine) if engine else "",
                "model": {**{k: self.model.get(k) for k in ("path", "name", "gb", "mtp", "experts", "source")
                             if self.model.get(k) is not None}, **self.quant_info()},
                "vision": bool(self.profile and self.profile.vision and self.extras.get("mmproj")),
                "mmproj": self.extras.get("mmproj", ""),
                "lora": Path(self.lora_now()).name if self.model and self.lora_now() else "",
                "lora_bad": (self._state.get("lora_bad") or {}).get(str(self.model.get("path") or "")) if self.model else None,
                "can_mtp": self.can_mtp() if self.model else False,
                "has_mtp": self.has_mtp() if self.model else False,
                "mtp_reason": self.mtp_reason(), "switched": self.switched, "memory": self.memory_note,
                "lean": int(rec.get("lean") or 0), "vram": self.vram or None,
                "too_slow": self.too_slow(),
                "chat_turns": self.chat_turns() if self.model else None,
                "work": list(self.work()), "work_learned": self.work() != WORK,
                "measured_turn": (self.measured(self.model["path"]) or {}).get("turn") if self.model.get("path") else None,
                "slow": self.slow_info() if self.model and self.too_slow() else None,
                "leftover": self.leftover, "idle_why": self.idle_why,
                "away": list((self._state.get("away") or [])[-8:]), "machine": self.machine(), "short": self.short_label() if self.model else "", "placement": self.placement or None, "ram_free": self.ram_free_now() if self.model else 0, "lag": self.lag() if self.model else None,
                "under": self.underperforming() if self.model else False,
                "checkup": self.checkup() if self.model else None, "gpu_mem": self.gpu_mem or None,
                "prompt_max": self.prompt_max(), "prompt_shape": (self._state.get("prompt_max") or {}).get("shape"), "ctx_floor": self.ctx_floor() if self.model else 0,
                "wait_ok": round(self.wait_ok()), "patience_s": round(self.patience()), "prefer": c.prefer, "advice": self.advice or ((self._state.get("doctor") or [None])[-1]),
                "selftest": self.selftest or None, "slot": self.slot_info(), "days": self.speed_days(),   # 聊天存档（brain_slot.py）存了几次、读回几次
                "safe": bool(rec.get("safe")), "broken": rec.get("broken", ""),
                "glitches": len([g for g in self.glitches if time.time() - g["at"] < 86400]),
                "offload": bool(self.model and hw and hw.get("vram_gb")
                                and float(self.model.get("gb") or 0) > float(hw["vram_gb"]) - 1.5),
                "profile": asdict(self.profile) if self.profile else None,
                "profile_name": self.profile.name() if self.profile else "",
                "tuning": self.tuning, "tuned": bool(rec.get("done")),
                # turn_work：按他们聊天一句的真实量（work）算要几秒——她挑设置就按这个（不是按写多快）
                "results": [{**r, "turn_work": round(self._turn_of(r), 1)} for r in rec.get("results", []) if not r.get("failed")],
                "work_now": list(self.work()),
                "doing": self.doing_info(), "done_last": self.done_last,
                # 页面三个大数没有试过的记录时也和顶栏一样（12-07 他：顶栏 15.1，页面写“还没测过”）
                "speed_now": self.speed_now() if self.model else None,
                "speed_src": ("live" if self.live(str(self.model.get("path") or "")) else "real") if self.model and self.speed_now() else "",
                "hardware": {k: hw.get(k) for k in ("gpu", "vram_gb", "ram_gb")} if hw else {},
                "recommend": recommend(hw) if hw and not self.model else None,
                "job": dict(self.job), "found": len(self.found), "models": self.models(), "log": self.log_tail(20), "args": self._args_used,
                "plan": self.search_plan() if self.model else None}


def _size(p) -> int:
    try:
        return Path(p).stat().st_size if p else 0
    except OSError:
        return 0


def _mtime(p: Path | None) -> int:
    try:
        return int(Path(p).stat().st_mtime) if p else 0
    except OSError:
        return 0


def _same_path(a: str, b: str) -> bool:
    """同一个文件（Windows 上不分大小写、\\ 和 / 一样）。"""
    if a == b:
        return True
    norm = lambda x: os.path.normpath(str(x).replace("\\", "/")).replace("\\", "/").lower()   # noqa: E731
    return bool(a and b) and norm(a) == norm(b)


def _rec_time(rec) -> float:
    if not isinstance(rec, dict):
        return 0.0
    ats = [float(r.get("at") or 0) for r in rec.get("results") or [] if isinstance(r, dict)]
    return max([float(rec.get("done") or 0), float(rec.get("round") or 0)] + ats)


def _no_paths(v):
    """发到云端的出错原因里不带他电脑上的路径（只留文件名）。"""
    if isinstance(v, dict):
        return {k: _no_paths(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_no_paths(x) for x in v]
    if isinstance(v, str):
        return re.sub(r"(?:[A-Za-z]:)?(?:[\\/][^\\/\s'\"<>|]+){2,}", lambda m: Path(m.group(0).replace("\\", "/")).name, v)
    return v


def _app_name(exe: str) -> str:
    low = exe.lower().replace("\\", "/")
    for key, name in (("locmodel", "LocModel"), ("lm studio", "LM Studio"), ("lmstudio", "LM Studio"),
                      ("ollama", "Ollama"), ("jan", "Jan"), ("koboldcpp", "KoboldCpp"), ("lemonade", "Lemonade"), ("strata", "Strata"),
                      ("magnitude", "Magnitude")):
        if key in low:
            return name
    return Path(exe.replace("\\", "/")).name or "别的模型程序"


__all__ = ["LocalBrain", "BrainConf", "Profile", "ALIAS", "PORT", "scan_ggufs", "default_roots", "find_server",
           "read_gguf", "sidecars", "pick_model", "recommend", "parse_devices", "parse_caps", "parse_cmdline"]

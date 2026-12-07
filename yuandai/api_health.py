"""每个模型接口（服务 + 模型）用得怎么样：每次问都记一笔成没成、为什么没成、花了多久；
据此（1）用白话说清楚为什么老失败、怎么办；（2）刚失败过、短时间内肯定还会失败的，先跳过换别的，不白等；
（3）“免费额度体检”：把他注册过的免费接口挨个试一次，总结每个能干什么、限制是什么、最近成功率多少，
并给出后台 / 备用怎么排（routing.py 的两栏）。

为什么免费接口老失败（2026-11 查的各家说明 + 常见报错，数字以各家后台为准）：
- 免费档的次数很少：Gemini 免费档 Flash 每天约 20 次（Flash-Lite 约 500 次），OpenRouter 的 :free 模型每天 50 次。
  她自己过日子、整理记忆一天要问几十上百次，早上就用完了，之后一整天都是 429。
- 免费档每分钟允许的字数很少（Groq 很多模型约 6000 token/分钟），她一次请求带着人设、记忆、最近的对话，常常比这还大 → 413。
- 很多免费模型不会用工具（OpenRouter 上的不少免费模型），她查东西、记事都要用工具 → 400/404。
- 地区：Gemini、Groq、OpenAI 不对中国大陆开放（Gemini 连香港节点也不行），不走代理就连不上或 400/403。
- 智谱 GLM-4.x-Flash 免费，但同一时间只能问一个；她同时有两件事要问时，第二个会被限流。

记录存在 data/api_health.json（只记最近的，最多每个模型 60 次）；本机模型不记（本机大脑有自己的一套，local_brain.py）。
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

KEEP = 60                # 每个模型最多记最近多少次
WEEK = 7 * 86400

# 种类 → (几个字, 为什么, 怎么办)
KINDS: dict[str, tuple[str, str, str]] = {
    "key": ("Key 不对", "Key 不对、填错了或者已经失效。", "去这家的网站重新复制一个 Key，粘贴到 设置 → 模型服务 里。"),
    "denied": ("没有权限", "这个 Key 没有用这个模型的权限（有的模型要实名、要充值过、或者要单独申请）。",
               "换一个这家免费开放的模型，或者去这家网站看看这个模型要什么条件。"),
    "region": ("地区不支持", "这家不对你所在的地区开放，从国内直接连会被拒。",
               "要开代理，而且节点不能选香港或中国大陆（Gemini 连香港节点都不行）。"),
    "ip": ("IP 不让用", "这家不接受你这边出去的 IP（IP_NOT_ALLOWED）。",
           "两种可能：① 建 Key 时填了 IP 白名单 / IP 限制，去这家网站的 API Keys 里编辑这个 Key，把 IP 限制清空（或者新建一个不设限制的）；"
           "② 这家不接受国内的 IP：开着 Clash 之类的代理就行，远黛会自己换成走代理再试；开着代理还这样，换个节点（别选香港、中国大陆）。"),
    "balance": ("没额度了", "账户里没钱了，或者送的免费额度用完 / 过期了。", "要么充值，要么别再用它（她会自动跳过）。"),
    "daily": ("今天的次数用完了", "今天的免费次数用完了，免费档一天能问的次数很少。", "到时间自动恢复；用完的这段时间她先换别的。"),
    "rate": ("限流", "问得太快被限速了：免费档每分钟能问的次数、能用的字数，或者同时能问几个都很少。",
             "她会隔一会儿再用它，这期间先换别的；常这样就别把它放在常用的位置。"),
    "too_big": ("一次的话太长", "她一次要带的东西（人设、记忆、最近的对话）超过了这个模型一次（或每分钟）能收的量。",
                "这个只适合小事（短的整理、摘要），陪你聊天用不了。"),
    "no_tools": ("不会用工具", "这个模型不会用工具，可她查东西、记事、做事都靠工具。", "只能用来纯聊天、整理记忆这种不用工具的事。"),
    "model_gone": ("模型名不对 / 下架了", "模型名不对，或者这家已经把这个模型下架了（免费模型下架得很勤）。",
                   "在设置里重新选一个模型。"),
    "net": ("连不上", "连不上这家的服务器：网络断了、代理没开，或者代理连不上它。", "国外的服务要开代理；国内的检查一下网络。"),
    "timeout": ("超时", "等了很久没有回：对方太忙，或者网络太慢。", "偶尔一次不用管；常这样就换一家。"),
    "server": ("对方出错", "对方服务器出错了，不是你这边的问题。", "一般过一会儿就好。"),
    "filter": ("被审核拦了", "这次说的内容被对方的内容审核拦下来了（国内的服务审核比较严）。",
               "不是坏了；她会换别的模型说这句。"),
    "other": ("出错", "出了别的错（原始信息在下面）。", "常这样的话把原始信息发给我看看。"),
}
# 几乎每次都会再错、等也没用的：跳过，直到 Key / 模型换了，或者隔几个小时再试一次（也许对方改了）
STICKY = {"key", "denied", "balance", "model_gone"}

# 对方按来的 IP 拒绝（12-02 他用 TokenRouter：403 IP_NOT_ALLOWED）：换一条路（直连 ↔ 代理）再试一次
IP_WORDS = ("ip_not_allowed", "ip not allowed", "ip is not allowed", "ip address is not allowed", "ip_forbidden",
            "ip whitelist", "ip allowlist", "not in whitelist", "not in the whitelist", "ip白名单", "ip 白名单", "ip受限",
            "ip 受限", "不在令牌允许")


def blocked_by_place(text: str) -> bool:
    """对方是按你出去的 IP / 所在地区拒绝的（换条路可能就好）。"""
    t = (text or "").lower()
    return any(w in t for w in IP_WORDS) or any(w in t for w in _PATTERNS[0][1])


_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("region", ("location is not supported", "unsupported_country", "not available in your region", "region, or territory",
                "user location", "unsupported region", "not supported in your region")),
    ("ip", IP_WORDS),
    ("balance", ("返回 402", "insufficient balance", "insufficient_balance", "insufficient credits", "insufficient_quota",
                 "余额不足", "欠费", "arrearage", "exceeded_current_quota", "account balance", "\"1113\"", "freetieronly",
                 "free tier of the model has been exhausted", "credit balance", "payment required")),
    ("daily", ("perday", "per day", "per-day", "free-models-per-day", "requests per day", "tokens per day", "(rpd)",
               "(tpd)", "daily limit", "daily quota", "每日", "今日")),
    ("too_big", ("返回 413", "request too large", "context length", "context_length", "maximum context", "too many tokens",
                 "reduce the length", "prompt is too long", "input is too long", "超过最大长度", "超出最大长度",
                 "input length", "max_tokens", "exceed_context_size", "available context size")),
    ("no_tools", ("support tool", "support tools", "supports tool", "tool use", "tool_choice", "tools is not supported",
                  "function calling", "does not support function", "tool calling")),
    ("key", ("返回 401", "invalid api key", "invalid_api_key", "incorrect api key", "api key not valid", "api_key_invalid",
             "authentication", "unauthorized", "令牌", "身份验证", "apikey")),
    ("model_gone", ("model_not_found", "does not exist", "model not found", "no such model", "decommissioned",
                    "deprecated", "模型不存在", "no endpoints found", "is not a valid model", "unknown model", "返回 404")),
    ("filter", ("content_filter", "data_inspection_failed", "敏感", "\"1301\"", "safety", "inappropriate")),
    ("rate", ("返回 429", "rate limit", "rate_limit", "ratelimit", "too many requests", "并发", "\"1302\"", "\"1305\"",
              "throttl", "resource_exhausted", "访问量过大", "请求过于频繁")),
    ("denied", ("返回 403", "permission", "forbidden", "not allowed", "无权")),
]


def classify(text: str) -> str:
    """一次失败的错误信息 → 种类（KINDS 的键）。"""
    t = (text or "").lower()
    if any(w in t for w in ("connecterror", "connectionerror", "proxyerror", "getaddrinfo", "name or service",
                            "connection refused")) or ("连不上模型服务" in t and "timeout" not in t):
        return "net"
    if "timeout" in t or "没有任何输出" in t or "timed out" in t:
        return "timeout"
    if "写到一半连接断了" in t:
        return "net"
    for kind, words in _PATTERNS:
        if any(w in t for w in words):
            if kind == "no_tools" and not any(f"返回 {c}" in t for c in (400, 404, 422)):
                continue
            if kind == "daily" and not any(f"返回 {c}" in t for c in (429, 403, 400)):
                continue
            if kind == "model_gone" and "返回 404" not in t and "返回 400" not in t:
                continue
            return kind
    if any(f"返回 {c}" in t for c in (500, 502, 503, 504, 529)):
        return "server"
    return "other"


def is_api_error(text: str) -> bool:
    """这个异常是不是接口本身出的错（他点了停、回调里出的错不算）。"""
    return any(w in (text or "") for w in ("模型接口返回", "连不上模型服务", "写到一半连接断了", "没有返回 choices"))


# ---------------------------------------------------------------- 各家免费档（2026-11 查的，可能会变）
def free_note(base_url: str, model: str) -> dict:
    """→ {"free": "free" 免费 / "tier" 免费档（有限额）/ "paid" 收费 / "" 不知道, "note": 白话, "per_day": 每天大约几次（0 = 不限 / 不知道）,
    "reset": "utc0" / "pt0"（每天几点重置）}"""
    host = (urlparse(base_url or "").hostname or "").lower()
    m = (model or "").lower()
    name = m.rsplit("/", 1)[-1]
    if "openrouter" in host:
        if m.endswith(":free"):
            return {"free": "tier", "per_day": 50, "reset": "utc0",
                    "note": "OpenRouter 的免费模型：每分钟 20 次、每天 50 次（账户充过 10 美元以后每天 1000 次），北京时间早上 8 点重置；"
                            "不少免费模型不会用工具，而且经常下架。"}
        return {"free": "paid", "per_day": 0, "note": "OpenRouter 上不带 :free 的都要花钱（从充值里扣）。"}
    if "generativelanguage" in host or "gemini" in host:
        if "pro" in name and "flash" not in name:
            return {"free": "paid", "per_day": 0, "note": "Gemini 的 Pro 模型免费档没有额度，要绑卡开通付费才能用。"}
        lite = "lite" in name
        return {"free": "tier", "per_day": 500 if lite else 20, "reset": "pt0",
                "note": ("Gemini 免费档：" + ("Flash-Lite 每分钟约 15 次、每天约 500 次" if lite else
                                               "Flash 每分钟约 5 次、每天只有约 20 次")
                         + "，北京时间下午 3–4 点重置；国内要开代理，节点不能选香港或大陆。")}
    if "groq" in host:
        return {"free": "tier", "per_day": 1000, "reset": "utc0",
                "note": "Groq 免费档：很快，但每分钟能用的字数很少（很多模型约 6000 token），她一次请求常常比这还大会被拒；国内要开代理。"}
    if "bigmodel" in host:
        if re.search(r"glm-[\d.]+v?-flash(?!x)", name):
            return {"free": "free", "per_day": 0,
                    "note": "智谱的 Flash 模型长期免费，但同一时间只能问一个（她同时有两件事时第二个会被限流）；国内直连。"}
        return {"free": "paid", "per_day": 0, "note": "智谱除了 Flash 都要花钱（新账户送的体验额度用完就要充值）。"}
    if "siliconflow" in host:
        if not m.startswith("pro/") and re.search(r"(?<![\d.a])(0\.5|1\.5|[1-9])(\.\d)?b(\b|-)", name):
            return {"free": "free", "per_day": 0,
                    "note": "硅基流动 9B 以下的小模型免费（限流约每分钟 1000 次、5 万 token），国内直连；能力偏弱，适合后台的小事，陪你聊天不够。"}
        return {"free": "paid", "per_day": 0, "note": "硅基流动的大模型要花钱（新账户送的额度用完就要充值）。"}
    if "kilo" in host:
        if m.endswith(":free") or FREE_NAME.search(m):
            return {"free": "tier", "per_day": 0,
                    "note": "Kilo Gateway 的免费模型：不用注册、不用 Key，按 IP 限次数（大约每小时 200 次）；国外的服务，可能要开代理。"}
        return {"free": "paid", "per_day": 0, "note": "Kilo 上不是免费的模型要注册、充值才能用。"}
    if "nvidia.com" in host:
        return {"free": "tier", "per_day": 0,
                "note": "NVIDIA NIM：注册就送免费开发者额度（每分钟约 40 次，以 build.nvidia.com 为准），国内可能要开代理。"}
    if "modelscope" in host:
        return {"free": "tier", "per_day": 0,
                "note": "魔搭 ModelScope：实名绑定阿里云以后每天有一批免费次数（以魔搭页面为准），国内直连；热门模型常常排队、限流。"}
    if "dashscope" in host:
        return {"free": "tier", "per_day": 0,
                "note": "通义千问：新账户每个模型送一笔免费额度，有效期几个月，用完或过期以后就开始扣费（开了“免费额度用完即停”的会直接报错）。"}
    if "moonshot" in host:
        return {"free": "paid", "per_day": 0, "note": "Kimi：只送一小笔体验金，用完要充值；没充过值时每分钟能问的次数很少。"}
    if "deepseek" in host:
        return {"free": "paid", "per_day": 0, "note": "DeepSeek 不免费，但很便宜（非高峰时段还半价）。"}
    if "openai.com" in host:
        return {"free": "paid", "per_day": 0, "note": "OpenAI 要花钱，而且国内要开代理、节点不能选香港或大陆。"}
    # 中转 / 聚合接口（他云端 12-02 用的：free/qwen-3.8-max、deepseek/…-1017-free）：名字里带 free 的是那家标成免费的
    if FREE_NAME.search(m):
        return {"free": "free", "per_day": 0, "note": "名字里带 free：这家标成免费的模型（每天能用多少以那家为准，常常限流、下架得勤）。"}
    return {"free": "", "per_day": 0, "note": ""}


def free_of(base_url: str, model: dict) -> str:
    """模型列表里的一项（server._model_info）免不免费：列表里给了价格的按价格，没给的按 free_note。
    价格是 0 但那家有每天的次数限制的（OpenRouter 的 :free）算“免费档”。"""
    note = free_note(base_url, str(model.get("id") or ""))
    free = {"free": "free", "paid": "paid"}.get(model.get("price", ""), "") or note["free"]
    if model.get("price") == "free" and note["free"] == "tier":
        free = "tier"
    return free


FREE_NAME = re.compile(r"(^|[/:_\-.])free([/:_\-.]|$)")


def _next_reset(reset: str, now: float) -> float:
    """每天的免费次数什么时候恢复：utc0 = UTC 零点（北京时间早上 8 点）；pt0 = 太平洋时间零点（约 UTC 8 点）。"""
    day = 86400
    base = (now // day) * day + (8 * 3600 if reset == "pt0" else 0)
    return base if base > now + 60 else base + day


def _fmt_wait(s: float) -> str:
    if s < 90:
        return f"{max(int(s), 1)} 秒"
    if s < 5400:
        return f"{round(s / 60)} 分钟"
    return f"{s / 3600:.0f} 小时"


def key_of(base_url: str, model: str) -> str:
    return f"{(base_url or '').rstrip('/')}|{model or ''}"


def fingerprint(api_key: str) -> str:
    return hashlib.sha1((api_key or "").encode()).hexdigest()[:8] if api_key else ""


# 后面还有别的模型可以换：被限流时别在这一个上等着重试，直接换（models.py 读）
_spare = contextvars.ContextVar("yuandai_spare_ready", default=False)


def spare_ready() -> bool:
    return _spare.get()


def with_spare(ready: bool, fn):
    tok = _spare.set(ready)
    try:
        return fn()
    finally:
        _spare.reset(tok)


class Health:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        self.data: dict[str, dict] = raw.get("models", {}) if isinstance(raw, dict) else {}
        self.check: dict = raw.get("check", {}) if isinstance(raw, dict) else {}

    # ------------------------------------------------------------ 记
    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"models": self.data, "check": self.check}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def record(self, base_url: str, model: str, ok: bool, error: str = "", ms: float = 0, chars: int = 0,
               tools: bool = False, retry_after: float | None = None, api_key: str = "", now: float | None = None,
               probe: bool = False, served: str = "", ttft: float = 0, tps: float = 0) -> dict:
        """served：这次实际答话的模型（magpie 的 X-Magpie-Model）；ttft：发出去到第一个字多少毫秒；tps：每秒写多少 token。"""
        now = time.time() if now is None else now
        k = key_of(base_url, model)
        with self._lock:
            rec = self.data.setdefault(k, {"base_url": (base_url or "").rstrip("/"), "model": model, "log": []})
            fp = fingerprint(api_key)
            if fp and rec.get("fp") and rec["fp"] != fp:          # 换了 Key：以前因为 Key 的毛病记下的不算了
                rec.pop("cool", None)
                rec.pop("sticky", None)
            if fp:
                rec["fp"] = fp
            row: dict[str, Any] = {"t": round(now, 1), "ok": bool(ok), "ms": int(ms), "n": int(chars)}
            if tools:
                row["tools"] = True
            if probe:
                row["probe"] = True
            if ttft:
                row["ttft"] = int(ttft)
            if tps:
                row["tps"] = round(float(tps), 1)
            if served and served != model:
                row["by"] = served[:120]
                # 一组模型（group/…）里最近都是谁在答：能力分按它们算（router/rank.py）。只留答得最多的 12 个
                seen = rec.setdefault("served", {})
                one = seen.setdefault(served[:120], {"n": 0})
                one["n"], one["t"] = int(one.get("n") or 0) + 1, round(now, 1)
                if len(seen) > 12:
                    for gone in sorted(seen, key=lambda x: (seen[x].get("n") or 0, seen[x].get("t") or 0))[:len(seen) - 12]:
                        seen.pop(gone, None)
            if ok:
                rec.pop("cool", None)
                rec.pop("sticky", None)
                rec["fails"] = 0
                if chars and chars >= int(rec.get("too_big") or 0) > 0:
                    rec.pop("too_big", None)               # 这么长的也成了：以前的“太长”不算了
                rec["max_ok"] = max(int(rec.get("max_ok") or 0), int(chars))
                if tools:
                    rec["tools"] = True
            else:
                kind = classify(error)
                row["kind"] = kind
                row["err"] = (error or "")[:300]
                prev = rec.get("last_kind")
                rec["fails"] = int(rec.get("fails") or 0) + 1 if prev == kind else 1
                rec["last_kind"] = kind
                n = rec["fails"]
                note = free_note(base_url, model)
                until = 0.0
                if kind in STICKY:
                    rec["sticky"] = kind
                    until = now + 6 * 3600
                elif kind in ("region", "ip"):
                    until = now + 1800
                elif kind == "daily":
                    # 服务说的“多少秒后再试”常常是按每分钟算的，对每天的次数不准：短于一小时的不信
                    until = (now + retry_after) if retry_after and retry_after > 3600 else (
                        _next_reset(note.get("reset", ""), now) if note.get("reset") else now + 3 * 3600)
                elif kind == "rate":
                    until = now + (retry_after if retry_after else min(60 * 2 ** (n - 1), 600))
                elif kind in ("net", "timeout"):
                    until = now + min(60 * 2 ** (n - 1), 1800)
                elif kind == "server":
                    until = now + min(30 * 2 ** (n - 1), 600)
                elif kind == "too_big" and chars:
                    rec["too_big"] = min(int(rec.get("too_big") or chars), int(chars))
                    rec["too_big_at"] = now
                elif kind == "no_tools":
                    rec["tools"] = False
                    rec["no_tools_at"] = now
                if until:
                    rec["cool"] = {"until": round(until, 1), "kind": kind}
            rec["log"] = (rec.get("log") or [])[-(KEEP - 1):] + [row]
            self._save()
            return dict(rec)

    # ------------------------------------------------------------ 跳不跳过
    def judge(self, base_url: str, model: str, good: bool, now: float | None = None) -> None:
        """检查员（或他自己）判过这个模型做的事对不对：做得不对的多了，能力分往下走（router/rank.py）。
        只记最近的：每满 40 次两个数各减半，旧的慢慢不算。"""
        if not model:
            return
        with self._lock:
            rec = self.data.setdefault(key_of(base_url, model),
                                       {"base_url": (base_url or "").rstrip("/"), "model": model, "log": []})
            j = rec.setdefault("judged", {"good": 0, "bad": 0})
            j["good" if good else "bad"] = int(j.get("good" if good else "bad") or 0) + 1
            if j["good"] + j["bad"] >= 40:
                j["good"], j["bad"] = j["good"] // 2, j["bad"] // 2
            j["t"] = round(time.time() if now is None else now, 1)
            self._save()

    def skip_reason(self, base_url: str, model: str, chars: int = 0, tools: bool = False, api_key: str = "",
                    now: float | None = None) -> str:
        """这次先别用它的原因（白话）；空 = 可以用。只看确定短时间内还会错的：刚限流、今天用完、Key 不对、太长、不会工具。"""
        now = time.time() if now is None else now
        rec = self.data.get(key_of(base_url, model))
        if not rec:
            return ""
        fp = fingerprint(api_key)
        cool = rec.get("cool") or {}
        if cool and float(cool.get("until") or 0) > now and not (cool.get("kind") in STICKY and fp and rec.get("fp")
                                                                   and fp != rec["fp"]):
            kind = cool.get("kind", "other")
            word = KINDS.get(kind, KINDS["other"])[0]
            return f"{word}，约 {_fmt_wait(float(cool['until']) - now)}后再试"
        big = int(rec.get("too_big") or 0)
        if big and chars >= big * 0.9 and now - float(rec.get("too_big_at") or 0) < 86400:
            return "一次的话太长，它收不下"
        if tools and rec.get("tools") is False and now - float(rec.get("no_tools_at") or 0) < 86400:
            return "不会用工具"
        return ""

    # ------------------------------------------------------------ 总结
    def summary(self, now: float | None = None, names: dict[str, str] | None = None,
                roles: dict[str, list[str]] | None = None, demand: dict | None = None) -> dict:
        """每个用过的接口：最近 7 天问了几次、成了几次、平均多久、失败主要是什么原因（白话）、现在能不能用、适合干什么。
        names：base_url → 服务名；roles：key_of → 在哪几栏（日常 / 后台 …）；demand：她一天大约要问多少次（按用途）。"""
        now = time.time() if now is None else now
        out = []
        with self._lock:
            items = [dict(v, key=k) for k, v in self.data.items()]
        for rec in items:
            log = [r for r in rec.get("log") or [] if now - float(r.get("t") or 0) < WEEK]
            calls, oks = len(log), sum(1 for r in log if r.get("ok"))
            ms = [r["ms"] for r in log if r.get("ok") and r.get("ms")]
            kinds: dict[str, int] = {}
            for r in log:
                if not r.get("ok"):
                    kinds[r.get("kind", "other")] = kinds.get(r.get("kind", "other"), 0) + 1
            last_fail = next((r for r in reversed(log) if not r.get("ok")), None)
            last_ok = next((r for r in reversed(log) if r.get("ok")), None)
            note = free_note(rec.get("base_url", ""), rec.get("model", ""))
            skip = self.skip_reason(rec.get("base_url", ""), rec.get("model", ""), now=now)
            top = max(kinds, key=kinds.get) if kinds else ""
            rate = oks / calls if calls else None
            if not calls:
                verdict = "还没用过"
            elif rec.get("sticky"):
                verdict = "用不了"
            elif skip:
                verdict = "暂时用不了"
            elif rate is not None and rate >= 0.85:
                verdict = "好用"
            elif rate is not None and rate >= 0.5:
                verdict = "时好时坏"
            else:
                verdict = "老失败"
            good = _good_for(rec, note, verdict, demand or {})
            why = ""
            if top:
                word, reason, fix = KINDS.get(top, KINDS["other"])
                why = f"失败 {sum(kinds.values())} 次，大多是「{word}」：{reason}{fix}"
            out.append({
                "key": rec["key"], "base_url": rec.get("base_url", ""), "model": rec.get("model", ""),
                "provider": (names or {}).get(rec.get("base_url", ""), "") or (urlparse(rec.get("base_url", "")).hostname or ""),
                "calls": calls, "ok": oks, "rate": None if rate is None else round(rate, 2),
                "avg_s": round(sum(ms) / len(ms) / 1000, 1) if ms else None,
                "kinds": {KINDS.get(k, KINDS["other"])[0]: v for k, v in sorted(kinds.items(), key=lambda x: -x[1])},
                "why": why, "skip": skip, "verdict": verdict, "good_for": good,
                "tools": rec.get("tools"), "max_ok_chars": int(rec.get("max_ok") or 0),
                "too_big_chars": int(rec.get("too_big") or 0),
                "free": note["free"], "note": note["note"], "per_day": note.get("per_day", 0),
                "last_ok": last_ok["t"] if last_ok else None,
                "last_fail": None if not last_fail else {"t": last_fail["t"], "kind": KINDS.get(last_fail.get("kind", "other"),
                                                                                                 KINDS["other"])[0],
                                                          "raw": last_fail.get("err", "")[:200]},
                "roles": (roles or {}).get(rec["key"], []),
                **_strength(rec, log),
            })
        order = {"好用": 0, "时好时坏": 1, "还没用过": 2, "暂时用不了": 3, "老失败": 4, "用不了": 5}
        out.sort(key=lambda x: (order.get(x["verdict"], 9), -(x["rate"] or 0), x["avg_s"] or 99))
        return {"models": out, "headline": _headline(out, demand or {}), "check": self.check}


def _strength(rec: dict, log: list[dict]) -> dict:
    """几档、几分（router/rank.py）；一组模型最近实际是谁在答；第一个字平均多久。"""
    from .router import rank
    model = rec.get("model", "")
    served = sorted((rec.get("served") or {}).items(), key=lambda kv: -int(kv[1].get("n") or 0))[:5]
    tt = [r["ttft"] for r in log if r.get("ok") and r.get("ttft")]
    return {"tier": rank.tier(rec, model), "score": rank.score(rec, model),
            "served": [{"model": k, "n": int(v.get("n") or 0)} for k, v in served],
            "ttft_s": round(sum(tt) / len(tt) / 1000, 1) if tt else None,
            "judged": {k: int((rec.get("judged") or {}).get(k) or 0) for k in ("good", "bad")}}


def _good_for(rec: dict, note: dict, verdict: str, demand: dict) -> str:
    if verdict == "用不了":
        return "现在用不了"
    big, tools = int(rec.get("too_big") or 0), rec.get("tools")
    per_day = int(note.get("per_day") or 0)
    need = int(demand.get("background") or 0)
    if big and big < 20000:
        return "只能做短的小事（她聊天的请求太长，它收不下）"
    if tools is False:
        return "不用工具的事：整理记忆、摘要（做事、查东西不行）"
    if per_day and need and per_day < need:
        return f"偶尔顶一下（一天只有约 {per_day} 次，她后台一天要问约 {need} 次，放后台不够用）"
    if note.get("free") in ("free", "tier"):
        return "后台的事 / 备用"
    if note.get("free") == "paid":
        return "要花钱：聊天、复杂的事"
    return "都可以"


def _headline(models: list[dict], demand: dict) -> str:
    """一句话总结：主要是哪几个、为什么失败。"""
    bad = [m for m in models if m["calls"] and (m["rate"] or 0) < 0.85 and m["why"]]
    if not models:
        return "还没有记录：她用过接口以后这里会写每个用得怎么样；也可以点“体检一下”马上试一遍。"
    if not bad:
        return "最近 7 天用过的接口都正常。"
    parts = []
    for m in bad[:4]:
        top = next(iter(m["kinds"]), "出错")
        parts.append(f"{m['provider']} 的 {m['model']}：{m['calls']} 次里失败 {m['calls'] - m['ok']} 次，大多是「{top}」")
    need = int(demand.get("background") or 0)
    tail = f"（她后台的事一天大约要问 {need} 次，一天只有几十次的免费档不够放后台。）" if need else ""
    return "；".join(parts) + "。" + tail


# ---------------------------------------------------------------- 体检：挑哪些模型试
_PREFER = ("deepseek", "qwen3", "qwen", "glm", "kimi", "llama-3.3", "llama", "gemma", "mistral", "gpt-oss")


def candidates(base: str, models: list[str], limit: int = 3) -> list[str]:
    """一家服务（地址）的模型列表里，挑几个免费的去试（OpenRouter 的 :free、Gemini 的 Flash、智谱的 Flash、硅基流动 9B 以下……）。
    只送一笔体验额度的（通义千问）不挑：试了也看不出还剩多少，平时用的会照样记。"""
    gemini = "generativelanguage" in (base or "")
    picked = []
    for m in models:
        low = m.lower()
        if any(w in low for w in ("embed", "rerank", "tts", "whisper", "image", "audio", "vision-preview", "guard",
                                  "ocr", "asr", "speech", "kolors", "flux", "-vl", "vl-", "omni", "search")):
            continue
        note = free_note(base, m)
        if note["free"] == "free" or (note["free"] == "tier" and "dashscope" not in (base or "")):
            picked.append(m)

    def rank(m: str) -> tuple:
        low = m.lower()
        pref = next((i for i, w in enumerate(_PREFER) if w in low), len(_PREFER))
        return ("lite" not in low if gemini else False, pref, "preview" in low, low)
    return sorted(dict.fromkeys(picked), key=rank)[:limit]


def arrange(summary: list[dict]) -> dict:
    """按体检和平时的记录排后台 / 备用：免费的、会用工具、收得下她的请求、最近成功率高的在前；
    后台和备用尽量不在同一家（一家出问题不至于两个都不能用）。→ {"background": item|None, "spare": item|None, "why": 白话}"""
    ok = [m for m in summary if m["free"] in ("free", "tier") and m["verdict"] in ("好用", "时好时坏")
          and m.get("tools") is not False and not (m.get("too_big_chars") and m["too_big_chars"] < 20000)]

    def score(m: dict) -> tuple:
        small_cap = 1 if m.get("per_day") and m["per_day"] < 300 else 0     # 一天几十次的放后台很快用完
        return (small_cap, -(m["rate"] or 0), m["avg_s"] or 99)
    ok.sort(key=score)
    bg = ok[0] if ok else None
    spare = next((m for m in ok[1:] if bg and m["base_url"] != bg["base_url"]), None) or (ok[1] if len(ok) > 1 else None)
    if not bg:
        why = "没有找到能稳定用的免费接口。"
    else:
        why = f"后台用 {bg['provider']} 的 {bg['model']}（成功率 {round((bg['rate'] or 0) * 100)}%）"
        why += f"，备用 {spare['provider']} 的 {spare['model']}。" if spare else "，没有第二个能稳定用的可以当备用。"
    return {"background": bg, "spare": spare, "why": why}


_HEALTH: Health | None = None


def set_health(h: Health | None) -> None:
    global _HEALTH
    _HEALTH = h


def get_health() -> Health | None:
    return _HEALTH

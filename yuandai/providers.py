"""常见模型服务的预设，以及用户自己添加的自定义接口。

预设只是“填好地址”的快捷方式，不是限制：任何 OpenAI 兼容接口都可以添加成自定义接口，
而且可以添加多个（每个有自己的名字、地址和 Key），互不覆盖。
每个服务的 Key 存在 .env 里各自的变量名下，切换服务时不会互相覆盖。
模型名不在这里写死（各家更新很快），连接后从服务的模型列表里选。
本机程序的默认地址来自各项目自己的文档（2026-11 核对）；LocModel 的地址来自用户实际使用。
本机地址一律写 127.0.0.1 而不是 localhost：Windows 上 localhost 会先试 IPv6（::1），
只监听 IPv4 的程序要等约 2 秒才连上，“查找本机程序”会误判为没开。
"""
from __future__ import annotations

import secrets
from urllib.parse import urlparse


def _local(pid: str, name: str, base_url: str) -> dict:
    return {"id": pid, "name": f"{name}（本机）", "base_url": base_url, "key_env": f"{pid.upper()}_API_KEY",
            "needs_key": False, "default_model": "", "key_url": "", "group": "local"}


PROVIDERS: list[dict] = [
    # magpie（github.com/yetone/magpie）：他在里面加了很多家的 API 和免费额度，远黛只连它一个（gateway：本机网关，不用 Key、
    # 不是本机模型；查找本机程序时也找它）。各家的 Key、额度用完换下一个、免费模型都由 magpie 管
    {"id": "magpie", "name": "magpie（管着你加的所有 API）", "base_url": "http://127.0.0.1:3425/v1",
     "key_env": "MAGPIE_API_KEY", "needs_key": False, "default_model": "", "key_url": "https://usemagpie.ai/zh/",
     "group": "cloud", "gateway": True},
    {"id": "deepseek", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1",
     "key_env": "DEEPSEEK_API_KEY", "needs_key": True, "default_model": "deepseek-flash",
     "key_url": "https://platform.deepseek.com/api_keys", "group": "cloud",
     "usage_url": "https://platform.deepseek.com/usage"},
    {"id": "gemini", "name": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "key_env": "GEMINI_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://aistudio.google.com/apikey", "group": "cloud",
     "usage_url": "https://aistudio.google.com/usage"},
    {"id": "openrouter", "name": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
     "key_env": "OPENROUTER_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://openrouter.ai/keys", "group": "cloud",
     "usage_url": "https://openrouter.ai/activity"},
    {"id": "siliconflow", "name": "硅基流动 SiliconFlow", "base_url": "https://api.siliconflow.cn/v1",
     "key_env": "SILICONFLOW_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://cloud.siliconflow.cn/account/ak", "group": "cloud",
     "usage_url": "https://cloud.siliconflow.cn/bills"},
    {"id": "dashscope", "name": "通义千问 DashScope", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "key_env": "DASHSCOPE_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://bailian.console.aliyun.com/", "group": "cloud",
     "usage_url": "https://billing-cost.console.aliyun.com/"},
    {"id": "moonshot", "name": "Kimi（Moonshot）", "base_url": "https://api.moonshot.cn/v1",
     "key_env": "MOONSHOT_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://platform.moonshot.cn/console/api-keys", "group": "cloud",
     "usage_url": "https://platform.moonshot.cn/console/info"},
    {"id": "zhipu", "name": "智谱 GLM", "base_url": "https://open.bigmodel.cn/api/paas/v4",
     "key_env": "ZHIPU_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://open.bigmodel.cn/usercenter/apikeys", "group": "cloud",
     "usage_url": "https://open.bigmodel.cn/usercenter/apikeys"},
    {"id": "groq", "name": "Groq", "base_url": "https://api.groq.com/openai/v1",
     "key_env": "GROQ_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://console.groq.com/keys", "group": "cloud",
     "usage_url": "https://console.groq.com/dashboard/usage"},
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1",
     "key_env": "OPENAI_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://platform.openai.com/api-keys", "group": "cloud",
     "usage_url": "https://platform.openai.com/usage"},
    # 远黛自己运行的本机大脑（local_brain.py）：设置 → 本机大脑 里选模型文件、开起来
    {**_local("yuandai", "远黛自己运行", "http://127.0.0.1:8091/v1"), "name": "远黛自己运行（本机大脑）",
     "default_model": "yuandai-brain"},
    _local("ollama", "Ollama", "http://127.0.0.1:11434/v1"),
    _local("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1"),
    _local("lemonade", "Lemonade", "http://127.0.0.1:13305/api/v1"),
    _local("llamacpp", "llama.cpp / LocalAI", "http://127.0.0.1:8080/v1"),
    _local("jan", "Jan", "http://127.0.0.1:1337/v1"),
    _local("koboldcpp", "KoboldCpp", "http://127.0.0.1:5001/v1"),
    _local("textgen", "text-generation-webui", "http://127.0.0.1:5000/v1"),
    _local("gpt4all", "GPT4All", "http://127.0.0.1:4891/v1"),
    _local("vllm", "vLLM", "http://127.0.0.1:8000/v1"),
    _local("xinference", "Xinference", "http://127.0.0.1:9997/v1"),
    _local("locmodel", "LocModel", "http://127.0.0.1:8686/v1"),
    # “添加自定义接口”：保存时会变成一个新的自定义接口（有自己的 id、名字和 Key 变量）
    {"id": "custom", "name": "自定义接口", "base_url": "",
     "key_env": "YUANDAI_API_KEY", "needs_key": False, "default_model": "",
     "key_url": "", "group": "custom"},
]

_BY_ID = {p["id"]: p for p in PROVIDERS}
NEW_CUSTOM = "custom"


def clean_customs(raw: object) -> list[dict]:
    """从设置文件里读出的自定义接口列表（坏掉的条目直接忽略）。"""
    out: list[dict] = []
    seen: set[str] = set()
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        pid, url = str(c.get("id") or ""), str(c.get("base_url") or "").rstrip("/")
        if not pid.startswith("c-") or pid in seen or not url:
            continue
        seen.add(pid)
        out.append({"id": pid, "name": str(c.get("name") or default_name(url))[:40], "base_url": url,
                    "key_env": str(c.get("key_env") or key_env_for_new(pid)), "needs_key": False,
                    "default_model": "", "key_url": "", "group": "custom", "user": True})
    return out


def all_providers(customs: list[dict] | None = None) -> list[dict]:
    """预设 + 用户添加的自定义接口（自定义接口排在“添加自定义接口”前面）。"""
    return PROVIDERS[:-1] + list(customs or []) + PROVIDERS[-1:]


def get_provider(provider_id: str, customs: list[dict] | None = None) -> dict | None:
    for c in customs or []:
        if c["id"] == provider_id:
            return c
    return _BY_ID.get(provider_id)


def guess_provider(base_url: str, customs: list[dict] | None = None) -> str:
    """根据地址猜是哪个服务（用于 config.yaml 里手写的设置）。"""
    def norm(u: str) -> str:
        return (u or "").rstrip("/").replace("://localhost:", "://127.0.0.1:")

    url = norm(base_url)
    for p in list(customs or []) + PROVIDERS:
        if p["base_url"] and norm(p["base_url"]) == url:
            return p["id"]
    return NEW_CUSTOM


def default_name(base_url: str) -> str:
    u = urlparse(base_url)
    host = u.hostname or base_url
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
        return f"本机接口 :{u.port}" if u.port else "本机接口"
    return host.removeprefix("api.").removeprefix("www.")


def new_custom_id() -> str:
    return "c-" + secrets.token_hex(3)


def key_env_for_new(pid: str) -> str:
    return "YUANDAI_KEY_" + pid.removeprefix("c-").upper()


def migrate_legacy_custom(local: dict) -> bool:
    """旧版只能有一个“自定义接口”（id 为 custom，Key 在 YUANDAI_API_KEY）。
    把它（以及“最近使用”里的旧自定义地址）转成新的自定义接口条目，Key 变量不变，所以 Key 继续有效。
    返回是否改动了 local。"""
    customs = clean_customs(local.get("custom_providers"))
    by_url = {c["base_url"]: c for c in customs}
    changed = False
    model = local.get("model") if isinstance(local.get("model"), dict) else {}

    def entry_for(url: str, key_env: str) -> dict:
        nonlocal changed
        url = url.rstrip("/")
        if url not in by_url:
            pid = new_custom_id()
            by_url[url] = {"id": pid, "name": default_name(url), "base_url": url, "key_env": key_env}
            customs.append(by_url[url])
            changed = True
        return by_url[url]

    if local.get("provider") == NEW_CUSTOM and model.get("base_url"):
        local["provider"] = entry_for(model["base_url"], model.get("api_key_env") or "YUANDAI_API_KEY")["id"]
        changed = True
    for r in local.get("recent") or []:
        if isinstance(r, dict) and r.get("provider") == NEW_CUSTOM and r.get("base_url"):
            r["provider"] = entry_for(r["base_url"], "YUANDAI_API_KEY")["id"]
            changed = True
    if changed:
        local["custom_providers"] = [{k: c[k] for k in ("id", "name", "base_url", "key_env")} for c in customs]
    return changed


def pick_cloud_fallback(local: dict, customs: list[dict] | None = None, env: dict | None = None) -> dict | None:
    """本机模型关掉时，挑一个能直接用的云端默认模型：

    优先他“最近用过”里最近一次的云端（用过了才挑它）；挑不出：按快捷顺序挑第一个填了 Key 且自己带默认模型的云端。
    挑不出来返回 None（不乱切）。返回 {"provider","base_url","model","api_key_env","name"}。"""
    import os as _os

    def _usable(item: dict) -> bool:
        g = str(item.get("group") or "")
        if g == "local" or item.get("id") in ("yuandai", "local"):      # 本机自己，和关掉要切走的东西一样
            return False
        envd = _os.environ if env is None else env
        if item.get("needs_key"):
            key_env = item.get("key_env") or ""
            return bool(key_env) and bool(str(envd.get(key_env) or "").strip())
        return True                                                     # 网关免 Key（needs_key=False）直接可用

    # 1) 最近用过的里面，倒序找第一个能用的云端
    recent = local.get("recent") if isinstance(local.get("recent"), list) else []
    for r in reversed(recent):
        if not isinstance(r, dict):
            continue
        pid = str(r.get("provider") or "")
        if pid == "yuandai":                                          # 本机大脑，不要
            continue
        p = next((x for x in (customs or PROVIDERS) if x.get("id") == pid), None)
        if p is None:                                                  # 可能是已删掉的自定义：有它的地址就按地址能不能用判断
            continue
        if not _usable(p):
            continue
        base = str(r.get("base_url") or p.get("base_url") or "")
        model = str(r.get("model") or p.get("default_model") or "")
        if not model:
            continue
        return {"provider": pid, "base_url": base, "model": model,
                "api_key_env": p.get("key_env") or "", "name": p.get("name") or pid}

    # 2) 按顺序挑第一个 填了 Key 且 有默认模型的云端（例如 DeepSeek → deepseek-flash）
    for p in (customs or PROVIDERS):
        if str(p.get("group") or "") == "local" or p.get("id") in ("yuandai", "local"):
            continue
        if not p.get("default_model") or not _usable(p):
            continue
        return {"provider": p.get("id"), "base_url": str(p.get("base_url") or ""), "model": p.get("default_model"),
                "api_key_env": p.get("key_env") or "", "name": p.get("name") or str(p.get("id"))}
    return None


def apply_cloud_fallback(local: dict, customs: list[dict] | None = None, env: dict | None = None,
                         remember=None, *, alias: str = "yuandai-brain", base_url: str = "",
                         current_provider: str = "") -> dict | None:
    """本机大脑关掉时：如果他日常在用的还是 yuandai-brain，落回一个云端默认（就地改 local 并返回落回了哪家；
    remember(local, provider, base_url, model) 由调用方传（例如“最近使用”）；本来就不用本机、或挑不出来云端时返回 None，不乱改。"""
    m = local.get("model") if isinstance(local.get("model"), dict) else {}
    using = ((local.get("provider") or current_provider) == "yuandai" or (m.get("model") or "") == alias
             or (base_url and (m.get("base_url") or "").rstrip("/") == str(base_url).rstrip("/")))
    if not using:
        return None
    pick = pick_cloud_fallback(local, customs, env)
    if not pick:
        return None
    local["provider"] = pick["provider"]
    local.pop("main_group", None)                  # 换成单个模型：不再用组（和 /api/switch 一致）
    local["model"] = {**m, "base_url": pick["base_url"], "model": pick["model"], "api_key_env": pick["api_key_env"]}
    if remember:
        remember(local, pick["provider"], pick["base_url"], pick["model"])
    return pick

"""常见模型服务的预设，供网页界面一键选择。

这里只是“填好地址”的快捷方式，不是限制：任何 OpenAI 兼容接口都可以选“自定义”接入。
每个服务的 Key 存在 .env 里各自的变量名下，切换服务时不会互相覆盖。
模型名不在这里写死（各家更新很快），连接后从服务的模型列表里选。
"""
from __future__ import annotations

PROVIDERS: list[dict] = [
    {"id": "deepseek", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1",
     "key_env": "DEEPSEEK_API_KEY", "needs_key": True, "default_model": "deepseek-chat",
     "key_url": "https://platform.deepseek.com/api_keys", "group": "cloud"},
    {"id": "gemini", "name": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "key_env": "GEMINI_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://aistudio.google.com/apikey", "group": "cloud"},
    {"id": "openrouter", "name": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
     "key_env": "OPENROUTER_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://openrouter.ai/keys", "group": "cloud"},
    {"id": "siliconflow", "name": "硅基流动 SiliconFlow", "base_url": "https://api.siliconflow.cn/v1",
     "key_env": "SILICONFLOW_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://cloud.siliconflow.cn/account/ak", "group": "cloud"},
    {"id": "dashscope", "name": "通义千问 DashScope", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "key_env": "DASHSCOPE_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://bailian.console.aliyun.com/", "group": "cloud"},
    {"id": "moonshot", "name": "Kimi（Moonshot）", "base_url": "https://api.moonshot.cn/v1",
     "key_env": "MOONSHOT_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://platform.moonshot.cn/console/api-keys", "group": "cloud"},
    {"id": "zhipu", "name": "智谱 GLM", "base_url": "https://open.bigmodel.cn/api/paas/v4",
     "key_env": "ZHIPU_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://open.bigmodel.cn/usercenter/apikeys", "group": "cloud"},
    {"id": "groq", "name": "Groq", "base_url": "https://api.groq.com/openai/v1",
     "key_env": "GROQ_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://console.groq.com/keys", "group": "cloud"},
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1",
     "key_env": "OPENAI_API_KEY", "needs_key": True, "default_model": "",
     "key_url": "https://platform.openai.com/api-keys", "group": "cloud"},
    {"id": "ollama", "name": "Ollama（本机）", "base_url": "http://localhost:11434/v1",
     "key_env": "OLLAMA_API_KEY", "needs_key": False, "default_model": "",
     "key_url": "", "group": "local"},
    {"id": "lmstudio", "name": "LM Studio（本机）", "base_url": "http://localhost:1234/v1",
     "key_env": "LMSTUDIO_API_KEY", "needs_key": False, "default_model": "",
     "key_url": "", "group": "local"},
    {"id": "custom", "name": "自定义接口", "base_url": "",
     "key_env": "YUANDAI_API_KEY", "needs_key": False, "default_model": "",
     "key_url": "", "group": "custom"},
]

_BY_ID = {p["id"]: p for p in PROVIDERS}


def get_provider(provider_id: str) -> dict | None:
    return _BY_ID.get(provider_id)


def guess_provider(base_url: str) -> str:
    """根据地址猜是哪个预设（用于 config.yaml 里手写的设置）。"""
    url = (base_url or "").rstrip("/")
    for p in PROVIDERS:
        if p["base_url"] and p["base_url"].rstrip("/") == url:
            return p["id"]
    return "custom"

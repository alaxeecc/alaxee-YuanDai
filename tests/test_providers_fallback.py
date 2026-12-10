"""本机大脑关掉时：顶栏还指向 yuandai-brain 的话，自动落回云端默认（2026-12-09 他定的）。"""
from yuandai.providers import pick_cloud_fallback


LOCAL = {"group": "local"}
CLOUDS = {
    "deepseek": {"id": "deepseek", "group": "cloud", "base_url": "https://api.deepseek.com/v1", "key_env": "DEEPSEEK_API_KEY",
                 "needs_key": True, "default_model": "deepseek-flash", "name": "DeepSeek"},
    "openrouter": {"id": "openrouter", "group": "cloud", "base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY",
                   "needs_key": True, "default_model": "", "name": "OpenRouter"},
    "siliconflow": {"id": "siliconflow", "group": "cloud", "base_url": "https://api.siliconflow.cn/v1", "key_env": "SILICONFLOW_API_KEY",
                    "needs_key": True, "default_model": "", "name": "硅基流动"},
}

MAKER = lambda: [
    {"id": "yuandai", "group": "local", "base_url": "http://127.0.0.1:8091/v1", "key_env": "YUANDAI_API_KEY", "needs_key": False,
     "default_model": "yuandai-brain"},
    CLOUDS["deepseek"], CLOUDS["openrouter"], CLOUDS["siliconflow"],
    {"id": "custom", "group": "custom", "base_url": "", "key_env": "YUANDAI_API_KEY", "needs_key": False,
     "default_model": "", "name": "自定义接口"},
]


def _env(**kw):
    return kw


def test_recent_cloud_wins_over_unused_default():
    p = pick_cloud_fallback({"recent": [
        {"provider": "yuandai", "base_url": "http://127.0.0.1:8091/v1", "model": "yuandai-brain"},
        {"provider": "siliconflow", "base_url": "https://api.siliconflow.cn/v1", "model": "Qwen/Qwen3-32B"},
    ]}, customs=MAKER(), env=_env(SILICONFLOW_API_KEY="sk-x"))
    assert p and p["provider"] == "siliconflow" and p["model"] == "Qwen/Qwen3-32B"


def test_recent_cloud_without_key_is_skipped():
    p = pick_cloud_fallback({"recent": [
        {"provider": "openrouter", "base_url": "https://openrouter.ai/api/v1", "model": "free/model"},
    ]}, customs=MAKER(), env=_env(DEEPSEEK_API_KEY="sk-d"))  # openrouter 没有 Key；deepseek 有
    # 没有 recent 可用 → 退而求其次：按 PROVIDERS 顺序挑第一个填了 Key 的且有默认模型
    assert p and p["provider"] == "deepseek" and p["api_key_env"] == "DEEPSEEK_API_KEY"


def test_first_keyed_cloud_with_a_default_is_used_when_no_recent():
    p = pick_cloud_fallback({"recent": []}, customs=MAKER(), env=_env(DEEPSEEK_API_KEY="sk-d"))
    assert p == {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1",
                 "model": "deepseek-flash", "api_key_env": "DEEPSEEK_API_KEY", "name": "DeepSeek"}


def test_nothing_usable_returns_none_instead_of_guessing():
    # 一个云端都没填 Key、也没有网关：不乱切，让他自己去顶栏选
    assert pick_cloud_fallback({"recent": []}, customs=MAKER(), env=_env()) is None

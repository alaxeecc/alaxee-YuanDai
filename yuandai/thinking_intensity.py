"""通用思考强度的意图和端点能力注册表。

强度是远黛的内部请求意图。只有注册表明确知道 endpoint + model 支持的
请求参数时才会注入参数。未知组合保留接口默认行为，并在状态里说明没有
可验证的通用强度能力。
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


LEVELS = ("quick", "standard", "deep")
LEVEL_LABELS = {"quick": "快速", "standard": "标准", "deep": "深度"}
DEFAULT_LEVEL = "standard"

# 这些意图只用于内部决定请求上下文，不能覆盖用户保存的档位。
INTENTS = {
    "chat": "quick",
    "task": "standard",
    "verification": "deep",
    "background": "quick",
}


@dataclass(frozen=True)
class Capability:
    name: str
    levels: tuple[str, ...]
    params: dict[str, dict]


@dataclass(frozen=True)
class Resolution:
    requested: str
    effective: str | None
    supported: tuple[str, ...]
    params: dict
    capability: str | None
    fallback: bool
    reason: str

    def to_dict(self) -> dict:
        return {
            "requested": self.requested,
            "effective": self.effective,
            "supported": list(self.supported),
            "params": dict(self.params),
            "capability": self.capability,
            "fallback": self.fallback,
            "reason": self.reason,
        }


_CAPABILITIES: tuple[tuple[str, tuple[str, ...], Capability], ...] = (
    (
        "api.openai.com/v1",
        ("o1", "o3", "o3-mini", "o4-mini", "gpt-5", "gpt-5-mini", "gpt-5-nano"),
        Capability(
            "openai.reasoning_effort",
            LEVELS,
            {level: {"reasoning_effort": value} for level, value in
             zip(LEVELS, ("low", "medium", "high"))},
        ),
    ),
    (
        "openrouter.ai/api/v1",
        ("openai/o1", "openai/o3", "openai/o3-mini", "openai/o4-mini", "openai/gpt-5"),
        Capability(
            "openrouter.openai.reasoning_effort",
            LEVELS,
            {level: {"reasoning_effort": value} for level, value in
             zip(LEVELS, ("low", "medium", "high"))},
        ),
    ),
    (
        "127.0.0.1:8080/v1",
        ("yuandai-brain",),
        Capability(
            "llama.cpp.thinking_budget",
            LEVELS,
            {
                # 是否启用本机思考仍由旧的 thinking 设置决定。这里仅给已知
                # 的 llama.cpp 请求预算，避免把两个独立设置混成一个开关。
                "quick": {"thinking_budget_tokens": 512},
                "standard": {"thinking_budget_tokens": 1024},
                "deep": {"thinking_budget_tokens": 4096},
            },
        ),
    ),
)


def _endpoint_key(base_url: str) -> str:
    parsed = urlparse(str(base_url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.port:
        host = f"{host}:{parsed.port}"
    path = parsed.path.rstrip("/")
    return f"{host}{path}" if host else ""


def _match(pattern: str, model: str) -> bool:
    value = str(model or "").lower().strip()
    pattern = pattern.lower()
    if pattern.endswith("*"):
        return value.startswith(pattern[:-1])
    return value == pattern


def capability_for(base_url: str, model: str) -> Capability | None:
    endpoint = _endpoint_key(base_url)
    for registered_endpoint, models, capability in _CAPABILITIES:
        if endpoint != registered_endpoint:
            continue
        if any(_match(pattern, model) for pattern in models):
            return capability
    return None


def resolve(base_url: str, model: str, requested: str | None) -> Resolution:
    wanted = requested if requested in LEVELS else DEFAULT_LEVEL
    capability = capability_for(base_url, model)
    if capability is None:
        return Resolution(wanted, None, (), {}, None, True,
                          "当前 endpoint+model 未注册思考强度参数，使用接口默认行为")
    if wanted not in capability.levels:
        return Resolution(wanted, None, capability.levels, {}, capability.name, True,
                          "当前 endpoint+model 不支持所选思考强度，使用接口默认行为")
    return Resolution(wanted, wanted, capability.levels, capability.params[wanted], capability.name, False,
                      "已按注册的 endpoint+model 能力发送请求参数")


def status(base_url: str, model: str, requested: str | None) -> dict:
    result = resolve(base_url, model, requested)
    data = result.to_dict()
    data["labels"] = {level: LEVEL_LABELS[level] for level in result.supported}
    return data

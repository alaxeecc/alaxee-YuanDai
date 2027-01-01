"""设置页思考强度字段的 API 适配。"""
from __future__ import annotations

from .. import thinking_intensity as registry


def settings_fields(settings) -> dict:
    return {
        "reasoning_intensity": settings.reasoning_intensity,
        "reasoning_intensity_status": registry.status(
            settings.base_url, settings.model, settings.reasoning_intensity),
    }


def apply_settings(local: dict, requested: str | None) -> None:
    if requested in registry.LEVELS:
        local["reasoning_intensity"] = requested

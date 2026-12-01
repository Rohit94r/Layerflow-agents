"""Workspace settings: neutral defaults, deep merge and typed accessors. Stored in tenants.settings (JSON).

Nothing here belongs to one client: a workspace's brand, site URL and model choices come from its own settings
(Settings → Workspace, onboarding) and the instance's MODEL_* environment variables."""

from __future__ import annotations

import copy
from typing import Any

from aentazo.core.config import get_settings


def default_settings() -> dict[str, Any]:
    return {
        "brand": {"name": "", "short_name": "", "site_url": "", "logo_url": "", "og_image_url": ""},
        "spelling": "en-US",
        # Per-workspace model overrides: {"platform_models": {"fast": "...", "writer": "..."}} (read by the runtime).
        "platform_models": {},
    }


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def effective(tenant_settings: dict[str, Any] | None) -> dict[str, Any]:
    return deep_merge(default_settings(), tenant_settings or {})


def agent_model(tenant_settings: dict[str, Any] | None, agent: str) -> dict[str, Any]:
    """Default generation parameters for a model call; the runtime overrides model / temperature / max_tokens per
    call from the agent manifest, so these are only fallbacks."""
    s = get_settings()
    return {"model": s.model_fast, "temperature": 0.3, "max_tokens": 1200, "num_ctx": s.model_num_ctx}

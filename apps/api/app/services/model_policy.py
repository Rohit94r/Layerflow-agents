"""Workspace model/provider policy.

Policy is stored in ``tenants.settings["model_policy"]`` and is enforced at the
single point where an agent picks a model (``agents.runtime.execute_agent``).
Agent versions may narrow the policy (``allowed_models`` on the version), but
they can never widen it: the workspace allow/deny lists always apply.
"""

from __future__ import annotations

from typing import Any

from app.core.errors import ApiError
from app.models import Tenant

DEFAULT_POLICY: dict[str, Any] = {
    "allowed_models": [],
    "denied_models": [],
    "allowed_providers": [],
    "default_model": None,
    "max_tokens_per_run": None,
}


def get_policy(tenant_settings: dict[str, Any] | None) -> dict[str, Any]:
    raw = ((tenant_settings or {}).get("model_policy")) or {}
    policy = dict(DEFAULT_POLICY)
    for key in DEFAULT_POLICY:
        if key in raw and raw[key] is not None:
            policy[key] = raw[key]
    policy["allowed_models"] = [str(v) for v in policy.get("allowed_models") or []]
    policy["denied_models"] = [str(v) for v in policy.get("denied_models") or []]
    policy["allowed_providers"] = [str(v) for v in policy.get("allowed_providers") or []]
    return policy


def tenant_policy(tenant: Tenant) -> dict[str, Any]:
    return get_policy(tenant.settings or {})


def _overlap_reason(policy: dict[str, Any]) -> str | None:
    both = set(policy["allowed_models"]) & set(policy["denied_models"])
    if both:
        return f"Models cannot be both allowed and denied: {', '.join(sorted(both))}"
    if policy.get("default_model") and policy["denied_models"] and policy["default_model"] in policy["denied_models"]:
        return "default_model cannot also be denied"
    if policy["allowed_models"] and policy.get("default_model") and policy["default_model"] not in policy["allowed_models"]:
        return "default_model must be present in allowed_models when an allow-list is set"
    return None


def validate_policy(policy: dict[str, Any]) -> dict[str, Any]:
    """Normalize a candidate policy and reject contradictory lists."""
    clean = get_policy({"model_policy": policy})
    problem = _overlap_reason(clean)
    if problem:
        raise ApiError(422, "model_policy_invalid", problem)
    return clean


def resolve_model(policy: dict[str, Any], *, explicit: str | None, fallback: str) -> str:
    """Pick a model without exceeding the workspace policy."""
    model = explicit or policy.get("default_model") or fallback
    enforce(policy, model=model)
    return model


def enforce(policy: dict[str, Any], *, model: str, provider: str | None = None) -> None:
    allowed = policy.get("allowed_models") or []
    denied = policy.get("denied_models") or []
    if model in denied:
        raise ApiError(403, "model_not_allowed", f"Model '{model}' is denied by workspace policy")
    if allowed and model not in allowed:
        raise ApiError(403, "model_not_allowed", f"Model '{model}' is not in the workspace allow-list")
    providers = policy.get("allowed_providers") or []
    if provider and providers and provider not in providers:
        raise ApiError(403, "provider_not_allowed", f"Provider '{provider}' is not allowed by workspace policy")


def clamp_max_tokens(policy: dict[str, Any], requested: int) -> int:
    limit = policy.get("max_tokens_per_run")
    if limit is None:
        return requested
    return max(1, min(requested, int(limit)))

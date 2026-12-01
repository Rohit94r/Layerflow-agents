"""Request bodies and response shapes for accounts (login, setup, sign-up) and instance settings (prompts, models)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from aentazo.models import Tenant, User


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(Body):
    email: EmailStr
    password: str = Field(min_length=1, max_length=512)


class RegisterIn(Body):
    """Self-service sign-up (only when ALLOW_SIGNUP=true)."""

    company: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=10, max_length=512)
    industry: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=300)
    # Rooms to activate right away, e.g. ["seo", "leads"].
    teams: list[str] = Field(default_factory=list, max_length=10)


class SetupIn(Body):
    """First-run owner account. Only accepted while the instance has no users."""

    email: EmailStr
    password: str = Field(min_length=10, max_length=512)
    name: str | None = Field(default=None, min_length=2, max_length=200)


class PromptPut(Body):
    body: str = Field(min_length=20, max_length=60000)
    note: str | None = Field(default=None, max_length=300)


class PromptActivate(Body):
    version_id: str


class ModelsIn(Body):
    """Workspace model overrides for the agent roles (empty = the instance's MODEL_* defaults)."""

    fast: str | None = Field(default=None, max_length=200)
    writer: str | None = Field(default=None, max_length=200)


class ModelTestIn(Body):
    model: str | None = None


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def user_out(u: User) -> dict[str, Any]:
    return {"id": str(u.id), "email": u.email, "name": u.name or u.email.split("@")[0], "role": u.role,
            "is_platform_admin": bool(u.is_platform_admin)}


def tenant_out(t: Tenant) -> dict[str, Any]:
    brand = (t.settings or {}).get("brand", {})
    return {"id": str(t.id), "slug": t.slug, "name": t.name, "domain": t.domain, "timezone": t.timezone, "site_url": brand.get("site_url"),
            "industry": t.industry or "other", "brand_color": t.brand_color or "#2563eb", "modules": list(t.modules or [])}

"""Integration configuration. Non-secret values live in tenant settings; secrets are Fernet-encrypted in
integration_secrets and are write-only through the API (the dashboard sees configured/missing, never values).

Every workspace owns its own connector configuration and secrets. Environment variables are platform
infrastructure only and are never used as customer connector fallbacks.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.core.security import decrypt_secret, encrypt_secret, current_secret_key_id
from app.models import IntegrationSecret, KVState, Tenant

SECRET_KEYS = frozenset(
    {
        "wordpress_app_password",
        "webhook_secret",
        "linkedin_client_secret",
        "linkedin_access_token",
        "linkedin_refresh_token",
        "ten_sftp_password",
    }
)


def _active_secret_query(tenant_id: uuid.UUID, key: str):
    return select(IntegrationSecret).where(
        IntegrationSecret.tenant_id == tenant_id,
        IntegrationSecret.key == key,
        IntegrationSecret.revoked_at.is_(None),
    )


async def get_secret(db: AsyncSession, tenant_id: uuid.UUID, key: str, *, touch: bool = True) -> str | None:
    row = (await db.execute(_active_secret_query(tenant_id, key))).scalar_one_or_none()
    if row is None:
        return None
    value = decrypt_secret(row.value_encrypted)
    if not value:
        return None
    if touch:
        row.last_used_at = utcnow()
    return value


async def set_secret(db: AsyncSession, tenant_id: uuid.UUID, key: str, value: str | None) -> None:
    if key not in SECRET_KEYS:
        raise ValueError(f"Unknown secret {key}")
    row = (
        await db.execute(select(IntegrationSecret).where(IntegrationSecret.tenant_id == tenant_id, IntegrationSecret.key == key))
    ).scalar_one_or_none()
    if not value:
        if row is not None:
            row.revoked_at = utcnow()
            row.value_encrypted = encrypt_secret("")
            row.updated_at = utcnow()
        return
    if row is None:
        db.add(
            IntegrationSecret(
                tenant_id=tenant_id,
                key=key,
                value_encrypted=encrypt_secret(value),
                key_id=current_secret_key_id(),
            )
        )
    else:
        row.value_encrypted = encrypt_secret(value)
        row.key_id = current_secret_key_id()
        row.revoked_at = None
        row.updated_at = utcnow()


async def rotate_secret(db: AsyncSession, tenant_id: uuid.UUID, key: str, value: str) -> IntegrationSecret:
    if key not in SECRET_KEYS:
        raise ValueError(f"Unknown secret {key}")
    if not value.strip():
        raise ValueError("Secret value is required")
    await set_secret(db, tenant_id, key, value.strip())
    row = (await db.execute(_active_secret_query(tenant_id, key))).scalar_one()
    return row


async def revoke_secret(db: AsyncSession, tenant_id: uuid.UUID, key: str) -> bool:
    row = (await db.execute(_active_secret_query(tenant_id, key))).scalar_one_or_none()
    if row is None:
        return False
    row.revoked_at = utcnow()
    row.value_encrypted = encrypt_secret("")
    row.updated_at = utcnow()
    return True


async def mark_secret_tested(db: AsyncSession, tenant_id: uuid.UUID, key: str) -> None:
    row = (await db.execute(_active_secret_query(tenant_id, key))).scalar_one_or_none()
    if row is not None:
        row.last_tested_at = utcnow()


async def secret_flags(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, bool]:
    rows = (
        await db.execute(
            select(IntegrationSecret.key).where(
                IntegrationSecret.tenant_id == tenant_id,
                IntegrationSecret.revoked_at.is_(None),
                IntegrationSecret.key.in_(SECRET_KEYS),
            )
        )
    ).scalars().all()
    present = set(rows)
    return {k: k in present for k in SECRET_KEYS}


async def secret_metadata(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    rows = (
        await db.execute(
            select(IntegrationSecret).where(
                IntegrationSecret.tenant_id == tenant_id,
                IntegrationSecret.key.in_(SECRET_KEYS),
            )
        )
    ).scalars().all()
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        out[row.key] = {
            "configured": row.revoked_at is None and bool(row.value_encrypted),
            "key_id": row.key_id,
            "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
            "last_tested_at": row.last_tested_at.isoformat() if row.last_tested_at else None,
            "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
    for key in SECRET_KEYS:
        out.setdefault(key, {
            "configured": False,
            "key_id": None,
            "last_used_at": None,
            "last_tested_at": None,
            "revoked_at": None,
            "updated_at": None,
        })
    return out


def integration_config(tenant: Tenant) -> dict[str, Any]:
    """Return tenant-owned connector configuration only (no environment credential fallbacks)."""
    s = get_settings()
    cfg = (tenant.settings or {}).get("integrations", {}) or {}
    ten = cfg.get("ten_static", {}) or {}
    wp = cfg.get("wordpress", {}) or {}
    wh = cfg.get("webhook", {}) or {}
    li = cfg.get("linkedin", {}) or {}
    brand = (tenant.settings or {}).get("brand", {}) or {}
    publishing = (tenant.settings or {}).get("publishing", {}) or {}
    return {
        "default_target": publishing.get("default_target") or "export",
        "ten_static": {
            "site_url": ten.get("site_url") or brand.get("site_url") or "",
            "public_root": ten.get("public_root") or "",
            "sftp_host": ten.get("sftp_host") or "",
            "sftp_port": int(ten.get("sftp_port") or 22),
            "sftp_user": ten.get("sftp_user") or "",
            "sftp_key_path": ten.get("sftp_key_path") or "",
        },
        "wordpress": {"url": wp.get("url") or "", "user": wp.get("user") or ""},
        "webhook": {"url": wh.get("url") or ""},
        "linkedin": {
            "client_id": li.get("client_id") or "",
            "redirect_uri": li.get("redirect_uri") or f"{s.app_base_url.rstrip('/')}/api/v1/settings/integrations/linkedin/callback",
            "org_urn": li.get("org_urn") or "",
            "author_type": li.get("author_type") or ((tenant.settings or {}).get("social", {}) or {}).get("author_type", "organization"),
        },
    }


async def linkedin_state(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    row = (
        await db.execute(select(KVState).where(KVState.tenant_id == tenant_id, KVState.key == "linkedin.token"))
    ).scalar_one_or_none()
    return dict(row.value) if row else {}


async def set_linkedin_state(db: AsyncSession, tenant_id: uuid.UUID, value: dict[str, Any]) -> None:
    row = (
        await db.execute(select(KVState).where(KVState.tenant_id == tenant_id, KVState.key == "linkedin.token"))
    ).scalar_one_or_none()
    if row is None:
        db.add(KVState(tenant_id=tenant_id, key="linkedin.token", value=value))
    else:
        row.value = value
        row.updated_at = utcnow()


async def kv_get(db: AsyncSession, tenant_id: uuid.UUID, key: str) -> dict[str, Any] | None:
    row = (await db.execute(select(KVState).where(KVState.tenant_id == tenant_id, KVState.key == key))).scalar_one_or_none()
    return dict(row.value) if row else None


async def kv_set(db: AsyncSession, tenant_id: uuid.UUID, key: str, value: dict[str, Any]) -> None:
    row = (await db.execute(select(KVState).where(KVState.tenant_id == tenant_id, KVState.key == key))).scalar_one_or_none()
    if row is None:
        db.add(KVState(tenant_id=tenant_id, key=key, value=value))
    else:
        row.value = value
        row.updated_at = utcnow()

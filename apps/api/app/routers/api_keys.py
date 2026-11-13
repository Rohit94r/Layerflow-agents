"""Tenant-scoped server-to-server API credentials. Secret token is revealed only at creation/rotation."""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import ROLE_ADMIN, Principal, current_principal, get_db, require
from app.core.errors import not_found
from app.core.security import hash_token
from app.models import ApiKey
from app.schemas import ApiKeyCreateIn

router = APIRouter(prefix="/settings/api-keys", tags=["integrations"])


def _out(row: ApiKey) -> dict:
    return {
        "id": str(row.id), "name": row.name, "prefix": row.prefix, "scopes": row.scopes,
        "active": row.active, "created_at": row.created_at.isoformat(),
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
    }


def _new_key(*, tenant_id, user_id, name, scopes, expires_at):
    token = "lf_live_" + secrets.token_urlsafe(36)
    row = ApiKey(
        tenant_id=tenant_id, user_id=user_id, name=name, prefix=token[:20], token_hash=hash_token(token),
        scopes=list(scopes), active=True, expires_at=expires_at,
    )
    return row, token


@router.get("")
async def list_api_keys(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ApiKey).where(ApiKey.tenant_id == principal.tenant_id).order_by(ApiKey.created_at.desc()))).scalars()
    return {"items": [_out(row) for row in rows]}


@router.post("", status_code=201)
async def create_api_key(body: ApiKeyCreateIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    expires_at = utcnow() + timedelta(days=body.expires_in_days) if body.expires_in_days else None
    row, token = _new_key(tenant_id=principal.tenant_id, user_id=principal.user.id, name=body.name, scopes=body.scopes, expires_at=expires_at)
    db.add(row)
    await db.flush()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="api_key.create", entity="api_key", entity_id=row.id, detail={"name": row.name, "scopes": row.scopes})
    await db.commit()
    return {"item": _out(row), "token": token}


@router.post("/{key_id}/rotate")
async def rotate_api_key(key_id: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        kid = uuid.UUID(key_id)
    except ValueError as exc:
        raise not_found("API key") from exc
    old = (await db.execute(select(ApiKey).where(ApiKey.id == kid, ApiKey.tenant_id == principal.tenant_id, ApiKey.active.is_(True)))).scalar_one_or_none()
    if old is None:
        raise not_found("API key")
    old.active = False
    old.revoked_at = utcnow()
    row, token = _new_key(tenant_id=old.tenant_id, user_id=principal.user.id, name=old.name, scopes=old.scopes, expires_at=old.expires_at)
    db.add(row)
    await db.flush()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="api_key.rotate", entity="api_key", entity_id=row.id, detail={"replaced_id": str(old.id)})
    await db.commit()
    return {"item": _out(row), "token": token}


@router.delete("/{key_id}")
async def revoke_api_key(key_id: str, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    try:
        kid = uuid.UUID(key_id)
    except ValueError as exc:
        raise not_found("API key") from exc
    row = (await db.execute(select(ApiKey).where(ApiKey.id == kid, ApiKey.tenant_id == principal.tenant_id))).scalar_one_or_none()
    if row is None:
        raise not_found("API key")
    row.active = False
    row.revoked_at = utcnow()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="api_key.revoke", entity="api_key", entity_id=row.id, detail={"name": row.name})
    await db.commit()
    return {"ok": True}

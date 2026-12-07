"""Small per-workspace key/value state (kv_state table): last-seen page snapshots for the page watcher and similar
bookkeeping that has no table of its own. Callers commit."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.db import utcnow
from aentazo.models import KVState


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

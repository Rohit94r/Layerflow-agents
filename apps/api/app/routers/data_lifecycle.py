"""Tenant-owned data export. Authentication material and encrypted secrets are never exported."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import shutil
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.deps import Principal, ROLE_ADMIN, get_db, require, require_platform_operator
from app.core.errors import ApiError, conflict, not_found
from app.core.db import Base
from app.core.config import get_settings
from app.models import Tenant, TenantDeletionRequest, TenantMembership, User
from app.schemas import TenantDeletionConfirmIn

router = APIRouter(tags=["data-lifecycle"])
MAX_EXPORT_ROWS = 50_000
SENSITIVE_COLUMNS = {"password_hash", "token_hash", "value_encrypted", "secret_encrypted"}
SENSITIVE_JSON_FRAGMENTS = ("password", "secret", "token", "credential", "private_key", "api_key")
EXCLUDED_TABLES = {"sessions"}
PRESERVED_TABLES = {"tenant_deletion_requests"}


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: ("[redacted]" if any(part in key.lower() for part in SENSITIVE_JSON_FRAGMENTS) else _redact(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


@router.get("/settings/export")
async def export_workspace(principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    """Export tenant-owned ORM rows as JSON, including directly tenant-linked child records."""
    tenant_id = principal.tenant_id
    audit(db, tenant_id=tenant_id, actor_type="user", actor_id=principal.user.id,
          action="tenant.export", entity="tenant", entity_id=tenant_id)
    await db.flush()
    export: dict[str, list[dict[str, Any]]] = {}
    total_rows = 0
    for table in Base.metadata.sorted_tables:
        if table.name in EXCLUDED_TABLES or table.name in PRESERVED_TABLES:
            continue
        tenant_column = table.c.get("tenant_id")
        if tenant_column is not None:
            statement = select(table).where(tenant_column == tenant_id)
        else:
            tenant_parent_filters = [
                select(1).select_from(fk.column.table).where(
                    fk.parent == fk.column, fk.column.table.c.tenant_id == tenant_id,
                ).exists()
                for fk in table.foreign_keys if "tenant_id" in fk.column.table.c
            ]
            if not tenant_parent_filters:
                continue
            statement = select(table).where(or_(*tenant_parent_filters))
        rows = (await db.execute(statement.limit(MAX_EXPORT_ROWS - total_rows + 1))).mappings().all()
        if not rows:
            continue
        total_rows += len(rows)
        if total_rows > MAX_EXPORT_ROWS:
            raise ApiError(413, "export_too_large", f"Workspace export exceeds the {MAX_EXPORT_ROWS} row synchronous export limit")
        values = []
        for row in rows:
            item = {column.name: value for column, value in zip(table.columns, row.values(), strict=True)
                    if column.name not in SENSITIVE_COLUMNS}
            values.append(_redact(item))
        export[table.name] = values
    payload = jsonable_encoder({"schema_version": 1, "tenant": {"id": str(tenant_id), "slug": principal.tenant.slug},
                                "exported_at": datetime.now(UTC),
                                "tables": export})
    return JSONResponse(payload, headers={"Content-Disposition": f'attachment; filename="layerflow-{principal.tenant.slug}-export.json"'})


@router.post("/settings/deletion-request", status_code=202)
async def request_workspace_deletion(principal: Principal = Depends(require(frozenset({"owner"}))), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise not_found("workspace")
    pending = (await db.execute(select(TenantDeletionRequest).where(
        TenantDeletionRequest.tenant_id == tenant.id, TenantDeletionRequest.status == "requested",
    ))).scalar_one_or_none()
    if pending:
        return {"id": str(pending.id), "status": pending.status, "requested_at": pending.requested_at.isoformat()}
    request = TenantDeletionRequest(
        tenant_id=tenant.id, tenant_slug=tenant.slug, requested_by_email=principal.user.email,
    )
    db.add(request)
    tenant.status = "suspended"
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id,
          action="tenant.deletion.request", entity="tenant", entity_id=tenant.id)
    await db.commit()
    return {"id": str(request.id), "status": request.status, "requested_at": request.requested_at.isoformat()}


@router.get("/platform/deletion-requests")
async def list_deletion_requests(principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(TenantDeletionRequest).order_by(TenantDeletionRequest.requested_at.desc()).limit(500))).scalars()
    return {"items": [{"id": str(row.id), "tenant_id": str(row.tenant_id), "tenant_slug": row.tenant_slug,
                       "requested_by_email": row.requested_by_email, "requested_at": row.requested_at.isoformat(),
                       "status": row.status, "completed_at": row.completed_at.isoformat() if row.completed_at else None,
                       "completed_by_email": row.completed_by_email} for row in rows]}


@router.post("/platform/deletion-requests/{request_id}/purge")
async def purge_requested_workspace(request_id: str, body: TenantDeletionConfirmIn,
                                    principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    import uuid

    try:
        rid = uuid.UUID(request_id)
    except ValueError as exc:
        raise not_found("deletion request") from exc
    request = (await db.execute(select(TenantDeletionRequest).where(
        TenantDeletionRequest.id == rid, TenantDeletionRequest.status.in_(("requested", "cleanup_pending")),
    ))).scalar_one_or_none()
    if request is None:
        raise not_found("deletion request")
    if body.confirm_slug != request.tenant_slug:
        raise ApiError(400, "confirmation_mismatch", "Type the exact workspace slug to confirm purge")
    tenant = await db.get(Tenant, request.tenant_id)
    if request.status == "requested":
        if tenant is None or tenant.status != "suspended":
            raise conflict("workspace_not_suspended", "Workspace must remain suspended before purge")
        # Preserve shared identities that still belong to another active workspace.
        home_users = (await db.execute(select(User).where(User.tenant_id == tenant.id))).scalars().all()
        for user in home_users:
            other_tenants = (await db.execute(select(TenantMembership.tenant_id)
                .join(Tenant, Tenant.id == TenantMembership.tenant_id)
                .where(TenantMembership.user_id == user.id, TenantMembership.tenant_id != tenant.id,
                       TenantMembership.active.is_(True), Tenant.status == "active"))).scalars().all()
            if other_tenants:
                user.tenant_id = other_tenants[0]
        await db.flush()
        # Delete tenant-bound tables child-first; users are removed in this pass
        # only after their tenant-owned records no longer reference them.
        for table in reversed(Base.metadata.sorted_tables):
            if table.name in PRESERVED_TABLES or table.name == "tenants" or table.c.get("tenant_id") is None:
                continue
            await db.execute(delete(table).where(table.c.tenant_id == tenant.id))
        await db.delete(tenant)
        request.status = "cleanup_pending"
        await db.commit()

    # Files are removed only after the database purge commits. If filesystem cleanup
    # fails, the retained request can be retried without needing tenant database rows.
    settings = get_settings()
    for root_value in (settings.site_root, settings.artifacts_dir):
        root = Path(root_value).resolve()
        tenant_path = (root / request.tenant_slug).resolve()
        if root not in tenant_path.parents:
            raise ApiError(500, "unsafe_tenant_path", "Workspace file path is outside its configured storage root")
        if tenant_path.exists():
            shutil.rmtree(tenant_path)
    request.status = "completed"
    request.completed_at = datetime.now(UTC)
    request.completed_by_email = principal.user.email
    await db.commit()
    return {"ok": True, "request_id": str(request.id), "tenant_slug": request.tenant_slug, "status": request.status}

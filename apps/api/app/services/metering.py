"""Transactional usage reservations and ledger queries.

The workflow-run cap must be enforced in the same transaction that creates the
run. We take a row lock on the tenant (a no-op on SQLite, effective on
PostgreSQL) and count the append-only ledger, so concurrent requests cannot
both pass the last available slot. The ledger row and the ``WorkflowRun`` are
committed together; a rollback removes both.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.errors import ApiError
from app.models import Tenant, UsageRecord, WorkflowRun


def month_start() -> datetime:
    now = utcnow()
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def _limits(tenant: Tenant) -> dict:
    return ((tenant.settings or {}).get("commercial") or {}).get("limits") or {}


def _ledger_key(kind: str, key: str) -> str:
    return f"{kind}:{key}"[:160]


async def reserve_workflow_run(
    db: AsyncSession,
    tenant: Tenant,
    *,
    idempotency_key: str,
    source: str,
    reference_id: uuid.UUID | str | None = None,
) -> tuple[UsageRecord, bool]:
    """Reserve one workflow run. Returns ``(record, created)``.

    ``created`` is ``False`` when a concurrent transaction already reserved the
    same idempotency key; callers should then re-read the run rather than create
    a duplicate.
    """
    # Serialize quota checks per workspace on PostgreSQL. SQLite ignores the
    # clause but tests/development run single-writer, so the count is still safe.
    await db.execute(select(Tenant.id).where(Tenant.id == tenant.id).with_for_update())
    key = _ledger_key("workflow_run", idempotency_key)
    existing = (await db.execute(select(UsageRecord).where(
        UsageRecord.tenant_id == tenant.id, UsageRecord.idempotency_key == key,
    ))).scalar_one_or_none()
    if existing is not None:
        return existing, False

    limits = _limits(tenant)
    start = month_start()
    monthly_limit = limits.get("max_monthly_workflow_runs")
    if monthly_limit is not None:
        used = int(await db.scalar(select(func.count()).select_from(UsageRecord).where(
            UsageRecord.tenant_id == tenant.id, UsageRecord.kind == "workflow_run",
            UsageRecord.period_start >= start,
        )) or 0)
        if used >= int(monthly_limit):
            raise ApiError(429, "workflow_run_quota_exceeded", "Workspace monthly workflow run limit has been reached")

    concurrency_limit = limits.get("max_concurrent_workflows")
    if concurrency_limit is not None:
        active = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
            WorkflowRun.tenant_id == tenant.id,
            WorkflowRun.status.in_(("queued", "running", "retrying", "waiting_approval")),
        )) or 0)
        if active >= int(concurrency_limit):
            raise ApiError(429, "workflow_concurrency_quota_exceeded", "Workspace workflow concurrency limit has been reached")

    record = UsageRecord(
        tenant_id=tenant.id, kind="workflow_run", quantity=1, unit="count", source=source,
        reference_id=str(reference_id) if reference_id is not None else None,
        idempotency_key=key, period_start=start, meta={"trigger": source},
    )
    db.add(record)
    await db.flush()
    return record, True


async def ledger_summary(db: AsyncSession, tenant_id: uuid.UUID, *, since: datetime | None = None) -> dict:
    """Aggregate the ledger by kind for a tenant, optionally from a period start."""
    query = select(UsageRecord.kind, func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
        UsageRecord.tenant_id == tenant_id,
    )
    if since is not None:
        query = query.where(UsageRecord.period_start >= since)
    rows = (await db.execute(query.group_by(UsageRecord.kind))).all()
    return {kind: int(total or 0) for kind, total in rows}


async def reserved_workflow_runs(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    return int(await db.scalar(select(func.count()).select_from(UsageRecord).where(
        UsageRecord.tenant_id == tenant_id, UsageRecord.kind == "workflow_run",
        UsageRecord.period_start >= month_start(),
    )) or 0)

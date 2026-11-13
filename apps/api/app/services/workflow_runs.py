"""Shared tenant-scoped workflow run creation used by the REST API and MCP.

Keeping this in one service (rather than a route handler) guarantees both
interfaces use the same schema validation, idempotency, transactional usage
reservation and audit trail.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.errors import ApiError, conflict
from app.models import Tenant, TenantWorkflow, WorkflowRun, WorkflowVersion
from app.queue import jobs as queue
from app.services.metering import reserve_workflow_run
from app.services.workflows import validate_schema


async def create_workflow_run(
    db: AsyncSession,
    *,
    tenant: Tenant,
    workflow: TenantWorkflow,
    input_data: dict[str, Any],
    idempotency_key: str | None,
    trigger_type: str,
    version_id: uuid.UUID | None = None,
    actor_type: str = "user",
    actor_id: uuid.UUID | str | None = None,
    source: str | None = None,
) -> tuple[WorkflowRun, bool]:
    """Create (or return) a queued run. Returns ``(run, deduplicated)``."""
    version = await db.get(WorkflowVersion, version_id or workflow.workflow_version_id)
    if version is None:
        raise ApiError(409, "workflow_version_missing", "Workflow version is unavailable")
    validate_schema(version.input_schema, input_data, code="workflow_input_invalid")

    key = idempotency_key or uuid.uuid4().hex
    existing = (await db.execute(select(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant.id, WorkflowRun.idempotency_key == key,
    ))).scalar_one_or_none()
    if existing is not None:
        if existing.input != input_data or existing.tenant_workflow_id != workflow.id:
            raise conflict("idempotency_conflict", "Idempotency key was already used for a different workflow input")
        return existing, True

    reservation, created = await reserve_workflow_run(
        db, tenant, idempotency_key=key, source=source or trigger_type,
    )
    if not created:
        # A concurrent transaction reserved this key first; its run is committed
        # before our lock was granted on PostgreSQL.
        existing = (await db.execute(select(WorkflowRun).where(
            WorkflowRun.tenant_id == tenant.id, WorkflowRun.idempotency_key == key,
        ))).scalar_one_or_none()
        if existing is not None:
            if existing.input != input_data or existing.tenant_workflow_id != workflow.id:
                raise conflict("idempotency_conflict", "Idempotency key was already used for a different workflow input")
            return existing, True

    run = WorkflowRun(
        tenant_id=tenant.id, tenant_workflow_id=workflow.id, workflow_version_id=version.id,
        trigger_type=trigger_type, idempotency_key=key, status="queued", input=input_data,
    )
    db.add(run)
    await db.flush()
    if reservation.reference_id is None:
        reservation.reference_id = str(run.id)
    job = await queue.enqueue(db, tenant_id=tenant.id, type="workflow_run",
                              payload={"run_id": str(run.id)}, dedupe_key=f"workflow:{run.id}",
                              created_by=actor_id if isinstance(actor_id, uuid.UUID) else None)
    run.job_id = job.id
    audit(db, tenant_id=tenant.id, actor_type=actor_type, actor_id=actor_id,
          action="workflow.run", entity="workflow_run", entity_id=run.id,
          detail={"workflow_id": str(workflow.id), "trigger": trigger_type})
    return run, False

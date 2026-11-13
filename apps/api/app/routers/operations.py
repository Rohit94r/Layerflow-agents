"""Tenant usage views and restricted platform operations summaries."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import Principal, ROLE_ADMIN, get_db, require, require_platform_operator
from app.core.errors import ApiError, bad_request, not_found
from app.core.security import constant_time_equals, sign
from app.models import (
    AuditLog, Automation, Job, KnowledgeDocument, KnowledgeVersion, ModelRun, Tenant,
    TenantMembership, UsageRecord, WebhookDelivery, WebhookSubscription, WorkflowRun, WorkerHeartbeat,
)
from app.providers.registry import get_provider
from app.queue import jobs as queue
from app.schemas import RetentionIn, SupportAccessIn, TenantLimitsIn
from app.services.metering import ledger_summary, month_start as metering_month_start, reserved_workflow_runs

router = APIRouter(tags=["operations"])


def _month_start() -> datetime:
    now = utcnow()
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


async def _usage(db: AsyncSession, tenant_id, settings: dict) -> dict:
    start = _month_start()
    active_users = int(await db.scalar(select(func.count()).select_from(TenantMembership).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.active.is_(True),
    )) or 0)
    runs = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant_id, WorkflowRun.created_at >= start,
    )) or 0)
    active_runs = int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant_id, WorkflowRun.status.in_(("queued", "running", "waiting_approval")),
    )) or 0)
    model_tokens = int(await db.scalar(select(func.coalesce(func.sum(func.coalesce(ModelRun.prompt_tokens, 0) + func.coalesce(ModelRun.completion_tokens, 0)), 0)).where(
        ModelRun.tenant_id == tenant_id, ModelRun.created_at >= start,
    )) or 0)
    knowledge_bytes = int(await db.scalar(select(func.coalesce(func.sum(KnowledgeVersion.content_bytes), 0))
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeVersion.document_id)
        .where(KnowledgeDocument.tenant_id == tenant_id)) or 0)
    automations = int(await db.scalar(select(func.count()).select_from(Automation).where(
        Automation.tenant_id == tenant_id, Automation.enabled.is_(True),
    )) or 0)
    jobs = int(await db.scalar(select(func.count()).select_from(Job).where(
        Job.tenant_id == tenant_id, Job.created_at >= start,
    )) or 0)
    ledger = await ledger_summary(db, tenant_id, since=start)
    reserved_runs = await reserved_workflow_runs(db, tenant_id)
    limits = (settings or {}).get("commercial", {}).get("limits", {})
    return {
        "period_start": start.isoformat(),
        "plan": (settings or {}).get("commercial", {}).get("plan", "unconfigured"),
        "usage": {"active_users": active_users, "workflow_runs": runs, "concurrent_workflows": active_runs,
                  "workflow_runs_reserved": reserved_runs, "model_tokens": model_tokens,
                  "knowledge_bytes": knowledge_bytes, "scheduled_automations": automations,
                  "jobs": jobs, "ledger": ledger},
        "limits": limits,
    }


@router.get("/usage")
async def tenant_usage(principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    return {"tenant_slug": principal.tenant.slug, **(await _usage(db, principal.tenant_id, principal.tenant.settings or {}))}


@router.get("/platform/operations")
async def platform_operations(principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    tenants = (await db.execute(select(Tenant).order_by(Tenant.created_at))).scalars().all()
    summaries = []
    for tenant in tenants:
        summaries.append({"tenant_id": str(tenant.id), "slug": tenant.slug, "name": tenant.name,
                          "status": tenant.status, **(await _usage(db, tenant.id, tenant.settings or {}))})
    queued = int(await db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) or 0)
    running = int(await db.scalar(select(func.count()).select_from(Job).where(Job.status == "running")) or 0)
    oldest = await db.scalar(select(func.min(Job.created_at)).where(Job.status == "queued"))
    return {"generated_at": utcnow().isoformat(), "queue": {"queued": queued, "running": running,
            "oldest_queued_at": oldest.isoformat() if oldest else None}, "tenants": summaries}


@router.put("/platform/tenants/{tenant_id}/limits")
async def set_tenant_limits(tenant_id: str, body: TenantLimitsIn,
                            principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    import uuid

    try:
        tid = uuid.UUID(tenant_id)
    except ValueError as exc:
        raise not_found("workspace") from exc
    tenant = await db.get(Tenant, tid)
    if tenant is None:
        raise not_found("workspace")
    limits = {key: value for key, value in body.model_dump().items() if key != "plan" and value is not None}
    settings = dict(tenant.settings or {})
    settings["commercial"] = {"plan": body.plan, "limits": limits}
    tenant.settings = settings
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id,
          action="tenant.limits.update", entity="tenant", entity_id=tenant.id,
          detail={"plan": body.plan, "limits": limits})
    await db.commit()
    return {"tenant_id": str(tenant.id), "plan": body.plan, "limits": limits}


# ---------------- retention ----------------
DEFAULT_RETENTION = {
    "audit_days": 365,
    "job_days": 30,
    "model_run_output_days": 90,
    "feed_item_days": 60,
    "webhook_delivery_days": 30,
}


@router.get("/settings/retention")
async def get_retention(principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    return {"retention": {**DEFAULT_RETENTION, **((tenant.settings or {}).get("retention") or {})}}


@router.put("/settings/retention")
async def set_retention(body: RetentionIn, principal: Principal = Depends(require(ROLE_ADMIN)), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    tenant.settings = {**(tenant.settings or {}), "retention": body.model_dump()}
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id,
          action="tenant.retention.update", entity="tenant", entity_id=tenant.id, detail=body.model_dump())
    await db.commit()
    return {"retention": body.model_dump()}


@router.post("/platform/tenants/{tenant_id}/retention/run")
async def run_retention_for_tenant(tenant_id: str, principal: Principal = Depends(require_platform_operator()),
                                   db: AsyncSession = Depends(get_db)):
    try:
        tid = uuid.UUID(tenant_id)
    except ValueError as exc:
        raise not_found("workspace") from exc
    tenant = await db.get(Tenant, tid)
    if tenant is None:
        raise not_found("workspace")
    from app.agents.maintenance import apply_retention

    result = await apply_retention(tid)
    audit(db, tenant_id=tid, actor_type="user", actor_id=principal.user.id,
          action="tenant.retention.run", entity="tenant", entity_id=tid, detail=result)
    await db.commit()
    return {"tenant_id": str(tid), "result": result}


# ---------------- operator: dead letters, health, audit, support ----------------
@router.get("/platform/jobs/dead-letter")
async def dead_letter_jobs(principal: Principal = Depends(require_platform_operator()),
                           db: AsyncSession = Depends(get_db), limit: int = 100):
    limit = max(1, min(limit, 500))
    rows = (await db.execute(select(Job).where(Job.status.in_(("dead", "failed")))
                             .order_by(Job.attempts.desc(), Job.created_at.desc()).limit(limit))).scalars().all()
    return {"items": [{"id": str(job.id), "tenant_id": str(job.tenant_id), "type": job.type,
                       "status": job.status, "attempts": job.attempts, "max_attempts": job.max_attempts,
                       "last_error": job.last_error, "created_at": job.created_at.isoformat(),
                       "finished_at": job.finished_at.isoformat() if job.finished_at else None} for job in rows]}


@router.post("/platform/jobs/{job_id}/retry")
async def retry_dead_letter_job(job_id: str, principal: Principal = Depends(require_platform_operator()),
                                db: AsyncSession = Depends(get_db)):
    try:
        jid = uuid.UUID(job_id)
    except ValueError as exc:
        raise not_found("job") from exc
    job = await db.get(Job, jid)
    if job is None:
        raise not_found("job")
    if job.status not in ("dead", "failed"):
        raise ApiError(409, "job_not_dead_letter", "Only dead-letter or failed jobs can be retried")
    await queue.retry(db, job)
    audit(db, tenant_id=job.tenant_id, actor_type="user", actor_id=principal.user.id,
          action="job.retry", entity="job", entity_id=job.id, detail={"type": job.type, "previous_status": "dead"})
    await db.commit()
    return {"id": str(job.id), "status": job.status, "attempts": job.attempts}


@router.get("/platform/webhook-deliveries/failures")
async def webhook_delivery_failures(principal: Principal = Depends(require_platform_operator()),
                                    db: AsyncSession = Depends(get_db), limit: int = 100):
    limit = max(1, min(limit, 500))
    rows = (await db.execute(select(WebhookDelivery).where(WebhookDelivery.status.in_(("failed", "dead")))
                             .order_by(WebhookDelivery.created_at.desc()).limit(limit))).scalars().all()
    return {"items": [{"id": str(row.id), "tenant_id": str(row.tenant_id), "subscription_id": str(row.subscription_id),
                       "event_type": row.event_type, "attempts": row.attempts, "last_error": row.last_error,
                       "response_status": row.response_status, "created_at": row.created_at.isoformat()} for row in rows]}


async def _model_health() -> dict:
    try:
        health = await asyncio.wait_for(get_provider().health(), timeout=5)
        return {"ok": health.ok, "provider": get_provider().name, "base_url": health.base_url,
                "models": health.models, "detail": health.detail}
    except Exception as exc:  # provider outage must not take down the operator console
        return {"ok": False, "provider": get_provider().name, "detail": str(exc)[:300], "models": []}


@router.get("/platform/health")
async def platform_health(principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    workers = (await db.execute(select(WorkerHeartbeat))).scalars().all()
    live_workers = [w for w in workers if (now - w.last_seen).total_seconds() <= 120]
    queued = int(await db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) or 0)
    running = int(await db.scalar(select(func.count()).select_from(Job).where(Job.status == "running")) or 0)
    dead = int(await db.scalar(select(func.count()).select_from(Job).where(Job.status.in_(("dead", "failed")))) or 0)
    oldest = await db.scalar(select(func.min(Job.available_at)).where(Job.status == "queued"))
    stale = int(await db.scalar(select(func.count()).select_from(Job).where(
        Job.status == "running", Job.locked_at < now - timedelta(seconds=300),
    )) or 0)
    failed_deliveries = int(await db.scalar(select(func.count()).select_from(WebhookDelivery).where(
        WebhookDelivery.status.in_(("failed", "dead")),
    )) or 0)
    return {
        "generated_at": now.isoformat(),
        "queue": {"queued": queued, "running": running, "dead": dead,
                  "oldest_queued_age_s": int((now - oldest).total_seconds()) if oldest else None},
        "workers": {"live": len(live_workers), "total": len(workers),
                    "items": [{"worker_id": w.worker_id, "last_seen": w.last_seen.isoformat(),
                               "info": w.info} for w in live_workers]},
        "stuck_running_jobs": stale,
        "webhook_delivery_failures": failed_deliveries,
        "model": await _model_health(),
    }


@router.get("/platform/metrics")
async def platform_metrics(principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db)):
    now = utcnow()
    since = now - timedelta(hours=24)
    by_status = {status: n for status, n in (await db.execute(
        select(Job.status, func.count()).group_by(Job.status)
    )).all()}
    oldest = await db.scalar(select(func.min(Job.available_at)).where(Job.status == "queued"))
    month = metering_month_start()
    ledger_totals = {kind: int(total or 0) for kind, total in (await db.execute(
        select(UsageRecord.kind, func.coalesce(func.sum(UsageRecord.quantity), 0))
        .where(UsageRecord.period_start >= month).group_by(UsageRecord.kind)
    )).all()}
    return {
        "generated_at": now.isoformat(),
        "jobs": {"queued": by_status.get("queued", 0), "running": by_status.get("running", 0),
                 "done": by_status.get("done", 0), "dead": by_status.get("dead", 0),
                 "failed": by_status.get("failed", 0),
                 "completed_24h": int(await db.scalar(select(func.count()).select_from(Job).where(
                     Job.status == "done", Job.finished_at >= since)) or 0),
                 "failed_24h": int(await db.scalar(select(func.count()).select_from(Job).where(
                     Job.status.in_(("dead", "failed")), Job.finished_at >= since)) or 0)},
        "queue_age_s": int((now - oldest).total_seconds()) if oldest else None,
        "workflow_runs_24h": int(await db.scalar(select(func.count()).select_from(WorkflowRun).where(
            WorkflowRun.created_at >= since)) or 0),
        "webhook_failures": int(await db.scalar(select(func.count()).select_from(WebhookDelivery).where(
            WebhookDelivery.status.in_(("failed", "dead")))) or 0),
        "ledger_month": ledger_totals,
        "model": await _model_health(),
    }


@router.get("/platform/audit")
async def search_audit(principal: Principal = Depends(require_platform_operator()), db: AsyncSession = Depends(get_db),
                       action: str | None = None, tenant_id: str | None = None, limit: int = 100):
    limit = max(1, min(limit, 500))
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action.like(f"{action}%"))
    if tenant_id:
        try:
            query = query.where(AuditLog.tenant_id == uuid.UUID(tenant_id))
        except ValueError as exc:
            raise bad_request("invalid_tenant_id", "tenant_id must be a UUID") from exc
    rows = (await db.execute(query.order_by(AuditLog.created_at.desc()).limit(limit))).scalars().all()
    return {"items": [{"id": row.id, "tenant_id": str(row.tenant_id), "actor_type": row.actor_type,
                       "actor_id": row.actor_id, "action": row.action, "entity": row.entity,
                       "entity_id": row.entity_id, "detail": row.detail, "created_at": row.created_at.isoformat()}
                      for row in rows]}


def _support_token(tenant_id: uuid.UUID, expires_at: datetime) -> str:
    body = json.dumps({"tenant_id": str(tenant_id), "exp": int(expires_at.timestamp())}, separators=(",", ":")).encode()
    payload = base64.urlsafe_b64encode(body).decode().rstrip("=")
    return f"{payload}.{sign(payload)}"


def _read_support_token(token: str) -> dict:
    payload, _, signature = token.partition(".")
    if not payload or not signature or not constant_time_equals(sign(payload), signature):
        raise ApiError(403, "invalid_support_token", "Support access token is invalid")
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        expires_at = datetime.fromtimestamp(int(data["exp"]), timezone.utc)
        tenant_id = uuid.UUID(data["tenant_id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ApiError(403, "invalid_support_token", "Support access token is invalid") from exc
    if expires_at <= utcnow():
        raise ApiError(403, "support_token_expired", "Support access token has expired")
    return {"tenant_id": tenant_id, "expires_at": expires_at}


@router.post("/platform/tenants/{tenant_id}/support-access")
async def grant_support_access(tenant_id: str, body: SupportAccessIn,
                               principal: Principal = Depends(require_platform_operator()),
                               db: AsyncSession = Depends(get_db)):
    try:
        tid = uuid.UUID(tenant_id)
    except ValueError as exc:
        raise not_found("workspace") from exc
    tenant = await db.get(Tenant, tid)
    if tenant is None:
        raise not_found("workspace")
    expires_at = utcnow() + timedelta(minutes=body.duration_minutes)
    token = _support_token(tid, expires_at)
    audit(db, tenant_id=tid, actor_type="user", actor_id=principal.user.id,
          action="tenant.support_access.grant", entity="tenant", entity_id=tid,
          detail={"reason": body.reason, "expires_at": expires_at.isoformat(), "scope": "read-only"})
    await db.commit()
    return {"tenant_id": str(tid), "token": token, "expires_at": expires_at.isoformat(),
            "scope": "read-only", "reason": body.reason}


@router.get("/platform/support-access/{token}")
async def read_support_access(token: str, principal: Principal = Depends(require_platform_operator()),
                              db: AsyncSession = Depends(get_db)):
    data = _read_support_token(token)
    tenant = await db.get(Tenant, data["tenant_id"])
    if tenant is None:
        raise not_found("workspace")
    usage = await _usage(db, tenant.id, tenant.settings or {})
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id,
          action="tenant.support_access.read", entity="tenant", entity_id=tenant.id,
          detail={"scope": "read-only", "expires_at": data["expires_at"].isoformat()})
    await db.commit()
    return {"tenant": {"id": str(tenant.id), "slug": tenant.slug, "name": tenant.name, "status": tenant.status},
            "usage": usage, "scope": "read-only", "expires_at": data["expires_at"].isoformat()}

"""Daily retention, run by the worker's housekeeping loop: keeps the database small on a single VPS without
deleting anything a client still needs (content, leads, runs and connections are never touched here)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, update

from app.core.db import session_factory, utcnow
from app.models import AuditLog, ExecutionEvent, Job, JobEvent, ModelRun, Session

MODEL_OUTPUT_DAYS = 90  # keep the model-call row (tokens, latency) but drop its stored output
DONE_JOB_DAYS = 30
EVENT_DAYS = 30
AUDIT_DAYS = 365


async def apply_retention() -> dict[str, int]:
    now = utcnow()
    out: dict[str, int] = {}
    async with session_factory()() as db:
        out["model_outputs_cleared"] = (await db.execute(
            update(ModelRun).where(ModelRun.created_at < now - timedelta(days=MODEL_OUTPUT_DAYS), ModelRun.output.is_not(None))
            .values(output=None))).rowcount or 0
        out["jobs_pruned"] = (await db.execute(
            delete(Job).where(Job.status == "done", Job.finished_at < now - timedelta(days=DONE_JOB_DAYS)))).rowcount or 0
        out["job_events_pruned"] = (await db.execute(
            delete(JobEvent).where(JobEvent.created_at < now - timedelta(days=EVENT_DAYS)))).rowcount or 0
        out["execution_events_pruned"] = (await db.execute(
            delete(ExecutionEvent).where(ExecutionEvent.created_at < now - timedelta(days=EVENT_DAYS)))).rowcount or 0
        out["audit_pruned"] = (await db.execute(
            delete(AuditLog).where(AuditLog.created_at < now - timedelta(days=AUDIT_DAYS)))).rowcount or 0
        out["sessions_pruned"] = (await db.execute(delete(Session).where(Session.expires_at < now))).rowcount or 0
        await db.commit()
    return out

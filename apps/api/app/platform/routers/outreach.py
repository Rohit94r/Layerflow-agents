"""Lead Room outreach API: the email review queue (approve / edit / reject / mark replied), the suppression list and
the workspace's sending settings. The rules themselves live in app/platform/outreach.py."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import Principal, current_principal, get_db, require
from app.core.errors import ApiError
from app.models import EmailSuppression, OutreachMessage, Tenant
from app.platform.outreach import normalize_email, outreach_settings, schedule_send, sent_on_day, suppress
from app.platform.routers.common import owned
from app.platform.schemas import Body
from app.platform.serializers import iso

router = APIRouter(prefix="/outreach", tags=["outreach"])
EDITABLE = ("pending_review", "approved", "scheduled")


class MessagePatch(Body):
    subject: str | None = Field(default=None, min_length=3, max_length=200)
    body: str | None = Field(default=None, min_length=10, max_length=5000)


class ApproveIn(Body):
    at: datetime | None = None  # earliest send time; default now (paced and inside the send window)


class BulkApproveIn(Body):
    ids: list[str] = Field(min_length=1, max_length=500)


class RejectIn(Body):
    reason: str = Field(default="Rejected", max_length=500)


class SuppressionIn(Body):
    email: str = Field(min_length=3, max_length=320, description="an address, or @domain.com for a whole domain")
    reason: str = Field(default="manual", pattern=r"^(manual|unsubscribed|bounced|replied)$")
    note: str | None = Field(default=None, max_length=500)


class OutreachSettingsIn(Body):
    daily_cap: int | None = Field(default=None, ge=0, le=5000)
    min_gap_s: int | None = Field(default=None, ge=10, le=3600)
    postal_address: str | None = Field(default=None, max_length=300)
    send_window: list[int] | None = Field(default=None, min_length=2, max_length=2)


def message_out(m: OutreachMessage) -> dict[str, Any]:
    return {
        "id": str(m.id), "campaign": m.campaign, "step": m.step, "status": m.status, "lead_email": m.lead_email, "lead_name": m.lead_name,
        "company": m.company, "website": m.website, "subject": m.subject, "body": m.body, "lead": m.lead or {},
        "connection_id": str(m.connection_id) if m.connection_id else None, "run_id": str(m.run_id) if m.run_id else None,
        "scheduled_at": iso(m.scheduled_at), "sent_at": iso(m.sent_at), "replied_at": iso(m.replied_at), "error": m.error,
        "created_at": iso(m.created_at), "updated_at": iso(m.updated_at),
    }


def _audit(db: AsyncSession, principal: Principal, action: str, m: OutreachMessage, message: str) -> None:
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action=action, entity="outreach_message",
          entity_id=m.id, detail={"message": message, "to": m.lead_email})


# ---------------------------------------------------------------- review queue
@router.get("/messages")
async def list_messages(status: str | None = None, campaign: str | None = None, q: str | None = None,
                        limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                        principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    stmt = select(OutreachMessage).where(OutreachMessage.tenant_id == principal.tenant_id)
    if status:
        stmt = stmt.where(OutreachMessage.status.in_(status.split(",")))
    if campaign:
        stmt = stmt.where(OutreachMessage.campaign == campaign)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(OutreachMessage.lead_email.like(like), func.lower(OutreachMessage.company).like(like),
                              func.lower(OutreachMessage.subject).like(like)))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(OutreachMessage.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": [message_out(m) for m in rows], "total": int(total)}


@router.get("/messages/{message_id}")
async def get_message(message_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return message_out(await owned(db, OutreachMessage, message_id, principal.tenant_id, "message"))


@router.patch("/messages/{message_id}")
async def edit_message(message_id: str, body: MessagePatch, principal: Principal = Depends(require("content.approve")),
                       db: AsyncSession = Depends(get_db)):
    m = await owned(db, OutreachMessage, message_id, principal.tenant_id, "message")
    if m.status not in EDITABLE:
        raise ApiError(409, "not_editable", f"A {m.status} email cannot be edited")
    if body.subject is not None:
        m.subject = body.subject
    if body.body is not None:
        m.body = body.body
    _audit(db, principal, "outreach.edited", m, f"Edited the email to {m.lead_email}")
    await db.commit()
    await db.refresh(m)
    return message_out(m)


async def _approve(db: AsyncSession, principal: Principal, m: OutreachMessage, at: datetime | None = None) -> None:
    if m.status not in ("pending_review", "approved", "failed"):
        raise ApiError(409, "not_approvable", f"A {m.status} email cannot be approved")
    if m.connection_id is None:
        raise ApiError(422, "no_connection", "This email has no sending connection: pick an Email (SMTP) connection in the Outreach Writer")
    tenant = await db.get(Tenant, principal.tenant_id)
    m.reviewed_by = principal.user.id
    when = await schedule_send(db, tenant, m, at=at, created_by=principal.user.id)
    _audit(db, principal, "outreach.approved", m, f"Approved the email to {m.lead_email} (sends {when.isoformat()})")


@router.post("/messages/{message_id}/approve")
async def approve_message(message_id: str, body: ApproveIn | None = None, principal: Principal = Depends(require("content.approve")),
                          db: AsyncSession = Depends(get_db)):
    m = await owned(db, OutreachMessage, message_id, principal.tenant_id, "message")
    await _approve(db, principal, m, body.at if body else None)
    await db.commit()
    await db.refresh(m)
    return message_out(m)


@router.post("/messages/approve-bulk")
async def approve_bulk(body: BulkApproveIn, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    approved, skipped = 0, []
    for mid in body.ids:
        m = await owned(db, OutreachMessage, mid, principal.tenant_id, "message")
        try:
            await _approve(db, principal, m)
            approved += 1
        except ApiError as exc:
            skipped.append({"id": mid, "reason": exc.message})
    await db.commit()
    return {"approved": approved, "skipped": skipped}


@router.post("/messages/{message_id}/reject")
async def reject_message(message_id: str, body: RejectIn | None = None, principal: Principal = Depends(require("content.approve")),
                         db: AsyncSession = Depends(get_db)):
    m = await owned(db, OutreachMessage, message_id, principal.tenant_id, "message")
    if m.status not in EDITABLE:
        raise ApiError(409, "not_rejectable", f"A {m.status} email cannot be rejected")
    m.status, m.error, m.reviewed_by = "rejected", (body.reason if body else "Rejected"), principal.user.id
    _audit(db, principal, "outreach.rejected", m, f"Rejected the email to {m.lead_email}")
    await db.commit()
    await db.refresh(m)
    return message_out(m)


@router.post("/messages/{message_id}/unschedule")
async def unschedule_message(message_id: str, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    m = await owned(db, OutreachMessage, message_id, principal.tenant_id, "message")
    if m.status != "scheduled":
        raise ApiError(409, "not_scheduled", "This email is not waiting to be sent")
    m.status, m.scheduled_at = "pending_review", None  # the queued job sees the status change and does nothing
    _audit(db, principal, "outreach.unscheduled", m, f"Stopped the email to {m.lead_email}")
    await db.commit()
    await db.refresh(m)
    return message_out(m)


@router.post("/messages/{message_id}/replied")
async def mark_replied(message_id: str, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    """The lead answered: stop every later follow-up to this address."""
    m = await owned(db, OutreachMessage, message_id, principal.tenant_id, "message")
    if m.status not in ("sent", "replied"):
        raise ApiError(409, "not_sent", "Only a sent email can be marked as replied")
    m.status, m.replied_at = "replied", m.replied_at or utcnow()
    pending = (await db.execute(select(OutreachMessage).where(
        OutreachMessage.tenant_id == principal.tenant_id, OutreachMessage.lead_email == m.lead_email,
        OutreachMessage.step > m.step, OutreachMessage.status.in_(EDITABLE)))).scalars().all()
    for later in pending:
        later.status, later.error = "skipped", "The lead replied"
    _audit(db, principal, "outreach.replied", m, f"{m.lead_email} replied; {len(pending)} follow-up(s) cancelled")
    await db.commit()
    await db.refresh(m)
    return message_out(m)


@router.get("/stats")
async def stats(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    by_status = dict((await db.execute(select(OutreachMessage.status, func.count()).where(
        OutreachMessage.tenant_id == tenant.id).group_by(OutreachMessage.status))).all())
    campaigns = (await db.execute(select(OutreachMessage.campaign, func.count()).where(
        OutreachMessage.tenant_id == tenant.id).group_by(OutreachMessage.campaign))).all()
    day_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    cfg = outreach_settings(tenant)
    sent = int(by_status.get("sent", 0)) + int(by_status.get("replied", 0))
    return {
        "by_status": {k: int(v) for k, v in by_status.items()},
        "campaigns": [{"campaign": c, "messages": int(n)} for c, n in campaigns],
        "sent_today": await sent_on_day(db, tenant, day_start),
        "daily_cap": cfg["daily_cap"],
        "reply_rate": round(100 * int(by_status.get("replied", 0)) / sent, 1) if sent else None,
        "suppressed": int((await db.execute(select(func.count()).select_from(EmailSuppression).where(
            EmailSuppression.tenant_id == tenant.id))).scalar_one()),
    }


# ---------------------------------------------------------------- suppression list
@router.get("/suppressions")
async def list_suppressions(q: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                            principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    stmt = select(EmailSuppression).where(EmailSuppression.tenant_id == principal.tenant_id)
    if q:
        stmt = stmt.where(EmailSuppression.email.like(f"%{q.strip().lower()}%"))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(EmailSuppression.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": [{"id": str(r.id), "email": r.email, "reason": r.reason, "note": r.note, "created_at": iso(r.created_at)} for r in rows],
            "total": int(total)}


@router.post("/suppressions")
async def add_suppression(body: SuppressionIn, principal: Principal = Depends(require("content.approve")), db: AsyncSession = Depends(get_db)):
    email = normalize_email(body.email)
    if "@" not in email:
        raise ApiError(422, "invalid_email", "Give an email address, or @domain.com to block a whole domain")
    added = await suppress(db, principal.tenant_id, email, body.reason, body.note)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="outreach.suppressed",
          entity="email_suppression", entity_id=None, detail={"email": email, "reason": body.reason})
    await db.commit()
    return {"email": email, "added": added}


@router.delete("/suppressions/{suppression_id}", status_code=204)
async def remove_suppression(suppression_id: str, principal: Principal = Depends(require("workspace.manage")),
                             db: AsyncSession = Depends(get_db)):
    """Only admins may lift a suppression (an unsubscribe must be honoured; use this for mistakes only)."""
    row = await owned(db, EmailSuppression, suppression_id, principal.tenant_id, "suppression")
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="outreach.unsuppressed",
          entity="email_suppression", entity_id=row.id, detail={"email": row.email, "reason": row.reason})
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- settings
@router.get("/settings")
async def get_settings_(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return outreach_settings(await db.get(Tenant, principal.tenant_id))


@router.patch("/settings")
async def patch_settings(body: OutreachSettingsIn, principal: Principal = Depends(require("workspace.manage")), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    current = dict((tenant.settings or {}).get("outreach") or {})
    current.update({k: v for k, v in body.model_dump(exclude_none=True).items()})
    if body.send_window is not None and not (0 <= body.send_window[0] < body.send_window[1] <= 24):
        raise ApiError(422, "invalid_window", "The send window is [start hour, end hour] with 0 ≤ start < end ≤ 24")
    tenant.settings = {**(tenant.settings or {}), "outreach": current}
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="outreach.settings", entity="workspace",
          entity_id=tenant.id, detail=current)
    await db.commit()
    return outreach_settings(tenant)

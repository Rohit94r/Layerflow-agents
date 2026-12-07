"""Lead Room outreach: the rules every email obeys, in one place.

    draft (agent) ──► pending_review ──approve──► scheduled ──worker──► sent ──► (replied / unsubscribed)
                                      └─reject──► rejected

Guarantees (enforced here, not in the UI):
- Agents never send. They write `pending_review` drafts; a person approves each one (or a workflow explicitly turns
  review off for a campaign, which still goes through every check below).
- Suppressed addresses (unsubscribed, bounced, manual, or a whole "@domain") are never emailed: checked when the draft
  is written and again right before sending.
- Each workspace has a daily cap (min of OUTREACH_DAILY_CAP and the workspace's `outreach.daily_cap` setting); sends
  beyond it move to the next day instead of failing. Sends are spaced `outreach.min_gap_s` apart (default 90 s) so a
  batch never looks like a blast to the receiving mail servers.
- Every email carries an unsubscribe link and RFC 8058 one-click `List-Unsubscribe` headers; the link adds the address
  to the suppression list immediately (no login).
- A reply (marked in the dashboard) stops every later follow-up to that address.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import session_factory, utcnow
from app.models import Connection, EmailSuppression, Notification, OutreachMessage, Tenant
from app.platform.connections import DeliveryError, send_email
from app.platform.context import AgentContext
from app.queue.jobs import RetryableError, enqueue

DEFAULT_GAP_S = 90
SEND_WINDOW = (9, 18)  # local hours (workspace timezone) in which emails go out; outside it they wait for 09:00


# ------------------------------------------------------------------ settings
def outreach_settings(tenant: Tenant) -> dict[str, Any]:
    """Workspace outreach settings with defaults (stored in tenants.settings.outreach)."""
    raw = dict((tenant.settings or {}).get("outreach") or {})
    cap = get_settings().outreach_daily_cap
    return {
        "daily_cap": max(0, min(int(raw.get("daily_cap") or cap), cap)),
        "min_gap_s": max(10, int(raw.get("min_gap_s") or DEFAULT_GAP_S)),
        "postal_address": str(raw.get("postal_address") or "").strip(),
        "send_window": raw.get("send_window") or list(SEND_WINDOW),
    }


# ------------------------------------------------------------------ unsubscribe tokens
def _sign(payload: str) -> str:
    key = hashlib.sha256(("layerflow-unsubscribe:" + get_settings().app_secret_key).encode()).digest()
    return base64.urlsafe_b64encode(hmac.new(key, payload.encode(), hashlib.sha256).digest()[:18]).decode().rstrip("=")


def unsubscribe_token(tenant_id: uuid.UUID, email: str) -> str:
    payload = f"{tenant_id.hex}:{email.strip().lower()}"
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=") + "." + _sign(payload)


def parse_unsubscribe_token(token: str) -> tuple[uuid.UUID, str] | None:
    try:
        raw, sig = token.rsplit(".", 1)
        payload = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        if not hmac.compare_digest(sig, _sign(payload)):
            return None
        tid, email = payload.split(":", 1)
        return uuid.UUID(tid), email
    except (ValueError, UnicodeDecodeError):
        return None


def unsubscribe_url(tenant_id: uuid.UUID, email: str) -> str:
    s = get_settings()
    base = (s.public_api_url or s.app_base_url).rstrip("/")
    return f"{base}/api/public/v1/unsubscribe?t={unsubscribe_token(tenant_id, email)}"


# ------------------------------------------------------------------ suppression
def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


async def is_suppressed(db: AsyncSession, tenant_id: uuid.UUID, email: str) -> bool:
    email = normalize_email(email)
    domain = "@" + email.rsplit("@", 1)[-1] if "@" in email else None
    stmt = select(EmailSuppression.id).where(EmailSuppression.tenant_id == tenant_id,
                                             or_(EmailSuppression.email == email, EmailSuppression.email == domain))
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def suppress(db: AsyncSession, tenant_id: uuid.UUID, email: str, reason: str, note: str | None = None) -> bool:
    """Add to the suppression list (idempotent) and cancel every unsent message to it. Caller commits.
    Returns True when the address was newly added."""
    email = normalize_email(email)
    existing = (await db.execute(select(EmailSuppression).where(EmailSuppression.tenant_id == tenant_id,
                                                                EmailSuppression.email == email))).scalar_one_or_none()
    if existing is None:
        db.add(EmailSuppression(tenant_id=tenant_id, email=email, reason=reason, note=note))
    target = OutreachMessage.lead_email.like(f"%{email}") if email.startswith("@") else OutreachMessage.lead_email == email
    for msg in (await db.execute(select(OutreachMessage).where(
            OutreachMessage.tenant_id == tenant_id, target,
            OutreachMessage.status.in_(("pending_review", "approved", "scheduled"))))).scalars():
        msg.status, msg.error = "skipped", f"Address suppressed ({reason})"
    return existing is None


# ------------------------------------------------------------------ pacing
def _local_window(tenant: Tenant, at: datetime) -> datetime:
    """Move `at` into the workspace's sending window (default 09:00–18:00 local time)."""
    cfg = outreach_settings(tenant)
    start_h, end_h = (int(cfg["send_window"][0]), int(cfg["send_window"][1]))
    tz = ZoneInfo(tenant.timezone or "UTC")
    local = at.astimezone(tz)
    if local.hour < start_h:
        local = local.replace(hour=start_h, minute=0, second=0, microsecond=0)
    elif local.hour >= end_h:
        local = (local + timedelta(days=1)).replace(hour=start_h, minute=0, second=0, microsecond=0)
    return local.astimezone(at.tzinfo)


async def next_send_time(db: AsyncSession, tenant: Tenant, *, not_before: datetime | None = None) -> datetime:
    """When the next approved email may go out: after the last queued one plus the gap, inside the send window."""
    cfg = outreach_settings(tenant)
    latest = (await db.execute(select(func.max(OutreachMessage.scheduled_at)).where(
        OutreachMessage.tenant_id == tenant.id, OutreachMessage.status.in_(("scheduled", "sending"))))).scalar_one_or_none()
    at = max(x for x in (utcnow(), not_before, latest + timedelta(seconds=cfg["min_gap_s"]) if latest else None) if x is not None)
    return _local_window(tenant, at)


async def sent_on_day(db: AsyncSession, tenant: Tenant, day_start: datetime) -> int:
    return int((await db.execute(select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == tenant.id, OutreachMessage.sent_at >= day_start,
        OutreachMessage.sent_at < day_start + timedelta(days=1)))).scalar_one())


async def schedule_send(db: AsyncSession, tenant: Tenant, msg: OutreachMessage, *, at: datetime | None = None,
                        created_by: uuid.UUID | None = None) -> datetime:
    """Approve a message for sending: give it a paced send time and queue the `email_send` job. Caller commits."""
    when = await next_send_time(db, tenant, not_before=at)
    msg.status, msg.scheduled_at, msg.error = "scheduled", when, None
    await enqueue(db, tenant_id=tenant.id, type="email_send", payload={"message_id": str(msg.id)}, available_at=when,
                  max_attempts=4, created_by=created_by, dedupe_key=f"email_send:{msg.id}")
    return when


# ------------------------------------------------------------------ compose + send
def compose_body(tenant: Tenant, msg: OutreachMessage) -> str:
    """The email exactly as sent: the approved body plus the compliance footer (postal address, unsubscribe link)."""
    cfg = outreach_settings(tenant)
    footer = ["", "--"]
    if cfg["postal_address"]:
        footer.append(cfg["postal_address"])
    footer.append(f"Not interested? Unsubscribe with one click: {unsubscribe_url(tenant.id, msg.lead_email)}")
    return msg.body.rstrip() + "\n" + "\n".join(footer) + "\n"


async def _thread_headers(db: AsyncSession, msg: OutreachMessage) -> dict[str, str]:
    """Follow-ups reply in the same thread as the first email to this lead in this campaign."""
    if msg.step <= 1:
        return {}
    first = (await db.execute(select(OutreachMessage.message_id).where(
        OutreachMessage.tenant_id == msg.tenant_id, OutreachMessage.campaign == msg.campaign, OutreachMessage.lead_email == msg.lead_email,
        OutreachMessage.step < msg.step, OutreachMessage.message_id.is_not(None)).order_by(OutreachMessage.step))).scalars().first()
    return {"In-Reply-To": first, "References": first} if first else {}


async def run_email_send(ctx: AgentContext, message_id: uuid.UUID) -> dict[str, Any]:
    """Worker handler for `email_send`: re-check everything, respect the daily cap, send, record."""
    async with session_factory()() as db:
        msg = await db.get(OutreachMessage, message_id)
        tenant = await db.get(Tenant, ctx.tenant.id)
        if msg is None or msg.tenant_id != ctx.tenant.id:
            return {"skipped": "message deleted"}
        if msg.status != "scheduled":
            return {"skipped": f"message is {msg.status}"}  # unscheduled, rejected or suppressed after approval
        if await is_suppressed(db, tenant.id, msg.lead_email):
            msg.status, msg.error = "skipped", "Address is on the suppression list"
            await db.commit()
            return {"skipped": "suppressed"}
        replied = (await db.execute(select(OutreachMessage.id).where(
            OutreachMessage.tenant_id == tenant.id, OutreachMessage.lead_email == msg.lead_email,
            OutreachMessage.status == "replied").limit(1))).scalar_one_or_none()
        if replied is not None and msg.step > 1:
            msg.status, msg.error = "skipped", "The lead already replied; follow-up not sent"
            await db.commit()
            return {"skipped": "replied"}

        cfg = outreach_settings(tenant)
        tz = ZoneInfo(tenant.timezone or "UTC")
        day_start = utcnow().astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(utcnow().tzinfo)
        if await sent_on_day(db, tenant, day_start) >= cfg["daily_cap"]:
            tomorrow = _local_window(tenant, day_start + timedelta(days=1))
            msg.scheduled_at = tomorrow
            await enqueue(db, tenant_id=tenant.id, type="email_send", payload={"message_id": str(msg.id)}, available_at=tomorrow,
                          max_attempts=4, dedupe_key=f"email_send:{msg.id}:{tomorrow.date().isoformat()}")
            await db.commit()
            return {"deferred": tomorrow.isoformat(), "reason": f"daily cap of {cfg['daily_cap']} reached"}

        conn = await db.get(Connection, msg.connection_id) if msg.connection_id else None
        if conn is None or conn.tenant_id != tenant.id:
            msg.status, msg.error = "failed", "No email (SMTP) connection: pick one in the Outreach Writer agent"
            await db.commit()
            return {"failed": msg.error}
        msg.status = "sending"
        await db.commit()

        unsub = unsubscribe_url(tenant.id, msg.lead_email)
        headers = {"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
                   **(await _thread_headers(db, msg))}
        try:
            message_ref = await send_email(conn, to=msg.lead_email, subject=msg.subject, text=compose_body(tenant, msg), fetcher=ctx.fetcher,
                                           headers=headers, from_name=(conn.config or {}).get("from_name") or None,
                                           reply_to=(conn.config or {}).get("reply_to") or None)
        except DeliveryError as exc:
            msg.status = "scheduled" if exc.retryable else "failed"
            msg.error = str(exc)[:500]
            conn.last_error = msg.error
            if not exc.retryable:
                db.add(Notification(tenant_id=tenant.id, kind="connection_error", title=f"Outreach email to {msg.lead_email} failed",
                                    body=msg.error, link="/outreach"))
            await db.commit()
            if exc.retryable:
                raise RetryableError(f"SMTP temporarily unavailable: {exc}", retry_after_s=300) from exc
            return {"failed": msg.error}
        msg.status, msg.sent_at, msg.message_id, msg.error = "sent", utcnow(), message_ref, None
        conn.last_used_at, conn.last_error = utcnow(), None
        audit(db, tenant_id=tenant.id, actor_type="agent", actor_id="outreach", action="outreach.sent", entity="outreach_message",
              entity_id=msg.id, detail={"to": msg.lead_email, "campaign": msg.campaign, "step": msg.step, "subject": msg.subject[:120]})
        await db.commit()
    return {"sent": msg.lead_email, "campaign": msg.campaign, "step": msg.step}

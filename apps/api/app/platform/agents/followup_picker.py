"""followup_picker (Lead Room): the start of a follow-up workflow. Picks leads whose campaign email (step N) was sent
at least `wait_days` ago and who have not replied, unsubscribed or already received step N+1, and hands them to the
Outreach Writer (set to step N+1) with the previous email attached. Input items are ignored."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.core.db import session_factory, utcnow
from app.models import OutreachMessage
from app.platform.flow import FlowItem
from app.platform.outreach import is_suppressed


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    campaign = (cfg.get("campaign") or "outreach").strip()
    from_step = int(cfg.get("from_step", 1))
    cutoff = utcnow() - timedelta(days=float(cfg.get("wait_days", 4)))
    limit = int(cfg.get("max_items", 50))
    out: list[FlowItem] = []
    async with session_factory()() as db:
        sent = (await db.execute(select(OutreachMessage).where(
            OutreachMessage.tenant_id == ctx.tenant.id, OutreachMessage.campaign == campaign, OutreachMessage.step == from_step,
            OutreachMessage.status == "sent", OutreachMessage.sent_at <= cutoff).order_by(OutreachMessage.sent_at))).scalars().all()
        for msg in sent:
            if len(out) >= limit:
                break
            later = (await db.execute(select(OutreachMessage.id).where(
                OutreachMessage.tenant_id == ctx.tenant.id, OutreachMessage.lead_email == msg.lead_email,
                ((OutreachMessage.campaign == campaign) & (OutreachMessage.step > from_step)) | (OutreachMessage.status == "replied"),
            ).limit(1))).scalar_one_or_none()
            if later is not None or await is_suppressed(db, ctx.tenant.id, msg.lead_email):
                continue
            lead = dict(msg.lead or {})
            out.append(FlowItem(title=msg.company or msg.lead_email, url=msg.website, summary=lead.get("summary"),
                                data={**lead, "email": msg.lead_email, "previous_subject": msg.subject, "previous_body": msg.body,
                                      "previous_sent_at": msg.sent_at.isoformat() if msg.sent_at else None}))
    await ctx.log(f"{len(out)} lead(s) due a follow-up (step {from_step + 1}) in campaign '{campaign}'")
    return out

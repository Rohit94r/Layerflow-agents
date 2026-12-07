"""Lead Room outreach tables.

OutreachMessage: one email to one lead (a campaign step). Agents only ever create drafts (`pending_review`); a person
approves, edits or rejects them in the dashboard, and only approved messages are sent by the worker (`email_send` job),
under the workspace's daily cap and suppression list.

EmailSuppression: addresses that must never be emailed again by this workspace (unsubscribed, bounced, asked not to
be contacted, or added by hand). Checked when a draft is written and again right before sending."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, JSONType, UTCDateTime, new_id, utcnow

# pending_review → approved → (scheduled) → sending → sent | failed
#                ↘ rejected            sent → replied (stops follow-ups)    any → skipped (suppressed / duplicate)
OUTREACH_STATUSES = ("pending_review", "approved", "scheduled", "sending", "sent", "failed", "rejected", "skipped", "replied")


class OutreachMessage(Base):
    __tablename__ = "outreach_messages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "campaign", "step", "lead_email"),
        Index("outreach_tenant_status_idx", "tenant_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="SET NULL"))
    connection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("connections.id", ondelete="SET NULL"))
    campaign: Mapped[str] = mapped_column(String(80), nullable=False, default="default")
    step: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 1 = first email, 2+ = follow-ups
    lead_email: Mapped[str] = mapped_column(String(320), nullable=False)  # always lower-case
    lead_name: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending_review")
    lead: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)  # snapshot of the lead's data
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    replied_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    message_id: Mapped[str | None] = mapped_column(Text)  # RFC 5322 Message-ID of the sent email (threads follow-ups)
    error: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow)


class EmailSuppression(Base):
    __tablename__ = "email_suppressions"
    __table_args__ = (UniqueConstraint("tenant_id", "email"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)  # lower-case; "@domain.com" blocks a whole domain
    reason: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")  # unsubscribed | bounced | manual | replied
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

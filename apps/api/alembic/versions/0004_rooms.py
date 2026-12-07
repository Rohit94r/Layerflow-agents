"""Rooms: the platform is now the SEO Room + Lead Room product; the old single-tenant newsroom is removed.

- drops the newsroom tables (articles and everything hanging off them, sources/feeds/topics, evals, prompt versions,
  site pages, social posts, publications) and the `article_id` columns on jobs, job events and model runs
- drops tenants.blueprint (rooms are recorded in kv_state as "room:<key>")
- adds content scheduling (content_items.scheduled_at, publish_to)
- adds the Lead Room outreach tables (outreach_messages, email_suppressions)
- adds the job indexes used by the operator dashboard

DESTRUCTIVE: newsroom articles are deleted. Back up the database before upgrading an old install
(scripts/vps/backup.sh). There is no downgrade: restore the backup instead.

Revision ID: 0004_rooms
Revises: 0003_platform
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.core.db import JSONType, UTCDateTime

revision: str = "0004_rooms"
down_revision: str | None = "0003_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Children before parents (foreign keys).
NEWSROOM_TABLES = ("article_versions", "research_packs", "review_actions", "publications", "social_posts", "articles", "topics",
                   "feed_items", "sources", "eval_runs", "eval_cases", "prompt_versions", "site_pages")


def upgrade() -> None:
    op.drop_index("jobs_article_idx", table_name="jobs")
    op.drop_index("job_events_article_idx", table_name="job_events")
    for table in ("jobs", "job_events", "model_runs"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("article_id")
    op.create_index("jobs_tenant_created_idx", "jobs", ["tenant_id", "created_at"])
    op.create_index("job_events_job_idx", "job_events", ["job_id", "id"])

    for table in NEWSROOM_TABLES:
        op.drop_table(table)

    with op.batch_alter_table("tenants") as batch:
        batch.drop_column("blueprint")

    with op.batch_alter_table("content_items") as batch:
        batch.add_column(sa.Column("scheduled_at", UTCDateTime()))
        batch.add_column(sa.Column("publish_to", JSONType, nullable=False, server_default=sa.text("'[]'")))

    op.create_table(
        "outreach_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("pipeline_runs.id", ondelete="SET NULL")),
        sa.Column("connection_id", sa.Uuid(), sa.ForeignKey("connections.id", ondelete="SET NULL")),
        sa.Column("campaign", sa.String(80), nullable=False, server_default="default"),
        sa.Column("step", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("lead_email", sa.String(320), nullable=False),
        sa.Column("lead_name", sa.Text()),
        sa.Column("company", sa.Text()),
        sa.Column("website", sa.Text()),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending_review"),
        sa.Column("lead", JSONType, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("scheduled_at", UTCDateTime()),
        sa.Column("sent_at", UTCDateTime()),
        sa.Column("replied_at", UTCDateTime()),
        sa.Column("message_id", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.Column("reviewed_by", sa.Uuid()),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "campaign", "step", "lead_email"),
    )
    op.create_index("outreach_tenant_status_idx", "outreach_messages", ["tenant_id", "status", "created_at"])

    op.create_table(
        "email_suppressions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("reason", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "email"),
    )

    # Old installs: the newsroom module no longer exists; every workspace keeps workflows + data.
    import json

    conn = op.get_bind()
    tenants = sa.table("tenants", sa.column("id", sa.Uuid()), sa.column("modules", JSONType))
    for tid, modules in conn.execute(sa.select(tenants.c.id, tenants.c.modules)).all():
        mods = modules if isinstance(modules, list) else json.loads(modules or "[]")
        kept = list(dict.fromkeys(["pipelines", "datasets", *(m for m in mods if m in ("assistant",))]))
        if kept != mods:
            conn.execute(tenants.update().where(tenants.c.id == tid).values(modules=kept))


def downgrade() -> None:
    raise RuntimeError("0004_rooms removed the newsroom tables and cannot be undone: restore the database backup taken before upgrading")

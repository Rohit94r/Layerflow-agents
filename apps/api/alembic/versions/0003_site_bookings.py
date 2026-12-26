"""Website demo/consultation bookings (public Anetazo site).

Guarded: a database created by 0001 after this model existed already has the table.

Revision ID: 0003_site_bookings
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_site_bookings"
down_revision = "0002_workspace_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "site_bookings" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "site_bookings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("slot_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("slot_label", sa.Text(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("company", sa.String(160), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("guests", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("page", sa.Text(), nullable=False),
        sa.Column("ip", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("notified", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("site_bookings_created_idx", "site_bookings", ["created_at"])


def downgrade() -> None:
    op.drop_table("site_bookings")

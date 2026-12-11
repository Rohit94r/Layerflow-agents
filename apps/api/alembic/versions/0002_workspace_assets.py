"""Workspace assets: image and blog templates uploaded at onboarding.

Guarded: a database created by 0001 after this model existed already has the table.

Revision ID: 0002_workspace_assets
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002_workspace_assets"
down_revision = "0001_aentazo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "workspace_assets" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "workspace_assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.String(128), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer()),
        sa.Column("height", sa.Integer()),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("meta", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("workspace_assets_tenant_idx", "workspace_assets", ["tenant_id", "kind", "created_at"])


def downgrade() -> None:
    if "workspace_assets" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_index("workspace_assets_tenant_idx", table_name="workspace_assets")
        op.drop_table("workspace_assets")

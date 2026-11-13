"""Add integration secret lifecycle metadata.

Revision ID: 0010_integration_secret_lifecycle
Revises: 0009_usage_ledger
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

from app.core.db import UTCDateTime

revision: str = "0010_integration_secret_lifecycle"
down_revision: str | None = "0009_usage_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("integration_secrets")}
    if "key_id" not in columns:
        op.add_column("integration_secrets", sa.Column("key_id", sa.String(length=64), nullable=False, server_default="v1"))
    if "last_used_at" not in columns:
        op.add_column("integration_secrets", sa.Column("last_used_at", UTCDateTime()))
    if "last_tested_at" not in columns:
        op.add_column("integration_secrets", sa.Column("last_tested_at", UTCDateTime()))
    if "revoked_at" not in columns:
        op.add_column("integration_secrets", sa.Column("revoked_at", UTCDateTime()))
    if "created_at" not in columns:
        op.add_column("integration_secrets", sa.Column("created_at", UTCDateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")))


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("integration_secrets")}
    for name in ("created_at", "revoked_at", "last_tested_at", "last_used_at", "key_id"):
        if name in columns:
            op.drop_column("integration_secrets", name)

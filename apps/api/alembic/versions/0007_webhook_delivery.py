"""Tenant webhook subscriptions and durable delivery history.

Revision ID: 0007_webhook_delivery
Revises: 0006_tenant_deletion_requests
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from app.core.db import Base
from app import models  # noqa: F401 - register metadata

revision: str = "0007_webhook_delivery"
down_revision: str | None = "0006_tenant_deletion_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = {"webhook_subscriptions", "webhook_deliveries"}


def upgrade() -> None:
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES:
            table.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES:
            table.drop(op.get_bind(), checkfirst=True)

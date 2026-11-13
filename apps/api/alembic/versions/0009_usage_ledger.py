"""Append-only billable usage ledger with transactional workflow-run reservations.

Revision ID: 0009_usage_ledger
Revises: 0008_automation_pinning
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from app.core.db import Base
from app import models  # noqa: F401 - register metadata

revision: str = "0009_usage_ledger"
down_revision: str | None = "0008_automation_pinning"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = {"usage_ledger"}


def upgrade() -> None:
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES:
            table.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES:
            table.drop(op.get_bind(), checkfirst=True)

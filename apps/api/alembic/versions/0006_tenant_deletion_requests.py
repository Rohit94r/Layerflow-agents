"""Retain tenant deletion audit records outside the tenant data boundary.

Revision ID: 0006_tenant_deletion_requests
Revises: 0005_knowledge_storage_usage
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from app.core.db import Base
from app import models  # noqa: F401 - register model metadata

revision: str = "0006_tenant_deletion_requests"
down_revision: str | None = "0005_knowledge_storage_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    Base.metadata.tables["tenant_deletion_requests"].create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    Base.metadata.tables["tenant_deletion_requests"].drop(op.get_bind(), checkfirst=True)

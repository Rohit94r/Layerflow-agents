"""Versioned agent/workflow platform foundation.

Revision ID: 0004_agent_workflow_platform
Revises: 0003_multitenant_foundation
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

from app.core.db import Base
from app import models  # noqa: F401 - register platform model tables

revision: str = "0004_agent_workflow_platform"
down_revision: str | None = "0003_multitenant_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = {
    "api_keys",
    "knowledge_documents", "knowledge_versions", "knowledge_chunks",
    "agent_definitions", "agent_versions", "tenant_agents", "tool_definitions",
    "workflow_packs", "tenant_pack_installations", "workflow_definitions",
    "workflow_versions", "tenant_workflows", "workflow_runs", "workflow_step_runs",
    "automations", "approval_requests",
}


def upgrade() -> None:
    # This migration is the first release of these tables. Use the registered table
    # definitions so SQL types and constraints exactly match the ORM schema.
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES:
            table.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES:
            table.drop(op.get_bind(), checkfirst=True)

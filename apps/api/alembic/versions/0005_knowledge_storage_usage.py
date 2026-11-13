"""Track exact tenant knowledge storage bytes.

Revision ID: 0005_knowledge_storage_usage
Revises: 0004_agent_workflow_platform
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0005_knowledge_storage_usage"
down_revision: str | None = "0004_agent_workflow_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("knowledge_versions")}
    if "content_bytes" not in columns:
        op.add_column("knowledge_versions", sa.Column("content_bytes", sa.Integer(), nullable=False, server_default="0"))
    if bind.dialect.name == "postgresql":
        op.execute("UPDATE knowledge_versions SET content_bytes = octet_length(content_text)")
    else:
        op.execute("UPDATE knowledge_versions SET content_bytes = length(CAST(content_text AS BLOB))")
    run_columns = {column["name"] for column in sa.inspect(bind).get_columns("workflow_runs")}
    if "cancel_requested" not in run_columns:
        op.add_column("workflow_runs", sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("knowledge_versions")}
    if "content_bytes" in columns:
        op.drop_column("knowledge_versions", "content_bytes")
    run_columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workflow_runs")}
    if "cancel_requested" in run_columns:
        op.drop_column("workflow_runs", "cancel_requested")

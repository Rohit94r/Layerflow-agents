"""Pin automations to a published workflow version.

Revision ID: 0008_automation_pinning
Revises: 0007_webhook_delivery
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0008_automation_pinning"
down_revision: str | None = "0007_webhook_delivery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("automations")}
    if "workflow_version_id" not in columns:
        if op.get_bind().dialect.name == "sqlite":
            with op.batch_alter_table("automations") as batch:
                batch.add_column(sa.Column("workflow_version_id", sa.Uuid(), nullable=True))
                batch.create_foreign_key("fk_automations_workflow_version", "workflow_versions",
                                         ["workflow_version_id"], ["id"], ondelete="SET NULL")
        else:
            op.add_column("automations", sa.Column("workflow_version_id", sa.Uuid(), nullable=True))
            op.create_foreign_key("fk_automations_workflow_version", "automations", "workflow_versions",
                                  ["workflow_version_id"], ["id"], ondelete="SET NULL")
    op.execute("UPDATE automations SET workflow_version_id = (SELECT workflow_version_id FROM tenant_workflows WHERE tenant_workflows.id = automations.tenant_workflow_id) WHERE workflow_version_id IS NULL")


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("automations")}
    if "workflow_version_id" in columns:
        if op.get_bind().dialect.name == "sqlite":
            with op.batch_alter_table("automations") as batch:
                batch.drop_column("workflow_version_id")
        else:
            op.drop_constraint("fk_automations_workflow_version", "automations", type_="foreignkey")
            op.drop_column("automations", "workflow_version_id")

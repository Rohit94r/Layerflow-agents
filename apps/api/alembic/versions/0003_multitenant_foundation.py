"""Memberships, workspace sessions, and atomic platform bootstrap.

Revision ID: 0003_multitenant_foundation
Revises: 0002_source_catalog_and_images
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
import uuid

from app.core.db import UTCDateTime

revision: str = "0003_multitenant_foundation"
down_revision: str | None = "0002_images"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("status", sa.String(16), nullable=False, server_default="active"))
    op.add_column("users", sa.Column("platform_role", sa.String(32), nullable=False, server_default="user"))
    with op.batch_alter_table("sessions") as batch:
        batch.add_column(sa.Column("active_tenant_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_sessions_active_tenant_id_tenants", "tenants", ["active_tenant_id"], ["id"], ondelete="CASCADE"
        )
    bind = op.get_bind()
    for sess in bind.execute(sa.text("SELECT id, user_id FROM sessions")).mappings():
        tenant_id = bind.execute(sa.text("SELECT tenant_id FROM users WHERE id = :uid"), {"uid": sess["user_id"]}).scalar_one()
        bind.execute(sa.text("UPDATE sessions SET active_tenant_id = :tid WHERE id = :sid"), {"tid": tenant_id, "sid": sess["id"]})

    op.create_table(
        "tenant_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_tenant_memberships_tenant_user"),
    )
    op.create_index("tenant_memberships_user_active_idx", "tenant_memberships", ["user_id", "active"])
    for user in bind.execute(sa.text("SELECT id, tenant_id, role, active, created_at FROM users")).mappings():
        bind.execute(
            sa.text("INSERT INTO tenant_memberships (id, tenant_id, user_id, role, active, created_at) "
                    "VALUES (:id, :tid, :uid, :role, :active, :created)"),
            {"id": uuid.uuid4() if bind.dialect.name == "postgresql" else uuid.uuid4().hex,
             "tid": user["tenant_id"], "uid": user["id"], "role": user["role"], "active": user["active"], "created": user["created_at"]},
        )

    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("invited_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("accepted_at", UTCDateTime()),
        sa.Column("revoked_at", UTCDateTime()),
        sa.Column("created_at", UTCDateTime(), nullable=False),
    )
    op.create_index("invitations_tenant_email_idx", "invitations", ["tenant_id", "email"])

    op.create_table(
        "platform_installation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("setup_complete", sa.Boolean(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_platform_installation_singleton"),
    )
    op.execute(
        "INSERT INTO platform_installation (id, setup_complete) "
        "SELECT 1, EXISTS (SELECT 1 FROM users)"
    )
    op.create_table(
        "rate_limit_windows",
        sa.Column("key", sa.String(256), primary_key=True),
        sa.Column("window_started_at", UTCDateTime(), primary_key=True),
        sa.Column("hits", sa.Integer(), nullable=False),
    )
    op.create_index("rate_limit_windows_expires_idx", "rate_limit_windows", ["window_started_at"])
    op.execute(
        "UPDATE users SET platform_role = 'operator' WHERE id = "
        "(SELECT id FROM users ORDER BY created_at, id LIMIT 1) AND EXISTS (SELECT 1 FROM users)"
    )


def downgrade() -> None:
    op.drop_index("rate_limit_windows_expires_idx", table_name="rate_limit_windows")
    op.drop_table("rate_limit_windows")
    op.drop_table("platform_installation")
    op.drop_index("invitations_tenant_email_idx", table_name="invitations")
    op.drop_table("invitations")
    op.drop_index("tenant_memberships_user_active_idx", table_name="tenant_memberships")
    op.drop_table("tenant_memberships")
    with op.batch_alter_table("sessions") as batch:
        batch.drop_constraint("fk_sessions_active_tenant_id_tenants", type_="foreignkey")
        batch.drop_column("active_tenant_id")
    op.drop_column("users", "platform_role")
    op.drop_column("tenants", "status")

"""Aentazo initial schema (fresh install, e.g. a new Neon database).

Creates every table, index and constraint of the SQLAlchemy models (aentazo.models, which also registers the
workspace brain's tables), so a fresh database matches the code exactly (tests/test_migrations.py checks it).

Rules for the next schema change: add a new revision with explicit op.add_column / op.create_table calls (never
edit this one). Because this revision builds from the models, a brand-new database created after a later model
change already has the new column: guard later revisions with an existence check (see docs/setup/neon.md).

Revision ID: 0001_aentazo
"""

from __future__ import annotations

from alembic import op

revision = "0001_aentazo"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from aentazo import models  # noqa: F401  (registers every table on Base.metadata)
    from aentazo.core.db import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    from aentazo import models  # noqa: F401
    from aentazo.core.db import Base

    Base.metadata.drop_all(bind=op.get_bind())

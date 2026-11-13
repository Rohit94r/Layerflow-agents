"""The hand-written migrations must produce exactly the schema the ORM models describe."""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import UniqueConstraint

from app.core.db import Base

API_DIR = Path(__file__).resolve().parents[1]


def _config(db_file: Path) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "alembic"))
    cfg.attributes["url"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    cfg.attributes["configure_logger"] = False
    return cfg


def _orm_unique_columns(table) -> set[tuple[str, ...]]:
    out = {(c.name,) for c in table.columns if c.unique}
    for constraint in table.constraints:
        if isinstance(constraint, UniqueConstraint):
            out.add(tuple(sorted(c.name for c in constraint.columns)))
    return out


def _sqlite_unique_columns(con: sqlite3.Connection, table: str) -> set[tuple[str, ...]]:
    out: set[tuple[str, ...]] = set()
    for row in con.execute(f"PRAGMA index_list({table})"):
        _, name, unique, origin, _ = row
        if unique and origin == "u":
            cols = tuple(sorted(r[2] for r in con.execute(f"PRAGMA index_info({name})")))
            out.add(cols)
    return out


def _orm_indexes(table) -> set[tuple[str, tuple[str, ...]]]:
    return {(index.name, tuple(c.name for c in index.columns)) for index in table.indexes}


def _sqlite_indexes(con: sqlite3.Connection, table: str) -> set[tuple[str, tuple[str, ...]]]:
    out = set()
    for row in con.execute(f"PRAGMA index_list({table})"):
        name, origin = row[1], row[3]
        if origin == "c" and name and not name.startswith("sqlite_autoindex"):
            out.add((name, tuple(r[2] for r in con.execute(f"PRAGMA index_info({name})"))))
    return out


def _orm_foreign_keys(table) -> set[tuple[str, str, str, str]]:
    out = set()
    for column in table.columns:
        for fk in column.foreign_keys:
            out.add((column.name, fk.column.table.name, fk.column.name, (fk.ondelete or "").upper()))
    return out


def _sqlite_foreign_keys(con: sqlite3.Connection, table: str) -> set[tuple[str, str, str, str]]:
    def normalize(value: str | None) -> str:
        return "" if not value or value.upper() == "NO ACTION" else value.upper()

    return {(row[3], row[2], row[4], normalize(row[6])) for row in con.execute(f"PRAGMA foreign_key_list({table})")}


def test_migration_matches_models(tmp_path):
    db_file = tmp_path / "migrated.db"
    cfg = _config(db_file)
    command.upgrade(cfg, "head")

    con = sqlite3.connect(db_file)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'")}
        assert tables == set(Base.metadata.tables), tables ^ set(Base.metadata.tables)
        for name, table in Base.metadata.tables.items():
            cols = {r[1] for r in con.execute(f"PRAGMA table_info({name})")}
            assert cols == {c.name for c in table.columns}, (name, cols ^ {c.name for c in table.columns})
    finally:
        con.close()
    command.downgrade(cfg, "base")


def test_migration_indexes_unique_constraints_and_foreign_keys(tmp_path):
    db_file = tmp_path / "constraints.db"
    cfg = _config(db_file)
    command.upgrade(cfg, "head")

    con = sqlite3.connect(db_file)
    try:
        for name, table in Base.metadata.tables.items():
            assert _sqlite_indexes(con, name) == _orm_indexes(table), f"index mismatch on {name}"
            assert _sqlite_unique_columns(con, name) == _orm_unique_columns(table), f"unique-constraint mismatch on {name}"
            assert _sqlite_foreign_keys(con, name) == _orm_foreign_keys(table), f"foreign-key mismatch on {name}"
    finally:
        con.close()
    command.downgrade(cfg, "base")


def test_every_revision_upgrades_and_downgrades(tmp_path):
    db_file = tmp_path / "stepwise.db"
    cfg = _config(db_file)
    revisions = [script.revision for script in ScriptDirectory.from_config(cfg).walk_revisions()]
    assert revisions, "no alembic revisions discovered"
    for revision in reversed(revisions):
        command.upgrade(cfg, revision)
    for revision in revisions[1:]:
        command.downgrade(cfg, revision)
    command.downgrade(cfg, "base")

    con = sqlite3.connect(db_file)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'")}
        assert tables == set(), f"downgrade left tables behind: {sorted(tables)}"
    finally:
        con.close()


def test_multitenant_migration_backfills_existing_ten_workspace(tmp_path):
    db_file = tmp_path / "ten-upgrade.db"
    cfg = _config(db_file)
    command.upgrade(cfg, "0002_images")

    tenant_id, user_id, session_id = (uuid.uuid4().hex for _ in range(3))
    con = sqlite3.connect(db_file)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "INSERT INTO tenants (id, slug, name, timezone, settings, created_at) VALUES (?, 'ten', 'TEN', 'UTC', '{}', '2026-01-01T00:00:00+00:00')",
            (tenant_id,),
        )
        con.execute(
            "INSERT INTO users (id, tenant_id, email, name, password_hash, role, active, created_at) VALUES (?, ?, 'owner@ten.example', 'Owner', 'hash', 'owner', 1, '2026-01-01T00:00:00+00:00')",
            (user_id, tenant_id),
        )
        con.execute(
            "INSERT INTO sessions (id, user_id, token_hash, expires_at, created_at) VALUES (?, ?, 'token-hash', '2027-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')",
            (session_id, user_id),
        )
        con.commit()
    finally:
        con.close()

    command.upgrade(cfg, "head")
    con = sqlite3.connect(db_file)
    try:
        membership = con.execute("SELECT tenant_id, user_id, role, active FROM tenant_memberships").fetchone()
        assert membership == (tenant_id, user_id, "owner", 1)
        session_tenant = con.execute("SELECT active_tenant_id FROM sessions WHERE id = ?", (session_id,)).fetchone()[0]
        assert session_tenant == tenant_id
        assert con.execute("SELECT platform_role FROM users WHERE id = ?", (user_id,)).fetchone()[0] == "operator"
        assert con.execute("SELECT setup_complete FROM platform_installation WHERE id = 1").fetchone()[0] == 1
    finally:
        con.close()
    command.downgrade(cfg, "base")

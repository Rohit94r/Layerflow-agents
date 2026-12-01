"""Database engine, session factory and portable column types.

Production and local development run on Neon (serverless PostgreSQL). Tests and offline development can run on
SQLite; the column types below keep the schema identical on both (JSONB on Postgres, JSON on SQLite; UTC-aware
timestamps).

Neon connection strings are used exactly as copied from the Neon console
(`postgresql://user:pass@ep-…[-pooler].region.aws.neon.tech/db?sslmode=require&channel_binding=require`):
`normalize_url()` switches them to the asyncpg driver, turns `sslmode` into asyncpg's `ssl`, drops libpq-only
parameters, and on pooled (`-pooler`, PgBouncer transaction mode) hosts disables prepared-statement caching and
gives every prepared statement a unique name, which transaction pooling requires.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import JSON, BigInteger, DateTime, Integer, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from aentazo.core.config import get_settings

JSONType = JSON().with_variant(JSONB(), "postgresql")
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC timestamps on every backend (SQLite drops tzinfo otherwise)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        value = value.astimezone(UTC)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _sqlite_pragmas(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=15000")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


SSL_MODES = ("require", "verify-ca", "verify-full", "prefer", "allow")


def _unique_statement_name() -> str:
    return f"__asyncpg_{uuid.uuid4().hex}__"


def normalize_url(url: str) -> tuple[str, dict[str, Any]]:
    """Any Postgres URL (Neon pooled or direct, plain postgres://) → (SQLAlchemy asyncpg URL, connect_args).
    SQLite URLs pass through unchanged."""
    u = (url or "").strip()
    if not u or u.startswith("sqlite"):
        return u, {}
    for prefix in ("postgres://", "postgresql://", "postgres+asyncpg://"):
        if u.startswith(prefix):
            u = "postgresql+asyncpg://" + u[len(prefix):]
            break
    parts = urlsplit(u)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    sslmode = (query.pop("sslmode", "") or "").lower()
    ssl_param = (query.pop("ssl", "") or "").lower()
    for libpq_only in ("channel_binding", "options", "target_session_attrs", "application_name"):
        query.pop(libpq_only, None)
    host = (parts.hostname or "").lower()
    connect_args: dict[str, Any] = {}
    if sslmode in SSL_MODES or ssl_param in (*SSL_MODES, "true", "1") or host.endswith(".neon.tech"):
        connect_args["ssl"] = "require"
    if "-pooler" in host or (query.pop("pgbouncer", "") or "").lower() == "true":
        # PgBouncer in transaction mode: no statement caches, unique prepared-statement names.
        query["prepared_statement_cache_size"] = "0"
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_name_func"] = _unique_statement_name
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)), connect_args


def migration_url() -> str:
    """The URL migrations run on: Neon's direct (non-pooled) connection when configured."""
    s = get_settings()
    return (s.database_url_direct or s.database_url).strip()


def init_engine(url: str | None = None) -> AsyncEngine:
    global _engine, _sessionmaker
    settings = get_settings()
    url, connect_args = normalize_url(url or settings.database_url)
    kwargs: dict = {"echo": settings.db_echo, "future": True}
    if url.startswith("sqlite"):
        db_path = url.split("///", 1)[-1]
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"timeout": 15}
    else:
        # Neon closes idle connections when the compute scales to zero: pre-ping and recycle keep the pool healthy.
        kwargs.update(pool_size=max(1, settings.db_pool_size), max_overflow=max(1, settings.db_pool_size), pool_pre_ping=True,
                      pool_recycle=300, connect_args=connect_args)
    _engine = create_async_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(_engine.sync_engine, "connect", _sqlite_pragmas)
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False, autoflush=False)
    return _engine


def get_engine() -> AsyncEngine:
    if _engine is None:
        init_engine()
    assert _engine is not None
    return _engine


def session_factory() -> async_sessionmaker[AsyncSession]:
    if _sessionmaker is None:
        init_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def get_session() -> AsyncIterator[AsyncSession]:
    async with session_factory()() as session:
        yield session


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None

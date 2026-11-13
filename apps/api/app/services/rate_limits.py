"""Database-backed fixed-window rate limits shared by API replicas."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.models import RateLimitWindow


async def hit_shared(db: AsyncSession, key: str, limit: int, window_s: int) -> tuple[bool, float]:
    now = utcnow()
    epoch = now.timestamp()
    window_epoch = math.floor(epoch / window_s) * window_s
    window_start = datetime.fromtimestamp(window_epoch, tz=UTC)
    table = RateLimitWindow.__table__
    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    insert = sqlite_insert if dialect == "sqlite" else pg_insert
    stmt = insert(table).values(key=key, window_started_at=window_start, hits=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.key, table.c.window_started_at],
        set_={"hits": table.c.hits + 1},
    ).returning(table.c.hits)
    hits = int((await db.execute(stmt)).scalar_one())
    await db.commit()
    retry_after = max(0.0, window_epoch + window_s - epoch)
    return hits <= limit, retry_after if hits > limit else 0.0

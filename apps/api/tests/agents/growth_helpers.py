"""Helpers for the SEO room's growth agents (content_refresher, social_repurposer, cannibalization_checker): published content with
real dates, quality and publications, and SEO-room datasets built from the room's own field specs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from aentazo.core.db import session_factory
from aentazo.harness.registry import get_registry
from aentazo.models import ContentItem
from aentazo.platform.content import make_variant
from tests.agents.seo_team_helpers import make_dataset


async def article(tenant, title: str, body: str, *, slug: str, status: str = "published", days_old: int = 0, seo: dict[str, Any] | None = None,
                  quality: dict[str, Any] | None = None, images: list[dict[str, Any]] | None = None, url: str | None = None) -> str:
    when = datetime.now(UTC) - timedelta(days=days_old)
    pubs = [{"connection_id": "c0", "connection_name": "Site", "kind": "webhook", "format": "article", "status": "published", "url": url,
             "error": None, "at": when.isoformat()}] if url else []
    async with session_factory()() as db:
        row = ContentItem(tenant_id=tenant.id, title=title, slug=slug, summary=body[:200], status=status, variants=[make_variant("article", body, title)],
                          seo=seo, quality=quality, images=images or [], source_text=body, publications=pubs,
                          published_at=when if status == "published" else None, created_at=when)
        db.add(row)
        await db.commit()
        return str(row.id)


async def seo_dataset(tenant, slug: str, rows: list[dict[str, Any]]) -> str:
    spec = next(d for d in get_registry().teams["seo"].datasets if d["slug"] == slug)
    return await make_dataset(tenant, slug, spec["key_field"], spec["fields"], rows)

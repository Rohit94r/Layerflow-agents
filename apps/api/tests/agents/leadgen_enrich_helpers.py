"""Helpers for the lead source / enrichment tests: datasets as the Lead Room creates them, a maps connection, a second
workspace. Test data lives in the tests only."""

from __future__ import annotations

from typing import Any

from aentazo.core.db import session_factory
from aentazo.harness.registry import get_registry
from aentazo.models import Connection, Tenant
from aentazo.platform.connections import write_config
from tests.agents.seo_team_helpers import make_dataset


def team_dataset_spec(slug: str) -> tuple[str, list[dict[str, Any]]]:
    d = next(d for d in get_registry().teams["leads"].datasets if d["slug"] == slug)
    return d["key_field"], [dict(f) for f in d["fields"]]


async def room_dataset(tenant, slug: str, rows: list[dict[str, Any]] | None = None) -> str:
    key, fields = team_dataset_spec(slug)
    return await make_dataset(tenant, slug, key, fields, rows or [])


async def maps_connection(tenant, kind: str = "serpapi", **values: str) -> str:
    values = values or {"api_key": "serp-test-key"}
    async with session_factory()() as db:
        c = Connection(tenant_id=tenant.id, name=f"{kind} test", kind=kind, config={})
        write_config(c, values, partial=False)
        db.add(c)
        await db.commit()
        return str(c.id)


async def other_tenant(slug: str = "beta") -> Tenant:
    async with session_factory()() as db:
        t = Tenant(slug=slug, name=slug.title(), timezone="Asia/Kolkata", settings={}, plan="enterprise")
        db.add(t)
        await db.commit()
        await db.refresh(t)
        return t


async def rows_by_key(dataset_id: str) -> dict[str, dict[str, Any]]:
    from tests.agents.seo_team_helpers import dataset_rows

    return {r["key"]: r for r in await dataset_rows(dataset_id)}

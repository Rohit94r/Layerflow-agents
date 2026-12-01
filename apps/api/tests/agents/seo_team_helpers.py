"""Helpers for the SEO planning agent tests: run a primary agent as its whole team (aentazo.harness.teams.run_primary)
outside a pipeline, and create datasets / content rows directly. Test data lives in the tests only."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any

from aentazo.harness.registry import get_registry
from aentazo.harness.teams import run_primary
from aentazo.core.agent import AgentContext, TenantSnapshot
from aentazo.core.db import session_factory
from aentazo.models import ContentItem, Dataset
from aentazo.platform.content import make_variant
from aentazo.platform.datasets import upsert_record
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import RunContext, StepAgent
from aentazo.providers.registry import get_provider

DOMAIN = "collegeapplier.example.com"
SITE = f"https://{DOMAIN}"

COLLEGE_FIELDS = [
    {"key": "name", "label": "College", "type": "text"},
    {"key": "city", "label": "City", "type": "text"},
    {"key": "courses", "label": "Courses", "type": "list"},
    {"key": "fees_total", "label": "Total fees", "type": "currency", "unit": "₹"},
    {"key": "placement_rate", "label": "Placement rate", "type": "number", "unit": "%"},
    {"key": "nirf_rank", "label": "NIRF rank", "type": "number"},
    {"key": "entrance_exams", "label": "Entrance exams", "type": "list"},
    {"key": "website", "label": "Website", "type": "url"},
]
# Test-only records (fictional names). Pune and Mumbai have ≥2 local fields for btech; Delhi has one; the
# Bengaluru record does not teach btech.
COLLEGES = [
    {"name": "Alpha Institute", "city": "Pune", "courses": ["B.Tech", "MBA"], "fees_total": 250000, "placement_rate": 91, "nirf_rank": 45,
     "website": "https://alpha.example.edu"},
    {"name": "Beta College", "city": "Mumbai", "courses": ["BTech"], "fees_total": 300000, "entrance_exams": ["MHT-CET", "JEE Main"]},
    {"name": "Gamma University", "city": "Delhi", "fees_total": 280000},
    {"name": "Delta School", "city": "Bengaluru", "courses": ["MBA"], "fees_total": 400000, "placement_rate": 88},
]


@asynccontextmanager
async def team_context(tenant, key: str, *, config: dict[str, Any] | None = None, persist: bool = False):
    """(rctx, validated config) for running primary agent `key` as its team."""
    from aentazo.platform.catalog import validate_config
    from tests.conftest import make_fetcher

    reg = get_registry()
    m = reg.get(key)
    assert m is not None and m.is_primary, reg.problems
    fetcher = make_fetcher()
    rctx = RunContext(
        agent_ctx=AgentContext(tenant=TenantSnapshot.of(tenant), provider=get_provider(), fetcher=fetcher),
        agent=StepAgent(id=str(uuid.uuid4()), name=m.name, kind=key, model="fast", tools=reg.tools_for(key), limits={}),
        persist=persist, workspace_name=tenant.name, workspace_domain=DOMAIN, step={}, step_no=1,
    )
    cfg = validate_config(key, dict(config or {}), require=False)
    try:
        yield rctx, cfg
    finally:
        await fetcher.close()


async def run_team(rctx, cfg: dict[str, Any], items: list[FlowItem] | None = None) -> list[FlowItem]:
    return list(await run_primary(rctx, cfg, list(items or [])))


async def make_dataset(tenant, slug: str, key_field: str, fields: list[dict[str, Any]], rows: list[dict[str, Any]]) -> str:
    async with session_factory()() as db:
        ds = Dataset(tenant_id=tenant.id, name=slug, slug=slug, key_field=key_field, fields=fields)
        db.add(ds)
        await db.flush()
        for r in rows:
            await upsert_record(db, ds, r, source_url=r.get("source_url"))
        await db.commit()
        return str(ds.id)


async def make_colleges(tenant) -> str:
    return await make_dataset(tenant, "colleges", "name", COLLEGE_FIELDS, COLLEGES)


async def make_content(tenant, title: str, body: str, *, slug: str, status: str = "published",
                       seo: dict[str, Any] | None = None) -> str:
    async with session_factory()() as db:
        row = ContentItem(tenant_id=tenant.id, title=title, slug=slug, summary=body[:200], status=status,
                          variants=[make_variant("article", body, title)], seo=seo, source_text=body)
        db.add(row)
        await db.commit()
        return str(row.id)


async def dataset_rows(dataset_id: str) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from aentazo.models import DatasetRecord

    async with session_factory()() as db:
        rows = (await db.execute(select(DatasetRecord).where(DatasetRecord.dataset_id == uuid.UUID(dataset_id)))).scalars()
        return [{"key": r.key, **(r.data or {})} for r in rows]

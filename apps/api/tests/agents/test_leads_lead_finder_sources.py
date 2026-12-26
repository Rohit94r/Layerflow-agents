"""Lead Finder with discovered sources: evidence, source_type and consent_basis on every lead, Maps listings as leads, the
yield of each source written back, robots-disallowed pages never read, duplicates merged to one row."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.leadgen_enrich_helpers import maps_connection, other_tenant, room_dataset, rows_by_key
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.leadgen_sites import BRIGHTPATH, DIRECTORY, RIDGELINE


async def test_finder_keeps_evidence_source_type_and_consent_and_reports_yield(tenant):
    leads_ds = await room_dataset(tenant, "leads")
    src_ds = await room_dataset(tenant, "lead-sources")
    conn = await maps_connection(tenant)
    cfg = {"start_urls": [f"{DIRECTORY}/directory"], "maps_queries": ["leadfixture dentists in Pune"], "maps_connection": [conn],
           "sources_dataset": src_ds, "leads_dataset": leads_ds, "max_urls": 10, "max_pages": 10, "business_only": True}
    async with team_context(tenant, "lead_finder", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    leads = [o.data for o in out]
    assert all(lead["consent_basis"] == "public_business_contact" and lead["source_type"] in ("directory", "maps", "website", "search")
               for lead in leads)
    assert all(lead["evidence"] and len(lead["evidence"]) <= 300 for lead in leads)
    names = sorted(lead["name"] for lead in leads)
    assert names.count("BrightPath Consulting") == 1, "the same business listed twice is one lead"
    assert "Ridgeline Dental Studio" in names and "Harbor Physio Clinic" in names, "Maps listings become leads"
    ridge = next(lead for lead in leads if lead["name"] == "Ridgeline Dental Studio")
    assert ridge["source_type"] == "maps" and names.count("Ridgeline Dental Studio") == 1 and ridge["website"]
    assert ridge["email"] == "hello@ridgeline-dental.example" and ridge["industry"] == "Dentist", "the clinic's own page was read too"
    assert not any("leaked" in str(lead.get("email")) for lead in leads), "robots.txt disallowed page never read"
    rows = await rows_by_key(leads_ds)
    assert sorted(rows) == sorted(lead["lead_id"] for lead in leads)
    assert all(r["consent_basis"] == "public_business_contact" and r["evidence"] for r in rows.values())
    sources = await rows_by_key(src_ds)
    directory = next(r for r in sources.values() if r.get("url") == f"{DIRECTORY}/directory")
    assert directory["leads_found"] == 2
    query_row = next(r for r in sources.values() if r.get("query") == "leadfixture dentists in Pune" and not r.get("url"))
    assert query_row["leads_found"] == 2
    assert check_output(get_registry().get("lead_finder"), out) == []


async def test_finder_rows_are_workspace_scoped(tenant):
    leads_ds = await room_dataset(tenant, "leads")
    cfg = {"start_urls": [f"{DIRECTORY}/directory"], "leads_dataset": leads_ds, "max_urls": 5, "max_pages": 5}
    async with team_context(tenant, "lead_finder", config=cfg, persist=True) as (rctx, config):
        await run_team(rctx, config, [])
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import DatasetRecord

    async with session_factory()() as db:
        recs = (await db.execute(select(DatasetRecord))).scalars().all()
    assert recs and all(r.tenant_id == tenant.id for r in recs)
    beta = await other_tenant()
    cfg_b = {"start_urls": [f"{DIRECTORY}/directory"], "leads_dataset": leads_ds, "max_urls": 5, "max_pages": 5}
    import pytest

    from aentazo.queue.jobs import PermanentError

    from aentazo.core.agent import AgentContext, TenantSnapshot  # noqa: F401

    with pytest.raises(PermanentError, match="dataset no longer exists"):
        async with team_context(beta, "lead_finder", config=cfg_b, persist=True) as (rctx, config):
            await run_team(rctx, config, [])
    assert not (await rows_by_key(leads_ds)).get("beta")


async def test_finder_settings_cover_source_discover(tenant):
    declared = {f["key"] for f in get_registry().get("lead_finder").config}
    assert {"maps_queries", "maps_connection", "sources_dataset", "max_sources"} <= declared
    assert BRIGHTPATH and RIDGELINE

"""Lead Enricher (lead_enricher) as its team: enrich_email → enrich_company → maps_enrich → @self. A logged waterfall, E.164
phones, missing_fields, nothing invented, re-runs do not duplicate the log, every row workspace-scoped; and the whole
chain lead_source_scout → lead_finder → lead_enricher through the team runner with the fixture sites."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.models import DatasetRecord
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import PermanentError
from tests.agents.leadgen_enrich_helpers import maps_connection, other_tenant, room_dataset, rows_by_key
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.leadgen_sites import BRIGHTPATH, DIRECTORY, DOWNCO, QUIETCO

ALL_FIELDS = {"email", "phone", "website", "industry", "company_size", "linkedin_url", "maps_url", "city"}


def raw(name, **kw):
    return FlowItem(title=name, url=f"{DIRECTORY}/directory", data={"name": name, "company": name, "source_url": f"{DIRECTORY}/directory",
                                                                     "source": "public_page", **kw})


def leads():
    return [raw("BrightPath Consulting", email="hello@brightpath.example", phone="020 5550 0199", website=BRIGHTPATH),
            raw("Quiet Co", phone="098200 33333", website=QUIETCO),
            raw("Down Co", phone="+91 98200 44444", website=DOWNCO),
            raw("No Site Co", phone="+919820055555")]


async def run_enricher(tenant, items, **cfg):
    leads_ds = cfg.pop("leads_dataset", None) or await room_dataset(tenant, "leads")
    log_ds = cfg.pop("enrichment_dataset", None) or await room_dataset(tenant, "lead-enrichment-log")
    config = {"leads_dataset": leads_ds, "enrichment_dataset": log_ds, **cfg}
    async with team_context(tenant, "lead_enricher", config=config, persist=True) as (rctx, c):
        out = await run_team(rctx, c, items)
    return out, leads_ds, log_ds, rctx


async def test_enricher_waterfall_missing_fields_and_log(tenant):
    out, leads_ds, log_ds, rctx = await run_enricher(tenant, leads())
    bright, quiet, down, nosite = (o.data for o in out)
    assert bright["phone_normalized"] == "+912055500199"
    assert bright["industry"] == "Management consulting" and bright["company_size"] == "11-50" and bright["email_status"] == "valid_mx"
    assert bright["email"] == "hello@brightpath.example", "the value from the source is kept"
    assert bright["missing_fields"] == ["maps_url"], bright["missing_fields"]
    assert quiet["phone_normalized"] == "+919820033333"
    assert set(quiet["missing_fields"]) == ALL_FIELDS - {"phone", "website"}, "nothing invented: not found stays missing"
    assert not any(quiet.get(f) for f in ("industry", "company_size", "linkedin_url", "email", "city"))
    assert set(down["missing_fields"]) == ALL_FIELDS - {"phone", "website"} and "no_mx" not in str(down)
    assert {a["outcome"] for a in down["enrichment_attempts"] if a["step"] == "website"} == {"error"}
    assert "website" in nosite["missing_fields"] and {a["outcome"] for a in nosite["enrichment_attempts"] if a["step"] == "website"} == {"skipped"}
    assert all(a["step"] == "provider" and a["outcome"] == "skipped" and a["provider"] == "none"
               for a in quiet["enrichment_attempts"] if a["step"] == "provider")
    assert {a["field"] for a in quiet["enrichment_attempts"] if a["step"] == "provider"} == set(quiet["missing_fields"])
    assert not any(a["step"] == "maps" for o in out for a in o.data["enrichment_attempts"]), "no maps connection: only a note"
    # leads dataset: enrichment fields saved; log: one row per attempt, ids stable
    rows = await rows_by_key(leads_ds)
    assert len(rows) == 4 and rows[bright["lead_id"]]["phone_normalized"] == bright["phone_normalized"]
    assert rows[quiet["lead_id"]]["missing_fields"] == quiet["missing_fields"]
    log = await rows_by_key(log_ds)
    assert len(log) == sum(len(o.data["enrichment_attempts"]) for o in out) > 0
    assert {r["outcome"] for r in log.values()} == {"found", "not_found", "skipped", "error"}
    assert all(r["lead_id"] in rows and r["attempt_id"].startswith("att_") and r["at"] for r in log.values())
    assert check_output(get_registry().get("lead_enricher"), out) == []
    # re-run on the same leads: no duplicate rows, same ids
    out2, *_ = await run_enricher(tenant, leads(), leads_dataset=leads_ds, enrichment_dataset=log_ds)
    assert [o.data["lead_id"] for o in out2] == [o.data["lead_id"] for o in out]
    assert len(await rows_by_key(log_ds)) == len(log) and len(await rows_by_key(leads_ds)) == 4


async def test_enricher_with_maps_connection_fills_only_matches_and_logs(tenant):
    conn = await maps_connection(tenant)
    items = [raw("Ridgeline Dental Studio", city="leadfixture Pune", email="front@ridgeline-dental.example")]
    out, _, log_ds, _ = await run_enricher(tenant, items, maps_connection=[conn])
    d = out[0].data
    assert d["maps_url"] == "https://www.google.com/maps/place/?q=place_id:fixture-place-1"
    assert d["phone"] and d["website"] == "https://ridgeline-dental.example" and d["industry"] == "Dentist"
    assert d["phone_normalized"].startswith("+91")
    assert any(r["step"] == "maps" and r["outcome"] == "found" for r in (await rows_by_key(log_ds)).values())
    assert d["email"] == "front@ridgeline-dental.example"


async def test_enricher_is_workspace_scoped(tenant):
    out, leads_ds, log_ds, _ = await run_enricher(tenant, leads())
    async with session_factory()() as db:
        recs = (await db.execute(select(DatasetRecord))).scalars().all()
    assert recs and all(r.tenant_id == tenant.id for r in recs)
    beta = await other_tenant()
    with pytest.raises(PermanentError, match="dataset no longer exists"):
        await run_enricher(beta, leads(), leads_dataset=leads_ds, enrichment_dataset=log_ds)
    beta_leads = await room_dataset(beta, "leads")
    beta_log = await room_dataset(beta, "lead-enrichment-log")
    await run_enricher(beta, [leads()[0]], leads_dataset=beta_leads, enrichment_dataset=beta_log)
    assert len(await rows_by_key(beta_leads)) == 1 and len(await rows_by_key(leads_ds)) == 4, "tenant A's rows are untouched"
    async with session_factory()() as db:
        by_ds = {}
        for r in (await db.execute(select(DatasetRecord))).scalars():
            by_ds.setdefault(r.tenant_id, set()).add(str(r.dataset_id))
    assert by_ds[beta.id] == {beta_leads, beta_log} and by_ds[tenant.id] == {leads_ds, log_ds}


async def test_enricher_declares_every_setting_its_substeps_read():
    declared = {f["key"] for f in get_registry().get("lead_enricher").config}
    assert {"leads_dataset", "enrichment_dataset", "default_country", "verify_email_dns", "enrich_from_website", "max_pages_per_company",
            "maps_connection", "region"} <= declared


async def test_end_to_end_scout_finder_enricher(tenant):
    conn = await maps_connection(tenant)
    leads_ds = await room_dataset(tenant, "leads")
    src_ds = await room_dataset(tenant, "lead-sources")
    log_ds = await room_dataset(tenant, "lead-enrichment-log")
    base = {"start_urls": [f"{DIRECTORY}/directory"], "maps_queries": ["leadfixture dentists in Pune"], "maps_connection": [conn],
            "sources_dataset": src_ds}
    async with team_context(tenant, "lead_source_scout", config=base, persist=True) as (rctx, c):
        await run_team(rctx, c, [])
    assert len(await rows_by_key(src_ds)) == 4
    finder = {**base, "leads_dataset": leads_ds, "max_urls": 10, "max_pages": 10, "business_only": True}
    async with team_context(tenant, "lead_finder", config=finder, persist=True) as (rctx, c):
        found = await run_team(rctx, c, [])
    assert sorted(o.data["name"] for o in found) == ["BrightPath Consulting", "Harbor Physio Clinic", "Quiet Co", "Ridgeline Dental Studio"]
    assert len(await rows_by_key(src_ds)) == 4, "re-reading the same sources adds no source rows"
    enr = {"leads_dataset": leads_ds, "enrichment_dataset": log_ds, "maps_connection": [conn]}
    async with team_context(tenant, "lead_enricher", config=enr, persist=True) as (rctx, c):
        done = await run_team(rctx, c, found)
    by_name = {o.data["name"]: o.data for o in done}
    assert by_name["BrightPath Consulting"]["industry"] == "Management consulting"
    assert by_name["BrightPath Consulting"]["email_status"] == "valid_mx"
    assert by_name["Quiet Co"]["missing_fields"] and not by_name["Quiet Co"].get("industry")
    assert by_name["Ridgeline Dental Studio"]["email_status"] == "valid_mx"
    rows = await rows_by_key(leads_ds)
    assert len(rows) == 4 and all(r["consent_basis"] == "public_business_contact" and r["evidence"] and "missing_fields" in r
                                  for r in rows.values())
    assert len(await rows_by_key(log_ds)) > 0
    assert not any("leaked" in str(o.data.get("email")) for o in done)


async def test_fully_enriched_lead_clears_stale_missing_fields(tenant):
    """dataset.upsert never erases earlier findings, but a lead that is now complete must not keep an old missing list."""
    first, leads_ds, log_ds, _ = await run_enricher(tenant, leads()[:1])
    lid = first[0].data["lead_id"]
    assert (await rows_by_key(leads_ds))[lid]["missing_fields"] == ["maps_url"]
    complete = raw("BrightPath Consulting", email="hello@brightpath.example", phone="020 5550 0199", website=BRIGHTPATH,
                   maps_url="https://maps.example/brightpath", city="Pune")
    again, *_ = await run_enricher(tenant, [complete], leads_dataset=leads_ds, enrichment_dataset=log_ds)
    assert again[0].data["lead_id"] == lid and again[0].data["missing_fields"] == []
    row = (await rows_by_key(leads_ds))[lid]
    assert row["missing_fields"] == [] and row["industry"] == "Management consulting", "cleared the list, kept the facts"

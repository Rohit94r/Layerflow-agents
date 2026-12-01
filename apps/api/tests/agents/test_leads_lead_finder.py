"""Lead Finder & Enricher (lead_finder) as its team: url_collect → page_fetch → lead_extract → (ai_extract off) → @self.
Public pages only (robots.txt respected), zero duplicates across pages, every lead with its source URL."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.ops_helpers import leads_fields
from tests.agents.seo_team_helpers import dataset_rows, make_dataset, run_team, team_context
from tests.fixtures.ops import LEADS


async def test_lead_finder_merges_duplicates_and_keeps_sources(tenant):
    ds = await make_dataset(tenant, "leads", "lead_id", leads_fields(), [])
    cfg = {"start_urls": [f"{LEADS}/directory"], "max_urls": 10, "max_pages": 10, "business_only": True, "leads_dataset": ds}
    async with team_context(tenant, "lead_finder", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    leads = [o.data for o in out]
    assert sorted(lead["name"] for lead in leads) == ["Alpha Coaching", "Beta Academy", "Gamma Tutors"]
    emails = [lead["email"] for lead in leads if lead["email"]]
    phones = [lead["phone"] for lead in leads if lead["phone"]]
    assert len(emails) == len(set(emails)) and len(phones) == len(set(phones)), "zero duplicates"
    assert "gamma.tutors@gmail.com" not in emails, "business contacts only"
    assert all(lead["source_url"] and lead["captured_at"] and lead["lead_id"].startswith("ld_") for lead in leads)
    alpha = next(lead for lead in leads if lead["name"] == "Alpha Coaching")
    assert alpha["city"] == "pune" and set(alpha["sources"]) == {f"{LEADS}/directory", f"{LEADS}/org/alpha"}
    assert not any("leaked" in str(lead.get("email")) for lead in leads), "robots.txt disallowed page never read"
    rows = await dataset_rows(ds)
    assert sorted(r["key"] for r in rows) == sorted(lead["lead_id"] for lead in leads)
    assert rctx.step["team"]["shared"]["report_facts"]["duplicates_merged"] == 1
    off = next(s for s in rctx.step["substeps"] if s["key"] == "ai_extract")
    assert off["status"] == "off", "the AI step is off by default"
    assert check_output(get_registry().get("lead_finder"), out) == []

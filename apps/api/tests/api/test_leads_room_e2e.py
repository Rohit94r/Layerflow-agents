"""The Lead room end to end through the real API, worker and agents on mocked websites (mock model, mocked internet only).

One Autopilot run finds leads on a directory page and on the free map listing, enriches and scores them by fixed rules, drafts
outreach and writes a report row. Finders that run late in the workflow save `new` leads that the next scheduled run (every few
hours) picks up from the Leads table, so a second run leaves nothing unscored and creates no duplicates."""

from __future__ import annotations

import pytest

from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher
from tests.fixtures.leadgen_sites import DIRECTORY
from tests.harness_helpers import activate, pipeline_id

API = "/api/v1"


@pytest.fixture(autouse=True)
def _net():
    set_fetcher_factory(make_fetcher)
    yield
    set_fetcher_factory(None)


async def _run(authed, worker, report):
    run = (await authed.post(f"{API}/pipelines/{pipeline_id(report, 'lead_full_autopilot')}/run")).json()
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{run['id']}")).json()
    steps = [(s.get("label"), s["status"], s.get("error")) for s in run["steps"]]
    assert not [s for s in steps if s[1] == "failed"], steps
    return run, steps


async def test_autopilot_fills_leads_with_scored_evidenced_rows_and_a_report(authed, worker):
    report = await activate(authed, "leads", overrides={
        "lead_finder": {"start_urls": [f"{DIRECTORY}/directory"], "max_urls": 10, "max_pages": 10},
        "lead_source_scout": {"start_urls": [f"{DIRECTORY}/directory"]},
        "lead_maps_finder": {"maps_queries": ["dental clinics in Pune"]},
        "lead_scorer": {"icp_industries": ["consulting", "dental"], "service_cities": ["pune"]},
    })
    await _run(authed, worker, report)
    run, steps = await _run(authed, worker, report)  # the next scheduled run
    res = (await authed.get(f"{API}/teams/leads/results")).json()
    tables = {t["slug"]: t for t in res["tables"]}
    leads = tables["leads"]["rows"]
    names = sorted(r["name"] for r in leads)
    assert names == ["BrightPath Consulting", "Quiet Co", "Ridgeline Dental Studio", "Smile Corner Clinic"], names
    for r in leads:
        assert r.get("evidence") and r.get("source_url") and r.get("consent_basis") == "public_business_contact"
        assert r.get("score") is not None and r.get("category") and r.get("reason") and r["status"] == "open", r
    by = {r["name"]: r for r in leads}
    assert by["BrightPath Consulting"]["score"] >= 40 and by["BrightPath Consulting"]["category"] in ("warm", "hot"), "a verified, in-area, ICP lead is not cold"
    assert by["Ridgeline Dental Studio"]["source_type"] == "maps" and by["Ridgeline Dental Studio"]["email"] == "hello@ridgeline-dental.example"
    reports = tables["lead-reports"]["rows"]
    assert reports and reports[-1]["leads_total"] == 4 and reports[-1]["summary"]
    assert tables["lead-sources"]["rows"], "the sources the room read are listed"

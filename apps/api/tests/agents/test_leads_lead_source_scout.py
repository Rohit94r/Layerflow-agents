"""Lead Source Scout (lead_source_scout) as its team: source_discover → (social_signal_scan off) → @self. A deterministic
yield score per source, rows upserted without duplicates, a ranked report."""

from __future__ import annotations

from datetime import timedelta

from aentazo.core.db import utcnow
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.leads.sources import yield_score
from tests.agents.leadgen_enrich_helpers import maps_connection, room_dataset, rows_by_key
from tests.agents.seo_team_helpers import run_team, team_context
from tests.fixtures.leadgen_sites import DIRECTORY


def test_yield_score_is_deterministic_and_bounded():
    now = utcnow()
    recent, old = (now - timedelta(days=2)).isoformat(), (now - timedelta(days=200)).isoformat()
    assert yield_score(20, recent, now) == 100 and yield_score(500, recent, now) == 100
    assert yield_score(10, recent, now) == 35 + 30 and yield_score(10, old, now) == 35
    assert yield_score(0, None, now) == 0 and yield_score("x", "garbage", now) == 0
    assert yield_score(20, recent, now, status="blocked") == 0
    assert yield_score(7, recent, now) == yield_score(7, recent, now)


async def test_scout_scores_sources_and_reports(tenant):
    old = (utcnow() - timedelta(days=45)).isoformat()
    ds = await room_dataset(tenant, "lead-sources", [
        {"source_id": "src_good", "url": f"{DIRECTORY}/directory", "source_type": "directory", "status": "active", "leads_found": 8,
         "last_checked": old},
        {"source_id": "src_blocked", "url": "https://blocked.leadgen.example/x", "source_type": "directory", "status": "blocked", "leads_found": 9}])
    conn = await maps_connection(tenant)
    cfg = {"sources_dataset": ds, "maps_queries": ["leadfixture dentists in Pune"], "maps_connection": [conn]}
    async with team_context(tenant, "lead_source_scout", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    rows = await rows_by_key(ds)
    # the directory row was refreshed by source_discover (last_checked now) and scored by the rules: 8 leads -> 28 + recency 30
    assert rows["src_good"]["yield_score"] == yield_score(8, rows["src_good"]["last_checked"], utcnow())
    assert rows["src_blocked"]["yield_score"] == 0 and rows["src_blocked"]["status"] == "blocked"
    assert all("yield_score" in r for r in rows.values())
    assert sum(1 for r in rows.values() if r.get("source_type") == "maps") == 3, "the query + 2 places"
    report = rctx.outputs["report"]
    assert "Lead sources" in report and f"{DIRECTORY}/directory" in report
    facts = rctx.step["team"]["shared"]["report_facts"]
    assert facts["sources_total"] == len(rows) and facts["top_sources"][0]["yield_score"] >= facts["top_sources"][-1]["yield_score"]
    assert check_output(get_registry().get("lead_source_scout"), out) == []
    # a second run changes nothing but timestamps: same rows, same scores
    async with team_context(tenant, "lead_source_scout", config=cfg, persist=True) as (rctx, config):
        await run_team(rctx, config, [])
    again = await rows_by_key(ds)
    assert sorted(again) == sorted(rows) and again["src_blocked"]["yield_score"] == 0


async def test_scout_declares_every_setting_its_substeps_read(tenant):
    reg = get_registry()
    declared = {f["key"] for f in reg.get("lead_source_scout").config}
    for k in ("start_urls", "search_queries", "maps_queries", "maps_connection", "sources_dataset", "signals_dataset", "results_per_query",
              "region", "language", "max_sources", "social_feeds", "signal_keywords", "signal_min_matches"):
        assert k in declared, k
    assert get_registry().get("lead_source_scout").uses_model is False

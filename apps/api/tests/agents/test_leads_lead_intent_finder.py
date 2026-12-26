"""Intent Lead Finder ("lead_intent_finder"): social_signal_scan → intent_to_lead → lead_dedupe → @self. Posts become prospects only
on a company's own site; community posts stay in the signals table."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures.leadgen_social import COMMUNITY


async def test_intent_finder_keeps_platform_posts_as_signals_and_company_posts_as_prospects(tenant):
    leads = await room_dataset(tenant, "leads")
    signals = await room_dataset(tenant, "lead-social-signals")
    cfg = {"social_feeds": [f"{COMMUNITY}/feed.xml"], "signal_keywords": ["crm"], "leads_dataset": leads, "signals_dataset": signals,
           "min_intent": "low", "platform_hosts": []}
    async with team_context(tenant, "lead_intent_finder", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    assert len(await dataset_rows(signals)) == 3
    prospects = await dataset_rows(leads)
    assert prospects, "the mocked community site is not a platform in the built-in list"
    assert all(r["status"] == "new" and r["source_type"] == "intent" and r["evidence"] and r["intent"] in ("high", "low") for r in prospects)
    assert not any("reddit" in str(r.get("website")) for r in prospects)
    assert check_output(get_registry().get("lead_intent_finder"), out) == []


async def test_platform_hosts_setting_keeps_a_community_out_of_the_leads(tenant):
    leads = await room_dataset(tenant, "leads")
    signals = await room_dataset(tenant, "lead-social-signals")
    cfg = {"social_feeds": [f"{COMMUNITY}/feed.xml"], "signal_keywords": ["crm"], "leads_dataset": leads, "signals_dataset": signals,
           "min_intent": "low", "platform_hosts": ["community.example.com"]}
    async with team_context(tenant, "lead_intent_finder", config=cfg, persist=True) as (rctx, config):
        await run_team(rctx, config, [])
    assert await dataset_rows(leads) == [] and len(await dataset_rows(signals)) == 3

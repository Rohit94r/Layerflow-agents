"""Maps Lead Finder ("lead_maps_finder"): osm_places → lead_dedupe → @self. Free OpenStreetMap listings become `new` leads with
evidence; businesses the room already has are skipped; each search reports how many leads it gave."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context


async def test_maps_finder_saves_new_leads_and_skips_known_ones(tenant):
    leads = await room_dataset(tenant, "leads", [{"lead_id": "ld_known", "name": "Smile Corner Clinic", "phone": "+919820055555",
                                                  "city": "pune", "status": "open"}])
    sources = await room_dataset(tenant, "lead-sources")
    cfg = {"maps_queries": ["dental clinics in Pune"], "leads_dataset": leads, "sources_dataset": sources}
    async with team_context(tenant, "lead_maps_finder", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    assert [o.data["name"] for o in out] == ["Ridgeline Dental Studio"], "Smile Corner is already worked on"
    rows = {r["key"]: r for r in await dataset_rows(leads)}
    new = next(r for k, r in rows.items() if k != "ld_known")
    assert new["status"] == "new" and new["consent_basis"] == "public_business_contact" and new["evidence"] and new["source_type"] == "maps"
    assert rows["ld_known"]["status"] == "open", "a known lead is never reset"
    src = (await dataset_rows(sources))[0]
    assert src["leads_found"] == 1 and src["query"] == "dental clinics in Pune"
    assert check_output(get_registry().get("lead_maps_finder"), out) == []

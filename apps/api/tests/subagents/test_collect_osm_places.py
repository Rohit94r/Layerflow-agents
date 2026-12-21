"""osm_places: the free Maps finder (OpenStreetMap through the public Overpass API)."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.leads.osm import overpass_query, parse_query, places_from, tags_for
from aentazo.platform.flow import FlowItem
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows
from tests.fixtures.leadgen_osm import OVERPASS_CALLS
from tests.harness_helpers import agent_call, run_agent


def test_query_parsing_and_tags_are_deterministic():
    assert parse_query("dental clinics in Pune") == ("dental clinics", "Pune")
    assert parse_query("plumbers", "Mumbai") == ("plumbers", "Mumbai")
    assert ("amenity", "dentist") in tags_for("dental clinics")
    ql = overpass_query("Pune", tags_for("dental clinics"), "dental clinics", 10)
    assert 'area[name="Pune"]' in ql and '"amenity"="dentist"' in ql and "out center tags" in ql
    assert overpass_query("Pune", [], "best top", 10) == "", "a search with no usable word is not sent"


def test_only_places_with_a_published_contact_are_kept():
    els = [{"type": "node", "id": 1, "tags": {"name": "A", "phone": "+91 98200 11111;+91 22"}},
           {"type": "node", "id": 2, "tags": {"name": "B"}}, {"type": "node", "id": 1, "tags": {"name": "A", "phone": "x"}},
           {"type": "node", "id": 3, "tags": {"contact:email": "x@y.example"}}]
    out = places_from(els)
    assert [p["name"] for p in out] == ["A"] and out[0]["phone"] == "+91 98200 11111"


async def test_osm_places_makes_lead_items_with_evidence_and_saves_the_source(tenant):
    OVERPASS_CALLS.clear()
    src = await room_dataset(tenant, "lead-sources")
    cfg = {"maps_queries": ["dental clinics in Pune", "dental clinics in Nowhere"], "sources_dataset": src}
    keep = FlowItem(title="keep me")
    async with agent_call(tenant, "osm_places", config=cfg, persist=True) as call:
        out = await run_agent(call, [keep])
    assert out[0] is keep
    leads = [i.data for i in out[1:]]
    assert sorted(d["name"] for d in leads) == ["Ridgeline Dental Studio", "Smile Corner Clinic"], "a place with no contact and a duplicate id are dropped"
    ridge = next(d for d in leads if d["name"] == "Ridgeline Dental Studio")
    assert ridge["email"] == "hello@ridgeline-dental.example" and ridge["phone"] == "+919820044444" and ridge["city"] == "pune"
    assert ridge["source_type"] == "maps" and ridge["source_url"].startswith("https://www.openstreetmap.org/") and "OpenStreetMap" in ridge["evidence"]
    assert len(OVERPASS_CALLS) == 2
    rows = await dataset_rows(src)
    assert len(rows) == 2 and all(r["source_type"] == "maps" for r in rows)
    assert check_output(call.manifest, out) == []


async def test_a_busy_overpass_server_is_a_note_not_a_failure(tenant):
    async with agent_call(tenant, "osm_places", config={"maps_queries": ["dental clinics in Busy"]}) as call:
        out = await run_agent(call, [])
    assert out == []


async def test_no_maps_searches_means_nothing_to_do(tenant):
    async with agent_call(tenant, "osm_places", config={}) as call:
        out = await run_agent(call, [FlowItem(title="x")])
    assert len(out) == 1 and call.rctx.tool_calls == 0

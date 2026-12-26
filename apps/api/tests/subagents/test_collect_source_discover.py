"""source_discover: start pages + learned sources + searches + Maps queries become source items, de-duplicated, capped
(reported), recorded in the lead-sources dataset; paused sources are skipped; no maps connection → note."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.leads.sources import source_id
from tests.agents.leadgen_enrich_helpers import maps_connection, room_dataset, rows_by_key
from tests.fixtures.leadgen_sites import DIRECTORY
from tests.harness_helpers import agent_call, run_agent


async def test_source_discover_builds_and_records_sources(tenant):
    ds = await room_dataset(tenant, "lead-sources")
    conn = await maps_connection(tenant)
    cfg = {"start_urls": [f"{DIRECTORY}/directory", f"{DIRECTORY}/directory/"], "maps_queries": ["leadfixture dentists in Pune"],
           "maps_connection": [conn], "sources_dataset": ds, "search_queries": ["leadsfixture coaching"]}
    async with agent_call(tenant, "source_discover", config=cfg, persist=True) as call:
        out = await run_agent(call, [])
    types = sorted(o.data["source_type"] for o in out)
    assert types == ["directory", "maps", "maps", "search", "search"], types
    place = next(o for o in out if o.data["source_type"] == "maps")
    assert place.url.endswith(".example") and place.data["maps"]["phone"]
    assert all(o.data["source_id"] == source_id(o.url) for o in out if o.data["source_type"] == "directory")
    assert len([o for o in out if o.url == f"{DIRECTORY}/directory"]) == 1, "the same canonical URL once"
    rows = await rows_by_key(ds)
    assert len(rows) == 6, "5 sources + the maps query itself"
    assert all(r["status"] == "active" and r["last_checked"] for r in rows.values())
    assert check_output(call.manifest, out) == []
    # run again: same rows, no duplicates
    async with agent_call(tenant, "source_discover", config=cfg, persist=True) as call:
        await run_agent(call, [])
    assert len(await rows_by_key(ds)) == 6


async def test_source_discover_uses_learned_rows_skips_paused_and_keeps_status(tenant):
    ds = await room_dataset(tenant, "lead-sources", [
        {"source_id": "src_old", "url": "https://a.leadgen.example/list", "source_type": "directory", "status": "active"},
        {"source_id": "src_paused", "url": "https://b.leadgen.example/list", "source_type": "directory", "status": "paused"}])
    async with agent_call(tenant, "source_discover", config={"sources_dataset": ds, "start_urls": [f"{DIRECTORY}/directory"]}, persist=True) as call:
        out = await run_agent(call, [])
    assert sorted(o.url for o in out) == ["https://a.leadgen.example/list", f"{DIRECTORY}/directory"]
    rows = await rows_by_key(ds)
    assert rows["src_paused"]["status"] == "paused", "a paused source keeps its status"


async def test_source_discover_cap_is_reported_and_maps_searches_use_free_openstreetmap(tenant):
    cfg = {"start_urls": [f"https://s{i}.leadgen.example/" for i in range(5)], "max_sources": 2, "maps_queries": ["leadfixture dentists"]}
    async with agent_call(tenant, "source_discover", config=cfg) as call:
        out = await run_agent(call, [])
    assert len(out) == 2 and call.shared["sources_capped"] == 3
    assert any("max_sources" in n for n in call.notes)
    assert not any("maps connection" in n.lower() for n in call.notes), "no maps connection is needed any more: OpenStreetMap is the free default"

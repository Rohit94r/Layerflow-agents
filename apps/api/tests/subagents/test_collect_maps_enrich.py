"""maps_enrich: Maps listing facts only for a matching company, only into empty fields; without a maps connection it only
notes and passes the items through; a failed search records an error and invents nothing."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from tests.agents.leadgen_enrich_helpers import maps_connection
from tests.harness_helpers import agent_call, run_agent


def lead(company, **kw):
    return FlowItem(title=company, url="https://src.example/x", data={"name": company, "company": company, "city": "Pune",
                                                                       "source_url": "https://src.example/x", **kw})


async def test_maps_enrich_without_connection_only_notes(tenant):
    items = [lead("Ridgeline Dental Studio")]
    async with agent_call(tenant, "maps_enrich", config={}) as call:
        out = await run_agent(call, items)
    assert out is not None and len(out) == 1
    assert "enrichment_attempts" not in out[0].data and not out[0].data.get("phone")
    assert any("maps connection" in n.lower() for n in call.notes)


async def test_maps_enrich_fills_empty_fields_from_a_matching_listing(tenant):
    conn = await maps_connection(tenant)
    # the fixture answers only queries containing "leadfixture": the city carries it so the query matches
    items = [lead("Ridgeline Dental Studio Pvt. Ltd.", city="leadfixture Pune"), lead("Unrelated Bakery", city="leadfixture Pune")]
    async with agent_call(tenant, "maps_enrich", config={"maps_connection": [conn]}) as call:
        out = await run_agent(call, items)
    d = out[0].data
    assert d["website"] == "https://ridgeline-dental.example" and d["industry"] == "Dentist" and d["phone"]
    assert {a["step"] for a in d["enrichment_attempts"]} == {"maps"} and all(a["outcome"] == "found" for a in d["enrichment_attempts"])
    bakery = out[1].data
    assert not any(bakery.get(f) for f in ("phone", "website", "maps_url", "industry")), "no name match: nothing filled"
    assert {a["outcome"] for a in bakery["enrichment_attempts"]} == {"not_found"}


async def test_maps_enrich_keeps_existing_values_and_records_search_errors(tenant):
    conn = await maps_connection(tenant, api_key="wrong-key-12345")
    items = [lead("Ridgeline Dental Studio", phone="+912000000000", city="leadfixture Pune")]
    async with agent_call(tenant, "maps_enrich", config={"maps_connection": [conn]}) as call:
        out = await run_agent(call, items)
    d = out[0].data
    assert d["phone"] == "+912000000000" and not d.get("website")
    assert {a["outcome"] for a in d["enrichment_attempts"]} == {"error"} and "phone" not in {a["field"] for a in d["enrichment_attempts"]}

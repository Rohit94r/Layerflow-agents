"""lead_dedupe: a lead the room already worked on is not found, written or scored again."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.harness_helpers import agent_call, run_agent


def place(name, **kw):
    d = {"name": name, "company": name, "source_type": "maps", "city": "pune", **kw}
    return FlowItem(title=name, data=d)


async def test_known_leads_are_dropped_and_queued_ones_keep_their_id(tenant):
    ds = await room_dataset(tenant, "leads", [
        {"lead_id": "ld_old", "name": "Old Clinic", "email": "info@old.example", "status": "open", "city": "pune"},
        {"lead_id": "ld_wait", "name": "Waiting Clinic", "phone": "+919820011111", "status": "new", "city": "pune"}])
    items = [place("Old Clinic Pune", email="info@old.example"), place("Waiting Clinic", phone="+919820011111"),
             place("Brand New Clinic", email="hi@brand-new.example"), place("Brand New Clinic", email="hi@brand-new.example")]
    async with agent_call(tenant, "lead_dedupe", config={"leads_dataset": ds}, persist=True) as call:
        out = await run_agent(call, items)
    by = {i.title: i.data for i in out}
    assert set(by) == {"Waiting Clinic", "Brand New Clinic"}
    assert by["Waiting Clinic"]["lead_id"] == "ld_wait"
    assert call.shared["report_facts"]["already_known_skipped"] == 1 and call.shared["report_facts"]["duplicates_merged"] == 1


async def test_items_that_are_not_leads_pass_through(tenant):
    other = FlowItem(title="a page", data={"source_type": "page"})
    async with agent_call(tenant, "lead_dedupe", config={}) as call:
        out = await run_agent(call, [other])
    assert out == [other]

"""image_search: openly licensed candidates per slot (no NC/ND), near-duplicates and reused pictures dropped, an
empty slot recorded with the reason."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import is_open
from tests.harness_helpers import agent_call, run_agent

SLOTS = [{"slot": "hero", "after_heading": "", "query": "college campus pune", "purpose": "Lead image"},
         {"slot": "s2", "after_heading": "Key facts at a glance", "query": "students in a lab", "purpose": "Supporting image"},
         {"slot": "s3", "after_heading": "How to compare the options", "query": "engineering students", "purpose": "Closing image"}]


async def test_open_licences_only_no_reuse_and_empty_slot_with_reason(tenant):
    item = FlowItem(title="Best BTech Colleges in Pune", data={"keyword": "best btech colleges in pune", "image_slots": [dict(s) for s in SLOTS]})
    config = {"image_providers": ["openverse", "wikimedia"], "min_width": 600, "require_open_license": True}
    async with agent_call(tenant, "image_search", config=config) as call:
        out = await run_agent(call, [item])
    cands = out[0].data["image_candidates"]
    assert cands["hero"] and cands["s2"], "the first two slots find openly licensed pictures"
    every = [c for v in cands.values() for c in v]
    assert every and all(c["open_license"] and is_open(c["license"]) for c in every), "no NC / ND / unknown licence"
    assert cands["hero"][0]["url"] != cands["s2"][0]["url"], "the same picture is never used twice"
    assert all(c.get("hash") for c in every)
    empty = {n["slot"]: n for n in out[0].data["no_image"]}
    assert cands["s3"] == [] and "s3" in empty and "openly licensed" in empty["s3"]["reason"]
    assert check_output(call.manifest, out) == []

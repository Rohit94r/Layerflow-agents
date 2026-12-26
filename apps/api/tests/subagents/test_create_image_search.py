"""image_search: the client's own photo first, then openly licensed candidates that fit the slot's words (no NC/ND,
off-topic pictures rejected), near-duplicates and reused pictures dropped, the branded picture as the last resort."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import is_open
from tests.harness_helpers import agent_call, run_agent

SLOTS = [{"slot": "hero", "after_heading": "", "query": "college campus pune", "purpose": "Lead image"},
         {"slot": "s2", "after_heading": "Key facts at a glance", "query": "students in a lab", "purpose": "Supporting image"},
         {"slot": "s3", "after_heading": "How to compare the options", "query": "engineering students", "purpose": "Closing image"}]


async def test_open_licences_only_relevant_only_no_reuse_and_branded_fallback(tenant):
    item = FlowItem(title="Best BTech Colleges in Pune", data={"keyword": "best btech colleges in pune", "image_slots": [dict(s) for s in SLOTS]})
    config = {"image_providers": ["openverse", "wikimedia"], "min_width": 600, "require_open_license": True, "use_stock_photos": True}
    async with agent_call(tenant, "image_search", config=config) as call:
        out = await run_agent(call, [item])
    cands = out[0].data["image_candidates"]
    real = {k: [c for c in v if c["source"] != "brand_template"] for k, v in cands.items()}
    assert real["hero"], "the campus slot finds an openly licensed campus picture"
    every = [c for v in real.values() for c in v]
    assert every and all(c["open_license"] and is_open(c["license"]) for c in every), "no NC / ND / unknown licence"
    assert all(c["relevance"] >= 0.34 for c in every), "every real candidate fits the slot's words"
    assert all(c.get("hash") for c in every)
    # "students in a lab" only has an NC picture of a lab and campus pictures (off-topic): no wrong picture is used
    assert real["s2"] == [] and real["s3"] == []
    for sid in ("s2", "s3"):
        assert cands[sid][-1]["source"] == "brand_template" and cands[sid][-1]["render"]["title"], "the branded picture is the last resort"
    assert cands["s2"][-1]["render"]["title"] == "Key facts at a glance", "the branded picture carries the section title"
    assert out[0].data["no_image"] == []
    assert check_output(call.manifest, out) == []


async def test_every_slot_gets_a_picture_even_with_the_branded_fallback_switched_off(tenant):
    """An article never goes out with a missing image: with `brand_fallback` off, a slot that nothing fits still gets the
    branded picture, and no real off-topic photo is used."""
    item = FlowItem(title="Best BTech Colleges in Pune", data={"keyword": "best btech colleges in pune", "image_slots": [dict(s) for s in SLOTS]})
    config = {"image_providers": ["openverse", "wikimedia"], "require_open_license": True, "brand_fallback": False, "use_stock_photos": True}
    async with agent_call(tenant, "image_search", config=config) as call:
        out = await run_agent(call, [item])
    cands = out[0].data["image_candidates"]
    assert all(cands[sid] for sid in ("hero", "s2", "s3")), "no slot is left empty"
    assert cands["s3"][0]["source"] == "brand_template"
    assert out[0].data["no_image"] == []


async def test_own_website_photo_wins_when_it_matches(tenant):
    from aentazo.harness.tools import workspace_profile  # noqa: F401  (registers the tool)
    from aentazo.models import Tenant
    from aentazo.core.db import session_factory

    async with session_factory()() as db:
        t = await db.get(Tenant, tenant.id)
        t.settings = {**(t.settings or {}), "business_profile": {"site_type": "education", "website": "https://collegeapplier.example.com",
                      "image_library": [{"url": "https://collegeapplier.example.com/img/students-chemistry-lab.jpg", "alt": "Our students in the lab",
                                         "page": "https://collegeapplier.example.com/labs", "words": ["students", "lab", "chemistry"]}]}}
        await db.commit()
    item = FlowItem(title="Best BTech Colleges in Pune", data={"keyword": "best btech colleges in pune", "image_slots": [dict(s) for s in SLOTS]})
    async with agent_call(tenant, "image_search", config={"require_open_license": True}) as call:
        out = await run_agent(call, [item])
    s2 = out[0].data["image_candidates"]["s2"][0]
    assert s2["source"] == "own_site" and s2["license"] == "Own website"
    assert s2["url"].endswith("students-chemistry-lab.jpg")

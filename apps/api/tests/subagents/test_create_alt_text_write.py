"""alt_text_write: non-empty alt text (max 125 chars, no "image of" opener) for the chosen picture of every slot."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.subagents.create.alt_text_write import clean_alt, fallback_alt
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent


async def test_alt_text_for_every_chosen_image(tenant):
    cands = {"hero": [{"url": "https://img.example.com/c.png", "source": "openverse", "license": "CC0", "open_license": True,
                       "credit": "Bo / flickr", "alt": "Campus lawn"}],
             "s2": [{"url": "https://img.example.com/a.png", "source": "wikimedia", "license": "CC BY-SA 4.0", "open_license": True,
                     "credit": "Chen", "alt": None}],
             "s3": []}
    item = FlowItem(title="Best BTech Colleges in Pune", data={"keyword": "best btech colleges in pune", "image_candidates": cands,
                                                                "image_slots": [{"slot": "hero", "purpose": "Lead image"},
                                                                                {"slot": "s2", "purpose": "Students on campus"}]})
    async with agent_call(tenant, "alt_text_write") as call:
        out = await run_agent(call, [item])
    for sid in ("hero", "s2"):
        alt = out[0].data["image_candidates"][sid][0]["alt"]
        assert alt and len(alt) <= 125 and not alt.lower().startswith(("image of", "picture of"))
    assert check_output(call.manifest, out) == []


def test_alt_rules():
    assert clean_alt("Image of a campus lawn in Pune.") == "A campus lawn in Pune"
    assert clean_alt("{city} campus") == ""
    assert len(clean_alt("x " * 200)) <= 125
    assert fallback_alt("Lead image", "best btech colleges in pune", None).startswith("Lead image for an article about")

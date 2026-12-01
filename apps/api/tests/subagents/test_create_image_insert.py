"""image_insert: each chosen picture goes after its heading with alt text and credit/licence and is recorded on the
item; an empty slot is listed with its reason. A test run never downloads or stores anything."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.subagents.create.image_insert import insert_after
from aentazo.platform.flow import FlowItem
from tests.agents.seo_create_helpers import ARTICLE, KEYWORD
from tests.harness_helpers import agent_call, run_agent


async def test_images_inserted_after_their_headings_and_recorded(tenant):
    cands = {"hero": [{"url": "https://img.example.com/c.png", "thumb_url": "https://img.example.com/c.png", "source": "openverse",
                       "license": "CC0", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/", "open_license": True,
                       "credit": "Bo / flickr", "alt": "Campus lawn at a college", "width": 900, "height": 600, "hash": "ab"}],
             "s2": [{"url": "https://img.example.com/a.png", "source": "wikimedia", "license": "CC BY-SA 4.0", "open_license": True,
                     "credit": "Chen", "alt": "Students outside a lecture hall", "width": 800, "height": 600}],
             "s3": []}
    slots = [{"slot": "hero", "after_heading": ""}, {"slot": "s2", "after_heading": "Key facts at a glance"},
             {"slot": "s3", "after_heading": "How to compare the options"}]
    md = "\n".join(ln for ln in ARTICLE.splitlines() if not ln.startswith("!["))  # the article without any image yet
    item = FlowItem(title="Best BTech Colleges in Pune", formats={"article": md},
                    data={"keyword": KEYWORD, "image_slots": slots, "image_candidates": cands,
                          "no_image": [{"slot": "s3", "no_image": True, "reason": "no openly licensed image found for 'engineering students'"}]})
    async with agent_call(tenant, "image_insert") as call:
        out = await run_agent(call, [item])
    data, article = out[0].data, out[0].formats["article"]
    assert [i["slot"] for i in data["images"]] == ["hero", "s2"]
    for img in data["images"]:
        assert img["alt"] and img["license"] and img["credit"] and img["stored"] is False and img["source_url"]
    assert [n["slot"] for n in data["no_image"]] == ["s3"] and data["no_image"][0]["reason"]
    lines = article.splitlines()
    assert lines[2].startswith("![Campus lawn at a college](https://img.example.com/c.png"), "the hero sits right under the H1"
    s2_heading = lines.index("## Key facts at a glance")
    assert lines[s2_heading + 2].startswith("![Students outside a lecture hall](https://img.example.com/a.png")
    assert 'CC BY-SA 4.0' in lines[s2_heading + 2]
    assert out[0].image_url == "https://img.example.com/c.png"
    assert check_output(call.manifest, out) == []


def test_insert_after_unknown_heading_goes_before_first_section():
    md = "# Title\n\nIntro text here.\n\n## First\n\nBody.\n"
    out = insert_after(md, "Missing heading", "![x](https://img.example.com/x.png)")
    assert out.index("![x]") < out.index("## First")

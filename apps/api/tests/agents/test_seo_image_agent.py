"""Image Finder & Inserter ("image_agent") as its whole team: search → alt text → insert → render check. Every slot is
filled or listed under no_image with a reason; every image has a licence/credit and non-empty alt text."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import is_open
from tests.agents.seo_create_helpers import ARTICLE, run_team, team

CONFIG = {"image_providers": ["openverse", "wikimedia"], "min_width": 600, "require_open_license": True, "use_stock_photos": True}
SLOTS = [{"slot": "hero", "after_heading": "", "query": "college campus pune", "purpose": "Lead image"},
         {"slot": "s2", "after_heading": "Key facts at a glance", "query": "students in a lab", "purpose": "Supporting image"},
         {"slot": "s3", "after_heading": "How to compare the options", "query": "engineering students", "purpose": "Closing image"}]


def draft() -> FlowItem:
    md = "\n".join(ln for ln in ARTICLE.splitlines() if not ln.startswith("!["))
    return FlowItem(title="Best BTech Colleges in Pune: What the Figures Show", formats={"article": md},
                    data={"keyword": "best btech colleges in pune", "image_slots": [dict(s) for s in SLOTS]})


async def test_every_slot_filled_or_explained_with_licence_and_alt(tenant):
    step: dict = {}
    async with team(tenant, "image_agent", config=CONFIG, step=step) as (rctx, cfg):
        out = await run_team(rctx, cfg, [draft()])
    data = out[0].data
    placed = {i["slot"]: i for i in data["images"]}
    empty = {n["slot"]: n for n in data["no_image"]}
    for s in SLOTS:
        assert (s["slot"] in placed) != (s["slot"] in empty), f"slot {s['slot']} is either filled or explained, never both or neither"
    assert all(n.get("reason") for n in empty.values())
    for img in placed.values():
        assert img["alt"].strip() and len(img["alt"]) <= 125
        if img["match"] == "branded picture":
            assert img["license"] == "Generated (brand template)"
        else:
            assert img["license"] and is_open(img["license"]) and img["credit"]
    assert placed["hero"]["match"] == "open-licence photo", "the campus slot gets a real campus photo"
    assert placed["s2"]["match"] == "branded picture", "no off-topic photo for 'students in a lab'"
    assert "hero" in placed and out[0].image_url == placed["hero"]["url"]
    md = out[0].formats["article"]
    real = [img for img in placed.values() if img["match"] != "branded picture"]
    assert all(f"]({img['url']}" in md for img in real), "every recorded photo is in the article (a test run renders no file)"
    assert data["image_check"]["ok"] is True and data["image_check"]["images"] == len(placed)
    assert [r["key"] for r in step["substeps"]] == ["image_search", "alt_text_write", "image_insert", "image_agent"]
    assert check_output(get_registry().get("image_agent"), out) == []


async def test_default_never_uses_stock_photos_only_site_and_brand(tenant):
    """Default setup: no stock search at all. A slot without a fitting site photo gets the branded picture."""
    step: dict = {}
    cfg = {k: v for k, v in CONFIG.items() if k != "use_stock_photos"}
    async with team(tenant, "image_agent", config=cfg, step=step) as (rctx, c):
        out = await run_team(rctx, c, [draft()])
    placed = {i["slot"]: i for i in out[0].data["images"]}
    assert placed and all(img["match"] == "branded picture" for img in placed.values()), placed
    assert not any(t.startswith("image.search") for t in rctx.tools_used or {}), "no stock provider was even asked"

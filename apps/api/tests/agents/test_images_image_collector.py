"""Image Collector ("image_collector") as its whole team (url_source → page_fetch → @self) on the mocked imgsite: every declared image
with alt/size/format/bytes, tiny pixels skipped, licences only where the page states them, near-duplicates by perceptual hash, and
workspace-media downloads only for own or clearly open-licensed images."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.scraper_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures.scraper_site import CDN, IMG, STOCK


async def _run(tenant, cfg, persist=False):
    async with team_context(tenant, "image_collector", config=cfg, persist=persist) as (rctx, config):
        return await run_team(rctx, config), rctx


async def test_collects_images_with_attributes_sizes_and_honest_licences(tenant):
    ds = await room_dataset(tenant, "images", "images-library")
    cfg = {"start_urls": [f"{IMG}/"], "site_url": IMG, "images_dataset": ds}
    out, rctx = await _run(tenant, cfg, persist=True)
    by = {o.url: o.data for o in out}
    assert f"{IMG}/pixel.gif" not in by, "a 1x1 pixel is skipped"
    assert set(by) == {f"{IMG}/img/IMG_1234.jpg", f"{IMG}/img/hero.webp", f"{IMG}/img/logo.png", f"{IMG}/img/stuffed.png", f"{IMG}/img/cc.jpg",
                       f"{CDN}/p/a.png", f"{STOCK}/p/stock.png", f"{IMG}/img/logo-copy.png", f"{IMG}/img/missing.png"}
    a = by[f"{IMG}/img/IMG_1234.jpg"]
    assert a["alt"] == "IMG_1234.jpg" and a["width"] == 800 and a["bytes"] == 450_000 and a["page_url"] == f"{IMG}/" and a["own_site"] is True
    assert a["format"] == "png", "the server's content type wins over the file extension"
    assert by[f"{IMG}/img/hero.webp"]["format"] == "webp" and by[f"{IMG}/img/hero.webp"]["source"] in ("img", "picture")
    assert by[f"{IMG}/img/missing.png"]["status"] == 404
    cc = by[f"{IMG}/img/cc.jpg"]
    assert cc["license"] == "CC BY 4.0" and cc["license_scope"] == "image" and cc["open_licensed"] is True and "figure" in cc["license_hint"]
    for u in (f"{IMG}/img/hero.webp", f"{IMG}/img/logo.png", f"{CDN}/p/a.png", f"{STOCK}/p/stock.png"):
        assert by[u]["license"] == "" and by[u]["open_licensed"] is False, "no licence is claimed that the page does not state"
    assert by[f"{STOCK}/p/stock.png"]["own_site"] is False and by[f"{CDN}/p/a.png"]["own_site"] is True, "a subdomain is the site's own"
    assert check_output(get_registry().get("image_collector"), out) == []
    assert {r["key"] for r in await dataset_rows(ds)} == set(by)
    assert "Images without a stated licence are NOT free to reuse" in rctx.outputs["report"]


async def test_perceptual_dedupe_and_downloads_follow_the_licence_rules(tenant):
    cfg = {"start_urls": [f"{IMG}/"], "site_url": IMG, "dedupe_visual": True, "download_to_media": True, "max_downloads": 10}
    out, rctx = await _run(tenant, cfg, persist=True)
    by = {o.url: o.data for o in out}
    assert by[f"{IMG}/img/logo-copy.png"]["duplicate_of"] == f"{IMG}/img/logo.png", "the first copy stays, the second is marked"
    assert by[f"{IMG}/img/logo.png"]["duplicate_of"] == ""
    assert by[f"{IMG}/img/logo.png"]["media_url"].startswith("http://testserver/site/"), "own images are copied"
    assert by[f"{IMG}/img/cc.jpg"]["media_url"], "an image under a licence that covers it is copied"
    assert by[f"{STOCK}/p/stock.png"]["media_url"] == "", "a third-party image without a stated licence is only a link"
    assert by[f"{IMG}/img/logo-copy.png"]["media_url"] == "", "duplicates are not copied twice"

    out, rctx = await _run(tenant, cfg, persist=False)
    assert all(o.data["media_url"] == "" for o in out), "test runs never write"


async def test_nothing_to_read_is_not_a_crash(tenant):
    out, rctx = await _run(tenant, {"use_site_fallback": False})
    assert out == []


async def test_with_no_pages_listed_it_reads_the_connected_website(tenant):
    """Connect a website and press Run: with no pages, sitemap or dataset set up, the Image Room reads the site's home page and the
    pages it links to instead of finishing with nothing."""
    out, rctx = await _run(tenant, {"site_url": IMG})
    by = {o.url: o.data for o in out}
    assert f"{IMG}/img/IMG_1234.jpg" in by and by[f"{IMG}/img/IMG_1234.jpg"]["page_url"] == f"{IMG}/"
    assert by[f"{IMG}/img/IMG_1234.jpg"]["own_site"] is True

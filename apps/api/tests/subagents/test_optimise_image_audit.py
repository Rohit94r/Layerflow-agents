"""image_audit: the image SEO rules on page HTML, file-size rules only when the size was measured, own-site pages only."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.scraper import images
from tests.fixtures.scraper_site import IMG
from tests.harness_helpers import agent_call, run_agent


def occ(**kw):
    base = {"url": "https://x.example.com/a.jpg", "page_url": "https://x.example.com/", "alt": "A red shoe", "width": 100, "height": 100, "loading": "lazy",
            "lazy_marker": False, "source": "img", "picture_formats": [], "position": 5, "decorative": False}
    return {**base, **kw}


def checks(o, probe=None, **kw):
    return {i["check"] for i in images.audit_image(o, probe, **kw)}


def test_alt_rules():
    assert "missing_alt" in checks(occ(alt=None)) and "empty_alt" in checks(occ(alt=""))
    assert not checks(occ(alt="", decorative=True)) - {"legacy_format"}
    assert "poor_alt" in checks(occ(alt="DSC_0042.jpg")) and "poor_alt" in checks(occ(alt="image"))
    assert "alt_too_long" in checks(occ(alt="word " * 40))
    assert "alt_keyword_stuffing" in checks(occ(alt="cheap shoes buy shoes best shoes shoes online"))
    assert "alt_keyword_stuffing" not in checks(occ(alt="Red running shoes on a wet track"))


def test_layout_loading_format_and_size_rules():
    assert "missing_dimensions" in checks(occ(width=None))
    assert "not_lazy_loaded" in checks(occ(loading=None)) and "not_lazy_loaded" not in checks(occ(loading=None, position=0))
    assert "lazy_above_fold" in checks(occ(position=0))
    assert "legacy_format" in checks(occ()) and "legacy_format" not in checks(occ(picture_formats=["webp"]))
    assert "legacy_format" not in checks(occ(), {"status": 200, "content_type": "image/webp", "bytes": 10})
    assert "oversized" in checks(occ(), {"status": 200, "bytes": 900_000}, max_bytes=200_000) and "oversized" not in checks(occ())
    assert checks(occ(), {"status": 404}) == {"broken_image"}
    assert "generic_filename" in checks(occ(url="https://x.example.com/IMG_20240101_1234.jpg"))


async def test_audits_only_own_site_pages_and_flags_alt_candidates(tenant):
    html = '<html><body><h1>Shoes</h1><img src="/img/logo.png"><img src="/img/hero.webp" alt="Blue shoe on grass" width="5" height="5" loading="lazy"></body></html>'
    items = [FlowItem(title="Shoes page", url=f"{IMG}/", data={"fetched": True}), FlowItem(title="Elsewhere", url="https://elsewhere.example.org/", data={"fetched": True})]
    async with agent_call(tenant, "image_audit", config={"site_url": IMG, "measure": False}, primary="image_seo_auditor") as call:
        call.scratch["html"] = {f"{IMG}/": html, "https://elsewhere.example.org/": html}
        out = await run_agent(call, items)
    assert {i.data["page_url"] for i in out} == {f"{IMG}/"}
    a = next(i for i in out if i.url.endswith("/img/logo.png"))
    assert a.data["needs_alt"] and a.data["image_candidates"]["img"][0]["url"] == a.url
    assert not next(i for i in out if i.url.endswith("/img/hero.webp")).data.get("needs_alt")

"""Brand kit, image library, image matching and the branded picture template (pure functions + the image.render tool):
values come from the site with the page they were found on; off-topic pictures score low; the template renders a
real 1200x630 PNG in the brand colour and is stored in the workspace media folder."""

from __future__ import annotations

import io

from PIL import Image

from aentazo.seo import brand, brandimage, imagematch
from tests.fixtures.geo_local import CSS, PAGES, PHONE, SITE

HOME = [(f"{SITE}/", PAGES["/"])]


def test_brand_kit_reads_colours_fonts_logo_and_contacts_from_the_site():
    kit = brand.brand_kit(HOME, [(f"{SITE}/static/site.css", CSS)], brand="Smile Clinic")
    assert kit["colors"]["primary"] == "#0e7490", "theme-color is the strongest evidence"
    assert "#f59e0b" in kit["colors"]["palette"] and all(not brand.is_neutral(c) for c in kit["colors"]["palette"])
    assert kit["colors"]["evidence"][0]["found_on"] == f"{SITE}/"
    assert kit["fonts"]["heading"] == "Poppins" and "Poppins" in kit["fonts"]["google_fonts"]
    assert kit["logo"]["url"] == f"{SITE}/img/smile-logo.png"
    c = kit["contacts"]
    assert c["emails"][0]["value"] == "hello@smileclinic.example.com"
    assert any(p["value"].endswith("2055550101") for p in c["phones"]), PHONE
    assert c["address"]["addressLocality"] == "Pune" and c["geo"]["latitude"] == 18.52
    assert c["socials"]["instagram"] == "https://www.instagram.com/smileclinic"


def test_brand_kit_of_a_bare_page_invents_nothing():
    kit = brand.brand_kit([("https://bare.example.com/", "<html><body><p>Hello</p></body></html>")])
    assert kit["colors"]["primary"] is None and kit["fonts"]["heading"] is None and kit["logo"]["url"] is None
    assert kit["contacts"]["emails"] == [] and kit["contacts"]["address"] is None


def test_image_library_keeps_described_content_pictures_only():
    lib = brand.image_library(HOME)
    urls = [i["url"] for i in lib]
    assert f"{SITE}/img/clinic-reception-pune.jpg" in urls
    assert not any("logo" in u for u in urls), "logos are not content pictures"
    pic = next(i for i in lib if i["url"].endswith("clinic-reception-pune.jpg"))
    assert pic["caption"] == "Our reception" and "reception" in pic["words"]


def test_relevance_rejects_off_topic_pictures_and_variants_drop_seo_filler():
    terms = imagematch.slot_terms({"query": "students in a chemistry lab"}, "best btech colleges in pune")
    assert terms[:3] == ["students", "chemistry", "lab"] and "pune" not in terms and "best" not in terms
    good = {"alt": "Students working in a chemistry lab", "tags": ["laboratory", "science"]}
    off = {"alt": "Sunset over the beach", "tags": ["sea"]}
    assert imagematch.relevance(good, terms) >= 0.5 > imagematch.relevance(off, terms) == 0.0
    variants = imagematch.query_variants({"query": ""}, "best btech colleges in pune 2026")
    assert variants and "best" not in variants[0] and "2026" not in variants[0] and "pune" not in variants[0]
    assert any("engineering" in v for v in variants), "course codes are expanded to what photos are tagged with"


def test_branded_template_renders_in_the_brand_colour():
    data = brandimage.render(title="Root canal treatment: what to expect at every visit", eyebrow="Smile Clinic", brand="Smile Clinic",
                             domain="smileclinic.example.com", primary="#0e7490")
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (1200, 630) and img.format == "PNG"
        r, g, b = img.convert("RGB").getpixel((5, 5))
    assert (r, g, b) != (255, 255, 255) and b > r, "the top-left corner is the brand teal, not white"


async def test_image_render_tool_stores_the_picture_in_the_media_folder(tenant):
    from pathlib import Path

    from aentazo.harness import tools  # noqa: F401  (registers image.render)
    from aentazo.platform.tools import invoke
    from tests.agents.seo_team_helpers import team_context

    kit = brand.brand_kit(HOME, [(f"{SITE}/static/site.css", CSS)], brand="Smile Clinic")
    async with team_context(tenant, "image_agent", persist=True) as (rctx, _):
        out = await invoke(rctx, "image.render", title="Teeth whitening in Pune", eyebrow="Guide", brand_kit=kit, domain="smileclinic.example.com")
    assert out["url"].endswith(".png") and "/media/brand-" in out["url"]
    assert Path(out["path"]).is_file() and out["primary"] == "#0e7490"
    assert out["font"], "the font used (brand font or the system fallback) is recorded"


def test_image_library_reads_picture_sources_lazy_images_json_ld_and_undescribed_pictures():
    html = """<html><head><title>Chemistry lab | Campus</title>
    <script type="application/ld+json">{"@type":"Article","image":["/img/ld-hero.jpg"]}</script></head><body><h1>Our chemistry lab</h1>
    <picture><source srcset="/img/lab-400.jpg 400w, /img/lab-1600.jpg 1600w"><img alt="Students at the bench" src="/img/lab-400.jpg"></picture>
    <img data-original="/img/IMG_2031.jpg" width="900">
    <div style="background-image:url('/img/banner-campus.jpg')"></div></body></html>"""
    lib = brand.image_library([("https://x.example/labs", html)])
    urls = [i["url"] for i in lib]
    assert "https://x.example/img/lab-1600.jpg" in urls and "https://x.example/img/lab-400.jpg" not in urls, "widest <picture> source"
    assert "https://x.example/img/ld-hero.jpg" in urls and "https://x.example/img/banner-campus.jpg" in urls
    raw = next(i for i in lib if i["url"].endswith("IMG_2031.jpg"))
    assert "chemistry" in raw["words"], "a picture with no description inherits the page's words"

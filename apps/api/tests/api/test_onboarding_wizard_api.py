"""Onboarding wizard API: the room catalog (installable rooms + coming soon), questionnaire answers saved with the
business profile and turned into agent settings, and the fix-it prompt for the client's coding agent (built from saved
audit and location rows only; empty until a room has run)."""

from __future__ import annotations

from sqlalchemy import select

from aentazo.core.db import session_factory
from aentazo.models import Dataset
from aentazo.platform.datasets import upsert_record

API = "/api/v1"


async def test_catalog_lists_rooms_and_coming_soon(authed):
    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    keys = [r["key"] for r in cat["rooms"]]
    assert keys[0] == "seo" and "platform" not in keys
    assert all(not r["activated"] for r in cat["rooms"])
    assert cat["coming_soon"] and all(c["key"] not in keys for c in cat["coming_soon"]), "coming-soon rooms are not installable"
    assert cat["onboarding"] is None and cat["answers"] == {}


async def test_answers_are_saved_and_become_agent_settings(authed):
    answers = {"product_types": ["Dental clinic", "Teeth whitening"], "audiences": ["Families", "Working professionals"],
               "goals": ["More appointments"], "cities": ["Pune", "Nagpur"], "competitors": ["https://rival.example.com"],
               "tone": "Friendly", "avoid": ["cheapest"], "approve_publish": True, "unknown_key": "dropped"}
    r = await authed.post(f"{API}/onboarding/apply", json={"website": "smileclinic.example.com", "teams": ["seo"], "answers": answers,
                                                           "profile": {"site_type": "local_business", "local": True, "brand": "Smile Clinic"}})
    assert r.status_code == 200, r.text
    agents = {a["key"]: a for rep in r.json()["reports"] for a in rep["agents"]}

    async def cfg(key: str) -> dict:
        return (await authed.get(f"{API}/agents/{agents[key]['id']}")).json()["config"]

    assert (await cfg("geo_location"))["target_cities"] == ["Pune", "Nagpur"]
    assert (await cfg("geo_location"))["service_name"] == "Dental clinic"
    blog = await cfg("blog_writer")
    assert blog["tone"] == "friendly" and "Families" in blog["audience"] and blog["banned_phrases"] == ["cheapest"]
    assert (await cfg("competitor_watch"))["competitor_sites"] == ["https://rival.example.com"]

    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    assert cat["onboarding"]["rooms"] == ["seo"] and cat["onboarding"]["completed_at"]
    assert cat["answers"]["cities"] == ["Pune", "Nagpur"] and "unknown_key" not in cat["answers"]
    assert next(r for r in cat["rooms"] if r["key"] == "seo")["activated"] is True


async def test_fix_prompt_is_empty_before_a_run_and_built_from_saved_rows(authed):
    await authed.post(f"{API}/onboarding/apply", json={"website": "smileclinic.example.com", "teams": ["seo"]})
    empty = (await authed.get(f"{API}/teams/seo/fix-prompt")).json()
    assert empty["prompt"] == "" and empty["summary"]["pages"] == 0, "nothing invented before the room has run"

    me = (await authed.get(f"{API}/auth/me")).json()
    tenant_id = (me.get("tenant") or me.get("workspace") or {}).get("id")
    async with session_factory()() as db:
        q = select(Dataset).where(Dataset.slug.in_(["seo-audit", "seo-locations"]))
        if tenant_id:
            from uuid import UUID
            q = q.where(Dataset.tenant_id == UUID(tenant_id))
        ds = {d.slug: d for d in (await db.execute(q)).scalars()}
        await upsert_record(db, ds["seo-audit"], {"url": "https://smileclinic.example.com/about", "issues": ["missing_meta", "missing_h1"],
                                                  "severity": "major", "title": "About"})
        await upsert_record(db, ds["seo-locations"], {"city": "nagpur", "status": "planned", "page_url": "https://smileclinic.example.com/locations/nagpur",
                                                      "next_step": "Build the page"})
        await db.commit()
    out = (await authed.get(f"{API}/teams/seo/fix-prompt")).json()
    assert "https://smileclinic.example.com/about" in out["prompt"] and "meta description" in out["prompt"].lower()
    assert "Create https://smileclinic.example.com/locations/nagpur" in out["prompt"]
    assert out["summary"]["pages"] == 1 and out["summary"]["city_pages"] == 1


async def test_six_step_answers_become_settings_and_prompt(authed):
    answers = {"business_name": "Smile Clinic", "description": "A family dental clinic in Pune.", "usp": "Same-day crowns",
               "ideal_customer": "Families with young kids", "industries": ["Healthcare"], "business_type": "B2C",
               "pain_points": "Fear of pain", "primary_keywords": ["dentist pune", "teeth whitening"],
               "secondary_keywords": ["dental crown cost"], "avoid_keywords": ["RivalDent"], "avoid": ["cheapest"],
               "categories": ["Guides & Tutorials"], "content_length": "1,200 – 1,500 words", "ctas": ["Book a Visit"],
               "publish_frequency": "weekly", "posts_per_period": 3, "approve_publish": False, "languages": ["Hindi"],
               "internal_links": ["https://smileclinic.example.com/book"], "cities": ["Pune"]}
    r = await authed.post(f"{API}/onboarding/apply", json={"website": "smileclinic.example.com", "teams": ["seo"], "answers": answers})
    assert r.status_code == 200, r.text
    agents = {a["key"]: a for rep in r.json()["reports"] for a in rep["agents"]}

    async def cfg(key: str) -> dict:
        return (await authed.get(f"{API}/agents/{agents[key]['id']}")).json()["config"]

    blog = await cfg("blog_writer")
    assert blog["brand_name"] == "Smile Clinic" and blog["audience"] == "Families with young kids"
    assert (blog["min_words"], blog["max_words"]) == (1200, 1500)
    assert set(blog["banned_phrases"]) == {"cheapest", "RivalDent"}
    gate = await cfg("quality_fact_gate")
    assert gate["min_words"] == 960 and gate["max_words"] == 1950
    topics = await cfg("topic_finder")
    assert topics["search_queries"] == ["dentist pune", "teeth whitening", "dental crown cost"]
    assert topics["language"] == "hi" and topics["topics_per_run"] == 3
    assert (await cfg("seo_applier"))["primary_keywords"] == ["dentist pune", "teeth whitening"]
    assert (await cfg("publisher_verifier"))["approve_publish"] is False

    from aentazo.seo.profile import prompt_block

    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    assert cat["answers"]["posts_per_week"] == 3
    block = prompt_block({"answers": cat["answers"]})
    assert "Same-day crowns" in block and "Book a Visit" in block and "Guides & Tutorials" in block


async def test_draft_is_saved_and_cleared_on_completion(authed):
    r = await authed.post(f"{API}/onboarding/draft", json={"website": "smileclinic.example.com", "answers": {"business_name": "Smile", "x": 1},
                                                          "rooms": ["seo"], "step": 2})
    assert r.status_code == 200, r.text
    cat = (await authed.get(f"{API}/onboarding/catalog")).json()
    assert cat["draft"]["step"] == 2 and cat["draft"]["answers"] == {"business_name": "Smile"}
    assert cat["onboarding"] is None, "a draft activates nothing"
    await authed.post(f"{API}/onboarding/apply", json={"website": "smileclinic.example.com", "teams": ["seo"], "answers": {"business_name": "Smile"}})
    assert (await authed.get(f"{API}/onboarding/catalog")).json()["draft"] is None


def _png(w: int = 640, h: int = 400) -> str:
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (90, 60, 200)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


async def test_uploaded_templates_feed_library_and_style(authed):
    import base64

    img = await authed.post(f"{API}/onboarding/assets", json={"kind": "image_template", "filename": "dental-clinic-reception.png",
                                                              "content_type": "image/png", "data_base64": _png()})
    assert img.status_code == 200, img.text
    out = img.json()
    assert out["width"] == 640 and out["url"].endswith(f"/api/public/v1/assets/{out['id']}")

    served = await authed.get(f"/api/public/v1/assets/{out['id']}")
    assert served.status_code == 200 and served.headers["content-type"] == "image/png"

    html = ("<html><body><h1>How to choose a dentist</h1>" + "<p>" + "Good dentists explain every step clearly. " * 20 + "</p>"
            "<h2>Check reviews</h2><p>Read what patients say.</p></body></html>")
    doc = await authed.post(f"{API}/onboarding/assets", json={"kind": "blog_template", "filename": "sample.html",
                                                              "data_base64": base64.b64encode(html.encode()).decode()})
    assert doc.status_code == 200, doc.text
    assert doc.json()["title"] == "How to choose a dentist" and "Check reviews" in doc.json()["headings"]

    bad = await authed.post(f"{API}/onboarding/assets", json={"kind": "image_template", "filename": "evil.png",
                                                              "data_base64": base64.b64encode(b"<script>alert(1)</script>").decode()})
    assert bad.status_code == 422, "checked by bytes, not by name"
    assert (await authed.get(f"/api/public/v1/assets/{doc.json()['id']}")).status_code == 404, "documents are never served"

    await authed.post(f"{API}/onboarding/apply", json={"website": "smileclinic.example.com", "teams": ["seo"], "answers": {"business_name": "Smile"},
                                                       "profile": {"site_type": "local_business", "local": True, "image_library": [{"url": "https://x/site.jpg", "words": ["site"]}]}})
    from aentazo.seo.imagematch import library_matches
    from aentazo.seo.profile import prompt_block

    me = (await authed.get(f"{API}/auth/me")).json()
    tid = (me.get("tenant") or me.get("workspace") or {}).get("id")
    from uuid import UUID

    from aentazo.harness.tools import load_profile

    prof = await load_profile(UUID(tid))
    urls = [x["url"] for x in prof["image_library"]]
    assert out["url"] in urls and "https://x/site.jpg" in urls, "uploads join the site's own pictures"
    assert library_matches(prof["image_library"], ["dental", "reception"], min_relevance=0.3, used=set())[0]["url"] == out["url"]
    assert "How to choose a dentist" in prompt_block(prof)

    assert (await authed.delete(f"{API}/onboarding/assets/{out['id']}")).status_code == 200
    prof = await load_profile(UUID(tid))
    assert out["url"] not in [x["url"] for x in prof["image_library"]]
    listed = (await authed.get(f"{API}/onboarding/assets")).json()
    assert [a["kind"] for a in listed["items"]] == ["blog_template"]

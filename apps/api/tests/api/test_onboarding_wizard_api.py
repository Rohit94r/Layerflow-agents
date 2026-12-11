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

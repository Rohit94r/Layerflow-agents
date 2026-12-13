"""Home dashboard and "What we collected": counters for every feature from real rows, and the pictures / scraped rows
the agents gathered (a new workspace shows zeros, never invented numbers)."""

from __future__ import annotations

from sqlalchemy import select

from aentazo.core.db import session_factory, utcnow
from aentazo.models import ContentItem, Tenant
from tests.harness_helpers import activate

API = "/api/v1"


async def test_empty_workspace_dashboard_is_all_zeros(authed):
    d = (await authed.get(f"{API}/dashboard")).json()
    assert d["totals"]["blogs"] == 0 and d["totals"]["rows"] == 0 and d["recent_posts"] == []
    c = (await authed.get(f"{API}/collected")).json()
    assert c["pictures"] == [] and c["rows"] == []


async def test_dashboard_and_collected_show_real_work(authed):
    await activate(authed, "seo")
    items = (await authed.get(f"{API}/datasets")).json()["items"]
    kmap = next(x for x in items if x["slug"] == "seo-keyword-map")
    await authed.post(f"{API}/datasets/{kmap['id']}/import", json={"rows": [
        {"keyword": "dentist in pune", "city": "pune", "source_url": "https://www.smile.example/a"}]})
    async with session_factory()() as db:
        t = (await db.execute(select(Tenant).where(Tenant.slug == "acme"))).scalar_one()
        t.settings = {**t.settings, "business_profile": {"website": "https://smile.example", "image_library": [
            {"url": "https://smile.example/img/reception.jpg", "alt": "Our reception", "page": "https://smile.example/", "words": ["reception"]}]}}
        db.add(ContentItem(tenant_id=t.id, title="Choosing a dentist", slug="choosing-a-dentist", status="published", published_at=utcnow(),
                           image_url="https://cdn.example/hero.jpg",
                           images=[{"url": "https://cdn.example/hero.jpg", "alt": "Dentist chair", "license": "CC0", "match": "stock photo"}]))
        await db.commit()
    d = (await authed.get(f"{API}/dashboard")).json()
    t = d["totals"]
    assert t["rooms_active"] >= 1 and t["keywords"] == 1 and t["posted"] == 1 and t["blogs_with_image"] == 1 and t["site_pictures"] == 1
    assert d["seo"]["last_post_at"] and d["recent_posts"][0]["title"] == "Choosing a dentist"
    c = (await authed.get(f"{API}/collected")).json()
    sources = {p["source"] for p in c["pictures"]}
    assert {"blog", "website"} <= sources
    row = next(r for r in c["rows"] if r["key"] == "dentist in pune")
    assert row["host"] == "smile.example" and row["room"]["key"] == "seo" and row["dataset"] == "SEO keyword map"

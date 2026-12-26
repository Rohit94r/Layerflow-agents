"""Content page: rooms with their tables and content counts; content filtered per room."""

from __future__ import annotations

from tests.harness_helpers import activate

API = "/api/v1"


async def test_content_rooms_list_tables_with_counts_and_filter(authed):
    await activate(authed, "seo")
    items = (await authed.get(f"{API}/content/rooms")).json()["items"]
    seo = next(r for r in items if r["key"] == "seo")
    km = next(t for t in seo["tables"] if t["slug"] == "seo-keyword-map")
    assert km["count"] == 0 and km["fields"] and seo["item_count"] == 0
    await authed.post(f"{API}/datasets/{km['id']}/import", json={"rows": [{"keyword": "a b"}, {"keyword": "c d"}]})
    seo = next(r for r in (await authed.get(f"{API}/content/rooms")).json()["items"] if r["key"] == "seo")
    assert seo["record_count"] == 2 and seo["item_count"] == 2
    r = await authed.get(f"{API}/content", params={"room": "seo"})
    assert r.status_code == 200 and r.json()["total"] == 0

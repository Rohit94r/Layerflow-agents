"""Datasets page: every dataset says which room it belongs to and which agents fill it; every dataset exports as
CSV / Excel / JSON and the Excel file imports back (same key = update). Blog posts carry their exact posting time and
the room says when it posts next."""

from __future__ import annotations

import base64
import csv
import io
import json

from openpyxl import load_workbook

from tests.harness_helpers import activate

API = "/api/v1"


async def test_datasets_are_grouped_by_room_and_export_and_import_round_trip(authed):
    await activate(authed, "seo")
    items = (await authed.get(f"{API}/datasets")).json()["items"]
    kmap = next(d for d in items if d["slug"] == "seo-keyword-map")
    assert kmap["room"]["key"] == "seo" and kmap["room"]["name"]
    assert any(a["kind"] == "keyword_locale" for a in kmap["agents"]), "the agent that fills it is named"
    assert kmap["last_record_at"] is None and kmap["sources"] == []

    rows = [{"keyword": "dentist in pune", "city": "pune", "priority": 2, "source_url": "https://www.smile.example/a"},
            {"keyword": "root canal pune", "city": "pune", "priority": 1}]
    assert (await authed.post(f"{API}/datasets/{kmap['id']}/import", json={"rows": rows})).json()["created"] == 2
    again = next(d for d in (await authed.get(f"{API}/datasets")).json()["items"] if d["id"] == kmap["id"])
    assert again["last_record_at"] and again["sources"] == [{"host": "smile.example", "records": 1}]

    r = await authed.get(f"{API}/datasets/{kmap['id']}/export?format=csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    table = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert table[0][0] == "keyword" and "source_url" in table[0] and len(table) == 3

    j = (await authed.get(f"{API}/datasets/{kmap['id']}/export?format=json")).json()
    assert j["key_field"] == "keyword" and {x["keyword"] for x in j["rows"]} == {"dentist in pune", "root canal pune"}

    x = await authed.get(f"{API}/datasets/{kmap['id']}/export?format=xlsx")
    wb = load_workbook(io.BytesIO(x.content))
    ws = wb.worksheets[0]
    head = [c.value for c in ws[1]]
    ws.cell(row=2, column=head.index("priority") + 1, value=9)  # edit in Excel
    ws.append(["dentist near me"] + [None] * (len(head) - 1))  # add a row
    buf = io.BytesIO()
    wb.save(buf)
    r = await authed.post(f"{API}/datasets/{kmap['id']}/import-file",
                          json={"filename": "edited.xlsx", "content_base64": base64.b64encode(buf.getvalue()).decode()})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1 and r.json()["updated"] == 2
    recs = (await authed.get(f"{API}/datasets/{kmap['id']}/records?limit=10")).json()["items"]
    by = {x["key"]: x["data"] for x in recs}
    assert by["dentist in pune"]["priority"] == 9 and "dentist near me" in by
    bad = await authed.post(f"{API}/datasets/{kmap['id']}/import-file", json={"content_base64": base64.b64encode(b"nope").decode()})
    assert bad.status_code == 422


async def test_blog_posts_show_their_posting_time_and_the_next_scheduled_post(authed):
    from sqlalchemy import select

    from aentazo.core.db import session_factory, utcnow
    from aentazo.models import ContentItem, Tenant

    await activate(authed, "seo")
    async with session_factory()() as db:
        t = (await db.execute(select(Tenant).where(Tenant.slug == "acme"))).scalar_one()
        when = utcnow().replace(microsecond=0)
        db.add(ContentItem(tenant_id=t.id, title="How to choose a dentist", slug="choose-dentist", status="published", published_at=when,
                           publications=[{"connection_id": "x", "status": "published", "url": "https://acme.example.com/blog/choose-dentist",
                                          "at": when.isoformat()}]))
        await db.commit()
    out = (await authed.get(f"{API}/teams/seo/changes")).json()
    art = next(c for c in out["items"] if c["kind"] == "article")
    assert art["posted_at"] and art["posted_at"].startswith(when.isoformat()[:19])
    assert art["detail"]["destinations"][0]["at"]
    assert "schedule" in out
    if out["schedule"]:
        assert out["schedule"]["next_post_at"] and out["schedule"]["workflow"]
    json.dumps(out)

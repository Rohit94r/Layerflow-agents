"""Mocked DataForSEO Backlinks API for the Backlink Monitor tests. Test data only: every domain is a made-up .example name."""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta

import httpx

LOGIN, PASSWORD = "me@mysite.example", "api-pass"
CALLS: list[dict] = []


def _ago(days: int) -> str:
    return f"{(date.today() - timedelta(days=days)).isoformat()} 10:00:00 +00:00"


def _dom(domain: str, rank: int, spam: int = 0, backlinks: int = 3, first_seen: str | None = None, lost: str | None = None) -> dict:
    return {"type": "backlinks_referring_domain", "domain": domain, "rank": rank, "backlinks": backlinks, "referring_pages": backlinks,
            "backlinks_spam_score": spam, "first_seen": first_seen or "2021-03-01 10:00:00 +00:00", "lost_date": lost}


DATA = {
    ("mysite.example", "live"): [_dom("big-news.example", 80, 2), _dom("fresh-blog.example", 30, 4, first_seen=_ago(5)), _dom("spammy-links.example", 5, 80)],
    ("mysite.example", "lost"): [_dom("old-dir.example", 20, 1, lost=_ago(9))],
    ("rival-one.example", "live"): [_dom("big-news.example", 80), _dom("edu-portal.example", 60, 3), _dom("college-list.example", 50),
                                    _dom("junk-farm.example", 40, 90), _dom("tiny.example", 5)],
    ("rival-two.example", "live"): [_dom("edu-portal.example", 55), _dom("college-list.example", 48), _dom("only-rival-two.example", 40)],
}


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != "api.dataforseo.com":
        return None
    want = "Basic " + base64.b64encode(f"{LOGIN}:{PASSWORD}".encode()).decode()
    if request.headers.get("authorization") != want:
        return httpx.Response(401, json={"status_code": 40100, "status_message": "Authentication failed."})
    path = request.url.path
    if path == "/v3/appendix/user_data":
        return httpx.Response(200, json={"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"money": {"balance": 4.25}}]}]})
    if path == "/v3/backlinks/referring_domains/live":
        body = json.loads(request.content)[0]
        CALLS.append(body)
        items = DATA.get((body["target"], body.get("backlinks_status_type", "live")), [])
        return httpx.Response(200, json={"status_code": 20000, "tasks": [{"status_code": 20000, "cost": 0.02,
                                                                          "result": [{"target": body["target"], "total_count": len(items) + 40, "items": items}]}]})
    return httpx.Response(404, json={"status_code": 40400, "status_message": "Not found."})

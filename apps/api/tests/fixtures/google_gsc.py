"""Mocked Google hosts for Search Console tests: token endpoint, property list and Search Analytics. Test data only."""

from __future__ import annotations

import json

import httpx

ROWS = [
    {"keys": ["btech colleges in pune", "https://facts.example.com/btech-colleges-in-pune"], "clicks": 12, "impressions": 900, "ctr": 0.013, "position": 8.2},
    {"keys": ["pune engineering fees", "https://facts.example.com/fees"], "clicks": 2, "impressions": 400, "ctr": 0.005, "position": 14.0},
    {"keys": ["best mba after btech", "https://facts.example.com/"], "clicks": 0, "impressions": 300, "ctr": 0.0, "position": 31.0},
    {"keys": ["facts college portal", "https://facts.example.com/"], "clicks": 80, "impressions": 100, "ctr": 0.8, "position": 1.1},
    {"keys": ["tiny query", "https://facts.example.com/"], "clicks": 0, "impressions": 3, "ctr": 0.0, "position": 12.0},
]


def route(request: httpx.Request) -> httpx.Response | None:
    host, path = request.url.host, request.url.path
    if host == "oauth2.googleapis.com" and path == "/token":
        body = request.content.decode()
        if "grant_type=authorization_code" in body:
            return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600})
        if "refresh_token=rt-1" in body:
            return httpx.Response(200, json={"access_token": "at-2", "expires_in": 3600})
        return httpx.Response(400, json={"error": "invalid_grant"})
    if host == "www.googleapis.com" and path == "/webmasters/v3/sites":
        return httpx.Response(200, json={"siteEntry": [{"siteUrl": "sc-domain:facts.example.com", "permissionLevel": "siteOwner"},
                                                       {"siteUrl": "sc-domain:other.example", "permissionLevel": "siteOwner"}]})
    if host == "www.googleapis.com" and path.endswith("/searchAnalytics/query"):
        if request.headers.get("authorization") != "Bearer at-2" and request.headers.get("authorization") != "Bearer at-1":
            return httpx.Response(401, json={})
        dims = json.loads(request.content).get("dimensions")
        return httpx.Response(200, json={"rows": ROWS if dims == ["query", "page"] else []})
    return None

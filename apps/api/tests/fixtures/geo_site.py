"""Mocked host geo.example.com for the AI-search readiness auditor: robots.txt blocks OAI-SearchBot and GPTBot. Test data only."""

from __future__ import annotations

import httpx

ROBOTS = "User-agent: OAI-SearchBot\nDisallow: /\n\nUser-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != "geo.example.com":
        return None
    if request.url.path == "/robots.txt":
        return httpx.Response(200, text=ROBOTS, headers={"content-type": "text/plain"})
    return httpx.Response(404, text="nope", headers={"content-type": "text/html"})

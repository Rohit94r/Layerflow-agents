"""Web search through an official, keyed search API (`search_api` connection): Brave Search API, Serper.dev or Google
Programmable Search. Used by the Lead Finder to turn phrases like "dental clinics in Pune" into company websites.
Results are normalised to {url, title, snippet}."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from app.models import Connection
from app.platform.connections import DeliveryError, _check, _send, read_secrets
from app.services.fetcher import Fetcher


async def search_serp(conn: Connection, query: str, fetcher: Fetcher, *, limit: int = 10) -> dict[str, Any]:
    """One search with everything the provider gives back: {results: [{url,title,snippet}], questions: [People Also Ask],
    related: [related searches]}. Only Serper returns questions and related searches; Brave returns related queries too;
    Google CSE returns results only."""
    if conn.kind != "search_api":
        raise DeliveryError(f"{conn.name} is not a web search API connection")
    cfg, secrets = conn.config or {}, read_secrets(conn)
    key = secrets.get("api_key")
    if not key:
        raise DeliveryError(f"{conn.name} has no API key")
    provider = cfg.get("provider") or "brave"
    country = (cfg.get("country") or "in").lower()
    limit = max(1, min(limit, 20))
    if provider == "brave":
        url = "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": query, "count": limit, "country": country})
        data = _check(await _send(fetcher, "GET", url, headers={"X-Subscription-Token": key, "Accept": "application/json"}), "Brave Search")
        rows = ((data.get("web") or {}).get("results") or [])
        related = [r.get("query") for r in ((data.get("query") or {}).get("related") or []) if isinstance(r, dict) and r.get("query")]
        faq = [r.get("question") for r in ((data.get("faq") or {}).get("results") or []) if isinstance(r, dict) and r.get("question")]
        return {"results": [{"url": r.get("url"), "title": r.get("title") or "", "snippet": r.get("description") or ""} for r in rows if r.get("url")][:limit],
                "questions": faq, "related": related}
    if provider == "serper":
        resp = await _send(fetcher, "POST", "https://google.serper.dev/search", headers={"X-API-KEY": key},
                           json_body={"q": query, "num": limit, "gl": country})
        data = _check(resp, "Serper")
        return {"results": [{"url": r.get("link"), "title": r.get("title") or "", "snippet": r.get("snippet") or ""}
                            for r in data.get("organic") or [] if r.get("link")][:limit],
                "questions": [r.get("question") for r in data.get("peopleAlsoAsk") or [] if r.get("question")],
                "related": [r.get("query") for r in data.get("relatedSearches") or [] if r.get("query")]}
    if provider == "google_cse":
        if not cfg.get("cx"):
            raise DeliveryError("Google Programmable Search needs the Search engine ID (cx)")
        url = "https://www.googleapis.com/customsearch/v1?" + urlencode({"key": key, "cx": cfg["cx"], "q": query, "num": min(limit, 10), "gl": country})
        data = _check(await _send(fetcher, "GET", url), "Google Programmable Search")
        return {"results": [{"url": r.get("link"), "title": r.get("title") or "", "snippet": r.get("snippet") or ""}
                            for r in data.get("items") or [] if r.get("link")][:limit], "questions": [], "related": []}
    raise DeliveryError(f"Unknown search provider '{provider}'")


async def search_web(conn: Connection, query: str, fetcher: Fetcher, *, limit: int = 10) -> list[dict[str, Any]]:
    return (await search_serp(conn, query, fetcher, limit=limit))["results"]

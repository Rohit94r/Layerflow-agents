"""Turn public buying-intent posts into prospects, without storing anyone's profile.

A post on a community or social platform (Reddit, X, LinkedIn, ...) is an individual's post: it stays in the Intent signals
table and is only used to raise the score of a lead that the post names. A post on a company's OWN site or a job/RFP page
whose host is not a platform makes the host a candidate prospect (website only): the enricher then reads that site for the
contacts it publishes. Names, handles and profile links are never read."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from aentazo.leads.normalize import website_domain

PLATFORM_HOSTS = frozenset({
    "reddit.com", "old.reddit.com", "news.ycombinator.com", "hnrss.org", "x.com", "twitter.com", "linkedin.com", "facebook.com",
    "instagram.com", "youtube.com", "youtu.be", "quora.com", "medium.com", "substack.com", "skool.com", "producthunt.com",
    "github.com", "stackoverflow.com", "discord.com", "t.me", "telegram.org", "tiktok.com", "pinterest.com", "wordpress.com",
    "blogspot.com", "upwork.com", "freelancer.com", "fiverr.com", "indeed.com", "glassdoor.com", "weworkremotely.com",
    "remoteok.com", "remoteok.io", "google.com", "news.google.com", "bing.com", "wikipedia.org"})
RANK = {"high": 3, "medium": 2, "low": 1}


def is_platform(url: str, extra: list[str] | None = None) -> bool:
    host = website_domain(url) or ""
    hosts = PLATFORM_HOSTS | {h.lower().removeprefix("www.") for h in extra or []}
    return not host or any(host == h or host.endswith("." + h) for h in hosts)


def candidate(signal: dict[str, Any], extra_platforms: list[str] | None = None) -> dict[str, Any] | None:
    """A prospect from one signal, or None when the post is on a platform (an individual's post)."""
    url = str(signal.get("url") or "")
    if is_platform(url, extra_platforms):
        return None
    parts = urlsplit(url)
    site = f"{parts.scheme}://{parts.hostname}"
    title = " ".join(str(signal.get("title") or "").split())
    domain = website_domain(url) or str(parts.hostname)
    return {"name": domain, "company": domain, "name_is_domain": True, "website": site, "source": "intent_signal", "source_type": "intent", "source_url": url,
            "evidence": f"Public post on the company's own site: {title}"[:300], "industry": None,
            "intent": signal.get("intent") or "low", "intent_signal": {"url": url, "title": title[:200], "intent": signal.get("intent")}}


def _words(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def match_leads(signals: list[dict[str, Any]], leads: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """lead_id -> the strongest signal that names the lead: its website domain, or its full company name (2+ words or 6+
    letters) appears in the post's title or snippet."""
    found: dict[str, dict[str, Any]] = {}
    for lead in leads:
        lid = lead.get("lead_id")
        if not lid:
            continue
        dom = website_domain(lead.get("website"))
        name = _words(lead.get("company") or lead.get("name"))
        name_ok = bool(name) and (len(name.split()) >= 2 or len(name) >= 6)
        for s in signals:
            text = _words(f"{s.get('title')} {s.get('snippet')} {s.get('url')}")
            hit = (dom and _words(dom).replace(" ", "") in text.replace(" ", "")) or (name_ok and re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text))
            if hit and RANK.get(str(s.get("intent")), 0) > RANK.get(str((found.get(lid) or {}).get("intent")), 0):
                found[str(lid)] = {"url": s.get("url"), "title": str(s.get("title") or "")[:200], "intent": s.get("intent")}
    return found

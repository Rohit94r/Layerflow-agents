"""Mock model outputs for the SEO room's growth agents (tests and CI only).

    seo_refresh_plan   content_refresher: sections from the given reasons and headings, a title and meta inside the SEO rules
    seo_social_posts   social_repurposer: posts built only from the article's own sentences (no new numbers)
"""

from __future__ import annotations

import re
from typing import Any


def _fit(text: str, lo: int, hi: int, pad: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    while len(t) < lo:
        t = f"{t} {pad}".strip()
    if len(t) > hi:
        t = t[:hi].rsplit(" ", 1)[0].rstrip(",;:")
    return t


def refresh_plan(c: dict[str, Any]) -> dict[str, Any]:
    title = str(c.get("title") or "Article")
    heads = [str(h) for h in c.get("headings") or []]
    reasons = [str(r) for r in c.get("reasons") or []] or ["Out of date"]
    sections = [{"heading": heads[0], "action": "update", "why": reasons[0][:200]}] if heads else []
    sections.append({"heading": "Questions readers ask now", "action": "add", "why": "Cover what the article does not answer yet"})
    year = int(c.get("year") or 2026)
    title_tag = _fit(f"{title}: updated guide for {year}", 30, 60, "and checklist")
    meta = _fit(f"Updated for {year}: {title}. What changed, what still holds and the steps to take next, with every fact checked "
                f"against its source.", 140, 158, "Read the full update")
    if not meta.endswith("."):
        meta = _fit(meta, 140, 157, "") + "."
    return {"summary": f"Refresh '{title}' because: " + "; ".join(reasons[:2]), "sections": sections, "title_tag": title_tag,
            "meta_description": meta}


def social_posts(c: dict[str, Any]) -> dict[str, Any]:
    title = str(c.get("title") or "Article")
    text = re.sub(r"(?m)^#+\s*", "", str(c.get("text") or ""))
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)) if len(s.strip()) > 20][:3] or [title]
    url = c.get("url") or ""
    link = f" {url}" if url else ""
    return {
        "linkedin_post": f"{title}\n\n" + "\n\n".join(sents) + link,
        "x_thread": [title[:270], *(s[:270] for s in sents[:2]), *([f"Read it here:{link}"[:270]] if url else [])],
        "facebook_post": f"{title}. {sents[0]}{link}",
        "newsletter": " ".join(sents[:2])[:600],
    }


TASKS = {"seo_refresh_plan": refresh_plan, "seo_social_posts": social_posts}

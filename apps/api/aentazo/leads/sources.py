"""Lead-source helpers (deterministic): a stable id per source and the yield score the Lead Source Scout keeps.

    source_id("https://dir.example.com/x?utm=1")  -> "src_<12 hex>"   (same canonical URL → same id)
    yield_score(leads_found=7, last_checked=<iso>, now=<datetime>)   -> 0..100

yield_score = up to 70 points for the leads the source gave (capped at 20 leads) + up to 30 for recency (checked within
7 days 30, 30 days 20, 90 days 10, older 0). A blocked source scores 0. No model is involved."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from aentazo.services.canonical import canonicalize

LEADS_CAP = 20


def source_key(url: str | None, query: str | None = None, source_type: str | None = None) -> str:
    """The text a source id is built from: the canonical URL, or `maps:<query>` for a URL-less maps / search query."""
    if url:
        return canonicalize(url)
    return f"{source_type or 'query'}:{' '.join(str(query or '').lower().split())}"


def source_id(url: str | None, query: str | None = None, source_type: str | None = None) -> str:
    return "src_" + hashlib.sha1(source_key(url, query, source_type).encode("utf-8")).hexdigest()[:12]


def parse_when(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif value:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def yield_score(leads_found: Any, last_checked: Any, now: datetime, *, status: str | None = None) -> int:
    if str(status or "") == "blocked":
        return 0
    try:
        n = max(0, int(float(leads_found or 0)))
    except (TypeError, ValueError):
        n = 0
    base = round(min(n, LEADS_CAP) / LEADS_CAP * 70)
    when = parse_when(last_checked)
    if when is None:
        return base
    d = ((now if now.tzinfo else now.replace(tzinfo=timezone.utc)) - when).total_seconds() / 86400
    return base + (30 if d <= 7 else 20 if d <= 30 else 10 if d <= 90 else 0)

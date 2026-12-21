"""One opening line and up to three talking points built ONLY from facts the lead already has (company, city, industry,
size, the intent post, the Maps rating). A missing fact is left out; with too little to say there is no icebreaker at all,
never a guess. Adapted idea: the casual-first-line step of aiagentwithdhruv/skills (MIT, (c) 2026 Dhruv Tomar), rebuilt as fixed rules."""

from __future__ import annotations

from typing import Any


def _c(v: Any) -> str:
    return " ".join(str(v or "").split())


def build(d: dict[str, Any]) -> tuple[str | None, list[str]]:
    company = _c(d.get("company_short") or d.get("company") or d.get("name"))
    city = _c(d.get("city")).title()
    industry = _c(d.get("industry")).lower()
    size = _c(d.get("company_size"))
    signal = d.get("intent_signal") if isinstance(d.get("intent_signal"), dict) else {}
    points: list[str] = []
    if signal.get("title"):
        points.append(f"Public post: \"{_c(signal['title'])[:120]}\"")
    if industry:
        points.append(f"Listed under {industry}" + (f" in {city}" if city else ""))
    elif city:
        points.append(f"Based in {city}")
    if size:
        points.append(f"About {size} people")
    try:
        rating, reviews = float(d.get("rating")), int(float(d.get("reviews")))
        if rating >= 4.0 and reviews >= 20:
            points.append(f"Rated {rating:g} stars from {reviews} reviews")
    except (TypeError, ValueError):
        pass
    if not company or not points:
        return None, points[:3]
    if signal.get("title"):
        line = f"I saw the recent public post about {_c(signal['title'])[:90].rstrip('.')}, and it made me think of {company}."
    elif industry and city:
        line = f"I noticed {company} is listed under {industry} in {city}."
    elif industry:
        line = f"I noticed {company} is listed under {industry}."
    elif city:
        line = f"I noticed {company} is based in {city}."
    else:
        return None, points[:3]
    return line, points[:3]

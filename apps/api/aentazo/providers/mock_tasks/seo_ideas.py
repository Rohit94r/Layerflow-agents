"""Mock outputs for the topic-idea and title agents (tests/CI only). Extractive: ideas are built from the site's own
page titles and headlines from the keyword, so nothing is invented."""

from __future__ import annotations

import re
from typing import Any


def topic_ideas(c: dict[str, Any]) -> dict[str, Any]:
    titles = [re.split(r"\s[|–—\-:]\s", str(t))[0].strip() for t in c.get("titles") or []]
    ideas = [{"keyword": t.lower(), "intent": "informational", "angle": f"From the page '{t}'"} for t in titles if len(t.split()) >= 2]
    if ideas:
        ideas.append({"keyword": f"how to choose {ideas[0]['keyword']}", "intent": "how-to", "angle": "A buyer's checklist"})
    return {"ideas": ideas[: int(c.get("limit") or 8)] or [{"keyword": "getting started guide", "intent": "informational", "angle": ""}]}


def titles(c: dict[str, Any]) -> dict[str, Any]:
    kw = str(c.get("keyword") or "this topic").strip()
    from aentazo.seo.checklist import headline_case

    base = headline_case(kw)
    return {"titles": [{"title": f"{base}: What You Need to Know", "angle": "informational"},
                       {"title": f"{base}: A Practical Guide", "angle": "how-to"},
                       {"title": f"{base} Explained With the Facts", "angle": "evidence"},
                       {"title": f"THE BEST {base.upper()} EVER!!!", "angle": "clickbait"}]}


TASKS = {"seoc_topic_ideas": topic_ideas, "seoc_titles": titles}

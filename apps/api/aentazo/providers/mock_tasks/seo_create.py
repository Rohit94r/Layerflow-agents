"""Mock outputs for the SEO content agents (tests/CI only): the outline planner and the section writer.

Extractive and deterministic: every heading is generic, every fact and number is copied verbatim from the evidence
in the call context, and the target keyword appears once in the introduction, so the Blog Writer's checks pass
for the right reason (nothing is invented)."""

from __future__ import annotations

from typing import Any

from aentazo.services.text import truncate_words

SECTION_HEADINGS = ("Key facts at a glance", "What recent sources report", "Fees, placements and rankings",
                    "How to compare the options", "Questions to ask before applying")


def _title(text: str) -> str:
    from aentazo.seo.checklist import headline_case

    return headline_case(" ".join((text or "").split()))


def outline(c: dict[str, Any]) -> dict[str, Any]:
    keyword = str(c.get("keyword") or c.get("title") or "this topic").strip()
    evidence = [e for e in c.get("evidence") or [] if isinstance(e, dict) and e.get("id")]
    ids = [str(e["id"]) for e in evidence]
    city = str(c.get("city") or "").strip()
    course = str(c.get("course") or "").strip()
    h1 = truncate_words(f"{_title(keyword)}: What the Figures Show", 70).rstrip(" :,-")
    headings = list(SECTION_HEADINGS[:4])
    sections = [{"heading": h, "purpose": f"Explain {h.lower()} from the evidence", "evidence_ids": ids[i::4], "local": False}
                for i, h in enumerate(headings)]
    if c.get("local") and city:
        sections.insert(2, {"heading": f"Studying in {_title(city.replace('-', ' '))}", "purpose": "Local facts from the dataset",
                            "evidence_ids": [str(e["id"]) for e in evidence if e.get("kind") == "dataset"][:6], "local": True})
    hero_query = " ".join(x for x in (course, "college campus", city) if x) or keyword
    slots = [{"slot": "hero", "after_heading": "", "query": hero_query[:120], "purpose": "Lead image"},
             {"slot": "s2", "after_heading": headings[1], "query": f"{course or keyword} students"[:120], "purpose": "Supporting image"}]
    faq = []
    if evidence:
        faq.append({"q": "Which published figures does this page use?", "a": truncate_words(str(evidence[0].get("text") or ""), 700),
                    "evidence_ids": [ids[0]]})
    return {"h1": h1, "title_tag": "", "sections": sections, "image_slots": slots, "faq": faq}


def section(c: dict[str, Any]) -> dict[str, Any]:
    keyword = str(c.get("keyword") or "").strip()
    heading = str(c.get("heading") or "").strip()
    evidence = [e for e in c.get("evidence") or [] if isinstance(e, dict) and str(e.get("text") or "").strip()]
    texts = [" ".join(str(e["text"]).split()).rstrip(".") + "." for e in evidence]
    if c.get("intro"):
        lead = (f"This guide to {keyword} brings together published figures and current reporting from the sources listed "
                "on this page.") if keyword else "This guide brings together published figures and current reporting from the sources."
    else:
        lead = f"This section covers {heading.lower() or 'the topic'} using only the published evidence for this page."
    paragraphs = [lead] + [" ".join(texts[i : i + 3]) for i in range(0, len(texts), 3)]
    paragraphs = [p for p in paragraphs if len(p.split()) >= 8][:8] or [lead]
    return {"paragraphs": paragraphs, "evidence_ids_used": [str(e["id"]) for e in evidence if e.get("id")][:20]}


TASKS = {"seoc_outline": outline, "seoc_section": section}

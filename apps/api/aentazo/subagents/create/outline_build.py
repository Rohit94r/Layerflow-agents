"""outline_build: the blog outline for one topic: H1 with the target keyword, 4–7 sections each tied to the evidence
it may use, 1–3 image slots and an optional FAQ grounded in evidence.

Model second: the fast model proposes, then rules repair what they can (keyword into the H1, length, unknown
evidence ids, section count, slots) and a deterministic outline replaces an answer that is still unusable. A city
section is only planned when the item carries real local data."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from aentazo.harness.context import AgentCall
from aentazo.seo.checklist import contains_keyword, headline_case, placeholders
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.text import sentences, truncate_words

H1_MAX = 70
MIN_SECTIONS, MAX_SECTIONS, MAX_SLOTS = 4, 7, 3


class SectionPlan(BaseModel):
    heading: str = Field(min_length=3, max_length=100)
    purpose: str = Field(default="", max_length=400)
    evidence_ids: list[str] = Field(default_factory=list, max_length=16)
    local: bool = False  # the section about the city: only with real local data


class SlotPlan(BaseModel):
    slot: str = Field(min_length=1, max_length=20)
    after_heading: str = Field(default="", max_length=100)
    query: str = Field(min_length=2, max_length=120)
    purpose: str = Field(default="", max_length=200)


class FaqPlan(BaseModel):
    q: str = Field(min_length=5, max_length=200)
    a: str = Field(min_length=5, max_length=800)
    evidence_ids: list[str] = Field(default_factory=list, max_length=6)


class OutlineOut(BaseModel):
    h1: str = Field(min_length=10, max_length=140)
    title_tag: str = Field(default="", max_length=120)
    sections: list[SectionPlan] = Field(min_length=1, max_length=12)
    image_slots: list[SlotPlan] = Field(default_factory=list, max_length=6)
    faq: list[FaqPlan] = Field(default_factory=list, max_length=8)


def evidence_of(item: FlowItem) -> list[dict[str, Any]]:
    """data.evidence (from evidence_build); without it, the item's own source sentences become evidence so the
    writer still never writes beyond its sources."""
    ev = [e for e in item.data.get("evidence") or [] if isinstance(e, dict) and e.get("id") and e.get("text")]
    if ev:
        return ev
    out = []
    for i, s in enumerate((s for s in sentences(item.text or item.summary or "") if len(s.split()) >= 6), 1):
        out.append({"id": f"t{i}", "text": s, "source_url": item.url, "kind": "source"})
        if i >= 24:
            break
    return out


def has_local_data(item: FlowItem) -> bool:
    local = item.data.get("local_data")
    return isinstance(local, dict) and any(v not in (None, "", [], {}) for v in local.values())


def keyword_of(item: FlowItem) -> str:
    return str(item.data.get("keyword") or item.title or "").strip().lower()


def fit_h1(h1: str, keyword: str) -> str:
    h1 = " ".join((h1 or "").split()).strip(" .")
    if keyword and not contains_keyword(h1, keyword):
        h1 = f"{headline_case(keyword)}: {h1}" if h1 else headline_case(keyword)
    if len(h1) > H1_MAX:
        h1 = truncate_words(h1, H1_MAX).rstrip(" :,-–")
    return h1


def fallback_outline(item: FlowItem, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """A deterministic outline from the keyword, the city and the evidence: used when the model's answer cannot be
    repaired or the model is unavailable."""
    keyword = keyword_of(item)
    kw = headline_case(keyword)
    city = str(item.data.get("city") or "").strip()
    city_name = headline_case(city.replace("-", " ")) if city else ""
    ids = [e["id"] for e in evidence]
    numeric = [e["id"] for e in evidence if any(ch.isdigit() for ch in str(e.get("text") or ""))]
    local = [e["id"] for e in evidence if e.get("kind") == "dataset"]
    sourced = [e["id"] for e in evidence if e.get("kind") != "dataset"]

    def chunk(pool: list[str], n: int, k: int) -> list[str]:
        return pool[n * k : n * k + k] if pool else []

    sections = [
        # The keyword lives in the H1 and the intro; repeating it in headings and FAQ questions would read as stuffing.
        {"heading": "At a glance", "purpose": "What the reader will learn and the most important facts", "evidence_ids": ids[:3]},
        {"heading": "What the latest sources report", "purpose": "Recent reporting, with its source", "evidence_ids": sourced[:4] or chunk(ids, 1, 3)},
        {"heading": "Key figures to compare", "purpose": "The numbers that matter, exactly as published", "evidence_ids": numeric[:5] or chunk(ids, 2, 3)},
    ]
    if has_local_data(item) and city_name:
        sections.append({"heading": f"Studying in {city_name}", "purpose": f"Local facts for {city_name} from the dataset",
                         "evidence_ids": local[:6] or numeric[:3], "local": True})
    sections.append({"heading": "How to choose", "purpose": "A short checklist built from the facts above", "evidence_ids": ids[-3:]})
    if len(sections) < MIN_SECTIONS:
        sections.append({"heading": "Next steps", "purpose": "What to check before deciding", "evidence_ids": ids[:2]})
    faq = []
    for i, e in enumerate(evidence[:2]):
        q = "What do the sources say?" if i == 0 else "Which figures matter most?"
        faq.append({"q": q, "a": str(e["text"])[:600], "evidence_ids": [e["id"]]})
    hero_query = " ".join(x for x in (str(item.data.get("course") or ""), "college campus", city_name) if x).strip() or keyword
    slots = [{"slot": "hero", "after_heading": "", "query": hero_query[:120], "purpose": "Lead image"},
             {"slot": "s2", "after_heading": sections[1]["heading"], "query": f"{keyword} students"[:120], "purpose": "Supporting image"}]
    h1 = fit_h1(f"{kw}: Facts, Figures and What to Check", keyword)
    return {"h1": h1, "title_tag": "", "sections": sections, "image_slots": slots, "faq": faq}


def repair(raw: OutlineOut, item: FlowItem, evidence: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """Rules applied to the model's outline. Returns the outline and the fixes made."""
    keyword = keyword_of(item)
    known = {e["id"] for e in evidence}
    fixes: list[str] = []
    h1 = fit_h1(raw.h1, keyword)
    if h1 != raw.h1.strip():
        fixes.append("H1 adjusted (keyword / length)")
    sections = []
    for s in raw.sections:
        if placeholders(s.heading):
            fixes.append(f"Dropped section with template residue: {s.heading[:40]}")
            continue
        if s.local and not has_local_data(item):
            fixes.append(f"Dropped local section without local data: {s.heading[:40]}")
            continue
        ids = [i for i in s.evidence_ids if i in known]
        if len(ids) != len(s.evidence_ids):
            fixes.append("Removed unknown evidence ids")
        sections.append({"heading": " ".join(s.heading.split())[:90], "purpose": s.purpose, "evidence_ids": ids, "local": s.local})
    if len(sections) > MAX_SECTIONS:
        sections = sections[:MAX_SECTIONS]
        fixes.append(f"Trimmed to {MAX_SECTIONS} sections")
    if len(sections) < MIN_SECTIONS:
        have = {s["heading"].lower() for s in sections}
        for s in fallback_outline(item, evidence)["sections"]:
            if len(sections) >= MIN_SECTIONS:
                break
            if s["heading"].lower() not in have:
                sections.append(s)
        fixes.append(f"Added sections to reach {MIN_SECTIONS}")
    headings = {s["heading"] for s in sections}
    slots, seen_slots = [], set()
    for sl in raw.image_slots[:MAX_SLOTS]:
        if sl.slot in seen_slots or placeholders(sl.query):
            continue
        seen_slots.add(sl.slot)
        after = sl.after_heading if sl.after_heading in headings else ""
        slots.append({"slot": sl.slot, "after_heading": after, "query": sl.query, "purpose": sl.purpose})
    if not slots:
        slots = fallback_outline(item, evidence)["image_slots"][:1]
        fixes.append("Added a hero image slot")
    faq = []
    for f in raw.faq[:4]:
        ids = [i for i in f.evidence_ids if i in known]
        if ids and not placeholders(f.q + f.a):
            faq.append({"q": f.q, "a": f.a, "evidence_ids": ids})
    return {"h1": h1, "title_tag": raw.title_tag.strip(), "sections": sections, "image_slots": slots, "faq": faq}, fixes


def _problems(o: OutlineOut, keyword: str, known: set[str]) -> list[str]:
    problems = []
    if keyword and not contains_keyword(o.h1, keyword):
        problems.append(f"The H1 must contain the target keyword '{keyword}'")
    if len(o.h1) > H1_MAX:
        problems.append(f"The H1 is {len(o.h1)} characters; keep it under {H1_MAX}")
    if not MIN_SECTIONS <= len(o.sections) <= MAX_SECTIONS:
        problems.append(f"Plan {MIN_SECTIONS}–{MAX_SECTIONS} sections (you planned {len(o.sections)})")
    bad = sorted({i for s in o.sections for i in s.evidence_ids if i not in known})
    if bad:
        problems.append("Unknown evidence ids: " + ", ".join(bad[:6]))
    found = placeholders(o.h1 + " " + " ".join(s.heading for s in o.sections))
    if found:
        problems.append("Template residue: " + ", ".join(found))
    return problems


def brief_lines(item: FlowItem) -> list[str]:
    """What the Content Brief Builder decided, as prompt lines (empty when there is no brief)."""
    b = item.data.get("brief")
    if not isinstance(b, dict):
        return []
    return [f"ARTICLE TYPE: {b.get('article_type')} (intent: {b.get('intent')}). Suggested section pattern: " + "; ".join(b.get("section_pattern") or []),
            "Put the keyword in the H1 and the first 100 words only; do not repeat it in every heading."]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    async def one(item: FlowItem) -> FlowItem:
        evidence = evidence_of(item)
        keyword = keyword_of(item)
        known = {e["id"] for e in evidence}
        prompt = "\n".join([
            f"TARGET KEYWORD: {keyword}",
            f"CITY: {item.data.get('city') or 'none'} · COURSE: {item.data.get('course') or 'none'}",
            f"LOCAL DATA AVAILABLE: {'yes' if has_local_data(item) else 'no (do not plan a city section)'}",
            f"AUDIENCE: {call.setting('audience', 'readers comparing their options')} · TONE: {call.setting('tone', 'professional')}",
            *(brief_lines(item)),
            "EVIDENCE (the only facts you may plan around):",
            *[f"[{e['id']}] {truncate_words(str(e['text']), 300)}" for e in evidence[:30]],
            "",
            f"Plan an H1 (max {H1_MAX} characters, containing the target keyword), {MIN_SECTIONS}–{MAX_SECTIONS} sections with the "
            f"evidence ids each may use, 1–{MAX_SLOTS} image slots and up to 4 FAQ answers taken from the evidence.",
        ])
        context = {"keyword": keyword, "city": item.data.get("city"), "course": item.data.get("course"), "local": has_local_data(item),
                   "evidence": [{"id": e["id"], "text": e["text"], "kind": e.get("kind")} for e in evidence[:30]], "title": item.title}
        fixes: list[str] = []
        try:
            raw = await call.model(task="seoc_outline", prompt=prompt, schema=OutlineOut, context=context,
                                   validate=lambda o: _problems(o, keyword, known), max_tokens=1200)
            outline, fixes = repair(raw, item, evidence)
            source = "model"
        except RetryableError as exc:  # invalid after the repair loop, or the model is unavailable
            await call.log(f"'{item.title[:60]}': deterministic outline used ({str(exc)[:120]})", "warn")
            outline, source = fallback_outline(item, evidence), "rules"
        if fixes:
            await call.log(f"'{item.title[:60]}': " + "; ".join(fixes[:4]))
        item.data["outline"] = {**outline, "source": source}
        item.data["image_slots"] = outline["image_slots"]
        if "evidence" not in item.data:
            item.data["evidence"] = evidence
        return item

    out = await call.for_each(items, one, label="Outline")
    await call.log(f"Outlines for {len(out)} item(s)")
    return out

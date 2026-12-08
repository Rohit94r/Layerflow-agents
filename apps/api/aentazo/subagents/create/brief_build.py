"""brief_build: the content brief for each topic, before anyone plans or writes. Deterministic.

For every topic item it decides, from rules and the evidence the team already has:
  intent + article type  how-to, comparison, best-of, guide or explainer, with the section pattern readers expect
  keyword placement      title, H1, URL slug, meta description and the first 100 words (not every heading)
  meta targets           title 50-60 characters, description 130-150
  information gain       what this article can say that other pages cannot, taken ONLY from first-party data and figures
                         in the evidence; if there is none the brief says so instead of pretending
  E-E-A-T requirements   byline, dated sourced figures, first-hand data, last-updated date
  internal links         up to 5 real published pages that fit the topic (never invented)
The outline planner receives the article type and section pattern. Based on the brief format of claude-seo's
seo-content-brief skill (MIT, AgriciDaniel/claude-seo); see docs/platform/seo-playbooks.md."""

from __future__ import annotations

import re
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.kinds.keyword_researcher import intent_of
from aentazo.services.slug import slugify
from aentazo.services.text import content_tokens, numbers_in
from aentazo.subagents.create.outline_build import evidence_of, has_local_data, keyword_of

TEMPLATES: dict[str, list[str]] = {
    "how-to": ["Quick answer", "What you need", "Step-by-step", "Common mistakes", "Next steps"],
    "comparison": ["Quick comparison", "Key differences", "Which to choose", "Questions answered"],
    "best-of": ["Top picks at a glance", "How the options were compared", "Details of each option", "How to choose"],
    "guide": ["Direct answer", "Background and context", "Key facts and figures", "Common mistakes", "How to decide"],
    "explainer": ["What it is", "How it works", "Why it matters", "Examples"],
}


def article_type(keyword: str, intent: str) -> str:
    k = keyword.lower()
    if re.search(r"\b(how to|how do|steps?|tutorial|checklist)\b", k):
        return "how-to"
    if re.search(r"\b(vs|versus|compare|comparison|difference|alternatives?)\b", k):
        return "comparison"
    if re.search(r"\b(what is|what are|meaning|definition|explained)\b", k):
        return "explainer"
    if re.search(r"\b(best|top|ranking|rankings|list)\b", k) or intent == "commercial":
        return "best-of"
    return "guide"


def info_gain(item: FlowItem, evidence: list[dict]) -> list[str]:
    out = []
    if has_local_data(item):
        fields = [k for k, v in (item.data.get("local_data") or {}).items() if v not in (None, "", [], {})]
        out.append("First-party local data from your own site: " + ", ".join(fields[:6]))
    figs = sum(1 for e in evidence if numbers_in(str(e.get("text") or "")))
    if figs >= 3:
        out.append(f"{figs} sourced figures to compare side by side (a table is justified)")
    if item.data.get("gsc"):
        g = item.data["gsc"]
        out.append(f"Real search demand: {g.get('impressions')} impressions at position {g.get('position')} in Search Console")
    return out


def links_for(keyword: str, published: list[dict[str, Any]], n: int = 5) -> list[dict[str, str]]:
    kt = set(content_tokens(keyword))
    scored = []
    for c in published:
        t = set(content_tokens(str(c.get("title") or "")))
        if kt and t and (ov := len(kt & t)) >= 1 and slugify(str(c.get("slug") or "")) != slugify(keyword):
            scored.append((ov / max(1, len(kt)), c))
    scored.sort(key=lambda x: -x[0])
    return [{"title": str(c.get("title") or ""), "slug": str(c.get("slug") or "")} for _, c in scored[:n]]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    published = await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=500)
    published = [c for c in published or [] if c.get("status") in ("published", "approved")]
    for it in items:
        keyword = keyword_of(it)
        if not keyword:
            continue
        intent = str(it.data.get("intent") or intent_of(keyword)[0])
        kind = article_type(keyword, intent)
        evidence = evidence_of(it)
        gain = info_gain(it, evidence)
        links = links_for(keyword, published)
        brief = {"keyword": keyword, "intent": intent, "article_type": kind, "section_pattern": TEMPLATES[kind],
                 "keyword_placement": ["title tag (near the front)", "H1", "URL slug", "meta description", "first 100 words"],
                 "meta": {"title_chars": [50, 60], "description_chars": [130, 150]},
                 "information_gain": gain or ["No first-party data in the evidence: the article can only organise published facts, so add original value (data, an expert quote) before publishing"],
                 "eeat": ["Byline with a real author", "Dated, sourced figures (name the publisher)", "A visible last-updated date",
                          "First-hand or first-party data where it exists"],
                 "internal_links": links, "has_information_gain": bool(gain)}
        it.data["brief"] = brief
        it.data["article_type"] = kind
    call.shared["briefs"] = [{"keyword": i.data["brief"]["keyword"], "type": i.data["brief"]["article_type"], "intent": i.data["brief"]["intent"],
                              "information_gain": i.data["brief"]["has_information_gain"], "internal_links": len(i.data["brief"]["internal_links"])}
                             for i in items if i.data.get("brief")]
    await call.log(f"Briefs for {len(call.shared['briefs'])} topic(s)")
    return items

"""Test data and a team-runner context for the SEO content + quality agent tests (blog writer, images, SEO applier,
quality gate). Everything here is test fixture data (fictional "Sample …" college); nothing reaches product paths."""

from __future__ import annotations

import copy
import uuid
from contextlib import asynccontextmanager
from typing import Any

from aentazo.harness.registry import get_registry
from aentazo.harness.teams import run_primary
from aentazo.core.agent import AgentContext, TenantSnapshot
from aentazo.platform.flow import FlowItem
from aentazo.platform.runtime import RunContext, StepAgent
from aentazo.providers.registry import get_provider

DOMAIN = "collegeapplier.example.com"
SITE = f"https://{DOMAIN}"
KEYWORD = "best btech colleges in pune"
TARGET = f"{SITE}/btech-colleges-in-pune"
LOCAL = {"name": "Sample Institute of Technology Pune", "city": "pune", "fees_total": 760000, "placement_rate": 84, "nirf_rank": 64,
         "courses": ["btech", "bca"], "entrance_exams": ["JEE Main", "MHT CET"]}
SOURCE_TEXT = ("Engineering admissions in Pune opened for the new session with 12400 seats across affiliated colleges. "
               "The state cell said 38 colleges in the district offer the BTech programme this year. "
               "Counselling rounds will run for six weeks, according to the admissions notice. "
               "Students need a valid entrance score to register for counselling.")
SOURCES = [{"url": "https://news.example.com/pune-admissions", "title": "Pune engineering admissions open", "text": SOURCE_TEXT,
            "published_at": "2026-11-20T08:00:00+00:00", "publisher": "news.example.com"}]

EVIDENCE = [
    {"id": "e1", "text": "Engineering admissions in Pune opened for the new session with 12400 seats across affiliated colleges.",
     "source_url": SOURCES[0]["url"], "kind": "source", "numbers": ["12400"]},
    {"id": "e2", "text": "The state cell said 38 colleges in the district offer the BTech programme this year.",
     "source_url": SOURCES[0]["url"], "kind": "source", "numbers": ["38"]},
    {"id": "e3", "text": "Sample Institute of Technology Pune (pune): Total fees: 760000", "source_url": None, "kind": "dataset", "numbers": ["760000"]},
    {"id": "e4", "text": "Sample Institute of Technology Pune (pune): Placement rate (%): 84", "source_url": None, "kind": "dataset", "numbers": ["84"]},
    {"id": "e5", "text": "Sample Institute of Technology Pune (pune): NIRF rank: 64", "source_url": None, "kind": "dataset", "numbers": ["64"]},
    {"id": "e6", "text": "Students need a valid entrance score to register for counselling.", "source_url": SOURCES[0]["url"], "kind": "source",
     "numbers": []},
]

ARTICLE = f"""# Best BTech Colleges in Pune: What the Figures Show

![Campus lawn at a college in Pune](https://img.example.com/c.png "Bo / flickr · CC0")

This guide to {KEYWORD} brings together published figures and current reporting from the sources listed on this page.

## Key facts at a glance

Engineering admissions in Pune opened for the new session with 12400 seats across affiliated colleges. The state cell said 38 colleges in the district offer the BTech programme this year.

## Fees, placements and rankings

Sample Institute of Technology Pune reports total fees of 760000 and a placement rate of 84 per cent. Its NIRF rank is 64.

## How to compare the options

Counselling rounds will run for six weeks, according to the admissions notice. Students need a valid entrance score to register for counselling.
"""
SUMMARY = ("Compare BTech colleges in Pune with published fees, placement rates and NIRF ranks, including total fees of 760000 and a "
           "placement rate of 84 per cent.")
SEO = {
    "title_tag": "BTech Colleges in Pune: Fees, Placements and Ranks",
    "meta_description": SUMMARY,
    "slug": "btech-colleges-in-pune",
    "canonical_url": TARGET,
    "og": {"title": "BTech Colleges in Pune: Fees, Placements and Ranks", "description": SUMMARY, "url": TARGET, "type": "article"},
    "keywords": [KEYWORD],
    "json_ld": [{"@context": "https://schema.org", "@type": "Article", "headline": "Best BTech Colleges in Pune: What the Figures Show"}],
    "issues": [],
}
IMAGES = [{"slot": "hero", "url": "https://img.example.com/c.png", "source_url": "https://img.example.com/c.png", "alt": "Campus lawn at a college in Pune",
           "license": "CC0", "credit": "Bo / flickr", "stored": False}]


def topic_item() -> FlowItem:
    """What the Topic Finder hands the Blog Writer: a planned page with sources and local data."""
    return FlowItem(title=KEYWORD, url=SOURCES[0]["url"], text=SOURCE_TEXT,
                    data={"keyword": KEYWORD, "keywords": [KEYWORD, "btech fees in pune"], "city": "pune", "course": "btech",
                          "cluster_id": "pune-btech", "target_url": TARGET, "canonical": TARGET, "local_data": copy.deepcopy(LOCAL),
                          "sources": copy.deepcopy(SOURCES)})


def article_item(*, extra_sentence: str = "", with_seo: bool = True, with_images: bool = True) -> FlowItem:
    """A finished draft as the quality gate / SEO applier see it."""
    md = ARTICLE if not extra_sentence else ARTICLE.rstrip("\n") + " " + extra_sentence + "\n"
    data: dict[str, Any] = {"keyword": KEYWORD, "city": "pune", "course": "btech", "target_url": TARGET, "canonical": TARGET,
                            "local_data": copy.deepcopy(LOCAL), "sources": copy.deepcopy(SOURCES), "evidence": copy.deepcopy(EVIDENCE),
                            "duplicate": {"is_duplicate": False, "of": None, "similarity": 0.0}}
    if with_seo:
        data["seo"] = copy.deepcopy(SEO)
    if with_images:
        data["images"] = copy.deepcopy(IMAGES)
        data["image_slots"] = [{"slot": "hero", "after_heading": "", "query": "btech college campus pune", "purpose": "Lead image"}]
    return FlowItem(title="Best BTech Colleges in Pune: What the Figures Show", text=SOURCE_TEXT, summary=SUMMARY,
                    formats={"article": md}, data=data)


@asynccontextmanager
async def team(tenant, key: str, *, config: dict[str, Any] | None = None, persist: bool = False, step: dict[str, Any] | None = None):
    """(rctx, validated config) to run primary agent `key` as its whole team through the team runner."""
    from aentazo.platform.catalog import validate_config
    from tests.conftest import make_fetcher

    reg = get_registry()
    m = reg.get(key)
    assert m is not None and m.is_primary, reg.problems
    fetcher = make_fetcher()
    rctx = RunContext(
        agent_ctx=AgentContext(tenant=TenantSnapshot.of(tenant), provider=get_provider(), fetcher=fetcher),
        agent=StepAgent(id=str(uuid.uuid4()), name=m.name, kind=key, model=m.model if m.model in ("fast", "writer") else "fast",
                        tools=reg.tools_for(key), limits={}),
        persist=persist, workspace_name=tenant.name, workspace_domain=DOMAIN, step=step if step is not None else {}, step_no=1,
    )
    cfg = validate_config(key, dict(config or {}), require=False)
    try:
        yield rctx, cfg
    finally:
        await fetcher.close()


async def run_team(rctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    return list(await run_primary(rctx, cfg, items))

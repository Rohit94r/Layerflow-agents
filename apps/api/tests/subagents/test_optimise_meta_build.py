"""meta_build: the SEO block by rules — title 30–60 (not the H1), meta 140–158 with a concrete detail, 3–8 word slug
matching the planned URL, canonical, Open Graph; reproducible (same article → same block)."""

from __future__ import annotations

import copy

from aentazo.harness.contracts import check_output
from aentazo.seo.meta import validate_seo
from aentazo.services.seo_rules import META_MAX, META_MIN, TITLE_MAX, TITLE_MIN
from tests.agents.seo_create_helpers import KEYWORD, SITE, TARGET, article_item
from tests.harness_helpers import agent_call, run_agent

CONFIG = {"site_url": SITE, "path_prefix": "/blog", "brand_name": "CollegeApplier", "primary_keywords": []}


async def test_metadata_passes_every_seo_rule_and_is_reproducible(tenant):
    item = article_item(with_seo=False)
    async with agent_call(tenant, "meta_build", config=CONFIG) as call:
        out = await run_agent(call, [copy.deepcopy(item)])
        again = await run_agent(call, [copy.deepcopy(item)])
    seo = out[0].data["seo"]
    assert TITLE_MIN <= len(seo["title_tag"]) <= TITLE_MAX and seo["title_tag"].lower() != seo["h1"].lower()
    assert META_MIN <= len(seo["meta_description"]) <= META_MAX
    assert seo["slug"] == "btech-colleges-in-pune" and seo["canonical_url"] == TARGET, "the planned URL decides slug + canonical"
    assert seo["og"]["url"] == TARGET and seo["og"]["type"] == "article"
    assert seo["keywords"][0] == KEYWORD
    assert seo["issues"] == [] and validate_seo(seo, brand="CollegeApplier") == []
    assert again[0].data["seo"] == seo, "same article, same metadata"
    assert check_output(call.manifest, out) == []


async def test_without_a_planned_url_the_site_and_prefix_build_the_canonical(tenant):
    item = article_item(with_seo=False)
    item.data.pop("target_url")
    item.data.pop("canonical")
    async with agent_call(tenant, "meta_build", config=CONFIG) as call:
        out = await run_agent(call, [item])
    seo = out[0].data["seo"]
    assert seo["canonical_url"] == f"{SITE}/blog/{seo['slug']}"
    assert 3 <= len(seo["slug"].split("-")) <= 8

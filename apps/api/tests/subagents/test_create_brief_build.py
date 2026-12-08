"""brief_build: article type from intent, keyword placement, information gain only from real data, real internal links."""

from __future__ import annotations

from aentazo.subagents.create.brief_build import article_type, links_for
from tests.agents.seo_create_helpers import EVIDENCE, topic_item
from tests.harness_helpers import agent_call, run_agent


def test_article_type_rules():
    assert article_type("how to apply for btech", "informational") == "how-to"
    assert article_type("btech vs bca", "commercial") == "comparison"
    assert article_type("best btech colleges in pune", "commercial") == "best-of"
    assert article_type("what is nirf ranking", "informational") == "explainer"
    assert article_type("btech admission process", "informational") == "guide"


def test_internal_links_are_real_pages_that_fit():
    pub = [{"title": "BTech fees in Mumbai", "slug": "btech-fees-mumbai"}, {"title": "Gardening tips", "slug": "gardening"}]
    got = links_for("btech fees in pune", pub)
    assert [g["slug"] for g in got] == ["btech-fees-mumbai"]


async def test_brief_uses_only_real_information_gain(tenant):
    with_data = topic_item()
    with_data.data["evidence"] = [dict(e) for e in EVIDENCE]
    without = topic_item()
    without.data.pop("local_data")
    without.data["evidence"] = [dict(e) for e in EVIDENCE if e["kind"] == "source"][:1]
    async with agent_call(tenant, "brief_build", config={}) as call:
        out = await run_agent(call, [with_data, without])
    a, b = out[0].data["brief"], out[1].data["brief"]
    assert a["has_information_gain"] and "First-party local data" in a["information_gain"][0]
    assert not b["has_information_gain"] and "No first-party data" in b["information_gain"][0], "it says so instead of pretending"
    assert a["article_type"] == "best-of" and a["meta"]["title_chars"] == [50, 60]
    assert call.shared["briefs"][0]["type"] == "best-of"

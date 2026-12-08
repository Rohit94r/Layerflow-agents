"""topic_ideas: topics come from the client's own website (page titles), built only from words the site uses; skipped
when a page plan exists; never repeats a published slug; rule-only fallback when the model is down."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.subagents.plan.topic_ideas import clean_title, derive, valid_keyword
from tests.harness_helpers import agent_call, run_agent


def test_keyword_rules():
    assert clean_title("Best B.Tech Colleges in Pune | Facts Portal") == "best b tech colleges in pune"
    tokens = {"colleges", "pune", "engineering"}
    assert valid_keyword("engineering colleges pune", tokens) == "engineering colleges pune"
    assert valid_keyword("cheap crypto casinos", tokens) is None, "off-topic: no word the site uses"
    assert valid_keyword("colleges", tokens) is None, "a single word is not a search phrase"
    assert valid_keyword("colleges in {city}", tokens) is None, "template residue"
    assert [d["keyword"] for d in derive([("Engineering Colleges | Brand", "u")], tokens, 5)] == ["engineering colleges"]


async def test_ideas_are_plan_items_from_the_site(tenant):
    async with agent_call(tenant, "topic_ideas", config={"site_url": "https://facts.example.com"}, domain="facts.example.com") as call:
        out = await run_agent(call, [])
    plans = [i for i in out if i.data.get("plan_item")]
    assert plans and all(p.data["page_type"] == "blog" and p.data["cluster_id"].startswith("idea-") for p in plans)
    assert call.shared["topic_ideas"], "the report lists the ideas"
    assert len({p.data["keyword"] for p in plans}) == len(plans)


async def test_a_page_plan_means_no_ideas(tenant):
    plan = FlowItem(title="btech colleges in pune", data={"plan_item": True, "keyword": "btech colleges in pune"})
    async with agent_call(tenant, "topic_ideas", config={"site_url": "https://facts.example.com"}, domain="facts.example.com") as call:
        out = await run_agent(call, [plan])
    assert out == [plan]


async def test_no_site_is_skipped(tenant):
    async with agent_call(tenant, "topic_ideas", config={}, domain="") as call:
        out = await run_agent(call, [])
    assert out == []

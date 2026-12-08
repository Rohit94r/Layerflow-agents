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


async def test_second_run_is_never_empty_the_ideas_dataset_is_a_backlog(tenant):
    """Run 1 suggests ideas and queues them; the writer publishes one; run 2 marks it written, hands the rest of the
    backlog over first and never re-suggests a queued or written topic."""
    from tests.agents.seo_team_helpers import make_content, make_dataset

    fields = [{"key": k, "label": k, "type": "text"} for k in ("keyword", "intent", "angle", "source", "status", "suggested_at")]
    ds = await make_dataset(tenant, "seo-topic-ideas", "keyword", fields, [])
    cfg = {"site_url": "https://facts.example.com", "ideas_dataset": ds}
    async with agent_call(tenant, "topic_ideas", config=cfg, domain="facts.example.com", persist=True) as call:
        first = [i for i in await run_agent(call, []) if i.data.get("plan_item")]
    assert first
    done = first[0].data["keyword"]
    await make_content(tenant, done.title(), "body", slug=done.replace(" ", "-"))

    async with agent_call(tenant, "topic_ideas", config=cfg, domain="facts.example.com", persist=True) as call:
        second = [i for i in await run_agent(call, []) if i.data.get("plan_item")]
        rows = {r["keyword"]: r for r in await call.tool("dataset.query", dataset_id=ds, limit=100)}
    assert second, "the second run still has work: the queued backlog"
    keywords = [i.data["keyword"] for i in second]
    assert done not in keywords, "a written topic is never handed to the writer again"
    assert {i.data["keyword"] for i in first[1:]} <= set(keywords), "unwritten ideas from run 1 are queued first"
    assert rows[done]["status"] == "written"
    assert all(rows[k]["status"] == "queued" for k in keywords)


async def test_competitor_topics_become_ideas_only_when_on_topic(tenant):
    from tests.agents.seo_team_helpers import make_dataset

    fields = [{"key": k, "label": k, "type": "text"} for k in ("keyword", "competitor", "source_url", "status")]
    rows = [{"keyword": "engineering colleges placement record", "competitor": "rival.example", "source_url": "https://rival.example/a"},
            {"keyword": "cheap crypto casino bonus", "competitor": "rival.example", "source_url": "https://rival.example/b"}]
    comp = await make_dataset(tenant, "scraper-competitor-topics", "keyword", fields, rows)
    cfg = {"site_url": "https://facts.example.com", "competitor_topics_dataset": comp, "ideas_per_run": 30}
    async with agent_call(tenant, "topic_ideas", config=cfg, domain="facts.example.com", persist=True) as call:
        out = [i for i in await run_agent(call, []) if i.data.get("plan_item")]
    by_source = {i.data["keyword"]: i.data["idea_source"] for i in out}
    assert "cheap crypto casino bonus" not in by_source, "off-topic competitor posts are ignored"
    assert by_source.get("engineering colleges placement record") == "competitor", by_source

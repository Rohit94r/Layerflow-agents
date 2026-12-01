"""topic_rank: freshness × fit × evidence; sources already covered by published content are dropped."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import make_content
from tests.harness_helpers import agent_call, run_agent


def plan_item() -> FlowItem:
    return FlowItem(title="btech colleges in pune", data={"keyword": "btech colleges in pune", "keywords": ["btech fees in pune"],
                                                         "cluster_id": "pune-btech", "plan_item": True})


async def test_topic_rank_orders_by_freshness_fit_and_evidence(tenant):
    now = datetime.now(UTC)
    fresh = FlowItem(title="Pune btech colleges raise fees for 2026", url="https://news.example.com/pune-fees",
                     text="Pune btech colleges raised fees by 12% to 2,80,000 rupees, with 45 colleges and 18,000 seats.",
                     published_at=now.isoformat())
    stale = FlowItem(title="Pune btech colleges announce placement week", url="https://news.example.com/old",
                     text="Placement week in Pune btech colleges.", published_at=(now - timedelta(days=200)).isoformat())
    unrelated = FlowItem(title="Monsoon arrives in Kerala", url="https://news.example.com/weather", text="Rainfall of 120 mm in Kochi.",
                         published_at=now.isoformat())
    async with agent_call(tenant, "topic_rank") as call:
        out = await run_agent(call, [unrelated, stale, plan_item(), fresh])
    assert out[0].data["plan_item"] is True
    ranked = [o.url for o in out[1:]]
    assert ranked[0] == "https://news.example.com/pune-fees"
    assert out[1].data["score"] > next(o for o in out if o.url == "https://news.example.com/old").data["score"]
    assert all(0 <= o.data["score"] <= 100 for o in out[1:])
    assert check_output(call.manifest, out) == []


async def test_topic_rank_drops_what_is_already_published(tenant):
    await make_content(tenant, "Pune btech colleges raise fees for 2026", "Fees rose in Pune.", slug="pune-btech-fees-2026")
    dup = FlowItem(title="Pune btech colleges raise fees for 2026", url="https://wire.example.org/pune-fees", text="Fees rose 12%.")
    new = FlowItem(title="JEE Main 2026 registration opens", url="https://news.example.com/jee", text="Registration opens on 1 November.")
    async with agent_call(tenant, "topic_rank") as call:
        out = await run_agent(call, [plan_item(), dup, new])
    urls = [o.url for o in out if not o.data.get("plan_item")]
    assert urls == ["https://news.example.com/jee"]

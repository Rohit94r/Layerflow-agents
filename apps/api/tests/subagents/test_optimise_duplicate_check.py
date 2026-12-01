"""duplicate_check: a near copy of published content (or of another item in the batch) is flagged; same input → same
verdict."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import make_content
from tests.harness_helpers import agent_call, run_agent

BODY = ("Engineering colleges in Pune raised their B.Tech fees this year, and students now compare placement records, "
        "entrance exam cut-offs and hostel costs before they choose a campus in the city or nearby districts.")
OTHER = ("The monsoon session of the state legislature will discuss new rules for coaching centres, including fee caps, "
         "refund policies and the minimum age for students who join residential coaching programmes.")


async def test_duplicate_of_published_content_is_flagged(tenant):
    await make_content(tenant, "Pune B.Tech fees rise", BODY, slug="pune-btech-fees-rise")
    items = [FlowItem(title="Fees go up at Pune engineering colleges", formats={"article": BODY}),
             FlowItem(title="Coaching centre rules", formats={"article": OTHER})]
    async with agent_call(tenant, "duplicate_check") as call:
        out = await run_agent(call, items)
        again = await run_agent(call, [FlowItem(title=i.title, formats=dict(i.formats)) for i in items])
    assert out[0].data["duplicate"]["is_duplicate"] is True and "duplicate" in out[0].flags
    assert out[0].data["duplicate"]["of"]["slug"] == "pune-btech-fees-rise"
    assert out[1].data["duplicate"]["is_duplicate"] is False
    assert [o.data["duplicate"] for o in out] == [o.data["duplicate"] for o in again]
    assert check_output(call.manifest, out) == []


async def test_duplicates_inside_one_batch(tenant):
    items = [FlowItem(title="Pune fees", formats={"article": BODY}), FlowItem(title="Pune fees again", formats={"article": BODY})]
    async with agent_call(tenant, "duplicate_check") as call:
        out = await run_agent(call, items)
    assert out[0].data["duplicate"]["is_duplicate"] is False and out[1].data["duplicate"]["is_duplicate"] is True

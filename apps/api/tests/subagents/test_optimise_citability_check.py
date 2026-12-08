"""citability_check: scores quotability, reports what is missing, flags under the floor, never rewrites."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.seo.geo import citability
from tests.harness_helpers import agent_call, run_agent

GOOD = ("# BTech fees in Pune\n\nBTech fees in Pune average 180000 a year, according to the 2026 admissions notice.\n\n"
        "## What are the fees?\n\nAccording to the college, 87% of students were placed in 2026. Fees are 180000 per year.\n\n"
        "## How to apply\n\nApply through the state counselling portal before June.\n\n## Which exams count?\n\nJEE Main scores are accepted, the notice reported.\n")
WEAK = "# Colleges\n\n" + "Colleges are great and many students enjoy them very much in many ways. " * 12 + "\n"


def test_scores_reflect_the_structure():
    assert citability(GOOD)["score"] >= 85
    weak = citability(WEAK)
    assert weak["score"] < 50 and "Opens with the answer in about 60 words or fewer" in weak["missing"]


async def test_agent_flags_weak_articles_and_leaves_text_alone(tenant):
    good = FlowItem(title="good", formats={"article": GOOD})
    weak = FlowItem(title="weak", formats={"article": WEAK})
    async with agent_call(tenant, "citability_check", config={}) as call:
        out = await run_agent(call, [good, weak])
    assert out[0].formats["article"] == GOOD and out[1].formats["article"] == WEAK
    assert out[0].data["citability"]["score"] > out[1].data["citability"]["score"]
    assert "low_citability" in out[1].flags and "low_citability" not in out[0].flags

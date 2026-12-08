"""claim_verify: every number must trace to the evidence. Repair on (blog writer) removes the sentence with the
invented number; repair off (quality gate) keeps the text and flags the item. Headings are never rewritten."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from tests.agents.seo_create_helpers import article_item
from tests.harness_helpers import agent_call, run_agent

INVENTED = "Average fees across Pune fell to 999999 rupees last year."


async def test_repair_removes_sentences_with_invented_numbers(tenant):
    item = article_item(extra_sentence=INVENTED)
    async with agent_call(tenant, "claim_verify", primary="blog_writer") as call:
        out = await run_agent(call, [item])
    claims = out[0].data["claims"]
    assert INVENTED in claims["removed"] and claims["untraced"] == []
    assert "999999" not in out[0].formats["article"] and "12400" in out[0].formats["article"]
    assert "untraced_numbers" not in out[0].flags
    assert claims["total"] >= 5 and claims["checked_against"] == "evidence"
    assert check_output(call.manifest, out) == []


async def test_without_repair_the_item_is_flagged_and_unchanged(tenant):
    item = article_item(extra_sentence=INVENTED)
    before = item.formats["article"]
    async with agent_call(tenant, "claim_verify", primary="quality_fact_gate", config={"claim_repair": False}) as call:
        out = await run_agent(call, [item])
    assert out[0].formats["article"] == before
    assert out[0].data["claims"]["untraced"] == ["999999"] and "untraced_numbers" in out[0].flags

    clean = article_item()
    async with agent_call(tenant, "claim_verify", primary="quality_fact_gate", config={"claim_repair": False}) as call:
        ok = await run_agent(call, [clean])
    assert ok[0].data["claims"]["untraced"] == [] and "untraced_numbers" not in ok[0].flags


def test_image_credits_are_not_claims():
    """"CC BY-SA 4.0" in an image credit must not count as a number missing from the evidence (it blocked publishing)."""
    from aentazo.seo.checklist import NumberIndex, untraced_numbers

    md = '![A campus](http://x/media/ab1234.png "Chen \u00b7 CC BY-SA 4.0")\n\nFees are 180000 per year.'
    assert untraced_numbers(md, NumberIndex.of("Fees are 180000 per year.")) == []
    assert untraced_numbers(md, NumberIndex.of("nothing")) == ["180000"]

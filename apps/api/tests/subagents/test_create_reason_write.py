"""reason_write: one sentence per scored lead; score and category are never changed; the rule-based reason is the
deterministic fallback."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.leads.scoring import ScoreConfig, rules_reason, score_lead
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent

ENQUIRY = {"name": "Riya Sharma", "email": "riya.sharma@brightpath.example", "city": "pune", "course": "mba", "budget": 250000,
           "timeline_days": 14, "source": "apply_form"}


async def test_reason_write_explains_without_changing_the_rule_score(tenant):
    result = score_lead(ENQUIRY, ScoreConfig(service_cities=["pune"], active_courses=["mba"]))
    assert result["score"] == 100 and result["category"] == "hot"
    lead = FlowItem(title="Riya Sharma", data={**ENQUIRY, **result, "lead_id": "ld_000000000001"})
    unscored = FlowItem(title="not a lead")
    async with agent_call(tenant, "reason_write") as call:
        out = await run_agent(call, [lead, unscored])
    d = out[0].data
    assert d["reason_source"] == "model" and len(d["reason"]) >= 10
    assert d["score"] == 100 and d["category"] == "hot" and d["score_breakdown"] == result["score_breakdown"]
    assert "reason" not in out[1].data
    assert call.rctx.model_calls == 1
    assert check_output(call.manifest, out) == []


def test_rule_reason_is_deterministic():
    result = score_lead(ENQUIRY, ScoreConfig(service_cities=["pune"], active_courses=["mba"]))
    assert rules_reason(result) == rules_reason(result) and rules_reason(result).startswith("Hot lead (100/100)")

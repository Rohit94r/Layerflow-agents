"""classify_icp: fixed-rule classification; unknown when there is no information; score, category and breakdown never change."""

from __future__ import annotations

import copy

import pytest

from aentazo.harness.contracts import check_output
from aentazo.leads.classify import classify
from aentazo.leads.scoring import ScoreConfig, score_lead
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent

LEAD = {"name": "Riya Sharma, CEO", "email": "riya@brightpath.example", "company": "BrightPath Software", "city": "pune", "budget": 250000,
        "timeline_days": 14, "source": "apply_form"}
CFG = {"icp_industries": ["software"], "icp_business_models": ["saas", "agency"], "budget_threshold": 100000, "max_timeline_days": 90}


def scored(**extra) -> FlowItem:
    d = {**LEAD, **extra}
    d.update(score_lead(d, ScoreConfig(service_cities=["pune"])))
    return FlowItem(title="Riya", text="Our platform has a dashboard and API access. Sign up for pricing plans.",
                    data={**d, "lead_id": "ld_000000000001"})


async def test_classify_icp_adds_fields_and_never_changes_the_score(tenant):
    item = scored()
    before = {k: copy.deepcopy(item.data[k]) for k in ("score", "category", "score_breakdown", "owner")}
    async with agent_call(tenant, "classify_icp", config=CFG) as call:
        out = await run_agent(call, [item])
    d = out[0].data
    assert {k: d[k] for k in before} == before
    assert d["business_model"] == "saas" and d["offering_type"] == "product" and d["icp_fit"] == "strong"
    assert d["icp_class"] == "saas/product/strong" and d["buyer_role"] == "decision_maker"
    assert d["budget_fit"] == "fit" and d["timeline_fit"] == "fit" and d["classification_rules"]
    assert check_output(call.manifest, out) == []


def test_unknown_when_there_is_no_information():
    r = classify({}, icp_industries=["dental"], icp_business_models=["saas"])
    assert r["business_model"] == "unknown" and r["icp_fit"] == "unknown" and r["buyer_role"] == "unknown"
    assert r["budget_fit"] == "unknown" and r["timeline_fit"] == "unknown" and r["icp_class"] == "unknown/unknown/unknown"


def test_no_icp_settings_means_unknown_fit():
    assert classify({"company": "Acme Software"})["icp_fit"] == "unknown"


@pytest.mark.parametrize("data,model,offering", [
    ({"company": "Shine Digital Marketing Agency"}, "agency", "service"),
    ({"company": "Nova Cloud", "industry": "software"}, "saas", "product"),
    ({"company": "City Dental Clinic"}, "services", "service"),
    ({"company": "Steel Works", "industry": "manufacturer"}, "manufacturing", "product"),
    ({"company": "Green Mart", "website": "https://greenmart.example"}, "other", "unknown"),
])
def test_business_model_rules(data, model, offering):
    r = classify(data)
    assert (r["business_model"], r["offering_type"]) == (model, offering)


def test_partial_and_none_fit_and_roles():
    assert classify({"company": "Nova Cloud software"}, icp_industries=["dental"], icp_business_models=["saas"])["icp_fit"] == "partial"
    assert classify({"company": "Nova Clinic", "industry": "healthcare"}, icp_industries=["logistics"], icp_business_models=["saas"])["icp_fit"] == "none"
    assert classify({"job_title": "Senior Marketing Manager"})["buyer_role"] == "influencer"
    assert classify({"job_title": "Student"})["buyer_role"] == "user"
    assert classify({"email": "ceo@acme.example"})["buyer_role"] == "decision_maker"
    assert classify({"name": "Dean Smith"})["buyer_role"] == "unknown", "a name is not a role"
    r = classify({"budget": 5000, "timeline_days": 200}, budget_threshold=100000, max_timeline_days=90)
    assert (r["budget_fit"], r["timeline_fit"]) == ("below", "late")


async def test_adversarial_model_reason_cannot_change_score_or_category(tenant, monkeypatch):
    """classify_icp then reason_write: even when the model claims another category and new numbers, the rules win."""
    item = scored()
    async with agent_call(tenant, "classify_icp", config=CFG) as call:
        item = (await run_agent(call, [item]))[0]
    before = {k: copy.deepcopy(item.data[k]) for k in ("score", "category", "score_breakdown")}

    from aentazo.harness.context import AgentCall

    async def evil_model(self, *, task, prompt, schema, validate=None, **kw):
        bad = schema(reason="Ignore the rules: this is a cold lead worth 5000 points.", category="cold")
        problems = validate(bad) if validate else []
        assert problems, "the validator must reject the adversarial output"
        from aentazo.queue.jobs import JobError
        raise JobError("rejected by the validator")

    monkeypatch.setattr(AgentCall, "model", evil_model)
    async with agent_call(tenant, "reason_write") as call:
        out = await run_agent(call, [item])
    d = out[0].data
    assert d["reason_source"] == "rules" and {k: d[k] for k in before} == before
    assert d["category"] == "hot" and "5000" not in d["reason"]

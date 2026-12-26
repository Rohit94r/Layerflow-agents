"""email_risk: deliverability grade from fixed rules; unknown checks are retried; nothing is sent."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.leads.emailrisk import email_risk
from aentazo.platform.flow import FlowItem
from aentazo.services import emailcheck
from tests.agents.leadgen_enrich_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent


def test_grades():
    assert email_risk({})[0] == "none"
    assert email_risk({"email": "a@b.example", "email_status": "no_mx"})[0] == "high"
    assert email_risk({"email": "a@b.example", "email_status": "valid_mx", "email_flags": ["disposable"]})[0] == "high"
    assert email_risk({"email": "info@b.example", "email_status": "valid_mx", "email_flags": ["role_account"]})[0] == "medium"
    assert email_risk({"email": "a@b.example", "email_status": "unknown"})[0] == "medium"
    assert email_risk({"email": "a@b.example", "email_status": "valid_mx", "email_flags": []}) == ("low", [])


async def test_unknown_emails_are_rechecked_and_graded(tenant):
    emailcheck.TEST_MX["riskco.example"] = ["mx.riskco.example"]
    emailcheck.TEST_MX["gone-risk.example"] = []
    ds = await room_dataset(tenant, "leads", [{"lead_id": "ld_a", "email": "ana@riskco.example"}, {"lead_id": "ld_b", "email": "bo@gone-risk.example"}])
    items = [FlowItem(title="a", data={"lead_id": "ld_a", "email": "ana@riskco.example", "email_status": "unknown"}),
             FlowItem(title="b", data={"lead_id": "ld_b", "email": "bo@gone-risk.example"}),
             FlowItem(title="c", data={"lead_id": "ld_c", "phone": "+919820000000"})]
    async with agent_call(tenant, "email_risk", config={"leads_dataset": ds}, persist=True) as call:
        out = await run_agent(call, items)
    risk = {i.data["lead_id"]: i.data["email_risk"] for i in out}
    assert risk == {"ld_a": "low", "ld_b": "high", "ld_c": "none"}
    assert "email_high_risk" in out[1].flags
    rows = {r["key"]: r for r in await dataset_rows(ds)}
    assert rows["ld_b"]["email_risk"] == "high" and rows["ld_a"]["email_status"] == "valid_mx"
    assert check_output(call.manifest, out) == []

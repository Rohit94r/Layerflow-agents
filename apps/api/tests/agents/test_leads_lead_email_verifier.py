"""Email Verifier ("lead_email_verifier"): email_risk → @self."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from aentazo.services import emailcheck
from tests.agents.seo_team_helpers import run_team, team_context


async def test_email_verifier_grades_and_notes_the_risky_ones(tenant):
    emailcheck.TEST_MX["verifyco.example"] = ["mx.verifyco.example"]
    emailcheck.TEST_MX["nomail-verify.example"] = []
    items = [FlowItem(title="a", data={"lead_id": "1", "email": "ana@verifyco.example"}),
             FlowItem(title="b", data={"lead_id": "2", "email": "bo@nomail-verify.example"}),
             FlowItem(title="c", data={"lead_id": "3", "phone": "+919820000001"})]
    async with team_context(tenant, "lead_email_verifier", config={}, persist=True) as (rctx, config):
        out = await run_team(rctx, config, items)
    assert [o.data["email_risk"] for o in out] == ["low", "high", "none"]
    facts = rctx.step["team"]["shared"]["report_facts"]
    assert facts["emails_checked"] == 2 and facts["emails_without_address"] == 1
    assert check_output(get_registry().get("lead_email_verifier"), out) == []

"""enrich_email: email.verify result flows onto the lead (status + flags + one dns attempt); no email → untouched; a check
that cannot run is `unknown`, never guessed."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent


def lead(email, **kw):
    return FlowItem(title="L", url="https://src.example/x", data={"name": "L", "email": email, "source_url": "https://src.example/x", **kw})


async def test_enrich_email_statuses_flow_through(tenant):
    items = [lead("info@brightpath.example"), lead("owner@nomail.example"), lead("not-an-email"), lead("x@unregistered-domain.example"),
             lead("someone@gmail.com"), lead(None)]
    async with agent_call(tenant, "enrich_email", config={"verify_email_dns": True}) as call:
        out = await run_agent(call, items)
    status = [o.data.get("email_status") for o in out]
    assert status == ["valid_mx", "no_mx", "invalid_syntax", "unknown", status[4], None], status
    assert "free_webmail" in out[4].data["email_flags"]
    assert out[5].data.get("enrichment_attempts") is None, "no email: nothing to check"
    first = out[0].data["enrichment_attempts"][0]
    assert (first["field"], first["step"], first["outcome"], first["value"]) == ("email", "dns", "found", "valid_mx")
    assert out[1].data["enrichment_attempts"][0]["outcome"] == "not_found"
    assert all(o.data["lead_id"].startswith("ld_") for o in out), "a stable lead id is assigned before enrichment"
    assert check_output(call.manifest, out) == []


async def test_enrich_email_off_and_failure_never_guess(tenant):
    async with agent_call(tenant, "enrich_email", config={"verify_email_dns": False}) as call:
        out = await run_agent(call, [lead("info@brightpath.example")])
    assert out[0].data["email_status"] == "unknown" and out[0].data["enrichment_attempts"][0]["outcome"] == "skipped"
    async with agent_call(tenant, "enrich_email", config={}, tools=[]) as call:  # tool not allowed → ToolNotAllowed (a PermanentError)
        out = await run_agent(call, [lead("info@brightpath.example")])
    assert out[0].data["email_status"] == "unknown" and out[0].data["enrichment_attempts"][0]["outcome"] == "error"


async def test_enrich_email_lead_id_is_stable_when_an_email_is_added_later(tenant):
    from aentazo.leads.enrich import ensure_lead_id

    it = FlowItem(title="Quiet Co", url="https://d.example/x", data={"name": "Quiet Co", "phone": "+919820033333", "source_url": "https://d.example/x"})
    first = ensure_lead_id(it)
    it.data["email"] = "found-later@quietco.example"
    assert ensure_lead_id(it) == first

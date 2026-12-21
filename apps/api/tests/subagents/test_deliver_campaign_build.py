"""campaign_build: A/B variants with the Instantly placeholders (HTML paragraphs, opt-out line), always saved as a draft, created
in Instantly only with a connection and after the outreach approval (paused unless asked), optional follow-up steps, the model
cannot inject numbers / links / claims / other placeholders."""

from __future__ import annotations

import json

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.outreach_helpers import SENDER, as_settings, lead, outreach_connections, outreach_datasets
from tests.agents.seo_team_helpers import dataset_rows
from tests.fixtures.leadgen_apis import INSTANTLY_INBOX
from tests.harness_helpers import agent_call, run_agent


async def cfg(tenant, monkeypatch, leads, *, connect: bool, **extra):
    ds = await outreach_datasets(tenant, leads)
    conns = as_settings(await outreach_connections(tenant, monkeypatch))
    return {**SENDER, **ds, **({"instantly_connection": conns["instantly_connection"]} if connect else {}), **extra}


def created_payload() -> dict:
    posts = [r for r in INSTANTLY_INBOX if r.method == "POST" and r.url.path == "/api/v2/campaigns"]
    assert len(posts) == 1
    return json.loads(posts[0].content)


async def test_draft_is_saved_without_a_connection(tenant, monkeypatch):
    leads = [lead(1), lead(2, first_name=None)]
    config = await cfg(tenant, monkeypatch, leads, connect=False, ab_variants=2)
    async with agent_call(tenant, "campaign_build", config=config, persist=True) as call:
        out = await run_agent(call, leads)
    assert INSTANTLY_INBOX == [] and any("draft" in n for n in call.notes)
    row = (await dataset_rows(config["campaigns_dataset"]))[0]
    assert row["status"] == "draft" and row["leads"] == 2 and row["provider"] == "instantly" and len(row["variants"]) == 2
    for v in map(json.loads, row["variants"]):
        assert v["body"].startswith("<p>Hi {{first_name}},</p>") and "{{company_name}}" in v["subject"] + v["body"]
        assert "unsubscribe" in v["body"] and v["body"].endswith("</p>") and len(v["subject"]) <= 70
    assert all(it.data["campaign_id"] == row["campaign_id"] for it in out)
    assert check_output(call.manifest, out) == []


async def test_nothing_is_created_before_approval(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=True)
    async with agent_call(tenant, "campaign_build", config=config, persist=True) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, leads)
    assert INSTANTLY_INBOX == []
    assert (await dataset_rows(config["campaigns_dataset"]))[0]["status"] == "draft"


async def test_approved_campaign_is_created_paused_with_variants_and_leads(tenant, monkeypatch):
    leads = [lead(1), lead(2, first_name=None, company_short=None, company=None)]
    config = await cfg(tenant, monkeypatch, leads, connect=True, ab_variants=2)
    async with agent_call(tenant, "campaign_build", config=config, persist=True, step={"approved": True}) as call:
        out = await run_agent(call, leads)
    body = created_payload()
    steps = body["sequences"][0]["steps"]
    assert len(steps) == 1 and steps[0]["delay"] == 0 and len(steps[0]["variants"]) == 2
    assert all("<p>" in v["body"] and "unsubscribe" in v["body"] for v in steps[0]["variants"])
    people = [json.loads(r.content) for r in INSTANTLY_INBOX if r.method == "POST" and r.url.path == "/api/v2/leads"]
    by_email = {p["email"]: p for p in people}
    assert by_email["info1@ridgeline-dental.example"]["first_name"] == "Meera"
    assert by_email["info1@ridgeline-dental.example"]["company_name"] == "Ridgeline Dental 1"
    assert by_email["info2@ridgeline-dental.example"]["first_name"] == "there", "no name is ever invented"
    assert not any(r.url.path.endswith("/activate") for r in INSTANTLY_INBOX), "created paused"
    row = (await dataset_rows(config["campaigns_dataset"]))[0]
    assert row["status"] == "created" and row["external_id"] == "camp-1"
    assert {r["outreach_status"] for r in await dataset_rows(config["leads_dataset"])} == {"campaign_created"}
    assert all(it.data["outreach_status"] == "campaign_created" for it in out)


async def test_activation_and_followups_are_opt_in(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=True, activate_campaign=True, campaign_steps=3, ab_variants=1)
    async with agent_call(tenant, "campaign_build", config=config, persist=True, step={"approved": True}) as call:
        await run_agent(call, leads)
    steps = created_payload()["sequences"][0]["steps"]
    assert [s["delay"] for s in steps] == [0, 3, 4] and len(steps[0]["variants"]) == 1
    assert all("unsubscribe" in s["variants"][0]["body"] for s in steps)
    assert any(r.url.path.endswith("/activate") for r in INSTANTLY_INBOX)
    assert (await dataset_rows(config["campaigns_dataset"]))[0]["status"] == "active"


async def test_test_runs_and_welcome_mode_do_nothing(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=True)
    async with agent_call(tenant, "campaign_build", config=config, persist=False) as call:
        await run_agent(call, leads)
    assert INSTANTLY_INBOX == [] and any("Test run" in n for n in call.notes)
    async with agent_call(tenant, "campaign_build", config={**config, "outreach_mode": "welcome"}, persist=True,
                          step={"approved": True}) as call:
        await run_agent(call, leads)
    assert INSTANTLY_INBOX == []


async def test_the_model_cannot_inject_numbers_links_claims_or_placeholders(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=False, offer="adversarial offer for clinics")
    async with agent_call(tenant, "campaign_build", config=config, persist=True) as call:
        await run_agent(call, leads)
    row = (await dataset_rows(config["campaigns_dataset"]))[0]
    text = json.dumps(row["variants"])
    assert all(json.loads(v)["source"] == "template" for v in row["variants"])
    for forbidden in ("9000", "50%", "evil.example"):
        assert forbidden not in text


def test_variant_validation_rules():
    from aentazo.leads.outreach import validate_variant_text

    facts = "Northwind Studio appointment reminders"
    assert validate_variant_text("Hello {{company_name}}", "We send appointment reminders to {{first_name}}.", facts) == []
    assert validate_variant_text("Hello", "Use {{phone}} and visit www.x-evil.com. 400 clients.", facts)

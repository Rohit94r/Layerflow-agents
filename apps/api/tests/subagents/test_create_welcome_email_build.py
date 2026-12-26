"""welcome_email_build: drafts are always saved, a send needs a connection AND the outreach approval, the model text is
validated (no invented numbers, links or claims; template fallback), the greeting never invents a name, an unsubscribe line is
always present, failures are flagged without stopping the batch."""

from __future__ import annotations

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.outreach_helpers import SENDER, FakeSMTP, as_settings, lead, outreach_connections, outreach_datasets
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent


async def cfg(authed, monkeypatch, tenant, leads, *, connect: bool, **extra):
    FakeSMTP.sent.clear()
    ds = await outreach_datasets(tenant, leads)
    conns = as_settings(await outreach_connections(tenant, monkeypatch)) if connect else {}
    return {**SENDER, **ds, **({"email_connection": conns["email_connection"]} if connect else {}), **extra}


async def test_drafts_are_saved_without_a_connection_and_nothing_pauses(authed, monkeypatch, tenant):
    leads = [lead(1), lead(2, first_name=None)]
    config = await cfg(authed, monkeypatch, tenant, leads, connect=False)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True) as call:
        out = await run_agent(call, leads)
    assert any("drafts" in n for n in call.notes) and not FakeSMTP.sent
    rows = {r["lead_id"]: r for r in await dataset_rows(config["messages_dataset"])}
    assert len(rows) == 2 and all(r["status"] == "draft" and r["kind"] == "welcome" and r["channel"] == "email" for r in rows.values())
    named, unnamed = rows[leads[0].data["lead_id"]], rows[leads[1].data["lead_id"]]
    assert named["body"].startswith("Hi Meera,") and unnamed["body"].startswith("Hello,"), "a name is used only when it is known"
    for r in rows.values():
        assert "unsubscribe" in r["body"] and "Asha Rao" in r["body"] and SENDER["cta"] in r["body"] and len(r["subject"]) <= 70
    assert check_output(call.manifest, out) == []


async def test_nothing_is_sent_before_approval_but_drafts_exist(authed, monkeypatch, tenant):
    leads = [lead(1), lead(2)]
    config = await cfg(authed, monkeypatch, tenant, leads, connect=True)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, leads)
    assert FakeSMTP.sent == []
    assert {r["status"] for r in await dataset_rows(config["messages_dataset"])} == {"draft"}


async def test_approved_send_goes_to_each_lead_once_and_updates_status(authed, monkeypatch, tenant):
    leads = [lead(1), lead(2)]
    config = await cfg(authed, monkeypatch, tenant, leads, connect=True)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True, step={"approved": True}) as call:
        out = await run_agent(call, leads)
    assert sorted(m["To"] for m in FakeSMTP.sent) == ["info1@ridgeline-dental.example", "info2@ridgeline-dental.example"]
    assert all(m["Reply-To"] == "asha@sender.example" and "unsubscribe" in m.get_content() for m in FakeSMTP.sent)
    assert {r["status"] for r in await dataset_rows(config["messages_dataset"])} == {"sent"}
    assert {r["outreach_status"] for r in await dataset_rows(config["leads_dataset"])} == {"sent"}
    assert all(it.data["welcome_email"]["status"] == "sent" for it in out)
    # a second run does not email the same leads again, and one row per lead remains
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True, step={"approved": True}) as again:
        await run_agent(again, [lead(1), lead(2)])
    assert len(FakeSMTP.sent) == 2 and len(await dataset_rows(config["messages_dataset"])) == 2


async def test_test_runs_never_send_and_never_pause(authed, monkeypatch, tenant):
    leads = [lead(1)]
    config = await cfg(authed, monkeypatch, tenant, leads, connect=True)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=False) as call:
        out = await run_agent(call, leads)
    assert FakeSMTP.sent == [] and any("Test run" in n for n in call.notes)
    assert out[0].data["welcome_email"]["status"] == "draft"


async def test_the_model_cannot_inject_numbers_links_or_claims(authed, monkeypatch, tenant):
    bad = lead(1, company="Adversarial Dental", company_short="Adversarial Dental")
    config = await cfg(authed, monkeypatch, tenant, [bad], connect=False)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True) as call:
        out = await run_agent(call, [bad])
    assert out[0].data["welcome_email"]["source"] == "template"
    body = (await dataset_rows(config["messages_dataset"]))[0]["body"]
    for forbidden in ("5000", "300", "evil.example", "guarantee", "best-rated"):
        assert forbidden not in body
    assert "unsubscribe" in body


async def test_good_model_text_is_used_and_grounded_answer_is_included(authed, monkeypatch, tenant):
    answer = "Appointment reminders are sent by text message the day before."
    item = lead(1, course="appointment reminders")
    item.data["rag_answer"] = {"answer": answer, "sources": ["mem1"]}
    config = await cfg(authed, monkeypatch, tenant, [item], connect=False)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True) as call:
        out = await run_agent(call, [item])
    assert out[0].data["welcome_email"]["source"] == "model"
    body = (await dataset_rows(config["messages_dataset"]))[0]["body"]
    assert answer in body and "Done-for-you appointment reminders for clinics" in body


async def test_a_failed_send_is_flagged_and_the_batch_continues(authed, monkeypatch, tenant):
    leads = [lead(1, email="bounce@ridgeline-dental.example"), lead(2)]
    config = await cfg(authed, monkeypatch, tenant, leads, connect=True)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True, step={"approved": True}) as call:
        out = await run_agent(call, leads)
    assert [m["To"] for m in FakeSMTP.sent] == ["info2@ridgeline-dental.example"]
    assert "welcome_email_failed" in out[0].flags
    rows = {r["lead_id"]: r for r in await dataset_rows(config["messages_dataset"])}
    assert rows[leads[0].data["lead_id"]]["status"] == "failed" and rows[leads[0].data["lead_id"]]["error"]
    assert rows[leads[1].data["lead_id"]]["status"] == "sent"


async def test_ineligible_leads_get_nothing(authed, monkeypatch, tenant):
    items = [lead(1, email_status="no_mx"), lead(2, email=None), lead(3, category="cold"), lead(4, outreach_status="sent")]
    config = await cfg(authed, monkeypatch, tenant, [], connect=True)
    async with agent_call(tenant, "welcome_email_build", config=config, persist=True, step={"approved": True}) as call:
        await run_agent(call, items)
    assert FakeSMTP.sent == [] and await dataset_rows(config["messages_dataset"]) == []

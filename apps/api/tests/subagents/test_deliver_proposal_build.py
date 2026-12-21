"""proposal_build: proposals for the chosen categories from fixed tokens, always saved as a draft, created in PandaDoc (never
sent from here) only with a connection + template and after the outreach approval, never twice, never with an invented company."""

from __future__ import annotations

import json

import pytest

from aentazo.harness.contracts import check_output
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.outreach_helpers import SENDER, as_settings, lead, outreach_connections, outreach_datasets
from tests.agents.seo_team_helpers import dataset_rows
from tests.fixtures.leadgen_apis import PANDADOC_INBOX
from tests.harness_helpers import agent_call, run_agent


async def cfg(tenant, monkeypatch, leads, *, connect: bool, **extra):
    ds = await outreach_datasets(tenant, leads)
    conns = as_settings(await outreach_connections(tenant, monkeypatch))
    pd = {"proposal_connection": conns["proposal_connection"], "proposal_template_id": "tpl-1"} if connect else {}
    return {**SENDER, **ds, **pd, **extra}


async def test_drafts_only_without_a_connection_and_only_for_chosen_categories(tenant, monkeypatch):
    leads = [lead(1), lead(2, category="warm"), lead(3, company=None, company_short=None)]
    config = await cfg(tenant, monkeypatch, leads, connect=False)
    async with agent_call(tenant, "proposal_build", config=config, persist=True) as call:
        out = await run_agent(call, leads)
    rows = await dataset_rows(config["proposals_dataset"])
    assert len(rows) == 1 and rows[0]["status"] == "draft" and rows[0]["company"] == "Ridgeline Dental 1 Pvt. Ltd."
    assert PANDADOC_INBOX == [] and out[0].data["proposal"]["status"] == "draft" and "proposal" not in out[1].data
    assert check_output(call.manifest, out) == []


async def test_nothing_is_created_before_approval(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=True)
    async with agent_call(tenant, "proposal_build", config=config, persist=True) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, leads)
    assert PANDADOC_INBOX == []
    assert (await dataset_rows(config["proposals_dataset"]))[0]["status"] == "draft"


async def test_approved_proposal_is_created_as_a_draft_document_with_tokens(tenant, monkeypatch):
    leads = [lead(1, first_name=None)]
    config = await cfg(tenant, monkeypatch, leads, connect=True)
    async with agent_call(tenant, "proposal_build", config=config, persist=True, step={"approved": True}) as call:
        out = await run_agent(call, leads)
    posts = [r for r in PANDADOC_INBOX if r.method == "POST" and r.url.path == "/public/v1/documents"]
    assert len(posts) == 1 and not any(r.url.path.endswith("/send") for r in PANDADOC_INBOX), "never sent from here"
    body = json.loads(posts[0].content)
    assert body["template_uuid"] == "tpl-1"
    text = json.dumps(body)
    assert "Ridgeline Dental 1 Pvt. Ltd." in text and "Asha Rao" in text and "Done-for-you appointment reminders" in text
    assert "Meera" not in text, "the first name is only used when the lead has one"
    row = (await dataset_rows(config["proposals_dataset"]))[0]
    assert row["status"] == "created" and row["external_id"] == "doc-1" and row["document_url"]
    assert out[0].data["proposal"]["status"] == "created"
    # a second run does not create it again
    PANDADOC_INBOX.clear()
    async with agent_call(tenant, "proposal_build", config=config, persist=True, step={"approved": True}) as again:
        await run_agent(again, [lead(1)])
    assert PANDADOC_INBOX == []


async def test_test_runs_never_create_and_welcome_mode_skips(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=True)
    async with agent_call(tenant, "proposal_build", config=config, persist=False) as call:
        await run_agent(call, leads)
    assert PANDADOC_INBOX == [] and any("Test run" in n for n in call.notes)
    async with agent_call(tenant, "proposal_build", config={**config, "outreach_mode": "welcome"}, persist=True,
                          step={"approved": True}) as call:
        await run_agent(call, leads)
    assert PANDADOC_INBOX == []


async def test_a_missing_template_keeps_drafts_only(tenant, monkeypatch):
    leads = [lead(1)]
    config = await cfg(tenant, monkeypatch, leads, connect=True)
    config.pop("proposal_template_id")
    async with agent_call(tenant, "proposal_build", config=config, persist=True) as call:
        await run_agent(call, leads)
    assert PANDADOC_INBOX == [] and any("template" in n for n in call.notes)

"""Outreach Composer (outreach_composer): who may be contacted (deterministic), welcome-only mode, drafts always saved, and the
whole outreach team end to end through the API: with every connection configured the run pauses before anything is sent, one
approval releases the outreach effects (emails, campaign, proposals), the Telegram summary asks for its own notify approval."""

from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from aentazo.core.db import session_factory
from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.leads.outreach import (assemble_email, eligibility, greeting, html_body, opt_out_line, template_email, validate_email_text,
                                    validate_text, Sender)
from aentazo.models import Dataset, DatasetRecord
from aentazo.platform.flow import FlowItem
from tests.agents.outreach_helpers import (API, SENDER, FakeSMTP, as_settings, lead, outreach_connections, outreach_datasets,
                                           telegram_sent)
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures.leadgen_apis import INSTANTLY_INBOX, PANDADOC_INBOX
from tests.harness_helpers import activate, agent_id

KEY = "outreach_composer"


# ---------------------------------------------------------------- the manifest and the deterministic library
def test_manifest_declares_every_setting_its_substeps_read_and_both_approvals():
    reg = get_registry()
    m = reg.get(KEY)
    assert m is not None and m.is_primary and m.approval["outreach"] is True and m.approval["notify"] is True and "approval" in m.client_overridable
    keys = {f["key"] for f in m.config}
    for needed in ("leads_dataset", "campaigns_dataset", "messages_dataset", "proposals_dataset", "outreach_mode", "outreach_categories",
                   "max_leads", "sender_name", "sender_email", "sender_company", "offer", "tone", "cta", "email_connection",
                   "instantly_connection", "ab_variants", "activate_campaign", "proposal_connection", "proposal_template_id",
                   "proposal_categories", "telegram_connections", "rag_max_chunks"):
        assert needed in keys, needed
    effects = {s.use: reg.get(s.use).effect for s in reg.composition_of(KEY) if s.use != "@self"}
    assert effects["welcome_email_build"] == effects["campaign_build"] == effects["proposal_build"] == "outreach"
    assert effects["telegram_notify"] == "notify"


def test_eligibility_rules():
    cats = ["hot", "warm"]
    assert eligibility(lead(1).data, cats) is None
    assert eligibility(lead(1, email=None).data, cats) == "no_email"
    assert eligibility(lead(1, email_status="no_mx").data, cats) == "email_unverified"
    assert eligibility(lead(1, email_status="invalid_syntax").data, cats) == "email_unverified"
    assert eligibility(lead(1, email_flags=["disposable"]).data, cats) == "disposable_email"
    assert eligibility(lead(1, outreach_status="sent").data, cats) == "already_contacted"
    assert eligibility(lead(1, status="won").data, cats) == "not_open"
    assert eligibility(lead(1, category="cold").data, cats) == "category"
    assert eligibility(lead(1, category="cold", consent_basis="inbound_enquiry").data, cats) is None, "they wrote to us"


def test_text_is_deterministic_grounded_and_always_has_an_opt_out_line():
    s = Sender.from_settings(lambda k, d=None: {**SENDER}.get(k, d))
    d = lead(1).data
    assert template_email(d, s) == template_email(d, s)
    text = assemble_email(d, template_email(d, s)[1], s)
    assert text.startswith("Hi Meera,") and text.rstrip().endswith(opt_out_line("Northwind Studio"))
    assert greeting({"first_name": ""}) == "Hello," and greeting({}) == "Hello,"
    facts = "Ridgeline Dental Pune Done-for-you reminders for clinics"
    assert validate_text("We help clinics with reminders.", facts) == []
    assert validate_text("We have 5000 clinics.", facts) and validate_text("See https://x.example/y", facts)
    assert validate_text("A guaranteed win", facts) and validate_text("Hi {{first_name}}", facts)
    assert validate_email_text("x" * 80, "We help clinics with reminders every day.", facts)
    assert validate_email_text("Hello", "Hi Meera, we help clinics with reminders.", facts), "no greeting from the model"
    assert html_body("One\n\nTwo & {{first_name}}") == "<p>One</p><p>Two &amp; {{first_name}}</p>"


# ---------------------------------------------------------------- the team, no connections: drafts only
async def test_selection_from_the_leads_dataset_and_drafts_without_connections(tenant):
    rows = [lead(1), lead(2, category="warm"), lead(3, category="cold"), lead(4, email_status="no_mx"), lead(5, outreach_status="sent"),
            lead(6, status="won")]
    ds = await outreach_datasets(tenant, rows)
    cfg = {**SENDER, **ds, "max_leads": 2}
    async with team_context(tenant, KEY, config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    chosen = [it for it in out if it.data.get("outreach_eligible")]
    assert [it.data["lead_id"] for it in chosen] == [lead(1).data["lead_id"], lead(2).data["lead_id"]]
    assert {it.data["outreach_skip"] for it in out if not it.data.get("outreach_eligible")} == {"email_unverified", "already_contacted",
                                                                                              "not_open", "category"}
    msgs = await dataset_rows(ds["messages_dataset"])
    assert len(msgs) == 2 and all(r["status"] == "draft" for r in msgs)
    assert len(await dataset_rows(ds["campaigns_dataset"])) == 1, "the campaign draft is saved"
    props = await dataset_rows(ds["proposals_dataset"])
    assert len(props) == 1 and props[0]["lead_id"] == lead(1).data["lead_id"], "proposals only for hot leads"
    assert check_output(get_registry().get(KEY), out) == []
    # workspace scoping: every row written by the team belongs to this workspace
    async with session_factory()() as db:
        for slug in ("lead-outreach-messages", "lead-outreach-campaigns", "lead-proposals"):
            dsr = (await db.execute(select(Dataset).where(Dataset.slug == slug))).scalar_one()
            assert dsr.tenant_id == tenant.id
            rec = (await db.execute(select(DatasetRecord).where(DatasetRecord.dataset_id == dsr.id))).scalars().all()
            assert rec and all(r.tenant_id == tenant.id for r in rec)


async def test_incoming_leads_win_over_the_dataset(tenant):
    ds = await outreach_datasets(tenant, [lead(1), lead(2)])
    async with team_context(tenant, KEY, config={**SENDER, **ds}, persist=True) as (rctx, config):
        await run_team(rctx, config, [lead(9)])
    assert [r["lead_id"] for r in await dataset_rows(ds["messages_dataset"])] == [lead(9).data["lead_id"]]


async def test_welcome_mode_only_writes_welcome_emails(tenant):
    ds = await outreach_datasets(tenant, [lead(1)])
    async with team_context(tenant, KEY, config={**SENDER, **ds, "outreach_mode": "welcome"}, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    assert [r["kind"] for r in await dataset_rows(ds["messages_dataset"])] == ["welcome"]
    assert await dataset_rows(ds["campaigns_dataset"]) == [] and await dataset_rows(ds["proposals_dataset"]) == []
    assert out[0].data["welcome_email"]["status"] == "draft"


async def test_test_runs_never_send_even_with_every_connection(tenant, monkeypatch):
    conns = as_settings(await outreach_connections(tenant, monkeypatch))
    ds = await outreach_datasets(tenant, [lead(1)])
    async with team_context(tenant, KEY, config={**SENDER, **ds, **conns, "proposal_template_id": "tpl-1"}, persist=False) as (rctx, config):
        await run_team(rctx, config, [lead(1)])
    assert FakeSMTP.sent == [] and INSTANTLY_INBOX == [] and PANDADOC_INBOX == [] and telegram_sent() == []


# ---------------------------------------------------------------- the whole team through the API with approvals
async def test_outreach_end_to_end_one_approval_per_effect(authed, worker, monkeypatch, tenant):
    report = await activate(authed, "leads")
    composer = agent_id(report, KEY)
    conns = as_settings(await outreach_connections(tenant, monkeypatch))
    agent = (await authed.get(f"{API}/agents/{composer}")).json()
    assert agent["config"]["approve_outreach"] is True and agent["config"]["approve_notify"] is True
    r = await authed.patch(f"{API}/agents/{composer}", json={"config": {**agent["config"], **SENDER, **conns, "proposal_template_id": "tpl-1",
                                                                       "ab_variants": 2}})
    assert r.status_code == 200, r.text
    items = [{"title": it.title, "data": it.data} for it in (lead(1), lead(2, category="warm"))]
    run = (await authed.post(f"{API}/agents/{composer}/run", json={"input": {"items": items}})).json()
    await worker.drain()

    paused = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert paused["status"] == "awaiting_approval", paused
    subs = {s["key"]: s["status"] for s in paused["steps"][0]["substeps"]}
    assert subs["outreach_composer"] == "succeeded" and subs["welcome_email_build"] == "awaiting_approval"
    assert FakeSMTP.sent == [] and INSTANTLY_INBOX == [] and PANDADOC_INBOX == [] and telegram_sent() == [], "nothing leaves before approval"
    assert len(await _messages(authed, "draft")) == 2, "the drafts are already saved for review"

    assert (await authed.post(f"{API}/runs/{run['id']}/approve", json={"note": "ok"})).status_code == 200
    await worker.drain()
    second = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert second["status"] == "awaiting_approval", "the Telegram summary is a different effect and asks again"
    subs = {s["key"]: s["status"] for s in second["steps"][0]["substeps"]}
    assert subs["welcome_email_build"] == "succeeded" and subs["proposal_build"] == "succeeded" and subs["campaign_build"] == "succeeded"
    assert subs["telegram_notify"] == "awaiting_approval"
    assert sorted(m["To"] for m in FakeSMTP.sent) == ["info1@ridgeline-dental.example", "info2@ridgeline-dental.example"]
    posts = [r for r in INSTANTLY_INBOX if r.method == "POST" and r.url.path == "/api/v2/campaigns"]
    assert len(posts) == 1 and len(json.loads(posts[0].content)["sequences"][0]["steps"][0]["variants"]) == 2
    assert len([r for r in INSTANTLY_INBOX if r.url.path == "/api/v2/leads"]) == 2
    docs = [r for r in PANDADOC_INBOX if r.method == "POST" and r.url.path == "/public/v1/documents"]
    assert len(docs) == 1, "one proposal, for the hot lead only"
    assert telegram_sent() == []

    assert (await authed.post(f"{API}/runs/{run['id']}/approve", json={"note": "ok"})).status_code == 200
    await worker.drain()
    done = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert done["status"] == "succeeded", done
    sent = telegram_sent()
    assert len(sent) == 1 and "Outreach run: 2 lead(s) reviewed" in json.loads(sent[0].content)["text"]
    assert len(FakeSMTP.sent) == 2, "nothing was sent twice"
    assert len(await _messages(authed, "sent")) == 3, "2 emails + the Telegram notification"


async def _messages(authed, status: str) -> list[dict]:
    from aentazo.models import Dataset as D

    async with session_factory()() as db:
        dsr = (await db.execute(select(D).where(D.slug == "lead-outreach-messages"))).scalar_one()
    rows = await dataset_rows(str(dsr.id))
    return [r for r in rows if r.get("status") == status]

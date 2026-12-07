"""Rooms end to end: installing the SEO Room and Lead Room, the keyword backlog, content scheduling, and the full
lead -> qualify -> draft -> human approval -> send -> follow-up -> unsubscribe loop."""

from __future__ import annotations

import smtplib
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.db import session_factory, utcnow
from app.models import ContentItem, OutreachMessage
from app.platform.net import set_fetcher_factory
from tests.conftest import WEBHOOK_INBOX, make_fetcher

API = "/api/v1"


@pytest.fixture(autouse=True)
def _net():
    set_fetcher_factory(make_fetcher)
    WEBHOOK_INBOX.clear()
    yield
    set_fetcher_factory(None)


@pytest.fixture
def smtp(monkeypatch):
    class FakeSMTP:
        sent: list = []

        def __init__(self, host, port, timeout=None, **kw):
            assert host == "smtp.example.com"

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            FakeSMTP.sent.append(msg)

        def quit(self):
            pass

    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


async def _agents(c) -> dict:
    return {a["name"]: a for a in (await c.get(f"{API}/agents")).json()["items"]}


async def _pipe(c, name: str) -> dict:
    return next(p for p in (await c.get(f"{API}/pipelines")).json()["items"] if p["name"] == name)


async def _set(c, agent: dict, **changes) -> None:
    r = await c.patch(f"{API}/agents/{agent['id']}", json={"config": {**agent["config"], **changes}})
    assert r.status_code == 200, r.text


async def _run(c, worker, pipeline_name: str) -> dict:
    p = await _pipe(c, pipeline_name)
    run = (await c.post(f"{API}/pipelines/{p['id']}/run")).json()
    await worker.drain()
    return (await c.get(f"{API}/runs/{run['id']}")).json()


# ---------------------------------------------------------------- install
async def test_rooms_install_idempotently(authed):
    rooms = {r["key"]: r for r in (await authed.get(f"{API}/rooms")).json()["items"]}
    assert set(rooms) == {"seo", "leads"} and rooms["seo"]["installed"] is None
    assert rooms["seo"]["setup"] and any(i["key"] == "seed_keywords" for i in rooms["seo"]["inputs"])

    r = (await authed.post(f"{API}/rooms/seo/install", json={"inputs": {"seed_keywords": ["northwind logistics"], "articles_per_day": 2}})).json()
    assert r["created"] == {"datasets": 1, "agents": 15, "pipelines": 5} and r["skipped"] == []
    assert r["room"]["installed"]["version"] == "1.2.0" and r["room"]["installed"]["upgrade_available"] is False
    again = (await authed.post(f"{API}/rooms/seo/install")).json()
    assert again["created"] == {"datasets": 0, "agents": 0, "pipelines": 0} and "SEO Writer" in again["skipped"]

    agents = await _agents(authed)
    ds = next(d for d in (await authed.get(f"{API}/datasets")).json()["items"] if d["slug"] == "keywords")
    assert agents["Keyword Researcher"]["config"]["seed_keywords"] == ["northwind logistics"]
    assert agents["Keyword Picker"]["config"]["dataset"] == ds["id"] and agents["Keyword Picker"]["config"]["count"] == 2
    assert agents["SEO Optimizer"]["config"]["site_url"] == "https://acme-site.example"
    assert agents["SEO Optimizer"]["config"]["brand_name"] == "Acme Agency"
    assert agents["Website Publisher"]["config"]["timing"] == "next_slot" and agents["SEO Writer"]["config"]["seo_keyword"] is True
    assert agents["SEO Writer"]["package_key"] == "seo"
    daily = await _pipe(authed, "SEO · Daily articles")
    assert daily["require_approval"] is True and daily["trigger"]["every_minutes"] == 1440 and daily["enabled"] is True
    assert [s["kind"] for s in daily["steps"]] == ["dataset_picker", "serp_analyst", "researcher", "persona_rewriter", "internal_linker", "seo_optimizer", "image_finder",
                                                   "quality_gate", "auto_publisher"]

    r = (await authed.post(f"{API}/rooms/leads/install", json={"inputs": {"offer": "Booking websites for clinics"}})).json()
    assert r["created"] == {"datasets": 1, "agents": 7, "pipelines": 2}
    agents = await _agents(authed)
    assert agents["Outreach Writer"]["config"]["offer"] == "Booking websites for clinics"
    assert agents["Outreach Writer"]["config"]["sender_company"] == "Acme Agency"  # input default "{{workspace}}"
    assert "Booking websites for clinics" in agents["Lead Qualifier"]["config"]["prompt"] and "{{title}}" in agents["Lead Qualifier"]["config"]["prompt"]
    assert (await _pipe(authed, "Leads · Find & email"))["enabled"] is False  # schedules wait for the setup checklist
    assert (await authed.post(f"{API}/rooms/nope/install")).status_code == 404
    acts = (await authed.get(f"{API}/audit?action=room.")).json()["items"]
    assert len(acts) == 3


# ---------------------------------------------------------------- SEO: keyword backlog
async def test_seo_keyword_backlog_research_and_picker(authed, worker):
    await authed.post(f"{API}/rooms/seo/install", json={"inputs": {"seed_keywords": ["northwind"]}})
    agents = await _agents(authed)
    await _set(authed, agents["Keyword Researcher"], expand_alphabet=False, question_prefixes=False)
    run = await _run(authed, worker, "SEO · Keyword research")
    assert run["status"] == "succeeded", run
    ds = next(d for d in (await authed.get(f"{API}/datasets")).json()["items"] if d["slug"] == "keywords")
    recs = {r["key"]: r["data"] for r in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}
    assert {"northwind", "northwind warehouses", "northwind logistics automation"} <= set(recs)

    pick = (await authed.post(f"{API}/agents/{agents['Keyword Picker']['id']}/run", json={})).json()
    await worker.drain()
    pick = (await authed.get(f"{API}/runs/{pick['id']}")).json()
    assert pick["status"] == "succeeded" and pick["items_out"] == 1
    recs = {r["key"]: r["data"] for r in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}
    used = [k for k, v in recs.items() if v.get("status") == "used"]
    assert len(used) == 1

    await _run(authed, worker, "SEO · Keyword research")  # research again: used keywords stay used
    recs = {r["key"]: r["data"] for r in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}
    assert recs[used[0]]["status"] == "used"


# ---------------------------------------------------------------- SEO: review -> schedule -> publish
async def test_content_schedule_unschedule_and_publish_tick(authed, worker, tenant):
    from app.platform.publishing import tick_scheduled_content

    hook = (await authed.post(f"{API}/connections", json={"name": "Site", "kind": "webhook",
                                                          "config": {"url": "https://client.example.com/hook", "secret": "s"}})).json()
    r = await authed.patch(f"{API}/workspaces/main", json={"publishing_slots": ["16:00", "10:00"]})
    assert r.status_code == 200 and r.json()["publishing_slots"] == ["10:00", "16:00"], r.text
    assert (await authed.patch(f"{API}/workspaces/main", json={"publishing_slots": ["25:00"]})).status_code == 422
    async with session_factory()() as db:
        rows = [ContentItem(tenant_id=tenant.id, title=f"Post {i}", slug=f"post-{i}", summary="s", status=st, variants=[
            {"format": "article", "title": f"Post {i}", "body": "Body text " * 50}], publications=[], tags=[], images=[])
            for i, st in enumerate(("approved", "approved", "draft"))]
        db.add_all(rows)
        await db.commit()
        ids = [str(r.id) for r in rows]

    a = (await authed.post(f"{API}/content/{ids[0]}/schedule")).json()
    b = (await authed.post(f"{API}/content/{ids[1]}/schedule")).json()
    assert a["status"] == "scheduled" and b["status"] == "scheduled" and a["scheduled_at"] != b["scheduled_at"]  # one post per slot
    third = (await authed.post(f"{API}/content/{ids[2]}/schedule")).json()  # a reviewer scheduling a draft approves it
    assert third["status"] == "scheduled" and third["scheduled_at"] not in (a["scheduled_at"], b["scheduled_at"])
    await authed.post(f"{API}/content/{ids[2]}/reject", json={"reason": "off-topic"})
    assert (await authed.post(f"{API}/content/{ids[2]}/schedule")).status_code == 409
    assert (await authed.post(f"{API}/content/{ids[1]}/unschedule")).json()["status"] == "approved"

    async with session_factory()() as db:
        await db.execute(update(ContentItem).where(ContentItem.slug == "post-0").values(scheduled_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
        assert await tick_scheduled_content(db) == 1
        await db.commit()
    await worker.drain()
    c = (await authed.get(f"{API}/content/{ids[0]}")).json()
    assert c["status"] == "published" and len(WEBHOOK_INBOX) == 1, c
    assert hook["id"]


# ---------------------------------------------------------------- Lead Room end to end
async def test_lead_room_find_draft_approve_send_followup_unsubscribe(authed, worker, smtp):
    search = (await authed.post(f"{API}/connections", json={"name": "Serper", "kind": "search_api",
                                                            "config": {"provider": "serper", "api_key": "serper-key", "country": "in"}})).json()
    mail = (await authed.post(f"{API}/connections", json={"name": "Mailbox", "kind": "email_smtp", "config": {
        "host": "smtp.example.com", "port": "587", "username": "me", "password": "app-pass", "from_email": "rohan@acme-site.example",
        "from_name": "Rohan from Acme"}})).json()
    assert (await authed.post(f"{API}/connections/{search['id']}/test")).json()["ok"] is True
    await authed.post(f"{API}/rooms/leads/install", json={"inputs": {
        "icp": "Dental clinics in Pune", "offer": "We build booking websites for clinics.", "queries": ["dental clinic pune"],
        "sender_name": "Rohan"}})
    agents = await _agents(authed)
    await _set(authed, agents["Lead Finder"], search_connection=[search["id"]])
    await _set(authed, agents["Outreach Writer"], connection=[mail["id"]])
    await _set(authed, agents["Follow-up Writer"], connection=[mail["id"]])
    await authed.patch(f"{API}/outreach/settings", json={"postal_address": "Acme Agency, FC Road, Pune 411004", "send_window": [0, 24]})

    run = await _run(authed, worker, "Leads · Find & email")
    assert run["status"] == "succeeded", run["steps"]
    # justdial (directory) dropped, the two BrightSmile URLs merged, NoMail skipped (no public email)
    ds = next(d for d in (await authed.get(f"{API}/datasets")).json()["items"] if d["slug"] == "leads")
    recs = {r["key"]: r["data"] for r in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}
    assert set(recs) == {"hello@brightsmile-dental.example"}
    lead = recs["hello@brightsmile-dental.example"]
    assert lead["score"] == 7 and lead["phone"] == "+919822012345" and lead["company"] == "BrightSmile Dental"

    msgs = (await authed.get(f"{API}/outreach/messages")).json()["items"]
    assert len(msgs) == 1 and msgs[0]["status"] == "pending_review" and not smtp.sent  # nothing is sent without review
    first = msgs[0]
    assert "BrightSmile" in first["body"] and "Rohan" in first["body"]
    assert any(n["link"] == "/outreach" for n in (await authed.get(f"{API}/notifications")).json()["items"])

    await _run(authed, worker, "Leads · Find & email")  # the same lead is not drafted twice for this campaign step
    assert len((await authed.get(f"{API}/outreach/messages")).json()["items"]) == 1

    edited = (await authed.patch(f"{API}/outreach/messages/{first['id']}", json={"subject": "Online bookings for BrightSmile"})).json()
    assert edited["subject"] == "Online bookings for BrightSmile"
    assert (await authed.post(f"{API}/outreach/messages/{first['id']}/approve")).json()["status"] == "scheduled"
    await worker.drain()
    assert len(smtp.sent) == 1
    sent = smtp.sent[0]
    assert sent["To"] == "hello@brightsmile-dental.example" and sent["Subject"] == "Online bookings for BrightSmile"
    assert "Rohan from Acme" in sent["From"] and sent["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    text = sent.get_content()
    assert "FC Road, Pune" in text and "/unsubscribe?t=" in text
    first = (await authed.get(f"{API}/outreach/messages/{first['id']}")).json()
    assert first["status"] == "sent"

    # Four days later with no reply: the follow-up is drafted in the same thread and waits for approval.
    async with session_factory()() as db:
        await db.execute(update(OutreachMessage).values(sent_at=utcnow() - timedelta(days=5)))
        await db.commit()
    run = await _run(authed, worker, "Leads · Follow-ups")
    assert run["status"] == "succeeded", run["steps"]
    follow = next(m for m in (await authed.get(f"{API}/outreach/messages")).json()["items"] if m["step"] == 2)
    assert follow["status"] == "pending_review" and follow["subject"].startswith("Re: ")
    await authed.post(f"{API}/outreach/messages/{follow['id']}/approve")
    async with session_factory()() as db:  # skip the pacing gap
        await db.execute(update(OutreachMessage).where(OutreachMessage.step == 2).values(scheduled_at=utcnow()))
        from app.models import Job

        await db.execute(update(Job).where(Job.type == "email_send", Job.status == "queued").values(available_at=utcnow()))
        await db.commit()
    await worker.drain()
    assert len(smtp.sent) == 2 and smtp.sent[1]["In-Reply-To"] == smtp.sent[0]["Message-ID"]

    # The lead unsubscribes: the address is suppressed and no further email is drafted or sent.
    link = text.split("/unsubscribe?t=", 1)[1].split()[0]
    page = await authed.get(f"/api/public/v1/unsubscribe?t={link}")
    assert page.status_code == 200
    sup = (await authed.get(f"{API}/outreach/suppressions")).json()["items"]
    assert [s["email"] for s in sup] == ["hello@brightsmile-dental.example"] and sup[0]["reason"] == "unsubscribed"
    async with session_factory()() as db:
        await db.execute(update(OutreachMessage).values(sent_at=utcnow() - timedelta(days=10)))
        await db.commit()
    await _set(authed, (await _agents(authed))["Follow-up Picker"], from_step=2)
    await _run(authed, worker, "Leads · Follow-ups")
    async with session_factory()() as db:
        assert len((await db.execute(select(OutreachMessage))).scalars().all()) == 2


async def test_outreach_reply_stops_followups_and_cap(authed, worker, smtp, tenant):
    from app.platform.outreach import schedule_send

    mail = (await authed.post(f"{API}/connections", json={"name": "Mailbox", "kind": "email_smtp", "config": {
        "host": "smtp.example.com", "port": "587", "username": "me", "password": "app-pass", "from_email": "me@acme-site.example"}})).json()
    await authed.patch(f"{API}/outreach/settings", json={"send_window": [0, 24], "daily_cap": 1})
    async with session_factory()() as db:
        import uuid

        rows = [OutreachMessage(tenant_id=tenant.id, connection_id=uuid.UUID(mail["id"]), campaign="leads", step=1, lead_email=f"{n}@lead.example",
                                subject="Hello there", body="A short and honest note.", status="approved", lead={}) for n in ("a", "b")]
        db.add_all(rows)
        await db.flush()
        from app.models import Tenant

        t = await db.get(Tenant, tenant.id)
        for r in rows:
            await schedule_send(db, t, r)
            r.scheduled_at = utcnow()
        from app.models import Job

        await db.execute(update(Job).where(Job.type == "email_send").values(available_at=utcnow()))
        await db.commit()
    await worker.drain()
    statuses = sorted(m["status"] for m in (await authed.get(f"{API}/outreach/messages")).json()["items"])
    assert len(smtp.sent) == 1 and statuses == ["scheduled", "sent"]  # the daily cap of 1 deferred the second to tomorrow

    sent = next(m for m in (await authed.get(f"{API}/outreach/messages")).json()["items"] if m["status"] == "sent")
    assert (await authed.post(f"{API}/outreach/messages/{sent['id']}/replied")).json()["status"] == "replied"
    async with session_factory()() as db:
        await db.execute(update(OutreachMessage).values(sent_at=utcnow() - timedelta(days=9)))
        await db.commit()
    picker = (await authed.post(f"{API}/agents", json={"name": "Picker", "kind": "followup_picker", "config": {"campaign": "leads"}})).json()
    run = (await authed.post(f"{API}/agents/{picker['id']}/run", json={})).json()
    await worker.drain()
    assert (await authed.get(f"{API}/runs/{run['id']}")).json()["items_out"] == 0  # replied leads get no follow-up

    r = await authed.post(f"{API}/outreach/suppressions", json={"email": "@lead.example", "note": "whole domain"})
    assert r.status_code == 200
    pending = [m for m in (await authed.get(f"{API}/outreach/messages")).json()["items"] if m["lead_email"] == "b@lead.example"][0]
    assert pending["status"] == "skipped"  # suppression cancels unsent mail


async def test_seo_daily_article_waits_for_approval_then_takes_next_slot(authed, worker, tenant):
    """Keyword -> research -> article -> SEO -> images -> quality -> paused for review; approving schedules it."""
    await authed.post(f"{API}/connections", json={"name": "Site", "kind": "webhook", "config": {"url": "https://client.example.com/hook", "secret": "s"}})
    await authed.post(f"{API}/rooms/seo/install", json={"inputs": {"seed_keywords": ["northwind"]}})
    agents = await _agents(authed)
    ds = next(d for d in (await authed.get(f"{API}/datasets")).json()["items"] if d["slug"] == "keywords")
    empty = await _run(authed, worker, "SEO · Daily articles")  # empty backlog: a quiet no-op, not a daily failure
    assert empty["status"] == "succeeded" and not (await authed.get(f"{API}/content")).json()["items"]
    r = await authed.post(f"{API}/datasets/{ds['id']}/records", json={"data": {"keyword": "northwind warehouses"}})
    assert r.status_code == 200, r.text
    await _set(authed, agents["Topic Researcher"], search="none", sources=[{"url": "https://news.example.com/northwind-warehouses"},
                                                                         {"url": "https://wire.example.org/northwind-analysis"}])
    await _set(authed, agents["Quality Gate"], min_words=50)

    run = await _run(authed, worker, "SEO · Daily articles")
    assert run["status"] == "awaiting_approval", [(s["agent_name"], s["status"], s.get("error"), s.get("items_out")) for s in run["steps"]][-2:]
    content = (await authed.get(f"{API}/content")).json()["items"]
    assert len(content) == 1 and content[0]["status"] == "draft" and not WEBHOOK_INBOX  # never posted without review
    draft = (await authed.get(f"{API}/content/{content[0]['id']}")).json()
    assert draft["seo"]["meta_description"] and draft["slug"] and draft["images"], (draft["seo"], draft["images"])

    await authed.post(f"{API}/content/{draft['id']}/approve")
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{run['id']}")).json()
    after = (await authed.get(f"{API}/content/{draft['id']}")).json()
    assert run["status"] == "succeeded", [(s["agent_name"], s["status"], s.get("error")) for s in run["steps"]][-2:]
    assert after["status"] == "scheduled" and after["scheduled_at"] and after["publish_to"] and not WEBHOOK_INBOX


async def test_serp_analyst_builds_a_brief_from_real_competitor_pages(authed, worker):
    search = (await authed.post(f"{API}/connections", json={"name": "Serper", "kind": "search_api",
                                                            "config": {"provider": "serper", "api_key": "serper-key"}})).json()
    a = (await authed.post(f"{API}/agents", json={"name": "SERP", "kind": "serp_analyst", "config": {"search_connection": [search["id"]]}})).json()
    r = (await authed.post(f"{API}/agents/{a['id']}/run", json={"input": {"items": [{"title": "dental implants pune", "data": {"keyword": "dental implants cost"}}]}})).json()
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{r['id']}")).json()
    assert run["status"] == "succeeded", [(s["status"], s.get("error")) for s in run["steps"]]
    item = (await authed.get(f"{API}/runs/{r['id']}")).json()["steps"][0]
    assert item["status"] == "succeeded"
    from app.platform.agents.serp_analyst import headings_of, shared_headings, target_words

    assert target_words([]) == 1200 and target_words([300, 400]) == 700 and target_words([5000]) == 2200
    pages = [{"h2": ["What are dental implants?", "Cost"]}, {"h2": ["what are dental implants", "Aftercare"]}, {"h2": ["Other"]}]
    assert shared_headings(pages) == ["What are dental implants?"]
    assert headings_of("<h2>One heading</h2><nav><h2>Menu</h2></nav>")["h2"] == ["One heading"]


async def test_serp_analyst_requires_search_connection(authed):
    r = await authed.post(f"{API}/agents", json={"name": "SERP", "kind": "serp_analyst", "config": {}})
    assert r.status_code == 422 and "search_connection" in r.text  # refused when configured, not at 3 a.m. in a schedule


def test_internal_linker_only_wraps_existing_words_and_skips_unsafe_places():
    from app.platform.agents.internal_linker import anchors_for, link_phrase

    body = ("Intro about dental implants that must stay unlinked.\n\n"
            "## Dental implants heading\n\n"
            "Already [dental implants](https://x.example/a) linked, and `dental implants` in code.\n\n"
            "People often ask about dental implants cost in Pune before deciding.")
    out = link_phrase(body, "dental implants cost", "https://acme.example/cost")
    assert out and "[dental implants cost](https://acme.example/cost) in Pune" in out
    assert out.replace("[dental implants cost](https://acme.example/cost)", "dental implants cost") == body  # words unchanged
    other = link_phrase(body, "dental implants", "https://acme.example/i")
    assert other and other.startswith("Intro about dental implants that must stay unlinked.\n\n## Dental implants heading")  # intro + heading untouched
    assert "`dental implants` in code" in other and "[dental implants](https://x.example/a) linked" in other  # code + existing link untouched
    assert "dental [implants cost]" not in other and "[dental implants](https://acme.example/i) cost in Pune" in other
    assert link_phrase("Intro only.\n\nNo match here.", "dental implants", "u") is None
    anchors = anchors_for("How much do dental implants cost in Pune?", ["root canal"])
    assert anchors[0] == "much dental implants cost" or len(anchors[0].split()) >= 3
    assert "root canal" in anchors and all(len(a) >= 6 for a in anchors)


async def test_internal_linker_links_to_key_pages_and_published_articles(authed, worker, tenant):
    from app.models import ContentItem

    async with session_factory()() as db:
        db.add(ContentItem(tenant_id=tenant.id, title="Root canal treatment explained", slug="root-canal", summary="s", status="published", tags=["root canal"],
                           variants=[{"format": "article", "title": "t", "body": "b"}], images=[], published_at=utcnow(),
                           publications=[{"status": "published", "url": "https://acme-site.example/blog/root-canal", "kind": "webhook"}]))
        await db.commit()
    agent = (await authed.post(f"{API}/agents", json={"name": "Linker", "kind": "internal_linker", "config": {
        "key_pages": [{"url": "https://acme-site.example/implants", "anchors": ["dental implants"]}]}})).json()
    text = ("Intro paragraph.\n\nSome patients need a root canal before anything else. Many choose dental implants later.\n\nThe end.")
    r = (await authed.post(f"{API}/agents/{agent['id']}/test", json={"input": {"items": [{"title": "Guide", "data": {}, "text": text,
                                                                                            "formats": {"blog_post": text}}]}})).json()
    assert r["ok"], r
    body = r["items"][0]["formats"]["blog_post"] if "formats" in r["items"][0] else ""
    assert "[dental implants](https://acme-site.example/implants)" in body and "[root canal](https://acme-site.example/blog/root-canal)" in body
    bad = await authed.post(f"{API}/agents", json={"name": "Bad", "kind": "internal_linker", "config": {"key_pages": [{"url": "not-a-url"}]}})
    assert bad.status_code == 422


# ---------------------------------------------------------------- Search Console + Rank Tracker
def _service_account() -> str:
    import json as _json

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return _json.dumps({"type": "service_account", "client_email": "seo@proj.iam.gserviceaccount.com", "private_key": pem,
                        "token_uri": "https://oauth2.googleapis.com/token"})


def test_service_account_jwt_is_a_valid_rs256_signature():
    import base64
    import json as _json

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    from app.platform.search_console import sign_jwt

    info = _json.loads(_service_account())
    token = sign_jwt(info, now=1_800_000_000)
    head, claims, sig = token.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
    assert _json.loads(base64.urlsafe_b64decode(pad(head))) == {"alg": "RS256", "typ": "JWT"}
    c = _json.loads(base64.urlsafe_b64decode(pad(claims)))
    assert c["iss"] == info["client_email"] and c["aud"] == info["token_uri"] and c["exp"] - c["iat"] == 3000
    assert c["scope"] == "https://www.googleapis.com/auth/webmasters.readonly"  # read-only, never write access
    pub = serialization.load_pem_private_key(info["private_key"].encode(), password=None).public_key()
    pub.verify(base64.urlsafe_b64decode(pad(sig)), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())  # raises if invalid


def test_rank_analysis_classifies_winners_losers_opportunities_and_decay():
    from datetime import date, timedelta

    from app.platform.agents.rank_tracker import aggregate, analyse, decaying_pages, totals
    from tests.web_fixtures import _gsc_rows

    now = _gsc_rows((date.today() - timedelta(days=30)).isoformat())
    before = _gsc_rows((date.today() - timedelta(days=58)).isoformat())
    res = analyse(aggregate(now, 0), aggregate(before, 0), min_impressions=20, brand=["brightsmile"])
    assert [w["query"] for w in res["winners"]] == ["root canal pune"]
    assert [x["query"] for x in res["losers"]] == ["teeth whitening"]
    assert [s["query"] for s in res["striking_distance"]] == ["dental implants cost", "teeth whitening"]  # by impressions
    assert [c["query"] for c in res["low_ctr"]] == ["root canal pune"]  # top-5 position but only a 1.5% CTR on 400 impressions: rewrite the title
    assert not any("brightsmile" in q["query"] for k in res.values() for q in k)  # brand ignored
    assert not any(q["query"] == "tiny query" for k in res.values() for q in k)  # below min impressions
    pages = decaying_pages(aggregate(now, 1), aggregate(before, 1))
    assert [p["page"] for p in pages] == ["https://acme-site.example/whitening"] and pages[0]["change_pct"] == -92.5
    t = totals(aggregate(now, 0))
    assert t["clicks"] == 319 and abs(t["position"] - ((12.4 * 800 + 3.1 * 400 + 15 * 300 + 1 * 900 + 9 * 5) / 2405)) < 1e-9


async def test_search_console_connection_rank_tracker_feeds_the_keyword_backlog(authed, worker):
    from tests.web_fixtures import GSC_REQUESTS

    GSC_REQUESTS.clear()
    conn = await authed.post(f"{API}/connections", json={"name": "GSC", "kind": "search_console", "config": {
        "site": "sc-domain:acme-site.example", "service_account_json": _service_account()}})
    assert conn.status_code == 200, conn.text
    conn = conn.json()
    assert "PRIVATE KEY" not in str(conn) and "seo@proj" not in str(conn)  # the key material is never returned
    t = (await authed.post(f"{API}/connections/{conn['id']}/test")).json()
    assert t["ok"] is True and "sc-domain:acme-site.example" in t["detail"], t
    wrong = (await authed.post(f"{API}/connections", json={"name": "Wrong", "kind": "search_console", "config": {
        "site": "sc-domain:someone-else.example", "service_account_json": _service_account()}})).json()
    bad = (await authed.post(f"{API}/connections/{wrong['id']}/test")).json()
    assert bad["ok"] is False and "seo@proj.iam.gserviceaccount.com" in bad["detail"]  # tells the client exactly which e-mail to add

    await authed.post(f"{API}/rooms/seo/install", json={"inputs": {}})
    agents = await _agents(authed)
    await _set(authed, agents["Rank Tracker"], connection=[conn["id"]], brand_terms=["brightsmile"])
    assert (await _pipe(authed, "SEO · Search performance"))["enabled"] is False  # waits for Search Console

    r = (await authed.post(f"{API}/agents/{agents['Rank Tracker']['id']}/test", json={"input": {"items": []}})).json()
    assert r["ok"], r
    data = r["items"][0]["data"]
    assert [w["query"] for w in data["winners"]] == ["root canal pune"] and [x["query"] for x in data["losers"]] == ["teeth whitening"]
    assert data["decaying_pages"][0]["page"].endswith("/whitening") and data["keywords_added"] == 0  # test runs write nothing
    assert "## Bad: losing ground" in r["items"][0]["text"] and "## Good: moving up" in r["items"][0]["text"]

    ds = next(d for d in (await authed.get(f"{API}/datasets")).json()["items"] if d["slug"] == "keywords")
    assert (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"] == []
    run = await _run(authed, worker, "SEO · Search performance")
    assert run["status"] == "succeeded", [(s["agent_name"], s["status"], s.get("error")) for s in run["steps"]]
    recs = {x["key"]: x["data"] for x in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}
    assert set(recs) == {"dental implants cost", "teeth whitening"} and all(v["status"] == "new" and v["source"] == "gsc" for v in recs.values())
    assert GSC_REQUESTS and GSC_REQUESTS[0]["body"]["dimensions"] == ["query", "page"]  # real query shape sent to Google

    pick = (await authed.post(f"{API}/agents/{agents['Keyword Picker']['id']}/run", json={})).json()  # the daily article picks a GSC keyword
    await worker.drain()
    assert (await authed.get(f"{API}/runs/{pick['id']}")).json()["items_out"] == 1
    used = [k for k, v in {x["key"]: x["data"] for x in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}.items() if v.get("status") == "used"]
    await _run(authed, worker, "SEO · Search performance")  # the next report must not put a used keyword back to new
    recs = {x["key"]: x["data"] for x in (await authed.get(f"{API}/datasets/{ds['id']}/records")).json()["items"]}
    assert len(used) == 1 and recs[used[0]]["status"] == "used" and len(recs) == 2


async def test_search_console_rejects_a_service_account_with_a_foreign_token_endpoint(authed):
    import json as _json

    info = _json.loads(_service_account())
    info["token_uri"] = "https://evil.example/steal"  # would send the signed assertion to a stranger
    conn = (await authed.post(f"{API}/connections", json={"name": "GSC", "kind": "search_console", "config": {
        "site": "sc-domain:acme-site.example", "service_account_json": _json.dumps(info)}})).json()
    out = (await authed.post(f"{API}/connections/{conn['id']}/test")).json()
    assert out["ok"] is False and "oauth2.googleapis.com" in out["detail"]

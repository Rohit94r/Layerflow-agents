"""Lead Generation tools and connection kinds: email.verify, places.search, email.send, campaign.create,
proposal.create, brain.search. Offline: mocked provider APIs (tests/fixtures/leadgen_apis.py), fake DNS (emailcheck.TEST_MX)."""

from __future__ import annotations

import json
import uuid

import pytest

from aentazo.brain import memory
from aentazo.core.agent import AgentContext, TenantSnapshot
from aentazo.core.db import session_factory
from aentazo.models import Connection, Tenant
from aentazo.platform import connections as conns
from aentazo.platform.connections import CONNECTION_KINDS, DeliveryError, write_config
from aentazo.platform.runtime import RunContext, StepAgent
from aentazo.platform.tools import TOOLS, ToolNotAllowed, invoke
from aentazo.providers.registry import get_provider
from aentazo.services import emailcheck, leadgen_clients
from tests.conftest import make_fetcher
from tests.fixtures.leadgen_apis import INSTANTLY_INBOX, MAPS_INBOX, PANDADOC_INBOX, PANDADOC_NEVER_READY, PANDADOC_STATE

ALL = ["email.verify", "places.search", "email.send", "campaign.create", "proposal.create", "brain.search"]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for box in (INSTANTLY_INBOX, PANDADOC_INBOX, MAPS_INBOX):
        box.clear()
    PANDADOC_STATE.clear()
    PANDADOC_NEVER_READY[0] = False
    monkeypatch.setattr(leadgen_clients, "PANDADOC_POLL_S", 0)
    yield
    PANDADOC_NEVER_READY[0] = False


def rctx_for(tenant, tools=ALL, persist=True) -> RunContext:
    return RunContext(agent_ctx=AgentContext(tenant=TenantSnapshot.of(tenant), provider=get_provider(), fetcher=make_fetcher()),
                      agent=StepAgent(id=str(uuid.uuid4()), name="Lead tester", kind="lead_tester", model=None, tools=list(tools), limits={}),
                      persist=persist, workspace_name=tenant.name)


async def make_conn(tenant_id, kind: str, **values) -> str:
    async with session_factory()() as db:
        c = Connection(tenant_id=tenant_id, name=f"{kind} test", kind=kind, config={})
        write_config(c, values, partial=False)
        db.add(c)
        await db.commit()
        return str(c.id)


# ---------------------------------------------------------------- registry
def test_tools_and_kinds_registered():
    import aentazo.harness.tools  # noqa: F401

    for key in ALL:
        assert key in TOOLS, key
    assert all(TOOLS[k].side_effects for k in ("email.send", "campaign.create", "proposal.create"))
    assert not any(TOOLS[k].side_effects for k in ("email.verify", "places.search", "brain.search"))
    for kind in ("instantly", "pandadoc", "serpapi", "google_places", "apify"):
        info = CONNECTION_KINDS[kind]
        assert info.secret_keys and info.out()["setup_steps"]
    assert CONNECTION_KINDS["apify"].secret_keys == {"api_token"}


async def test_tool_allowlist_enforced(tenant):
    with pytest.raises(ToolNotAllowed):
        await invoke(rctx_for(tenant, tools=["email.verify"]), "places.search", connection_id="x", query="q")


# ---------------------------------------------------------------- email.verify
async def test_email_verify_statuses(tenant):
    r = rctx_for(tenant)
    ok = await invoke(r, "email.verify", email="Priya.Rao@BrightPath.example")
    assert ok["status"] == "valid_mx" and ok["has_mx"] is True and ok["mx"] == ["mx.brightpath.example"]
    assert ok["email"] == "priya.rao@brightpath.example" and not ok["role_account"] and not ok["free_webmail"]
    assert (await invoke(r, "email.verify", email="not-an-email"))["status"] == "invalid_syntax"
    assert (await invoke(r, "email.verify", email="a b@brightpath.example"))["syntax_ok"] is False
    assert (await invoke(r, "email.verify", email="x@nodot"))["status"] == "invalid_syntax"
    nomx = await invoke(r, "email.verify", email="owner@nomail.example")
    assert nomx["status"] == "no_mx" and nomx["has_mx"] is False
    unknown = await invoke(r, "email.verify", email="owner@never-registered.example")
    assert unknown["status"] == "unknown" and unknown["has_mx"] is None  # DNS failure never becomes "valid"
    role = await invoke(r, "email.verify", email="info@brightpath.example")
    assert role["role_account"] is True and role["status"] == "valid_mx"
    assert (await invoke(r, "email.verify", email="someone@gmail.com"))["free_webmail"] is True
    assert (await invoke(r, "email.verify", email="x@mailinator.com"))["disposable"] is True


async def test_email_verify_extensible_and_resolver_errors(tenant, monkeypatch):
    emailcheck.TEST_MX["fresh-test.example"] = ["mx.fresh-test.example"]
    try:
        assert (await invoke(rctx_for(tenant), "email.verify", email="a@fresh-test.example"))["status"] == "valid_mx"
    finally:
        emailcheck.TEST_MX.pop("fresh-test.example")

    def boom(domain):
        raise TimeoutError("dns")

    monkeypatch.setattr(emailcheck, "_resolver", boom)
    assert (await invoke(rctx_for(tenant), "email.verify", email="a@brightpath.example"))["status"] == "unknown"


# ---------------------------------------------------------------- places.search
@pytest.mark.parametrize("kind,values", [("serpapi", {"api_key": "serp-test-key"}), ("google_places", {"api_key": "places-test-key"}),
                                         ("apify", {"api_token": "apify-test-token"})])
async def test_places_search_providers(tenant, kind, values):
    cid = await make_conn(tenant.id, kind, **values)
    out = await invoke(rctx_for(tenant), "places.search", connection_id=cid, query="dentist leadfixture", region="Pune", limit=10)
    assert out["provider"] == kind and len(out["results"]) == 2
    first = out["results"][0]
    assert set(first) == {"name", "address", "phone", "website", "maps_url", "rating", "reviews", "category", "place_id"}
    assert first["name"] == "Ridgeline Dental Studio" and first["website"] == "https://ridgeline-dental.example"
    assert first["reviews"] == 128 and first["place_id"] == "fixture-place-1" and first["maps_url"]
    first_request = MAPS_INBOX[0]
    empty = await invoke(rctx_for(tenant), "places.search", connection_id=cid, query="nothing here", region="Pune")
    assert empty["results"] == []
    if kind == "apify":
        body = json.loads(first_request.content)
        assert body["searchStringsArray"] == ["dentist leadfixture"] and body["locationQuery"] == "Pune"
        assert body["deeperCityScrape"] is False
        assert "compass~crawler-google-places" in str(first_request.url)
        assert "apify-test-token" not in str(first_request.url)  # token travels in a header, not the URL


async def test_places_search_bad_key_is_a_plain_error_without_the_secret(tenant):
    cid = await make_conn(tenant.id, "serpapi", api_key="wrong-key-12345")
    with pytest.raises(DeliveryError) as e:
        await invoke(rctx_for(tenant), "places.search", connection_id=cid, query="leadfixture")
    assert "wrong-key-12345" not in str(e.value) and "credentials" in str(e.value)


async def test_places_search_rejects_wrong_kind_and_other_workspace(tenant):
    other_kind = await make_conn(tenant.id, "instantly", api_key="instantly-test-key")
    with pytest.raises(ValueError, match="needs serpapi"):
        await invoke(rctx_for(tenant), "places.search", connection_id=other_kind, query="x")
    async with session_factory()() as db:
        beta = Tenant(slug="beta", name="Beta", settings={}, plan="free")
        db.add(beta)
        await db.commit()
        await db.refresh(beta)
    foreign = await make_conn(beta.id, "serpapi", api_key="serp-test-key")
    with pytest.raises(ValueError, match="no longer exists"):
        await invoke(rctx_for(tenant), "places.search", connection_id=foreign, query="leadfixture")
    assert not MAPS_INBOX  # nothing was sent


async def test_instantly_host_allowlist(tenant):
    cid = await make_conn(tenant.id, "instantly", api_key="instantly-test-key", base_url="https://evil.example")
    with pytest.raises(DeliveryError, match="not allowed"):
        await invoke(rctx_for(tenant), "campaign.create", connection_id=cid, name="n", variants=[{"subject": "s", "body": "b"}],
                     leads=[{"email": "a@brightpath.example"}])
    assert not INSTANTLY_INBOX


# ---------------------------------------------------------------- campaign.create (Instantly)
LEADS = [{"email": "Priya@brightpath.example", "first_name": "Priya", "company_name": "BrightPath", "personalization": "Loved your guide",
          "website": "https://brightpath.example"},
         {"email": "priya@brightpath.example", "first_name": "Dup"},
         {"email": "sam@brightpath.example", "first_name": "Sam"}]
VARIANTS = [{"subject": "Quick idea", "body": "Hi {{firstName}},\nShort note."}]


async def test_campaign_create_does_not_activate_by_default(tenant):
    cid = await make_conn(tenant.id, "instantly", api_key="instantly-test-key")
    out = await invoke(rctx_for(tenant), "campaign.create", connection_id=cid, name="Pune dentists", variants=VARIANTS, leads=LEADS)
    assert out == {"campaign_id": "camp-1", "leads_added": 2, "leads_failed": 0, "status": "paused"}
    paths = [(r.method, r.url.path) for r in INSTANTLY_INBOX]
    assert paths == [("POST", "/api/v2/campaigns"), ("POST", "/api/v2/leads"), ("POST", "/api/v2/leads")]
    camp = json.loads(INSTANTLY_INBOX[0].content)
    assert camp["name"] == "Pune dentists" and camp["sequences"][0]["steps"][0]["variants"] == [
        {"subject": "Quick idea", "body": "Hi {{firstName}},<br>Short note."}]
    assert camp["sequences"][0]["steps"][0]["type"] == "email" and camp["campaign_schedule"]["schedules"]
    assert camp["email_gap"] == 10 and camp["daily_limit"] == 50 and camp["stop_on_reply"] and camp["stop_on_auto_reply"]
    assert camp["text_only"] is False
    lead = json.loads(INSTANTLY_INBOX[1].content)
    assert lead["campaign"] == "camp-1" and lead["email"] == "priya@brightpath.example" and lead["company_name"] == "BrightPath"
    assert lead["personalization"] == "Loved your guide" and lead["website"] == "https://brightpath.example"
    assert INSTANTLY_INBOX[0].headers["authorization"] == "Bearer instantly-test-key"


async def test_campaign_multi_step_activate_and_dry_run(tenant):
    cid = await make_conn(tenant.id, "instantly", api_key="instantly-test-key")
    steps = [{"delay": 0, "variants": VARIANTS}, {"delay": 3, "variants": [{"subject": "Re: Quick idea", "body": "Following up"}]}]
    out = await invoke(rctx_for(tenant), "campaign.create", connection_id=cid, name="n", variants=[], leads=LEADS, activate=True, steps=steps)
    assert out["status"] == "active" and INSTANTLY_INBOX[-1].url.path == "/api/v2/campaigns/camp-1/activate"
    sent_steps = json.loads(INSTANTLY_INBOX[0].content)["sequences"][0]["steps"]
    assert [s["delay"] for s in sent_steps] == [0, 3]
    INSTANTLY_INBOX.clear()
    dry = await invoke(rctx_for(tenant, persist=False), "campaign.create", connection_id=cid, name="n", variants=VARIANTS, leads=LEADS, activate=True)
    assert dry["dry_run"] is True and not INSTANTLY_INBOX
    with pytest.raises(ValueError, match="variant"):
        await invoke(rctx_for(tenant), "campaign.create", connection_id=cid, name="n", variants=[], leads=LEADS)


# ---------------------------------------------------------------- proposal.create (PandaDoc)
async def test_proposal_create_draft_and_send(tenant):
    cid = await make_conn(tenant.id, "pandadoc", api_key="pandadoc-test-key")
    recipient = {"email": "priya@brightpath.example", "first_name": "Priya", "last_name": "Rao", "company": "BrightPath"}
    out = await invoke(rctx_for(tenant), "proposal.create", connection_id=cid, name="Proposal BrightPath", template_id="tpl-1",
                       recipient=recipient, tokens={"Client.Offer": "SEO"}, send=False)
    assert out == {"document_id": "doc-1", "status": "document.uploaded", "url": "https://app.pandadoc.com/a/#/documents/doc-1"}
    assert [(r.method, r.url.path) for r in PANDADOC_INBOX] == [("POST", "/public/v1/documents")]
    body = json.loads(PANDADOC_INBOX[0].content)
    assert body["template_uuid"] == "tpl-1" and body["recipients"][0]["email"] == "priya@brightpath.example"
    assert {"name": "Client.Offer", "value": "SEO"} in body["tokens"]
    assert PANDADOC_INBOX[0].headers["authorization"] == "API-Key pandadoc-test-key"
    PANDADOC_INBOX.clear()
    sent = await invoke(rctx_for(tenant), "proposal.create", connection_id=cid, name="P", template_id="tpl-1", recipient=recipient, tokens={}, send=True)
    assert sent["status"] == "document.sent" and PANDADOC_INBOX[-1].url.path == "/public/v1/documents/doc-1/send"


async def test_proposal_send_fails_clearly_when_document_not_ready(tenant):
    cid = await make_conn(tenant.id, "pandadoc", api_key="pandadoc-test-key")
    PANDADOC_NEVER_READY[0] = True
    with pytest.raises(DeliveryError, match="not ready"):
        await invoke(rctx_for(tenant), "proposal.create", connection_id=cid, name="P", template_id="t",
                     recipient={"email": "a@brightpath.example"}, send=True)
    assert all(not r.url.path.endswith("/send") for r in PANDADOC_INBOX)


# ---------------------------------------------------------------- email.send
class FakeSMTP:
    sent: list = []
    logins: list = []

    def __init__(self, host, port, timeout=0, context=None):
        self.host = host

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        FakeSMTP.logins.append((self.host, user, password))

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


async def test_email_send_goes_to_the_requested_recipient(tenant, monkeypatch):
    import smtplib

    FakeSMTP.sent, FakeSMTP.logins = [], []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    cid = await make_conn(tenant.id, "email_smtp", host="smtp.gmail.com", port="587", username="me@acme.example", password="app-pass-123",
                          from_email="me@acme.example", to_emails="team@acme.example")
    out = await invoke(rctx_for(tenant), "email.send", connection_id=cid, to="priya@brightpath.example", subject="Hello\nworld", text="Body",
                       reply_to="sales@acme.example")
    assert out["ok"] is True and out["message_id"].startswith("<") and out["message_id"].endswith("@acme.example>")
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "priya@brightpath.example" and msg["Reply-To"] == "sales@acme.example" and msg["Subject"] == "Hello world"
    assert FakeSMTP.logins == [("smtp.gmail.com", "me@acme.example", "app-pass-123")]
    with pytest.raises(ValueError, match="valid recipient"):
        await invoke(rctx_for(tenant), "email.send", connection_id=cid, to="bad address", subject="s", text="t")
    dry = await invoke(rctx_for(tenant, persist=False), "email.send", connection_id=cid, to="a@brightpath.example", subject="s", text="t")
    assert dry["dry_run"] is True and dry["ok"] is False and len(FakeSMTP.sent) == 1


# ---------------------------------------------------------------- secrets, connection tests
async def test_secrets_never_reach_events_or_config(tenant):
    cid = await make_conn(tenant.id, "serpapi", api_key="serp-test-key")
    events: list = []
    r = rctx_for(tenant)

    async def capture(type, message, *, level="info", data=None):
        events.append((type, message, data))

    r.event = capture  # type: ignore[method-assign]
    await invoke(r, "places.search", connection_id=cid, query="leadfixture", region="Pune")
    assert "serp-test-key" not in json.dumps(events, default=str)
    async with session_factory()() as db:
        conn = await db.get(Connection, uuid.UUID(cid))
    assert "api_key" not in conn.config and conn.secrets_enc and "serp-test-key" not in conn.secrets_enc


@pytest.mark.parametrize("kind,values,fragment", [
    ("instantly", {"api_key": "instantly-test-key"}, "Instantly"), ("pandadoc", {"api_key": "pandadoc-test-key"}, "PandaDoc"),
    ("serpapi", {"api_key": "serp-test-key"}, "99 searches"), ("google_places", {"api_key": "places-test-key"}, "Places"),
    ("apify", {"api_token": "apify-test-token"}, "Apify")])
async def test_connection_tests_are_read_only_and_report_bad_keys(tenant, kind, values, fragment):
    cid = await make_conn(tenant.id, kind, **values)
    f = make_fetcher()
    async with session_factory()() as db:
        t = await db.get(Tenant, tenant.id)
        good = await conns.test_connection(db, t, await db.get(Connection, uuid.UUID(cid)), f)
        assert good["ok"] and fragment in good["detail"]
        bad_conn = Connection(tenant_id=tenant.id, name="bad", kind=kind, config={})
        write_config(bad_conn, {k: "wrong-key-99999" for k in values}, partial=False)
        bad = await conns.test_connection(db, t, bad_conn, f)
        assert not bad["ok"] and "wrong-key-99999" not in bad["detail"]
    assert not [r for r in INSTANTLY_INBOX + PANDADOC_INBOX if r.method == "POST"]  # the Test never creates anything
    await f.close()


# ---------------------------------------------------------------- brain.search
async def test_brain_search_is_workspace_scoped(tenant):
    async with session_factory()() as db:
        beta = Tenant(slug="beta2", name="Beta", settings={}, plan="free")
        db.add(beta)
        await db.commit()
        await db.refresh(beta)
        await memory.add(db, tenant.id, text="Our dentists campaign converts best with a short subject line", kind="lesson", source="user")
        await memory.add(db, beta.id, text="Secret beta dentists playbook", kind="lesson", source="user")
        await db.commit()
    out = await invoke(rctx_for(tenant), "brain.search", query="dentists subject", limit=5)
    assert len(out["results"]) == 1
    hit = out["results"][0]
    assert set(hit) >= {"id", "kind", "title", "text", "score"} and "beta" not in hit["text"].lower() and hit["score"] == 2
    assert (await invoke(rctx_for(tenant), "brain.search", query="zzzz qqqq"))["results"] == []


async def test_new_connection_kinds_created_through_the_api(authed):
    """The dashboard creates the Lead Generation connections through POST /connections; secrets are never echoed."""
    cfgs = {"instantly": {"api_key": "instantly-test-key"}, "pandadoc": {"api_key": "pandadoc-test-key"},
            "serpapi": {"api_key": "serp-test-key"}, "google_places": {"api_key": "places-test-key"},
            "apify": {"api_token": "apify-test-token"}}
    for kind, cfg in cfgs.items():
        r = await authed.post("/api/v1/connections", json={"name": f"My {kind}", "kind": kind, "config": cfg})
        assert r.status_code in (200, 201), f"{kind}: {r.text}"
        assert next(iter(cfg.values())) not in r.text, f"{kind}: the secret was echoed back"

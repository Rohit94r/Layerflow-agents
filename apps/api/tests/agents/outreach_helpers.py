"""Helpers for the outreach tests: fictional leads, the room's datasets, connections for every outreach channel and a fake SMTP
server. Test data lives in the tests only."""

from __future__ import annotations

import smtplib
from typing import Any

from aentazo.harness.registry import get_registry
from aentazo.platform.flow import FlowItem
from tests.agents.seo_team_helpers import make_dataset

API = "/api/v1"
SENDER = {"sender_name": "Asha Rao", "sender_email": "asha@sender.example", "sender_company": "Northwind Studio",
          "offer": "Done-for-you appointment reminders for clinics", "cta": "Reply to this email to book a call.", "tone": "friendly"}


def lead(n: int = 1, **extra: Any) -> FlowItem:
    d = {"lead_id": f"ld_{n:012x}", "name": f"Contact {n}", "first_name": "Meera", "company": f"Ridgeline Dental {n} Pvt. Ltd.",
         "company_short": f"Ridgeline Dental {n}", "email": f"info{n}@ridgeline-dental.example", "email_status": "valid_mx", "city": "Pune",
         "category": "hot", "score": 90 - n, "status": "open", "source_type": "directory", "consent_basis": "public_business_contact",
         "source_url": f"https://directory.example.com/clinic/{n}", "website": "https://ridgeline-dental.example"}
    d.update(extra)
    return FlowItem(title=str(d["name"]), data={k: v for k, v in d.items() if v is not None})


def room_fields(slug: str) -> list[dict[str, Any]]:
    team = get_registry().teams["leads"]
    return [dict(f) for f in next(d for d in team.datasets if d["slug"] == slug)["fields"]]


async def outreach_datasets(tenant, leads: list[FlowItem] | None = None) -> dict[str, str]:
    """Create the room's outreach datasets (empty) and optionally fill the leads dataset; returns the setting keys to dataset ids."""
    rows = [dict(it.data) for it in leads or []]
    return {
        "leads_dataset": await make_dataset(tenant, "leads", "lead_id", room_fields("leads"), rows),
        "messages_dataset": await make_dataset(tenant, "lead-outreach-messages", "message_id", room_fields("lead-outreach-messages"), []),
        "campaigns_dataset": await make_dataset(tenant, "lead-outreach-campaigns", "campaign_id", room_fields("lead-outreach-campaigns"), []),
        "proposals_dataset": await make_dataset(tenant, "lead-proposals", "proposal_id", room_fields("lead-proposals"), []),
    }


class FakeSMTP:
    sent: list[Any] = []

    def __init__(self, host, port, timeout=None, **kw):
        pass

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        if "bounce" in str(msg["To"]):
            raise smtplib.SMTPRecipientsRefused({str(msg["To"]): (550, b"no such user")})
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


async def make_connection(tenant, kind: str, name: str, **values: Any) -> str:
    """Direct insert (secrets encrypted by write_config): the connections API does not list the lead kinds yet."""
    from aentazo.core.db import session_factory
    from aentazo.models import Connection
    from aentazo.platform.connections import write_config

    async with session_factory()() as db:
        c = Connection(tenant_id=tenant.id, name=name, kind=kind, config={})
        write_config(c, values, partial=False)
        db.add(c)
        await db.commit()
        return str(c.id)


async def outreach_connections(tenant, monkeypatch) -> dict[str, str]:
    """Email (fake SMTP), Instantly, PandaDoc and Telegram connections; the mocked provider APIs record what they receive."""
    from tests.fixtures.leadgen_apis import INSTANTLY_INBOX, PANDADOC_INBOX
    from tests.web_fixtures import SENT

    FakeSMTP.sent.clear()
    INSTANTLY_INBOX.clear()
    PANDADOC_INBOX.clear()
    SENT.clear()
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    return {
        "email_connection": await make_connection(tenant, "email_smtp", "Sales mail", host="smtp.example.com", port="587", username="me",
                                                  password="app-pass", from_email="asha@sender.example", to_emails="team@sender.example"),
        "instantly_connection": await make_connection(tenant, "instantly", "Instantly", api_key="instantly-test-key"),
        "proposal_connection": await make_connection(tenant, "pandadoc", "PandaDoc", api_key="pandadoc-test-key"),
        "telegram_connections": await make_connection(tenant, "telegram", "Sales Telegram", bot_token="123:ABC", chat_id="@leadroom"),
    }


def as_settings(conns: dict[str, str]) -> dict[str, Any]:
    """Connection ids as the `connections` setting type wants them (lists)."""
    return {k: [v] for k, v in conns.items()}


def telegram_sent() -> list[Any]:
    from tests.web_fixtures import SENT

    return [r for r in SENT if r.url.host == "api.telegram.org"]

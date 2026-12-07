"""Helpers for the collect / deliver / leads / client-desk agent tests (test data lives in the tests only)."""

from __future__ import annotations

import uuid
from typing import Any

from aentazo.harness.registry import get_registry
from aentazo.core.db import session_factory
from aentazo.models import ContentItem, PipelineRun
from aentazo.platform.content import make_variant

API = "/api/v1"


def leads_fields() -> list[dict[str, Any]]:
    """The Leads dataset fields exactly as the Lead Room creates them (config/teams/leads.yaml)."""
    team = get_registry().teams["leads"]
    return [dict(f) for f in next(d for d in team.datasets if d["slug"] == "leads")["fields"]]


LIVE_CHECK_FIELDS = [
    {"key": "url", "label": "Live URL", "type": "url"}, {"key": "content_id", "label": "Content", "type": "text"},
    {"key": "http_status", "label": "HTTP status", "type": "number"}, {"key": "passed", "label": "Passed", "type": "boolean"},
    {"key": "mismatches", "label": "Mismatches", "type": "list"}, {"key": "image_ok", "label": "Image", "type": "boolean"},
    {"key": "checked_at", "label": "Checked at", "type": "date"},
]


async def content_row(tenant, *, title: str, slug: str, status: str = "approved", seo: dict[str, Any] | None = None,
                      image_url: str | None = None, run_id: uuid.UUID | None = None, quality: dict[str, Any] | None = None) -> str:
    body = f"{title}. A short article body used only by the tests, long enough to be a real variant."
    async with session_factory()() as db:
        row = ContentItem(tenant_id=tenant.id, title=title, slug=slug, summary=body[:200], status=status, run_id=run_id,
                          variants=[make_variant("article", body, title)], seo=seo, quality=quality, source_text=body,
                          image_url=image_url, images=[{"url": image_url, "alt": "Students on a campus lawn", "credit": "Test"}] if image_url else [])
        db.add(row)
        await db.commit()
        return str(row.id)


async def paused_run(tenant, *, name_step: str = "Publisher & Verifier") -> uuid.UUID:
    """A run paused for approval at its first step, the way the team runner leaves it."""
    async with session_factory()() as db:
        run = PipelineRun(
            tenant_id=tenant.id, status="awaiting_approval", trigger="manual", resume_step=0, items=[
                {"id": "a1", "title": "Pune B.Tech guide", "url": None, "flags": [],
                 "data": {"evidence": [{"id": "e1", "text": "Placement rate 91% (college data)", "source_url": "https://x.example/a",
                                        "kind": "dataset"}]}}],
            steps=[{"step_id": "s1", "agent_id": None, "agent_name": name_step, "kind": "publisher_verifier", "type": "agent",
                    "status": "pending", "label": None, "logs": [{"at": "2026-01-01T00:00:00+00:00", "level": "info",
                                                                   "message": "Publisher wants to publish 1 item(s)"}],
                    "substeps": [{"path": "1.1", "key": "publish_dispatch", "name": "Publisher", "status": "awaiting_approval",
                                  "note": "Publisher wants to publish 1 item(s) to Client site. Review and approve to continue."},
                                 {"path": "1.2", "key": "live_verify", "name": "Live Checker", "status": "pending", "note": None}]}],
        )
        db.add(run)
        await db.commit()
        return run.id


async def webhook_to_live(authed) -> str:
    r = await authed.post(f"{API}/connections", json={"name": "Client site", "kind": "webhook",
                                                      "config": {"url": "https://live.example.com/hook", "secret": "s3cret"}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def crm_connection(authed) -> str:
    r = await authed.post(f"{API}/connections", json={"name": "CRM", "kind": "rest_api",
                                                      "config": {"base_url": "https://crm.example.com/api", "auth_value": "Bearer t"}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def slack_connection(authed) -> str:
    r = await authed.post(f"{API}/connections", json={"name": "Sales Slack", "kind": "slack",
                                                      "config": {"webhook_url": "https://hooks.slack.com/services/T0/B0/xyz"}})
    assert r.status_code == 200, r.text
    return r.json()["id"]

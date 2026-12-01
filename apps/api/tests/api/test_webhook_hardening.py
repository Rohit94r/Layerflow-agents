"""Inbound webhooks: optional X-Aentazo-Signature (HMAC-SHA256 of the raw body keyed with the webhook token) and
idempotency by event id; outbound deliveries carry X-Aentazo-* headers next to the legacy names."""

from __future__ import annotations

import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlparse

API = "/api/v1"


async def _webhook_pipeline(authed) -> tuple[str, str, str]:
    from tests.test_platform import create_agent

    agent = await create_agent(authed, "Clean", "data_transform", {})
    r = await authed.post(f"{API}/pipelines", json={"name": "Inbound", "steps": [{"agent_id": agent["id"]}],
                                                     "trigger": {"type": "webhook"}, "require_approval": False})
    assert r.status_code == 200, r.text
    url = r.json()["trigger"]["webhook_url"]
    parsed = urlparse(url)
    return parsed.path, parse_qs(parsed.query)["token"][0], r.json()["id"]


async def test_signed_and_idempotent_inbound_webhook(authed, client):
    path, token, _ = await _webhook_pipeline(authed)
    body = json.dumps({"name": "Asha", "email": "asha@school.example.org", "event_id": "evt-1"}).encode()
    good = "sha256=" + hmac.new(token.encode(), body, hashlib.sha256).hexdigest()
    bad = await client.post(f"{path}?token={token}", content=body, headers={"content-type": "application/json",
                                                                             "x-aentazo-signature": "sha256=00"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_signature"
    first = await client.post(f"{path}?token={token}", content=body, headers={"content-type": "application/json",
                                                                               "x-aentazo-signature": good})
    assert first.status_code == 200, first.text
    again = await client.post(f"{path}?token={token}", content=body, headers={"content-type": "application/json",
                                                                               "x-aentazo-signature": good})
    assert again.status_code == 200 and again.json()["run_id"] == first.json()["run_id"] and again.json()["duplicate"] is True
    unsigned = await client.post(f"{path}?token={token}", json={"name": "Ravi", "event_id": "evt-2"})
    assert unsigned.status_code == 200 and unsigned.json()["run_id"] != first.json()["run_id"]

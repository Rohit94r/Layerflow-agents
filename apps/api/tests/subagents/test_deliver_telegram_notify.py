"""telegram_notify: one summary per run, only after the notify approval (separate from outreach), built by code, nothing when
the run did nothing, a note when no connection is set, never in a test run."""

from __future__ import annotations

import json

import pytest

from aentazo.platform.runtime import AwaitingApproval
from tests.agents.outreach_helpers import SENDER, as_settings, lead, outreach_connections, outreach_datasets, telegram_sent
from tests.agents.seo_team_helpers import dataset_rows
from tests.harness_helpers import agent_call, run_agent

RESULTS = {"welcome": {"drafted": 2, "sent": 2, "failed": 0}, "campaign": {"name": "Northwind outreach", "status": "created", "leads": 2,
                                                                          "variants": 2}, "proposals": {"drafted": 1, "created": 1, "failed": 0}}


async def cfg(tenant, monkeypatch, *, connect: bool):
    ds = await outreach_datasets(tenant)
    conns = as_settings(await outreach_connections(tenant, monkeypatch))
    return {**SENDER, **ds, **({"telegram_connections": conns["telegram_connections"]} if connect else {})}


async def test_the_summary_waits_for_the_notify_approval_then_is_sent_once(tenant, monkeypatch):
    config = await cfg(tenant, monkeypatch, connect=True)
    items = [lead(1), lead(2, category="warm")]
    async with agent_call(tenant, "telegram_notify", config=config, persist=True, shared={"outreach_results": RESULTS}) as call:
        with pytest.raises(AwaitingApproval):
            await run_agent(call, items)
    assert telegram_sent() == []
    async with agent_call(tenant, "telegram_notify", config=config, persist=True, step={"approved": True},
                          shared={"outreach_results": RESULTS}) as call:
        await run_agent(call, items)
    sent = telegram_sent()
    assert len(sent) == 1
    text = json.loads(sent[0].content)["text"]
    assert "2 sent" in text and "Northwind outreach" in text and "Ridgeline Dental 1 (89/100)" in text and "Ridgeline Dental 2" not in text
    rows = await dataset_rows(config["messages_dataset"])
    assert len(rows) == 1 and rows[0]["kind"] == "notification" and rows[0]["channel"] == "telegram" and rows[0]["status"] == "sent"


async def test_nothing_is_sent_without_results_without_a_connection_or_in_a_test_run(tenant, monkeypatch):
    config = await cfg(tenant, monkeypatch, connect=True)
    async with agent_call(tenant, "telegram_notify", config=config, persist=True, step={"approved": True}) as call:
        await run_agent(call, [lead(1)])  # the run drafted nothing
    async with agent_call(tenant, "telegram_notify", config=config, persist=False, shared={"outreach_results": RESULTS}) as call:
        await run_agent(call, [lead(1)])
    assert telegram_sent() == []
    config.pop("telegram_connections")
    async with agent_call(tenant, "telegram_notify", config=config, persist=True, step={"approved": True},
                          shared={"outreach_results": RESULTS}) as call:
        await run_agent(call, [lead(1)])
    assert telegram_sent() == [] and any("No Telegram" in n for n in call.notes)

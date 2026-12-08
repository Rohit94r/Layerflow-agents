"""gsc_insights: real Search Console rows -> opportunities by rules; plan items for the best queries; honest when not
connected. The Google hosts are mocked (tests/fixtures/google_gsc.py)."""

from __future__ import annotations

import json

from aentazo.core.security import encrypt_secret
from aentazo.models import Connection
from aentazo.platform.flow import FlowItem
from aentazo.subagents.plan.gsc_insights import analyse, classify
from tests.fixtures.google_gsc import ROWS
from tests.harness_helpers import agent_call, run_agent


def _rows():
    return [{"query": r["keys"][0], "page": r["keys"][1], **{k: r[k] for k in ("clicks", "impressions", "ctr", "position")}} for r in ROWS]


def test_classification_rules():
    got = {r["query"]: r["opportunity"] for r in analyse(_rows(), 50)}
    assert got == {"btech colleges in pune": "low_ctr", "pune engineering fees": "striking_distance", "best mba after btech": "content_gap"}
    assert classify({"position": 1.1, "impressions": 100, "ctr": 0.8}, 50) is None, "a page that already wins is left alone"
    assert classify({"position": 12, "impressions": 3, "ctr": 0}, 50) is None, "too few impressions to trust"


async def test_not_connected_says_so_and_passes_items(tenant):
    item = FlowItem(title="seed")
    async with agent_call(tenant, "gsc_insights", config={}) as call:
        out = await run_agent(call, [item])
    assert out == [item] and any("Search Console" in n for n in call.notes)


async def test_connected_property_yields_topics_and_totals(tenant):
    from aentazo.core.db import session_factory

    async with session_factory()() as db:
        db.add(Connection(tenant_id=tenant.id, name="GSC", kind="google_search_console", config={"property": "sc-domain:facts.example.com"},
                      secrets_enc=encrypt_secret(json.dumps({"refresh_token": "rt-1"}))))
        await db.commit()
    async with agent_call(tenant, "gsc_insights", config={}) as call:
        out = await run_agent(call, [])
    plans = [i for i in out if i.data.get("from_gsc")]
    assert {p.data["keyword"] for p in plans} == {"pune engineering fees", "best mba after btech"}, "low-CTR rows are title fixes, not topics"
    g = call.shared["gsc"]
    assert g["rows"] == 5 and g["striking_distance"] == 1 and g["low_ctr"] == 1 and g["content_gap"] == 1 and g["impressions"] == 1703

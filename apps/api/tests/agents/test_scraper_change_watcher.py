"""Change Watcher ("change_watcher") as its whole team (url_source → page_fetch → @self → change_notify): the first run is a baseline,
a price change is recorded with old and new values, unchanged pages stay quiet, a vanished page is a "removed" change, and the
notification waits for approval."""

from __future__ import annotations

import json

import pytest

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.runtime import AwaitingApproval
from tests.agents.ops_helpers import slack_connection
from tests.agents.scraper_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures import scraper_site
from tests.fixtures.scraper_site import SHOP
from tests.web_fixtures import SENT

URLS = [f"{SHOP}/product/1", f"{SHOP}/product/2"]


async def _run(tenant, cfg, approved=False):
    async with team_context(tenant, "change_watcher", config=cfg, persist=True) as (rctx, config):
        rctx.step["approved"] = approved
        return await run_team(rctx, config), rctx


async def test_baseline_then_price_change_then_removed(tenant):
    scraper_site.reset()
    snaps = await room_dataset(tenant, "scraper", "scraper-watched-pages")
    changes = await room_dataset(tenant, "scraper", "scraper-page-changes")
    cfg = {"start_urls": URLS, "snapshots_dataset": snaps, "changes_dataset": changes}

    out, rctx = await _run(tenant, cfg)
    assert all(o.data["baseline"] and not o.data["changed"] for o in out)
    assert await dataset_rows(changes) == [], "the first run is a baseline: no changes"
    assert {r["key"] for r in await dataset_rows(snaps)} == set(URLS)
    assert check_output(get_registry().get("change_watcher"), out) == []

    out, _ = await _run(tenant, cfg)
    assert not any(o.data["changed"] or o.data["baseline"] for o in out), "nothing changed"

    scraper_site.STATE["price"] = "₹1,499"
    out, rctx = await _run(tenant, cfg)
    changed = [o for o in out if o.data["changed"]]
    assert [o.url for o in changed] == [URLS[0]]
    ch = changed[0].data["change"]
    assert ch["change_type"] == "price" and "INR 1999" in ch["old_value"] and "INR 1499" in ch["new_value"]
    rows = await dataset_rows(changes)
    assert len(rows) == 1 and rows[0]["url"] == URLS[0] and "Price changed" in rows[0]["summary"]
    assert "removed" in rows[0] and rows[0]["changed_at"]
    snap = next(r for r in await dataset_rows(snaps) if r["key"] == URLS[0])
    assert snap["change_count"] == 1 and "INR 1499" in snap["prices"]

    scraper_site.STATE["gone"] = True
    out, _ = await _run(tenant, cfg)
    gone = next(o for o in out if o.url == URLS[1])
    assert gone.data["changed"] and gone.data["change"]["change_type"] == "removed"
    out, _ = await _run(tenant, cfg)
    assert not any(o.data["changed"] for o in out), "a removed page is reported once"
    scraper_site.reset()


async def test_ignore_patterns_and_selector_keep_noise_out(tenant):
    scraper_site.reset()
    snaps = await room_dataset(tenant, "scraper", "scraper-watched-pages")
    cfg = {"start_urls": [URLS[0]], "snapshots_dataset": snaps, "watch_selector": ".price"}
    await _run(tenant, cfg)
    scraper_site.STATE["price"] = "₹1,111"
    out, _ = await _run(tenant, cfg)
    assert out[0].data["changed"] and out[0].data["change"]["change_type"] == "price"
    scraper_site.reset()
    out, rctx = await _run(tenant, {**cfg, "watch_selector": ".nope"})
    assert not any(o.data["changed"] for o in out), "a selector that matches nothing is not a change"


async def test_notification_goes_through_the_approval_gate(authed, tenant):
    scraper_site.reset()
    conn = await slack_connection(authed)
    snaps = await room_dataset(tenant, "scraper", "scraper-watched-pages")
    cfg = {"start_urls": [URLS[0]], "snapshots_dataset": snaps, "notify_connections": [conn]}
    await _run(tenant, cfg)
    scraper_site.STATE["price"] = "₹999"
    before = len(SENT)
    with pytest.raises(AwaitingApproval):
        await _run(tenant, cfg)
    assert len(SENT) == before, "nothing is sent before a human approves"
    scraper_site.reset()
    scraper_site.STATE["price"] = "₹1,999"
    # the page changed back relative to the stored snapshot (the paused run already stored ₹999): approve a fresh change
    out, _ = await _run(tenant, cfg, approved=True)
    assert len(SENT) == before + 1
    text = json.loads(SENT[-1].content)["text"]
    assert "Page changed" in text and "INR 1999" in text and URLS[0] in text
    assert out[0].data["notified"][0]["ok"] is True
    scraper_site.reset()

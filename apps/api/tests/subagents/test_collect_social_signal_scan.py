"""social_signal_scan: deterministic intent matching on public feeds, only post data stored (no author data), deduped."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from aentazo.subagents.collect.social_signal_scan import classify_post, signal_id
from tests.agents.seo_team_helpers import dataset_rows, make_dataset
from tests.fixtures.leadgen_social import COMMUNITY
from tests.harness_helpers import agent_call, run_agent

FIELDS = [{"key": k, "label": k, "type": "text"} for k in
          ("signal_id", "platform", "url", "title", "snippet", "matched_keywords", "intent", "found_at", "status")]


async def test_social_signal_scan_keeps_intent_posts_only(tenant):
    ds = await make_dataset(tenant, "lead-social-signals", "signal_id", FIELDS, [])
    cfg = {"social_feeds": [f"{COMMUNITY}/feed.xml"], "signal_keywords": ["crm"], "signals_dataset": ds}
    async with agent_call(tenant, "social_signal_scan", config=cfg, persist=True) as call:
        out = await run_agent(call, [FlowItem(title="keep me")])
    assert out[0].title == "keep me"
    sig = {i.url: i for i in out[1:]}
    assert set(sig) == {f"{COMMUNITY}/p/101", f"{COMMUNITY}/p/102", f"{COMMUNITY}/p/103"}  # hiking post and the tracked repost dropped
    assert sig[f"{COMMUNITY}/p/101"].data["intent"] == "high"
    assert sig[f"{COMMUNITY}/p/103"].data["intent"] == "low"
    rows = await dataset_rows(ds)
    assert len(rows) == 3
    assert all(set(r) <= {"key", *(f["key"] for f in FIELDS)} for r in rows), "only post fields are stored"
    assert all(r["platform"] == "community.example.com" for r in rows)
    assert check_output(call.manifest, out) == []


async def test_social_signal_scan_is_idempotent_and_dedupes(tenant):
    ds = await make_dataset(tenant, "lead-social-signals", "signal_id", FIELDS, [])
    cfg = {"social_feeds": [f"{COMMUNITY}/feed.xml"], "signal_keywords": ["crm"], "signals_dataset": ds}
    for _ in range(2):
        async with agent_call(tenant, "social_signal_scan", config=cfg, persist=True) as call:
            await run_agent(call, [])
    assert len(await dataset_rows(ds)) == 3


async def test_social_signal_scan_without_settings_does_nothing(tenant):
    item = FlowItem(title="x")
    async with agent_call(tenant, "social_signal_scan", config={}) as call:
        out = await run_agent(call, [item])
    assert out == [item] and call.rctx.tool_calls == 0


def test_classification_is_deterministic_and_thresholded():
    assert classify_post("Looking for a CRM", "any suggestions?", ["crm"], 1) == ("high", ["crm"])
    assert classify_post("Need a CRM", "", ["crm"], 1) == ("medium", ["crm"])
    assert classify_post("CRM news", "", ["crm"], 1) == ("low", ["crm"])
    assert classify_post("Looking for a CRM", "", ["crm", "erp"], 2) is None
    assert classify_post("Nothing here", "", ["crm"], 1) is None
    assert classify_post("Hiking", "any suggestions for trails", [], 1) == ("medium", [])
    assert signal_id("https://a.example/p?utm_source=x") == signal_id("https://a.example/p")

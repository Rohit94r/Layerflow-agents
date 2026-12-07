"""live_verify: the live page must answer 200 and match the stored title / meta / canonical / Open Graph / JSON-LD and
its image must load; every check is saved; a failure is flagged, never hidden."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.agents.ops_helpers import LIVE_CHECK_FIELDS
from tests.agents.seo_team_helpers import dataset_rows, make_dataset
from tests.fixtures.ops import LIVE, MATCH_SEO
from tests.harness_helpers import agent_call, run_agent


async def test_live_verify_passes_matching_pages_and_flags_mismatches(tenant):
    ds = await make_dataset(tenant, "seo-live-checks", "url", LIVE_CHECK_FIELDS, [])
    match = FlowItem(title="match", data={"seo": MATCH_SEO, "publication": {"results": [], "live_url": f"{LIVE}/static/match"}})
    mismatch = FlowItem(title="mismatch", data={"seo": MATCH_SEO, "publication": {"results": [], "live_url": f"{LIVE}/static/mismatch"}})
    gone = FlowItem(title="gone", data={"seo": MATCH_SEO, "publication": {"results": [], "live_url": f"{LIVE}/static/gone"}})
    unpublished = FlowItem(title="unpublished")
    async with agent_call(tenant, "live_verify", config={"live_checks_dataset": ds}, persist=True) as call:
        out = await run_agent(call, [match, mismatch, gone, unpublished])
    ok = out[0].data["verification"]
    assert ok["passed"] is True and ok["http_status"] == 200 and ok["image_ok"] is True and ok["mismatches"] == []
    assert {"title", "meta_description", "canonical", "og:title", "og:image", "json_ld"} <= set(ok["checked"])
    bad = out[1].data["verification"]
    assert bad["passed"] is False and any(m.startswith("title:") for m in bad["mismatches"]) and "verify_failed" in out[1].flags
    missing = out[2].data["verification"]
    assert missing["passed"] is False and missing["http_status"] == 404
    assert "verification" not in out[3].data
    rows = {r["url"]: r for r in await dataset_rows(ds)}
    assert rows[f"{LIVE}/static/match"]["passed"] is True and rows[f"{LIVE}/static/mismatch"]["passed"] is False
    assert call.shared["report_facts"]["live_checks_passed"] == 1
    assert check_output(call.manifest, out) == []

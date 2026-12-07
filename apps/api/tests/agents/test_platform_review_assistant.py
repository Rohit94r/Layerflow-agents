"""Review & Approval Assistant (review_assistant): one card per paused run (with its paused step, sub-steps, drafts and
evidence) and per waiting draft; read-only."""

from __future__ import annotations

from sqlalchemy import select

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.core.db import session_factory
from aentazo.models import ContentItem, PipelineRun
from tests.agents.ops_helpers import content_row, paused_run
from tests.agents.seo_team_helpers import run_team, team_context
from tests.harness_helpers import agent_call, run_agent


async def test_review_cards_for_paused_runs_and_drafts(tenant):
    run_id = await paused_run(tenant)
    linked = await content_row(tenant, title="Pune B.Tech guide", slug="pune-btech-guide-review", status="draft", run_id=run_id,
                               quality={"passed": True, "checks": [{"key": "h1", "ok": True, "detail": "H1 present"}]})
    loose = await content_row(tenant, title="Loose draft", slug="loose-draft", status="draft")
    async with agent_call(tenant, "review_assistant") as call:
        out = await run_agent(call, [])
    cards = [o.data["card"] for o in out]
    run_card = next(c for c in cards if c["kind"] == "run")
    assert run_card["run_id"] == str(run_id) and "wants to publish" in run_card["waiting_for"]
    assert [d["id"] for d in run_card["drafts"]] == [linked] and run_card["drafts"][0]["change"]["type"] == "new"
    assert run_card["checklist"] == [{"key": "h1", "ok": True, "detail": "H1 present"}]
    assert run_card["evidence"][0]["text"].startswith("Placement rate") and run_card["approve_path"] == f"/api/v1/runs/{run_id}/approve"
    assert [s["path"] for s in run_card["substeps"]] == ["1.1", "1.2"]
    draft_cards = [c for c in cards if c["kind"] == "draft"]
    assert [c["content_id"] for c in draft_cards] == [loose], "the run's own draft is not listed twice"
    assert check_output(call.manifest, out) == []

    # Read-only: nothing was approved.
    async with session_factory()() as db:
        assert (await db.get(PipelineRun, run_id)).status == "awaiting_approval"
        statuses = set((await db.execute(select(ContentItem.status).where(ContentItem.tenant_id == tenant.id))).scalars())
    assert statuses == {"draft"}


async def test_review_assistant_team_writes_the_queue_report(tenant):
    await paused_run(tenant)
    async with team_context(tenant, "review_assistant") as (rctx, config):
        out = await run_team(rctx, config, [])
    assert len(out) == 1 and "## Waiting for you: 1" in rctx.outputs["report"]
    assert check_output(get_registry().get("review_assistant"), out) == []

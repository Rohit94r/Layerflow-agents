"""Quality & Fact Gate ("quality_fact_gate"): rules first, model second. Same input → same verdict; an invented
number fails (and cannot be waived); a duplicate of published content fails through the real team (duplicate check
→ claim check → checklist); a human override waives only soft checks and is recorded."""

from __future__ import annotations

import copy

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.core.db import session_factory
from aentazo.models import ContentItem
from aentazo.platform.content import make_variant
from tests.agents.seo_create_helpers import ARTICLE, article_item, run_team, team
from tests.harness_helpers import agent_call, run_agent

CONFIG = {"min_words": 50, "max_words": 2000, "require_images": True, "check_seo_block": True, "use_rubric": True,
          "rubric_blocks": False}


async def test_same_input_same_verdict_and_a_clean_draft_passes(tenant):
    item = article_item()
    async with agent_call(tenant, "quality_fact_gate", config=CONFIG) as call:
        first = await run_agent(call, [copy.deepcopy(item)])
        second = await run_agent(call, [copy.deepcopy(item)])
    q1, q2 = first[0].data["quality"], second[0].data["quality"]
    assert q1["verdict"] == q2["verdict"] == "pass", [c for c in q1["checks"] if not c["ok"]]
    assert [(c["key"], c["ok"]) for c in q1["checks"]] == [(c["key"], c["ok"]) for c in q2["checks"]]
    assert q1["score"] == q2["score"] == 100 and q1["failed"] == []
    assert q1["rubric"] and q1["rubric"]["blocking"] is False, "the model opinion is recorded but advisory"
    assert "quality_failed" not in first[0].flags
    assert check_output(call.manifest, first) == []


async def test_invented_number_fails_and_cannot_be_overridden(tenant):
    item = article_item(extra_sentence="Average fees across Pune fell to 999999 rupees last year.")
    async with agent_call(tenant, "quality_fact_gate", config={**CONFIG, "override_reason": "Editor accepts"}) as call:
        out = await run_agent(call, [item])
    q = out[0].data["quality"]
    traced = next(c for c in q["checks"] if c["key"] == "numbers_traced")
    assert traced["ok"] is False and "999999" in traced["detail"]
    assert q["verdict"] == "fail" and q["passed"] is False and "quality_failed" in out[0].flags
    assert q["override"]["refused"] == ["numbers_traced"], "invented numbers are never waived"


async def test_a_soft_failure_above_the_threshold_passes_with_notes(tenant):
    """The percentage decides: one soft miss (no image, -10) still scores 90, above the default 75, so the item may publish and the
    miss is listed."""
    async with agent_call(tenant, "quality_fact_gate", config=CONFIG) as call:
        out = await run_agent(call, [article_item(with_images=False)])
    q = out[0].data["quality"]
    assert q["failed"] == ["images"] and q["score"] == 90 and q["threshold"] == 75
    assert q["verdict"] == "pass_with_notes" and q["passed"] is True and "quality_failed" not in out[0].flags


async def test_soft_failures_can_be_overridden_with_a_recorded_reason(tenant):
    item = article_item(with_images=False)
    tenant.settings = {**(tenant.settings or {}), "automation": {"auto_publish_min_score": 95}}  # stricter than the 90 this item scores
    async with agent_call(tenant, "quality_fact_gate", config={**CONFIG, "override_reason": "Images added by the editor in WordPress"}) as call:
        out = await run_agent(call, [item])
    q = out[0].data["quality"]
    assert q["failed"] == ["images"] and q["verdict"] == "overridden" and q["passed"] is True
    assert q["override"] == {"reason": "Images added by the editor in WordPress", "waived": ["images"]}
    assert "quality_override" in out[0].flags


async def test_duplicate_of_published_content_fails_through_the_team(tenant):
    async with session_factory()() as db:
        db.add(ContentItem(tenant_id=tenant.id, title="Best BTech Colleges in Pune: What the Figures Show", slug="btech-colleges-pune-old",
                           summary="Already published", status="published",
                           variants=[make_variant("article", ARTICLE, "Best BTech Colleges in Pune: What the Figures Show")]))
        await db.commit()
    step: dict = {}
    async with team(tenant, "quality_fact_gate", config={**CONFIG, "claim_repair": False}, step=step) as (rctx, cfg):
        out = await run_team(rctx, cfg, [article_item()])
    data = out[0].data
    assert data["duplicate"]["is_duplicate"] is True and "duplicate" in out[0].flags
    q = data["quality"]
    assert q["verdict"] == "fail" and "not_duplicate" in q["failed"]
    assert [r["key"] for r in step["substeps"]] == ["duplicate_check", "claim_verify", "quality_fact_gate"]
    assert check_output(get_registry().get("quality_fact_gate"), out) == []

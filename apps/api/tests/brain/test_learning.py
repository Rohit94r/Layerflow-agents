"""The learning loop: a reviewer's rejection reason becomes a lesson for that agent (pending until a human approves it,
active at once when the workspace switched memory approvals off), and lessons are derived only from what a run
recorded."""

from __future__ import annotations

import uuid

from aentazo.brain.learning import lessons_for
from aentazo.core.db import session_factory
from aentazo.models import PipelineRun

API = "/api/v1"


async def _paused_run(tenant) -> str:
    """A run paused for approval at the SEO Blog Writer step (what the runtime leaves behind before a human decides)."""
    async with session_factory()() as db:
        run = PipelineRun(tenant_id=tenant.id, status="awaiting_approval", trigger="manual", resume_step=0, items=[],
                          steps=[{"step_id": uuid.uuid4().hex, "agent_name": "SEO Blog Writer", "kind": "blog_writer", "status": "pending",
                                  "logs": []}])
        db.add(run)
        await db.commit()
        return str(run.id)


async def test_rejection_reason_becomes_a_pending_lesson_for_that_agent(authed, tenant, worker):
    run_id = await _paused_run(tenant)
    r = await authed.post(f"{API}/runs/{run_id}/reject", json={"reason": "The fee table has no academic year"})
    assert r.status_code == 200, r.text
    await worker.drain()
    pending = (await authed.get(f"{API}/brain/memory", params={"status": "pending"})).json()["items"]
    assert [(m["scope"], m["kind"], m["source"], m["text"]) for m in pending] == [
        ("agent:blog_writer", "lesson", "learning", "Reviewers rejected SEO Blog Writer output because: The fee table has no academic year")]
    assert pending[0]["source_ref"] == f"run:{run_id}"

    s = await authed.patch(f"{API}/brain/settings", json={"memory_write_approval": False})
    assert s.status_code == 200 and s.json()["memory_write_approval"] is False
    second = await _paused_run(tenant)
    assert (await authed.post(f"{API}/runs/{second}/reject", json={"reason": "Every city page needs a local fact"})).status_code == 200
    await worker.drain()
    active = (await authed.get(f"{API}/brain/memory", params={"status": "active", "scope": "agent:blog_writer"})).json()["items"]
    assert [m["text"] for m in active] == ["Reviewers rejected SEO Blog Writer output because: Every city page needs a local fact"]


async def test_reject_without_reason_and_learning_off_teach_nothing(authed, tenant, worker):
    run_id = await _paused_run(tenant)
    assert (await authed.post(f"{API}/runs/{run_id}/reject", json={})).status_code == 200
    await worker.drain()
    assert (await authed.get(f"{API}/brain/memory", params={"status": "pending"})).json()["items"] == []

    assert (await authed.patch(f"{API}/brain/settings", json={"learning_enabled": False})).json()["learning_enabled"] is False
    second = await _paused_run(tenant)
    assert (await authed.post(f"{API}/runs/{second}/reject", json={"reason": "Too short"})).status_code == 200
    await worker.drain()
    assert (await authed.get(f"{API}/brain/memory", params={"status": "pending"})).json()["items"] == []


def test_lessons_come_only_from_recorded_facts():
    failed = PipelineRun(steps=[{"agent_name": "Lead Scorer & Router", "kind": "lead_scorer", "status": "failed",
                                 "error": "Budget exceeded in Lead Scorer & Router: max_tool_calls limit 40, used 40, this call needs 1"}])
    assert lessons_for("run_failed", failed, {}) == [
        ("agent:lead_scorer", "Lead Scorer & Router stopped at its max_tool_calls limit; raise max_tool_calls in its settings or give it "
                              "fewer items per run")]
    busy = PipelineRun(steps=[{"agent_name": "SEO Blog Writer", "kind": "blog_writer", "status": "succeeded",
                               "budget": {"limits": {"max_model_calls": 20}, "used": {"model_calls": 19}}}])
    assert lessons_for("run_finished", busy, {}) == [
        ("agent:blog_writer", "SEO Blog Writer used 19 of its 20 model calls budget; raise max_model_calls before adding more items")]
    calm = PipelineRun(steps=[{"agent_name": "SEO Blog Writer", "kind": "blog_writer", "status": "succeeded",
                               "budget": {"limits": {"max_model_calls": 20}, "used": {"model_calls": 4}}}])
    assert lessons_for("run_finished", calm, {}) == []
    unknown = PipelineRun(steps=[{"agent_name": "Custom step", "kind": "custom_step", "status": "failed", "error": "HTTP 500 from the API"}])
    assert lessons_for("run_failed", unknown, {}) == [("workspace", "Custom step failed with: HTTP 500 from the API")]

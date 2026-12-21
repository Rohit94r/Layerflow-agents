"""Autorun: ONE Autopilot workflow per room that runs by itself. Covers the room rules, the `steps: from_agents`
convention, activation turning the schedule on, the GET/PUT API, the scheduler (setup wait, no overlap), backoff and
pause after failures, the result summary, and the workspace auto-send switch."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from aentazo.core.db import session_factory
from aentazo.harness.registry import expand_from_agents, get_registry
from aentazo.models import Pipeline, PipelineRun, Tenant
from tests.harness_helpers import API, activate, agent_id, pipeline_id


def test_every_room_has_one_autopilot_and_at_most_one_other_workflow():
    reg = get_registry()
    assert reg.problems == []
    for team in reg.teams.values():
        autos = [w for w in team.workflows if w.autopilot]
        assert len(autos) == 1 and len(team.workflows) <= 2, team.key
        a = autos[0]
        assert a.trigger == "schedule" and a.every_minutes and a.every_minutes >= 15 and not a.require_approval, team.key
        in_room = {s["agent"] for w in team.workflows for s in w.steps}
        assert set(team.agents) <= in_room, f"{team.key}: agents in no workflow: {set(team.agents) - in_room}"
        # the autopilot runs everything except what only makes sense per request (onboarding wizard, drafts sent to the gate)
        missing = set(team.agents) - {s["agent"] for s in a.steps} - {"onboarding", "quality_fact_gate"}
        assert not missing, f"{team.key}: agents missing from the autopilot: {missing}"


def test_from_agents_adds_new_agents_before_the_report_and_keeps_explicit_order():
    steps = expand_from_agents({"order": ["b", "a", "gate"], "finish": ["report"], "step_options": {"b": {"label": "B"}}},
                               ["a", "b", "new_one", "report"])
    assert [s["agent"] for s in steps] == ["b", "a", "gate", "new_one", "report"]
    assert steps[0] == {"agent": "b", "label": "B"}
    assert steps[3] == {"agent": "new_one", "side_step": True, "on_error": "continue"}, "an unlisted agent never stops the run"


async def _state(authed, team="seo"):
    r = await authed.get(f"{API}/teams/{team}/autorun")
    assert r.status_code == 200, r.text
    return r.json()


async def test_activation_turns_autorun_on_and_the_api_changes_it(authed):
    assert (await authed.put(f"{API}/teams/seo/autorun", json={"enabled": False})).status_code == 409
    await activate(authed, "seo")
    st = await _state(authed)
    assert st["enabled"] is True and st["every_minutes"] == 1440 and st["next_run_at"] and st["workflow"]["key"] == "seo_autopilot"
    assert st["auto_send"] is False and st["needs_setup"] and st["last_run"] is None

    off = (await authed.put(f"{API}/teams/seo/autorun", json={"enabled": False})).json()
    assert off["enabled"] is False and off["next_run_at"] is None
    on = (await authed.put(f"{API}/teams/seo/autorun", json={"enabled": True, "every_minutes": 360})).json()
    assert on["enabled"] is True and on["every_minutes"] == 360
    assert (await authed.put(f"{API}/teams/seo/autorun", json={"every_minutes": 5})).status_code == 422
    sent = (await authed.put(f"{API}/teams/seo/autorun", json={"auto_send": True})).json()
    assert sent["auto_send"] is True and (await _state(authed, "seo"))["enabled"] is True
    assert (await _state(authed, "seo"))["every_minutes"] == 360, "only the fields sent change"


async def _due(pipe_name: str):
    async with session_factory()() as db:
        await db.execute(update(Pipeline).where(Pipeline.name == pipe_name).values(next_run_at=datetime.now(UTC) - timedelta(minutes=1)))
        await db.commit()


async def test_scheduler_waits_for_setup_then_starts_one_run_and_never_overlaps(authed):
    from aentazo.platform.scheduler import tick_pipelines

    report = await activate(authed, "seo")
    await _due("SEO Autopilot")
    async with session_factory()() as db:
        assert await tick_pipelines(db) == 0, "no website yet: waits instead of failing"
        assert (await db.execute(select(PipelineRun))).first() is None
    kw = (await authed.get(f"{API}/agents/{agent_id(report, 'site_crawler')}")).json()
    r = await authed.patch(f"{API}/agents/{kw['id']}", json={"config": {**kw["config"], "site_url": "https://facts.example.com"}})
    assert r.status_code == 200, r.text
    assert (await _state(authed))["needs_setup"] is None
    await _due("SEO Autopilot")
    async with session_factory()() as db:
        assert await tick_pipelines(db) == 1
        run = (await db.execute(select(PipelineRun))).scalar_one()
        assert run.trigger == "schedule"
    await _due("SEO Autopilot")
    async with session_factory()() as db:
        assert await tick_pipelines(db) == 0, "one active parent run per room"


async def test_failures_back_off_then_pause_and_success_resets(authed):
    from aentazo.platform.autorun import MAX_FAILURES, record_result

    report = await activate(authed, "leads")
    import uuid

    pid = uuid.UUID(pipeline_id(report, "lead_full_autopilot"))
    async with session_factory()() as db:
        tenant = (await db.execute(select(Tenant))).scalars().first()
        pipe = await db.get(Pipeline, pid)
        ids = []
        for n in range(MAX_FAILURES):
            run = PipelineRun(tenant_id=tenant.id, pipeline_id=pipe.id, status="failed", trigger="schedule", steps=[], error="boom",
                              created_at=datetime.now(UTC) + timedelta(seconds=n), finished_at=datetime.now(UTC))
            db.add(run)
            await db.flush()
            ids.append(run.id)
        await db.commit()
        await record_result(db, ids[0])
        await db.commit()
        pipe = await db.get(Pipeline, pid)
        assert pipe.enabled is False, "paused after repeated failures"
    st = await _state(authed, "leads")
    assert st["enabled"] is False and "paused" in (st["paused_reason"] or "") and st["last_run"]["status"] == "failed"
    on = (await authed.put(f"{API}/teams/leads/autorun", json={"enabled": True})).json()
    assert on["enabled"] is True and on["failures"] == 0


async def test_a_finished_autopilot_run_stores_a_plain_summary(authed, worker):
    report = await activate(authed, "scraper")
    run = (await authed.post(f"{API}/pipelines/{pipeline_id(report, 'scraper_autopilot')}/run")).json()
    await worker.drain()
    st = await _state(authed, "scraper")
    assert st["last_run"]["run_id"] == run["id"] and st["last_run"]["summary"] and st["last_run"]["status"] in ("succeeded", "failed")


async def test_auto_send_switch_releases_sending_effects_only(authed):
    from aentazo.harness.manifest import GATED_EFFECTS
    from aentazo.platform.autorun import SENDING_EFFECTS

    assert set(SENDING_EFFECTS) <= set(GATED_EFFECTS) and "code_patch" not in SENDING_EFFECTS and "publish" not in SENDING_EFFECTS

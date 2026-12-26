"""Harness API: the registry, teams (rooms), live room state, agent detail, keyword map, leads and onboarding.

Every response is built from real rows (agents, pipelines, runs, execution events, dataset records). Nothing is
simulated: a room shows what its last real run did, or that nothing has run yet. Wire format = apps/web/lib/aentazo-types.ts."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.api.common import owned
from aentazo.core.audit import audit
from aentazo.core.db import utcnow
from aentazo.core.deps import Principal, current_principal, get_db, require
from aentazo.core.errors import ApiError, not_found
from aentazo.harness.install import TeamNotFound, activate_team, activated_teams, agents_needed
from aentazo.harness.registry import SELF, Registry, Team, get_registry
from aentazo.models import (
    Agent,
    AgentVersion,
    Dataset,
    DatasetRecord,
    Pipeline,
    PipelineRun,
    Tenant,
    WorkspaceAsset,
)
from aentazo.platform import stats as st
from aentazo.platform.catalog import AGENT_KINDS, ConfigError, validate_config
from aentazo.platform.serializers import agent_out, iso, run_out, webhook_url

router = APIRouter(tags=["teams"])
ACTIVE = ("queued", "running", "awaiting_approval")


class ActivateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    overrides: dict[str, dict[str, Any]] = Field(default_factory=dict)


class DiscoverBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(min_length=4, max_length=500)


class ApplyBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    website: str = Field(min_length=4, max_length=500)
    cities: list[str] = Field(default_factory=list, max_length=200)
    courses: list[str] = Field(default_factory=list, max_length=100)
    seed_templates: list[str] = Field(default_factory=list, max_length=100)
    feeds: list[str] = Field(default_factory=list, max_length=50)
    teams: list[str] = Field(default_factory=lambda: ["seo"], max_length=10)
    room: str | None = Field(default=None, max_length=20)  # the wizard that sent this ("seo" | "leads"); "leads" alone selects the leads room only
    profile: dict[str, Any] | None = None  # the business profile from discovery (what the business is, which features fit)
    answers: dict[str, Any] | None = None  # the onboarding questionnaire (product types, customers, goals, cities, tone, …)


# questionnaire key → (type, max length of a text value). Lists hold up to 30 short strings.
ANSWER_KEYS: dict[str, tuple[type, int]] = {
    # 1. business overview
    "business_name": (str, 120), "description": (str, 3000), "services": (list, 0), "usp": (str, 600),
    "product_types": (list, 0),
    # 2. target persona
    "ideal_customer": (str, 1000), "industries": (list, 0), "job_titles": (list, 0), "business_type": (str, 40),
    "pain_points": (str, 1000), "audiences": (list, 0),
    # 3. SEO & location
    "primary_keywords": (list, 0), "secondary_keywords": (list, 0), "avoid_keywords": (list, 0), "cities": (list, 0),
    "markets": (list, 0), "competitors": (list, 0), "goals": (list, 0),
    # 5. categories & content
    "categories": (list, 0), "tone": (str, 40), "content_length": (str, 40), "avoid": (list, 0), "ctas": (list, 0),
    # 6. publishing
    "publish_frequency": (str, 40), "posts_per_period": (int, 0), "posts_per_week": (int, 0), "approve_publish": (bool, 0),
    "platform": (str, 40), "languages": (list, 0), "internal_links": (list, 0), "connections_skipped": (list, 0),
    "notes": (str, 1000),
    # Lead Generation onboarding (namespaced; only mapped onto agents when the leads room is selected)
    "lead_icp_industries": (list, 0), "lead_business_models": (list, 0), "lead_decision_roles": (list, 0),
    "lead_start_urls": (list, 0), "lead_search_queries": (list, 0), "lead_maps_queries": (list, 0), "lead_region": (str, 40),
    "lead_budget_threshold": (float, 0), "lead_high_intent_sources": (list, 0), "lead_max_timeline_days": (float, 0),
    "lead_owners": (list, 0), "lead_default_owner": (str, 160), "lead_crm_min_category": (str, 20),
    "lead_sender_name": (str, 120), "lead_sender_email": (str, 160), "lead_sender_company": (str, 120),
    "lead_tone": (str, 40), "lead_cta": (str, 160), "lead_offer": (str, 1000),
    "lead_approve_crm_push": (bool, 0), "lead_approve_notify": (bool, 0), "lead_approve_outreach": (bool, 0),
    "lead_weekly_intel": (bool, 0),
}
LEAD_ANSWER_KEYS = frozenset(k for k in ANSWER_KEYS if k.startswith("lead_"))
FREQUENCY_PER_WEEK = {"daily": 7.0, "3x a week": 3.0, "twice a week": 2.0, "weekly": 1.0, "every two weeks": 0.5, "monthly": 0.25}


def clean_answers(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Known questionnaire keys only, typed and capped (lists of short strings, short text)."""
    out: dict[str, Any] = {}
    for key, (kind, cap) in ANSWER_KEYS.items():
        v = (raw or {}).get(key)
        if v in (None, "", []):
            continue
        if kind is list:
            items = v if isinstance(v, list) else str(v).replace(",", "\n").splitlines()
            vals = [str(x).strip()[:120] for x in items if str(x).strip()]
            if vals:
                out[key] = list(dict.fromkeys(vals))[:30]
        elif kind is str:
            text = str(v).strip()[:cap]
            if text:
                out[key] = text
        elif kind is int:
            try:
                out[key] = max(0, min(50, int(v)))
            except (TypeError, ValueError):
                continue
        elif kind is bool:
            if key.startswith("lead_") and not isinstance(v, bool):
                out[key] = str(v).strip().lower() in ("1", "true", "yes", "on")
            else:
                out[key] = bool(v)
        elif kind is float:
            try:
                num = float(v)
            except (TypeError, ValueError):
                continue
            if num == num and 0 <= num <= 1_000_000_000:  # not NaN
                out[key] = int(num) if num == int(num) else round(num, 2)
    # "2 per week" / "1 per day": one number for the schedule (blogs per week)
    freq = str(out.get("publish_frequency") or "").lower()
    if freq in FREQUENCY_PER_WEEK and out.get("posts_per_period"):
        out["posts_per_week"] = max(1, min(50, round(out["posts_per_period"] * FREQUENCY_PER_WEEK[freq])))
    return out


def word_range(text: str) -> tuple[int, int] | None:
    """'1,200 – 1,500 words' → (1200, 1500)."""
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text or "")]
    nums = [n for n in nums if 100 <= n <= 8000]
    if len(nums) >= 2 and nums[0] < nums[1]:
        return nums[0], nums[1]
    if len(nums) == 1:
        return nums[0], int(nums[0] * 1.4)
    return None


# ---------------------------------------------------------------- helpers
def _team_kinds(reg: Registry, team: Team) -> set[str]:
    return set(agents_needed(reg, team))


def _run_kinds(run: PipelineRun) -> set[str]:
    return {str(s.get("kind")) for s in run.steps or [] if s.get("kind")}


async def _agents_by_kind(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Agent]:
    out: dict[str, Agent] = {}
    for a in (await db.execute(select(Agent).where(Agent.tenant_id == tenant_id).order_by(Agent.created_at))).scalars():
        out.setdefault(a.kind, a)
    return out


async def _recent_runs(db: AsyncSession, tenant_id: uuid.UUID, limit: int = 300) -> list[PipelineRun]:
    since = utcnow() - timedelta(days=30)
    return list((await db.execute(select(PipelineRun).where(PipelineRun.tenant_id == tenant_id, PipelineRun.created_at >= since)
                                  .order_by(PipelineRun.created_at.desc()).limit(limit))).scalars())


async def _names(db: AsyncSession, tenant_id: uuid.UUID) -> dict[Any, str]:
    names: dict[Any, str] = dict((await db.execute(select(Pipeline.id, Pipeline.name).where(Pipeline.tenant_id == tenant_id))).all())
    names.update(dict((await db.execute(select(Agent.id, Agent.name).where(Agent.tenant_id == tenant_id))).all()))
    return names


def _run_lite(run: PipelineRun | None, names: dict[Any, str] | None = None) -> dict[str, Any] | None:
    if run is None:
        return None
    out = {"id": str(run.id), "status": run.status, "created_at": iso(run.created_at)}
    if names is not None:
        out["name"] = names.get(run.pipeline_id or run.agent_id, "Run")
    return out


def _agent_status(key: str, agent: Agent | None, runs: list[PipelineRun]) -> tuple[str, PipelineRun | None]:
    """Live status of one primary agent from the step records of recent runs (newest first)."""
    if agent is None:
        return "not_installed", None
    aid = str(agent.id)
    last: PipelineRun | None = None
    for run in runs:
        steps = [s for s in run.steps or [] if s.get("agent_id") == aid]
        if not steps:
            continue
        last = last or run
        if run.status == "running" and any(s.get("status") == "running" for s in steps):
            return "running", run
        if run.status == "awaiting_approval" and run.resume_step is not None:
            paused = (run.steps or [])[run.resume_step] if run.resume_step < len(run.steps or []) else {}
            if paused.get("agent_id") == aid:
                return "awaiting_approval", run
    if last is None:
        return "idle", None
    step = next((s for s in last.steps or [] if s.get("agent_id") == aid), {})
    status = step.get("status")
    return ("failed" if status == "failed" else "succeeded" if status == "succeeded" else "idle"), last


def _enabled_steps(reg: Registry, key: str, agent: Agent | None) -> int:
    from aentazo.harness.teams import plan_for

    m = reg.get(key)
    if m is None:
        return 0
    cfg = dict(agent.config or {}) if agent is not None else {}
    return sum(1 for _, _, on in plan_for(m, cfg) if on)


async def _team_summary(db: AsyncSession, reg: Registry, team: Team, tenant: Tenant, agents: dict[str, Agent],
                        pipes: dict[str, Pipeline], runs: list[PipelineRun], names: dict[Any, str]) -> dict[str, Any]:
    kinds = _team_kinds(reg, team)
    pipe_ids = {pipes[w.name].id for w in team.workflows if w.name in pipes}
    team_runs = [r for r in runs if r.pipeline_id in pipe_ids or (_run_kinds(r) & kinds)]
    agent_rows = []
    for key in team.agents:
        m = reg.get(key)
        if m is None:
            continue
        a = agents.get(key)
        status, last = _agent_status(key, a, runs)
        agent_rows.append({
            "key": key, "name": m.name, "plain_language": m.plain_language, "doing": m.doing, "avatar": m.avatar.as_dict(),
            "agent_id": str(a.id) if a else None, "status": status, "version": a.version if a else None, "model": a.model if a else None,
            "last_run_at": iso(last.created_at) if last else None, "last_run_status": last.status if last else None,
            "steps": _enabled_steps(reg, key, a),
        })
    workflows = []
    for w in team.workflows:
        p = pipes.get(w.name)
        last = next((r for r in runs if p is not None and r.pipeline_id == p.id), None)
        workflows.append({"key": w.key, "name": w.name, "description": w.description, "trigger": p.trigger_type if p else w.trigger,
                          "every_minutes": p.every_minutes if p else w.every_minutes, "next_run_at": iso(p.next_run_at) if p else None,
                          "autopilot": bool(p and p.enabled and p.trigger_type in ("schedule", "continuous")),
                          "is_autopilot": w.autopilot, "pipeline_id": str(p.id) if p else None, "enabled": p.enabled if p else None,
                          "webhook_url": webhook_url(p) if p is not None else None, "last_run": _run_lite(last)})
    week = utcnow() - timedelta(days=7)
    return {
        "key": team.key, "name": team.name, "order": team.order, "tagline": team.tagline, "description": team.description,
        "color": team.color, "icon": team.icon, "activated": team.key in activated_teams(tenant) or all(k in agents for k in team.agents),
        "agents": agent_rows, "workflows": workflows, "autorun": await _autorun_block(db, tenant, team),
        "live": {"running": sum(1 for r in team_runs if r.status in ("queued", "running")),
                 "awaiting_approval": sum(1 for r in team_runs if r.status == "awaiting_approval"),
                 "runs_7d": sum(1 for r in team_runs if r.created_at and r.created_at >= week),
                 "last_run": _run_lite(team_runs[0], names) if team_runs else None},
    }


async def _autorun_block(db: AsyncSession, tenant: Tenant, team: Team) -> dict[str, Any]:
    from aentazo.platform.autorun import room_out

    return await room_out(db, tenant, team)


async def _context(db: AsyncSession, tenant_id: uuid.UUID):
    tenant = await db.get(Tenant, tenant_id)
    agents = await _agents_by_kind(db, tenant_id)
    pipes = {p.name: p for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == tenant_id))).scalars()}
    runs = await _recent_runs(db, tenant_id)
    return tenant, agents, pipes, runs, await _names(db, tenant_id)


def _team_or_404(reg: Registry, key: str) -> Team:
    team = reg.teams.get(key)
    if team is None:
        raise not_found("team")
    return team


# ---------------------------------------------------------------- registry
@router.get("/registry")
async def registry(_: Principal = Depends(current_principal)):
    return get_registry().out()


@router.get("/registry/agents/{key}")
async def registry_agent(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    from aentazo.api.agents import live_map

    reg = get_registry()
    m = reg.get(key)
    if m is None:
        raise not_found("agent definition")
    composition = reg.composition_of(key) if m.is_primary else ()
    subs = {s.use: reg.get(s.use).out() for s in composition if s.use != SELF and reg.get(s.use) is not None}  # type: ignore[union-attr]
    agent_row = None
    if m.is_primary:
        a = (await _agents_by_kind(db, principal.tenant_id)).get(key)
        if a is not None:
            stats = (await st.agent_stats(db, principal.tenant_id)).get(str(a.id))
            agent_row = agent_out(a, stats, (await live_map(db, principal.tenant_id)).get(str(a.id)))
    info = AGENT_KINDS.get(key)
    schema = info.config_schema if (m.is_primary and info is not None) else [dict(f) for f in m.config]
    prompt_keys = [x.prompt_key for x in [m, *(reg.get(k) for k in subs)] if x is not None and x.system_prompt]
    team = reg.teams.get(m.team)
    return {"manifest": m.out(), "team": team.out() if team else None, "composition": [s.out() for s in composition], "subagents": subs,
            "agent": agent_row, "config_schema": schema, "prompt_keys": list(dict.fromkeys(prompt_keys))}


# ---------------------------------------------------------------- teams
@router.get("/teams")
async def list_teams(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    reg = get_registry()
    tenant, agents, pipes, runs, names = await _context(db, principal.tenant_id)
    return {"items": [await _team_summary(db, reg, t, tenant, agents, pipes, runs, names) for t in reg.ordered_teams()]}


@router.get("/teams/{key}")
async def get_team(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    reg = get_registry()
    team = _team_or_404(reg, key)
    tenant, agents, pipes, runs, names = await _context(db, principal.tenant_id)
    out = await _team_summary(db, reg, team, tenant, agents, pipes, runs, names)
    manifests: dict[str, Any] = {}
    for k in team.agents:
        m = reg.get(k)
        if m is None:
            continue
        manifests[k] = m.out()
        for s in reg.composition_of(k):
            sub = reg.get(s.use) if s.use != SELF else None
            if sub is not None:
                manifests[sub.key] = sub.out()
    by_slug = {d.slug: d for d in (await db.execute(select(Dataset).where(Dataset.tenant_id == principal.tenant_id))).scalars()}
    datasets = []
    for spec in team.datasets:
        ds = by_slug.get(spec["slug"])
        n = 0
        if ds is not None:
            n = int((await db.execute(select(func.count()).select_from(DatasetRecord).where(DatasetRecord.dataset_id == ds.id))).scalar_one())
        datasets.append({"slug": spec["slug"], "name": spec.get("name") or spec["slug"], "id": str(ds.id) if ds else None, "records": n})
    return {**out, "compositions": {k: [s.out() for s in reg.composition_of(k)] for k in team.agents}, "manifests": manifests,
            "datasets": datasets}


@router.post("/teams/{key}/activate")
async def activate(key: str, body: ActivateBody | None = Body(default=None), principal: Principal = Depends(require("agents.manage")),
                   db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    try:
        report = await activate_team(db, tenant, key, user_id=principal.user.id, overrides=(body.overrides if body else None) or None)
    except TeamNotFound as exc:
        raise not_found("team") from exc
    except ConfigError as exc:
        raise ApiError(422, "invalid_config", "Team settings are invalid", exc.problems) from exc
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="team.activated", entity="team", entity_id=key,
          detail={"message": f"Team {key} activated: {sum(1 for a in report['agents'] if a['created'])} agent(s), "
                             f"{sum(1 for p in report['pipelines'] if p['created'])} workflow(s) created"})
    await db.commit()
    return report


@router.get("/teams/{key}/live")
async def team_live(key: str, run_id: str | None = None, agent: str | None = None, principal: Principal = Depends(current_principal),
                    db: AsyncSession = Depends(get_db)):
    """The run a room should show: the given run, else the newest active run of the room (or of one agent), else the
    newest finished one. Plus that run's last 80 execution events, oldest first."""
    from aentazo.api.agents import events_query

    reg = get_registry()
    team = _team_or_404(reg, key)
    names = await _names(db, principal.tenant_id)
    run: PipelineRun | None = None
    if run_id:
        run = await owned(db, PipelineRun, run_id, principal.tenant_id, "run")
    else:
        kinds = {agent} if agent else _team_kinds(reg, team)
        pipe_names = {w.name for w in team.workflows}
        pipe_ids = {p.id for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == principal.tenant_id))).scalars()
                    if p.name in pipe_names} if not agent else set()
        candidates = [r for r in (await db.execute(select(PipelineRun).where(PipelineRun.tenant_id == principal.tenant_id)
                                                   .order_by(PipelineRun.created_at.desc()).limit(60))).scalars()
                      if (_run_kinds(r) & kinds) or r.pipeline_id in pipe_ids]
        run = next((r for r in candidates if r.status in ACTIVE), None) or (candidates[0] if candidates else None)
    if run is None:
        return {"team": key, "run": None, "events": [], "pending_approval": False}
    events = await events_query(db, principal.tenant_id, after=None, limit=80, run_id=run.id)
    out = run_out(run, names.get(run.pipeline_id or run.agent_id, "Run"))
    for row, raw in zip(out["steps"], run.steps or [], strict=False):
        if raw.get("status") in ("succeeded", "failed", "awaiting_approval"):
            row["result"] = step_result(raw)
    return {"team": key, "run": out, "events": events, "pending_approval": run.status == "awaiting_approval"}


# ---------------------------------------------------------------- keyword map + leads
async def _dataset_for(db: AsyncSession, tenant_id: uuid.UUID, agent_kind: str, config_key: str, slug: str) -> Dataset | None:
    """The dataset an agent is configured to use, else the team default by slug."""
    a = (await _agents_by_kind(db, tenant_id)).get(agent_kind)
    ds_id = (a.config or {}).get(config_key) if a is not None else None
    if ds_id:
        try:
            ds = await db.get(Dataset, uuid.UUID(str(ds_id)))
        except ValueError:
            ds = None
        if ds is not None and ds.tenant_id == tenant_id:
            return ds
    return (await db.execute(select(Dataset).where(Dataset.tenant_id == tenant_id, Dataset.slug == slug))).scalar_one_or_none()


async def _records(db: AsyncSession, ds: Dataset | None, limit: int) -> list[dict[str, Any]]:
    if ds is None:
        return []
    rows = (await db.execute(select(DatasetRecord).where(DatasetRecord.dataset_id == ds.id).order_by(DatasetRecord.updated_at.desc())
                             .limit(limit))).scalars()
    return [{**(r.data or {}), "_source_url": r.source_url} for r in rows]


def _list(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v]
    if isinstance(v, str) and v:
        return [x.strip() for x in v.split(",") if x.strip()]
    return []


@router.get("/keyword-map")
async def keyword_map(limit: int = Query(2000, ge=1, le=10000), principal: Principal = Depends(current_principal),
                      db: AsyncSession = Depends(get_db)):
    kw_ds = await _dataset_for(db, principal.tenant_id, "keyword_locale", "keyword_map_dataset", "seo-keyword-map")
    plan_ds = await _dataset_for(db, principal.tenant_id, "keyword_locale", "page_plan_dataset", "seo-page-plan")
    items = [{"keyword": r.get("keyword"), "city": r.get("city"), "course": r.get("course"), "intent": r.get("intent"),
              "cluster_id": r.get("cluster_id"), "target_url": r.get("target_url"), "priority": r.get("priority"),
              "source": r.get("source"), "needs_data": r.get("needs_data")} for r in await _records(db, kw_ds, limit)]
    plan = [{"cluster_id": r.get("cluster_id"), "primary_keyword": r.get("primary_keyword"), "city": r.get("city"),
             "course": r.get("course"), "target_url": r.get("target_url"), "page_type": r.get("page_type"),
             "keywords": _list(r.get("keywords")), "priority": r.get("priority"), "needs_data": r.get("needs_data"),
             "local_fields": _list(r.get("local_fields")), "missing_fields": _list(r.get("missing_fields")),
             "canonical": r.get("canonical"), "parent_url": r.get("parent_url")} for r in await _records(db, plan_ds, limit)]
    items.sort(key=lambda r: (-(r["priority"] or 0), str(r["keyword"])))
    plan.sort(key=lambda r: (bool(r["needs_data"]), -(r["priority"] or 0), str(r["cluster_id"])))
    intents: dict[str, int] = {}
    for r in items:
        if r["intent"]:
            intents[str(r["intent"])] = intents.get(str(r["intent"]), 0) + 1
    return {"dataset_id": str(kw_ds.id) if kw_ds else None, "page_plan_dataset_id": str(plan_ds.id) if plan_ds else None,
            "items": items, "page_plan": plan,
            "stats": {"keywords": len(items), "clusters": len(plan), "needs_data": sum(1 for p in plan if p["needs_data"]),
                      "cities": len({r["city"] for r in items if r["city"]}), "intents": intents}}


@router.get("/leads")
async def leads(limit: int = Query(1000, ge=1, le=10000), principal: Principal = Depends(current_principal),
                db: AsyncSession = Depends(get_db)):
    ds = await _dataset_for(db, principal.tenant_id, "lead_scorer", "leads_dataset", "leads")
    fields = ("lead_id", "name", "company", "email", "phone", "city", "course", "budget", "timeline_days", "source", "source_url",
              "captured_at", "score", "category", "owner", "reason", "status", "crm_status", "email_status", "evidence")
    items = []
    for r in await _records(db, ds, limit):
        row = {k: r.get(k) for k in fields}
        row["source_url"] = row["source_url"] or r.get("_source_url")
        row["score_breakdown"] = _list(r.get("score_breakdown"))
        items.append(row)
    items.sort(key=lambda r: (-(r["score"] if isinstance(r["score"], int | float) else -1), str(r["lead_id"])))
    cat = [str(r.get("category") or "").lower() for r in items]
    return {"dataset_id": str(ds.id) if ds else None, "items": items,
            "stats": {"total": len(items), "hot": cat.count("hot"), "warm": cat.count("warm"), "cold": cat.count("cold")}}


# ---------------------------------------------------------------- onboarding
def _clean_url(url: str) -> str:
    u = url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    parts = urlsplit(u)
    if not parts.hostname or "." not in parts.hostname:
        raise ApiError(422, "invalid_url", "Enter the website address, e.g. https://www.example.com")
    return f"{parts.scheme}://{parts.netloc}".rstrip("/")


async def _discover(db: AsyncSession, tenant: Tenant, url: str) -> dict[str, Any]:
    """Run the Client Onboarding agent once on the website (a dry run: nothing is saved)."""
    from aentazo.platform.runtime import run_agent_inline

    if "onboarding" not in AGENT_KINDS:
        raise ApiError(503, "agent_unavailable", "The onboarding agent is not registered on this server")
    agent = (await _agents_by_kind(db, tenant.id)).get("onboarding")
    if agent is None:
        info = AGENT_KINDS["onboarding"]
        # Transient (never added to the session): the onboarding dry run needs no saved agent.
        agent = Agent(id=uuid.uuid4(), tenant_id=tenant.id, name=info.name, kind="onboarding", description=info.description,
                      config=validate_config("onboarding", {}, require=False), model=info.default_model or "fast", enabled=True,
                      status="active", source="package", tools=get_registry().tools_for("onboarding"), limits={})
    keys = {f["key"] for f in AGENT_KINDS["onboarding"].config_schema}
    override = {k: v for k, v in {"site_url": url, "max_pages": 12}.items() if k in keys}
    result = await run_agent_inline(tenant, agent, input={"url": url, "text": ""}, config_override=override or None)
    proposal = None
    for it in result.get("items") or []:
        p = (it.get("data") or {}).get("proposal")
        if isinstance(p, dict):
            proposal = p
            break
    error = result.get("error")
    if proposal is None and not error:
        error = "The onboarding agent read the site but produced no proposal"
    return {"ok": proposal is not None, "error": error, "proposal": proposal, "logs": result.get("logs") or []}


@router.post("/onboarding/discover")
async def onboarding_discover(body: DiscoverBody, principal: Principal = Depends(require("agents.manage")),
                              db: AsyncSession = Depends(get_db)):
    """Run the Client Onboarding agent once on the website (a dry run: nothing is saved). It proposes only what it
    found on the site, each value with the page it came from."""
    tenant = await db.get(Tenant, principal.tenant_id)
    return await _discover(db, tenant, _clean_url(body.url))


SEO_ONBOARDING_KEYS = {
    "keyword_locale": ("cities", "courses", "seed_templates", "site_url"),
    "site_crawler": ("site_url",),
    "internal_linking": ("site_url",),
    "topic_finder": ("feeds",),
    "blog_writer": ("site_url",),
    "seo_applier": ("site_url",),
    "lead_scorer": ("service_cities", "active_courses"),
}


# questionnaire answer → (agent kind, setting). Values that do not fit a setting's options are dropped by validation.
ANSWER_TARGETS = {
    "cities": (("geo_location", "target_cities"),),
    "competitors": (("competitor_watch", "competitor_sites"), ("keyword_locale", "competitor_urls")),
    "approve_publish": (("publisher_verifier", "approve_publish"),),
    "services": (("geo_location", "service_name"),),
    "business_name": (("blog_writer", "brand_name"), ("seo_applier", "brand_name"), ("schema_agent", "brand_name")),
    "primary_keywords": (("seo_applier", "primary_keywords"),),
}
TONES = {"professional", "conversational", "authoritative", "friendly", "neutral"}
LANGUAGE_CODES = {"english": "en", "hindi": "hi", "marathi": "mr", "spanish": "es", "french": "fr", "german": "de",
                  "portuguese": "pt", "arabic": "ar", "italian": "it", "dutch": "nl", "japanese": "ja", "tamil": "ta",
                  "telugu": "te", "bengali": "bn", "gujarati": "gu", "kannada": "kn"}


def _has(kind: str, setting: str) -> bool:
    info = AGENT_KINDS.get(kind)
    return info is not None and setting in {f["key"] for f in info.config_schema}


def _answer_overrides(answers: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    def put(kind: str, setting: str, value: Any) -> None:
        if _has(kind, setting) and value not in (None, "", []):
            out.setdefault(kind, {})[setting] = value

    if not answers.get("services") and answers.get("product_types"):
        answers = {**answers, "services": answers["product_types"][:1]}
    for key, targets in ANSWER_TARGETS.items():
        if key not in answers:
            continue
        for kind, setting in targets:
            value = answers[key]
            if setting == "service_name":
                value = value[0] if isinstance(value, list) and value else value
            put(kind, setting, value)
    # words never to use: content restrictions + keywords to avoid
    banned = list(dict.fromkeys([*answers.get("avoid", []), *answers.get("avoid_keywords", [])]))[:30]
    for kind in ("blog_writer", "quality_fact_gate"):
        put(kind, "banned_phrases", banned)
    tone = str(answers.get("tone") or "").lower()
    if tone in TONES:
        put("blog_writer", "tone", tone)
    audience = answers.get("ideal_customer") or ", ".join(answers.get("audiences", [])[:4])
    if answers.get("job_titles") and not answers.get("ideal_customer"):
        audience = ", ".join([*answers.get("audiences", [])[:3], *answers["job_titles"][:3]])
    put("blog_writer", "audience", str(audience)[:200])
    if answers.get("posts_per_week"):
        put("topic_finder", "topics_per_run", max(1, min(10, int(answers["posts_per_week"]))))
    words = word_range(str(answers.get("content_length") or ""))
    if words:
        lo, hi = max(300, words[0]), min(8000, max(words[1], words[0] + 200))
        put("blog_writer", "min_words", lo)
        put("blog_writer", "max_words", hi)
        put("quality_fact_gate", "min_words", max(150, int(lo * 0.8)))
        put("quality_fact_gate", "max_words", min(8000, int(hi * 1.3)))
    keywords = list(dict.fromkeys([*answers.get("primary_keywords", []), *answers.get("secondary_keywords", [])]))[:10]
    put("topic_finder", "search_queries", keywords)
    langs = answers.get("languages") or []
    code = LANGUAGE_CODES.get(str(langs[0]).lower()) if langs else None
    if code:
        put("topic_finder", "language", code)
        put("keyword_locale", "language", code)
    return out


# Lead Generation answer -> (agent kind, setting). Applied only when the leads room is selected; a setting an agent
# does not (yet) declare is skipped, a value outside a select/multiselect's options is dropped.
LEAD_ANSWER_TARGETS: dict[str, tuple[tuple[str, str], ...]] = {
    "lead_start_urls": (("lead_finder", "start_urls"), ("lead_source_scout", "start_urls")),
    "lead_search_queries": (("lead_finder", "search_queries"), ("lead_source_scout", "search_queries")),
    "lead_maps_queries": (("lead_maps_finder", "maps_queries"), ("lead_source_scout", "maps_queries")),
    "lead_region": (("lead_finder", "region"), ("lead_source_scout", "region"), ("lead_enricher", "region"),
                    ("lead_enricher", "default_country")),
    "lead_icp_industries": (("lead_scorer", "icp_industries"),),
    "lead_business_models": (("lead_scorer", "icp_business_models"),),
    "lead_decision_roles": (("lead_scorer", "decision_roles"),),
    "lead_budget_threshold": (("lead_scorer", "budget_threshold"),),
    "lead_high_intent_sources": (("lead_scorer", "high_intent_sources"),),
    "lead_max_timeline_days": (("lead_scorer", "max_timeline_days"),),
    "lead_owners": (("lead_scorer", "owners"),),
    "lead_default_owner": (("lead_scorer", "default_owner"),),
    "lead_crm_min_category": (("lead_scorer", "crm_min_category"),),
    "lead_sender_name": (("outreach_composer", "sender_name"), ("lead_follow_up", "sender_name")),
    "lead_sender_email": (("outreach_composer", "sender_email"), ("lead_follow_up", "sender_email")),
    "lead_sender_company": (("outreach_composer", "sender_company"), ("lead_follow_up", "sender_company")),
    "lead_tone": (("outreach_composer", "tone"), ("lead_follow_up", "tone")),
    "lead_cta": (("outreach_composer", "cta"), ("lead_follow_up", "cta")),
    "lead_offer": (("outreach_composer", "offer"), ("lead_follow_up", "offer")),
    "lead_approve_crm_push": (("lead_scorer", "approve_crm_push"),),
    "lead_approve_notify": (("lead_scorer", "approve_notify"), ("outreach_composer", "approve_notify")),
    "lead_approve_outreach": (("outreach_composer", "approve_outreach"), ("lead_follow_up", "approve_outreach")),
}


def _lead_overrides(answers: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, targets in LEAD_ANSWER_TARGETS.items():
        if key not in answers:
            continue
        for kind, setting in targets:
            info = AGENT_KINDS.get(kind)
            field = next((f for f in info.config_schema if f["key"] == setting), None) if info else None
            if field is None:
                continue  # that agent (or setting) is not registered: skipped gracefully
            value = answers[key]
            options = [o["value"] if isinstance(o, dict) else o for o in field.get("options") or []]
            if field.get("type") == "select" and options and value not in options:
                continue
            if field.get("type") == "multiselect" and options:
                value = [v for v in value if v in options] if isinstance(value, list) else []
            if field.get("type") == "string_list" and not isinstance(value, list):
                value = [value]
            if value in (None, "", []):
                continue
            out.setdefault(kind, {})[setting] = value
    return out


def _onboarding_overrides(body: ApplyBody, website: str) -> dict[str, dict[str, Any]]:
    values = {"cities": body.cities, "courses": body.courses, "seed_templates": body.seed_templates, "site_url": website,
              "feeds": body.feeds, "service_cities": body.cities, "active_courses": body.courses}
    out: dict[str, dict[str, Any]] = {}
    for kind, cfg in _answer_overrides(clean_answers(body.answers)).items():
        out[kind] = dict(cfg)
    for kind, keys in SEO_ONBOARDING_KEYS.items():
        info = AGENT_KINDS.get(kind)
        if info is None:
            continue
        schema = {f["key"] for f in info.config_schema}
        cfg = {k: values[k] for k in keys if k in schema and values.get(k) not in (None, "", [])}
        if cfg:
            out[kind] = {**out.get(kind, {}), **cfg}
    if "leads" in body.teams:
        lead_answers = clean_answers(body.answers)
        for kind, cfg in _lead_overrides(lead_answers).items():
            out[kind] = {**out.get(kind, {}), **cfg}
        if not body.cities and lead_answers.get("cities") and _has("lead_scorer", "service_cities"):  # cities served
            out["lead_scorer"] = {**out.get("lead_scorer", {}), "service_cities": lead_answers["cities"]}
    return out


@router.post("/onboarding/apply")
async def onboarding_apply(body: ApplyBody, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    """Save the reviewed proposal: the workspace website, then activate the chosen rooms with those settings. Agents
    that already exist get the settings as a new config version (reversible from the agent's history)."""
    reg = get_registry()
    if body.room == "leads" and "teams" not in body.model_fields_set:
        body.teams = ["leads"]  # the Lead Generation wizard selects its own room only
    website = _clean_url(body.website)
    tenant = await db.get(Tenant, principal.tenant_id)
    tenant.website = tenant.website or website
    tenant.domain = tenant.domain or urlsplit(website).hostname
    overrides = _onboarding_overrides(body, website)
    answers = clean_answers(body.answers)
    saved_answers = dict(((tenant.settings or {}).get("onboarding") or {}).get("answers") or {})
    leads_only = set(body.teams) == {"leads"}
    carried = {k: v for k, v in saved_answers.items()
               if (k in LEAD_ANSWER_KEYS and "leads" not in body.teams) or (k not in LEAD_ANSWER_KEYS and leads_only)}
    answers_to_save = {**carried, **answers}  # another room's saved answers are kept, never overwritten
    if isinstance(body.profile, dict) and body.profile.get("site_type"):
        save_profile(tenant, {**body.profile, **({"answers": answers_to_save} if answers_to_save else {})})
    elif answers:
        current = dict((tenant.settings or {}).get("business_profile") or {})
        save_profile(tenant, {**current, "answers": answers_to_save, "website": current.get("website") or website})
    if answers or body.answers is not None:
        from datetime import UTC, datetime

        settings = dict(tenant.settings or {})
        before = dict(settings.get("onboarding") or {})
        rooms = list(dict.fromkeys([*(before.get("rooms") or []), *body.teams])) if leads_only else list(dict.fromkeys(body.teams))
        settings["onboarding"] = {"answers": answers_to_save, "rooms": rooms, "website": before.get("website") if leads_only and before.get("website") else website,
                                  "completed_at": datetime.now(UTC).isoformat(),
                                  "completed": {**(before.get("completed") or {}), **{t: datetime.now(UTC).isoformat() for t in body.teams}}}
        if "seo" in body.teams or "leads" not in body.teams:
            settings.pop("onboarding_draft", None)
        if "leads" in body.teams:
            settings.pop("onboarding_draft_leads", None)
        tenant.settings = settings
    await sync_assets(db, tenant)
    reports = []
    for key in dict.fromkeys(body.teams):
        if key not in reg.teams:
            raise ApiError(422, "unknown_team", f"Unknown room '{key}'")
        try:
            report = await activate_team(db, tenant, key, user_id=principal.user.id, overrides=overrides)
        except ConfigError as exc:
            raise ApiError(422, "invalid_config", "The proposal does not fit the agents' settings", exc.problems) from exc
        local_ds = (await db.execute(select(Dataset).where(Dataset.tenant_id == tenant.id, Dataset.slug == "seo-local-facts"))).scalar_one_or_none()
        for row in report["agents"]:
            if row["created"]:
                continue
            extra: dict[str, Any] = {}
            if row["key"] == "keyword_locale" and local_ds is not None:
                extra["local_dataset"] = str(local_ds.id)  # rooms activated earlier get the local-facts table linked too
            if row["key"] not in overrides and not extra:
                continue
            agent = await db.get(Agent, uuid.UUID(row["id"]))
            if agent is None:
                continue
            if extra and (agent.config or {}).get("local_dataset"):
                extra = {}  # never replace a table the client chose themselves
            try:
                new_cfg = validate_config(agent.kind, {**(agent.config or {}), **overrides.get(row["key"], {}), **extra}, require=False)
            except ConfigError as exc:
                raise ApiError(422, "invalid_config", f"{agent.name}: settings are invalid", exc.problems) from exc
            if new_cfg != (agent.config or {}):
                agent.config = new_cfg
                agent.version = (agent.version or 1) + 1
                db.add(AgentVersion(tenant_id=agent.tenant_id, agent_id=agent.id, version=agent.version, config=new_cfg, model=agent.model,
                                    note="Updated from the onboarding proposal", created_by=principal.user.id))
        reports.append(report)
    if "leads" in body.teams and "lead_weekly_intel" in answers:
        # the answer switches the Lead Autopilot's schedule on or off (never touches other workflows)
        from aentazo.platform.autorun import autopilot_pipeline, switch_on

        lead_team = get_registry().teams.get("leads")
        pipe = await autopilot_pipeline(db, tenant.id, lead_team) if lead_team is not None else None
        if pipe is not None and pipe.trigger_type in ("schedule", "continuous"):
            if answers["lead_weekly_intel"]:
                switch_on(pipe)
            else:
                pipe.enabled = False
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="onboarding.applied", entity="workspace",
          entity_id=tenant.id, detail={"message": f"Onboarding applied for {website}: rooms {', '.join(body.teams)}"})
    await db.commit()
    return {"reports": reports}


class DraftBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    website: str = Field(default="", max_length=500)
    answers: dict[str, Any] = Field(default_factory=dict)
    rooms: list[str] = Field(default_factory=list, max_length=10)
    step: int = Field(default=0, ge=0, le=20)


@router.post("/onboarding/draft")
async def onboarding_draft(body: DraftBody, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    """Save the wizard half-way (Save Draft): answers, website, rooms and the step to come back to. Nothing is
    activated and no agent setting changes until the wizard is completed."""
    from datetime import UTC, datetime

    tenant = await db.get(Tenant, principal.tenant_id)
    settings = dict(tenant.settings or {})
    draft = {"answers": clean_answers(body.answers), "website": body.website.strip()[:500], "rooms": list(dict.fromkeys(body.rooms)),
             "step": body.step, "saved_at": datetime.now(UTC).isoformat()}
    # one draft per wizard: the Lead Generation wizard keeps its own, so it never overwrites the SEO draft
    settings["onboarding_draft_leads" if draft["rooms"] == ["leads"] else "onboarding_draft"] = draft
    tenant.settings = settings
    await db.commit()
    return {"draft": draft}


class AssetBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: str = Field(pattern="^(image_template|blog_template)$")
    filename: str = Field(min_length=1, max_length=200)
    content_type: str = Field(default="", max_length=128)
    data_base64: str = Field(min_length=4, max_length=7_200_000)  # 5 MB file


def _base_url() -> str:
    from aentazo.core.config import get_settings

    return get_settings().app_base_url


async def _assets(db: AsyncSession, tenant_id: uuid.UUID, kind: str | None = None) -> list[WorkspaceAsset]:
    q = select(WorkspaceAsset).where(WorkspaceAsset.tenant_id == tenant_id)
    if kind:
        q = q.where(WorkspaceAsset.kind == kind)
    return list((await db.execute(q.order_by(WorkspaceAsset.created_at))).scalars())


async def sync_assets(db: AsyncSession, tenant: Tenant) -> None:
    """Put the uploaded image templates in the client's picture library and the blog templates in the style samples
    of the saved business profile (what every agent reads). Pictures read from the site stay."""
    from aentazo.platform import assets as A

    rows = await _assets(db, tenant.id)
    settings = dict(tenant.settings or {})
    prof = dict(settings.get("business_profile") or {})
    if not prof and not rows:
        return
    site_lib = [x for x in prof.get("image_library") or [] if isinstance(x, dict) and not x.get("uploaded")]
    prof["image_library"] = A.library_entries([r for r in rows if r.kind == "image_template"], _base_url()) + site_lib
    prof["style_samples"] = A.style_samples([r for r in rows if r.kind == "blog_template"])
    settings["business_profile"] = prof
    tenant.settings = settings


@router.get("/onboarding/assets")
async def onboarding_assets(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    from aentazo.platform.assets import MAX_PER_KIND, asset_out

    return {"items": [asset_out(a, _base_url()) for a in await _assets(db, principal.tenant_id)], "max_per_kind": MAX_PER_KIND}


@router.post("/onboarding/assets")
async def onboarding_asset_upload(body: AssetBody, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    """Upload one image template or blog template (base64). Checked by its bytes, not its name."""
    import base64
    import binascii

    from aentazo.platform import assets as A

    try:
        data = base64.b64decode(body.data_base64.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(422, "invalid_file", "The file could not be read") from exc
    if len(await _assets(db, principal.tenant_id, body.kind)) >= A.MAX_PER_KIND:
        raise ApiError(422, "too_many_files", f"Up to {A.MAX_PER_KIND} files of this kind; remove one first")
    name = body.filename.replace("/", "_").replace("\\", "_").strip()
    try:
        if body.kind == "image_template":
            ctype, width, height = A.check_image(name, body.content_type, data)
            row = WorkspaceAsset(tenant_id=principal.tenant_id, kind=body.kind, filename=name, content_type=ctype, size=len(data),
                                 width=width, height=height, data=data, text="", meta={"words": A.file_words(name)})
        else:
            text, meta = A.read_document(name, data)
            row = WorkspaceAsset(tenant_id=principal.tenant_id, kind=body.kind, filename=name, content_type=body.content_type or "application/octet-stream",
                                 size=len(data), data=data, text=text, meta=meta)
    except A.AssetError as exc:
        raise ApiError(422, "invalid_file", str(exc)) from exc
    db.add(row)
    await db.flush()
    tenant = await db.get(Tenant, principal.tenant_id)
    await sync_assets(db, tenant)
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="asset.uploaded", entity="asset",
          entity_id=row.id, detail={"message": f"Uploaded {body.kind.replace('_', ' ')} {name}"})
    await db.commit()
    await db.refresh(row)
    return A.asset_out(row, _base_url())


@router.delete("/onboarding/assets/{asset_id}")
async def onboarding_asset_delete(asset_id: uuid.UUID, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    row = await db.get(WorkspaceAsset, asset_id)
    if row is None or row.tenant_id != principal.tenant_id:
        raise not_found("asset")
    await db.delete(row)
    await db.flush()
    tenant = await db.get(Tenant, principal.tenant_id)
    await sync_assets(db, tenant)
    await db.commit()
    return {"ok": True}


# Rooms shown in onboarding as "coming soon": planned, not installable yet (no agents behind them).
COMING_SOON = (
    {"key": "social", "name": "Social Media Room", "tagline": "Turns every published blog into posts for LinkedIn, Instagram and X."},
    {"key": "ads", "name": "Ads Room", "tagline": "Search and social ad copy from your best pages, with budgets you approve."},
    {"key": "reviews", "name": "Reviews & Reputation Room", "tagline": "Collects and answers Google reviews, flags bad ones."},
    {"key": "email", "name": "Email Room", "tagline": "Newsletters from your new posts, sent to your list after approval."},
    {"key": "analytics", "name": "Analytics Room", "tagline": "Search Console + GA4 in one weekly plain-language report."},
)


@router.get("/onboarding/catalog")
async def onboarding_catalog(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """What the onboarding wizard offers: every installable room (with what it does and whether it is on), the rooms
    coming soon, and the saved answers of an earlier onboarding (to resume or edit)."""
    reg = get_registry()
    tenant = await db.get(Tenant, principal.tenant_id)
    active = activated_teams(tenant)
    rooms = [{"key": t.key, "name": t.name, "tagline": t.tagline, "color": t.color, "icon": t.icon, "activated": t.key in active,
              "agents": len(t.agents), "recommended": t.key in ("seo", "images")}
             for t in reg.ordered_teams() if t.key != "platform"]
    settings = tenant.settings or {}
    prof = settings.get("business_profile") or {}
    return {"rooms": rooms, "coming_soon": list(COMING_SOON), "onboarding": settings.get("onboarding"),
            "draft": settings.get("onboarding_draft"), "draft_leads": settings.get("onboarding_draft_leads"), "website": tenant.website, "brand_kit": prof.get("brand_kit"), "answers": prof.get("answers") or {}}


@router.get("/teams/{key}/fix-prompt")
async def team_fix_prompt(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """One prompt for the client's own coding agent with every open fix the room found: page audit findings (seo-audit)
    and city page work (seo-locations). Built from saved rows only."""
    from aentazo.seo import fixprompt

    reg = get_registry()
    _team_or_404(reg, key)
    tenant = await db.get(Tenant, principal.tenant_id)
    async def rows(slug: str) -> list[dict[str, Any]]:
        ds = (await db.execute(select(Dataset).where(Dataset.tenant_id == tenant.id, Dataset.slug == slug))).scalar_one_or_none()
        return await _records(db, ds, 2000)

    audit_rows = await rows("seo-audit")
    loc_rows = await rows("seo-locations")
    fixes = fixprompt.rows_to_fixes(audit_rows)
    extra = []
    todo_loc = [r for r in loc_rows if r.get("status") in ("needs_fixes", "planned")]
    if todo_loc:
        lines = ["## City (location) pages"]
        for r in todo_loc[:40]:
            verb = "Create" if r.get("status") == "planned" else "Fix"
            lines.append(f"- {verb} {r.get('page_url')}: {r.get('next_step')}")
        lines.append("Every city page needs unique local content, LocalBusiness or Service JSON-LD with the city, and an entry in "
                     "/sitemap-locations.xml with <lastmod>. Full details are in the Location & Geo SEO Manager's last report.")
        extra.append("\n".join(lines))
    prof = (tenant.settings or {}).get("business_profile") or {}
    site = tenant.website or prof.get("website") or (f"https://{tenant.domain}" if tenant.domain else "your website")
    prompt = fixprompt.coding_prompt(site, prof.get("platform"), fixes, extra=extra) if (fixes or extra) else ""
    return {"prompt": prompt, "summary": {**fixprompt.summary(fixes), "city_pages": len(todo_loc)}, "pages": fixes[:50]}


# ---------------------------------------------------------------- automatic setup from the connected website
SETUP_NEEDS = {"keyword_locale": ("cities", "courses", "seed_templates"), "lead_scorer": ("service_cities",)}


async def workspace_website(db: AsyncSession, tenant: Tenant) -> str | None:
    """The workspace's website: the saved one, else the site of a connection (its public site URL, or the origin of
    the receiver URL it publishes to)."""
    if tenant.website:
        return _clean_url(tenant.website)
    from aentazo.models import Connection

    rows = (await db.execute(select(Connection).where(Connection.tenant_id == tenant.id).order_by(Connection.created_at))).scalars().all()
    for conn in rows:
        cfg = conn.config or {}
        for key in ("site_url", "base_url", "endpoint_url", "url", "webhook_url", "admin_url"):
            if cfg.get(key):
                try:
                    return _clean_url(str(cfg[key]))
                except ApiError:
                    continue
    return None


def save_profile(tenant: Tenant, profile: dict[str, Any]) -> None:
    from datetime import UTC, datetime

    from aentazo.harness.tools import PROFILE_KEYS

    settings = dict(tenant.settings or {})
    settings["business_profile"] = {**{k: profile[k] for k in PROFILE_KEYS if k in profile}, "updated_at": datetime.now(UTC).isoformat()}
    tenant.settings = settings


def _setup_gaps(reg: Registry, team: Team, agents: dict[str, Agent], tenant: Tenant | None = None) -> list[str]:
    """Settings a room still needs. City and course settings are only needed by a city-based business: when the
    saved business profile says the site is not city-based, those features are skipped instead of reported missing."""
    from aentazo.seo.profile import is_local

    if tenant is not None and is_local((tenant.settings or {}).get("business_profile")) is False:
        return []
    gaps = []
    for kind, keys in SETUP_NEEDS.items():
        if kind not in team.agents and kind not in _team_kinds(reg, team):
            continue
        agent = agents.get(kind)
        cfg = (agent.config if agent else None) or {}
        gaps += [f"{kind}.{k}" for k in keys if not cfg.get(k)]
    return gaps


@router.post("/teams/{key}/auto-setup")
async def auto_setup(key: str, force: bool = False, principal: Principal = Depends(require("agents.manage")),
                     db: AsyncSession = Depends(get_db)):
    """Set a room up from the workspace's own website: find the site (saved website or a connection), read it with
    the onboarding agent, then activate the room with what the site actually shows. Does nothing when the room is
    already configured (unless force). Never invents values: what is not on the site stays empty and is reported."""
    reg = get_registry()
    team = _team_or_404(reg, key)
    tenant = await db.get(Tenant, principal.tenant_id)
    agents = await _agents_by_kind(db, tenant.id)
    if team.key in activated_teams(tenant) and not _setup_gaps(reg, team, agents, tenant) and not force:
        return {"status": "ready", "message": "This room is already set up.", "website": tenant.website}
    website = await workspace_website(db, tenant)
    if not website:
        return {"status": "no_website", "website": None,
                "message": "No website is connected yet. Add a connection with your site URL, or enter it under Onboard a website."}
    found = await _discover(db, tenant, website)
    proposal = found.get("proposal") or {}
    if not found["ok"]:
        return {"status": "failed", "website": website, "message": found.get("error") or "Could not read the website", "logs": found.get("logs")}
    body = ApplyBody(website=website, cities=proposal.get("cities") or [], courses=proposal.get("courses") or [],
                     seed_templates=proposal.get("seed_templates") or [], feeds=proposal.get("feeds") or [], teams=[team.key],
                     profile=proposal.get("profile"))
    await onboarding_apply(body, principal, db)
    tenant = await db.get(Tenant, principal.tenant_id)
    agents = await _agents_by_kind(db, tenant.id)
    gaps = _setup_gaps(reg, team, agents, tenant)
    found_counts = {"pages_read": proposal.get("pages_read", 0), "cities": len(body.cities), "courses": len(body.courses),
                    "templates": len(body.seed_templates), "feeds": len(body.feeds)}
    if gaps:
        return {"status": "partial", "website": website, "found": found_counts, "missing": gaps,
                "message": f"Read {found_counts['pages_read']} page(s) of {website} but the site does not state "
                           f"{', '.join(g.split('.')[1] for g in gaps)}. Add them under Onboard a website."}
    prof = proposal.get("profile") or {}
    message = f"Read {found_counts['pages_read']} page(s) of {website} and set the room up from them."
    if prof.get("site_type") and not prof.get("local"):
        topics = ", ".join((prof.get("topics") or [])[:5])
        message = (f"Read {found_counts['pages_read']} page(s) of {website}. It is a {str(prof.get('site_type_label') or '').lower()}, "
                   f"not a city-based business, so city and course pages are switched off and blogs are planned from what you "
                   f"offer" + (f" ({topics})" if topics else "") + ". The room is ready.")
    return {"status": "configured", "website": website, "found": found_counts, "profile": prof or None, "message": message}


# ---------------------------------------------------------------- results: everything a room produced, as tables + Excel
def _cell(v: Any) -> Any:
    if v is None or isinstance(v, int | float | bool):
        return v
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    if isinstance(v, dict):
        import json as _json

        return _json.dumps(v, ensure_ascii=False)
    return str(v)


async def _team_tables(db: AsyncSession, tenant_id: uuid.UUID, team: Team, limit: int) -> list[dict[str, Any]]:
    """One table per dataset of the team, with the dataset's own field labels as columns. Only real rows."""
    tables = []
    for spec in team.datasets:
        ds = (await db.execute(select(Dataset).where(Dataset.tenant_id == tenant_id, Dataset.slug == spec["slug"]))).scalar_one_or_none()
        cols = [{"key": f["key"], "label": f.get("label") or f["key"]} for f in (ds.fields if ds else spec.get("fields") or [])]
        rows = await _records(db, ds, limit)
        tables.append({"slug": spec["slug"], "name": spec.get("name") or spec["slug"], "dataset_id": str(ds.id) if ds else None,
                       "columns": cols, "rows": [{c["key"]: _cell(r.get(c["key"])) for c in cols} for r in rows]})
    return tables


def _article_row(c: Any) -> dict[str, Any]:
    from aentazo.platform.content import primary_format, variant_body

    fmt = primary_format(c, "article") or "article"
    seo = c.seo or {}
    live = next((p.get("url") for p in (c.publications or []) if p.get("url")), None)
    return {"id": str(c.id), "title": c.title, "slug": c.slug, "status": c.status, "summary": c.summary or "",
            "title_tag": seo.get("title_tag") or "", "meta_description": seo.get("meta_description") or "",
            "tags": list(c.tags or []), "images": len(c.images or []), "quality_score": (c.quality or {}).get("score"),
            "quality_flags": list((c.quality or {}).get("flags") or []), "source_url": c.source_url, "live_url": live,
            "quality_problems": [str(k.get("detail") or k.get("key")) for k in (c.quality or {}).get("checks") or [] if isinstance(k, dict) and not k.get("ok")][:8],
            "words": len((variant_body(c, fmt) or "").split()), "body": variant_body(c, fmt) or "",
            "editorial": (c.seo or {}).get("editorial") or {},
            "article_type": ((c.seo or {}).get("editorial") or {}).get("article_type") or "",
            "citability": (((c.seo or {}).get("editorial") or {}).get("citability") or {}).get("score"),
            "created_at": iso(c.created_at), "published_at": iso(c.published_at)}


def _run_reports(run: PipelineRun | None) -> list[dict[str, Any]]:
    out = []
    for s in (run.steps if run else None) or []:
        if s.get("type") not in (None, "agent"):
            continue
        rep = (s.get("outputs") or {}).get("report")
        out.append({"agent": s.get("agent_name") or s.get("label"), "kind": s.get("kind"), "status": s.get("status"),
                    "duration_ms": s.get("duration_ms"), "items_out": s.get("items_out"), "error": s.get("error"),
                    "report": rep if isinstance(rep, str) else None,
                    "model_calls": s.get("model_calls"), "tool_calls": s.get("tool_calls")})
    return out


async def _team_articles(db: AsyncSession, tenant_id: uuid.UUID, limit: int) -> list[Any]:
    from aentazo.models import ContentItem

    return list((await db.execute(select(ContentItem).where(ContentItem.tenant_id == tenant_id)
                                  .order_by(ContentItem.created_at.desc()).limit(limit))).scalars())


@router.get("/teams/{key}/results")
async def team_results(key: str, run_id: str | None = None, principal: Principal = Depends(current_principal),
                       db: AsyncSession = Depends(get_db)):
    """Everything the room has produced, from real rows: the datasets it fills (keyword map, page plan, audit,
    live checks, leads), the articles it wrote (with SEO, images, quality and publish state) and each agent's
    report for the chosen (default: latest) run."""
    reg = get_registry()
    team = _team_or_404(reg, key)
    run = None
    if run_id:
        run = await owned(db, PipelineRun, run_id, principal.tenant_id, "run")
    else:
        pipe_names = {w.name for w in team.workflows}
        pipe_ids = {p.id for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == principal.tenant_id))).scalars()
                    if p.name in pipe_names}
        run = next((r for r in (await db.execute(select(PipelineRun).where(PipelineRun.tenant_id == principal.tenant_id)
                                                 .order_by(PipelineRun.created_at.desc()).limit(60))).scalars()
                    if r.pipeline_id in pipe_ids and r.status in ("succeeded", "awaiting_approval", "running")), None)
    tables = await _team_tables(db, principal.tenant_id, team, 2000)
    articles = [_article_row(c) for c in await _team_articles(db, principal.tenant_id, 200)] if team.key == "seo" else []
    return {"team": team.key, "run": _run_lite(run, await _names(db, principal.tenant_id)), "reports": _run_reports(run),
            "tables": tables, "articles": articles,
            "counts": {**{t["slug"]: len(t["rows"]) for t in tables}, "articles": len(articles),
                       "published": sum(1 for a in articles if a["status"] == "published")}}


@router.get("/teams/{key}/export.xlsx")
async def team_export(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """The room's results as one Excel workbook: a sheet per dataset, an Articles sheet, and the latest agent reports."""
    from io import BytesIO

    from fastapi.responses import Response
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    data = await team_results(key, None, principal, db)
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(title: str, headers: list[str], rows: list[list[Any]], widths: list[int] | None = None) -> None:
        ws = wb.create_sheet(title[:31])
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0F766E")
        for r in rows:
            ws.append([(_cell(v)[:32000] if isinstance(_cell(v), str) else _cell(v)) for v in r])
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = ws.dimensions
        for i, h in enumerate(headers, 1):
            w = (widths[i - 1] if widths and i <= len(widths) else min(max(len(str(h)) + 4, 14), 48))
            ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(vertical="top", wrap_text=True)

    sheet("Summary", ["Item", "Count"], [[k, v] for k, v in data["counts"].items()])
    for t in data["tables"]:
        sheet(t["name"], [c["label"] for c in t["columns"]], [[r[c["key"]] for c in t["columns"]] for r in t["rows"]])
    if data["team"] == "seo":
        cols = ["title", "status", "slug", "title_tag", "meta_description", "tags", "words", "images", "quality_score", "quality_problems",
                "article_type", "citability", "live_url", "source_url", "created_at", "published_at", "body"]
        sheet("Articles", [c.replace("_", " ").title() for c in cols], [[a[c] for c in cols] for a in data["articles"]],
              [38, 12, 28, 38, 50, 24, 8, 8, 10, 24, 14, 11, 36, 36, 22, 22, 90])
    sheet("Agent reports", ["Agent", "Status", "Items", "Seconds", "Report"],
          [[r["agent"], r["status"], r["items_out"], round((r["duration_ms"] or 0) / 1000, 1), r["report"] or r["error"] or ""] for r in data["reports"]],
          [28, 12, 8, 9, 120])
    buf = BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{key}-room-results.xlsx"'})


# ---------------------------------------------------------------- autopilot (24/7) and room-wide controls
class AutopilotBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool
    # continuous: start again `every_minutes` after each run ends; schedule: every `every_minutes` on the clock
    mode: str = Field(default="continuous", pattern="^(continuous|schedule)$")
    every_minutes: int = Field(default=30, ge=5, le=60 * 24 * 31)
    workflows: list[str] = Field(default_factory=list, max_length=20)  # workflow keys; empty = every non-webhook workflow


def _pipe_out(p: Pipeline | None) -> dict[str, Any]:
    if p is None:
        return {}
    return {"trigger": p.trigger_type, "every_minutes": p.every_minutes, "next_run_at": iso(p.next_run_at), "enabled": p.enabled}


@router.post("/teams/{key}/autopilot")
async def autopilot(key: str, body: AutopilotBody, principal: Principal = Depends(require("agents.manage")),
                    db: AsyncSession = Depends(get_db)):
    """Switch the whole room on for unattended work (or off). Webhook workflows keep their trigger. Approvals still
    apply: a continuous workflow pauses on its own while runs wait for a human (platform/scheduler.py)."""
    from aentazo.models import PipelineVersion

    team = _team_or_404(get_registry(), key)
    pipes = {p.name: p for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == principal.tenant_id))).scalars()}
    changed = []
    # No choice made: the room's autopilot workflow(s) if it has one (SEO Autopilot does the whole job, so running the
    # other SEO workflows nonstop as well would only duplicate work), else every workflow.
    chosen = list(body.workflows) or [w.key for w in team.workflows if w.autopilot]
    for w in team.workflows:
        p = pipes.get(w.name)
        if p is None or p.trigger_type == "webhook" or w.trigger == "webhook":
            continue
        if chosen and w.key not in chosen:
            if body.enabled and not body.workflows and p.trigger_type == "continuous" and p.enabled:
                p.enabled = False  # an older room-wide autopilot left it looping: the autopilot workflow replaces it
                changed.append({"key": w.key, "name": w.name, "pipeline_id": str(p.id), **_pipe_out(p)})
            continue
        if body.enabled:
            if (p.trigger_type, p.every_minutes) != (body.mode, body.every_minutes):
                p.trigger_type, p.every_minutes = body.mode, body.every_minutes
                p.version = (p.version or 1) + 1
                db.add(PipelineVersion(tenant_id=p.tenant_id, pipeline_id=p.id, version=p.version, steps=p.steps or [],
                                       trigger={"type": p.trigger_type, "every_minutes": p.every_minutes}, created_by=principal.user.id))
            p.enabled = True
            p.next_run_at = utcnow() if body.mode == "continuous" else utcnow() + timedelta(minutes=body.every_minutes)
        else:
            if p.trigger_type in ("schedule", "continuous"):
                p.enabled = False
        changed.append({"key": w.key, "name": w.name, "pipeline_id": str(p.id), **_pipe_out(p)})
    if not changed:
        raise ApiError(409, "nothing_to_switch", "This room has no workflow that can run on its own yet. Activate the room first.")
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="team.autopilot", entity="team",
          entity_id=key, detail={"message": f"Autopilot {'on' if body.enabled else 'off'} for {team.name}"
                                            + (f" ({body.mode}, every {body.every_minutes} min)" if body.enabled else ""),
                                 "workflows": [c["key"] for c in changed]})
    await db.commit()
    return {"team": key, "enabled": body.enabled, "workflows": changed}


class AutorunBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool | None = None
    every_minutes: int | None = Field(default=None, ge=15, le=60 * 24 * 31)
    auto_send: bool | None = None  # workspace-wide: CRM push, alerts, emails, campaigns and proposals go out without asking


@router.get("/teams/{key}/autorun")
async def get_autorun(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """The room's autorun: its ONE Autopilot workflow runs by itself on a schedule (on by default once the room is set up)."""
    from aentazo.platform.autorun import room_out

    team = _team_or_404(get_registry(), key)
    tenant = await db.get(Tenant, principal.tenant_id)
    return await room_out(db, tenant, team)


@router.put("/teams/{key}/autorun")
async def put_autorun(key: str, body: AutorunBody, principal: Principal = Depends(require("agents.manage")),
                      db: AsyncSession = Depends(get_db)):
    """Switch autorun on/off, change how often it runs, and/or flip the workspace's auto-send switch. Only the fields sent change."""
    from aentazo.models import PipelineVersion
    from aentazo.platform.autorun import autopilot_pipeline, clamp_interval, room_out, save_auto_send, save_room_state, switch_on

    team = _team_or_404(get_registry(), key)
    tenant = await db.get(Tenant, principal.tenant_id)
    pipe = await autopilot_pipeline(db, tenant.id, team)
    if pipe is None and (body.enabled is not None or body.every_minutes is not None):
        raise ApiError(409, "room_not_activated", "Activate this room first; autorun is set up with it.")
    changes = []
    if pipe is not None:
        if body.every_minutes is not None and body.every_minutes != pipe.every_minutes:
            pipe.every_minutes = clamp_interval(body.every_minutes)
            if pipe.trigger_type not in ("schedule", "continuous"):
                pipe.trigger_type = "schedule"
            pipe.version = (pipe.version or 1) + 1
            db.add(PipelineVersion(tenant_id=pipe.tenant_id, pipeline_id=pipe.id, version=pipe.version, steps=pipe.steps or [],
                                   trigger={"type": pipe.trigger_type, "every_minutes": pipe.every_minutes}, created_by=principal.user.id))
            if pipe.enabled:
                pipe.next_run_at = utcnow() + timedelta(minutes=pipe.every_minutes)
            changes.append(f"every {pipe.every_minutes} min")
        if body.enabled is not None:
            if body.enabled:
                if pipe.trigger_type not in ("schedule", "continuous"):
                    pipe.trigger_type = "schedule"
                pipe.every_minutes = pipe.every_minutes or 1440
                switch_on(pipe)
                save_room_state(tenant, team.key, failures=0, paused_reason=None)
            else:
                pipe.enabled = False
            changes.append("on" if body.enabled else "off")
    if body.auto_send is not None:
        save_auto_send(tenant, body.auto_send)
        changes.append(f"auto-send {'on' if body.auto_send else 'off'}")
    if changes:
        audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="team.autorun", entity="team", entity_id=key,
              detail={"message": f"Autorun for {team.name}: {', '.join(changes)}"})
    await db.commit()
    return await room_out(db, tenant, team)


@router.post("/teams/{key}/stop")
async def stop_room(key: str, principal: Principal = Depends(require("agents.run")), db: AsyncSession = Depends(get_db)):
    """Emergency stop: cancel every queued or running run of this room's workflows (approvals waiting stay)."""
    team = _team_or_404(get_registry(), key)
    names = {w.name for w in team.workflows}
    ids = [p.id for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == principal.tenant_id))).scalars() if p.name in names]
    runs = list((await db.execute(select(PipelineRun).where(PipelineRun.tenant_id == principal.tenant_id, PipelineRun.pipeline_id.in_(ids),
                                                            PipelineRun.status.in_(("queued", "running"))))).scalars()) if ids else []
    from aentazo.api.pipelines import cancel_run

    for r in runs:
        await cancel_run(str(r.id), principal, db)  # same path as the Cancel button: queued jobs dropped, running ones stop at the next boundary
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="team.stopped", entity="team",
          entity_id=key, detail={"message": f"{len(runs)} run(s) of {team.name} stopped"})
    await db.commit()
    return {"team": key, "stopped": len(runs)}


# ---------------------------------------------------------------- what the room changed on the website
EFFECT_TOOLS = {"tool.publish.connection": "publish", "tool.repo.patch": "code_patch", "tool.indexnow.submit": "indexnow",
                "tool.notify.send": "notify", "tool.http.request": "crm_push"}


def _article_change(c: Any, checks: dict[str, dict[str, Any]], waiting: set[str]) -> dict[str, Any]:
    """One article as a change to the website: where it is in its life and, when it is not live, exactly why."""
    pubs = [p for p in c.publications or [] if isinstance(p, dict)]
    live = next((p.get("url") for p in pubs if p.get("status") == "published" and p.get("url")), None)
    failed = [p for p in pubs if p.get("status") == "failed"]
    q = c.quality or {}
    problems = [str(k.get("detail") or k.get("key")) for k in q.get("checks") or [] if isinstance(k, dict) and not k.get("ok")][:6]
    check = checks.get(str(c.id))
    if c.status == "published":
        if check is not None and not check.get("passed"):
            state, reason = "live_mismatch", "Live but the page differs from what was approved: " + ", ".join(map(str, check.get("mismatches") or []))[:300]
        else:
            state, reason = ("verified" if check else "published"), None
    elif c.status == "rejected":
        state, reason = "rejected", c.reject_reason or "Rejected by a reviewer"
    elif c.status == "failed" or failed:
        state, reason = "failed", "; ".join(str(p.get("error") or "delivery failed") for p in failed)[:300] or "Publishing failed"
    elif str(c.run_id) in waiting:
        state, reason = "awaiting_approval", "Waiting for your approval before it goes to the website"
    elif problems or q.get("passed") is False:
        state, reason = "held", "Not posted: the AI editor (quality gate) held it back: " + "; ".join(problems)[:300]
    elif any(p.get("status") == "manual" for p in pubs):
        state, reason = "manual", "Ready: your connection is manual, so a person has to post it"
    elif c.status == "approved":
        state, reason = "approved", ("Ready to post, but no website connection is set up yet: add one under Connections "
                                     "(WordPress, Next.js, Ghost or a webhook) and it is posted on the next run")
    else:
        state, reason = "draft", "Draft: not sent to the website yet"
    seo = c.seo or {}
    return {"id": f"content:{c.id}", "kind": "article", "content_id": str(c.id), "title": c.title, "state": state, "reason": reason,
            "image": c.image_url or next((i.get("url") for i in c.images or [] if isinstance(i, dict) and i.get("url")), None),
            "summary": (c.summary or "")[:300],
            "url": live or (check or {}).get("url"), "target": seo.get("canonical") or None, "run_id": str(c.run_id) if c.run_id else None,
            "detail": {"title_tag": seo.get("title_tag"), "meta_description": seo.get("meta_description"), "slug": c.slug,
                       "words": len(" ".join(str(v.get("body") or "") for v in c.variants or [] if isinstance(v, dict)).split()),
                       "images": len(c.images or []), "quality": q.get("score"),
                       "destinations": [{"name": p.get("connection_name") or p.get("kind"), "status": p.get("status"), "url": p.get("url"),
                                         "error": p.get("error"), "at": p.get("at")} for p in pubs]},
            "posted_at": iso(c.published_at), "created_at": iso(c.created_at),
            "at": iso(c.published_at or c.updated_at or c.created_at)}


@router.get("/teams/{key}/changes")
async def team_changes(key: str, limit: int = Query(200, ge=1, le=1000), principal: Principal = Depends(current_principal),
                       db: AsyncSession = Depends(get_db)):
    """Everything this room added to or changed on the client's website, newest first, from real rows only:
    articles (draft → approval → published → verified, or why not), code patches / pull requests, search-engine
    pings and other external effects the agents made (the audit log of side-effect tools)."""
    from aentazo.models import AuditLog, ContentItem

    reg = get_registry()
    team = _team_or_404(reg, key)
    kinds = _team_kinds(reg, team)
    runs = await _recent_runs(db, principal.tenant_id, 500)
    names = {w.name for w in team.workflows}
    pipe_ids = {p.id for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == principal.tenant_id))).scalars() if p.name in names}
    room_runs = {str(r.id) for r in runs if r.pipeline_id in pipe_ids or (_run_kinds(r) & kinds)}
    waiting = {str(r.id) for r in runs if r.status == "awaiting_approval"}

    checks: dict[str, dict[str, Any]] = {}
    ds = (await db.execute(select(Dataset).where(Dataset.tenant_id == principal.tenant_id, Dataset.slug == "seo-live-checks"))).scalar_one_or_none()
    for r in await _records(db, ds, 2000):
        if r.get("content_id"):
            checks.setdefault(str(r["content_id"]), r)

    changes: list[dict[str, Any]] = []
    if team.key in ("seo", "content") or "blog_writer" in kinds:
        rows = (await db.execute(select(ContentItem).where(ContentItem.tenant_id == principal.tenant_id)
                                 .order_by(ContentItem.updated_at.desc()).limit(limit))).scalars()
        changes += [_article_change(c, checks, waiting) for c in rows if not room_runs or c.run_id is None or str(c.run_id) in room_runs]

    logs = (await db.execute(select(AuditLog).where(AuditLog.tenant_id == principal.tenant_id, AuditLog.action.in_(list(EFFECT_TOOLS)))
                             .order_by(AuditLog.created_at.desc()).limit(limit))).scalars()
    for a in logs:
        if a.entity_id not in room_runs:
            continue
        d = a.detail or {}
        kind = EFFECT_TOOLS[a.action]
        ok = not d.get("error") and str(d.get("status") or "ok") not in ("failed", "error")
        title = {"code_patch": "Code change to your site", "indexnow": "Search engines told about new URLs", "publish": "Delivered to a connection",
                 "notify": "Team notified", "crm_push": "Sent to an external system"}[kind]
        changes.append({"id": f"audit:{a.id}", "kind": kind, "title": title, "state": ("done" if ok else "failed"),
                        "reason": None if ok else str(d.get("error") or d.get("status"))[:300],
                        "url": d.get("pr_url") or d.get("url"), "run_id": a.entity_id, "content_id": None, "target": None,
                        "detail": {k: v for k, v in d.items() if k in ("files", "dry_run", "branch", "submitted", "urls", "status", "pr_url", "agent")},
                        "at": iso(a.created_at), "by": a.actor_id})
    changes.sort(key=lambda c: c.get("at") or "", reverse=True)
    counts: dict[str, int] = {}
    for c in changes:
        counts[c["state"]] = counts.get(c["state"], 0) + 1
    return {"team": key, "items": changes[:limit], "counts": counts,
            "schedule": await _posting_schedule(db, principal.tenant_id, team)}


async def _posting_schedule(db: AsyncSession, tenant_id, team) -> dict[str, Any] | None:
    """When this room posts next: the earliest enabled, scheduled workflow of the room that writes blogs."""
    writes = {w.name: w for w in team.workflows
              if any((s if isinstance(s, str) else s.get("agent")) == "blog_writer" for s in w.steps)}
    best = None
    for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == tenant_id, Pipeline.enabled.is_(True),
                                                      Pipeline.trigger_type == "schedule"))).scalars():
        if p.name in writes and p.next_run_at and (best is None or p.next_run_at < best.next_run_at):
            best = p
    if best is None:
        return None
    return {"workflow": best.name, "pipeline_id": str(best.id), "next_post_at": iso(best.next_run_at), "every_minutes": best.every_minutes}


# ---------------------------------------------------------------- plain-language report of the last run
def _plain(msg: str) -> str:
    """A log line without the harness prefix ("[1.2 blog_writer] …")."""
    msg = str(msg or "")
    return msg.split("] ", 1)[1] if msg.startswith("[") and "] " in msg else msg


REPORT_CAP = 16_000


def step_changes(kind: str | None, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The concrete things a step changed or produced, from its output preview, in a form a client reads: meta tags
    (title, description, canonical, slug), structured data, code diffs or snippets, images placed and city pages."""
    out: list[dict[str, Any]] = []
    for it in items[:10]:
        d = it.get("data") or {}
        title = str(it.get("title") or "")[:160]
        seo = d.get("seo") if isinstance(d.get("seo"), dict) else None
        if seo and kind in ("seo_applier", "schema_agent"):
            if kind == "seo_applier":
                fields = [{"name": n, "value": seo.get(k)} for n, k in (("Title tag", "title_tag"), ("Meta description", "meta_description"),
                                                                        ("Canonical", "canonical_url"), ("URL slug", "slug"), ("H1", "h1"))
                          if seo.get(k)]
                out.append({"kind": "meta", "title": title, "fields": fields, "issues": seo.get("issues") or []})
                patch = d.get("patch") if isinstance(d.get("patch"), dict) else {}
                if patch.get("diff") or patch.get("snippet"):
                    out.append({"kind": "code", "title": title, "status": patch.get("status"), "files": patch.get("files") or [],
                                "diff": (patch.get("diff") or "")[:8000], "snippet": (patch.get("snippet") or "")[:4000],
                                "pr_url": patch.get("pr_url"), "reason": patch.get("reason")})
            else:
                blocks = seo.get("json_ld") or []
                if blocks:
                    out.append({"kind": "schema", "title": title, "types": [str(b.get("@type")) for b in blocks if isinstance(b, dict)],
                                "json": blocks[:4], "issues": seo.get("schema_issues") or []})
        if kind == "image_agent" and d.get("images"):
            out.append({"kind": "images", "title": title, "images": [
                {"url": i.get("url"), "alt": i.get("alt"), "match": i.get("match"), "credit": i.get("credit"), "license": i.get("license"),
                 "slot": i.get("slot")} for i in d["images"][:6] if isinstance(i, dict)],
                "empty": [n.get("reason") for n in d.get("no_image") or [] if isinstance(n, dict)][:4]})
        if kind == "geo_location" and d.get("kind"):
            plan = d.get("plan") if isinstance(d.get("plan"), dict) else {}
            out.append({"kind": "city_page", "title": title, "city": d.get("city"), "status": d.get("status"), "url": d.get("url"),
                        "score": d.get("score"), "fixes": [f.get("fix") for f in d.get("findings") or [] if isinstance(f, dict)][:4],
                        "plan": {k: plan.get(k) for k in ("title", "meta_description", "h1", "missing")} if plan else None})
        if kind == "blog_writer" and (it.get("formats") or {}).get("article"):
            out.append({"kind": "article", "title": title, "words": len(str(it["formats"]["article"]).split()),
                        "excerpt": str(it["formats"]["article"])[:600]})
    return out


def step_result(st: dict[str, Any]) -> dict[str, Any]:
    """One step's output for the room's step-by-step feed: the last plain log line, its written report and changes."""
    logs = [lg for lg in st.get("logs") or [] if isinstance(lg, dict)]
    info = [_plain(lg.get("message")) for lg in logs if lg.get("level") in ("info", "warn")
            and not str(lg.get("message") or "").startswith(("Resumed", "Side step"))]
    report = (st.get("outputs") or {}).get("report")
    return {"summary": info[-1][:300] if info else None, "report": str(report)[:REPORT_CAP] if report else None,
            "changes": step_changes(st.get("kind"), [i for i in st.get("output") or [] if isinstance(i, dict)])}


@router.get("/teams/{key}/report")
async def team_report(key: str, run_id: str | None = None, principal: Principal = Depends(current_principal),
                      db: AsyncSession = Depends(get_db)):
    """What the room did in its latest finished (or chosen) run, step by step in plain words, for a non-technical
    client: each step's result, what went live and what was held and why, and the written report if there is one."""
    from aentazo.models import ContentItem

    reg = get_registry()
    team = _team_or_404(reg, key)
    names = {w.name for w in team.workflows}
    pipe_ids = {p.id for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == principal.tenant_id))).scalars() if p.name in names}
    runs = [r for r in await _recent_runs(db, principal.tenant_id, 300) if r.pipeline_id in pipe_ids]
    run = next((r for r in runs if str(r.id) == run_id), None) if run_id else \
        next((r for r in runs if r.status in ("succeeded", "failed", "awaiting_approval", "cancelled")), None)
    if run is None:
        return {"team": key, "run": None, "steps": [], "articles": [], "report": None}
    steps, report = [], None
    for st in run.steps or []:
        logs = [lg for lg in st.get("logs") or [] if isinstance(lg, dict)]
        info = [_plain(lg.get("message")) for lg in logs if lg.get("level") in ("info", "warn")
                and not str(lg.get("message") or "").startswith(("Resumed", "Side step"))]
        out = (st.get("outputs") or {})
        if out.get("report") and st.get("kind") in ("growth_advisor", "publisher_verifier"):
            report = out["report"]
        steps.append({"name": st.get("label") or st.get("agent_name") or "Step", "agent": st.get("agent_name"), "status": st.get("status"),
                      "items": int(st.get("items_out") or 0), "summary": info[-1][:240] if info else None,
                      "error": (st.get("error") or None) and str(st["error"])[:300]})
    checks: dict[str, dict[str, Any]] = {}
    ds = (await db.execute(select(Dataset).where(Dataset.tenant_id == principal.tenant_id, Dataset.slug == "seo-live-checks"))).scalar_one_or_none()
    for r in await _records(db, ds, 2000):
        if r.get("content_id"):
            checks.setdefault(str(r["content_id"]), r)
    waiting = {str(run.id)} if run.status == "awaiting_approval" else set()
    arts = (await db.execute(select(ContentItem).where(ContentItem.tenant_id == principal.tenant_id, ContentItem.run_id == run.id)
                             .order_by(ContentItem.created_at))).scalars()
    pipe = await db.get(Pipeline, run.pipeline_id) if run.pipeline_id else None
    return {"team": key,
            "run": {"id": str(run.id), "name": pipe.name if pipe else None, "status": run.status, "started_at": iso(run.started_at or run.created_at), "finished_at": iso(run.finished_at),
                    "error": run.error},
            "steps": steps, "articles": [_article_change(c, checks, waiting) for c in arts], "report": report}


# ---------------------------------------------------------------- quick settings (simple customisation)
class QuickSettingsBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    values: dict[str, Any] = Field(default_factory=dict)


def _quick_fields(reg: Registry, team: Team, agents: dict[str, Agent]) -> list[dict[str, Any]]:
    """Each quick setting with the type / options / limits of its first target and its current value (the first
    activated agent's value, else the default). Plain language only; the full forms stay on each agent."""
    from aentazo.harness.bridge import config_schema

    out = []
    for q in team.quick_settings:
        agent_key, setting = q["targets"][0].split(".")
        spec = next(f for f in config_schema(reg.get(agent_key), reg) if f["key"] == setting)
        value = spec.get("default")
        for t in q["targets"]:
            a, k = t.split(".")
            if a in agents and k in (agents[a].config or {}):
                value = agents[a].config[k]
                break
        out.append({**{k: v for k, v in spec.items() if k in ("type", "options", "min", "max", "placeholder")},
                    "key": q["key"], "label": q["label"], "help": q["help"] or spec.get("help") or "", "value": value,
                    "agents": sorted({reg.get(t.split(".")[0]).name for t in q["targets"]})})  # type: ignore[union-attr]
    return out


@router.get("/teams/{key}/settings")
async def get_quick_settings(key: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    reg = get_registry()
    team = _team_or_404(reg, key)
    agents = await _agents_by_kind(db, principal.tenant_id)
    return {"team": key, "activated": all(k in agents for k in team.agents), "fields": _quick_fields(reg, team, agents)}


@router.put("/teams/{key}/settings")
async def put_quick_settings(key: str, body: QuickSettingsBody, principal: Principal = Depends(require("agents.manage")),
                             db: AsyncSession = Depends(get_db)):
    """Save the room's quick settings: each value goes to every agent setting it targets, validated like a normal
    agent save, and each changed agent gets ONE new version (restorable) noted "Quick settings"."""
    from aentazo.api.agents import _snapshot, check_config

    reg = get_registry()
    team = _team_or_404(reg, key)
    agents = await _agents_by_kind(db, principal.tenant_id)
    known = {q["key"]: q for q in team.quick_settings}
    unknown = [k for k in body.values if k not in known]
    if unknown:
        raise ApiError(422, "unknown_setting", f"Not a setting of this room: {', '.join(unknown)}")
    pending: dict[str, dict[str, Any]] = {}
    for k, v in body.values.items():
        for t in known[k]["targets"]:
            a, s = t.split(".")
            if a in agents:
                pending.setdefault(a, dict(agents[a].config or {}))[s] = v
    if not pending:
        raise ApiError(409, "not_activated", "Activate the room first: its agents do not exist in this workspace yet.")
    changed = []
    for a, cfg in pending.items():
        agent = agents[a]
        try:
            new_cfg = await check_config(db, principal.tenant_id, agent.kind, cfg, require_fields=False)
        except ApiError as exc:
            raise ApiError(exc.status, exc.code, f"{agent.name}: {exc.message}", exc.details) from exc
        if new_cfg != (agent.config or {}):
            agent.config = new_cfg
            agent.version = (agent.version or 1) + 1
            agent.updated_at = utcnow()
            _snapshot(db, agent, principal.user.id, "Quick settings")
            changed.append(agent.name)
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="team.settings", entity="team",
          entity_id=key, detail={"message": f"{team.name} quick settings saved" + (f": {', '.join(changed)} updated" if changed else " (no change)"),
                                 "settings": sorted(body.values)})
    await db.commit()
    return {"team": key, "changed": changed, "fields": _quick_fields(reg, team, await _agents_by_kind(db, principal.tenant_id))}

"""Harness API: the registry, teams (rooms), live room state, agent detail, keyword map, leads and onboarding.

Every response is built from real rows (agents, pipelines, runs, execution events, dataset records). Nothing is
simulated: a room shows what its last real run did, or that nothing has run yet. Wire format = apps/web/lib/aentazo-types.ts."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.harness.install import TeamNotFound, activate_team, activated_teams, agents_needed
from aentazo.harness.registry import SELF, Registry, Team, get_registry
from aentazo.core.audit import audit
from aentazo.core.db import utcnow
from aentazo.core.deps import Principal, current_principal, get_db, require
from aentazo.core.errors import ApiError, not_found
from aentazo.models import Agent, AgentVersion, Dataset, DatasetRecord, Pipeline, PipelineRun, Tenant
from aentazo.platform import stats as st
from aentazo.platform.catalog import AGENT_KINDS, ConfigError, validate_config
from aentazo.platform.serializers import agent_out, iso, run_out, webhook_url
from aentazo.api.common import owned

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
        workflows.append({"key": w.key, "name": w.name, "description": w.description, "trigger": w.trigger,
                          "pipeline_id": str(p.id) if p else None, "enabled": p.enabled if p else None,
                          "webhook_url": webhook_url(p) if p is not None else None, "last_run": _run_lite(last)})
    week = utcnow() - timedelta(days=7)
    return {
        "key": team.key, "name": team.name, "order": team.order, "tagline": team.tagline, "description": team.description,
        "color": team.color, "icon": team.icon, "activated": team.key in activated_teams(tenant) or all(k in agents for k in team.agents),
        "agents": agent_rows, "workflows": workflows,
        "live": {"running": sum(1 for r in team_runs if r.status in ("queued", "running")),
                 "awaiting_approval": sum(1 for r in team_runs if r.status == "awaiting_approval"),
                 "runs_7d": sum(1 for r in team_runs if r.created_at and r.created_at >= week),
                 "last_run": _run_lite(team_runs[0], names) if team_runs else None},
    }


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
    return {"team": key, "run": run_out(run, names.get(run.pipeline_id or run.agent_id, "Run")), "events": events,
            "pending_approval": run.status == "awaiting_approval"}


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
              "captured_at", "score", "category", "owner", "reason", "status", "crm_status")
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


def _onboarding_overrides(body: ApplyBody, website: str) -> dict[str, dict[str, Any]]:
    values = {"cities": body.cities, "courses": body.courses, "seed_templates": body.seed_templates, "site_url": website,
              "feeds": body.feeds, "service_cities": body.cities, "active_courses": body.courses}
    out: dict[str, dict[str, Any]] = {}
    for kind, keys in SEO_ONBOARDING_KEYS.items():
        info = AGENT_KINDS.get(kind)
        if info is None:
            continue
        schema = {f["key"] for f in info.config_schema}
        cfg = {k: values[k] for k in keys if k in schema and values.get(k) not in (None, "", [])}
        if cfg:
            out[kind] = cfg
    return out


@router.post("/onboarding/apply")
async def onboarding_apply(body: ApplyBody, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    """Save the reviewed proposal: the workspace website, then activate the chosen rooms with those settings. Agents
    that already exist get the settings as a new config version (reversible from the agent's history)."""
    reg = get_registry()
    website = _clean_url(body.website)
    tenant = await db.get(Tenant, principal.tenant_id)
    tenant.website = tenant.website or website
    tenant.domain = tenant.domain or urlsplit(website).hostname
    overrides = _onboarding_overrides(body, website)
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
    audit(db, tenant_id=tenant.id, actor_type="user", actor_id=principal.user.id, action="onboarding.applied", entity="workspace",
          entity_id=tenant.id, detail={"message": f"Onboarding applied for {website}: rooms {', '.join(body.teams)}"})
    await db.commit()
    return {"reports": reports}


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


def _setup_gaps(reg: Registry, team: Team, agents: dict[str, Agent]) -> list[str]:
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
    if team.key in activated_teams(tenant) and not _setup_gaps(reg, team, agents) and not force:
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
                     seed_templates=proposal.get("seed_templates") or [], feeds=proposal.get("feeds") or [], teams=[team.key])
    await onboarding_apply(body, principal, db)
    agents = await _agents_by_kind(db, tenant.id)
    gaps = _setup_gaps(reg, team, agents)
    found_counts = {"pages_read": proposal.get("pages_read", 0), "cities": len(body.cities), "courses": len(body.courses),
                    "templates": len(body.seed_templates), "feeds": len(body.feeds)}
    if gaps:
        return {"status": "partial", "website": website, "found": found_counts, "missing": gaps,
                "message": f"Read {found_counts['pages_read']} page(s) of {website} but the site does not state "
                           f"{', '.join(g.split('.')[1] for g in gaps)}. Add them under Onboard a website."}
    return {"status": "configured", "website": website, "found": found_counts,
            "message": f"Read {found_counts['pages_read']} page(s) of {website} and set the room up from them."}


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

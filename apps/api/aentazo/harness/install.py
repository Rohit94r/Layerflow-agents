"""Activate a team (room) in a workspace: its datasets, one agent per primary agent (its manifest defaults + team
defaults + the client's overrides, validated and versioned) and its workflows as pipelines.

Idempotent: datasets are matched by slug, agents by kind, pipelines by name. Nothing existing is overwritten and no
data rows are created (datasets start empty; the agents fill them from real work)."""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.harness.registry import APPROVAL, Registry, Team, get_registry
from aentazo.core.db import utcnow
from aentazo.core.security import encrypt_secret
from aentazo.platform.autorun import FIRST_RUN_DELAY_MIN, room_state, save_room_state, switch_on
from aentazo.models import Agent, AgentVersion, Dataset, Pipeline, PipelineVersion, Tenant


class TeamNotFound(KeyError):
    pass


def resolve_refs(value: Any, datasets: dict[str, Dataset]) -> Any:
    """'@slug' → dataset id (unknown slugs become empty so a required setting shows as 'needs setup')."""
    if isinstance(value, str) and value.startswith("@"):
        ds = datasets.get(value[1:])
        return str(ds.id) if ds is not None else ""
    if isinstance(value, list):
        return [resolve_refs(v, datasets) for v in value]
    if isinstance(value, dict):
        return {k: resolve_refs(v, datasets) for k, v in value.items()}
    return value


def agents_needed(reg: Registry, team: Team) -> list[str]:
    """The team's own primary agents plus any primary agent its workflows use (e.g. the quality gate)."""
    keys = list(team.agents)
    for w in team.workflows:
        for s in w.steps:
            key = s.get("agent")
            if key and key != APPROVAL and s.get("type") != APPROVAL and key not in keys:
                keys.append(key)
    return keys


def team_of_agent(reg: Registry, key: str) -> Team | None:
    m = reg.get(key)
    return reg.teams.get(m.team) if m else None


async def activate_team(
    db: AsyncSession,
    tenant: Tenant,
    team_key: str,
    *,
    user_id: uuid.UUID | None = None,
    overrides: dict[str, dict[str, Any]] | None = None,
    check_quota: bool = True,
) -> dict[str, Any]:
    """Caller commits. Returns {datasets, agents, pipelines, skipped} with ids, so the dashboard can link them."""
    from aentazo.platform.catalog import AGENT_KINDS, validate_config

    reg = get_registry()
    team = reg.teams.get(team_key)
    if team is None:
        raise TeamNotFound(team_key)
    keys = agents_needed(reg, team)
    report: dict[str, Any] = {"team": team.key, "datasets": [], "agents": [], "pipelines": [], "skipped": []}

    # ---- datasets (this team's + those of other teams whose agents its workflows use)
    existing_ds = {d.slug: d for d in (await db.execute(select(Dataset).where(Dataset.tenant_id == tenant.id))).scalars()}
    specs: list[dict[str, Any]] = list(team.datasets)
    for key in keys:
        other = team_of_agent(reg, key)
        if other is not None and other.key != team.key:
            specs += [d for d in other.datasets if d["slug"] not in {s["slug"] for s in specs}]
    for spec in specs:
        ds = existing_ds.get(spec["slug"])
        if ds is None:
            ds = Dataset(tenant_id=tenant.id, name=spec.get("name") or spec["slug"], slug=spec["slug"], description=spec.get("description", ""),
                         key_field=spec["key_field"], fields=[dict(f) for f in spec["fields"]], public=bool(spec.get("public", False)))
            db.add(ds)
            await db.flush()
            existing_ds[ds.slug] = ds
            report["datasets"].append({"id": str(ds.id), "slug": ds.slug, "name": ds.name, "created": True})
        else:
            # A newer room version may add columns: append the missing ones, never drop or rename the client's.
            have = {f.get("key") for f in ds.fields or []}
            extra = [dict(f) for f in spec["fields"] if f["key"] not in have]
            if extra:
                ds.fields = [*(ds.fields or []), *extra]
                report["datasets"].append({"id": str(ds.id), "slug": ds.slug, "name": ds.name, "created": False,
                                           "fields_added": [f["key"] for f in extra]})
            else:
                report["skipped"].append(f"dataset {spec['slug']}")

    # ---- agents
    existing = {a.kind: a for a in (await db.execute(select(Agent).where(Agent.tenant_id == tenant.id))).scalars()}
    missing = [k for k in keys if k not in existing]
    if check_quota and missing:
        from aentazo.platform.plans import check_agents

        await check_agents(db, tenant, adding=len(missing))
    by_key: dict[str, Agent] = {}
    for key in keys:
        m = reg.get(key)
        if m is None or key not in AGENT_KINDS:
            report["skipped"].append(f"agent {key} (not registered)")
            continue
        agent = existing.get(key)
        if agent is None:
            home = team_of_agent(reg, key) or team
            cfg = {**home.defaults.get(key, {}), **(team.defaults.get(key, {}) if home is not team else {}), **((overrides or {}).get(key) or {})}
            config = validate_config(key, resolve_refs(cfg, existing_ds), require=False)
            info = AGENT_KINDS[key]
            agent = Agent(tenant_id=tenant.id, name=m.name, kind=key, description=m.description, config=config,
                          model=info.default_model or "fast", enabled=True, status="active", source="package",
                          package_key=f"team:{home.key}", catalog_key=None, tools=reg.tools_for(key),
                          limits={"timeout_s": m.budgets.timeout_s}, requires_approval=bool(reg.effects_for(key)))
            db.add(agent)
            await db.flush()
            db.add(AgentVersion(tenant_id=tenant.id, agent_id=agent.id, version=1, config=agent.config, model=agent.model,
                                note=f"Installed with the {team.name} (manifest v{m.version})", created_by=user_id))
            report["agents"].append({"id": str(agent.id), "key": key, "name": agent.name, "created": True})
        else:
            new_tools = [t for t in reg.tools_for(key) if t not in (agent.tools or [])]
            if new_tools and agent.source == "package":  # a newer agent version uses a new tool: add it, never remove one
                agent.tools = [*(agent.tools or []), *new_tools]
                report.setdefault("upgraded", []).append(f"{agent.name} can use {', '.join(new_tools)}")
            limit_s = int((agent.limits or {}).get("timeout_s") or 0)
            if agent.source == "package" and limit_s and limit_s < m.budgets.timeout_s:  # a newer version needs more time
                agent.limits = {**(agent.limits or {}), "timeout_s": m.budgets.timeout_s}
                report.setdefault("upgraded", []).append(f"{agent.name} time limit {limit_s}s → {m.budgets.timeout_s}s")
            report["skipped"].append(f"agent {key}")
            report["agents"].append({"id": str(agent.id), "key": key, "name": agent.name, "created": False})
        by_key[key] = agent

    # ---- workflows → pipelines
    existing_p = {p.name: p for p in (await db.execute(select(Pipeline).where(Pipeline.tenant_id == tenant.id))).scalars()}
    for w in team.workflows:
        pipe = existing_p.get(w.name)
        if pipe is not None:
            if w.autopilot and w.trigger == "schedule" and not room_state(tenant, team.key).get("autorun_init"):
                # An Autopilot installed before autorun existed was a manual button: make it run by itself, once.
                pipe.trigger_type, pipe.every_minutes = "schedule", w.every_minutes
                switch_on(pipe)
                save_room_state(tenant, team.key, autorun_init=True)
                report.setdefault("upgraded", []).append(f"{w.name} now runs by itself every {w.every_minutes} min")
            added = add_new_side_steps(pipe, w, by_key)
            if added:
                pipe.version = (pipe.version or 1) + 1
                db.add(PipelineVersion(tenant_id=tenant.id, pipeline_id=pipe.id, version=pipe.version, steps=pipe.steps,
                                       trigger={"type": pipe.trigger_type, "every_minutes": pipe.every_minutes}, created_by=user_id))
                report.setdefault("upgraded", []).append(f"{w.name} + {', '.join(added)}")
            report["skipped"].append(f"workflow {w.name}")
            report["pipelines"].append({"id": str(pipe.id), "key": w.key, "name": pipe.name, "created": False})
            continue
        steps = []
        ok = True
        for s in w.steps:
            if s.get("agent") == APPROVAL or s.get("type") == APPROVAL:
                steps.append({"id": uuid.uuid4().hex, "type": "approval", "agent_id": None, "overrides": {}, "condition": None,
                              "on_error": "stop", "retries": 0, "label": s.get("label") or "Approval"})
                continue
            agent = by_key.get(s["agent"])
            if agent is None:
                ok = False
                break
            steps.append({"id": uuid.uuid4().hex, "type": "agent", "agent_id": str(agent.id), "overrides": dict(s.get("overrides") or {}),
                          "condition": s.get("condition"), "on_error": s.get("on_error", "stop"), "retries": int(s.get("retries", 0)),
                          "label": s.get("label"), "side_step": bool(s.get("side_step", False))})
        if not ok:
            report["skipped"].append(f"workflow {w.name} (an agent is missing)")
            continue
        trigger = w.trigger
        autorun = bool(w.autopilot and trigger == "schedule")  # the room's Autopilot starts ON: set up once, it runs by itself
        pipe = Pipeline(tenant_id=tenant.id, name=w.name, description=w.description, steps=steps, trigger_type=trigger,
                        every_minutes=w.every_minutes if trigger == "schedule" else None,
                        webhook_token_enc=encrypt_secret(secrets.token_urlsafe(24)), require_approval=w.require_approval,
                        enabled=trigger != "schedule" or autorun,  # other schedules start paused; the Autopilot is on
                        next_run_at=(utcnow() + timedelta(minutes=FIRST_RUN_DELAY_MIN if autorun else (w.every_minutes or 60))
                                     if trigger == "schedule" else None))
        db.add(pipe)
        await db.flush()
        db.add(PipelineVersion(tenant_id=tenant.id, pipeline_id=pipe.id, version=1, steps=pipe.steps,
                               trigger={"type": trigger, "every_minutes": pipe.every_minutes}, created_by=user_id))
        report["pipelines"].append({"id": str(pipe.id), "key": w.key, "name": pipe.name, "created": True})
        if autorun:
            save_room_state(tenant, team.key, autorun_init=True)
            report["autorun"] = {"enabled": True, "every_minutes": pipe.every_minutes, "next_run_at": pipe.next_run_at.isoformat()}
    # An Autopilot replaces older workflows of the room: switch their schedules off so nothing runs twice.
    retired = {n for w in team.workflows for n in w.replaces}
    for name in retired:
        old = existing_p.get(name)
        if old is not None and old.enabled and old.trigger_type in ("schedule", "continuous"):
            old.enabled = False
            report.setdefault("upgraded", []).append(f"{name} is now part of the Autopilot (its own schedule is off)")

    report["linked"] = await link_datasets(db, tenant, reg, existing_ds, user_id)

    settings = dict(tenant.settings or {})
    teams = dict(settings.get("aentazo_teams") or {})
    teams[team.key] = {"at": utcnow().isoformat(), "agents": [a["key"] for a in report["agents"]]}
    settings["aentazo_teams"] = teams
    tenant.settings = settings
    tenant.modules = list(dict.fromkeys([*(tenant.modules or []), "teams"]))
    report["skills"] = await seed_playbooks(db, tenant, team.key, user_id)
    return report


def add_new_side_steps(pipe: Pipeline, w: Any, by_key: dict[str, Agent]) -> list[str]:
    """A newer room version added a side step (research that never changes what flows on, e.g. Understand your
    business) to a workflow this workspace already has: insert it where the room puts it. Only side steps, and only
    once: a step whose agent is already in the pipeline is left alone, so the client's own edits stay."""
    have = {str(s.get("agent_id")) for s in pipe.steps or []}
    steps = list(pipe.steps or [])
    added: list[str] = []
    for idx, s in enumerate(w.steps):
        if not s.get("side_step") or s.get("agent") not in by_key:
            continue
        agent = by_key[s["agent"]]
        if str(agent.id) in have:
            continue
        before = [by_key[x["agent"]].id for x in w.steps[:idx] if x.get("agent") in by_key]
        pos = 0
        for i, st in enumerate(steps):
            if st.get("agent_id") in {str(b) for b in before}:
                pos = i + 1
        steps.insert(pos, {"id": uuid.uuid4().hex, "type": "agent", "agent_id": str(agent.id), "overrides": dict(s.get("overrides") or {}),
                           "condition": s.get("condition"), "on_error": s.get("on_error", "stop"), "retries": int(s.get("retries", 0)),
                           "label": s.get("label"), "side_step": True})
        have.add(str(agent.id))
        added.append(s.get("label") or agent.name)
    if added:
        pipe.steps = steps
    return added


async def link_datasets(db: AsyncSession, tenant: Tenant, reg: Registry, datasets: dict[str, Dataset],
                        user_id: uuid.UUID | None) -> list[str]:
    """Rooms that work together find each other: an agent setting whose team default is '@slug' but is still empty
    (the dataset did not exist when its room was activated, e.g. the SEO Topic Finder's competitor topics before the
    Web Scraper Room) is filled now. Only empty settings are touched, so a client's choice is never overwritten."""
    linked: list[str] = []
    agents = {a.kind: a for a in (await db.execute(select(Agent).where(Agent.tenant_id == tenant.id))).scalars()}
    for team in reg.teams.values():
        for key, defaults in team.defaults.items():
            agent = agents.get(key)
            if agent is None:
                continue
            fill = {k: str(datasets[v[1:]].id) for k, v in defaults.items()
                    if isinstance(v, str) and v.startswith("@") and v[1:] in datasets and not (agent.config or {}).get(k)}
            if not fill:
                continue
            agent.config = {**(agent.config or {}), **fill}
            agent.version = (agent.version or 1) + 1
            db.add(AgentVersion(tenant_id=tenant.id, agent_id=agent.id, version=agent.version, config=agent.config, model=agent.model,
                                note="Linked to " + ", ".join(datasets[defaults[k][1:]].name for k in fill), created_by=user_id))
            linked += [f"{agent.name}.{k}" for k in fill]
    return linked


def activated_teams(tenant: Tenant) -> dict[str, Any]:
    return dict((tenant.settings or {}).get("aentazo_teams") or {})


BUILTIN_NOTE = "Built-in playbook update"


def _playbook(path: Path) -> dict[str, Any] | None:
    """One built-in playbook file: a small front matter (title, description, agents) and the procedure as the body."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    _, fm, body = text.split("---", 2)
    meta: dict[str, Any] = {}
    for line in fm.strip().splitlines():
        k, _, v = line.partition(":")
        v = v.strip()
        meta[k.strip()] = [x.strip() for x in v.strip("[]").split(",") if x.strip()] if v.startswith("[") else v
    return {"name": path.stem, "title": meta.get("title", path.stem), "description": meta.get("description", ""),
            "agents": meta.get("agents") or [], "body": body.strip()}


async def seed_playbooks(db: AsyncSession, tenant: Tenant, team_key: str, user_id: uuid.UUID | None) -> list[str]:
    """Give the room's agents their built-in playbooks (config/skills/<team>/*.md) as workspace brain skills. Existing
    skills are never overwritten, so anything the owner edited or archived stays as they left it."""
    from aentazo.brain import skills as brain_skills
    from aentazo.brain.memory import BrainError
    from aentazo.core.config import get_settings

    folder = get_settings().config_dir / "skills" / team_key
    if not folder.is_dir():
        return []
    added = []
    for path in sorted(folder.glob("*.md")):
        pb = _playbook(path)
        if pb is None:
            continue
        try:
            await brain_skills.create(db, tenant.id, name=pb["name"], title=pb["title"], body=pb["body"], description=pb["description"],
                                      agents=pb["agents"], source="user", created_by=user_id)
            added.append(pb["name"])
        except BrainError as exc:
            if exc.code != "skill_exists":
                raise
            row = await brain_skills.get(db, tenant.id, pb["name"])
            if row.status == "archived" or row.body == pb["body"]:
                continue
            latest = (await brain_skills.versions(db, tenant.id, pb["name"]))[0]
            if row.version == 1 or latest.note == BUILTIN_NOTE:  # never edited by the owner: ship the improved playbook
                await brain_skills.patch(db, tenant.id, pb["name"], body=pb["body"], title=pb["title"], description=pb["description"],
                                         agents=pb["agents"], note=BUILTIN_NOTE, created_by=user_id)
                added.append(pb["name"])
    return added


async def sync_installed_rooms(db: AsyncSession) -> list[str]:
    """After a deploy: every room a workspace already activated gets what a newer room version added (new
    workflows, agents and datasets). Idempotent and additive only: nothing the client created or changed is touched,
    and quotas are not checked (the room was already granted). Caller commits. Returns "workspace: room" lines."""
    done: list[str] = []
    reg = get_registry()
    for tenant in list((await db.execute(select(Tenant))).scalars()):
        for key in list(((tenant.settings or {}).get("aentazo_teams") or {}).keys()):
            if key not in reg.teams:
                continue
            report = await activate_team(db, tenant, key, check_quota=False)
            added = ([p["name"] for p in report["pipelines"] if p["created"]] + [a["key"] for a in report["agents"] if a["created"]]
                     + list(report.get("upgraded") or []))
            if added:
                done.append(f"{tenant.slug}: {key} + {', '.join(added)}")
    return done

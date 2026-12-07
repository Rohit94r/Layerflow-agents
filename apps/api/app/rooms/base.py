"""The Room definition and the installer every room shares.

A room is a ready-made team: datasets + agents (an engine kind and its config) + pipelines (the agents in order, with
a trigger). Installing a room into a workspace creates whatever is missing and reuses anything that already exists by
name/slug: it never duplicates or overwrites a client's edits, so installing twice is safe.

Config values may use placeholders, filled at install time:
  "@<dataset slug>"       -> that dataset's id (e.g. "@keywords")
  "{{room.<input key>}}"  -> the value the operator typed for that room input, or the input's default.
                             If the whole value is the placeholder, the raw value is used (lists stay lists).
  "{{site_url}}"          -> https://<workspace domain>    "{{workspace}}" -> the workspace name
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.security import encrypt_secret
from app.models import Agent, AgentVersion, Dataset, Pipeline, PipelineVersion, Tenant
from app.platform.catalog import validate_config

DAY = 1440
WEEK = 7 * DAY


def field_(key: str, label: str, type: str = "text", **kw: Any) -> dict[str, Any]:
    """A dataset field or a room input (same shape as ConfigField in apps/web/lib/platform-types.ts)."""
    return {"key": key, "label": label, "type": type, **kw}


@dataclass(frozen=True)
class Room:
    key: str
    name: str
    tagline: str
    description: str
    icon: str
    version: str
    inputs: list[dict[str, Any]]            # asked when installing (all optional; editable later in each agent)
    setup: list[dict[str, str]]             # checklist shown after install: {"title", "detail", "link"}
    datasets: list[dict[str, Any]] = field(default_factory=list)
    agents: list[dict[str, Any]] = field(default_factory=list)
    pipelines: list[dict[str, Any]] = field(default_factory=list)
    modules: tuple[str, ...] = ("pipelines", "datasets")

    def out(self, installed: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "key": self.key, "name": self.name, "tagline": self.tagline, "description": self.description, "icon": self.icon,
            "version": self.version, "inputs": self.inputs, "setup": self.setup,
            "agents": [{"name": a["name"], "kind": a["kind"], "description": a.get("description", "")} for a in self.agents],
            "pipelines": [{"name": p["name"], "description": p.get("description", ""), "steps": [_step_name(s) for s in p["steps"]],
                           "trigger": trigger_label(p), "require_approval": p.get("require_approval", False)} for p in self.pipelines],
            "datasets": [d["name"] for d in self.datasets],
            "installed": None if not installed else {**installed, "upgrade_available": installed.get("version") != self.version},
        }


def _step_name(step: str | dict[str, Any]) -> str:
    return step if isinstance(step, str) else step.get("agent") or step.get("label") or "Approval"


def trigger_label(p: dict[str, Any]) -> str:
    if p.get("trigger") == "schedule":
        m = int(p["every_minutes"])
        if m % WEEK == 0:
            return "Weekly" if m == WEEK else f"Every {m // WEEK} weeks"
        return ("Daily" if m == DAY else f"Every {m // DAY} days") if m % DAY == 0 else f"Every {m // 60} h" if m % 60 == 0 else f"Every {m} min"
    return "Webhook" if p.get("trigger") == "webhook" else "Manual"


_ROOM_VAR = re.compile(r"\{\{\s*(room\.[a-z_]+|site_url|workspace)\s*\}\}")


def _fill(value: Any, vars_: dict[str, Any], datasets: dict[str, Dataset]) -> Any:
    if isinstance(value, str):
        if value.startswith("@") and value[1:] in datasets:
            return str(datasets[value[1:]].id)
        whole = _ROOM_VAR.fullmatch(value.strip())
        if whole:
            return vars_.get(whole.group(1), "")
        return _ROOM_VAR.sub(lambda m: str(vars_.get(m.group(1), "") if not isinstance(vars_.get(m.group(1)), list)
                                          else ", ".join(vars_[m.group(1)])), value)
    if isinstance(value, list):
        return [_fill(v, vars_, datasets) for v in value]
    if isinstance(value, dict):
        return {k: _fill(v, vars_, datasets) for k, v in value.items()}
    return value


def _vars(room: Room, tenant: Tenant, inputs: dict[str, Any]) -> dict[str, Any]:
    site = tenant.website or (f"https://{tenant.domain}" if tenant.domain else "")
    out: dict[str, Any] = {"site_url": site.rstrip("/"), "workspace": tenant.name}
    for spec in room.inputs:
        given = inputs.get(spec["key"])
        out[f"room.{spec['key']}"] = given if given not in (None, "", []) else spec.get("default", "")
    if "room.site_url" in out and not out["room.site_url"]:
        out["room.site_url"] = out["site_url"]
    for k, v in out.items():  # input defaults may themselves use {{workspace}} / {{site_url}}
        if isinstance(v, str) and "{{" in v:
            out[k] = v.replace("{{workspace}}", tenant.name).replace("{{site_url}}", out["site_url"])
    return out


def _pipeline_step(spec: str | dict[str, Any], by_name: dict[str, Agent]) -> dict[str, Any]:
    spec = {"agent": spec} if isinstance(spec, str) else dict(spec)
    stype = spec.get("type", "agent")
    return {"id": uuid.uuid4().hex, "type": stype, "agent_id": str(by_name[spec["agent"]].id) if stype == "agent" else None,
            "overrides": {}, "condition": spec.get("condition"), "on_error": spec.get("on_error", "stop"), "retries": spec.get("retries", 0),
            "label": spec.get("label")}


async def install(db: AsyncSession, tenant: Tenant, room: Room, inputs: dict[str, Any] | None = None, *,
                  check_quota: bool = True) -> dict[str, list[Any]]:
    """Create the room's missing datasets, agents and pipelines in `tenant`. Caller records the install and commits."""
    from app.platform.catalog import AGENT_KINDS
    from app.platform.tools import KIND_TOOLS

    vars_ = _vars(room, tenant, inputs or {})
    result: dict[str, list[Any]] = {"datasets": [], "agents": [], "pipelines": [], "skipped": []}
    if check_quota:
        from app.platform.plans import check_agents

        have = set((await db.execute(select(Agent.name).where(Agent.tenant_id == tenant.id))).scalars())
        await check_agents(db, tenant, adding=sum(1 for a in room.agents if a["name"] not in have))

    datasets = {d.slug: d for d in (await db.execute(select(Dataset).where(Dataset.tenant_id == tenant.id))).scalars()}
    for spec in room.datasets:
        if spec["slug"] in datasets:
            result["skipped"].append(spec["name"])
            continue
        ds = Dataset(tenant_id=tenant.id, name=spec["name"], slug=spec["slug"], description=spec.get("description", ""),
                     key_field=spec["key_field"], fields=[dict(f) for f in spec["fields"]], public=spec.get("public", False))
        db.add(ds)
        await db.flush()
        datasets[ds.slug] = ds
        result["datasets"].append(ds)

    agents = {a.name: a for a in (await db.execute(select(Agent).where(Agent.tenant_id == tenant.id))).scalars()}
    for spec in room.agents:
        if spec["name"] in agents:
            result["skipped"].append(spec["name"])
            continue
        info = AGENT_KINDS[spec["kind"]]
        agent = Agent(tenant_id=tenant.id, name=spec["name"], kind=spec["kind"], description=spec.get("description", ""),
                      config=validate_config(spec["kind"], _fill(spec.get("config", {}), vars_, datasets), require=False),
                      model=spec.get("model") or info.default_model or "fast", enabled=True, status="active",
                      source="package", package_key=room.key, tools=list(KIND_TOOLS.get(spec["kind"], [])), limits={})
        db.add(agent)
        await db.flush()
        db.add(AgentVersion(tenant_id=tenant.id, agent_id=agent.id, version=1, config=agent.config, model=agent.model,
                            note=f"Installed by {room.name} v{room.version}"))
        agents[agent.name] = agent
        result["agents"].append(agent)

    pipes = set((await db.execute(select(Pipeline.name).where(Pipeline.tenant_id == tenant.id))).scalars())
    for spec in room.pipelines:
        if spec["name"] in pipes:
            result["skipped"].append(spec["name"])
            continue
        trigger = spec.get("trigger", "manual")
        every = int(spec["every_minutes"]) if trigger == "schedule" else None
        pipe = Pipeline(tenant_id=tenant.id, name=spec["name"], description=spec.get("description", ""),
                        steps=[_pipeline_step(s, agents) for s in spec["steps"]], trigger_type=trigger, every_minutes=every,
                        webhook_token_enc=encrypt_secret(secrets.token_urlsafe(24)), require_approval=spec.get("require_approval", False),
                        # enabled=False: the schedule waits until the client finishes the setup checklist and switches it on.
                        enabled=spec.get("enabled", True), next_run_at=utcnow() + timedelta(minutes=every) if every else None)
        db.add(pipe)
        await db.flush()
        db.add(PipelineVersion(tenant_id=tenant.id, pipeline_id=pipe.id, version=1, steps=pipe.steps,
                               trigger={"type": trigger, "every_minutes": every}))
        result["pipelines"].append(pipe)

    tenant.modules = list(dict.fromkeys([*(tenant.modules or []), *room.modules]))
    return result

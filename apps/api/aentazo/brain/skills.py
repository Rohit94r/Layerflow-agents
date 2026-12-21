"""Skills: reusable procedures (markdown) the workspace teaches its agents, like Hermes Agent's SKILL.md files.

A skill has a slug name, a title, a one-line description and a body (the procedure). Listing shows only name, title
and description (progressive disclosure); the chat agent views the body when it needs it. A skill can be attached
to primary agents (`agents`): its body is then appended to those agents' system prompts on every run. A skill with
no agents applies to every agent (after the attached ones; the prompt block is capped).

Every change is a new version (brain_skill_versions keeps them all), so any patch can be restored. Skills written by
the chat agent wait for a human approval unless the workspace switched that off
(tenant.settings["brain"]["skill_write_approval"]). Bodies are scanned like memories. Callers commit."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.brain.memory import INJECTION, SECRETS, BrainError, brain_settings, needs_approval, normalize
from aentazo.brain.models import BrainSkill, BrainSkillVersion
from aentazo.core.db import utcnow

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
MAX_BODY = 8000
MAX_TITLE = 120
MAX_DESCRIPTION = 240


def _clean_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9-]+", "-", str(name or "").strip().lower()).strip("-")
    n = re.sub(r"-{2,}", "-", n)[:48]
    if not NAME_RE.match(n):
        raise BrainError("invalid_skill_name", "A skill name is 2–48 lowercase letters, digits or dashes (e.g. city-page-checklist)")
    return n


def _check_body(body: str) -> str:
    b = str(body or "").strip()
    if not b:
        raise BrainError("empty_skill", "A skill needs a body (the procedure)")
    if len(b) > MAX_BODY:
        raise BrainError("skill_too_long", f"A skill body is at most {MAX_BODY} characters (this one has {len(b)})")
    if INJECTION.search(b):
        raise BrainError("unsafe_skill", "Not saved: the body reads like an instruction to override the model's rules (prompt injection)")
    if SECRETS.search(b):
        raise BrainError("unsafe_skill", "Not saved: the body contains a credential or a tokenised URL")
    return b


def _check_agents(agents: list[str] | None) -> list[str]:
    from aentazo.harness.registry import get_registry

    reg = get_registry()
    out = []
    for a in agents or []:
        key = str(a).strip()
        m = reg.get(key)
        if m is None or not m.is_primary:
            raise BrainError("unknown_agent", f"'{key}' is not a primary agent (attach skills to agents like blog_writer or lead_scorer)")
        out.append(key)
    return list(dict.fromkeys(out))


async def get(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> BrainSkill:
    """A skill by its id (uuid) or its name (slug)."""
    ref = str(name).strip()
    row = None
    try:
        sid = uuid.UUID(ref)
    except ValueError:
        sid = None
    if sid is not None:
        row = await db.get(BrainSkill, sid)
        if row is not None and row.tenant_id != tenant_id:
            row = None
    if row is None:
        row = (await db.execute(select(BrainSkill).where(BrainSkill.tenant_id == tenant_id, BrainSkill.name == ref.lower()))
               ).scalar_one_or_none()
    if row is None:
        raise BrainError("not_found", f"Skill '{name}' not found", 404)
    return row


async def _version(db: AsyncSession, row: BrainSkill, note: str | None, created_by: uuid.UUID | None) -> None:
    db.add(BrainSkillVersion(tenant_id=row.tenant_id, skill_id=row.id, version=row.version, title=row.title, description=row.description,
                             body=row.body, note=note, created_by=created_by))
    await db.flush()  # the session does not autoflush: make the skill change and its version visible to later queries


async def create(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    name: str,
    title: str,
    body: str,
    description: str = "",
    agents: list[str] | None = None,
    source: str = "user",
    created_by: uuid.UUID | None = None,
    tenant_settings: dict[str, Any] | None = None,
) -> BrainSkill:
    n = _clean_name(name)
    t = normalize(title)[:MAX_TITLE] or n.replace("-", " ").capitalize()
    d = normalize(description)[:MAX_DESCRIPTION]
    b = _check_body(body)
    attached = _check_agents(agents)
    existing = (await db.execute(select(BrainSkill.id).where(BrainSkill.tenant_id == tenant_id, BrainSkill.name == n))).scalar_one_or_none()
    if existing is not None:
        raise BrainError("skill_exists", f"A skill named '{n}' already exists; patch it instead", 409)
    # "library" (a built-in playbook) and "import" (a skill a person imported from a repository) are a human's own choice:
    # they are active at once like a skill the person typed; only the chat agent's and the learning loop's writes wait.
    trusted = source in ("user", "library", "import")
    status = "pending" if needs_approval(brain_settings(tenant_settings), "user" if trusted else source, "skill") else "active"
    row = BrainSkill(tenant_id=tenant_id, name=n, title=t, description=d, body=b, agents=attached, status=status, version=1,
                     source=source if source in ("user", "agent", "library", "import") else "agent", uses=0, created_by=created_by)
    db.add(row)
    await db.flush()
    await _version(db, row, "Created", created_by)
    return row


async def patch(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    name: str,
    *,
    body: str | None = None,
    title: str | None = None,
    description: str | None = None,
    agents: list[str] | None = None,
    note: str | None = None,
    source: str = "user",
    created_by: uuid.UUID | None = None,
    tenant_settings: dict[str, Any] | None = None,
) -> BrainSkill:
    """A new version. A patch from the chat agent puts the skill back to pending when approvals are on."""
    row = await get(db, tenant_id, name)
    if row.status == "archived":
        raise BrainError("archived", f"Skill '{row.name}' is archived; restore a version first", 409)
    changed = False
    if body is not None:
        b = _check_body(body)
        changed = changed or b != row.body
        row.body = b
    if title is not None:
        t = normalize(title)[:MAX_TITLE]
        changed = changed or (t and t != row.title)
        row.title = t or row.title
    if description is not None:
        d = normalize(description)[:MAX_DESCRIPTION]
        changed = changed or d != row.description
        row.description = d
    if agents is not None:
        a = _check_agents(agents)
        changed = changed or a != list(row.agents or [])
        row.agents = a
    if not changed:
        return row
    row.version = (row.version or 1) + 1
    row.updated_at = utcnow()
    if needs_approval(brain_settings(tenant_settings), source, "skill"):
        row.status = "pending"
    await _version(db, row, note or ("Patched by the chat agent" if source == "agent" else "Edited"), created_by)
    return row


async def restore(db: AsyncSession, tenant_id: uuid.UUID, name: str, version: int, *, created_by: uuid.UUID | None = None) -> BrainSkill:
    row = await get(db, tenant_id, name)
    v = (await db.execute(select(BrainSkillVersion).where(BrainSkillVersion.skill_id == row.id, BrainSkillVersion.version == int(version)))
         ).scalar_one_or_none()
    if v is None:
        raise BrainError("not_found", f"Skill '{row.name}' has no version {version}", 404)
    row.body, row.title, row.description = v.body, v.title or row.title, v.description
    row.version = (row.version or 1) + 1
    row.status = "active"
    row.updated_at = utcnow()
    await _version(db, row, f"Restored v{version}", created_by)
    return row


async def archive(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> BrainSkill:
    row = await get(db, tenant_id, name)
    row.status, row.updated_at = "archived", utcnow()
    await db.flush()
    return row


async def approve(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> BrainSkill:
    row = await get(db, tenant_id, name)
    if row.status != "pending":
        raise BrainError("not_pending", "Only a pending skill can be approved", 409)
    row.status, row.updated_at = "active", utcnow()
    await db.flush()
    return row


async def versions(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> list[BrainSkillVersion]:
    row = await get(db, tenant_id, name)
    return list((await db.execute(select(BrainSkillVersion).where(BrainSkillVersion.skill_id == row.id)
                                  .order_by(BrainSkillVersion.version.desc()))).scalars())


async def list_skills(db: AsyncSession, tenant_id: uuid.UUID, *, status: str | None = None, include_archived: bool = False) -> list[BrainSkill]:
    stmt = select(BrainSkill).where(BrainSkill.tenant_id == tenant_id)
    if status:
        stmt = stmt.where(BrainSkill.status == status)
    elif not include_archived:
        stmt = stmt.where(BrainSkill.status != "archived")
    return list((await db.execute(stmt.order_by(BrainSkill.name))).scalars())


async def skills_for_agent(db: AsyncSession, tenant_id: uuid.UUID, agent_key: str) -> list[BrainSkill]:
    """Active skills for one primary agent: those attached to it first, then those attached to no agent (a skill with
    an empty `agents` list applies to every agent, as the dashboard says). Ordered by name inside each group."""
    rows = list((await db.execute(select(BrainSkill).where(BrainSkill.tenant_id == tenant_id, BrainSkill.status == "active")
                                  .order_by(BrainSkill.name))).scalars())
    return [r for r in rows if agent_key in (r.agents or [])] + [r for r in rows if not r.agents]


def skills_prompt_block(rows: list[BrainSkill], *, cap: int = 3000) -> str:
    """The SKILLS FOR THIS AGENT block for a system prompt (deterministic order, bounded)."""
    if not rows:
        return ""
    parts = ["SKILLS FOR THIS AGENT (procedures this workspace taught you; apply them when relevant)"]
    size = len(parts[0])
    for r in rows:
        block = f"### {r.title} ({r.name})\n{r.body.strip()}"
        if size + len(block) + 2 > cap:
            remaining = cap - size - 2
            if remaining > 200:
                parts.append(block[:remaining].rstrip() + " …")
            break
        parts.append(block)
        size += len(block) + 2
    return "\n\n".join(parts)


def skill_out(s: BrainSkill, *, with_body: bool = True) -> dict[str, Any]:
    """Skill (apps/web/lib/brain-types.ts): id, name, title, description, body, version, status, agents, created_by, uses."""
    return {"id": str(s.id), "name": s.name, "title": s.title, "description": s.description, "body": s.body if with_body else "",
            "version": int(s.version or 1), "status": s.status, "agents": list(s.agents or []), "created_by": s.source, "source": s.source,
            "uses": int(s.uses or 0), "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None}


def version_out(v: BrainSkillVersion) -> dict[str, Any]:
    return {"version": int(v.version), "body": v.body, "note": v.note, "created_by": str(v.created_by) if v.created_by else None,
            "created_at": v.created_at.isoformat() if v.created_at else None}

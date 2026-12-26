"""The workspace brain API (mounted at /api/v1). Wire format = apps/web/lib/brain-types.ts; change both together.

    Memory        {id, scope, kind, text, status, source, source_ref, uses, created_at, updated_at}
    Skill         {id, name, title, description, body, version, status, agents, created_by, source, uses, created_at, updated_at}
    SkillVersion  {version, body, note, created_by, created_at}
    Session       {id, scope, title, created_at, updated_at, message_count}
    Message       {id, role, content, steps, actions, created_at}   (assistant replies carry their tool steps + actions)
    ChatStep      {thought, tool, args, result_summary, ok}
    ChatAction    {kind: run_started | memory_added | skill_created | schedule_set, label, link}
    ChatResponse  {session_id, reply, steps, actions}
    SearchHit     {session_id, message_id, role, snippet, title, scope, created_at}
    BrainSettings {memory_write_approval, skill_write_approval, learning_enabled}

Routes:
    GET  /brain/memory?scope=&status=       {items: Memory[]}          POST /brain/memory {scope, kind, text}
    PATCH/DELETE /brain/memory/{id}                                     POST /brain/memory/{id}/approve | /reject
    GET  /brain/skills                      {items: Skill[]}           POST /brain/skills {name, title, description, body, agents}
    GET/PATCH/DELETE /brain/skills/{id}     (id or name)               GET  /brain/skills/{id}/versions {items}
    POST /brain/skills/{id}/versions/{n}/restore                       POST /brain/skills/{id}/approve
    GET  /brain/sessions?scope=             {items: Session[]}         GET  /brain/sessions/{id} {session, messages}
    GET  /brain/search?q=                   {items: SearchHit[]}
    GET/PATCH /brain/settings               BrainSettings
    POST /brain/chat {scope, message, session_id?} → ChatResponse

Reads need `view`; memory/skill writes and settings need `agents.manage`; chat needs `view` (each tool inside the chat
checks its own permission, e.g. starting a run needs `agents.run`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.brain import chat as chat_mod
from aentazo.brain import memory as mem
from aentazo.brain import skills as sk
from aentazo.brain.memory import BrainError
from aentazo.brain.models import ChatMessage, ChatSession
from aentazo.core.audit import audit
from aentazo.core.deps import Principal, current_principal, get_db, require
from aentazo.core.errors import ApiError
from aentazo.models import Tenant

router = APIRouter(tags=["brain"])


def _err(exc: BrainError) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message)


class MemoryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(min_length=1, max_length=2000)
    scope: str = "workspace"
    kind: str = "fact"


class MemoryPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str | None = Field(default=None, max_length=2000)
    kind: str | None = None
    scope: str | None = None


class SkillIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=2, max_length=60)
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=400)
    body: str = Field(min_length=1, max_length=20000)
    agents: list[str] = Field(default_factory=list, max_length=30)


class SkillPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=400)
    body: str | None = Field(default=None, max_length=20000)
    agents: list[str] | None = Field(default=None, max_length=30)
    note: str | None = Field(default=None, max_length=300)


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    memory_write_approval: bool | None = None
    skill_write_approval: bool | None = None
    learning_enabled: bool | None = None


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: str = Field(min_length=1, max_length=4000)
    scope: str | None = "workspace"
    session_id: str | None = None


def _audit(db: AsyncSession, principal: Principal, action: str, entity_id: Any, message: str) -> None:
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action=action, entity="brain",
          entity_id=str(entity_id) if entity_id is not None else None, detail={"message": message})


# ---------------------------------------------------------------- memory
@router.get("/brain/memory")
async def list_memory(scope: str | None = None, status: str | None = None, q: str | None = None,
                      principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    try:
        scope_ = mem.check_scope(scope) if scope else None
    except BrainError as exc:
        raise _err(exc) from exc
    rows = await mem.list_memories(db, principal.tenant_id, scope=scope_, status=status, q=q)
    return {"items": [mem.memory_out(r) for r in rows]}


@router.post("/brain/memory")
async def add_memory(body: MemoryIn, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row, created = await mem.add(db, principal.tenant_id, text=body.text, scope=body.scope, kind=body.kind, source="user",
                                     created_by=principal.user.id, tenant_settings=principal.tenant.settings)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.memory_added" if created else "brain.memory_reinforced", row.id, f"Memory ({row.scope}): {row.text[:120]}")
    await db.commit()
    return mem.memory_out(row)


@router.patch("/brain/memory/{memory_id}")
async def patch_memory(memory_id: str, body: MemoryPatch, principal: Principal = Depends(require("agents.manage")),
                       db: AsyncSession = Depends(get_db)):
    try:
        row = await mem.patch(db, principal.tenant_id, memory_id, text=body.text, kind=body.kind, scope=body.scope, source="user")
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.memory_updated", row.id, f"Memory ({row.scope}) updated")
    await db.commit()
    return mem.memory_out(row)


@router.delete("/brain/memory/{memory_id}", status_code=204)
async def delete_memory(memory_id: str, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row = await mem.remove(db, principal.tenant_id, memory_id)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.memory_removed", row.id, f"Memory removed: {row.text[:120]}")
    await db.commit()
    return Response(status_code=204)


@router.post("/brain/memory/{memory_id}/approve")
async def approve_memory(memory_id: str, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row = await mem.approve(db, principal.tenant_id, memory_id)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.memory_approved", row.id, f"Memory approved: {row.text[:120]}")
    await db.commit()
    return mem.memory_out(row)


@router.post("/brain/memory/{memory_id}/reject")
async def reject_memory(memory_id: str, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row = await mem.reject(db, principal.tenant_id, memory_id)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.memory_rejected", row.id, f"Memory rejected: {row.text[:120]}")
    await db.commit()
    return mem.memory_out(row)


# ---------------------------------------------------------------- skills
@router.get("/brain/skills")
async def list_skills(status: str | None = None, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return {"items": [sk.skill_out(r) for r in await sk.list_skills(db, principal.tenant_id, status=status)]}


@router.post("/brain/skills")
async def create_skill(body: SkillIn, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row = await sk.create(db, principal.tenant_id, name=body.name, title=body.title, description=body.description, body=body.body,
                              agents=body.agents, source="user", created_by=principal.user.id, tenant_settings=principal.tenant.settings)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.skill_created", row.id, f"Skill {row.name} created")
    await db.commit()
    return sk.skill_out(row)


class LibraryInstall(BaseModel):
    model_config = ConfigDict(extra="ignore")
    names: list[str] = Field(default_factory=list, max_length=100)
    room: str | None = Field(default=None, max_length=40)  # every playbook of this room ("Upskill this room")


class SkillImport(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(min_length=10, max_length=500)
    agents: list[str] = Field(default_factory=list, max_length=30)
    replace: bool = False


@router.get("/brain/skills/library")
async def skill_library(room: str | None = None, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """The built-in playbooks (config/skills/<room>/*.md) with whether this workspace has each one installed."""
    from aentazo.brain.importer import library_state

    items = await library_state(db, principal.tenant_id, room)
    return {"items": items, "installed": sum(1 for i in items if i["installed"]), "total": len(items)}


@router.post("/brain/skills/library/install")
async def install_library_skills(body: LibraryInstall, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    """Install playbooks by name, or every playbook of a room (`room`), as active workspace skills. Already installed ones are
    left exactly as the workspace has them."""
    from aentazo.brain.importer import install_library, library

    names = list(body.names)
    if body.room:
        names += [pb["name"] for pb in library() if pb["room"] == body.room]
    if not names:
        raise ApiError(422, "nothing_to_install", "Name the skills to install, or a room")
    try:
        out = await install_library(db, principal.tenant_id, names, principal.user.id)
    except BrainError as exc:
        raise _err(exc) from exc
    if out["installed"]:
        _audit(db, principal, "brain.skill_created", None, f"Installed {len(out['installed'])} skill(s) from the library: {', '.join(out['installed'][:8])}")
    await db.commit()
    return out


@router.post("/brain/skills/import")
async def import_skills_route(body: SkillImport, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    """Import SKILL.md skills from a public GitHub repository, folder or file (or any https .md link). Markdown is only read,
    never run; every body passes the usual safety checks. `agents` attaches them (empty = the agents the file names, else all)."""
    from aentazo.brain.importer import import_skills
    from aentazo.platform.net import new_fetcher

    try:
        sk._check_agents(body.agents)
    except BrainError as exc:
        raise _err(exc) from exc
    fetcher = new_fetcher()
    try:
        out = await import_skills(db, principal.tenant_id, body.url, agents=body.agents, replace=body.replace, user_id=principal.user.id,
                                  fetcher=fetcher)
    except BrainError as exc:
        raise _err(exc) from exc
    finally:
        await fetcher.close()
    if out["imported"] or out["updated"]:
        _audit(db, principal, "brain.skill_created", None,
               f"Imported {len(out['imported'])} skill(s), updated {len(out['updated'])} from {body.url[:200]}")
    await db.commit()
    return out


@router.get("/brain/skills/{skill_id}")
async def get_skill(skill_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    try:
        return sk.skill_out(await sk.get(db, principal.tenant_id, skill_id))
    except BrainError as exc:
        raise _err(exc) from exc


@router.patch("/brain/skills/{skill_id}")
async def patch_skill(skill_id: str, body: SkillPatch, principal: Principal = Depends(require("agents.manage")),
                      db: AsyncSession = Depends(get_db)):
    try:
        row = await sk.patch(db, principal.tenant_id, skill_id, body=body.body, title=body.title, description=body.description,
                             agents=body.agents, note=body.note, source="user", created_by=principal.user.id,
                             tenant_settings=principal.tenant.settings)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.skill_updated", row.id, f"Skill {row.name} is now v{row.version}")
    await db.commit()
    return sk.skill_out(row)


@router.delete("/brain/skills/{skill_id}", status_code=204)
async def delete_skill(skill_id: str, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row = await sk.archive(db, principal.tenant_id, skill_id)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.skill_archived", row.id, f"Skill {row.name} archived")
    await db.commit()
    return Response(status_code=204)


@router.get("/brain/skills/{skill_id}/versions")
async def skill_versions(skill_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    try:
        return {"items": [sk.version_out(v) for v in await sk.versions(db, principal.tenant_id, skill_id)]}
    except BrainError as exc:
        raise _err(exc) from exc


@router.post("/brain/skills/{skill_id}/versions/{version}/restore")
async def restore_skill(skill_id: str, version: int, principal: Principal = Depends(require("agents.manage")),
                        db: AsyncSession = Depends(get_db)):
    try:
        row = await sk.restore(db, principal.tenant_id, skill_id, version, created_by=principal.user.id)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.skill_restored", row.id, f"Skill {row.name}: restored v{version} as v{row.version}")
    await db.commit()
    return sk.skill_out(row)


@router.post("/brain/skills/{skill_id}/approve")
async def approve_skill(skill_id: str, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    try:
        row = await sk.approve(db, principal.tenant_id, skill_id)
    except BrainError as exc:
        raise _err(exc) from exc
    _audit(db, principal, "brain.skill_approved", row.id, f"Skill {row.name} approved")
    await db.commit()
    return sk.skill_out(row)


# ---------------------------------------------------------------- sessions, search
@router.get("/brain/sessions")
async def list_sessions(scope: str | None = None, limit: int = Query(50, ge=1, le=200), principal: Principal = Depends(current_principal),
                        db: AsyncSession = Depends(get_db)):
    stmt = select(ChatSession).where(ChatSession.tenant_id == principal.tenant_id)
    if scope:
        stmt = stmt.where(ChatSession.scope == scope)
    rows = list((await db.execute(stmt.order_by(ChatSession.updated_at.desc()).limit(limit))).scalars())
    counts: dict[Any, int] = {}
    if rows:
        counts = dict((await db.execute(select(ChatMessage.session_id, func.count()).where(
            ChatMessage.session_id.in_([r.id for r in rows]), ChatMessage.role.in_(("user", "assistant")))
            .group_by(ChatMessage.session_id))).all())
    return {"items": [chat_mod.session_out(r, int(counts.get(r.id, 0))) for r in rows]}


@router.get("/brain/sessions/{session_id}")
async def get_session(session_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    try:
        s = await chat_mod.get_session(db, principal.tenant_id, session_id)
    except BrainError as exc:
        raise _err(exc) from exc
    return await chat_mod.session_detail(db, s)


@router.get("/brain/search")
async def search(q: str = Query("", max_length=200), limit: int = Query(30, ge=1, le=100), principal: Principal = Depends(current_principal),
                 db: AsyncSession = Depends(get_db)):
    """Past conversations matching every word of `q` (case-insensitive LIKE: portable to SQLite and Neon)."""
    terms = [t for t in q.lower().split() if len(t) >= 2][:5]
    if not terms:
        return {"items": []}
    stmt = (select(ChatMessage, ChatSession).join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(ChatMessage.tenant_id == principal.tenant_id, ChatMessage.role.in_(("user", "assistant"))))
    for t in terms:
        stmt = stmt.where(func.lower(ChatMessage.content).like(f"%{t.replace('%', '').replace('_', '')}%"))
    rows = (await db.execute(stmt.order_by(ChatMessage.id.desc()).limit(limit))).all()
    items = []
    for m, s in rows:
        text = m.content or ""
        pos = text.lower().find(terms[0])
        start = max(0, pos - 60)
        snippet = ("…" if start else "") + text[start:start + 220] + ("…" if start + 220 < len(text) else "")
        items.append({"session_id": str(s.id), "message_id": str(m.id), "role": m.role, "snippet": snippet, "title": s.title,
                      "scope": s.scope, "created_at": m.created_at.isoformat() if m.created_at else None})
    return {"items": items}


# ---------------------------------------------------------------- settings
def _settings_out(t: Tenant) -> dict[str, bool]:
    s = mem.brain_settings(t.settings)
    return {"memory_write_approval": s["memory_write_approval"], "skill_write_approval": s["skill_write_approval"],
            "learning_enabled": s["learning_enabled"]}


@router.get("/brain/settings")
async def get_settings_(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return _settings_out(await db.get(Tenant, principal.tenant_id))


@router.patch("/brain/settings")
async def patch_settings(body: SettingsPatch, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    t = await db.get(Tenant, principal.tenant_id)
    settings = dict(t.settings or {})
    brain = dict(settings.get("brain") or {})
    for k, v in body.model_dump(exclude_none=True).items():
        brain[k] = bool(v)
    settings["brain"] = brain
    t.settings = settings
    _audit(db, principal, "brain.settings_updated", t.id, f"Brain settings: {brain}")
    await db.commit()
    return _settings_out(t)


# ---------------------------------------------------------------- chat
@router.post("/brain/chat")
async def chat(body: ChatIn = Body(...), principal: Principal = Depends(require("view")), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    try:
        return await chat_mod.run_turn(db, tenant, user_id=principal.user.id, permissions=principal.permissions, message=body.message,
                                       session_id=body.session_id or None, scope=body.scope or "workspace")
    except BrainError as exc:
        raise _err(exc) from exc

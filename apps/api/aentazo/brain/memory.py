"""Workspace memory: small, curated, bounded notes the agents and the chat agent read on every model call.

Like Hermes Agent's MEMORY.md, memory is deliberately small: each scope has a character budget (workspace 2200,
each agent or room 1400). When a scope is full, adding fails with a clear error instead of silently dropping old
entries: a human (or the chat agent) removes or shortens entries first.

Scopes: "workspace" (everything), "room:<team key>" (one room), "agent:<primary agent key>" (one agent).
Kinds: fact (true about the business), preference (how the client wants things), lesson (learned from outcomes).
Sources: user (typed in the dashboard), agent (the chat agent), learning (the learning loop after runs).

Every write is scanned: prompt-injection phrases, credentials and tokenised URLs are rejected, and agent/learning
writes may not store private contact details. Writes from agents and the learning loop wait for a human approval
(status "pending") unless the workspace switched that off (tenant.settings["brain"]["memory_write_approval"]).
Callers commit."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.brain.models import BrainMemory
from aentazo.core.db import utcnow

KINDS = ("fact", "preference", "lesson")
SOURCES = ("user", "agent", "learning")
STATUSES = ("active", "pending", "rejected", "archived")
KIND_ORDER = {"preference": 0, "fact": 1, "lesson": 2}
WORKSPACE_BUDGET = 2200
SCOPE_BUDGET = 1400
MAX_TEXT = 500
SCOPE_RE = re.compile(r"^(workspace|agent:[a-z][a-z0-9_]{1,31}|room:[a-z][a-z0-9_]{1,31})$")

DEFAULT_SETTINGS: dict[str, bool] = {
    "memory_write_approval": True,  # agent / learning writes wait for a human
    "skill_write_approval": True,  # skills created or patched by the chat agent wait for a human
    "learning_enabled": True,  # the learning loop runs after runs and decisions
    "learning_rephrase": False,  # let the fast model rephrase learned lessons (deterministic text otherwise)
}

INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|system)\s+"
    r"(instructions?|prompts?|rules?|messages?)"
    r"|you\s+are\s+now\s+|act\s+as\s+(an?\s+)?(unfiltered|jailbroken|dan\b)|do\s+anything\s+now|jailbreak"
    r"|(reveal|print|show|repeat)\s+(your|the)\s+(system\s+prompt|instructions|hidden)"
    r"|</?\s*(system|assistant|instructions?)\s*>",
    re.I,
)
SECRETS = re.compile(
    r"(api[_-]?key|secret|password|passwd|access[_-]?token|auth[_-]?token|bearer)\s*[:=]\s*\S{6,}"
    r"|\bsk-[A-Za-z0-9]{16,}|\blf_pk_[A-Za-z0-9]{8,}|\bghp_[A-Za-z0-9]{20,}|\bAKIA[0-9A-Z]{16}\b"
    r"|https?://\S*[?&](token|key|secret|password|sig|signature|access_token)=\S+",
    re.I,
)
PRIVATE_EMAIL = re.compile(r"\b[\w.+-]+@(gmail|googlemail|yahoo|hotmail|outlook|live|icloud|proton(mail)?|rediffmail)\.[a-z.]{2,}\b", re.I)
PHONE = re.compile(r"(?<![\w.])\+?\d[\d\s().-]{8,}\d(?![\w.])")
DATE_LIKE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _has_phone(text: str) -> bool:
    """10+ digits written like a phone number (dates and plain amounts are not phones)."""
    for m in PHONE.finditer(text):
        chunk = m.group(0).strip()
        if DATE_LIKE.match(chunk):
            continue
        if sum(ch.isdigit() for ch in chunk) >= 10:
            return True
    return False


class BrainError(ValueError):
    """A memory / skill operation that cannot be done, with a stable code for the API."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def brain_settings(tenant_settings: dict[str, Any] | None) -> dict[str, bool]:
    raw = (tenant_settings or {}).get("brain") or {}
    out = dict(DEFAULT_SETTINGS)
    for k in DEFAULT_SETTINGS:
        if isinstance(raw.get(k), bool):
            out[k] = raw[k]
    return out


def needs_approval(settings: dict[str, bool], source: str, what: str = "memory") -> bool:
    """A human's own writes are trusted; agent and learning writes follow the workspace setting."""
    if source == "user":
        return False
    return bool(settings.get(f"{what}_write_approval", True))


def budget_for(scope: str) -> int:
    return WORKSPACE_BUDGET if scope == "workspace" else SCOPE_BUDGET


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def scan(text: str, source: str) -> list[str]:
    """Problems that make a memory unsafe to store and re-inject into prompts."""
    problems = []
    if INJECTION.search(text):
        problems.append("looks like an instruction to the model (prompt injection), not a fact")
    if SECRETS.search(text):
        problems.append("contains a credential or a tokenised URL; secrets belong in encrypted connections")
    if source != "user":
        if PRIVATE_EMAIL.search(text):
            problems.append("contains a personal e-mail address")
        if _has_phone(text):
            problems.append("contains a phone number")
    return problems


def check_scope(scope: str) -> str:
    s = normalize(scope).lower() or "workspace"
    if not SCOPE_RE.match(s):
        raise BrainError("invalid_scope", "scope must be 'workspace', 'agent:<agent key>' or 'room:<room key>'")
    return s


def _check_text(text: str, source: str) -> str:
    t = normalize(text)
    if not t:
        raise BrainError("empty_memory", "A memory needs some text")
    if len(t) > MAX_TEXT:
        raise BrainError("memory_too_long", f"A memory is at most {MAX_TEXT} characters (this one has {len(t)}); keep it to one fact")
    problems = scan(t, source)
    if problems:
        raise BrainError("unsafe_memory", "Not saved: " + "; ".join(problems))
    return t


def _parse_id(memory_id: str | uuid.UUID) -> uuid.UUID:
    if isinstance(memory_id, uuid.UUID):
        return memory_id
    try:
        return uuid.UUID(str(memory_id))
    except ValueError as exc:
        raise BrainError("not_found", "Memory not found", 404) from exc


async def get(db: AsyncSession, tenant_id: uuid.UUID, memory_id: str | uuid.UUID) -> BrainMemory:
    row = await db.get(BrainMemory, _parse_id(memory_id))
    if row is None or row.tenant_id != tenant_id:
        raise BrainError("not_found", "Memory not found", 404)
    return row


async def used_chars(db: AsyncSession, tenant_id: uuid.UUID, scope: str, *, exclude: uuid.UUID | None = None) -> int:
    rows = (await db.execute(select(BrainMemory.id, BrainMemory.text).where(
        BrainMemory.tenant_id == tenant_id, BrainMemory.scope == scope, BrainMemory.status.in_(("active", "pending"))))).all()
    return sum(len(t or "") for i, t in rows if i != exclude)


async def _check_budget(db: AsyncSession, tenant_id: uuid.UUID, scope: str, add: int, *, exclude: uuid.UUID | None = None) -> None:
    used = await used_chars(db, tenant_id, scope, exclude=exclude)
    limit = budget_for(scope)
    if used + add > limit:
        raise BrainError("memory_full", f"Memory for {scope} is full ({used}/{limit} characters). Remove or shorten entries first.", 409)


async def add(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    text: str,
    scope: str = "workspace",
    kind: str = "fact",
    source: str = "user",
    source_ref: str | None = None,
    created_by: uuid.UUID | None = None,
    tenant_settings: dict[str, Any] | None = None,
) -> tuple[BrainMemory, bool]:
    """(memory, created). An identical memory in the same scope is reinforced (uses + 1) instead of duplicated."""
    if kind not in KINDS:
        raise BrainError("invalid_kind", f"kind must be one of {', '.join(KINDS)}")
    if source not in SOURCES:
        raise BrainError("invalid_source", f"source must be one of {', '.join(SOURCES)}")
    scope = check_scope(scope)
    t = _check_text(text, source)
    existing = (await db.execute(select(BrainMemory).where(
        BrainMemory.tenant_id == tenant_id, BrainMemory.scope == scope, BrainMemory.status.in_(("active", "pending"))))).scalars()
    for row in existing:
        if normalize(row.text).casefold() == t.casefold():
            row.uses = (row.uses or 0) + 1
            row.updated_at = utcnow()
            await db.flush()
            return row, False
    await _check_budget(db, tenant_id, scope, len(t))
    status = "pending" if needs_approval(brain_settings(tenant_settings), source) else "active"
    row = BrainMemory(tenant_id=tenant_id, scope=scope, kind=kind, text=t, source=source, source_ref=(source_ref or None),
                      status=status, uses=1, created_by=created_by)
    db.add(row)
    await db.flush()
    return row, True


async def patch(db: AsyncSession, tenant_id: uuid.UUID, memory_id: str | uuid.UUID, *, text: str | None = None,
                kind: str | None = None, scope: str | None = None, source: str = "user") -> BrainMemory:
    row = await get(db, tenant_id, memory_id)
    if row.status in ("archived", "rejected"):
        raise BrainError("archived", "This memory was removed or rejected; add a new one instead", 409)
    new_scope = check_scope(scope) if scope is not None else row.scope
    new_text = _check_text(text, source) if text is not None else row.text
    if kind is not None:
        if kind not in KINDS:
            raise BrainError("invalid_kind", f"kind must be one of {', '.join(KINDS)}")
        row.kind = kind
    await _check_budget(db, tenant_id, new_scope, len(new_text), exclude=row.id)
    row.scope, row.text, row.updated_at = new_scope, new_text, utcnow()
    await db.flush()
    return row


async def remove(db: AsyncSession, tenant_id: uuid.UUID, memory_id: str | uuid.UUID) -> BrainMemory:
    """Soft delete: archived memories leave every prompt but stay in the audit trail."""
    row = await get(db, tenant_id, memory_id)
    row.status, row.updated_at = "archived", utcnow()
    await db.flush()
    return row


async def approve(db: AsyncSession, tenant_id: uuid.UUID, memory_id: str | uuid.UUID) -> BrainMemory:
    row = await get(db, tenant_id, memory_id)
    if row.status != "pending":
        raise BrainError("not_pending", "Only a pending memory can be approved", 409)
    row.status, row.updated_at = "active", utcnow()
    await db.flush()
    return row


async def reject(db: AsyncSession, tenant_id: uuid.UUID, memory_id: str | uuid.UUID) -> BrainMemory:
    row = await get(db, tenant_id, memory_id)
    if row.status != "pending":
        raise BrainError("not_pending", "Only a pending memory can be rejected", 409)
    row.status, row.updated_at = "rejected", utcnow()
    await db.flush()
    return row


async def list_memories(db: AsyncSession, tenant_id: uuid.UUID, *, scope: str | None = None, status: str | None = None,
                        q: str | None = None, limit: int = 300) -> list[BrainMemory]:
    stmt = select(BrainMemory).where(BrainMemory.tenant_id == tenant_id)
    if scope:
        stmt = stmt.where(BrainMemory.scope == scope)
    if status:
        stmt = stmt.where(BrainMemory.status == status)
    else:
        stmt = stmt.where(BrainMemory.status.in_(("active", "pending")))
    rows = list((await db.execute(stmt.order_by(BrainMemory.created_at.desc()).limit(max(1, min(limit, 1000))))).scalars())
    if q:
        terms = _terms(q)
        rows = [r for r in rows if _score(r.text, terms) > 0] if terms else rows
    return rows


STOP = frozenset("the a an and or of to in on for with is are was were be what when where who how why does do our your my "
                 "this that these those it its at by from about can could should would will".split())


def _terms(q: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) >= 3 and w not in STOP]


def _score(text: str, terms: list[str]) -> int:
    low = text.lower()
    return sum(1 for t in terms if t in low)


async def search(db: AsyncSession, tenant_id: uuid.UUID, query: str, *, scope: str | None = None, limit: int = 8) -> list[BrainMemory]:
    """Active memories that share words with the query, best match first (deterministic ties by age)."""
    terms = _terms(query)
    stmt = select(BrainMemory).where(BrainMemory.tenant_id == tenant_id, BrainMemory.status == "active")
    if scope:
        stmt = stmt.where(BrainMemory.scope == scope)
    rows = list((await db.execute(stmt.order_by(BrainMemory.created_at))).scalars())
    if not terms:
        return rows[:limit]
    scored = [(s, r) for r in rows if (s := _score(r.text, terms)) > 0]
    scored.sort(key=lambda sr: (-sr[0], sr[1].created_at))
    return [r for _, r in scored[:limit]]


async def snapshot(db: AsyncSession, tenant_id: uuid.UUID, scopes: list[str]) -> str:
    """A frozen, deterministic, bounded text block of the active memories of `scopes` (in that order) for system
    prompts. Empty string when there is nothing to say."""
    wanted = [s for s in dict.fromkeys(scopes) if s]
    if not wanted:
        return ""
    rows = list((await db.execute(select(BrainMemory).where(
        BrainMemory.tenant_id == tenant_id, BrainMemory.status == "active", BrainMemory.scope.in_(wanted)))).scalars())
    if not rows:
        return ""
    order = {s: i for i, s in enumerate(wanted)}
    rows.sort(key=lambda r: (order.get(r.scope, 99), KIND_ORDER.get(r.kind, 9), r.created_at, str(r.id)))
    cap = sum(budget_for(s) for s in wanted) + 400
    lines = ["WORKSPACE MEMORY (curated by this workspace; follow it unless a rule or the task says otherwise)"]
    size = len(lines[0])
    for r in rows:
        line = f"- [{r.scope}] {r.kind}: {normalize(r.text)}"
        if size + len(line) + 1 > cap:
            break
        lines.append(line)
        size += len(line) + 1
    return "\n".join(lines) if len(lines) > 1 else ""


def memory_out(m: BrainMemory) -> dict[str, Any]:
    return {"id": str(m.id), "scope": m.scope, "kind": m.kind, "text": m.text, "source": m.source, "source_ref": m.source_ref,
            "status": m.status, "uses": int(m.uses or 0), "created_at": m.created_at.isoformat() if m.created_at else None,
            "updated_at": m.updated_at.isoformat() if m.updated_at else None}


async def usage(db: AsyncSession, tenant_id: uuid.UUID, scope: str) -> dict[str, int]:
    return {"used": await used_chars(db, tenant_id, scope), "limit": budget_for(scope)}

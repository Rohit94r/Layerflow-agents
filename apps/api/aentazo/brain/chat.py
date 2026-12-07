"""The chat agent of the workspace brain: a Hermes-style tool loop, budgeted and permission-checked.

Each step the model (fast profile) returns ONE JSON action validated by pydantic:

    {"thought": "...", "action": "tool", "tool": "memory_search", "args": {"query": "..."}}
    {"thought": "...", "action": "reply", "reply": "..."}

Tools run deterministically against this workspace only, each checked against the user's role (core/permissions):
memory (search / add / patch / remove), skills (list / view / create / patch), past chat search, the agent registry,
starting agent runs (delegation to the harness teams), run status, keyword-map and lead summaries, dataset search,
reading a public web page (robots.txt respected) and scheduling a workflow. Writes by the chat agent to memory and
skills follow the workspace's approval settings (pending until a human approves).

Budgets per turn: 8 model calls (= steps) and 30 tool calls. A repeated identical tool call ends the loop. When the
model cannot produce a valid action, the turn ends with an honest fallback reply built from the tool results.
Every turn is stored (chat_sessions / chat_messages) and leaves a "brain.chat" execution event for the audit trail."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.brain import memory as mem
from aentazo.brain import skills as sk
from aentazo.brain.memory import BrainError
from aentazo.brain.models import ChatMessage, ChatSession
from aentazo.core.db import utcnow
from aentazo.models import Agent, Dataset, Pipeline, PipelineRun, Tenant

MAX_STEPS = 8
MAX_TOOL_CALLS = 30
HISTORY_MESSAGES = 12
PROMPT_KEY = "agents/brain_chat"


class ChatStep(BaseModel):
    thought: str = Field(default="", max_length=800)
    action: Literal["reply", "tool"]
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    reply: str | None = Field(default=None, max_length=4000)


@dataclass
class ToolResult:
    ok: bool
    summary: str
    action: dict[str, Any] | None = None


@dataclass
class Turn:
    db: AsyncSession
    tenant: Tenant
    user_id: uuid.UUID | None
    permissions: frozenset[str]
    session: ChatSession
    scope: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: int = 0
    fetcher: Any = None

    def can(self, permission: str) -> bool:
        return permission in self.permissions


ToolFn = Callable[[Turn, dict[str, Any]], Awaitable[ToolResult]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    permission: str
    args: str
    description: str
    fn: ToolFn


def _s(v: Any, limit: int = 2000) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:limit]


# ---------------------------------------------------------------- memory tools
async def t_memory_search(turn: Turn, args: dict[str, Any]) -> ToolResult:
    rows = await mem.search(turn.db, turn.tenant.id, _s(args.get("query"), 300), scope=_s(args.get("scope"), 80) or None)
    if not rows:
        return ToolResult(True, "No memory matches that.")
    lines = [f"[{r.scope}] {r.kind}: {r.text} (id {r.id})" for r in rows]
    return ToolResult(True, f"{len(rows)} memory entr{'y' if len(rows) == 1 else 'ies'} found: " + " | ".join(lines))


async def t_memory_add(turn: Turn, args: dict[str, Any]) -> ToolResult:
    row, created = await mem.add(turn.db, turn.tenant.id, text=_s(args.get("text"), 600), scope=_s(args.get("scope"), 80) or turn.scope,
                                 kind=_s(args.get("kind"), 16) or "fact", source="agent", source_ref=f"chat:{turn.session.id}",
                                 created_by=turn.user_id, tenant_settings=turn.tenant.settings)
    if not created:
        return ToolResult(True, f"Already in memory (reinforced): {row.text}")
    state = "saved, waiting for a human to approve it" if row.status == "pending" else "saved"
    return ToolResult(True, f"Memory {state}: {row.text}",
                      {"kind": "memory_added", "label": f"Memory {('proposed' if row.status == 'pending' else 'added')}: {row.text[:60]}",
                       "link": "/brain"})


async def t_memory_patch(turn: Turn, args: dict[str, Any]) -> ToolResult:
    settings = mem.brain_settings(turn.tenant.settings)
    text = _s(args.get("text"), 600)
    if mem.needs_approval(settings, "agent"):
        old = await mem.get(turn.db, turn.tenant.id, _s(args.get("id"), 64))
        row, _ = await mem.add(turn.db, turn.tenant.id, text=text, scope=old.scope, kind=old.kind, source="agent",
                               source_ref=f"chat:{turn.session.id}", created_by=turn.user_id, tenant_settings=turn.tenant.settings)
        return ToolResult(True, f"Proposed a replacement for memory {old.id} (pending approval); the old entry stays until a human removes it",
                          {"kind": "memory_added", "label": f"Memory change proposed: {row.text[:60]}", "link": "/brain"})
    row = await mem.patch(turn.db, turn.tenant.id, _s(args.get("id"), 64), text=text, source="agent")
    return ToolResult(True, f"Memory updated: {row.text}")


async def t_memory_remove(turn: Turn, args: dict[str, Any]) -> ToolResult:
    if mem.needs_approval(mem.brain_settings(turn.tenant.settings), "agent"):
        return ToolResult(False, "Removing memories needs a human in this workspace: ask them to remove it under Memory & skills")
    row = await mem.remove(turn.db, turn.tenant.id, _s(args.get("id"), 64))
    return ToolResult(True, f"Memory removed: {row.text}")


# ---------------------------------------------------------------- skill tools
async def t_skill_list(turn: Turn, args: dict[str, Any]) -> ToolResult:
    rows = await sk.list_skills(turn.db, turn.tenant.id)
    if not rows:
        return ToolResult(True, "No skills yet.")
    return ToolResult(True, " | ".join(f"{r.name}: {r.title} — {r.description or '(no description)'}"
                                       + (" [pending]" if r.status == "pending" else "") for r in rows))


async def t_skill_view(turn: Turn, args: dict[str, Any]) -> ToolResult:
    row = await sk.get(turn.db, turn.tenant.id, _s(args.get("name"), 48))
    row.uses = (row.uses or 0) + 1
    return ToolResult(True, f"{row.title} (v{row.version}, {row.status}): {row.body[:3000]}")


async def t_skill_create(turn: Turn, args: dict[str, Any]) -> ToolResult:
    agents = args.get("agents") if isinstance(args.get("agents"), list) else None
    row = await sk.create(turn.db, turn.tenant.id, name=_s(args.get("name"), 60), title=_s(args.get("title"), 160),
                          description=_s(args.get("description"), 300), body=str(args.get("body") or ""), agents=agents, source="agent",
                          created_by=turn.user_id, tenant_settings=turn.tenant.settings)
    state = "waiting for approval" if row.status == "pending" else "active"
    return ToolResult(True, f"Skill '{row.name}' created ({state})",
                      {"kind": "skill_created", "label": f"Skill {row.title} ({state})", "link": "/brain"})


async def t_skill_patch(turn: Turn, args: dict[str, Any]) -> ToolResult:
    agents = args.get("agents") if isinstance(args.get("agents"), list) else None
    row = await sk.patch(turn.db, turn.tenant.id, _s(args.get("name"), 48),
                         body=str(args["body"]) if args.get("body") is not None else None,
                         title=_s(args.get("title"), 160) if args.get("title") is not None else None,
                         description=_s(args.get("description"), 300) if args.get("description") is not None else None,
                         agents=agents, note=_s(args.get("note"), 200) or None, source="agent", created_by=turn.user_id,
                         tenant_settings=turn.tenant.settings)
    return ToolResult(True, f"Skill '{row.name}' is now v{row.version} ({row.status})")


# ---------------------------------------------------------------- history
async def t_session_search(turn: Turn, args: dict[str, Any]) -> ToolResult:
    terms = mem._terms(_s(args.get("query"), 300))[:3]
    stmt = (select(ChatMessage, ChatSession.title).join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(ChatMessage.tenant_id == turn.tenant.id, ChatMessage.role.in_(("user", "assistant"))))
    for t in terms:
        stmt = stmt.where(func.lower(ChatMessage.content).like(f"%{t}%"))
    rows = (await turn.db.execute(stmt.order_by(ChatMessage.id.desc()).limit(8))).all()
    if not rows:
        return ToolResult(True, "No earlier conversation matches that.")
    return ToolResult(True, " | ".join(f"{title}: {m.role}: {_s(m.content, 200)}" for m, title in rows))


# ---------------------------------------------------------------- agents and runs
async def _installed(turn: Turn) -> dict[str, Agent]:
    out: dict[str, Agent] = {}
    for a in (await turn.db.execute(select(Agent).where(Agent.tenant_id == turn.tenant.id).order_by(Agent.created_at))).scalars():
        out.setdefault(a.kind, a)
    return out


async def t_registry_agents(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.harness.registry import get_registry

    reg = get_registry()
    installed = await _installed(turn)
    lines = []
    for team in reg.ordered_teams():
        names = []
        for key in team.agents:
            m = reg.get(key)
            if m is not None:
                names.append(f"{key} ({m.name}{'' if key in installed else ', not activated'}): {m.plain_language}")
        lines.append(f"{team.name}: " + "; ".join(names))
    return ToolResult(True, " || ".join(lines)[:3500])


async def t_run_agent(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.core.audit import audit
    from aentazo.core.errors import ApiError
    from aentazo.platform.runtime import start_run

    key = _s(args.get("agent") or args.get("key"), 64)
    installed = await _installed(turn)
    agent = installed.get(key) or next((a for a in installed.values() if a.name.lower() == key.lower()), None)
    if agent is None:
        return ToolResult(False, f"'{key}' is not an agent of this workspace (activate its room first, or check registry_agents)")
    raw = args.get("input")
    inp: dict[str, Any] | None
    if isinstance(raw, str) and raw.strip():
        inp = {"text": raw.strip()[:5000]}
    elif isinstance(raw, dict):
        inp = {k: v for k, v in raw.items() if k in ("text", "url", "title", "items", "data")} or None
    else:
        inp = None
    try:
        run = await start_run(turn.db, agent=agent, trigger="manual", input=inp, created_by=turn.user_id)
    except ApiError as exc:
        return ToolResult(False, f"Could not start {agent.name}: {exc.message}")
    audit(turn.db, tenant_id=turn.tenant.id, actor_type="user", actor_id=turn.user_id, action="run.started", entity="pipeline_run",
          entity_id=run.id, detail={"message": f"{agent.name} started from the brain chat"})
    return ToolResult(True, f"Started a run of {agent.name} (run {run.id}); it is queued for the worker",
                      {"kind": "run_started", "label": f"{agent.name} started", "link": f"/runs/{run.id}"})


async def t_run_status(turn: Turn, args: dict[str, Any]) -> ToolResult:
    try:
        limit = max(1, min(int(args.get("limit") or 5), 10))
    except (TypeError, ValueError):
        limit = 5
    runs = list((await turn.db.execute(select(PipelineRun).where(PipelineRun.tenant_id == turn.tenant.id)
                                       .order_by(PipelineRun.created_at.desc()).limit(limit))).scalars())
    if not runs:
        return ToolResult(True, "No runs yet in this workspace.")
    names: dict[Any, str] = dict((await turn.db.execute(select(Pipeline.id, Pipeline.name).where(Pipeline.tenant_id == turn.tenant.id))).all())
    names.update(dict((await turn.db.execute(select(Agent.id, Agent.name).where(Agent.tenant_id == turn.tenant.id))).all()))
    lines = []
    for r in runs:
        steps = r.steps or []
        done = sum(1 for s in steps if s.get("status") == "succeeded")
        current = next((s.get("agent_name") for s in steps if s.get("status") in ("running", "pending")), None)
        lines.append(f"{names.get(r.pipeline_id or r.agent_id, 'Run')}: {r.status}, {done}/{len(steps)} steps done"
                     + (f", now at {current}" if current and r.status in ("running", "awaiting_approval") else "")
                     + (f", error: {_s(r.error, 120)}" if r.error else "") + f" (run {r.id})")
    return ToolResult(True, " | ".join(lines))


# ---------------------------------------------------------------- data
async def t_keyword_map_summary(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.api.teams import _dataset_for, _records

    kw = await _records(turn.db, await _dataset_for(turn.db, turn.tenant.id, "keyword_locale", "keyword_map_dataset", "seo-keyword-map"), 5000)
    plan = await _records(turn.db, await _dataset_for(turn.db, turn.tenant.id, "keyword_locale", "page_plan_dataset", "seo-page-plan"), 2000)
    if not kw and not plan:
        return ToolResult(True, "The keyword map is empty: run the Keyword & Locale Engine (SEO Room) first.")
    needs = [p for p in plan if p.get("needs_data")]
    cities = sorted({str(k.get("city")) for k in kw if k.get("city")})
    top = sorted((p for p in plan if not p.get("needs_data")), key=lambda p: -(p.get("priority") or 0))[:3]
    return ToolResult(True, f"{len(kw)} keyword(s), {len(plan)} planned page(s), {len(needs)} held back for missing local data; "
                      f"cities: {', '.join(cities[:12]) or '-'}; top pages: "
                      + (", ".join(f"{p.get('primary_keyword')} ({p.get('target_url')})" for p in top) or "-"))


async def t_leads_summary(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.api.teams import _dataset_for, _records

    rows = await _records(turn.db, await _dataset_for(turn.db, turn.tenant.id, "lead_scorer", "leads_dataset", "leads"), 5000)
    if not rows:
        return ToolResult(True, "No leads yet: run the Lead Finder or send an enquiry to the Lead Desk.")
    cats = [str(r.get("category") or "").lower() for r in rows]
    hot = sorted((r for r in rows if str(r.get("category") or "").lower() == "hot"), key=lambda r: -(r.get("score") or 0))[:3]
    return ToolResult(True, f"{len(rows)} lead(s): {cats.count('hot')} hot, {cats.count('warm')} warm, {cats.count('cold')} cold. Top hot: "
                      + (", ".join(f"{r.get('name') or r.get('company') or r.get('lead_id')} ({r.get('score')}, owner {r.get('owner') or '-'})"
                                   for r in hot) or "-"))


async def t_dataset_search(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.platform.datasets import query_records

    query = _s(args.get("query"), 200)
    wanted = _s(args.get("dataset"), 80).lower()
    datasets = list((await turn.db.execute(select(Dataset).where(Dataset.tenant_id == turn.tenant.id).order_by(Dataset.name))).scalars())
    if wanted:
        datasets = [d for d in datasets if d.slug == wanted or d.name.lower() == wanted]
    if not datasets:
        return ToolResult(False, "No such dataset in this workspace." if wanted else "This workspace has no datasets yet.")
    parts = []
    for ds in datasets[:3]:
        rows, total = await query_records(turn.db, ds, q=query or None, sort=None, limit=5, offset=0)
        if not rows:
            continue
        shown = "; ".join(f"{r.key}: " + ", ".join(f"{k}={_s(v, 40)}" for k, v in list((r.data or {}).items())[:5] if v not in (None, "", []))
                          for r in rows)
        parts.append(f"{ds.name} ({total} match{'es' if total != 1 else ''}): {shown}")
    return ToolResult(True, " || ".join(parts)[:3500] if parts else "No record matches that.")


async def t_web_read(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.platform.net import new_fetcher
    from aentazo.services.extractor import extract
    from aentazo.services.fetcher import FetchError

    url = _s(args.get("url"), 1000)
    if not re.match(r"^https?://[^\s/]+\.[^\s]+", url):
        return ToolResult(False, "Give a full public URL (https://…)")
    if turn.fetcher is None:
        turn.fetcher = new_fetcher()
    try:
        res = await turn.fetcher.get(url, respect_robots=True, use_cache=True)
    except FetchError as exc:
        return ToolResult(False, f"Could not read {url}: {exc}")
    ex = extract(res.text, res.final_url or url)
    if ex.injection_flags:
        note = " (hidden instructions on the page were ignored)"
    else:
        note = ""
    return ToolResult(True, f"{ex.title or url}{note}: {_s(ex.text, 1500)}")


async def t_schedule_workflow(turn: Turn, args: dict[str, Any]) -> ToolResult:
    from aentazo.api.pipelines import _apply_trigger
    from aentazo.core.audit import audit
    from aentazo.platform.schemas import TriggerWrite

    wanted = _s(args.get("workflow"), 200).lower()
    try:
        every = int(args.get("every_minutes") or 0)
    except (TypeError, ValueError):
        every = 0
    if every < 5 or every > 60 * 24 * 31:
        return ToolResult(False, "every_minutes must be between 5 and 44640")
    pipes = list((await turn.db.execute(select(Pipeline).where(Pipeline.tenant_id == turn.tenant.id))).scalars())
    p = next((x for x in pipes if x.name.lower() == wanted or str(x.id) == wanted), None)
    if p is None:
        return ToolResult(False, f"No workflow named '{wanted}'. Workflows: {', '.join(x.name for x in pipes) or 'none yet'}")
    _apply_trigger(p, TriggerWrite(type="schedule", every_minutes=every))
    p.enabled = True
    audit(turn.db, tenant_id=turn.tenant.id, actor_type="user", actor_id=turn.user_id, action="pipeline.updated", entity="pipeline",
          entity_id=p.id, detail={"message": f"{p.name} scheduled every {every} min from the brain chat"})
    return ToolResult(True, f"{p.name} now runs every {every} minutes",
                      {"kind": "schedule_set", "label": f"{p.name}: every {every} min", "link": f"/pipelines/{p.id}"})


TOOLS: dict[str, ToolSpec] = {
    t.name: t
    for t in (
        ToolSpec("memory_search", "view", '{"query": str, "scope"?: str}', "Find what this workspace remembers.", t_memory_search),
        ToolSpec("memory_add", "agents.manage", '{"text": str, "kind"?: "fact"|"preference"|"lesson", "scope"?: str}',
                 "Remember one short fact, preference or lesson (may need a human's approval).", t_memory_add),
        ToolSpec("memory_patch", "agents.manage", '{"id": str, "text": str}', "Correct a memory entry.", t_memory_patch),
        ToolSpec("memory_remove", "agents.manage", '{"id": str}', "Remove a memory entry.", t_memory_remove),
        ToolSpec("skill_list", "view", "{}", "List the workspace's skills (name, title, description).", t_skill_list),
        ToolSpec("skill_view", "view", '{"name": str}', "Read one skill's procedure.", t_skill_view),
        ToolSpec("skill_create", "agents.manage", '{"name": str, "title": str, "description": str, "body": str, "agents"?: [str]}',
                 "Save a reusable procedure (may need approval); attach it to agents by key.", t_skill_create),
        ToolSpec("skill_patch", "agents.manage", '{"name": str, "body"?: str, "title"?: str, "description"?: str, "note"?: str}',
                 "Improve a skill (new version).", t_skill_patch),
        ToolSpec("session_search", "view", '{"query": str}', "Search earlier conversations.", t_session_search),
        ToolSpec("registry_agents", "view", "{}", "The rooms and their agents, with what each one does.", t_registry_agents),
        ToolSpec("run_agent", "agents.run", '{"agent": str, "input"?: str|{"text"?, "url"?, "items"?, "data"?}}',
                 "Start a run of one of this workspace's agents (by key, e.g. keyword_locale).", t_run_agent),
        ToolSpec("run_status", "view", '{"limit"?: int}', "The latest runs and where they are.", t_run_status),
        ToolSpec("keyword_map_summary", "view", "{}", "Counts and top pages of the SEO keyword map.", t_keyword_map_summary),
        ToolSpec("leads_summary", "view", "{}", "Counts of hot / warm / cold leads and the top hot ones.", t_leads_summary),
        ToolSpec("dataset_search", "view", '{"query": str, "dataset"?: str}', "Search the workspace's datasets.", t_dataset_search),
        ToolSpec("web_read", "view", '{"url": str}', "Read a public web page (robots.txt respected).", t_web_read),
        ToolSpec("schedule_workflow", "agents.manage", '{"workflow": str, "every_minutes": int}',
                 "Run a workflow on a schedule.", t_schedule_workflow),
    )
}


# ---------------------------------------------------------------- the turn
async def get_session(db: AsyncSession, tenant_id: uuid.UUID, session_id: str | uuid.UUID) -> ChatSession:
    try:
        sid = session_id if isinstance(session_id, uuid.UUID) else uuid.UUID(str(session_id))
    except ValueError as exc:
        raise BrainError("not_found", "Chat session not found", 404) from exc
    row = await db.get(ChatSession, sid)
    if row is None or row.tenant_id != tenant_id:
        raise BrainError("not_found", "Chat session not found", 404)
    return row


def _tools_text(turn: Turn) -> str:
    return "\n".join(f"- {t.name} {t.args}: {t.description}" + ("" if turn.can(t.permission) else " (not allowed for your role)")
                     for t in TOOLS.values())


async def _system(turn: Turn) -> str:
    from aentazo.services.prompts import get_prompt

    ref = await get_prompt(turn.db, turn.tenant.id, PROMPT_KEY)
    body = ref.body or "You are the assistant of this workspace. Use the tools for facts; never invent numbers."
    scopes = ["workspace"] + ([turn.scope] if turn.scope != "workspace" else [])
    memory = await mem.snapshot(turn.db, turn.tenant.id, scopes)
    skills = await sk.list_skills(turn.db, turn.tenant.id, status="active")
    skill_lines = "\n".join(f"- {s.name}: {s.title} — {s.description}" for s in skills[:40])
    parts = [body]
    if memory:
        parts.append(memory)
    if skill_lines:
        parts.append("SKILLS AVAILABLE (read one with skill_view before following it)\n" + skill_lines)
    return "\n\n".join(parts)


def _history_text(history: list[ChatMessage]) -> str:
    return "\n".join(f"{m.role}: {_s(m.content, 600)}" for m in history) or "(no earlier messages)"


def _steps_text(steps: list[dict[str, Any]]) -> str:
    if not steps:
        return "(none yet)"
    return "\n".join(f"{i + 1}. {s['tool']} {json.dumps(s['args'], ensure_ascii=False)[:300]} -> "
                     f"{'ok' if s['ok'] else 'failed'}: {s['result_summary'][:800]}" for i, s in enumerate(steps))


def _fallback_reply(turn: Turn, reason: str) -> str:
    if turn.steps:
        last = turn.steps[-1]
        return f"Here is what I found: {last['result_summary']}"
    return ("I could not reach the model just now (" + reason[:160] + "). I can still search memory, list skills, report run status "
            "or start an agent — ask me again in a moment.")


async def run_turn(db: AsyncSession, tenant: Tenant, *, user_id: uuid.UUID | None, permissions: frozenset[str], message: str,
                   session_id: str | None = None, scope: str = "workspace") -> dict[str, Any]:
    """One chat turn. Commits as it goes (so model calls, which record themselves, never wait on this session)."""
    from aentazo.core.agent import AgentContext, TenantSnapshot, structured
    from aentazo.platform.runtime import event_row, resolve_model
    from aentazo.providers.registry import get_provider
    from aentazo.queue.jobs import JobError

    text = _s(message, 4000)
    if not text:
        raise BrainError("empty_message", "Type a message")
    scope = mem.check_scope(scope or "workspace")
    if session_id:
        session = await get_session(db, tenant.id, session_id)
        scope = session.scope
    else:
        session = ChatSession(tenant_id=tenant.id, user_id=user_id, scope=scope, title=text[:80])
        db.add(session)
        await db.flush()
    history = list(reversed(list((await db.execute(select(ChatMessage).where(
        ChatMessage.session_id == session.id, ChatMessage.role.in_(("user", "assistant"))).order_by(ChatMessage.id.desc())
        .limit(HISTORY_MESSAGES))).scalars())))
    db.add(ChatMessage(tenant_id=tenant.id, session_id=session.id, role="user", content=text, data={}))
    session.updated_at = utcnow()
    await db.commit()

    turn = Turn(db=db, tenant=tenant, user_id=user_id, permissions=permissions, session=session, scope=scope)
    installed = sorted((await _installed(turn)).keys())
    system = await _system(turn)
    snapshot = TenantSnapshot.of(tenant)
    ctx = AgentContext(tenant=snapshot, provider=get_provider(), fetcher=None)  # type: ignore[arg-type]
    allowed_tools = [t.name for t in TOOLS.values() if turn.can(t.permission)]
    reply: str | None = None
    model_calls = 0
    seen: set[str] = set()

    def validate(o: ChatStep) -> list[str]:
        if o.action == "tool" and (o.tool not in TOOLS):
            return [f"tool must be one of: {', '.join(TOOLS)}"]
        if o.action == "reply" and not (o.reply or "").strip():
            return ["a reply action needs a non-empty reply"]
        return []

    try:
        for _ in range(MAX_STEPS):
            prompt = (f"CONVERSATION SO FAR:\n{_history_text(history)}\n\nUSER MESSAGE:\n{text}\n\n"
                      f"TOOL STEPS IN THIS TURN:\n{_steps_text(turn.steps)}\n\nTOOLS (one per step; reply when you can answer):\n"
                      f"{_tools_text(turn)}\n\nAgents installed here: {', '.join(installed) or 'none'}.\n"
                      "Return the next action as JSON.")
            await db.commit()
            try:
                step, _run_id = await structured(
                    ctx, agent="brain.chat", task="brain_chat_step", system=system, prompt=prompt, schema=ChatStep,
                    context={"message": text, "steps": [{"tool": s["tool"], "args": s["args"], "ok": s["ok"], "summary": s["result_summary"]}
                                                        for s in turn.steps],
                             "agents": installed, "tools": allowed_tools},
                    validate=validate,
                    overrides={"model": resolve_model("fast", snapshot.settings), "temperature": 0.2, "max_tokens": 700},
                )
            except JobError as exc:
                reply = _fallback_reply(turn, str(exc))
                break
            model_calls += 1
            if step.action == "reply":
                reply = (step.reply or "").strip()
                break
            tool = TOOLS[str(step.tool)]
            signature = f"{tool.name}:{json.dumps(step.args, sort_keys=True, default=str)}"
            if signature in seen:
                reply = _fallback_reply(turn, "repeated the same step")
                break
            seen.add(signature)
            if turn.tool_calls >= MAX_TOOL_CALLS:
                reply = _fallback_reply(turn, "tool budget used up")
                break
            turn.tool_calls += 1
            if not turn.can(tool.permission):
                result = ToolResult(False, f"Your role cannot use {tool.name} ({tool.permission})")
            else:
                try:
                    result = await tool.fn(turn, dict(step.args or {}))
                except BrainError as exc:
                    result = ToolResult(False, exc.message)
            rec = {"thought": _s(step.thought, 600), "tool": tool.name, "args": dict(step.args or {}), "result_summary": result.summary[:3500],
                   "ok": result.ok}
            turn.steps.append(rec)
            if result.action:
                turn.actions.append(result.action)
            db.add(ChatMessage(tenant_id=tenant.id, session_id=session.id, role="tool", content=result.summary[:4000],
                               data={"tool": tool.name, "args": rec["args"], "ok": result.ok, "thought": rec["thought"]}))
        if reply is None:
            reply = _fallback_reply(turn, "step limit reached")
    finally:
        if turn.fetcher is not None:
            await turn.fetcher.close()

    db.add(ChatMessage(tenant_id=tenant.id, session_id=session.id, role="assistant", content=reply,
                       data={"actions": turn.actions, "model_calls": model_calls, "tool_calls": turn.tool_calls}))
    session.updated_at = utcnow()
    db.add(event_row(tenant.id, "brain.chat", f"Chat: {text[:120]}",
                     data={"session_id": str(session.id), "tools": [s["tool"] for s in turn.steps], "model_calls": model_calls,
                           "actions": [a["kind"] for a in turn.actions]}))
    await db.commit()
    return {"session_id": str(session.id), "reply": reply, "steps": turn.steps, "actions": turn.actions}


def session_out(s: ChatSession, message_count: int | None = None) -> dict[str, Any]:
    """Session (apps/web/lib/brain-types.ts)."""
    return {"id": str(s.id), "scope": s.scope, "title": s.title, "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None, "message_count": message_count}


def message_out(m: ChatMessage, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Message: user and assistant messages; an assistant reply carries the tool steps and actions of its turn."""
    data = m.data or {}
    return {"id": str(m.id), "role": m.role, "content": m.content, "steps": steps if m.role == "assistant" else None,
            "actions": data.get("actions") if m.role == "assistant" else None,
            "created_at": m.created_at.isoformat() if m.created_at else None}


async def session_detail(db: AsyncSession, s: ChatSession) -> dict[str, Any]:
    """{session, messages}: tool rows are folded into the steps of the assistant reply that follows them."""
    rows = list((await db.execute(select(ChatMessage).where(ChatMessage.session_id == s.id).order_by(ChatMessage.id))).scalars())
    messages: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for m in rows:
        if m.role == "tool":
            d = m.data or {}
            pending.append({"thought": d.get("thought"), "tool": d.get("tool"), "args": d.get("args") or {}, "result_summary": m.content,
                            "ok": d.get("ok")})
            continue
        messages.append(message_out(m, pending if m.role == "assistant" else None))
        if m.role == "assistant":
            pending = []
    user_count = sum(1 for x in messages)
    return {"session": session_out(s, user_count), "messages": messages}

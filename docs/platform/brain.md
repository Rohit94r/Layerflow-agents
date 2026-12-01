# The workspace brain

The brain lets Aentazo's agents remember what a workspace taught them, reuse procedures that worked, and learn from
reviewers' decisions. The idea comes from self-improving agents such as Nous Research's Hermes Agent: a small curated
memory in the system prompt, skills as markdown procedures loaded on demand, an agent that runs tools in a loop, and
a learning step after each task. Aentazo keeps the harness rules in force: deterministic code first, budgets,
allowlists, approval gates, and everything scoped to one workspace.

Code: `apps/api/aentazo/brain/` (`memory.py`, `skills.py`, `chat.py`, `learning.py`, `models.py`), API
`apps/api/aentazo/api/brain.py`, prompt `prompts/agents/brain_chat.md`, dashboard `apps/web/app/(app)/brain/` and
`apps/web/components/brain/`, tests `apps/api/tests/brain/`.

| Part | What it does |
| --- | --- |
| [Memory](#memory) | Short facts, preferences and lessons, bounded per scope, added to every agent's system prompt |
| [Skills](#skills) | Versioned markdown procedures, attached to primary agents |
| [Chat agent](#chat-agent) | Plain-language questions and commands, answered with tools in a budgeted loop |
| [Learning loop](#learning-loop) | Lessons from rejections, failures and budget pressure, proposed as memory |
| [Sessions and search](#sessions-and-search) | Every chat stored per workspace and searchable |

## Memory

A memory entry is one short sentence (at most 500 characters) with:

- **scope**: `workspace` (every agent), `room:<team key>` (every agent of a room, e.g. `room:seo`) or
  `agent:<primary agent key>` (one agent, e.g. `agent:blog_writer`).
- **kind**: `preference`, `fact` or `lesson`.
- **source**: `user` (typed by a person), `agent` (written by the chat agent) or `learning` (the learning loop).
- **status**: `active`, `pending` (waiting for a human), `rejected` or `archived` (removed).

**Budgets.** Each scope holds a bounded amount of text: 2,200 characters for `workspace`, 1,400 for each room or
agent scope (active and pending entries count). A write that does not fit is refused with `memory_full` (HTTP 409)
and a message giving the usage, so someone removes or merges an entry first. Prompts never grow without limit.

**De-duplication.** Adding the same sentence again (ignoring case and spacing) reinforces the existing entry
(`uses + 1`) instead of creating a copy.

**Scanning.** Every write is checked before it is stored. Text that reads like a prompt injection ("ignore previous
instructions", fake `<system>` tags, "reveal your system prompt"), credentials (API keys, `password: …`, tokenised
URLs) is refused with `unsafe_memory`. For agent and learning writes, phone numbers and personal email addresses
are refused too; a person may store an office phone number on purpose.

**Approvals.** People's own writes are active at once. Writes by the chat agent or the learning loop are `pending`
until someone approves them, unless the workspace switches `memory_write_approval` off (Brain settings). Only
active entries reach a prompt.

**How agents see it.** When a harness agent asks for its system prompt (`AgentCall.system_prompt()` in
`harness/context.py`), the brain appends a snapshot of the active entries of three scopes, in this order:
`workspace`, `room:<team of the primary agent>`, `agent:<primary agent key>`. Sub-agents use the scopes of the
primary agent they work for. The snapshot is deterministic (sorted by scope, kind, age) so the same memory always
produces the same prompt:

```
WORKSPACE MEMORY (curated by this workspace; follow it unless a rule or the task says otherwise)
- [workspace] preference: Write in formal British English
- [room:seo] lesson: Link every city page to its state hub
- [agent:blog_writer] preference: Always show fees with the academic year
```

Memory is guidance, not authority: the harness rules and the deterministic checks still decide. If the brain tables
are missing (a database not yet migrated) the snapshot is empty and the run continues.

## Skills

A skill is a reusable procedure in markdown, like a Hermes `SKILL.md`:

| Field | Rule |
| --- | --- |
| `name` | slug, 2–48 lowercase letters, digits or dashes, unique per workspace (`city-page-checklist`) |
| `title`, `description` | shown in lists; the description says when to use it |
| `body` | the procedure, at most 8,000 characters, scanned like memory |
| `agents` | primary agent keys the skill is attached to (`blog_writer`, `lead_scorer`, …); empty = every agent |
| `status` | `active`, `pending` or `archived` |

**Versions.** Every create, edit and restore writes a row in `brain_skill_versions`. Restoring version *n* copies it
into a new version, so history is never rewritten and any change can be undone.

**Attaching.** The bodies of active skills attached to a primary agent are appended to that agent's system prompt
(and its sub-agents') under `SKILLS FOR THIS AGENT`, followed by the skills attached to no agent, capped at 3,000
characters (attached skills come first, so a general skill is what gets cut).

**Progressive disclosure.** The chat agent sees only names, titles and descriptions; it reads a body with
`skill_view` when it needs it.

**Approvals.** Skills created or changed by the chat agent are `pending` unless `skill_write_approval` is off.
Deleting a skill archives it.

## Chat agent

The chat panel (Brain page, each room page, each agent page) sends one message per turn to `POST /brain/chat`. Each
turn the model (fast profile) returns one JSON action at a time, validated against a schema:

```json
{"thought": "Look up the office hours.", "action": "tool", "tool": "memory_search", "args": {"query": "admissions office"}}
{"thought": "Answer from the result.", "action": "reply", "reply": "The admissions office closes at 6 pm on weekdays."}
```

**Tools** (each runs deterministic code against this workspace only and checks the user's role):

| Tool | Needs | Does |
| --- | --- | --- |
| `memory_search` | view | find memory entries matching the words of a query |
| `memory_add` | agents.manage | remember one sentence (pending when approvals are on) |
| `memory_patch` | agents.manage | correct an entry (with approvals on, proposes a pending replacement) |
| `memory_remove` | agents.manage | remove an entry (refused while approvals are on: a person removes it) |
| `skill_list`, `skill_view` | view | list skills; read one body |
| `skill_create`, `skill_patch` | agents.manage | save or improve a procedure (new version; pending when approvals are on) |
| `session_search` | view | search earlier conversations |
| `registry_agents` | view | the rooms and their agents, and which are activated |
| `run_agent` | agents.run | start a run of an installed agent (the normal queue; approval gates still pause it) |
| `run_status` | view | the latest runs, their progress and errors |
| `keyword_map_summary`, `leads_summary` | view | counts and top items from the SEO keyword map and the leads |
| `dataset_search` | view | search the workspace's datasets |
| `web_read` | view | read a public page (robots.txt respected; hidden instructions on the page are ignored) |
| `schedule_workflow` | agents.manage | run a workflow every N minutes (5 to 44,640) |

A tool the user's role cannot use is marked "not allowed for your role" in the model's tool list and refused if it
is asked for anyway.

**Budgets per turn**: 8 model calls and 30 tool calls. Repeating an identical tool call ends the turn. If the model is
unreachable or keeps returning invalid JSON, the turn ends with an honest reply built from the tool results gathered
so far; the chat never invents numbers.

**What a turn leaves behind**: the user message, one `tool` row per step, the assistant reply (with its `actions`,
e.g. `run_started` with a link to the run), a `brain.chat` execution event, the model runs, and audit entries for any
run started or schedule changed.

**Context**: the chat's system prompt is `prompts/agents/brain_chat.md` (editable per workspace like other prompts),
the memory of `workspace` plus the chat's scope (`room:seo` when opened in the SEO Room), and the list of active
skills. The last 12 messages of the session are included.

## Learning loop

After something happens to a run, the brain derives lessons from what the run recorded, never from the model's
imagination:

| Event | When | Lesson |
| --- | --- | --- |
| `run_rejected` | a reviewer rejects a paused run with a reason | "Reviewers rejected *SEO Blog Writer* output because: *reason*" |
| `run_failed` | a run fails | budget hit ("raise max_tool_calls…"), timeout, tool not allowed, model unavailable, or the error |
| `run_finished` | a run succeeds | a step used 90 % or more of a budget; a step fell back to the fast model |

Lessons go to `agent:<key>` when the step belongs to a primary agent, otherwise to `workspace`. They are stored with
`source: learning`, `kind: lesson` and `source_ref: run:<id>`, as `pending` unless memory approvals are off.
Identical lessons reinforce each other. A rejection without a reason teaches nothing.

The work runs on the worker as job type `brain_learn` (IO lane), queued in the same transaction as the reviewer's
decision or right after the run ends, so learning never slows or breaks a run. Setting `learning_enabled: false`
stops it. An optional rephrasing by the fast model (`tenant.settings.brain.learning_rephrase`, off by default)
keeps every number of the original lesson or is discarded.

## Sessions and search

Chats are stored in `chat_sessions` and `chat_messages`, per workspace, with the scope the chat was opened in. The
Conversations tab lists them; `GET /brain/search?q=` finds user and assistant messages containing every word of the
query (case-insensitive, works on SQLite and Postgres/Neon).

## Settings

Stored in `tenant.settings["brain"]`; missing keys use the defaults.

| Setting | Default | Effect |
| --- | --- | --- |
| `memory_write_approval` | `true` | memory written by the chat agent or the learning loop waits for a human |
| `skill_write_approval` | `true` | skills created or changed by the chat agent wait for a human |
| `learning_enabled` | `true` | lessons are derived after runs and rejections |
| `learning_rephrase` | `false` | the fast model may rephrase lessons (API: not exposed in the dashboard) |

## API

All under `/api/v1`. Reads need `view`; memory, skill and settings writes need `agents.manage`; chat needs `view`
(each tool checks its own permission). Wire types: `apps/web/lib/brain-types.ts`.

| Method and path | Body / query | Returns |
| --- | --- | --- |
| `GET /brain/memory` | `scope`, `status`, `q` | `{items: Memory[]}` (active and pending by default) |
| `POST /brain/memory` | `{scope, kind, text}` | `Memory` |
| `PATCH /brain/memory/{id}` | `{text?, kind?, scope?}` | `Memory` |
| `DELETE /brain/memory/{id}` | | 204 (archived) |
| `POST /brain/memory/{id}/approve`, `/reject` | | `Memory` |
| `GET /brain/skills` | `status` | `{items: Skill[]}` |
| `POST /brain/skills` | `{name, title, description, body, agents}` | `Skill` |
| `GET`, `PATCH`, `DELETE /brain/skills/{id or name}` | `{title?, description?, body?, agents?, note?}` | `Skill` / 204 (archived) |
| `GET /brain/skills/{id}/versions` | | `{items: SkillVersion[]}` (newest first) |
| `POST /brain/skills/{id}/versions/{n}/restore` | | `Skill` (a new version) |
| `POST /brain/skills/{id}/approve` | | `Skill` |
| `GET /brain/sessions` | `scope` | `{items: Session[]}` |
| `GET /brain/sessions/{id}` | | `{session, messages}` (tool steps folded into each reply) |
| `GET /brain/search` | `q` | `{items: [{session_id, message_id, role, snippet, title, scope, created_at}]}` |
| `GET`, `PATCH /brain/settings` | `{memory_write_approval?, skill_write_approval?, learning_enabled?}` | settings |
| `POST /brain/chat` | `{message, scope?, session_id?}` | `{session_id, reply, steps, actions}` |

Errors use the platform shape with stable codes: `invalid_scope`, `invalid_kind`, `memory_too_long`, `memory_full`,
`unsafe_memory`, `invalid_skill_name`, `unsafe_skill`, `skill_exists`, `unknown_agent`, `archived`, `not_pending`,
`not_found`.

## Limits

- Memory search is word matching, not embeddings: phrase memories with the words people will use.
- The chat answers one message at a time (no streaming); a long turn takes up to 8 model calls.
- Lessons are only as good as the reasons reviewers give: a rejection reason of one word teaches one word.
- Agents read the brain; only the chat agent and the learning loop write to it, and both go through approvals by
  default.

## Tests

`apps/api/tests/brain/`: `test_memory.py` (bounds, de-duplication, scanning, approvals, snapshot, API),
`test_skills.py` (versions, restore, attachment, API), `test_chat.py` (tool loop with the mock model, stored turns,
search, starting a run, role checks), `test_learning.py` (rejection → lesson, approvals off → active, derived
lessons), `test_injection.py` (memory and skills in an agent's system prompt). Mock model tasks:
`brain_chat_step` and `brain_lesson` in `aentazo/providers/mock_tasks/brain.py`.

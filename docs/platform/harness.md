# The Aentazo harness

Every agent runs inside the same harness. The harness decides what an agent may do (tools, model, budgets,
approvals), records everything it actually does (execution events), and makes the result typed and reviewable. The
code is in `apps/api/aentazo/harness/`. It extends the platform runtime in `apps/api/aentazo/platform/` rather than
replacing it.

## Vocabulary

| Term | Meaning | Lives in |
| --- | --- | --- |
| **Room (team)** | A group of primary agents for one job (SEO Room, Lead Room, …) plus its workflows and datasets | `config/teams/<team>.yaml` |
| **Primary agent** | What a client sees and configures (Keyword & Locale Engine, Lead Scorer, …). Runs as a team of sub-agent steps | `config/agents/<key>.yaml` |
| **Sub-agent** | A reusable step (`page_fetch`, `keyword_expand`, `claim_verify`, …) composed into primary agents | `config/subagents/<key>.yaml` |
| **`@self`** | The primary agent's own runner, used as a step (usually aggregation and final decisions) | the manifest's `runner` |
| **Workflow** | Primary agents chained in order. Installed as a pipeline when a room is activated | `workflows:` in the team file |

The registry discovers every file at startup. Nothing counts agents, so adding agent #41 needs no UI, API or
harness change.

## The manifest (one per agent)

```yaml
key: seo_applier                 # snake_case, = file name, ≤ 32 chars (it becomes the agent kind)
name: SEO Applier
team: seo
kind: primary                    # primary | subagent
group: optimise                  # sub-agents only: collect | plan | create | optimise | deliver
description: On-page metadata and approved code patches
plain_language: Fixes page titles and descriptions, and prepares code changes you approve.   # shown to clients
doing: Writing titles and meta descriptions                                                  # room bubble text
base: seo_optimizer              # existing engine it reuses (documentation)
runner: aentazo.agents.seo.seo_applier.run
contract: packages/contracts/schemas/agents/seo_applier.json   # {"input": {...}, "output": {...}}
model: fast                      # fast | writer | embed | vision | none   (a role, never a model name)
prompts: {system: prompts/agents/seo_applier.md}                # required when a model is used; versioned per workspace
temperature: 0.2
max_tokens: 800
tools_allowlist: [content.save, repo.read, repo.patch]          # deny by default
budgets: {max_model_calls: 10, max_tokens: 30000, max_tool_calls: 60, timeout_s: 900, max_items: 50}
retry: {attempts: 2, backoff_s: 2, retryable: [network, rate_limited, timeout]}
approval: {publish: true, code_patch: true, crm_push: true, notify: true}
effect: none                     # sub-agents: none | publish | code_patch | crm_push | notify
on_error: stop                   # stop | skip | retry
requires_evidence: true
client_overridable: [prompts, tools_allowlist, budgets, approval, rules, model, substeps, schedule]
config:                          # client rules → validated settings + dashboard form
  - {key: site_url, label: Website, type: text, default: ""}
avatar: {color: "#0f766e", accessory: glasses}                   # the character in the room animation
sample_input: {text: "…"}        # optional: "Run with sample input" in the dashboard
version: 1.0.0
```

`aentazo/harness/manifest.py` validates all of this and lists every problem at once. Code patches are always
approved by a human, whatever a manifest or a client setting says.

## What happens when a primary agent runs (`aentazo/harness/teams.py`)

1. **Plan.** The composition from the team file, minus the steps the client switched off (`substeps_off`). Locked
   steps (evidence, claim verification, metadata rules) cannot be switched off.
2. **Budget.** One shared budget for the whole team (manifest budgets plus client overrides, clamped to hard
   ceilings) and a child budget per sub-agent. A tool or model call that *would* exceed a limit is refused before it
   happens, with a `budget.exceeded` event. Items over `max_items` are reported (`budget.items_capped`), never
   silently dropped.
3. **Identity per step.** Each sub-step runs with its own allowlist (manifest ∩ team ∩ not blocked by the client)
   and its own model role. The client's model override applies to steps with the primary agent's role.
4. **Calls go through the harness.** `call.tool()` goes through the platform tool registry (permission check,
   timeout, retries, redacted `tool.called` / `tool.result` events, audit of side effects). `call.model()` goes
   through the model gateway (schema validation and repair, writer→fast fallback). A fallback sets
   `model_fallback: true` on the output so it gets reviewed. A tool outside the allowlist raises a `tool.denied`
   event and stops the step.
5. **Failure policy.** Retryable errors (network, rate limit, timeout, model unavailable) are retried per the
   manifest. After that, `skip` continues with the same items and `stop` fails the team. The pipeline step's own
   `on_error` then decides for the run.
6. **Approval gates.** A runner calls `await call.gate(effect, pending=n, what=…)` right before an external effect
   (publish, CRM push, notification, code patch). If the workspace policy wants a human and nobody has approved
   yet, the run pauses (`awaiting_approval`). On approval it resumes **at that sub-step** with the saved items.
   Finished steps are not redone. One approval releases one kind of effect: approving the CRM push does not also
   release the team notification in the same step, which asks again. Test runs never act.
7. **Checkpoints.** After every sub-step the team writes `{next step, items, shared outputs, budget used}` into the
   run. An approval resume or a worker that died mid-run continues from the checkpoint. The runtime also resumes a
   re-delivered run after its last finished step.
8. **Contracts.** Every output item's `data` is checked against the manifest's output contract. A violation is a
   `contract.violation` event plus an item flag. The run continues and the test suite checks contracts strictly.
9. **Visible work.** Each sub-step is a nested row on the run step (`2.1 keyword_expand`, `2.2 intent_classify`, …)
   with status, duration, items in/out, tool calls, model calls, tokens, attempts and notes. The events
   `substep.started|finished|failed|skipped|retrying`, `approval.requested`, `budget.exceeded`, `tool.denied` and
   `contract.violation` carry the sub-step, so the dashboard animates real work only.

## Client customisation (versioned, reversible)

A registered primary agent is a normal platform agent kind. Its validated config is the manifest's `config` fields
plus the standard harness settings:

| Setting | Effect |
| --- | --- |
| rules (manifest `config`) | cities, templates, word counts, banned phrases, owners, … |
| `substeps_off` | optional steps switched off for this workspace |
| `tools_blocked` | tools this agent may never use here (it can only restrict the manifest allowlist) |
| `approve_publish`, `approve_crm_push`, `approve_notify` | ask a human before that effect (code patches: always) |
| `max_model_calls`, `max_tool_calls`, `max_tokens`, `max_items` | budget overrides (clamped) |
| model (agent field) | model role or explicit tag for steps with the primary's role |
| `custom_instructions`, `model_writer` / `model_fast`, `creativity`, `parallel_calls` | tuning (agents that use a model): house rules appended to every model step's system prompt, a model per role for the whole team, temperature preset, parallel model calls (see [autopilot.md](autopilot.md)) |
| prompts | `PUT /api/v1/settings/prompts/agents/<key>`: new version per save, activate any version |

Every save creates an agent version (`GET /agents/{id}/versions`, `POST …/versions/{n}/restore`).

## Adding an agent

1. `config/subagents/<key>.yaml` (or `config/agents/<key>.yaml` + add it to a team file's `agents` and
   `compositions`).
2. Runner `apps/api/aentazo/subagents/<group>/<key>.py` with `async def run(call, items) -> items`.
3. Contract `packages/contracts/schemas/agents/<key>.json`, and `prompts/agents/<key>.md` if it uses a model.
4. A test that mentions the key (`tests/subagents/test_<group>_<key>.py` or `tests/agents/test_<team>_<key>.py`).
   `tests/harness/test_registry.py` fails when any of the four is missing.
5. `python -m aentazo.cli doctor` lists any remaining problem. Restart the API: the room shows the new agent.

## Runner checklist

- Deterministic first. Counting, matrices, scoring, dedupe and validation are Python. The model only writes,
  classifies intent it cannot infer from rules, or explains, and a model output never overrides a rule.
- Read settings with `call.setting(key, default)`. Every key a sub-agent reads must be declared on each primary that
  composes it.
- Never touch the network, datasets, content or connections directly. Use `call.tool(...)`.
- Before any external effect: `if await call.gate("publish", pending=n, what="publish n posts"):`.
- Big transient blobs (page HTML) go in `call.scratch`. Team-level results go in `call.shared`. A report goes in
  `call.output("report", markdown)`.
- Leave a short human note when something was skipped: `call.notes.append("…")`.

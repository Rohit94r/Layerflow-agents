# AGENTS.md: code map for developers and coding agents

Read this first, then [docs/platform/harness.md](docs/platform/harness.md). Ten minutes is enough to know where
everything is.

## The two Python packages (apps/api)

| Package | What | Rule |
| --- | --- | --- |
| `aentazo/` | The product: agents, sub-agents, the harness, rooms API, sample project | New agent work goes here |
| `app/` | Platform core: config, DB, auth, tenancy, models, queue, worker, tool registry, model gateway, connections, the legacy engines (`app/platform/kinds`) and the legacy newsroom (`app/agents`, `app/routers`) | Extend, don't rewrite |

```
apps/api/aentazo/
  harness/      manifest.py  registry.py  budgets.py  context.py (AgentCall)  teams.py (team runner)
                contracts.py  tools.py (image.upload, repo.read/patch, dataset.query, indexnow.submit, gsc.import,
                content.list, runs.pending)  repo_rules.py  bridge.py (primary agents → platform kinds)  install.py
  agents/       seo/  quality/  content/  leads/  platform/        one module per primary agent (its "@self" step)
  subagents/    collect/  plan/  create/  optimise/  deliver/      one module per sub-agent
  seo/          cities, locale (matrix + clusters + doorway guard), schema (JSON-LD), linking, audit, meta, nextjs,
                checklist, verify — deterministic libraries
  leads/        normalize, scoring — deterministic libraries
  api/teams.py  /registry, /teams, /teams/{key}/activate, /teams/{key}/live, /keyword-map, /leads, /onboarding/*
  sample/       CollegeApplier sample project (python -m app.cli seed-sample)
```

## Where new things go

| Add… | Put it in | Registered by |
| --- | --- | --- |
| A sub-agent | `config/subagents/<key>.yaml` + `aentazo/subagents/<group>/<key>.py` + `packages/contracts/schemas/agents/<key>.json` (+ `prompts/agents/<key>.md` if it uses a model) + `tests/subagents/test_<group>_<key>.py` | the registry (auto-discovered) |
| A primary agent | `config/agents/<key>.yaml` + `aentazo/agents/<team>/<key>.py` + contract + prompt + `tests/agents/test_<team>_<key>.py`, and list it in `config/teams/<team>.yaml` (`agents` + `compositions`) | the registry; it becomes a platform agent kind automatically |
| A room (team) | `config/teams/<team>.yaml` (agents, compositions, datasets, defaults, workflows) | the registry; the dashboard shows it |
| A tool | `aentazo/harness/tools.py` (`ToolInfo` + `@tool`) | the platform tool registry: permissions, timeout, events, audit |
| Mock model output for a new task (tests only) | `app/providers/mock_tasks/<area>.py` `TASKS` | auto-discovered |
| A mocked website for tests | `apps/api/tests/fixtures/<area>.py` `route()` | auto-discovered |
| A connection type | `app/platform/connections.py` `CONNECTION_KINDS` | — |
| A dashboard screen | `apps/web/app/(app)/<route>/page.tsx`; room components in `apps/web/components/room/` | — |
| Harness API types | `apps/web/lib/aentazo-types.ts` + hooks in `lib/aentazo-api.ts` (mirror `aentazo/api/teams.py`) | — |
| A database change | `apps/api/alembic/versions/` | `python -m app.cli migrate` |

Nothing anywhere hardcodes how many agents exist. `tests/harness/test_registry.py` checks that every definition
has a valid manifest, an importable runner, a contract, a prompt when it uses a model, and a test.

## Rules that are tested

- Deterministic first, model second. A model output never overrides a rule.
- Every external effect (publish, CRM push, notify, code patch) goes through `call.gate()`. Code patches are
  always approved by a human and never touch dependencies, secrets, migrations or binaries (`repo_rules.py`).
- Agents never call the network, datasets or connections directly: `call.tool()` only.
- Every row, run, event and config is workspace-scoped.
- No dummy data in product paths: fixtures live under `apps/api/tests/` only. The one sample project is opt-in and
  labelled SAMPLE.
- `MODEL_PROVIDER=mock` is refused when `APP_ENV=production`.

## Commands

```
python -m app.cli migrate | bootstrap | doctor | seed-sample | create-admin | drain
pnpm dev                      # API + worker + dashboard (scripts/dev.mjs)
cd apps/api && python -m pytest
cd apps/web && pnpm typecheck
```

# AGENTS.md: code map for developers and coding agents

Read this first, then [docs/platform/harness.md](docs/platform/harness.md). Every other document is in
[docs/](docs/README.md).

## Backend: one Python package, `apps/api/aentazo/`

```
aentazo/
  main.py         FastAPI app (uvicorn aentazo.main:app)
  cli.py          python -m aentazo.cli migrate | bootstrap | create-admin  | doctor | drain
  worker.py       python -m aentazo.worker: job queue (model lane + io lane), schedules, run execution
  core/           config (settings), db (Neon URL handling, sessions), security, auth deps, permissions, audit, agent context
  models/         SQLAlchemy models (every row workspace-scoped)
  providers/      model gateway: ollama, openai_compat, mock (tests only) + mock_tasks/
  queue/          Postgres job queue
  services/       fetcher (robots.txt, rate limits, SSRF guard), extraction, SEO rules, text, slug, dedupe, prompts store
  platform/       runtime (runs, steps, approvals), tools/ (tool registry), kinds/ (built-in engines), catalog (agent kinds),
                  datasets, content, connections, publishing, events, plans, scheduler, assistant (dataset chat)
  api/            every HTTP router: auth, health, workspaces, agents, pipelines, content, datasets, connections,
                  ops, settings, public (/api/public/v1), teams (rooms, registry, keyword map, leads, onboarding)
  harness/        manifest, registry, budgets, context (AgentCall), teams (team runner), contracts, tools,
                  repo_rules, bridge (primary agents → platform kinds), install (activate a room)
  agents/         seo/ quality/ content/ leads/ platform/: one module per primary agent (its "@self" step)
  subagents/      collect/ plan/ create/ optimise/ deliver/: one module per sub-agent
  seo/ leads/     deterministic libraries (cities, locale + doorway guard, JSON-LD, linking, audit, meta, Next.js patches,
                  checklist, live verification; lead normalisation, dedupe and scoring)
  scraper/        deterministic libraries for the scraper and image rooms (page text + change detection, selector rules, sitemap discovery,
                  competitor posts, image extraction + image SEO rules)
  brain/          workspace memory, skills, chat agent with tools, learning loop
apps/api/alembic/ migrations (one fresh initial migration; uses DATABASE_URL_DIRECT when set)
apps/api/tests/   offline suite: harness/, agents/, subagents/, api/, fixtures/ (mocked websites)
```

## Where new things go

| Add… | Put it in | Registered by |
| --- | --- | --- |
| A sub-agent | `config/subagents/<key>.yaml` + `aentazo/subagents/<group>/<key>.py` + `packages/contracts/schemas/agents/<key>.json` (+ `prompts/agents/<key>.md` if it uses a model) + `tests/subagents/test_<group>_<key>.py` | the registry (auto-discovered) |
| A primary agent | `config/agents/<key>.yaml` + `aentazo/agents/<team>/<key>.py` + contract + prompt + `tests/agents/test_<team>_<key>.py`, and list it in `config/teams/<team>.yaml` (`agents` + `compositions`) | the registry; it becomes a platform agent kind automatically |
| A room (team) | `config/teams/<team>.yaml` (agents, compositions, datasets, defaults, workflows) | the registry; the dashboard shows it |
| A tool | `aentazo/harness/tools.py` (`ToolInfo` + `@tool`) | the tool registry: permissions, timeout, events, audit |
| Mock model output for a new task (tests only) | `aentazo/providers/mock_tasks/<area>.py` `TASKS` | auto-discovered |
| A mocked website for tests | `apps/api/tests/fixtures/<area>.py` `route()` | auto-discovered |
| A connection type | `aentazo/platform/connections.py` `CONNECTION_KINDS` | — |
| A dashboard screen | `apps/web/app/(app)/<route>/page.tsx`; room components in `apps/web/components/room/` | — |
| Harness API types | `apps/web/lib/aentazo-types.ts` + hooks in `lib/aentazo-api.ts` (mirror `aentazo/api/teams.py`) | — |
| A database change | a new file in `apps/api/alembic/versions/` | `python -m aentazo.cli migrate` |
| Documentation | `docs/` only | linked from `docs/README.md` |

Nothing anywhere hardcodes how many agents exist. `tests/harness/test_registry.py` checks that every definition has
a valid manifest, an importable runner, a contract, a prompt when it uses a model, and a test.

## Rules that are tested

- Deterministic first, model second. A model output never overrides a rule.
- Every external effect (publish, CRM push, notify, code patch) goes through `call.gate()`, and each effect needs its
  own approval unless the workspace or the workflow switched that approval off (SEO Autopilot overrides `approve_publish`
  and lets the Quality & Fact Gate with its model verdict decide). Code patches always need a human and never touch
  dependencies, secrets, migrations or binaries.
- Agents never call the network, datasets or connections directly: they use `call.tool()` only.
- Every row, run, event, memory and config is workspace-scoped.
- No dummy data in product paths: fixtures live under `apps/api/tests/` only. Every room starts empty and fills from real runs.
- `MODEL_PROVIDER=mock` is refused when `APP_ENV=production`.

## Commands

```
scripts/setup-local.ps1 (Windows) · scripts/setup-local.sh   one-time local setup (Neon + Ollama)
pnpm dev                                                       API :8000 + worker + dashboard :3000
cd apps/api && python -m pytest                                offline test suite
cd apps/web && pnpm typecheck
python -m aentazo.cli doctor                                   registry, contracts, prompts and model settings check
```

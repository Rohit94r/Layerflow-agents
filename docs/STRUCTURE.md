# Project structure (start here)

This is the map of the repo. If you are new, read this first, then [AGENTS.md](../AGENTS.md), then [docs/platform/harness.md](platform/harness.md).

## The big picture

Layerflow Agents (Aentazo) is a self-hosted AI agent platform. It runs **rooms** (teams of agents) per workspace.
The main rooms today: **SEO room**, **Lead Gen room**, **Scraper room**, **Image room**.

```
Layerflow-agents/
├── apps/
│   ├── api/                  # Python backend (FastAPI + worker)
│   │   ├── aentazo/          # <-- the actual backend code (this is the one that runs)
│   │   ├── alembic/          # database migrations
│   │   ├── tests/            # offline test suite (pytest)
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   └── web/                  # Next.js dashboard (the UI)
│       ├── app/              # pages/routes
│       ├── components/       # UI components (room/, ui/, etc.)
│       └── lib/              # API client + hooks
├── config/                   # WHAT exists (no code logic, just definitions)
│   ├── teams/                # rooms (seo.yaml, lead-gen.yaml, scraper.yaml, image.yaml)
│   ├── agents/               # primary agents (one per role)
│   ├── subagents/            # sub-agents (small workers used by agents)
│   ├── cities/               # geo data
│   └── tenants/              # tenant presets
├── prompts/agents/           # prompt text for agents that use a model
├── packages/
│   ├── contracts/            # JSON schemas (input/output contracts)
│   ├── sdk-python/           # Python SDK
│   └── sdk-typescript/       # TypeScript SDK
├── integrations/             # copy-paste kits for client sites (Next.js, WordPress, webhook, MCP)
├── scripts/                  # dev/setup/deploy scripts
│   └── vps/                  # VPS install/update/backup scripts
├── infra/                    # systemd units, local postgres init
├── docs/                     # all documentation
├── design/                   # brand assets / local-only landing source
├── docker-compose.yml        # production-style stack
├── docker-compose.override.yml # local dev overrides
└── .env.example              # every config option (copy to .env)
```

## Backend map (`apps/api/aentazo/`)

This is the only backend package. If you are adding code, it goes here.

| Folder | What it owns | When to touch it |
| --- | --- | --- |
| `api/` | HTTP routes (FastAPI routers) | adding/changing an endpoint |
| `agents/` | primary agent runners (`@self` step) | changing how a room's main agent behaves |
| `subagents/` | sub-agent runners (collect/plan/create/optimise/deliver) | changing a specific worker step |
| `harness/` | runtime engine: registry, teams, tools, budgets, gates, bridge | core platform behavior (be careful) |
| `platform/` | runs, datasets, connections, publishing, scheduler, assistant | platform features shared by rooms |
| `services/` | fetcher, extraction, seo rules, prompts store, text utils | reusable deterministic logic |
| `seo/` | SEO-specific deterministic logic (jsonld, linking, audit, etc.) | SEO rules |
| `leads/` | lead normalization/dedupe/scoring | lead rules |
| `scraper/` | page parsing, change detection, image extraction rules | scraper/image rules |
| `brain/` | memory, skills, chat agent, learning loop | brain features |
| `models/` | SQLAlchemy DB models (every row workspace-scoped) | schema/data model changes |
| `providers/` | model gateway (ollama, openai_compat, mock) | model provider plumbing |
| `queue/` | Postgres job queue | job/worker plumbing |
| `core/` | config, db, auth, permissions, security | cross-cutting foundations |
| `cli.py` | `python -m aentazo.cli ...` commands | admin/ops commands |
| `worker.py` | background worker (runs jobs + schedules) | worker behavior |
| `main.py` | FastAPI app entrypoint | app wiring/middleware |

## How a room works (end to end)

1. **Definition**: `config/teams/<room>.yaml` defines the room (agents, compositions/workflows, datasets, defaults).
2. **Agents**: each agent is defined in `config/agents/<name>.yaml` + implemented in `aentazo/agents/<team>/<name>.py`.
3. **Sub-agents**: small steps defined in `config/subagents/<name>.yaml` + implemented in `aentazo/subagents/<group>/<name>.py`.
4. **Prompts**: model-using agents read prompts from `prompts/agents/<name>.md`.
5. **Contracts**: input/output shapes live in `packages/contracts/schemas/agents/<name>.json`.
6. **Run**: the dashboard/API creates a run -> worker executes it -> events/steps stream back.
7. **UI**: `apps/web/app/(app)/<room>/` renders the room; shared room UI is in `apps/web/components/room/`.

## Where to add things (cheat sheet)

| I want to add… | Do this |
| --- | --- |
| a new sub-agent | add `config/subagents/<key>.yaml` + `aentazo/subagents/<group>/<key>.py` + `packages/contracts/schemas/agents/<key>.json` + (`prompts/agents/<key>.md` if it calls a model) + a test |
| a new primary agent | add config + `aentazo/agents/<team>/<key>.py` + contract + prompt + test, then list it in `config/teams/<team>.yaml` |
| a new room (team) | add `config/teams/<team>.yaml` and its agents |
| a new API endpoint | add a router in `aentazo/api/` and wire it in `main.py` |
| a new dashboard page | add `apps/web/app/(app)/<route>/page.tsx` |
| a new DB field/table | add a model in `aentazo/models/` + an Alembic migration in `apps/api/alembic/versions/` |
| a new connection type | extend `aentazo/platform/connections.py` |
| a deterministic rule | put it in `services/` / `seo/` / `leads/` / `scraper/` (NOT inside a prompt) |

## Rules of the codebase

- **Deterministic first, model second.** A model never overrides a rule.
- **No direct side effects.** External actions go through `call.gate()` / tools.
- **Workspace-scoped.** Every row, run, event, memory and config belongs to a workspace.
- **No fake data in product paths.** Fixtures/mocks live under `apps/api/tests/` only.
- **Config drives the registry.** Nothing hardcodes "how many agents exist".

## Local dev quick start

```bash
# 1) configure
cp .env.example .env   # fill DATABASE_URL (Neon) or use local sqlite for quick dev

# 2) install
pnpm install
cd apps/api && python -m pip install -e .

# 3) run everything (api + worker + web)
pnpm dev

# 4) run tests
cd apps/api && python -m pytest -q
cd apps/web && pnpm typecheck
```

See [docs/setup/local-dev.md](setup/local-dev.md) for the full guide.

# Where everything is — a guide for new developers

Read this first. It explains what LayerFlow is, how a request moves through the code, and which file to open for
any change. Then run it locally ([setup/local-dev.md](setup/local-dev.md)) and read the two room guides
([rooms/seo-room.md](rooms/seo-room.md), [rooms/lead-room.md](rooms/lead-room.md)).

## The product in one minute

LayerFlow sells **agent rooms** to businesses. A client gets a **workspace** (one per client, fully isolated) and
installs one or both rooms:

| Room | What it does | Where the client reviews |
| --- | --- | --- |
| **SEO Room** | keyword research → one researched, SEO-optimised article per day with images → client approves → published to their site in the next free slot → weekly site audit + daily "what is good / what is bad" check | Dashboard → **Content** |
| **Lead Room** | finds companies matching the client's ideal customer → collects public business contacts → scores them → drafts a personal email for each → client approves → sent from the client's mailbox, with follow-ups | Dashboard → **Outreach** |

Nothing is published or emailed without a person approving it (unless a client explicitly turns review off).

## Vocabulary (used everywhere in the code)

| Word | Meaning | Code |
| --- | --- | --- |
| Workspace / tenant | One client. Every row in the database has a `tenant_id`. | `app/models/tenancy.py` (`Tenant`) |
| Room | A ready-made team: datasets + agents + workflows, installed into a workspace | `app/rooms/` |
| Agent | An engine (`kind`) plus its settings (`config`) | `app/models/platform.py` (`Agent`), engines in `app/platform/agents/` |
| Engine / kind | The code behind an agent, e.g. `lead_finder`, `seo_optimizer` | `app/platform/agents/<kind>.py` |
| Workflow / pipeline | Agents in order, with a trigger (manual, schedule, webhook) | `Pipeline` model, `app/platform/runtime.py` |
| Run | One execution of a workflow (or of one agent) | `PipelineRun` model |
| Item (`FlowItem`) | The unit of data passed from step to step (title, url, text, data, formats…) | `app/platform/flow.py` |
| Content | An article waiting for review / scheduled / published | `ContentItem` model, `app/platform/content.py` |
| Outreach message | One email to one lead, waiting for review / scheduled / sent | `app/models/outreach.py`, `app/platform/outreach.py` |
| Connection | A client's external account: website (Next.js, WordPress, Ghost, webhook), mailbox (SMTP), search API, Slack… | `app/platform/connections.py` |
| Dataset | A small table the client owns (keywords backlog, leads list) | `Dataset` / `DatasetRecord` models, `app/platform/datasets.py` |
| Job | A row in the Postgres job queue, processed by the worker | `app/queue/jobs.py`, `app/worker.py` |

## Repository map

```
.
├── apps/
│   ├── api/                  FastAPI backend + worker (Python 3.12)
│   │   ├── app/
│   │   │   ├── main.py       creates the FastAPI app, registers routers
│   │   │   ├── worker.py     background worker: runs workflows, publishes, sends emails, schedules
│   │   │   ├── cli.py        python -m app.cli migrate | bootstrap | create-client | install-room | create-admin | drain
│   │   │   ├── rooms/        ★ THE PRODUCTS: seo.py (SEO Room), leads.py (Lead Room), base.py (installer)
│   │   │   ├── platform/
│   │   │   │   ├── agents/   ★ one file per engine (lead_finder.py, outreach_writer.py, seo_optimizer.py, …)
│   │   │   │   ├── routers/  HTTP endpoints (/api/v1/...), one file per area
│   │   │   │   ├── tools/    tool registry: every external action an agent may take (fetch, search, save, publish)
│   │   │   │   ├── runtime.py    runs a workflow step by step (retries, approval pauses, cancel)
│   │   │   │   ├── catalog.py    engine registry + the settings form of every engine
│   │   │   │   ├── outreach.py   email rules: suppression, daily cap, pacing, unsubscribe, sending
│   │   │   │   ├── publishing.py publishing slots, scheduled posts, delivery retries
│   │   │   │   ├── connections.py every connection kind (fields, test, deliver)
│   │   │   │   ├── scheduler.py  starts scheduled workflows
│   │   │   │   ├── plans.py      plans + quotas (agents, runs/day, records)
│   │   │   │   └── …             content, datasets, events (live updates + notifications), stats
│   │   │   ├── models/       SQLAlchemy tables (tenancy, platform, ops, outreach)
│   │   │   ├── providers/    LLM gateways: ollama.py, openai_compat.py, mock.py (deterministic, used by tests)
│   │   │   ├── services/     small pure helpers: fetcher (polite HTTP), text, slug, seo_rules, sanitize, …
│   │   │   ├── queue/        Postgres job queue
│   │   │   └── core/         config (env vars), db, auth/security, permissions, errors, logging, rate limits
│   │   ├── alembic/versions/ database migrations (0001 … 0004_rooms)
│   │   └── tests/            pytest; test_rooms.py is the best end-to-end reading
│   └── web/                  Next.js 16 dashboard (TypeScript, Tailwind, React Query)
│       ├── app/(app)/        one folder per page: rooms, content, outreach, agents, pipelines, runs, datasets, connections, settings, clients…
│       ├── components/       shell (nav), ui kit, platform/* (config forms, flow view, charts)
│       └── lib/              api.ts (fetch client), platform-types.ts (API types), hooks
├── config/catalog/agents.json  the agent catalogue shown in the dashboard (presets per engine)
├── packages/                 SDKs for client websites: sdk-typescript, sdk-python
├── integrations/             ready code for client sites: nextjs/ (receiver route), wordpress/ (plugin), mcp/
├── infra/                    postgres init, systemd units (start on boot, nightly backup)
├── scripts/                  vps/install.sh, vps/update.sh, backup.sh, restore_check.sh, dev.sh, local model setup
├── docs/                     you are here
├── docker-compose.yml        production stack: postgres, ollama, api, worker, web, caddy
└── Caddyfile                 HTTPS + routing (/api → api, everything else → web)
```

## How a request flows

**Dashboard click → API.** The browser calls `/api/v1/...` (same origin; Caddy routes `/api/*` to FastAPI). The
session is an HTTP-only cookie; the active workspace is sent as the `X-Workspace` header. Each router uses
`require("<permission>")` from `app/core/deps.py`, which resolves the user, checks their membership in that
workspace and the permission (`app/core/permissions.py`). Every query filters by `principal.tenant_id`.

**Running a workflow.** `POST /pipelines/{id}/run` creates a `PipelineRun` and enqueues a `pipeline_run` job →
the worker (`app/worker.py`) claims it → `app/platform/runtime.py` runs each step: it loads the agent, calls
`app/platform/agents/<kind>.py: run(ctx, cfg, items)`, stores the output items, emits live events, and moves on.
A step can pause the run for approval (`AwaitingApproval`), e.g. the Website Publisher when drafts are not yet
approved; approving in the dashboard resumes the run.

**Scheduled work.** Every minute the worker's scheduler tick starts due workflows (`scheduler.py`), queues scheduled
posts whose time has come (`publishing.tick_scheduled_content`), and runs retention cleanup.

**Sending an email.** Approve in Outreach → `outreach.schedule_send` picks a paced time inside the send window and
enqueues `email_send` → the worker re-checks suppression / replied / daily cap, sends via SMTP with an unsubscribe
link, records the result.

## Common changes — which file?

| I want to… | Open |
| --- | --- |
| Change what a room installs (agents, defaults, schedules) | `apps/api/app/rooms/seo.py` or `leads.py` (bump `version`) |
| Change how an engine works | `apps/api/app/platform/agents/<kind>.py` |
| Add a setting to an engine | its `config_schema` in `app/platform/catalog.py` (the dashboard form is generated from it) |
| Add a new engine | new file in `app/platform/agents/`, register in `agents/__init__.py` (`RUNNERS`), describe it in `catalog.py`, allow its tools in `tools/__init__.py` (`KIND_TOOLS`), add a mock response in `providers/mock_platform.py` if it calls the model, add a test |
| Add a connection kind | `app/platform/connections.py` (+ `ConnectionKind` in `app/platform/schemas.py`) |
| Add an API endpoint | the matching file in `app/platform/routers/`; types in `apps/web/lib/platform-types.ts` |
| Add a database column/table | model in `app/models/`, then a new migration in `alembic/versions/` (test_migrations.py checks they match) |
| Change email rules (cap, window, footer) | `app/platform/outreach.py` |
| Change publishing slots / scheduling | `app/platform/publishing.py` |
| Add a dashboard page | `apps/web/app/(app)/<name>/page.tsx` + a nav entry in `apps/web/components/shell.tsx` |
| Change an environment variable | `app/core/config.py` + `.env.example` |

## Rules of the codebase

- **Every query is tenant-scoped.** Use `owned(db, Model, id, principal.tenant_id, "name")` from
  `platform/routers/common.py` to load a row by id; never trust an id from the client without it.
- **Agents act only through tools** (`invoke(ctx, "tool.name", …)`), so every external action is permission-checked,
  logged and audited. Test runs (`ctx.persist == False`) must not change anything.
- **Model output is never trusted blindly**: engines ask for JSON matching a Pydantic schema, validate it, and
  repair or drop bad output (`ctx.generate(..., schema=..., validate=...)`).
- **Human review by default** for anything that leaves the platform (articles, emails).
- **Polite fetching**: always go through the fetcher (robots.txt, per-domain rate limit, size limits, SSRF guard).
- Tests use the mock model and a fake network (`tests/conftest.py`, `tests/web_fixtures.py`): no internet needed.

## Daily commands

```bash
# backend
cd apps/api && source .venv/bin/activate
pytest -q                                  # all tests (SQLite); TEST_DATABASE_URL=postgresql+asyncpg://… for Postgres
ruff check app tests                       # lint
uvicorn app.main:app --reload              # API on :8000
python -m app.worker                       # worker (second terminal)
python -m app.cli create-client --name "Acme" --domain acme.com --rooms seo,leads

# frontend
cd apps/web && pnpm dev                    # dashboard on :3000 (proxies /api to :8000)
pnpm exec tsc --noEmit && pnpm build       # type-check + production build
```

## Where to read next

- [rooms/seo-room.md](rooms/seo-room.md) and [rooms/lead-room.md](rooms/lead-room.md) — every agent, setting and safeguard
- [setup/local-dev.md](setup/local-dev.md) — run everything on your laptop
- [setup/vps-hostinger-kvm8.md](setup/vps-hostinger-kvm8.md) — production deploy
- [platform/API.md](platform/API.md) — HTTP API reference
- [decisions/](decisions/) — why things are built this way (ADRs)

# Aentazo API

Two APIs, one server (`uvicorn aentazo.main:app`):

| API | Base | Auth | Used by |
| --- | --- | --- | --- |
| **Dashboard API** | `/api/v1` | Session cookie + CSRF header | The Aentazo dashboard |
| **Public API** | `/api/public/v1` | API key (`Authorization: Bearer lf_pk_…`, `X-API-Key`, or `?key=` for the widget) | Client websites, apps, the SDKs, the embed widget |

Types: harness and rooms in [`apps/web/lib/aentazo-types.ts`](../../apps/web/lib/aentazo-types.ts) (mirrors
`apps/api/aentazo/api/teams.py`), platform objects in `apps/web/lib/platform-types.ts` and `platform-ops-types.ts`.
Interactive docs (non-production): `/api/v1/docs`.

## 1. Session, workspace, health

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/health` | `{status, …}` (no auth; used by Docker and the setup scripts) |
| GET / POST | `/auth/setup` | First-run admin creation when no user exists |
| POST | `/auth/login` · `/auth/logout` | session cookies (`lf_session`, `lf_csrf`) |
| POST | `/auth/register` | `Me` (only when `ALLOW_SIGNUP=true`: creates user, workspace, owner membership, free plan) |
| GET | `/auth/me` | `Me`: user, active workspace, the workspaces this user may open, CSRF token, model provider |

Every dashboard request may send `X-Workspace: <slug>` (or `?workspace=<slug>` for EventSource). It is honoured when
the user has an active membership in that workspace; platform admins without one get read-only support access
(audited). Every row, run, event and setting is workspace-scoped.

## 2. Rooms, registry and harness (`aentazo/api/teams.py`)

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/registry` | `RegistryOut`: teams, primary agents, sub-agents, registry problems |
| GET | `/registry/agents/{key}` | `AgentDetail`: manifest, composition, sub-agent manifests, the workspace's agent row, config schema, prompt keys |
| GET | `/teams` | `{ items: TeamSummary[] }` (SEO room first; live counts from real runs only) |
| GET | `/teams/{key}` | `TeamDetail`: + compositions, manifests, datasets with record counts |
| POST | `/teams/{key}/activate` | `InstallReport` (body `{ overrides?: {agent_key: config} }`): datasets, agents, workflows; idempotent |
| GET | `/teams/{key}/live?run_id=&agent=` | `RoomLive`: the run to animate (given, newest active, or newest) + its last 80 events |
| GET | `/keyword-map` | `KeywordMapOut`: keyword map + page plan records and stats |
| GET | `/leads` | `LeadsOut`: leads with score, category, owner, reason, CRM status |
| POST | `/onboarding/discover` | `OnboardingDiscoverOut` (body `{ url }`): dry run of the onboarding agent, proposal with evidence |
| POST | `/onboarding/apply` | `{ reports: InstallReport[] }` (body `OnboardingApplyIn`): sets the website, activates rooms with the proposal |

The workspace brain (memory, skills, chat agent, learning loop) has its own endpoints: see [brain.md](brain.md).

## 3. Agents, workflows, runs

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/agents` · `/agents/overview` | `{ items: ManagedAgent[] }` · `AgentsOverview` |
| GET / PATCH / DELETE | `/agents/{id}` | PATCH validates the config against the agent's schema (rules + harness settings) and creates a new version |
| POST | `/agents/{id}/run` | `PipelineRun` (body `{ input? }`: the agent runs alone) |
| POST | `/agents/{id}/test` | dry run on the given input (nothing persisted, gated effects never act) |
| POST | `/agents/{id}/pause` · `/resume` · `/disable` | `ManagedAgent` |
| GET | `/agents/{id}/versions` · POST `/agents/{id}/versions/{n}/restore` | version history and one-click restore |
| GET | `/agents/{id}/executions` · `/outputs` · `/events?after=` | history, last outputs, execution events |
| GET | `/agent-types` · `/tools` | built-in engines (advanced custom agents) · the tool registry |
| GET / POST | `/pipelines` | workflows (rooms install theirs on activation) |
| GET / PATCH / DELETE | `/pipelines/{id}` · GET `/pipelines/{id}/versions` | steps, trigger (manual / schedule / webhook), approval policy |
| POST | `/pipelines/{id}/run` | `PipelineRun` |
| GET | `/runs?pipeline_id=&agent_id=&status=` · `/runs/{id}` | runs; each step carries `substeps` (2.1, 2.2, …) and its `budget` |
| GET | `/runs/{id}/events?after=` | execution events (`step.*`, `substep.*`, `tool.*`, `model.called`, `approval.requested`, `budget.exceeded`, `contract.violation`) |
| POST | `/runs/{id}/approve` · `/reject` · `/cancel` | resume at the exact paused sub-step · stop with a reason (also feeds the learning loop) · cancel |
| GET | `/events/stream?run_id=&agent_id=` | **SSE**: `id` / `event` / `data`; honours `Last-Event-ID`; heartbeat every 15 s |
| GET | `/activity?limit=` | recent execution events of the workspace |

## 4. Content, datasets, connections, keys

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/content?status=&q=` · GET / PATCH / DELETE `/content/{id}` | content items (drafts, approved, published) with SEO, quality, images, publications |
| POST | `/content/{id}/approve` · `/reject` · `/publish` | human decisions and manual publishing |
| GET / POST | `/datasets` · GET / PATCH / DELETE `/datasets/{id}` | structured data (keyword map, page plan, audit, leads, your own records) |
| GET / POST | `/datasets/{id}/records` · PATCH / DELETE `/datasets/{id}/records/{record_id}` · POST `/datasets/{id}/import` | records (upsert on the key field) |
| POST | `/assistant/chat` | dataset comparison assistant (dashboard playground) |
| GET | `/connection-kinds` · GET / POST `/connections` · PATCH / DELETE `/connections/{id}` · POST `/connections/{id}/test` · GET `/connections/{id}/deliveries` | websites, channels, CRMs and GitHub (secrets encrypted, never returned) |
| GET / POST / DELETE | `/api-keys` · `/api-keys/{id}` | scoped public API keys (`content:read`, `datasets:read`, `assistant:chat`, `runs:write`, `runs:read`); the secret is shown once |
| GET / PUT | `/settings/prompts/{key}` · POST `/settings/prompts/{key}/activate` | versioned prompts per workspace (`agents/<agent key>`) |

## 5. Workspaces, members, usage (operator)

| Method | Path | Returns |
| --- | --- | --- |
| GET / POST | `/workspaces` · GET / PATCH / DELETE `/workspaces/{slug}` | provider workspaces (PATCH: name, domain, website, timezone, brand colour, models; platform admin: plan, status) |
| GET | `/dashboard/workspace` · `/platform/overview` · `/platform/health` | workspace summary · platform overview · health (admin) |
| GET / POST / PATCH / DELETE | `/members` · `/members/{id}` | memberships (owner, admin, developer, operator, analyst, viewer) |
| GET | `/usage` · `/audit` · `/plans` · `/notifications` (POST `/notifications/read-all`) | quotas, audit trail, plans, notifications |

Quotas are enforced when work is queued (`429 quota_exceeded` with `{ limit, used }`): runs per day, concurrent
runs, agents, members, records and public API calls per day. Suspended workspaces can't run anything.

## 6. Public API (`/api/public/v1`)

CORS is open (`*`) on this prefix. Every key belongs to one workspace, so URLs carry no workspace slug.

| Method | Path | Scope | Returns |
| --- | --- | --- | --- |
| GET | `/content?format=&tag=&limit=&offset=` · `/content/{slug}` · `/rss.xml?key=` | `content:read` | published content |
| GET | `/datasets/{slug}/records?q=&sort=field:desc` · `/datasets/{slug}/records/{key}` | `datasets:read` | public dataset records |
| POST | `/chat` | `assistant:chat` | comparison assistant answer (rate limited per key + IP) |
| POST | `/workflows/{pipeline_id}/run` · `/agents/{agent_id}/run` | `runs:write` | `PublicRun` (`Idempotency-Key` de-duplicates for 24 h) |
| GET | `/runs/{run_id}` | `runs:read` | `PublicRun` |
| POST | `/hooks/pipelines/{pipeline_id}?token=…` | the webhook token | `{ run_id }`; optional `X-Aentazo-Signature` (HMAC-SHA256 of the raw body keyed with the token); idempotent by `Idempotency-Key` / `X-Event-Id` / `event_id` |

## 7. Outbound webhooks

Publishing to a `nextjs` or `webhook` connection POSTs `{"event": "content.published", "workspace": "<slug>",
"content": PublicContent}` with `X-Aentazo-Event` and `X-Aentazo-Signature: sha256=<hex HMAC of the raw body,
keyed with the connection secret>`. Failed
deliveries retry 3 times (30 s, 2 min, 10 min). Receivers: [integrations/webhook.md](../integrations/webhook.md).

Errors: `429 quota_exceeded`, `423 workspace_suspended`, `403 workspace_forbidden`, `422 invalid_config` (with the
list of problems), `409 not_awaiting_approval`.

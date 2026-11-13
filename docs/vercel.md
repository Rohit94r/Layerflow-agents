# Deploying on Vercel (Services)

The repository deploys as **one Vercel project with two services**, configured in
[`vercel.json`](../vercel.json):

| Service | Root | Framework | Public path |
| --- | --- | --- | --- |
| `api` | `apps/api` | FastAPI | `/api/*` and `/site/*` |
| `web` | `apps/web` | Next.js | everything else (`/`) |

Both services are exposed through top-level rewrites, so they share one domain and
the browser keeps calling `/api/v1/*` on the same origin (session cookie + CSRF
double-submit keep working). No service-to-service binding is needed: the web app has
no server-side fetch to the API — every call is made by the browser to the public
`/api` path, including the SSE stream at `/api/v1/articles/{id}/events`.

On Vercel, `apps/web/next.config.ts` skips its local-dev proxy rewrites. Locally,
`next dev` still proxies `/api` and `/site` to `API_INTERNAL_URL`
(default `http://localhost:8000`), as before.

## Environment variables

Set these on the Vercel project (Production and Preview). Placeholders are the same
names used in `.env.example`.

| Variable | Notes |
| --- | --- |
| `APP_ENV` | `production` — the API refuses to boot without a real `APP_SECRET_KEY` |
| `APP_SECRET_KEY` | 32+ random characters |
| `APP_BASE_URL` | Public URL, e.g. `https://layerflow-agents.vercel.app` |
| `DATABASE_URL` | External Postgres, e.g. `postgresql+asyncpg://user:pass@host/db` (SQLite does not persist on Vercel) |
| `MODEL_PROVIDER` | `ollama`, `openai_compat`, or `mock` |
| `OLLAMA_BASE_URL` / `OPENAI_COMPAT_*` | Reachable over the public internet from Vercel Functions |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Used by the one-time bootstrap below |
| `SITE_ROOT`, `ARTIFACTS_DIR`, `FETCH_CACHE_DIR`, `BACKUP_DIR` | Point at `/tmp/...`; Vercel's filesystem is ephemeral |

Do **not** set `API_INTERNAL_URL` on Vercel — there is no binding in this topology.

## First deploy checklist

Vercel Functions do not run `docker-entrypoint.sh`, so the one-time database setup
must be run separately against the external database:

```bash
cd apps/api
DATABASE_URL='postgresql+asyncpg://…' python -m app.cli migrate
DATABASE_URL='postgresql+asyncpg://…' python -m app.cli bootstrap
```

`bootstrap` is idempotent: it creates the tenant, seeds sources from
`config/sources/feeds.yaml`, creates the admin from `ADMIN_EMAIL`/`ADMIN_PASSWORD`,
and loads eval cases.

The Python build step (`apps/api/vercel_build.py`, wired via
`[tool.vercel.scripts] build` in `apps/api/pyproject.toml`) copies the repo-level
`prompts/`, `config/`, `templates/`, and `evals/` directories into the `apps/api`
service root, because Vercel only packages files under a service root.

## Known platform differences

- **Worker:** the API queues work; `python -m app.worker` is a long-running process
  and is not part of this deployment. Run the worker on a VPS/container, or add a
  Vercel Daemon. Without it, discovery/generation jobs stay queued.
- **Local staging site:** `PUBLISH_TARGET=ten_static` without SFTP writes to
  `SITE_ROOT` (served at `/site/*`). That filesystem is ephemeral on Vercel, so use
  SFTP/exports (or object storage) for durable publishing.
- **SSE:** the article event stream runs for up to 30 minutes but a function has a
  finite `maxDuration` (configured as 300s). `EventSource` reconnects automatically
  (`retry: 3000`), and the UI also has a polling fallback.

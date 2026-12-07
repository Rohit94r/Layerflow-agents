# Local development

Run the API, the worker and the dashboard on your laptop (macOS, Linux or Windows). No Docker needed.
Deploying for real? Use [vps-hostinger-kvm8.md](./vps-hostinger-kvm8.md).

```
Browser ──► Next.js dashboard (:3000) ──/api──► FastAPI (:8000) ──► SQLite (apps/api/data/dev.db)
                                                    │
                                     Worker ────────┴──► Ollama (:11434) or the mock model
                                                    └──► the web (Lead Finder, research, audits)
```

Three processes: **API** (`uvicorn`), **worker** (`python -m app.worker`, runs workflows, publishing, emails and
schedules) and **web** (`pnpm dev`). Without the worker nothing runs: runs stay *queued*.

## 1. Requirements

| Tool | Version | Check |
| --- | --- | --- |
| Python | 3.12 | `python3.12 --version` |
| Node.js + pnpm | Node 22+, pnpm 10 | `node --version`, `pnpm --version` |
| Ollama (optional) | any recent | `curl localhost:11434/api/tags` |

Without Ollama use `MODEL_PROVIDER=mock`: deterministic placeholder text, fine for UI work and tests.

## 2. First-time setup

```bash
# backend
cd apps/api
python3.12 -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cat > .env <<'EOF'
APP_ENV=development
DATABASE_URL=sqlite+aiosqlite:///./data/dev.db
MODEL_PROVIDER=mock                 # or ollama (then pull the models below)
ADMIN_EMAIL=you@example.com         # a real-looking domain; .local addresses are rejected
ADMIN_PASSWORD=change-me-please
TENANT_DEFAULT=main
EOF
python -m app.cli migrate           # create the database
python -m app.cli bootstrap         # home workspace + admin
python -m app.cli create-client --name "Test Client" --domain example.com --rooms seo,leads

# models (only with MODEL_PROVIDER=ollama)
ollama pull qwen2.5:7b-instruct && ollama pull qwen2.5:3b-instruct && ollama pull nomic-embed-text

# frontend
cd ../web && pnpm install
```

`DISABLE_AUTH=true` in `apps/api/.env` skips login locally (refused when `APP_ENV=production`).

## 3. Run

One command (prints all logs, Ctrl+C stops everything):

```bash
./scripts/dev.sh                    # dashboard on http://localhost:3100 (WEB_PORT=3000 to change)
```

Or three terminals:

```bash
cd apps/api && source .venv/bin/activate && uvicorn app.main:app --reload     # API  :8000
cd apps/api && source .venv/bin/activate && python -m app.worker              # worker
cd apps/web && pnpm dev                                                       # web  :3000
```

The dashboard proxies `/api/*` to `API_INTERNAL_URL` (default `http://localhost:8000`). Log in, switch to
*Test Client* in the workspace switcher, open **Rooms**.

## 4. Try the rooms locally

- **SEO Room**: Workflows → *SEO · Keyword research* → Run now (needs internet for search suggestions) → Data →
  Keywords fills → *SEO · Daily articles* → Run now → Content shows a draft → Approve → it is scheduled into the next slot.
  Connect a test webhook (e.g. a request bin) as the website to see the publish payload.
- **Lead Room**: add a *Web search API* connection (Brave/Serper free tiers work) and an *Email (SMTP)* connection
  (use a test inbox such as Mailpit: `docker run -p 8025:8025 -p 1025:1025 axllent/mailpit`, host `localhost`,
  port 1025 — set `CONNECTIONS_ALLOW_PRIVATE=true` so the API may reach localhost). Run *Leads · Find & email*, review
  in Outreach, approve.

## 5. Tests and checks

```bash
cd apps/api && source .venv/bin/activate
pytest -q                                   # ~90 tests, offline: mock model + fake network (tests/web_fixtures.py)
ruff check app tests
# optional: the same suite on Postgres (drops/recreates tables — use a throwaway database)
TEST_DATABASE_URL=postgresql+asyncpg://user@localhost:5432/layerflow_test pytest -q

cd apps/web
pnpm exec tsc --noEmit && pnpm build
```

## 6. Useful commands

| Command (in `apps/api`) | Does |
| --- | --- |
| `python -m app.cli migrate` | apply database migrations |
| `python -m app.cli bootstrap` | create the home workspace and first admin (idempotent) |
| `python -m app.cli create-client --name … --domain … --rooms seo,leads [--plan pro] [--owner-email … --owner-password …]` | new client workspace with rooms |
| `python -m app.cli install-room --workspace <slug> --room seo` | install / top up a room |
| `python -m app.cli create-admin --email … --password …` | create or reset an owner |
| `python -m app.cli drain` | process all queued jobs once and exit (debugging without a worker) |
| `python -m app.cli reset-runs --yes` | delete run history (stop API + worker first) |
| `python ../../scripts/catalog_docs.py` | regenerate `docs/product/agents.md` after editing `config/catalog/agents.json` |

## 7. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Runs stay *queued* | the worker is not running |
| Login returns 422 | `ADMIN_EMAIL` uses a non-public domain; use e.g. `you@example.com` and run `create-admin` |
| Dashboard shows "Cannot reach the API" | API not on :8000, or set `API_INTERNAL_URL` before `pnpm dev` |
| Model steps time out | smaller writer (`MODEL_WRITER=qwen2.5:3b-instruct`) or raise `MODEL_TIMEOUT_S` |
| `database is locked` (SQLite) | only one worker against SQLite; use Postgres for anything heavier |
| Fresh start | stop everything, delete `apps/api/data/dev.db`, run migrate + bootstrap again |

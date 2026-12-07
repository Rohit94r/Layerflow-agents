# LayerFlow

**Agent rooms for businesses.** Each client gets its own workspace and buys one or both rooms. A room is a team of AI
agents that works every day, end to end, and asks a person before anything leaves the platform.

| Room | Every day | The client only… |
| --- | --- | --- |
| **SEO Room** | finds keywords → researches each topic → writes an SEO article with title, meta description, slug, schema and images → checks quality → schedules it into the next publishing slot on the client's site (Next.js, WordPress, Ghost, any webhook) → checks what is published and audits the site weekly | approves or edits the day's draft |
| **Lead Room** | finds companies that match the ideal customer → collects the contacts they publish → scores them → writes a personal email for each → sends approved emails from the client's mailbox with unsubscribe, daily cap and pacing → follows up unless they replied | approves or edits the emails |

Self-hosted on one VPS with local open-weight models (Ollama + Qwen): **no per-token API bill**.

| | |
| --- | --- |
| **New here? Start with** | [docs/STRUCTURE.md](docs/STRUCTURE.md) — what is where, how a request flows, which file to change |
| **The rooms** | [SEO Room](docs/rooms/seo-room.md) · [Lead Room](docs/rooms/lead-room.md) |
| **Run locally** | [docs/setup/local-dev.md](docs/setup/local-dev.md) |
| **Deploy on a VPS** | `sudo bash scripts/vps/install.sh` · [guide (8 vCPU / 32 GB)](docs/setup/vps-hostinger-kvm8.md) · [16 GB box](docs/setup/vps-kvm4-16gb.md) · [models](docs/setup/models.md) · [runbook](docs/ops/runbook.md) |
| **Connect client sites** | [Next.js](docs/integrations/nextjs.md) · [WordPress](docs/integrations/wordpress.md) · [Webhooks](docs/integrations/webhook.md) · [SDKs + public API](docs/integrations/sdk.md) |
| **All docs** | [docs/README.md](docs/README.md) |

## How it works

```
Client workspace ─► Room (installed) ─► Workflows (scheduled) ─► Agents (engines) ─► Review queue ─► Publish / Send
                                                                  │                    (Content, Outreach)
                                                                  └─► Datasets (keyword backlog, leads list)
```

- **Multi-client**: every row is scoped to a workspace; operators (you) create clients and install rooms from
  *Platform → Clients* or `python -m app.cli create-client --name … --domain … --rooms seo,leads`. Clients log in and
  see only their workspace. Plans limit agents, runs per day and records.
- **Human in the loop**: articles pause in *Content*, emails in *Outreach*, until approved.
- **Reliable**: a Postgres job queue and worker with retries, approval pauses, schedules, publishing slots, live run
  events, audit log, notifications, backups.

## Stack

Next.js 16 dashboard · FastAPI + SQLAlchemy (async) · Postgres (data + job queue) · Python worker · Ollama
(Qwen2.5 3B/7B) · Caddy (automatic HTTPS) · Docker Compose.

## Repository layout

```
apps/api          FastAPI API + worker + CLI + migrations + tests      ← app/rooms/ = the products
apps/web          Next.js dashboard
config/catalog    agent catalogue (presets shown in the dashboard)
packages/         SDKs for client websites (TypeScript, Python)
integrations/     drop-in code for client sites: Next.js receiver, WordPress plugin, MCP adapter
infra/            Postgres init, systemd units
scripts/          VPS install/update, backup/restore, local model setup
docs/             structure guide, rooms, setup, integrations, API, ops, decisions
```

## Quick start (local)

```bash
# API + worker (Python 3.12)
cd apps/api && python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
cp ../../.env.example .env   # set APP_ENV=development, DATABASE_URL=sqlite+aiosqlite:///./data/dev.db, MODEL_PROVIDER=mock (or ollama)
python -m app.cli migrate && python -m app.cli bootstrap
uvicorn app.main:app --reload            # terminal 1
python -m app.worker                     # terminal 2

# dashboard
cd apps/web && pnpm install && pnpm dev  # http://localhost:3000
```

Tests run offline with a mock model and a fake network: `cd apps/api && pytest -q`.

## License

Private project. All rights reserved.

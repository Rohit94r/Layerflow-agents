# Aentazo

**Self-hosted AI agent teams for the providers you work with: an SEO room and a lead room per workspace, with a real
harness, human approvals and a brain that learns.** Runs on local open-weight models (Ollama), so there is no
per-token bill. Neon is the database.

| | |
| --- | --- |
| **Run it on your PC** | `scripts/setup-local.sh` (or `scripts\setup-local.ps1` on Windows), then `pnpm dev`: API :8000, worker, dashboard :3000 |
| **Tests** | `cd apps/api && python -m pytest` · `cd apps/web && pnpm typecheck` · `python -m aentazo.cli doctor` |
| **Deploy (VPS)** | `sudo bash scripts/vps/install.sh`. Push to `main` → tests → live. One-time: `bash scripts/vps/setup-auto-deploy.sh user@host /path/on/server` |
| **Website** | The Anetazo website (`public/landing/index.html` at `/`, `ai.html` at `/agents/improved`, `public/assets/`) is static HTML cloned unchanged from `anetazo-website`; `apps/web/proxy.ts` serves it to signed-out visitors |
| **Code map** | [AGENTS.md](AGENTS.md) |

## Repository layout

```
apps/api/aentazo/   the backend (FastAPI app, worker, CLI, harness, agents, brain, platform core)
apps/api/alembic/   database migrations (Neon)
apps/api/tests/     offline test suite (SQLite, mock model, mocked internet)
apps/web/           the dashboard (Next.js): rooms with animated agents, runs, brain, keyword map, leads, onboarding
config/             agent registry: teams/, agents/, subagents/, cities/, tenants/
prompts/agents/     versioned, client-overridable agent prompts
packages/           contracts (JSON schemas), sdk-typescript (@aentazo/sdk), sdk-python (aentazo_sdk)
integrations/       copy-paste kits for client sites (Next.js, WordPress, webhook receivers, MCP)
scripts/            setup-local.ps1 / .sh, dev.mjs (pnpm dev), bench_model.py, vps/ (install, update, models, backup)
infra/              systemd units, local Postgres init (optional)
design/brand/       logo source files
```

Private project. All rights reserved.

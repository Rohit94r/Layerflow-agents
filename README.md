# Aentazo

**Self-hosted AI agent teams for the providers you work with: an SEO room and a lead room per workspace, with a real
harness, human approvals and a brain that learns.** Runs on local open-weight models (Ollama), so there is no
per-token bill. Neon is the database.

| | |
| --- | --- |
| **Run it on your PC** | `powershell -ExecutionPolicy Bypass -File scripts\setup-local.ps1`, then `pnpm dev` · [guide](docs/setup/local-dev.md) |
| **Database** | [Neon setup](docs/setup/neon.md) |
| **Deploy (Hostinger KVM 4)** | `sudo bash scripts/vps/install.sh` · [runbook](docs/setup/vps-kvm4.md) |
| **Auto-deploy** | Push to `main` → tests → live on the VPS in a few minutes. One-time: `bash scripts/vps/setup-auto-deploy.sh user@host /path/on/server` |
| **What it is** | [Product overview](docs/product/overview.md) · [Agents](docs/platform/agents.md) · [Harness](docs/platform/harness.md) · [Brain](docs/platform/brain.md) |
| **Connect client sites** | [Integrations](docs/integrations/README.md) · [API](docs/platform/API.md) |
| **All docs** | [docs/README.md](docs/README.md) |
| **New here? (intern/dev)** | [docs/STRUCTURE.md](docs/STRUCTURE.md) · [CONTRIBUTING.md](CONTRIBUTING.md) |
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
docs/               every document
```

Private project. All rights reserved.

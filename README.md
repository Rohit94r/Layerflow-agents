# Aentazo

**Self-hosted AI agent teams for your clients' websites, sold as agents plus the harness that keeps them safe.**
One install serves many provider workspaces. Each workspace gets rooms of agents (SEO first, then Leads) that do
real work: they crawl and audit the site, build a city × course keyword map, write evidence-backed blogs with
licensed images, prepare metadata and code diffs, publish after a human approves, verify the live page, and score
and route leads. All of it runs on local open-weight models (Ollama), with no per-token bill.

| | |
| --- | --- |
| **Run it locally (Windows/macOS/Linux)** | [docs/setup/local-dev.md](docs/setup/local-dev.md): `pnpm dev` starts API + worker + dashboard |
| **Deploy on a Hostinger KVM 4** | `sudo bash scripts/vps/install.sh` · [runbook](docs/setup/vps-kvm4.md) · [models](docs/setup/models.md) |
| **How agents run** | [The harness](docs/platform/harness.md) · [Agent roster](docs/platform/agents.md) |
| **Connect client sites** | [Next.js](docs/integrations/nextjs.md) · [WordPress](docs/integrations/wordpress.md) · [Webhooks](docs/integrations/webhook.md) · [SDKs + run API](docs/integrations/sdk.md) · [Embed widget](docs/integrations/embed-widget.md) |
| **All docs** | [docs/README.md](docs/README.md) |

## What a client sees

- **Rooms.** The SEO Room and the Lead Room (plus Quality, Content and Client Desk). Each agent is a character at a
  desk. Its bubble says what it is really doing right now, taken from the run's event log: reading a page,
  thinking with the model, saving a record, waiting for approval. Click an agent to open its own room and watch its
  sub-agents pass the work along. A clearly labelled **Walkthrough** explains a team when nothing is running.
- **Customise.** Every agent's rules (cities, templates, word counts, owners…), prompts, switched-off steps,
  blocked tools, approval policy, budgets and model. Every save is a version, and restoring one takes one click.
- **Approve.** Publishing, CRM pushes, notifications and code patches wait for a human by default, and code
  patches always do. A run pauses at the exact step and resumes there after approval.
- **Integrate.** API keys, signed webhooks, SDKs (`@aentazo/sdk`, `aentazo-sdk`), Next.js/WordPress connectors,
  embed widget.

## The harness in one paragraph

Every agent has a manifest (`config/agents/*.yaml`, `config/subagents/*.yaml`): runner, typed I/O contract, model
role, versioned prompt, tool allowlist (deny by default), budgets, retry policy, approval policy and error policy.
A primary agent runs as a team of sub-agent steps with one shared budget. Steps are nested rows in the run log
(`2.1 keyword_expand`, `2.2 intent_classify`, …), and each step is checkpointed, so approvals and worker crashes
resume exactly where they stopped. Calls go through the tool registry and the model gateway, which emit redacted
events. Rules come first and the model second: a model output never overrides a rule. Details:
[docs/platform/harness.md](docs/platform/harness.md).

## Sample project

`python -m app.cli seed-sample` creates **CollegeApplier**, the one sample project. It has an SEO Room and a Lead
Room on a SAMPLE-labelled colleges dataset (fictional names, illustrative figures). It creates no runs, content or
leads: everything you see comes from runs you start. Everything else in the product starts empty and fills from
real work.

## Stack

Next.js 16 dashboard · FastAPI + SQLAlchemy · Postgres (state + job queue) · Python worker (model lane + io lane) ·
Ollama (qwen2.5 3B fast / 7B writer, nomic-embed) · Caddy (auto HTTPS) · Docker Compose.

## Repository layout

```
apps/api/aentazo/   agents + harness (registry, team runner, budgets, contracts, tools, rooms API, sample project)
apps/api/app/       platform core reused by the harness (auth, tenancy, models, queue, tool registry, model gateway)
apps/web/           dashboard (rooms + animation, agents, runs, keyword map, leads, onboarding, developers)
config/             agent registry: agents/, subagents/, teams/, cities/, samples/ (+ legacy catalogue and tenants)
packages/           contracts (JSON schemas), sdk-typescript (@aentazo/sdk), sdk-python (aentazo-sdk)
prompts/agents/     versioned, client-overridable agent prompts
scripts/            dev.mjs (pnpm dev), vps/ (install, update, models, backup), backup/restore checks, benchmarks
docs/               setup, platform, integrations, ops, decisions
legacy/ten/         the original newsroom (still runs for the `ten` workspace; see its README)
archive/            staged deletions, with the reason for each
```

Where to add things: [AGENTS.md](AGENTS.md).

## Tests

`cd apps/api && .venv/Scripts/python -m pytest` (`.venv/bin/python` on macOS/Linux) runs fully offline with SQLite,
a mock model and a mocked internet. The mock model exists only for tests and is refused when `APP_ENV=production`.

No ranking guarantees: the SEO agents report coverage, uniqueness, freshness, internal links and measurements,
never promised positions.

## License

Private project. All rights reserved.

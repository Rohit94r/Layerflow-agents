# Contributing

Welcome. This repo is a monorepo (Python backend + Next.js dashboard + config-driven agent rooms).

## Start here

1. Read [docs/STRUCTURE.md](docs/STRUCTURE.md) — the folder map (where everything lives).
2. Read [AGENTS.md](AGENTS.md) — the code map and the rules.
3. Read [docs/platform/harness.md](docs/platform/harness.md) — how agents/runs work.

## Local setup

```bash
cp .env.example .env
pnpm install
cd apps/api && python -m pip install -e .
pnpm dev
```

Full guide: [docs/setup/local-dev.md](docs/setup/local-dev.md).

## Before you open a PR

```bash
cd apps/api && python -m pytest -q      # backend tests (offline, no real network/model)
cd apps/web && pnpm typecheck            # frontend types
```

## Where to put new work

See the cheat sheet in [docs/STRUCTURE.md](docs/STRUCTURE.md#where-to-add-things-cheat-sheet).

Golden rules:
- Put deterministic logic in code (`services/`/`seo/`/`leads/`/`scraper/`), not in prompts.
- Every data row is workspace-scoped.
- External side effects go through tools/gates.
- Don't hardcode agent lists — the registry reads `config/`.
- Tests go in `apps/api/tests/` (offline; use fixtures, never real network).

## Naming / style

- Python: ruff-formatted, type hints, small pure functions for rules.
- Frontend: Next.js app router, components under `apps/web/components/`.
- Config: YAML in `config/`, prompts in `prompts/agents/`, contracts in `packages/contracts/`.

## Need help?

- Product overview: [docs/product/overview.md](docs/product/overview.md)
- Rooms: [docs/platform/agents.md](docs/platform/agents.md)
- API: [docs/platform/API.md](docs/platform/API.md)

"""Aentazo: config-driven agents and the harness that runs them.

    aentazo/harness/    manifest loader, registry, budgets, team runner, agent call context, new tools
    aentazo/agents/     primary agents (client-visible), grouped by team
    aentazo/subagents/  reusable sub-agent steps, grouped by collect / plan / create / optimise / deliver
    aentazo/seo/        deterministic SEO libraries (city matrix, JSON-LD, link graph, live verification)
    aentazo/leads/      deterministic lead libraries (normalisation, dedupe, scoring)
    aentazo/api/        FastAPI routers for teams, rooms, registry, keyword map, leads, onboarding
    aentazo/sample/     the CollegeApplier sample project (opt-in, clearly labelled)

The platform core (auth, tenancy, models, queue, tool registry, providers) still lives in `app/` and is reused,
not rewritten. Adding an agent = manifest (config/agents or config/subagents) + runner + contract + test."""

__version__ = "2.0.0"

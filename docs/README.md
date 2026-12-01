# Aentazo documentation

## Setup
| Doc | When |
| --- | --- |
| [setup/local-dev.md](setup/local-dev.md) | Run API + worker + dashboard on your machine (Windows first) with local Ollama |
| [setup/vps-kvm4.md](setup/vps-kvm4.md) | Production on a Hostinger KVM 4: install, tuning, verification, backups, rollback, upgrades |
| [setup/models.md](setup/models.md) | Model roles (fast / writer / embed / vision), options, GPU or hosted models |

## Platform
| Doc | What it covers |
| --- | --- |
| [platform/harness.md](platform/harness.md) | Manifests, team runner, budgets, approvals, checkpoints, contracts, customisation, adding an agent |
| [platform/agents.md](platform/agents.md) | Every room, primary agent and sub-agent in plain language |
| [platform/API.md](platform/API.md) | Dashboard API + public API + webhook contract |
| [../AGENTS.md](../AGENTS.md) | Code map: where everything lives and where new things go |

## Integrations (client websites)
[integrations/README.md](integrations/README.md) · [Next.js](integrations/nextjs.md) · [WordPress](integrations/wordpress.md) · [Embed widget](integrations/embed-widget.md) · [Webhooks](integrations/webhook.md) · [SDKs, external runs & MCP](integrations/sdk.md)

## Product
| Doc | What it covers |
| --- | --- |
| [product/PLATFORM.md](product/PLATFORM.md) | Workspaces, engines, pipelines, datasets, limits |
| [product/agents.md](product/agents.md) | Guide to the engine catalogue (presets of the built-in engines) |
| [product/use-cases.md](product/use-cases.md) | Client playbooks |

## Operations and decisions
[ops/runbook.md](ops/runbook.md) · ADRs: [001 Postgres queue](decisions/ADR-001-postgres-queue.md) · [002 Ollama provider](decisions/ADR-002-ollama-provider.md) · [003 Deterministic orchestration](decisions/ADR-003-deterministic-orchestration.md) · [004 Human approval](decisions/ADR-004-human-approval-gate.md) · [005 Publishing adapters](decisions/ADR-005-publishing-adapters.md) · [006 Tenant-scoped data](decisions/ADR-006-tenant-scoped-data.md) · [007 Multi-client platform](decisions/ADR-007-multi-client-platform.md)

Legacy newsroom docs: [../legacy/ten/README.md](../legacy/ten/README.md). Staged deletions:
[../archive/2026-12-01/README.md](../archive/2026-12-01/README.md).

> Agent prompts live in [`/prompts`](../prompts/). They are runtime data (versioned, client-overridable), not documentation.

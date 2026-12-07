# LayerFlow documentation

**Start here:** [STRUCTURE.md](STRUCTURE.md) — what LayerFlow is, where every file is, how a request flows, which file
to change.

## Rooms (the products)
| Doc | What it covers |
| --- | --- |
| [rooms/seo-room.md](rooms/seo-room.md) | SEO Room: keyword backlog → daily reviewed articles → scheduled publishing → audits and daily checks |
| [rooms/lead-room.md](rooms/lead-room.md) | Lead Room: lead discovery → scoring → reviewed emails → sending rules, follow-ups, unsubscribe |
| [product/agents.md](product/agents.md) | Every catalogue agent in plain language (generated from `config/catalog/agents.json`) |
| [product/PLATFORM.md](product/PLATFORM.md) | Platform concepts: workspaces, agents, workflows, runs, plans, architecture |

## Setup
| Doc | When |
| --- | --- |
| [setup/local-dev.md](setup/local-dev.md) | Run API + worker + dashboard on your laptop |
| [setup/vps-hostinger-kvm8.md](setup/vps-hostinger-kvm8.md) | Production deploy on one VPS (8 vCPU / 32 GB) |
| [setup/vps-kvm4-16gb.md](setup/vps-kvm4-16gb.md) | Smaller VPS (4 vCPU / 16 GB) |
| [setup/models.md](setup/models.md) | Which local models to run, speed, capacity |

## Client websites
[integrations/README.md](integrations/README.md) · [Next.js](integrations/nextjs.md) · [WordPress](integrations/wordpress.md) · [Webhooks](integrations/webhook.md) · [Channels (Slack, Telegram, LinkedIn…)](integrations/channels.md) · [SDKs, public API & MCP](integrations/sdk.md) · [Embed widget](integrations/embed-widget.md)

## Reference & operations
| Doc | |
| --- | --- |
| [platform/API.md](platform/API.md) | Dashboard API, public API, webhook contract |
| [ops/runbook.md](ops/runbook.md) | Deploy, update, backups, restore, alerts, troubleshooting |

## Decisions (ADRs)
[001 Postgres queue](decisions/ADR-001-postgres-queue.md) · [002 Ollama provider](decisions/ADR-002-ollama-provider.md) · [003 Deterministic orchestration](decisions/ADR-003-deterministic-orchestration.md) · [004 Human approval](decisions/ADR-004-human-approval-gate.md) · [005 Publishing adapters](decisions/ADR-005-publishing-adapters.md) · [006 Tenant-scoped data](decisions/ADR-006-tenant-scoped-data.md) · [007 Multi-client platform](decisions/ADR-007-multi-client-platform.md)

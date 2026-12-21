# Aentazo documentation

Every document lives in this folder. The root `README.md` and `AGENTS.md` only point here.

## Start here
| Doc | What it covers |
| --- | --- |
| [product/overview.md](product/overview.md) | What Aentazo is, the rooms and agents, why it can be trusted, honest limits |
| [setup/local-dev.md](setup/local-dev.md) | Run it on your PC (Windows first): `scripts/setup-local.ps1`, then `pnpm dev` |
| [setup/neon.md](setup/neon.md) | The database: create the Neon project, connection strings, branches, backups, free-tier tips |
| [setup/vps-kvm4.md](setup/vps-kvm4.md) | Production on a Hostinger KVM 4: install, tuning, verification, backups, updates, rollback |
| [setup/models.md](setup/models.md) | Model roles (fast / writer / embed / vision), options, GPU or hosted models |

## How it works
| Doc | What it covers |
| --- | --- |
| [platform/harness.md](platform/harness.md) | Manifests, the team runner, budgets, approvals, checkpoints, contracts, customisation, adding an agent |
| [platform/agents.md](platform/agents.md) | Every room, primary agent and sub-agent in plain language |
| [platform/rooms-scraper-images.md](platform/rooms-scraper-images.md) | The Web Scraper Room and the Image Room: agents, settings, datasets, honest limits |
| [rooms/lead-generation-room.md](rooms/lead-generation-room.md) | The Lead Generation Room: agents, workflows, datasets, approvals, connections, honest limits |
| [rooms/lead-gen-skill-research.md](rooms/lead-gen-skill-research.md) | What the Lead Generation Room took from the open-source lead-generation skills, and what it deferred |
| [platform/seo-playbooks.md](platform/seo-playbooks.md) | What the SEO room learned from claude-seo (MIT), how playbooks reach agents |
| [platform/autopilot.md](platform/autopilot.md) | 24/7 autopilot, the Fleet page, "what changed on your website", agent tuning, the topic backlog |
| [platform/brain.md](platform/brain.md) | Workspace memory, skills, the chat agent and the learning loop |
| [platform/API.md](platform/API.md) | Dashboard API, public API, webhooks |
| [../AGENTS.md](../AGENTS.md) | Code map: where everything lives and where new things go |

## Connecting client websites
[integrations/README.md](integrations/README.md) · [Next.js](integrations/nextjs.md) · [WordPress](integrations/wordpress.md) ·
[Embed widget](integrations/embed-widget.md) · [Webhooks](integrations/webhook.md) · [SDKs, external runs & MCP](integrations/sdk.md) ·
[Channels](integrations/channels.md) · [Lead connections](integrations/lead-connections.md) · [Search Console](integrations/search-console.md)

## Decisions (ADRs)
[001 Agent registry + one harness](decisions/ADR-001-config-driven-agent-registry.md) ·
[002 Rules first, model second](decisions/ADR-002-rules-first-model-second.md) ·
[003 Human approval per effect](decisions/ADR-003-human-approval-per-effect.md) ·
[004 Neon Postgres](decisions/ADR-004-neon-postgres.md) ·
[005 Local models by role](decisions/ADR-005-local-models-by-role.md) ·
[006 Workspace isolation](decisions/ADR-006-workspace-isolation.md) ·
[007 Workspace brain](decisions/ADR-007-workspace-brain.md)

## Other
[brand.md](brand.md) (logo files and the Aentazo/Anetazo spelling note)

> Agent prompts live in [`/prompts/agents`](../prompts/agents/) and agent definitions in [`/config`](../config/). They are
> runtime data read by the agents, not documentation.

# LayerFlow: the platform behind the rooms

**Businesses buy agent rooms; LayerFlow runs them.** Each client gets an isolated workspace, installs the
[SEO Room](../rooms/seo-room.md) and/or the [Lead Room](../rooms/lead-room.md), connects its website and mailbox,
and reviews what the agents produce. One self-hosted install runs every client.

---

## 1. Client journey

```
You create the client (Platform → Clients, or `app.cli create-client`) ─► install rooms ─► client logs in
   ─► setup checklist: connect website / mailbox / search API, add keywords, set publishing slots & outreach rules
   ─► rooms run on schedule ─► client reviews in Content (articles) and Outreach (emails) ─► published / sent
```

## 2. Core concepts

```
Platform (you, the operator)        plans · catalogue · health · all clients (support access is audited)
 └─ Workspace = one company         members + roles · plan & usage · audit log · notifications
     ├─ Agents        from the catalogue or custom; config versions, schedule, limits, tools & permissions,
     │                live activity, execution history, outputs; run / pause / resume
     ├─ Workflows     agent + approval steps, conditions, error policy; manual / schedule / webhook / API; versions
     │   └─ Runs      every execution step by step, from real events (SSE live stream)
     ├─ Rooms         installed products (SEO Room, Lead Room): their datasets, agents and workflows
     ├─ Content       articles → review → schedule into publishing slots → publish
     ├─ Outreach      lead emails → review → paced sending → follow-ups; suppression list
     ├─ Datasets      structured records the agents maintain (keyword backlog, leads)
     ├─ Integrations  Next.js, WordPress, Ghost, webhook, Email (SMTP), Web search API, Slack, Discord, Telegram,
     │                LinkedIn, X, REST API; API keys with scopes, delivery history, SDKs, MCP
     └─ Assistant     optional module: Q&A over a dataset (off by default)
```

**Roles:** owner · admin · developer · operator · analyst · viewer. Every API call is checked against the caller's membership in the active workspace.
**Plans:** free · starter · pro · business · enterprise, each with limits on agents, runs/day, concurrent runs, records, API calls and members, plus access to premium agents. Quotas are enforced when work is queued. Payment checkout is **not** built in: a platform admin sets the plan, and a payment provider (Razorpay/Stripe) plugs into that one place later.

## 3. Agents: a catalogue on top of reusable engines

Rooms install their agents automatically. Beyond the rooms, workspaces can add agents from the **catalogue** ([full guide](./agents.md)). Each one is a preset configuration of a reusable **agent engine**. Every engine works through the shared **tool registry**: web fetch, search, RSS, sitemap, HTML/AI extraction, SEO analysis, dataset read/write, publish, HTTP request, notify, image discovery and model generation. Each tool has typed input/output, permissions, timeouts and retries, and every call is audited.

| Engine | Category | What it does |
| --- | --- | --- |
| `web_scraper` | Collect | Modes: auto (AI from plain field names), CSS, tables, structured data (JSON-LD/OG/microdata), crawl; follows pagination and detail pages |
| `link_collector` | Collect | URLs from pages/sitemaps/search, include/exclude patterns, canonical and de-duplicated |
| `page_watcher` | Collect | Watches pages (or one element) and reports only what changed, before → after |
| `news_monitor` | Collect | Keywords/topics → Google News + feeds, deduped, recency-filtered |
| `researcher` | Collect | Question/topic → sources → evidence pack with citations |
| `image_finder` | Images | Page images + **open-license search first** (Openverse, Wikimedia Commons) with licence, credit, size, **perceptual hash** de-duplication and optional AI alt text |
| `persona_rewriter` | Create | Rewrites in a persona/brand voice, grounded in the source |
| `multi_format` | Create | One story → article, blog, LinkedIn, X thread, Instagram, Facebook, newsletter, video script, WhatsApp |
| `report_builder` | Create | Turns items/run output into a markdown report |
| `seo_optimizer` | Quality | Title, meta, slug, keywords, JSON-LD |
| `site_auditor` | Quality | Crawls a website → technical + on-page SEO report, broken links |
| `keyword_researcher` | Quality | Keyword ideas from free search suggestions + competitor pages, grouped by intent |
| `quality_gate` | Quality | Banned phrases, length, numbers-not-in-source, duplicates |
| `fact_checker` | Quality | Claims vs sources → verified / unsupported / contradicted |
| `data_transform` | Data | Dedupe, filter, sort, limit, rename, AI-categorize |
| `dataset_builder` | Data | Scrape into a dataset, or save pipeline items into one (upsert by key) |
| `dataset_picker` | Data | Takes the next unused records (e.g. keywords) and marks them used |
| `lead_finder` | Sales | Search API / seed websites → one lead per company with its published contacts |
| `outreach_writer` | Sales | One personal email per lead → Outreach review queue |
| `followup_picker` | Sales | Sent emails with no reply after N days → follow-up step |
| `content_monitor` | Quality | Daily re-check of published articles at their live URLs |
| `auto_publisher` | Deliver | Approved content → site and channels |
| `http_action` | Deliver | Call an allowlisted REST API (CRM, Sheets, internal) |
| `notifier` | Deliver | Telegram, Slack, Discord, email, webhook |
| `comparison_assistant` | Assist | Real-time answers + exact comparison tables from a dataset |
| `custom_llm` | Any | Your prompt + output fields |

Custom chains of *collect → clean → write → save/publish/notify* can be built from these engines without backend code.

### Managing an agent

Every agent has its own page:

- **Overview**: status, current task, last/next run, success rate, duration
- **Live activity**: real execution events streamed as they happen (pages fetched, items extracted, tools called, waiting for approval)
- **Configuration**: validated form, model, instructions, limits, approval, schedule; every save is versioned and restorable
- **Tools & permissions**
- **History**: every execution with trigger, timing, tools, retries and errors
- **Outputs**: items, reports, dataset changes, content
- Controls: **Run, Pause, Resume, Disable, Schedule**

## 4. How the customer's website or app connects

| Site type | Easiest path | What they get |
| --- | --- | --- |
| **Next.js** | Copy `integrations/nextjs/lib/layerflow.ts` + the webhook route; set 3 env vars | Posts/datasets fetched with ISR caching; instant refresh on publish (signed webhook) |
| **WordPress / blog** | Add a *WordPress* connection with an Application Password (no plugin), **or** install `integrations/wordpress/layerflow-connector` | Auto-published posts with SEO meta (Yoast/RankMath/AIOSEO), shortcodes for the assistant and data tables |
| **Any backend** | Public REST API + RSS + signed webhooks | `/api/public/v1/content`, `/datasets/{slug}/records`, `/chat`, `/rss.xml` |
| **Their app triggers agents** | TypeScript / Python SDK or REST (`runs:write`) | Start a workflow or agent with input, poll status, get the output; idempotent |
| **AI clients** | Optional MCP adapter | Claude Desktop / IDE agents can query data and run workflows |

Details: [`docs/integrations/`](../integrations/README.md). Endpoint contract: [`docs/platform/API.md`](../platform/API.md).

## 5. Architecture

```
                 Client websites (Next.js · WordPress · any)        Social (LinkedIn · Telegram · X)
                        ▲  public API / widget / RSS                        ▲
                        │  signed webhooks                                  │
┌───────────────────────┴───────────────────────────────────────────────────┴──────────┐
│ VPS (Hostinger KVM 8: 8 vCPU · 32 GB)                         Caddy :443 (auto TLS)   │
│                                                                                     │
│  Next.js dashboard ──/api/v1──► FastAPI ──► Postgres (all state + job queue)        │
│  (operator + clients)            │   ▲                                              │
│                                  │   └── /api/public/v1 (API keys, CORS, rate limit)│
│                                  ▼                                                  │
│                      Worker: pipeline runs · scheduler · publishing (io lane)       │
│                                  │                                                  │
│                                  ▼                                                  │
│                      Ollama: fast 3B (chat) + writer 7B/14B + embeddings, warm       │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

- **Postgres table queue** (`FOR UPDATE SKIP LOCKED`): every pipeline run and publish is a persisted, retryable job. See [ADR-001](../decisions/ADR-001-postgres-queue.md).
- **Two worker lanes**: long model jobs (writing) never block publishing or scraping.
- **Tenant isolation**: every row carries `workspace_id` (`tenant_id`). API keys are bound to one workspace. Connection secrets are Fernet-encrypted.
- **Models are local**: no per-token bill. Switching to a GPU box or a paid API means changing `OLLAMA_BASE_URL` or `MODEL_PROVIDER`. No code changes.

## 6. What runs where

| Mode | Command | Use it for |
| --- | --- | --- |
| **Local dev** | API + worker + web, SQLite, Ollama or mock | Development. [Guide](../setup/local-dev.md) |
| **Production** | `sudo bash scripts/vps/install.sh` | The real thing on the VPS. [Guide](../setup/vps-hostinger-kvm8.md) |

## 7. Honest limits

- **CPU-only speed.** One researched article takes a few minutes on KVM 8 with the 7B writer; it runs in the background overnight or early morning, so it is ready for review. A GPU server makes everything 5–10× faster; the upgrade is a config change.
- **Scraping** respects robots.txt and rate limits and never bypasses logins, paywalls or CAPTCHAs. JavaScript-only sites may need a JSON endpoint or a sitemap instead.
- **X (Twitter)** posting is prepared for copy-paste unless the client provides API access. **LinkedIn** auto-posting needs an approved developer app. Both are honest fallbacks, not broken features.
- **Accuracy.** Agents are grounded in source text and quality-gated, but a human approval step stays on by default for anything published under a client's name.
- **Payments.** Plans, limits and entitlements are enforced, but there is no checkout yet. Connecting Razorpay or Stripe means calling the existing "set plan" action from their webhook.
- **Email invites.** New members get a one-time password shown to whoever invites them (no platform mail service).
- **SEO measurement.** No Google Search Console / analytics integration yet: rankings and traffic are not tracked.
- **Reply detection.** Outreach replies and bounces are marked by hand (no IMAP inbox reading yet).
- **Workflows are sequential** (with conditions, skips, error policies and approval steps). Parallel branches are not built.

## 8. Roadmap (next)

1. Google Search Console integration (rankings, clicks) for the SEO Room's daily report; IMAP reply/bounce detection for the Lead Room.
2. Payment provider checkout (Razorpay/Stripe) wired to plans.
3. Parallel branches + a drag-and-drop canvas for workflows.
4. Headless-browser scraping lane for JavaScript-heavy sites (Playwright), behind a feature flag.
5. Tenant knowledge bases with embeddings retrieval (documents/PDF upload) for support and research agents.
6. GPU model host + per-agent routing to paid APIs for premium clients.

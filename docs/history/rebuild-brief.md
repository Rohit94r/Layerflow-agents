> **Historical document.** This is the original brief for the Aentazo rebuild (December 2026). It is kept for
> reference only: where it differs from the code, the code and the rest of `docs/` are correct (TEN, demo mode and
> the old catalogue were removed; the database is Neon).

# Aentazo Rebuild — Master Prompt for Claude

## How to use this file

1. Open this repository root in Claude Code.
2. Paste **everything between the two markers below** as your first message.
3. Attach/point Claude to `agentsystem.md` as the audit reference (it is already in the repo).
4. Let Claude execute wave by wave. After each wave, it should report using the format in §17 and wait for your go-ahead.

> This prompt is self-contained. It includes the repo facts, the exact agent roster, the harness contract, the folder tree, the dummy-data removal list, local + VPS setup, and the acceptance tests. You do not need to explain anything else.

---

# ============================ THE PROMPT — START COPYING HERE ============================

## 0. Role and objective

You are a senior full-stack AI engineer and product architect. You are taking over an existing repository at this location and turning it into **Aentazo**: a self-hosted, multi-provider AI agent product that is **easy for a client to integrate**, **sold as agents + harness**, and **runs end-to-end on local Ollama now and on a Hostinger KVM 4 VPS later**.

Your job is NOT to build a demo. Your job is to ship a working product with:

- **16 primary agents** and **24 reusable sub-agents**, registered in a config-driven registry (this is a starting roster, not a cap — adding an agent must never require UI or harness changes).
- A **proper harness** around every single agent: manifest, typed I/O, tool allowlist, budgets, retries, approval policy, events, versioning, and a test.
- **SEO as the flagship capability**: a city/locale keyword engine, a cooperating SEO team, safe code/meta-tag patching, image insertion, publish verification, and client-editable configuration.
- **Zero dummy data** in product paths: no demo mode, no fictional seed records, no fake activity.
- A **folder structure a new developer can understand in 10 minutes**.
- **End-to-end local setup** and **end-to-end VPS setup** with verification commands.

Read `agentsystem.md` first for the full audit of the current repo. Treat it as fact, but verify anything you are unsure about by reading the code.

---

## 1. Non-negotiables — do not violate these

1. **Keep the harness, do not rewrite it.** `apps/api/app/platform/runtime.py`, `queue/jobs.py`, `tools/__init__.py`, `tools/impl.py`, `events.py`, `providers/`, auth/tenancy/API-key code, and the blueprint installer already work. Extend them.
2. **Deterministic first, model second.** Countable work (SEO checks, city expansion, scoring, dedupe, validation) is Python rules. Ollama is used only for judgment (writing, intent, reasons, summaries). A model output must never override a rule.
3. **Every external effect is approval-gated by default**: publishing, code patches, CRM pushes, emails. Read-only steps run freely.
4. **Every agent call flows through the tool registry.** Agents never call the network, dataset, or connections directly. Keep permission checks, timeouts, retries, redaction, and audit events.
5. **No fabricated UI.** The dashboard reads the real event log. If a step did not happen, do not show it as happening.
6. **No dummy data in product paths.** Demo mode, fictional seed colleges/hackathons, TEN persona fixtures, and demo SVGs must be removed from anything that ships or runs by default. Test fixtures stay in `tests/` only.
7. **Tenant isolation everywhere.** One install serves unlimited provider websites; every row, key, config, and event is workspace-scoped. No provider sees another's data.
8. **Secrets are never in agent manifests or prompts.** They live in Fernet-encrypted connection records.
9. **No LangChain, no OpenAI SDK, no new heavy framework.** The current custom `httpx` provider wrappers are fine. Keep the dependency list small.
10. **Do not break the existing 112 tests.** Every wave must leave the full suite green. Add new tests in the same wave as the code they cover.
11. **Respect robots.txt, per-domain rate limits, and public-data-only policy.** No login bypass, no paywall bypass, no personal-data harvesting.
12. **Never promise rankings.** Promise coverage, uniqueness, freshness, internal linking, and measurement.

---

## 2. What the repo is right now (verified facts — do not re-discover incorrectly)

| Fact | Evidence |
| --- | --- |
| Next.js 16 dashboard + FastAPI + SQLAlchemy + Postgres queue + Python worker + Caddy + Docker Compose | `README.md`, `docker-compose.yml`, `apps/web/package.json`, `apps/api/pyproject.toml` |
| **24 real platform engines** | `apps/api/app/platform/kinds/__init__.py` `RUNNERS` |
| **15 real legacy newsroom agents** | `apps/api/app/agents/` (`crawl.py`, `discovery.py`, `research.py`, `writer.py`, `editor.py`, `seo.py`, `critic.py`, `publisher.py`, `orchestrator.py`, …) |
| **48 catalogue presets over those 24 engines** | `config/catalog/agents.json` |
| "Lead Qualifier" is **one `custom_llm` prompt**, not an engine | `config/catalog/agents.json` key `lead_qualifier` |
| `seo_optimizer` = real deterministic metadata; `site_auditor` = real read-only crawl/audit | `kinds/seo_optimizer.py`, `kinds/site_auditor.py` |
| **No code patching, no `{city}` engine, no sub-agent orchestration, no publish verification** | confirmed absence in `kinds/` and flat loop at `runtime.py:461` |
| `orchestrator.py` is a **stage machine**, not a team runner | `apps/api/app/agents/orchestrator.py` |
| Harness supports approval pause/resume, conditions, retries, tool permissions, events, SSE | `runtime.py:449–459`, `tools/__init__.py:168–212` |
| Provider circuit breaker: 3 failures / 60 s cooldown | `providers/registry.py:12–17` |
| Tests: 11 modules / 112 functions, SQLite + mock model + mocked internet | `apps/api/tests/conftest.py` |
| Demo mode is browser-only in-memory simulation | `apps/web/lib/demo/mode.ts`, `lib/demo/index.ts` |
| `apps/web/tests/e2e/demo.spec.ts` is a **real-backend** test with `MODEL_PROVIDER=mock`, not a browser-demo test | file header |
| `anetazo-logo.png` already exists | `apps/web/public/brand/anetazo-logo.png` |
| `scripts/sync_catalog.py` keeps config / demo copy / generated docs in sync; a test enforces it | `scripts/sync_catalog.py`, `tests/test_platform_engines.py` |
| Exact public API routes | `apps/api/app/platform/routers/public.py`: `/content`, `/content/{slug}`, `/rss.xml`, `/datasets/{slug}/records`, `/datasets/{slug}/records/{key}`, `/chat`, `/hooks/pipelines/{pipeline_id}`, `/workflows/{pipeline_id}/run`, `/agents/{agent_id}/run`, `/runs/{run_id}` |

**Best code to reuse:** `web_scraper.py` (scraper), `site_auditor.py` + legacy `crawl.py` (audit), `keyword_researcher.py` (autosuggest + TF-IDF + intent), `persona_rewriter.py` + legacy `writer.py`/`editor.py` (writing), `image_finder.py` (licences + dHash), `seo_optimizer.py` + legacy `seo.py` (metadata), `quality_gate.py` + `fact_checker.py` + legacy `critic.py` (QA), `auto_publisher.py` + legacy `publisher.py` (delivery), `report_builder.py` (advisor).

---

## 3. Target product definition

**Aentazo** = one self-hosted install, unlimited provider workspaces. Each provider gets:

- A dashboard with **teams → primary agents → sub-agent steps**.
- Agents they can **customise** (prompts, rules, cities, model profile, budgets, approvals, tool allowlist, schedules) with versioned overrides.
- An **onboarding flow** that discovers their site and proposes config — no pre-filled fake data.
- **Easy integration**: API key + signed webhook + SDK + copy-paste script tag.
- Real runs, real logs, real approvals, real publishing, real verification.

Model profiles (local Ollama):

| Role | Model | Use |
| --- | --- | --- |
| `fast` | `qwen2.5:3b-instruct` | extraction, intent, tagging, alt text, scoring reasons |
| `writer` | `qwen2.5:7b-instruct` | blog writing, advisor summaries |
| `embed` | `nomic-embed-text` | dedupe, change detection |
| `vision` (optional) | `moondream` | image understanding |

If the writer is unavailable, fall back to `fast` **and flag the output** `model_fallback: true` so it is reviewed.

---

## 4. Agent roster to build

### 4.1 16 primary agents (client-visible)

| # | Primary agent | Team | Base to reuse | New work required |
| --- | --- | --- | --- | --- |
| 1 | **Web Scraper** | Content | `web_scraper.py` | Simplify config, expose sub-steps, add per-domain budget |
| 2 | **Site Crawler & Auditor** | SEO | `site_auditor.py`, `crawl.py`, `page_watcher.py`, `change_detector.py` | Add indexability, hreflang, alt coverage, duplicate fingerprint |
| 3 | **Keyword & Locale Engine** | SEO | `keyword_researcher.py` | `{city}` matrix, modifiers, `keyword_map`, `page_plan`, doorway guard |
| 4 | **Topic / Blog Finder** | SEO | `news_monitor.py`, `research.py`, `discovery.py` | Dedupe vs published, freshness × fit × evidence scoring |
| 5 | **SEO Blog Writer** | SEO | `persona_rewriter.py`, `writer.py`, `editor.py` | Evidence contract, `image_slots`, city paragraph only with local data |
| 6 | **Image Finder & Inserter** | SEO | `image_finder.py`, `media.py` | Insert into body, persist alt/credit, upload, render check |
| 7 | **SEO Applier (on-page + code)** | SEO | `seo_optimizer.py`, `seo.py` | Approval-gated diff tool, Next.js metadata + WordPress SEO fields |
| 8 | **Quality & Fact Gate** | Quality | `quality_gate.py`, `fact_checker.py`, `critic.py`, `grounding.py` | Merge deterministic gates, model rubric second |
| 9 | **Publisher & Verifier** | SEO | `auto_publisher.py`, `publisher.py` | Post-publish HTTP + on-page verification, proof in delivery log |
| 10 | **SEO Growth Advisor** | SEO | `report_builder.py`, `stats.py` | Priority scoring over real audit/content/verification data |
| 11 | **Lead Finder & Enricher** | Leads | `contact_finder` preset, `web_scraper.py` | Public-source scanning, enrichment, cross-source dedupe |
| 12 | **Lead Scorer & Router** | Leads | `custom_llm.py`, `data_transform.py`, `http_action.py`, `notifier.py` | Deterministic rule score + model reason + assignment + CRM |
| 13 | **Schema & Structured Data Agent** | SEO | `seo_optimizer.py` JSON-LD | JSON-LD for CollectionPage, ItemList, FAQPage, BreadcrumbList + validator |
| 14 | **Internal Linking Agent** | SEO | `link_collector.py`, `comparer.py` | Link graph, anchor plan, orphan detection, hub/spoke enforcement |
| 15 | **Review & Approval Assistant** | Platform | `content.py`, `diff.ts` | Human queue summary with diff + evidence + one-tap approve/reject |
| 16 | **Client Onboarding Agent** | Platform | `blueprints.py`, `webparse.py` | Read provider site, propose cities/sources/config/connections |

### 4.2 24 reusable sub-agents (composable steps, not client-facing clutter)

| Group | Sub-agents |
| --- | --- |
| Collect (6) | `url_collect`, `page_fetch`, `rss_read`, `sitemap_read`, `html_extract`, `ai_extract` |
| Research/Plan (5) | `keyword_expand`, `intent_classify`, `competitor_terms`, `topic_rank`, `evidence_build` |
| Create (5) | `outline_build`, `section_write`, `image_search`, `image_insert`, `alt_text_write` |
| Optimise (5) | `meta_build`, `jsonld_build`, `duplicate_check`, `claim_verify`, `code_patch_build` |
| Deliver (3) | `publish_dispatch`, `live_verify`, `report_summarize` |

Total build target: **40 definitions**. This is a starting roster. The registry must support agent #41 without code changes.

### 4.3 Registry rules

- One YAML manifest per definition in `config/agents/` (primary) or `config/subagents/` (sub).
- One Python runner per definition in `apps/api/aentazo/agents/` or `subagents/`.
- One JSON-schema contract in `packages/contracts/schemas/`.
- One test in `apps/api/tests/agents/` or `tests/subagents/`.
- A registry module auto-discovers manifests and validates them at startup. **No hardcoded agent count anywhere in UI, API, or docs.**
- Teams are data: `config/teams/seo.yaml` lists which sub-agents compose each primary agent. Clients toggle sub-steps on/off.

---

## 5. Harness standard — every agent MUST have this

Create `apps/api/aentazo/harness/manifest.py`. Every primary and sub-agent uses this exact manifest shape:

```yaml
key: seo_applier                       # unique, snake_case
name: SEO Applier
team: seo
kind: primary                          # primary | subagent
description: On-page metadata and approved code patches
base: seo_optimizer                    # existing engine reused
runner: aentazo.agents.seo.seo_applier.run

inputs:                                # JSON schema ref
  schema: packages/contracts/schemas/seo_input.schema.json
outputs:
  schema: packages/contracts/schemas/seo_output.schema.json

model: fast                            # fast | writer | embed | none
prompts:
  system: prompts/agents/seo_applier.md   # client-overridable
temperature: 0.2
max_tokens: 800

tools_allowlist:                       # deny by default
  - seo.analyze
  - content.save
  - repo.read
  - repo.patch

budgets:
  max_model_calls: 10
  max_tokens: 30000
  max_tool_calls: 60
  timeout_s: 900
  max_items: 50

retry:
  attempts: 2
  backoff_s: 2
  retryable: [network, rate_limited, timeout]

approval:
  publish: true
  code_patch: true
  crm_push: true
  audit_only: false

on_error: stop                         # stop | continue | retry
requires_evidence: true
client_overridable:
  - prompts
  - tools_allowlist
  - budgets
  - approval
  - rules
  - model
version: 1.0.0
```

### 5.1 Harness runtime requirements

- `RunContext` gains `budget` enforcement: raise a clear `BudgetExceeded` event before a call that would exceed limits. Never silently truncate.
- Add `team` step type: a primary agent expands into its enabled sub-agent steps, with a **shared budget** and an aggregated result.
- Team steps must be visible in the run log as nested rows (`2.1 keyword_expand`, `2.2 intent_classify`, …) so the client sees real work.
- Sub-step failure policy: `skip` (continue), `stop` (fail team), or `retry`. Manifest decides.
- Provider overrides are **versioned** (`AgentVersion` already exists). Every save creates a version; restore is one click.
- Every agent call emits: `step.started`, `tool.called`, `tool.result`, `model.called`, `step.finished`, `step.failed`. Redact secrets in all events.

### 5.2 New tools to add to `tools/`

| Tool | Purpose | Permission | Side effect |
| --- | --- | --- | --- |
| `image.upload` | Store a licensed image locally, return path | `media:write` | yes |
| `repo.read` | Read allowlisted source files | `repo:read` | no |
| `repo.patch` | Produce/apply a unified diff | `repo:write` | yes |
| `dataset.query` | Filter/sort dataset records for page data | `dataset:read` | no |
| `indexnow.submit` | Notify search engines of a new URL | `network:public` | yes |
| `gsc.import` | Import a GSC CSV export | `data:write` | no |

`repo.patch` hard rules:

```
allowlist: app/**/page.tsx, app/layout.tsx, sitemap.ts, robots.ts,
           next.config.*, content/**/*.mdx, WordPress SEO fields via connection
deny:      package.json, lockfiles, .env*, secrets, migrations, node_modules, binaries
max diff:  200 lines / 10 files
dry_run:   true by default
approval:  required before apply
audit:     file paths, diff hash, commit/PR URL, rollback diff
```

Never run arbitrary shell commands. Apply via GitHub/GitLab PR branch, or direct file write through a Next.js connection.

---

## 6. SEO deep focus — the flagship

### 6.1 SEO team composition

```
SEO Site Team:     site_crawl → metadata/code patch → quality gate → publish verify → growth advisor
SEO Content Team:  keyword_expand → topic_rank → section_write → image_insert → meta/jsonld → quality → publish → verify
```

Both are teams of sub-agents; the client sees two primary agents plus their steps.

### 6.2 City/locale keyword engine (agent 3)

Input config (client-editable):

```yaml
seed_templates: ["best college in {city}", "top {course} colleges in {city}", "{course} fees in {city}"]
cities: [mumbai, delhi, pune, bangalore, hyderabad, chennai, kolkata, jaipur]
courses: [btech, mba, bca, mbbs]
modifiers: [best, top, admission, fees, placement, near me, 2026]
language: en
region: IN
max_keywords: 500
min_local_fields_required: 2
```

Output per keyword: `keyword, city, intent, cluster_id, target_url, priority, source, needs_data`.
Output team-level: `keyword_map` + `page_plan`.

Rules:

1. Expand templates × cities × courses × modifiers; dedupe; cap.
2. Pull free autosuggest via existing `suggest.keywords`; use existing `INTENT_RULES`.
3. **One URL per cluster.** Variants of `mumbai+btech+commercial` map to one page, not five.
4. **Doorway-page guard:** each generated page must include ≥2 real local fields from a dataset (`fees`, `placement_rate`, `nirf_rank`, `courses`, `entrance_exams`). If unavailable, emit `needs_data: true` and do **not** create the page.
5. Canonical discipline: city pages self-canonicalise; national hub links down; never canonicalise everything to homepage.
6. Internal links: hub → city → college detail, breadcrumbs with `BreadcrumbList` JSON-LD.
7. Refresh on data change (`change_detector`), not blind timers.
8. Advisor reports coverage, cannibalisation, and pages with no impressions — from records, never invented.

### 6.3 Client customisation of SEO

The client can change, per workspace, without code:

- seed templates, city list, course list, modifiers, language/region
- banned phrases, required local fields, minimum word count
- writer system prompt and tone
- which sub-steps are enabled
- approval policy per effect
- model profile and budgets
- schedule

All changes are versioned and reversible.

### 6.4 Blog → image → publish → verify checklist

Before publish, every item must have:

- [ ] H1; target keyword in H1 + first 100 words; no stuffing
- [ ] word count in range
- [ ] every numeric claim traced to `evidence[]`
- [ ] ≥1 image in a declared slot with alt text and valid licence/credit
- [ ] SEO block: title 30–60, meta 140–158, slug 3–8 words, canonical, OG, JSON-LD
- [ ] no `{{...}}`, `TODO`, `lorem`, or placeholder city
- [ ] Quality Gate passed (or human override with reason)
- [ ] approval granted
- [ ] after publish: live URL 200, live title/meta/canonical/OG/JSON-LD match stored values, image returns 200

Failure produces a flagged item + run event, never a silent half-publish.

---

## 7. Lead system

**Lead Finder:** public business sources only; robots + rate limits; normalise email/phone; dedupe by email → `domain+phone` → `name+city`; every lead stores `source_url` and `captured_at`; no personal/private data.

**Lead Scorer:** deterministic rules first, model writes only the reason and category.

| Rule | Points |
| --- | --- |
| budget stated ≥ threshold | +25 |
| timeline within 30 days | +20 |
| city in service area | +15 |
| course matches active programme | +15 |
| business email domain | +10 |
| high-intent source form | +15 |
| duplicate open lead | −30 |

`hot ≥ 70`, `warm 40–69`, `cold < 40`. Same input must always produce the same score. Route by rules (city → owner), upsert to Leads dataset, push CRM via allowlisted `http.request` with approval, notify team, record delivery.

---

## 8. Target folder architecture (make it obvious for a new developer)

```
aentazo/
  apps/
    api/
      aentazo/                     # Python package (migrate from app/ with shims)
        core/                      # config, db, security, tenancy, audit
        harness/                   # runtime, teams, tools, events, budgets, approvals
          runtime.py
          teams.py
          manifest.py
          budgets.py
          events.py
          tools/                   # tool implementations
        agents/                    # 16 primary agents, grouped
          seo/                     # site_auditor, keyword_locale, topic_finder, writer,
                                   # seo_applier, publisher, advisor, schema, linking
          content/                 # web_scraper, image_agent, repurposer
          leads/                   # lead_finder, lead_scorer
          platform/                # review_assistant, onboarding
        subagents/                 # 24 reusable steps, grouped by collect/plan/create/optimise/deliver
        providers/                 # ollama, openai_compat, mock (tests only)
        api/                       # FastAPI routers (dashboard + public)
        models/                    # SQLAlchemy models
        migrations/                # Alembic versions
      tests/
        agents/
        subagents/
        harness/
        api/
      pyproject.toml
    web/
      app/                         # Next.js App Router
        (app)/
          teams/
          agents/[key]/
          keyword-map/
          leads/
          developers/
      components/
        teams/
        agents/
        approval/
      lib/
      tests/e2e/
  config/
    agents/                        # 16 primary manifests
    subagents/                     # 24 sub-agent manifests
    teams/                         # team compositions (seo.yaml, leads.yaml, ...)
    cities/                        # city list templates
  packages/
    contracts/schemas/             # typed I/O contracts
    sdk-python/
    sdk-typescript/
  prompts/
    agents/                        # versioned, client-overridable prompts
  infra/
  scripts/
    vps/
  docs/
    setup/                         # local-dev.md, vps-kvm4.md, models.md
    platform/
    integrations/
  legacy/ten/                      # archived newsroom module (README explains why)
  archive/<date>/                  # staged deletions before final removal
```

**Migration rule:** do not big-bang rename. Add `app/` → `aentazo/` compatibility re-exports, move one directory per wave, run tests after each. Update `AGENTS.md` with the final code map.

---

## 9. Remove dummy data and unwanted files

### 9.1 Delete from product paths

| Item | Action |
| --- | --- |
| `NEXT_PUBLIC_DEMO_MODE`, `localStorage["lf-demo"]`, `apps/web/lib/demo/**` | Remove from production build. Keep a clearly-labelled `demos/` only if sales still needs it |
| `config/tenants/ten.json`, `prompts/**` TEN files, `templates/ten/`, `docs/product/original-ten-plan.md`, `architecture-ten.html`, `pitch-explainer.md` | Move to `legacy/ten/` with README, or delete if unreferenced |
| `apps/api/app/platform/seed.py` fictional colleges/hackathons | Replace with onboarding discovery; no pre-filled fake records |
| `apps/web/public/demo/*.svg`, `Logo_final.ai` | Delete (keep `brand/anetazo-logo.png`) |
| `evals/cases/*` fictional cases | Keep as test fixtures under `apps/api/tests/`, not product content |
| `MODEL_PROVIDER=mock` in `.env.example` | Default to `ollama`; mock stays test/CI only |

### 9.2 Keep (test infrastructure, not dummy data)

SQLite test DB, mock provider, `httpx MockTransport`, fixtures. Never let a fixture reach a live run — add a guard that rejects `MODEL_PROVIDER=mock` when `APP_ENV=production`.

### 9.3 Safe deletion procedure

For every candidate: `grep` all references → move to `archive/<date>/` → run full suite → delete in a later commit if clean. Prefer moving the TEN module wholesale over scattering deletions.

---

## 10. Client integration — make it genuinely easy

### 10.1 Onboarding (client self-service)

1. Sign up → create workspace → enter website URL.
2. **Client Onboarding Agent** crawls the site, proposes: brand voice, cities, seed templates, sources, dataset fields, connections, schedule.
3. Client reviews proposal, edits, clicks "Activate team".
4. Dashboard generates API key + webhook URL with one click.
5. Client pastes a snippet or installs connection. First run starts immediately.

### 10.2 Integration options (all must work)

**A. Hosted API (any site / backend):**

```ts
import { Aentazo } from "@aentazo/sdk";
const az = new Aentazo({ apiKey: process.env.AENTAZO_KEY!, baseUrl: "https://app.example.com" });
await az.workflows.run("seo_content_team", { city: "mumbai" }, { idempotencyKey: "city-mumbai-2026-12-01" });
const run = await az.runs.get("<run_id>");   // poll or subscribe to webhook
```

```python
from aentazo import Aentazo
az = Aentazo(api_key=os.environ["AENTAZO_KEY"], base_url="https://app.example.com")
run = az.workflows.run("lead_desk", {"event": "enquiry.created", **payload}, idempotency_key=event_id)
```

**B. Inbound webhook (forms, Zapier, cron):**

```
POST /api/public/v1/hooks/pipelines/{pipeline_id}?token=<webhook_token>
X-Aentazo-Signature: <HMAC-SHA256 of raw body>
```

Signed, rate-limited, idempotent by event id.

**C. Outbound publishing:** Next.js signed `content.published` webhook, WordPress plugin/Application Password, webhook, Ghost, Telegram, Slack, Discord, email, CRM REST. Manual channels (X without API) stay honestly labelled `manual`.

**D. Embed widget:** one `<script>` tag, Shadow DOM, reads public dataset via API key.

**E. MCP adapter:** optional, for AI clients.

### 10.3 Developer screen requirements

- Create/revoke scoped API keys (`content:read`, `datasets:read`, `assistant:chat`, `runs:write`, `runs:read`)
- Copyable webhook URL per pipeline
- Copy-paste SDK snippets with the workspace key pre-filled
- Delivery history and webhook logs
- Run status polling / webhook subscription

---

## 11. Local end-to-end setup (Windows + your Ollama)

Must work with these exact commands (PowerShell):

```powershell
# 1. Ollama models
ollama pull qwen2.5:3b-instruct
ollama pull qwen2.5:7b-instruct
ollama pull nomic-embed-text

# 2. API env
cd apps/api
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
Copy-Item .env.example .env
# edit .env: APP_ENV=local, MODEL_PROVIDER=ollama, OLLAMA_BASE_URL=http://localhost:11434,
#            DATABASE_URL=sqlite+aiosqlite:///./aentazo.db
.\.venv\Scripts\python -m app.cli migrate
.\.venv\Scripts\python -m app.cli bootstrap

# 3. Start everything
cd ../..
pnpm install
pnpm dev                      # or ./scripts/dev.sh — API :8000 + worker + web :3000
```

**Verification (must all pass before you call local "done"):**

```powershell
curl http://localhost:8000/api/v1/health
curl http://localhost:3000/login
cd apps/api && .\.venv\Scripts\python -m pytest
docker compose -f docker-compose.yml config --quiet
```

Then in the UI: onboard one real provider site, activate `SEO Growth Team`, run once manually, approve, verify live URL, confirm event log shows real tool/model calls.

**Explicitly forbid:** `NEXT_PUBLIC_DEMO_MODE=true` for this verification, and `MODEL_PROVIDER=mock` outside tests.

---

## 12. VPS end-to-end setup (Hostinger KVM 4)

Confirmed specs: **4 vCPU · 16 GB RAM · 200 GB NVMe · 16 TB bandwidth**.

Tune the existing compose for KVM 4:

| Setting | KVM 8 default | KVM 4 value | Why |
| --- | --- | --- | --- |
| `OLLAMA_MEM_LIMIT` | `20g` | `10g`–`11g` | Leave room for Postgres + web + OS |
| `OLLAMA_MAX_LOADED_MODELS` | 3–4 | `2` (3B + embed warm; 7B on demand) | 16 GB is tight |
| `OLLAMA_KEEP_ALIVE` | `24h` | `30m` | Free 7B memory between jobs |
| `OLLAMA_NUM_PARALLEL` | 2 | `1` | One long article at a time |
| Worker concurrency / plan limit | 2–3 | `1–2` | Avoid model queue contention |
| Writer model | 7B/14B | `qwen2.5:7b-instruct` Q4 | 14B needs more RAM |
| Expected article time | 3–8 min | 6–15 min | ~1.5–2× slower |

Deployment:

```bash
# Ubuntu 24.04 on the VPS
git clone <repo> aentazo && cd aentazo
cp .env.example .env
# set DOMAIN, POSTGRES_PASSWORD, TOKEN_ENCRYPTION_KEY, APP_SECRET_KEY,
# MODEL_PROVIDER=ollama, OLLAMA settings from the table, ADMIN_EMAIL/PASSWORD
sudo bash scripts/vps/install.sh        # or: docker compose up -d --build
./scripts/vps/pull-models.sh
curl -s https://<domain>/api/v1/health
docker compose exec ollama ollama ps
docker compose ps
```

Also required before calling VPS "done":

- Caddy auto-HTTPS working on the domain; only 80/443 exposed.
- Backups configured (`scripts/vps/backup.sh`) with an offsite copy; restore tested.
- Runbook `docs/setup/vps-kvm4.md` with health checks, log locations, rollback, model swap, and upgrade path.
- One real provider onboarded on the VPS, one full SEO run approved and verified.
- `MODEL_PROVIDER=mock` rejected when `APP_ENV=production`.
- GPU/hosted model option documented: remove `local-model` from `COMPOSE_PROFILES`, set `OLLAMA_BASE_URL` (Tailscale).

---

## 13. Scalability and performance

- API stateless; worker horizontally scalable (multiple worker containers share the Postgres queue).
- Two worker lanes: long content jobs never block publishing or chat.
- Per-tenant concurrency limits enforced at queue time (`plans.py`).
- Fetch cache + rate limits per domain; sitemap discovery instead of blind crawling.
- Team budgets prevent runaway loops; a bad manifest cannot exhaust the model.
- Provider overrides are versioned rows, not code deploys.
- Adding a provider = one workspace row, not a new deployment.
- Adding an agent = manifest + runner + contract + test, no UI change.
- GPU upgrade is config-only (`OLLAMA_BASE_URL`).

---

## 14. Execution waves — do them in this order

| Wave | Work | Exit criteria |
| --- | --- | --- |
| **W0** | Rebrand, registry foundation, folder structure + shims, remove demo/fictional data, honest docs | Registry drives UI (no hardcoded count); no fake product records; 112 old tests still green |
| **W1** | Harness upgrade: manifest loader, budgets, team runner, 6 new tools, versioned client overrides | Nested team steps visible in run log; budget denial tested; all tools permission-gated |
| **W2** | SEO core: agents 2, 3, 13, 14 (auditor, keyword/locale, schema, internal links) + Keyword Map screen | 10 cities × 4 templates → expected count, zero duplicate `cluster_id`, `needs_data` guard works |
| **W3** | SEO content: agents 4, 5, 6, 7, 8 (topic, writer, image, applier, quality) | Blog with evidence + images + metadata; code diff dry-run; approval gate; no placeholder text |
| **W4** | Delivery: agents 9, 10, 15 (publisher/verifier, advisor, review assistant) | Live URL verified against stored metadata; advisor cites records; one-tap approval works |
| **W5** | Leads: agents 11, 12 + Lead Desk team | Deterministic score reproducible; dedupe zero; CRM delivery recorded; compliance rules hold |
| **W6** | Client self-service: agent 16 onboarding, API keys/webhooks/SDK snippets, developer screen | Provider can onboard + integrate without your help |
| **W7** | Local + VPS end-to-end, backups, runbook, archive unwanted files | All verification commands in §11 and §12 pass on both machines |

Work on **three files at most per commit**, run the full test suite after every wave, and never leave the repo in a state where the old suite fails.

---

## 15. Tests to add (one per agent, plus harness)

| Agent | Test |
| --- | --- |
| 1 Web Scraper | 20 real pages with robots.txt → 20 sourced items; rate limit observed |
| 2 Site Crawler | Real site audit; every finding has URL + evidence; broken links found |
| 3 Keyword/Locale | 10 cities × 4 templates → expected count; no duplicate cluster; `needs_data` correct |
| 4 Topic Finder | 10 topics, each with ≥1 live source URL; none duplicates published slug |
| 5 Blog Writer | Word range; keyword in H1/first 100 words; numbers trace to evidence; no placeholders |
| 6 Image Agent | Every slot filled or `no_image` with reason; licence recorded; alt non-empty |
| 7 SEO Applier | Metadata passes `seo_rules.py`; diff applies on dry run; no apply without approval |
| 8 Quality Gate | Same input → same verdict; invented number flagged; duplicate flagged |
| 9 Publisher | Approved item → live 200; live meta equals stored meta; image 200 |
| 10 Advisor | Every recommendation cites a record; no invented metric |
| 11 Lead Finder | 50 public pages → N leads; zero duplicates; every lead has source_url |
| 12 Lead Scorer | Same lead → same score; hot lead routed + notified; CRM delivery recorded |
| 13 Schema | JSON-LD validates against schema.org types; no invalid fields |
| 14 Internal Links | No orphan pages; one hub per cluster; anchors descriptive |
| 15 Review Assistant | Diff + evidence shown; approve resumes run; reject stores reason |
| 16 Onboarding | Real site → proposal with cities/sources/config; no fictional values |
| Harness | Kill worker mid-run → resume; approval keeps items; tool denial logged; budget enforced; team aggregation correct |

Add optional integration tests (marked `integration`) for real Ollama and real OpenAI-compatible providers, excluded from the default offline suite.

---

## 16. Definition of done

- [ ] 16 primary + 24 sub-agents exist as manifests + runners + contracts + tests.
- [ ] No hardcoded agent count in UI/API/docs.
- [ ] Every agent has a harness manifest with tools, budgets, retries, approval, and events.
- [ ] SEO team runs end-to-end on a real provider site: crawl → keywords → write → images → metadata/code diff → approve → publish → verify → advise.
- [ ] Client can customise any agent via dashboard and see version history.
- [ ] Client can onboard, get a key, wire a webhook, and run without your intervention.
- [ ] One install serves multiple provider workspaces with strict isolation.
- [ ] No demo mode, no fictional seed data, no mock provider in production.
- [ ] Unwanted files moved to `legacy/ten/` or `archive/`, with a documented reason.
- [ ] Local setup commands in §11 all pass; VPS setup commands in §12 all pass.
- [ ] Full test suite green, including the original 112 tests.
- [ ] Docs match the code: README, `docs/setup/`, `docs/platform/`, `AGENTS.md`.
- [ ] No ranking guarantees or fabricated metrics anywhere in product or docs.

---

## 17. Reporting format after each wave

End every wave with exactly this structure:

```
WAVE: <W#>
STATUS: done | blocked
FILES CHANGED: <list>
AGENTS ADDED: <keys>
TESTS: <passed>/<total> (new tests: <count>)
VERIFIED: <which acceptance criteria passed>
BLOCKERS: <none or list>
NEXT WAVE: <W#>
```

If blocked, stop and ask before continuing. Do not guess on product decisions — ask.

---

# ============================ END OF PROMPT — STOP COPYING HERE ============================

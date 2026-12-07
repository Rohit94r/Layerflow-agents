> **Historical document.** Audit of the earlier LayerFlow repository and the target design for Aentazo (December
> 2026). Paths and names below refer to the code as it was then (for example `apps/api/app/...`, LayerFlow, demo mode,
> the catalogue). The current code map is [AGENTS.md](../../AGENTS.md); where this file differs from the code and the
> rest of `docs/`, those are correct.

# Aentazo — Agent System Definition

> **File purpose:** single source of truth for (a) what this repository actually contains today, (b) what must be rebuilt for the Aentazo product you described, (c) the exact 10–12 agents, the harness they run in, the tech stack, the user flow, and the local → Hostinger deployment path.
>
> **Status:** design / audit document. No code was changed by writing this file. Every claim below is checked against the files in this repo (paths given inline).
>
> **Naming note:** you wrote "Aentazo" and once "antazo". This document assumes the product name is **Aentazo**. The repo is still branded **LayerFlow** (your `anetazo-logo.png` is already in place); the remaining rename is tracked in §9.

---

## 0. The blunt verdict (read this first)

**Your current repo is not a frontend mock.** It is a working, self-hosted agent platform with a real Python backend, a real Postgres-backed job queue, a real tool-permission layer, real crawlers, and 100+ offline tests. The dashboard also has a *demo mode* that fakes activity — that is the part that looks "frontend only" when you click around without a backend.

**But it is not what you asked for either.** It was built as a broad "one platform, 48 catalogue agents, every niche" product. You now want a **sellable, easy-to-integrate product**: a *small set of excellent primary agents* backed by a **registry of composable sub-agents**, with SEO treated as a team of cooperating steps, a **city/locale keyword engine** that generates page variants (Mumbai / Delhi / …), agents that can **change meta tags in real code**, and a **real lead generator + rater** rather than a single prompt. The earlier "10–12" was an example, **not a hard cap** — the architecture must let us add agents without UI/backend rework.

| Question you asked | Honest answer |
| --- | --- |
| Are SEO agents real? | **Partly.** `seo_optimizer` produces real meta/title/slug/JSON-LD by deterministic rules, and `site_auditor` really crawls and checks pages. But it is **read-only reporting** — it does not edit your code, does not build city pages, and does not run a blog→image→publish loop with verification. |
| Is the scraper real? | **Yes.** `web_scraper.py` (~19 KB) is the most substantial engine: polite fetcher, robots.txt, rate limits, sitemap/RSS, HTML + AI field extraction. It is generic, not tuned per vertical. |
| Is lead rating real? | **No, not as an engine.** "Lead Qualifier" is a `custom_llm` catalogue preset — one LLM prompt in `config/catalog/agents.json`. There is no lead *finding*, enrichment, cross-source dedupe, or rule-based scoring engine. |
| Are the 48 agents 48 real engines? | **No.** There are **24 real engines** in `apps/api/app/platform/kinds/__init__.py`, plus **48 catalogue presets** in `config/catalog/agents.json` (most presets are configurations of an engine). Several "agents" are just prompts. |
| Can one agent spawn other agents? | **No.** `runtime.py` executes a **flat sequential list** of steps. There is no nested/sub-agent or team orchestration. |
| Is anything fake? | Yes — **demo mode** (`apps/web/lib/demo/mode.ts`, `NEXT_PUBLIC_DEMO_MODE=true`) animates pipeline steps in memory. Real mode is not fake, but you must run API + worker + Ollama to see it. |
| Plans/billing? | Limits are enforced in code (`apps/api/app/platform/plans.py`), but **checkout is not built**. |

**Decision in this document:** keep the proven harness (queue, tools, events, tenancy, approvals), *replace the product surface* with a **primary-agent + sub-agent registry**, and add the three missing capabilities: **locale keyword engine**, **SEO team orchestration with code patching**, and **real lead finder/scorer**. Every shipped agent must be real, tested, configurable by the client, and work across unlimited provider websites from one install.

---

## 1. What exists in the repo today (audited)

### 1.1 Structure and stack

| Area | Reality |
| --- | --- |
| Dashboard | Next.js 16 (`apps/web`), ~20 screens, demo mode, embeddable widget, SSE live run view |
| API | FastAPI + SQLAlchemy (`apps/api/app/api`, `apps/api/app/platform/routers`) |
| State + queue | Postgres 16, `FOR UPDATE SKIP LOCKED` job queue (`apps/api/app/queue/`), Alembic migrations |
| Worker | Python async worker, two lanes (long jobs vs. publishing), approval resume |
| Tools | `apps/api/app/platform/tools/__init__.py` — 20 typed tools with permissions, timeouts, retries, redacted audit events |
| Models | Ollama gateway (`apps/api/app/providers/`): `qwen2.5:3b-instruct` (fast), `qwen2.5:7b-instruct` (writer), `nomic-embed-text`, optional `moondream` vision; `MODEL_PROVIDER=mock` for offline tests. **No LangChain, no OpenAI SDK** — custom `httpx` wrappers with a circuit breaker (3 failures / 60 s cooldown) in `providers/registry.py` |
| Security | Fernet-encrypted connection secrets, scoped API keys (`lf_pk_…`), HMAC-signed webhooks, 6 roles, workspace isolation |
| SDKs / integrations | Real Python + TypeScript SDKs (`packages/`), optional MCP adapter, HMAC webhook receivers (Express + FastAPI), Next.js and WordPress example kits (`integrations/`) |
| Delivery | Docker Compose + Caddy auto-HTTPS (`docker-compose.yml`, `Caddyfile`), install scripts in `scripts/vps/` |
| Tests | 11 test modules / **112 test functions** under `apps/api/tests/` (14 files incl. fixtures/conftest), fully offline: SQLite + mock model + mocked internet |
| Docs | `README.md`, `explain.md`, `docs/` (product, setup, integrations, API, ops, decisions) |

The existing platform already gives us ~70% of the *harness* you asked for. Rebuilding the harness from scratch would be a mistake.

### 1.2 The harness that actually works (keep this)

`apps/api/app/platform/runtime.py` is the core. Concrete, working behaviours:

- A run is a persisted `PipelineRun` with a snapshot of steps; a worker restarts safely (`execute_run`, line 410).
- Each step calls one engine: `kind_runner(kind)(rctx, config, items)` (line 521).
- `RunContext` gives the engine: `log()`, `generate()` (schema-validated model call with repair loop and token accounting), `for_each()`, `check_cancel()`, `event()`, `audit_side_effect()` (lines 94–223).
- Approval pauses the run at `awaiting_approval`, stores items, and resumes at the same step after a human approves (lines 449–459, 329–335).
- Conditions, `on_error: stop|continue|retry`, retries, per-step timeouts, `max_items` (lines 480–498).
- Every tool call goes through `invoke()` (`tools/__init__.py` line 168): permission check → event → timeout → retry → audit of side effects. Engines never touch the network directly.
- Live events feed the dashboard (`platform/events.py`, SSE).

**This is a proper harness.** It needs extension (§5), not replacement.

### 1.3 What is genuinely working vs. shallow — engine by engine

| Engine (`apps/api/app/platform/kinds/`) | Status | Verdict for Aentazo |
| --- | --- | --- |
| `web_scraper.py` (19 KB) | Real: robots-aware fetch, RSS/sitemap, HTML + AI extraction, pagination | **Keep** → Agent 1 (Web Scraper) |
| `site_auditor.py` (9 KB) | Real crawl + on-page checks (title, meta, H1, canonical, OG, JSON-LD, thin content, broken links) | **Merge** → Agent 2 (Site Crawler & Auditor) |
| `page_watcher.py`, `change_detector.py`, `link_collector.py` | Real | **Merge** → Agent 2 |
| `keyword_researcher.py` (6 KB) | Real: Google/Bing autosuggest a–z + question prefixes, competitor TF-IDF, intent rules | **Upgrade** → Agent 3 (Keyword & Locale Engine) — *no city matrix today* |
| `researcher.py`, `news_monitor.py` | Real: search/RSS/fetch + evidence pack | **Merge** → Agent 4 (Topic / Blog Finder) |
| `persona_rewriter.py`, `multi_format.py` | Real model calls, schema output, brand voice, 9 formats | **Merge** → Agent 5 (Blog Writer); formats become an optional step, not a core agent |
| `image_finder.py` (6 KB) | Real: og:image / JSON-LD / Openverse / Wikimedia, licence + credit, perceptual hash | **Extend** → Agent 6 (Image Finder & Inserter) — *no insert/upload today* |
| `seo_optimizer.py` (4 KB) | Real deterministic title/meta/slug/keywords/JSON-LD using `app/services/seo_rules.py` | **Keep + extend** → Agent 7 (SEO Applier) |
| `quality_gate.py`, `fact_checker.py` | Real: banned phrases, length, invented-number checks, claim labels | **Merge** → Agent 8 (Quality & Fact Gate) |
| `auto_publisher.py`, `publishing.py` | Real: Next.js / WordPress / Ghost / webhook / social delivery + delivery history | **Extend** → Agent 9 (Publisher & Verifier) — *no live verification today* |
| `report_builder.py` | Real | **Extend** → Agent 10 (SEO Growth Advisor) |
| `data_transform.py`, `dataset_builder.py`, `comparison_assistant.py`, `comparer.py` | Real | Platform services / optional widget — **not** in the core 12 |
| `http_action.py`, `notifier.py` | Real, allowlisted REST + Telegram/Slack/Discord/email | Platform services used by lead routing |
| `document_reader.py`, `custom_llm.py` | Real | Optional / escape hatch. `custom_llm` is why the catalogue grew to 48 — **freeze it** |
| **No engine** | `lead_finder`, `lead_scorer`, `code_seo_patch`, `team_runner`, `indexnow_submit` | **Build new** (§3, §4, §5) |

### 1.4 The specific gaps that matter to you

1. **No locale/city engine.** `keyword_researcher` expands seeds with a–z and question prefixes; there is no `{city}` template, no city list, no keyword→URL map, no canonical/doorway-page protection.
2. **No code-level SEO changes.** `site_auditor` finds missing meta tags and writes a markdown report. Nothing opens a repo and patches `app/**/page.tsx` metadata or WordPress SEO fields. You said the agent must be able to "change meta tags in code" — that agent does not exist.
3. **No sub-agents.** A "SEO agent" cannot call Image Finder → Blog Writer → Publisher as children with a shared budget and aggregated result. Pipelines are flat.
4. **No image insertion.** `image_finder` returns a URL and credit; the writer/publisher does not insert it into the body, set alt text, or verify it renders.
5. **No lead generator.** "Lead Qualifier" is a prompt (`config/catalog/agents.json`, key `lead_qualifier`, kind `custom_llm`). No source scanning, no enrichment, no dedupe, no rule scoring.
6. **48 presets ≠ 12 agents.** Too many choices, overlapping names, shallow long tail. This is the "100 agents" problem you want to avoid.
7. **Frontend demo mode can mislead.** `NEXT_PUBLIC_DEMO_MODE=true` shows animated steps with in-memory data (`apps/web/lib/demo/`). Always test real flows with API + worker + Ollama running.
8. **Sequential only.** No parallel branches; no headless-browser lane for JS-only sites (documented honestly in `explain.md` §11).

### 1.5 The legacy newsroom module — 15 more real agents you can reuse

Separate from the 24 platform engines, `apps/api/app/agents/` contains **15 substantial legacy newsroom agents** for the original TEN editorial workflow. They are not stubs:

| Module | What it really does | Reuse for Aentazo |
| --- | --- | --- |
| `base.py` | `AgentContext`, schema flattening, structured-output repair loop, run recording | Already reused by the platform harness |
| `orchestrator.py` | Legal stage transitions + auto-advance | **Stage machine, not sub-agent orchestration** — do not mistake it for a team runner |
| `state.py` | `can_transition`, `next_stage` deterministic rules | Reference for team step transitions |
| `discovery.py` | RSS/GDELT/EDGAR/IR/HN/Reddit sourcing, dedupe, entities, image backfill | Agent 4 (Topic Finder) |
| `research.py` | Cited evidence packs, number verification | Agent 4 / Agent 8 |
| `writer.py`, `editor.py` | Grounded long-form drafting and rewriting with style profile | Agent 5 (Blog Writer) |
| `seo.py` | Rules + brand constraints for title/meta/keywords | Agent 7 |
| `critic.py` | Deterministic QA gates + adversarial rubric | Agent 8 (Quality & Fact Gate) |
| `crawl.py` | robots-aware sitemap crawl, competitor scanning, term extraction | Agent 2 |
| `publisher.py`, `distribution.py` | Render/preview/publish adapters, idempotency, rollback, social copy | Agent 9 |
| `scheduler.py`, `evals.py`, `maintenance.py` | Cadence, golden-set evaluation, retention | Platform services / acceptance tests |

**Decision:** keep this module intact (it is a working product for media clients), but treat it as a **source of reusable logic**, not as part of the 12-agent Aentazo surface. The existing ADRs already agree with the target design: `ADR-003-deterministic-orchestration.md` (rules first) and `ADR-004-human-approval-gate.md` (approval before external effects).

Two corrections to avoid confusion:

- `apps/web/tests/e2e/demo.spec.ts` is **not** browser-demo-only — it drives the **real backend** with `MODEL_PROVIDER=mock`. The thing that is fake is `NEXT_PUBLIC_DEMO_MODE=true` / `localStorage["lf-demo"]`.
- `config/catalog/agents.json` is the source of truth; `scripts/sync_catalog.py` copies it to `apps/web/lib/demo/catalog-agents.json` and regenerates `docs/product/agents.md`. **Any catalogue trim must run this sync**, and a test (`test_platform_engines.py`) asserts all three stay consistent.

---

## 2. Target product: Aentazo

### 2.1 Positioning

> **Aentazo** = one self-hosted install, many *providers*. Each provider (e.g. your CollegeDuniya-style site) gets an isolated workspace with a small team of agents that actually does the work: crawl, research, write, optimise (including code), publish, verify, advise — and find/score leads.

Key rules:

- **One product, multiple providers** — workspace = provider = tenant. No per-client deployment.
- **Small primary surface, deep sub-agent registry** — clients see a handful of primary agents; each primary agent is a composed team of sub-agents. Every definition (primary or sub) has a real engine, a measurable output, and a test. No 100-agent catalogue clutter; adding an agent is one manifest file + one runner + one test.
- **Client-customisable** — a provider can edit prompts, city lists, scoring rules, approval policy, tool permissions, model profile, and which sub-steps are enabled — without touching code.
- **Deterministic first, model second** — rules do the countable work (SEO checks, city expansion, scoring, dedupe); Ollama is used only where judgment is needed (writing, intent, summaries, reasons).
- **Human gate by default for external effects** — publishing, code patches, CRM pushes require approval until trust is earned.
- **Nothing fabricated in the UI** — dashboard shows the real execution event log.

### 2.2 Launch roster — 16 primary agents + 24 reusable sub-agents (registry, not a cap)

The 12 agents below are the **first release set**. They are organised into 4 teams and each is a composition of sub-agents. The registry is designed to grow: adding agent #17 later requires no UI or harness change. Total target for the rebuild: **16 primary agents + 24 sub-agents = 40 definitions**, delivered in waves (§11). This is a working number, not a limit.

| # | Agent | Category | Model | Mode |
| --- | --- | --- | --- | --- |
| 1 | **Web Scraper** | Collect | `fast` (extraction only) | Deterministic + AI extraction |
| 2 | **Site Crawler & Auditor** | Collect / Audit | none | Deterministic |
| 3 | **Keyword & Locale Engine** | Plan | `fast` (intent only) | Deterministic + rules |
| 4 | **Topic / Blog Finder** | Plan | `fast` | Search + model ranking |
| 5 | **Blog Writer** | Create | `writer` | Model + grounding rules |
| 6 | **Image Finder & Inserter** | Create | `fast` (alt text) | Deterministic + licence rules |
| 7 | **SEO Applier (on-page + code)** | Optimise | none for metadata; `fast` for patch rationale | Deterministic + approved patch |
| 8 | **Quality & Fact Gate** | Optimise | `fast` (claim labels) | Rules + model |
| 9 | **Publisher & Verifier** | Deliver | none | Deterministic + HTTP verify |
| 10 | **SEO Growth Advisor** | Advise | `writer` | Rules + model summary |
| 11 | **Lead Finder & Enricher** | Leads | `fast` (tagging) | Deterministic + rules |
| 12 | **Lead Scorer & Router** | Leads | `fast` (reason) | Rules + model reason |

**Explicitly not agents** (they are platform services): scheduler, queue, tool registry, event log, approval service, dataset store, connection/credential store, comparison widget, notifier. Keeping them as services keeps the primary surface small.

**The 4 new primary agents added in later waves (to reach 16):** 13. **Schema & Structured Data Agent** (JSON-LD generation/validation across all pages), 14. **Internal Linking Agent** (link graph + anchor planning), 15. **Review & Approval Assistant** (human-in-the-loop queue summary with diff and evidence), 16. **Client Onboarding Agent** (reads a provider's site, proposes config, cities, sources, connections). These are included in the registry from day one so the UI never hardcodes a count.

### 2.4 Client customisation and sub-agent composition

Every primary agent exposes a **manifest** the provider can edit in the dashboard:

```yaml
agent: seo_growth
team: seo
enabled_subagents: [site_crawl, keyword_expand, topic_find, write_post, insert_images, apply_metadata, quality_gate, publish_verify]
model_profile: {fast: qwen2.5:3b-instruct, writer: qwen2.5:7b-instruct}
prompts: {writer: "<client-editable system prompt>", advisor: "..."}
rules:
  cities: [mumbai, delhi, pune]          # provider-specific
  seed_templates: ["best college in {city}"]
  banned_phrases: ["guaranteed rank", "#1 in India"]
  scoring: {budget: 25, timeline: 20}
budgets: {max_model_calls: 30, max_tokens: 60000, max_tool_calls: 200, timeout_s: 1800}
approval: {publish: true, code_patch: true, crm_push: true, audit: false}
tools_allowlist: [web.fetch, seo.analyze, content.save, repo.patch]
schedule: "0 3 * * *"
```

Rules:
- **Sub-steps are toggles**, not code changes. Disabling `insert_images` skips that step; the run continues.
- **Provider overrides are versioned** — every save creates a new version; restore is one click (reuse existing `AgentVersion` machinery).
- **One install serves unlimited providers** — manifests are tenant-scoped; no provider can see another's config, data, or keys.
- **Secrets never appear in manifests** — they stay in encrypted connection records.

### 2.3 Agent contracts

Each contract below is the spec an implementation must satisfy. "Done" is testable.

#### 1. Web Scraper
- **In:** `sources[]` (URLs / RSS / sitemaps), `mode` (`auto|ai`), `extract_fields[]`, `follow_pagination`, `max_pages`, `per_domain_delay`.
- **Out:** `FlowItem`s with `title`, `text`, `url`, `published_at`, `image_url`, `data.<field>`.
- **Tools:** `web.fetch`, `rss.read`, `sitemap.read`, `html.extract`, `ai.extract`, `links.collect`.
- **Real logic:** robots.txt respected, per-domain rate limit, size cap, dedupe by URL hash, nulls when a field is absent (never invented).
- **Done:** N pages attempted → M items emitted; every item has a source URL; failures logged, not silently dropped.
- **Existing base:** `web_scraper.py`.

#### 2. Site Crawler & Auditor
- **In:** `site_url`, `max_pages`, `checks` (`all|links|metadata`), `use_sitemap`.
- **Out:** one item per finding with severity, URL, evidence, fix; markdown report in `ctx.outputs["report"]`.
- **Tools:** `web.fetch`, `sitemap.read`, `seo.analyze`, `links.collect`.
- **Checks:** status, title (30–60), unique titles, meta (140–158), one H1, canonical, OG, JSON-LD, word count, broken internal/external links. **Add:** indexability (`robots`/`noindex`), hreflang, image alt coverage, internal-link depth, duplicate-content fingerprint.
- **Done:** every checked URL has a result; findings have file/URL evidence; report written to Content.
- **Existing base:** `site_auditor.py` + `page_watcher.py` + `change_detector.py`.

#### 3. Keyword & Locale Engine ← *new capability*
- **In:** `seed_templates[]` (e.g. `"best college in {city}"`), `cities[]` (or dataset/CSV), `modifiers[]` (`best, top, admission, fees, placement, near me, 2026`), `language`, `region`, `intent_rules`, `max_keywords`.
- **Out:** one item per keyword **and** a `keyword_map` in `ctx.outputs` with: `keyword`, `city`, `intent`, `target_url`, `cluster_id`, `priority`, `source`.
- **Real logic:**
  1. Expand templates × cities × modifiers (deduped, capped).
  2. Pull free autosuggest per variant (`suggest.keywords`, already a tool).
  3. Group by intent using existing `INTENT_RULES` (`keyword_researcher.py` lines 20–26).
  4. Assign each keyword to a target URL; mark collisions so we never create two pages for the same intent+city.
  5. Emit a **`page_plan`**: which pages to create/refresh, with unique angle, local entity, FAQ set, and internal-link targets.
- **Guardrails:** cap doorway-page risk — require each city page to have unique local data (from Web Scraper / dataset) and a distinct intro, not just a swapped city name. If no local data, emit a `needs_data` flag instead of a page.
- **Done:** `cities × templates` coverage reported; no two generated pages share intent+city; every keyword has an owner page or is marked `no_page`.
- **Existing base:** `keyword_researcher.py` (autosuggest + TF-IDF + intent).

#### 4. Topic / Blog Finder
- **In:** `niche_keywords[]`, `sources[]` (RSS, news, competitor sitemaps), `max_items`, `max_age_hours`, `exclude_published` (from Content/dataset).
- **Out:** ranked topic items with `angle`, `evidence_urls[]`, `why_now`, `target_keyword` (from Agent 3).
- **Real logic:** fetch → dedupe against already-published content → score by freshness × keyword fit × evidence count → keep top N.
- **Done:** each topic cites at least one live URL; no topic duplicates a published slug.
- **Existing base:** `news_monitor.py`, `researcher.py`.

#### 5. Blog Writer
- **In:** `topic`, `target_keyword`, `city` (optional), `persona`, `tone`, `target_words`, `evidence[]`, `internal_links[]`, `faq[]`.
- **Out:** markdown body, `summary`, `h1`, `outline`, `cited_sources[]`, `image_slots[]` (positions where Agent 6 should insert images).
- **Tools:** `model.generate` (`writer` profile), `content.save`.
- **Real logic:** schema-validated structured output; every number/claim must trace to `evidence[]`; banned phrases from config; keyword used in H1, first 100 words, one H2, naturally (no stuffing); city-specific paragraph only when local data exists.
- **Done:** word count in range, all claims grounded, `image_slots` present, no placeholder text (`TODO`, `{{`, `lorem`).
- **Existing base:** `persona_rewriter.py`, `multi_format.py`.

#### 6. Image Finder & Inserter
- **In:** `query`, `image_slots[]`, `site_url` (for own media), `min_width`, `allowed_licences[]`, `credit_required`.
- **Out:** `image_url`, `local_path` (when uploaded), `alt`, `credit`, `licence`, `width`, `height`, and **the body with images inserted at the declared slots**.
- **Tools:** `image.discover`, `image.search`, `image.hash`, `web.fetch`, **new** `image.upload`.
- **Real logic:** prefer own media → og:image from evidence page → open-licence search; reject images below min width or with unclear licence; dHash dedupe; alt text derived from the slot context, not from the filename; credit appended where required.
- **Done:** every slot filled or explicitly marked `no_image` with a reason; publisher will reject an article with an unfilled required slot.
- **Existing base:** `image_finder.py`.

#### 7. SEO Applier (on-page + code)
- **In:** `item` (from Writer + Image agent), `site_url`, `brand_name`, `primary_keywords[]`, `schema_type`, `canonical_rule`, `target_repo` (optional), `patch_paths[]`.
- **Out:** item with `seo` block: `title_tag`, `meta_description`, `slug`, `canonical_url`, `keywords`, `json_ld`, `og`, `issues[]`; **and** a `code_patch` preview (unified diff) when `target_repo` is set.
- **Tools:** `content.save`, **new** `repo.read`, **new** `repo.patch`.
- **Code path (the part missing today):**
  1. Read allowlisted files only (e.g. `apps/web/app/**/page.tsx` metadata exports, `app/layout.tsx`, `sitemap.ts`, `robots.ts`, WordPress SEO fields via connection).
  2. Generate a **unified diff** that sets title/meta/canonical/OG/JSON-LD/sitemap entries.
  3. Store the diff on the run; **pause for approval** (`requires_approval`).
  4. On approval, apply through a Git adapter (GitHub/GitLab PR branch) or a direct file write for a Next.js connection — never arbitrary shell commands.
  5. Emit `code_patch.applied` event with file paths and commit/PR URL.
- **Guardrails:** path allowlist, max diff size, no binary files, no dependency files, dry-run default, rollback instructions stored with the patch.
- **Done:** metadata validates against `app/services/seo_rules.py`; diff applies cleanly on a dry run; nothing is applied without approval.
- **Existing base:** `seo_optimizer.py` (deterministic metadata) — code patching is new.

#### 8. Quality & Fact Gate
- **In:** item, `min_words`, `banned_phrases[]`, `require_citations`, `duplicate_window_days`, `city_consistency`.
- **Out:** pass/fail with `issues[]`; flags on item; claim labels `verified / unsupported / contradicted`.
- **Real logic:** deterministic checks first (length, banned phrases, unresolved placeholders, duplicate slug/body hash, city name consistency with target keyword), then one `fast` model call for claim labels grounded in `evidence[]`.
- **Done:** no pass item has an unresolved issue; failures are flagged with a specific reason, not silently dropped.
- **Existing base:** `quality_gate.py`, `fact_checker.py`.

#### 9. Publisher & Verifier
- **In:** approved items, `connections[]`, `verify` flag.
- **Out:** delivery records (connection, status, URL, error, retry), **verification result** (HTTP 200, title/meta/slug/canonical/OG/JSON-LD present live, image loads, canonical self-references).
- **Tools:** `publish.connection`, `web.fetch`, `seo.analyze`, **new** `indexnow.submit` (optional).
- **Real logic:** reject publish if required image slot empty, SEO block missing, or Quality Gate failed; publish; then fetch the live URL and re-run on-page checks; optionally submit URL to IndexNow/sitemap ping.
- **Done:** every delivery has a URL and a verified/unverified state; unverified publishes raise a warning event and notify.
- **Existing base:** `auto_publisher.py`, `publishing.py`.

#### 10. SEO Growth Advisor
- **In:** audit findings (Agent 2), published content inventory, keyword map (Agent 3), verification results (Agent 9), optional GSC data (manual CSV import initially).
- **Out:** prioritised recommendation items (`impact`, `effort`, `evidence`, `action`, `owner_agent`) and a markdown report in Content; optional notification.
- **Real logic:** deterministic priority scoring, then `writer` model only to phrase the explanation — numbers come from records, never generated.
- **Done:** every recommendation cites a finding/record; no invented metrics.
- **Existing base:** `report_builder.py`.

#### 11. Lead Finder & Enricher
- **In:** `sources[]` (public business directories, event/contact pages of target businesses, inbound form webhooks), `icp` (ideal customer profile), `cities[]`, `max_leads`, `dedupe_keys[]`.
- **Out:** lead items: `name`, `organisation`, `email`, `phone`, `city`, `website`, `source_url`, `interest`, `tags[]`, `captured_at`.
- **Tools:** `web.fetch`, `html.extract`, `ai.extract`, `dataset.upsert`, `dataset.read`.
- **Real logic:** public business pages only (robots.txt + rate limits); normalise phone/email; dedupe by email then `domain+phone` then `name+city`; enrich with publicly listed fields; **never scrape personal/private data, logins, or paywalls**.
- **Done:** each lead has a source URL; zero duplicates in the Leads dataset; no item without a public source.
- **New engine** (`apps/api/app/platform/kinds/lead_finder.py`).

#### 12. Lead Scorer & Router
- **In:** lead items, `scoring_rules[]` (field, op, points), `thresholds` (`hot/warm/cold`), `assignment_rules[]`, `connection` (CRM/webhook), `notify_connection`.
- **Out:** `score` (0–100), `priority`, `reason`, `category`, `assigned_to`, routing result, delivery record.
- **Real logic:** deterministic rule score first (budget/need/timeline/city/product-fit), model adds a one-line reason and category from the same fields; assignment by rules (city → counsellor); upsert into Leads dataset; push to CRM through `http.request` (allowlisted host) with approval; notify team.
- **Guardrails:** score is reproducible from rules; the model cannot change the number; reason must cite the fields used.
- **Done:** same input → same score; hot leads routed and notified; every push has a delivery record.
- **New engine** (`apps/api/app/platform/kinds/lead_scorer.py`); replaces the `custom_llm` "Lead Qualifier" preset.

---

## 3. SEO as a real system (the part you care about most)

### 3.1 The SEO team, not a single SEO agent

```
                       ┌──────────────────────────────────────────────┐
  Provider site ──────►│ 2. Site Crawler & Auditor (deterministic)     │──► findings + report
  + sitemap            └──────────────────────────────────────────────┘
                                        │
  City list + seeds ──►┌──────────────────────────────────────────────┐
                       │ 3. Keyword & Locale Engine ({city} matrix)    │──► keyword_map + page_plan
                       └──────────────────────────────────────────────┘
                                        │
                       ┌──────────────────────────────────────────────┐
  Competitors/RSS ────►│ 4. Topic / Blog Finder                        │──► ranked topics + evidence
                       └──────────────────────────────────────────────┘
                                        │
              ┌─────────────────────────┴─────────────────────────┐
              ▼                                                   ▼
  ┌────────────────────────┐                       ┌────────────────────────┐
  │ 5. Blog Writer         │─── image_slots ──────►│ 6. Image Finder &      │
  │ (grounded, brand voice)│◄── inserted images ───│    Inserter            │
  └────────────────────────┘                       └────────────────────────┘
                                        │
                       ┌──────────────────────────────────────────────┐
                       │ 7. SEO Applier (metadata + code patch diff)   │──► seo block + diff
                       └──────────────────────────────────────────────┘
                                        │
                       ┌──────────────────────────────────────────────┐
                       │ 8. Quality & Fact Gate                        │──► pass / flagged
                       └──────────────────────────────────────────────┘
                                        │  (APPROVAL GATE)
                       ┌──────────────────────────────────────────────┐
                       │ 9. Publisher & Verifier                       │──► live URL + verified
                       └──────────────────────────────────────────────┘
                                        │
                       ┌──────────────────────────────────────────────┐
                       │ 10. SEO Growth Advisor                        │──► next actions
                       └──────────────────────────────────────────────┘
```

The harness runs this as **two nested teams** so you still see only 12 agents in the UI:

- `SEO Content Team` = agents 4 → 5 → 6 → 7 → 8 → 9 (triggered per keyword cluster).
- `SEO Site Team` = agents 2 → 7 → 9 → 10 (triggered weekly).

Agent 3 feeds both. Implementation of nesting is §5.2.

### 3.2 City/locale keyword engine — worked example (CollegeDuniya-style site)

**Config (provider-level, stored in workspace settings):**

```yaml
seed_templates:
  - "best college in {city}"
  - "top {course} colleges in {city}"
  - "{course} admission in {city}"
  - "fees of {course} colleges in {city}"
cities: [mumbai, delhi, pune, bangalore, hyderabad, chennai, kolkata, jaipur, ahmedabad, lucknow]
courses: [btech, mba, bca, mbbs]
modifiers: [best, top, admission, fees, placement, near me, 2026]
language: en
region: IN
max_keywords: 500
min_local_fields_required: 2     # doorway-page guard
```

**Expansion:** 10 cities × 4 course variants × 7 modifiers ≈ 280 base keywords, plus autosuggest variants from `suggest.keywords`. Each becomes:

```json
{
  "keyword": "best btech college in mumbai",
  "city": "mumbai",
  "intent": "commercial",
  "cluster_id": "btech|mumbai|commercial",
  "target_url": "/colleges/mumbai/btech/best",
  "priority": 92,
  "source": "seed|suggest|competitor",
  "needs_data": false
}
```

**Page plan rules (this is what makes it "real SEO", not keyword stuffing):**

1. **One URL per cluster.** `mumbai+btech+commercial` owns exactly one page; "top btech colleges mumbai" and "best btech college in mumbai" are variants of the same page, not separate URLs.
2. **Unique value per city page.** The page must include ≥2 local fields from the dataset (fees, placement %, NIRF rank, entrance exams, local campus list). If `needs_data` is true, the team runs Web Scraper first or skips the page.
3. **Canonical discipline.** City pages self-canonicalise; the national `/colleges/btech` page is a hub that links down. No canonicalising everything to the homepage.
4. **Internal links.** Hub → city pages; city page → related course pages and 2–3 specific college detail pages; breadcrumbs with `BreadcrumbList` JSON-LD.
5. **Schema.** `CollectionPage` + `ItemList` for listing pages, `FAQPage` when FAQs are generated from real questions, `BreadcrumbList` everywhere.
6. **Refresh rule.** Re-run when local data changes (`change_detector` diff), not on a blind timer for every page.
7. **Measurement.** Growth Advisor reads published inventory + optional GSC CSV to report coverage, cannibalisation, and pages with no impressions — never fabricates traffic numbers.

> **Important honesty note:** no tool can guarantee a Google rank. The engine guarantees *coverage, uniqueness, freshness, internal linking, and instrumentation*. Rankings are an outcome you measure, not a promise you make.

### 3.3 Blog → image → publish, with verification

Every generated post must pass this checklist before the publisher is allowed to fire:

- [ ] H1 present; target keyword in H1 and first 100 words; no stuffing
- [ ] `target_words` range met
- [ ] Every numeric claim traced to `evidence[]`
- [ ] ≥1 image inserted in a declared slot, with alt text and valid licence/credit
- [ ] `seo` block complete: title 30–60, meta 140–158, slug 3–8 words, canonical, OG, JSON-LD
- [ ] No unresolved `{{...}}`, `TODO`, or placeholder city
- [ ] Quality Gate passed (or explicitly overridden by a human with a reason)
- [ ] Approval granted (default on)
- [ ] After publish: live URL returns 200 and re-analysis shows the same title/meta/canonical/OG/JSON-LD; image returns 200

Failure at any point produces a flagged item and a run event — not a silent half-publish.

### 3.4 Code SEO patching — the missing piece, designed safely

The agent must be able to change meta tags **in code**, but it must not have a free shell. Design:

```
CodePatch tool (repo.read / repo.patch)
  ├─ allowlist: apps/web/app/**/page.tsx, layout.tsx, sitemap.ts, robots.ts,
  │             next.config.*, content/**/*.mdx, WordPress SEO fields via connection
  ├─ deny: package.json, lockfiles, .env*, secrets, migrations, node_modules, binaries
  ├─ max diff: 200 lines / 10 files per patch
  ├─ dry_run: true by default → unified diff stored on the run
  ├─ approval: required (reuses RunContext pause/resume)
  ├─ apply: Git provider API → new branch + PR, or Next.js connection file write
  └─ record: file paths, diff hash, commit/PR URL, rollback diff
```

Example patch target for Next.js App Router:

```tsx
export const metadata = {
  title: "Best B.Tech College in Mumbai | Aentazo",
  description: "Compare top B.Tech colleges in Mumbai by fees, placements and NIRF rank. Updated from live data.",
  alternates: { canonical: "/colleges/mumbai/btech/best" },
  openGraph: { title: "...", description: "...", images: ["/media/mumbai-btech.png"] },
};
```

The patch is generated from the same `seo` block that the content item carries — one source of truth, no drift between the blog record and the site.

---

## 4. Lead system (real, not a prompt)

### 4.1 Flow

```
Inbound form / public directory / event page
        │  webhook (signed) or scheduled scrape
        ▼
11. Lead Finder & Enricher ──► Leads dataset (deduped, sourced)
        ▼
12. Lead Scorer & Router ────► score + priority + reason + owner
        ├──► CRM / internal API (allowlisted, approval)
        ├──► Slack/Telegram/email alert to the owner
        └──► audit log + delivery record
```

### 4.2 Scoring example (deterministic core)

| Rule | Points |
| --- | --- |
| `budget` stated and ≥ threshold | +25 |
| `timeline` within 30 days | +20 |
| `city` in service area | +15 |
| `course` matches active programme | +15 |
| `email` is a business domain | +10 |
| `source` is a high-intent form (admission/enquiry) | +15 |
| duplicate of an existing open lead | −30 |

Thresholds: `hot ≥ 70`, `warm 40–69`, `cold < 40`. The model may only write the *reason* and *category* from the same fields; it cannot move the score. That is what makes the rater trustworthy and reproducible.

### 4.3 Compliance rules (non-negotiable)

- Public **business** contact data only; no personal data harvesting, no logins, no paywalls, no CAPTCHA bypass.
- robots.txt + per-domain rate limits, same polite fetcher as the scraper.
- Every lead stores `source_url` and `captured_at`.
- Delete/export on request must be possible from the Leads dataset (data subject handling).
- Outbound CRM pushes are allowlisted hosts + approval + audit.

---

## 5. Harness design (extend, don't replace)

### 5.1 Keep from current runtime

- `PipelineRun` + Postgres queue + restart safety (`runtime.py`).
- `RunContext.generate()` schema-validation + repair loop + token accounting.
- `invoke()` tool permission boundary and redacted events.
- Approval pause/resume and `on_error` policies.
- Workspace isolation, encrypted secrets, scoped keys, HMAC webhooks.
- SSE live activity from the real event log.

### 5.2 Add

| Change | Where | Why |
| --- | --- | --- |
| **Team runner** (nested steps with shared budget + aggregated output) | new `apps/api/app/platform/teams.py`; `runtime.py` step type `team` | Lets "SEO agent" be a team of 6 child agents while UI shows one agent |
| **Agent result schema registry** | `platform/schemas.py` | Typed hand-off between agents (keyword_map, page_plan, image_slots, seo block, score) |
| **Budget guard** (`max_model_calls`, `max_tokens`, `max_tool_calls`, `max_cost_units`) | `RunContext` + `plans.py` | Prevents a team from looping on a bad page |
| **New tools** | `tools/impl.py` + registry: `image.upload`, `repo.read`, `repo.patch`, `dataset.query`, `indexnow.submit`, `gsc.import` (CSV) | Missing capabilities for agents 6, 7, 9, 10 |
| **Deterministic-first validator** | `platform/validate.py` | Rule checks run before any model call; model output cannot override rules |
| **Blueprint v2** | `blueprints.py` | `SEO Growth Team`, `Lead Desk` — install 12-agent subsets, not 48 presets |
| **Catalogue freeze** | `config/catalog/agents.json` | Hide/deprecate presets outside the 12; keep `custom_llm` as an internal escape hatch only |
| **Deduplicate on input** | `FlowItem` helpers | Same URL/lead must not be processed twice across teams |

### 5.3 Model routing (Ollama, local)

| Agent / task | Profile | Model | Temperature | Notes |
| --- | --- | --- | --- | --- |
| Extraction, tagging, intent, alt text, reasons | `fast` | `qwen2.5:3b-instruct` | 0.1–0.3 | Schema-constrained, short outputs |
| Blog writing, advisor explanations | `writer` | `qwen2.5:7b-instruct` | 0.5–0.7 | Longer context, grounded in evidence |
| Embeddings / duplicate detection | `embed` | `nomic-embed-text` | — | Used by dedupe and change detection |
| All countable work | — | no model | — | Rules in Python |

Fallback: if `writer` is unavailable, `RunContext.generate()` falls back to `fast` (already implemented in `runtime.py` lines 192–199) — but a fallback blog post must be flagged `quality: model_fallback` and reviewed.

---

## 6. Tech stack — current vs target

| Layer | Current repo | Aentazo target |
| --- | --- | --- |
| Frontend | Next.js 16, Tailwind, SSE, demo mode | Same; rebrand to Aentazo; add "Teams" and "Keyword Map" screens; demo mode clearly labelled |
| Backend | FastAPI + SQLAlchemy (async) | Same |
| DB / queue | Postgres 16 + `SKIP LOCKED` jobs | Same (dev: SQLite already supported) |
| Worker | Python async, two lanes | Same + team runner lane |
| Tools | 20 typed tools, permission-gated | +6 tools (§5.2) |
| Models | Ollama: 3B / 7B / embed; mock provider | Same; tuned per §5.3; GPU optional later |
| Scraping | requests/httpx fetcher, robots + rate limits | Same + optional Playwright lane (phase 2) for JS-only sites |
| Git patching | none | GitHub/GitLab REST via allowlisted `rest_api` connection |
| Secrets | Fernet at rest | Same |
| Delivery | Caddy + Docker Compose | Same; KVM 4 sizing (§8) |
| Tests | 14 offline test files | + tests for keyword matrix, team runner, code patch, lead scoring |

---

## 7. User flow — from login to working automation

### 7.1 Onboarding (you, the operator)

1. Deploy Aentazo (local or VPS) → open `https://<domain>/login`.
2. Create provider workspace (e.g. "CollegeDuniya") → set domain, brand voice, city list, seed templates, connections.
3. Install blueprint **`SEO Growth Team`** (agents 2,3,4,5,6,7,8,9,10) and/or **`Lead Desk`** (agents 11,12).
4. Set approval policy: ON for publish/code/CRM, OFF for read-only audits.
5. Connect destinations: Next.js site (signed `content.published` webhook), WordPress, Slack/Telegram, CRM REST connection.
6. Create a scoped **API key** and copy the **inbound webhook URL**.
7. Run once manually, read the event log with the provider, approve the first piece together.
8. Turn on schedules after 1 week of reviewed runs.

### 7.2 Provider integration — two modes

**A. Pull mode (Aentazo reads their public site on a schedule)**

```
Scheduler ─► SEO Site Team (2→7→9→10) ─► findings + code diff → approval → apply → verify
Scheduler ─► SEO Content Team (3→4→5→6→7→8→9) per cluster → blog → approve → publish → verify
```

No code needed on their site beyond the Next.js/WordPress connection for publishing.

**B. Push mode (their site/app triggers Aentazo)**

```
Provider website form ──signed webhook──► POST /api/public/v1/hooks/pipelines/{id}?token=...
                                            └─► Lead Desk (11→12) ─► CRM + alert

Provider app ──API key──► POST /api/public/v1/workflows/{pipeline_id}/run   (or /agents/{agent_id}/run)
                          └─► poll GET /api/public/v1/runs/{run_id}
```

Exact routes in `apps/api/app/platform/routers/public.py`: `/content`, `/content/{slug}`, `/rss.xml`, `/datasets/{slug}/records`, `/datasets/{slug}/records/{key}`, `/chat`, `/hooks/pipelines/{pipeline_id}`, `/workflows/{pipeline_id}/run`, `/agents/{agent_id}/run`, `/runs/{run_id}`.

API key scopes (already implemented): `content:read`, `datasets:read`, `assistant:chat`, `runs:write`, `runs:read`.

Example inbound lead webhook payload:

```json
{
  "event": " enquiry.created ",
  "name": "Riya Sharma",
  "email": "riya@example.com",
  "phone": "+91-98...",
  "city": "Mumbai",
  "interest": "B.Tech",
  "budget": "₹4-6L",
  "timeline": "this month",
  "message": "Looking for admission guidance"
}
```

The webhook is HMAC-signed (`X-LayerFlow-Signature`; rename to `X-Aentazo-Signature` during rebrand), rate-limited, and idempotent by event id.

Example public dataset read (their site renders live college pages):

```
GET /api/public/v1/datasets/colleges/records?city=mumbai&course=btech&sort=nirf_rank:asc
Authorization: Bearer lf_pk_...
```

### 7.3 What the provider sees in Aentazo

| Screen | Shows |
| --- | --- |
| Dashboard | Runs today, items produced, awaiting approvals, failed steps |
| Agents | Primary agents grouped by team; each opens to its sub-agent steps and editable manifest |
| Pipelines / Teams | SEO Site Team, SEO Content Team, Lead Desk |
| Runs | Real step-by-step log: pages fetched, tools called, model tokens, diffs, deliveries |
| Content | Drafts with all formats, image slots, SEO block, approve/reject |
| Keyword Map | City × keyword grid, target URL, priority, `needs_data` flags |
| Leads | Source, score, priority, owner, CRM delivery status |
| Connections / Developers | API keys, webhook URLs, delivery history |
| Settings / Audit | Usage, limits, every action with actor and timestamp |

---

## 8. Local now → Hostinger KVM 4 later

### 8.1 Local (your current Ollama + Windows setup)

```bash
# API
cd apps/api
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
cp .env.example .env          # set MODEL_PROVIDER=ollama, OLLAMA_BASE_URL=http://localhost:11434
.venv/Scripts/python -m app.cli migrate
.venv/Scripts/python -m app.cli bootstrap

# Ollama (your machine)
ollama pull qwen2.5:3b-instruct
ollama pull qwen2.5:7b-instruct
ollama pull nomic-embed-text

# Dashboard + worker + API
pnpm dev                      # from repo root (or ./scripts/dev.sh)
```

Offline test path (no model, no network): `cd apps/api && .venv/Scripts/python -m pytest`.

**Important for honest testing:** do not use `NEXT_PUBLIC_DEMO_MODE=true` when validating agents. Demo mode uses in-memory fixtures (`apps/web/lib/demo/`). Use the real API + worker + Ollama.

### 8.2 Hostinger KVM 4 (4 vCPU · 16 GB RAM · 200 GB NVMe · 16 TB bandwidth)

The existing guide targets **KVM 8** (`docs/setup/vps-hostinger-kvm8.md`) and the compose file budgets 8 vCPU / 32 GB. For **KVM 4**, adjust:

| Setting | KVM 8 default | KVM 4 recommendation | Reason |
| --- | --- | --- | --- |
| `OLLAMA_MEM_LIMIT` | `20g` | `10g`–`11g` | Leave room for Postgres + web + OS |
| Loaded models | 3B + 7B + embed warm | **3B + embed warm; load 7B on demand** (`OLLAMA_MAX_LOADED_MODELS=2`, `KEEP_ALIVE=30m`) | 16 GB is tight for all three |
| `OLLAMA_NUM_PARALLEL` | 2 | 1 | One long blog job at a time |
| Worker concurrency / plan limit | 2–3 | **1–2** | Avoid Ollama queue contention |
| Writer model | 7B (or 14B) | `qwen2.5:7b-instruct` Q4; 14B only if you upgrade | Speed |
| Blog generation time | 3–8 min | expect ~6–15 min | ~1.5–2× slower than KVM 8 |
| Backup | `scripts/vps/backup.sh` | Same, offsite copy | — |

Deployment sequence:

```bash
# On the VPS (Ubuntu 24.04)
git clone <your-repo> aentazo && cd aentazo
cp .env.example .env          # DOMAIN, POSTGRES_PASSWORD, API keys, OLLAMA settings from table
sudo bash scripts/vps/install.sh   # or: docker compose up -d --build
./scripts/vps/pull-models.sh
curl -s https://<domain>/api/v1/health
docker compose exec ollama ollama ps
```

Caddy handles auto HTTPS. Only ports 80/443 are exposed. Model on another GPU box? Remove `local-model` from `COMPOSE_PROFILES` and set `OLLAMA_BASE_URL` (documented in `docker-compose.yml` line 8).

**When to upgrade:** if content volume grows past ~20 posts/day or chat latency matters, move to KVM 8 or a GPU Ollama host — same software, config-only change.

---

## 9. Rebrand checklist (LayerFlow → Aentazo)

> **You already started this:** `apps/web/public/brand/anetazo-logo.png` exists (25 KB, latest commit "fix logo"). The rest of the repo is still LayerFlow-branded.

- [ ] Product name in `README.md`, `explain.md`, `docs/**`, dashboard chrome, login page
- [ ] After trimming the catalogue, run `scripts/sync_catalog.py` (updates `apps/web/lib/demo/catalog-agents.json` + regenerates `docs/product/agents.md`); `test_platform_engines.py` asserts all copies match
- [ ] Email/notification templates and webhook header `X-Aentazo-Signature`
- [ ] API key prefix `lf_pk_…` → `az_pk_…` (keep old prefix accepted for migration)
- [ ] Compose project name `layerflow` → `aentazo`; volumes renamed with a migration note
- [ ] Docker images `layerflow-api` / `layerflow-web` → `aentazo-*`
- [ ] Blueprint names → `SEO Growth Team`, `Lead Desk`
- [ ] Catalogue replaced by the primary-agent + sub-agent registry (16 + 24); old 48 presets deprecated
- [ ] Env vars renamed with aliases for backward compatibility
- [ ] `AGENTS.md` updated with new code-map paths (`kinds/lead_finder.py`, `teams.py`, etc.)

### 9.1 Remove all dummy data (product must ship real)

**Delete or move out of the shipping product:**

| Item | Action |
| --- | --- |
| `NEXT_PUBLIC_DEMO_MODE`, `localStorage["lf-demo"]`, `apps/web/lib/demo/**` | Remove from production build; keep a clearly-labelled `demos/` folder only if you still need sales demos |
| `config/tenants/ten.json`, `prompts/**` (TEN persona/categories/style), `templates/ten/`, `docs/product/original-ten-plan.md`, `architecture-ten.html`, `pitch-explainer.md` | Archive to `legacy/ten/` with a README, or delete if no tests reference them |
| `apps/api/app/platform/seed.py` sample colleges/hackathons (fictional figures) | Replace with an **onboarding wizard** that discovers real data from the provider's live site; no pre-filled fake records |
| `apps/web/public/demo/*.svg`, `Logo_final.ai` | Delete (except the real `brand/anetazo-logo.png`) |
| `evals/cases/*` fictional cases | Keep as **test fixtures under `apps/api/tests/`**, not as product content |
| `MODEL_PROVIDER=mock` default in `.env.example` | Change default to `ollama`; mock remains available **only** for tests/CI |

**Do not remove:** the test harness's SQLite DB, mock provider, and `httpx MockTransport` — those are test infrastructure, not product dummy data. Never let a fixture reach a live run.

### 9.2 Remove unwanted files safely

Before deleting anything: `grep` for imports/references, move candidate files to `archive/<date>/` first, run the full test suite, then delete in a later commit if clean. Prefer moving the legacy TEN module wholesale to `legacy/ten/` over scattering deletions — it preserves working code while removing it from the product surface.

---

## 10. Definition of "properly working" (acceptance tests)

| Agent | Acceptance test |
| --- | --- |
| 1 Web Scraper | Scrape 20 real pages with robots.txt; 20 items with source URLs; rate limit observed |
| 2 Site Crawler | Audit a real site; every finding has URL + evidence; broken links detected |
| 3 Keyword Engine | 10 cities × 4 templates → expected count; zero duplicate `cluster_id`; `needs_data` set when local data missing |
| 4 Topic Finder | 10 topics; each cites ≥1 live URL; none duplicates a published slug |
| 5 Blog Writer | 800± words; keyword in H1/first 100 words; all numbers found in evidence; no placeholders |
| 6 Image Agent | Every slot filled or `no_image` with reason; licence recorded; alt non-empty |
| 7 SEO Applier | Metadata passes `seo_rules.py`; dry-run diff applies; no apply without approval |
| 8 Quality Gate | Same input → same verdict; invented number flagged; duplicate flagged |
| 9 Publisher | Approved item → live 200 URL; live meta equals stored meta; image 200 |
| 10 Advisor | Every recommendation cites a record; no invented metric |
| 11 Lead Finder | 50 public pages → N leads; zero duplicates; every lead has source_url |
| 12 Lead Scorer | Same lead → same score; hot lead routed + notified; CRM delivery recorded |
| Harness | Kill worker mid-run → restart resumes; approval pause/resume keeps items; tool permission denial logged |

Test infrastructure is already strong: 112 functions across 11 modules, using a fresh SQLite DB per test, mock model, and `httpx MockTransport` so no test touches the network (`tests/conftest.py`). Keep that property. Currently **not** covered: live Ollama inference quality, real external deliveries, checkout, lead engines, code patching, city-page generation, and nested teams — those are exactly the new tests P1–P5 must add. Add **separately marked optional integration tests** for real Ollama / OpenAI-compatible providers so quality can be checked without making the default suite network-dependent.

---

## 11. Build order (what I recommend we implement next)

| Phase | Work | Files | Exit criteria |
| --- | --- | --- | --- |
| **P0** | Rebrand + registry foundation + remove dummy data + honest docs | `README.md`, `explain.md`, `docs/**`, `config/agents/`, `config/teams/`, `scripts/sync_catalog.py`, `apps/web/**`, `apps/api/app/platform/seed.py` | Registry drives the UI (no hardcoded count); no fictional records in product paths; no false claims |
| **P1** | Locale keyword engine + `page_plan` + Keyword Map screen | `kinds/keyword_researcher.py`, `platform/schemas.py`, `apps/web/app/(app)/keywords/` | Acceptance test for Agent 3 passes |
| **P2** | Team runner + nested steps + budgets | `platform/teams.py`, `runtime.py`, `plans.py`, `tests/test_platform_teams.py` | SEO Content Team runs end-to-end with one budget |
| **P3** | Image insert + publish verify + IndexNow | `kinds/image_finder.py`, `kinds/auto_publisher.py`, `tools/impl.py` | Acceptance tests 6 & 9 pass |
| **P4** | Code SEO patch agent (Git PR flow) | `kinds/code_seo_patch.py`, `tools/impl.py`, `connections.py` | Acceptance test 7 passes; rollback proven |
| **P5** | Lead Finder + Lead Scorer + Lead Desk blueprint | `kinds/lead_finder.py`, `kinds/lead_scorer.py`, `blueprints.py` | Acceptance tests 11 & 12 pass |
| **P6** | Primary agents 13–16 + sub-agent wave 2 (Schema, Internal Links, Review Assistant, Onboarding) | `kinds/schema_agent.py`, `kinds/link_graph.py`, `kinds/review_assistant.py`, `kinds/onboarding.py`, `config/agents/` | 16 primary + 24 sub-agents registered and tested |
| **P7** | Advisor + client self-service integration + KVM 4 end-to-end runbook | `kinds/report_builder.py`, `apps/web/app/(app)/developers/`, `docs/setup/vps-hostinger-kvm4.md`, `docker-compose.yml` | Provider can onboard, key, webhook, and run without your help; full flow verified on VPS |

P1–P3 are the highest value for your CollegeDuniya-style SEO use case. P5 is the lead factory. P4 is the "changes meta tags in code" capability you explicitly asked for. P0/P7 cover "remove all dummy data" and "local + VPS end-to-end".

**Reuse, don't rewrite:** the legacy newsroom modules already contain production logic for several of these agents — `crawl.py` → P1/P2, `discovery.py`+`research.py` → P1/P3, `writer.py`+`editor.py` → P3, `critic.py` → P3, `publisher.py` → P3, `seo.py` → P4. Port the deterministic logic; leave the TEN newsroom itself untouched so its existing media workflow keeps working.

---

## 12. Open decisions I need from you before implementation

1. **Name confirmation:** "Aentazo" (you also typed "antazo") — confirm exact spelling and domain.
2. **VPS plan:** confirm **KVM 4** (4 vCPU / 16 GB) or KVM 8 (the repo guide assumes 8). §8.2 is written for KVM 4.
3. **Code patch target:** GitHub PR, GitLab PR, or direct file write to a Next.js connection? (Default in this doc: **Git PR branch** — safest.)
4. **City source:** static list in workspace config, a CSV upload, or a dataset the scraper fills? (Default: **config list + dataset override**.)
5. **Lead sources:** which public directories/sites are allowed? Any domains that must be excluded?
6. **Search data:** do you have Google Search Console access (CSV export is enough) for the Growth Advisor, or should it run without GSC data initially? (Default: **without**, CSV optional.)
7. **Approval default:** keep approval ON for publishing/code/CRM until trust is earned? (Recommended: **yes**.)
8. **Agent roster:** confirm the scalable registry (16 primary + 24 sub-agents, growing via manifest) instead of a fixed 12? (Recommended: **yes**.)
9. **Dummy data:** confirm removal of demo mode + fictional seed data from the product, keeping fixtures only in tests? (Recommended: **yes**.)

---

## 13. Final note

The repo is a good foundation: the queue, tool permissions, approvals, tenancy, and event log are the hard parts and they already work. There are **24 platform engines + 15 legacy newsroom agents** of real logic to reuse, and you have already dropped in an `anetazo-logo.png`. What you described is a **focused product on top of that foundation**, not a rewrite. The three genuinely new engineering pieces are:

1. **Keyword & Locale Engine** (`{city}` matrix + page plan + doorway-page guard),
2. **Team runner + code patch tool** (so SEO is a cooperating team that can edit meta tags safely),
3. **Lead Finder + rule-based Scorer** (so "lead generator/rater" is an engine, not a prompt).

Everything else is consolidation: 24 engines + 15 legacy agents → a **registry of 16 primary agents and 24 sub-agents**, 48 presets deprecated, demo/fictional data removed from product paths, docs corrected, and the VPS sized to KVM 4. The system is built to be sold: one install, unlimited provider websites, each with its own customisable, versioned agent configuration.

Once you confirm the decisions in §12, I can start with **P1 + P2** and make the CollegeDuniya-style city-page workflow actually run locally against your Ollama.

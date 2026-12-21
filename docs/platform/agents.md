# Agent roster

The source of truth is the registry: `config/teams/*.yaml`, `config/agents/*.yaml`, `config/subagents/*.yaml`. This
page explains it in plain language. The dashboard reads the registry directly (`GET /api/v1/registry`), so a new
manifest shows up there without touching this page. "Model" is the role the agent asks for. `none` means pure rules.

## Rooms and their primary agents

### SEO Room (`seo`)

| Agent | What it does for the client | Steps (sub-agents → `@self`) | Model |
| --- | --- | --- | --- |
| Site Crawler & Auditor (`site_crawler`) | Walks through every page and lists exactly what needs fixing, with proof (indexability, hreflang, alt coverage, duplicates, broken links) | sitemap_read → page_fetch → @self | none |
| Keyword & Locale Engine (`keyword_locale`) | City × course × template keyword map, one URL per cluster, holds back pages without ≥ 2 real local facts (doorway-page guard) | keyword_expand → intent_classify → competitor_terms (off) → @self | none |
| Topic / Blog Finder (`topic_finder`) | Fresh, relevant sources for each planned page; skips what is already published | rss_read → url_collect → html_extract → topic_rank → @self | none |
| SEO Blog Writer (`blog_writer`) | Evidence-backed article; every number traced to a source or your data | evidence_build → outline_build → section_write → claim_verify → @self | writer |
| Image Finder & Inserter (`image_agent`) | Open-licence images per slot, with alt text, credit and licence, stored locally and render-checked | image_search → alt_text_write → image_insert → @self | fast |
| SEO Applier (`seo_applier`) | Title 30–60, meta 140–158, slug, canonical, Open Graph; Next.js metadata diff (dry run, approval before a PR) | meta_build → code_patch_build → @self | none |
| Schema & Structured Data (`schema_agent`) | JSON-LD (Article, CollectionPage, ItemList, FAQPage, BreadcrumbList), validated; invalid blocks removed | jsonld_build → @self | none |
| Internal Linking (`internal_linking`) | Link graph, orphan pages, hub → city → detail, descriptive anchors for new pages | sitemap_read → page_fetch → @self | none |
| Publisher & Verifier (`publisher_verifier`) | Publishes after approval, then checks the live page (200, title, meta, canonical, OG, JSON-LD, image) | publish_dispatch → live_verify → report_summarize | fast (report only) |
| SEO Growth Advisor (`growth_advisor`) | Prioritised next steps from real audit, keyword-map, content and verification records, each with its evidence | @self → report_summarize | none |

Workflows: **SEO Content Team** (keyword_locale → topic_finder → blog_writer → image_agent → seo_applier →
schema_agent → internal_linking → quality_fact_gate → publisher_verifier → growth_advisor) and **SEO Site Team**
(weekly: site_crawler → seo_applier → schema_agent → internal_linking → growth_advisor; starts paused).

### Lead Generation Room (`leads`)

Full guide: [rooms/lead-generation-room.md](../rooms/lead-generation-room.md).

| Agent | What it does | Steps | Model |
| --- | --- | --- | --- |
| Lead Source Scout (`lead_source_scout`) | Builds the list of public sources (your start pages, the sources it learned, searches, maps queries) and optionally scans public feeds for buying-intent posts | source_discover → social_signal_scan (off) → @self | none |
| Lead Finder (`lead_finder`) | Business contacts from public pages only (robots.txt, rate limits), each with the sentence it came from, de-duplicated (email → domain+phone → name+city) | source_discover → url_collect → page_fetch → lead_extract → ai_extract (off) → @self | fast |
| Lead Enricher (`lead_enricher`) | Phone normalised, email domain checked, missing facts looked up in a logged waterfall; a fact it cannot find stays empty | enrich_email → enrich_company → maps_enrich → @self | none |
| Lead Scorer & Router (`lead_scorer`) | Fixed rule score (same input → same score), hot ≥ 70 / warm 40–69 / cold < 40, owner by city; classifies the lead and casualises names without changing the score; CRM push and team alert after approval | @self → classify_icp → personalise_names → reason_write → crm_push → team_notify | fast (reason only) |
| Outreach Composer (`outreach_composer`) | Welcome emails, A/B campaigns and proposals drafted for the right leads, sent only after approval; Telegram summary | @self → rag_answer (off) → welcome_email_build → proposal_build → campaign_build → telegram_notify | writer / fast |
| Lead Report (`lead_report`) | Counts from the datasets (by source, owner, category, enrichment coverage, outreach, pending approvals) with a short honest summary | lead_report_build → report_summarize → @self | fast (summary only) |

Score rules: budget ≥ threshold +25 · timeline ≤ 30 days +20 · city in service area +15 · course offered +15 ·
business email +10 · high-intent source +15 · duplicate open lead −30. The model writes only the one-line reason.

Workflows: **Lead Desk** (webhook: enrich → score → welcome email), **Lead Finder** (find → enrich → score → report; sends
nothing), **Lead Outreach** (compose → report), **Lead Intelligence** (weekly: sources and intent signals → report) and
**Lead Autopilot** (the whole chain without a pipeline approval; every send still waits for its own approval).

### Quality Desk (`quality`)

| Agent | What it does | Steps | Model |
| --- | --- | --- | --- |
| Quality & Fact Gate (`quality_fact_gate`) | Deterministic pre-publish checklist (H1, keyword placement, word range, every number traced, images with alt + licence, SEO lengths, no placeholders, no duplicate), then an optional model rubric that can only add issues | duplicate_check → claim_verify → @self | fast (rubric) |

### Content Studio (`content`)

| Agent | What it does | Steps | Model |
| --- | --- | --- | --- |
| Web Scraper (`web_collector`) | Public pages, feeds and fields into sourced records, within a per-domain budget | url_collect → page_fetch → html_extract → ai_extract → @self | fast |

### Client Desk (`platform`)

| Agent | What it does | Steps | Model |
| --- | --- | --- | --- |
| Client Onboarding (`onboarding`) | Reads a website and proposes cities, courses, seed keywords, feeds, platform and connections, each with the page it was found on | sitemap_read → page_fetch → html_extract → @self | fast (brand voice) |
| Review & Approval Assistant (`review_assistant`) | One queue of everything waiting for a human: diff, evidence, checklist, approve/reject links | @self → report_summarize | fast |

## Sub-agents (reusable steps)

| Group | Sub-agent | Plain language | Model | Effect |
| --- | --- | --- | --- | --- |
| collect | `sitemap_read` | Lists every page of the website the way search engines find them | none | — |
| collect | `page_fetch` | Opens each page like a careful visitor and notes whether it loaded | none | — |
| collect | `rss_read` | Checks your news feeds for anything new | none | — |
| collect | `url_collect` | Gathers the links worth reading from chosen pages and searches | none | — |
| collect | `html_extract` | Copies the useful text out of each page | none | — |
| collect | `ai_extract` | Picks out exactly the facts you asked for, blank when the page does not say | fast | — |
| collect | `lead_extract` | Notes the business email and phone a website openly publishes, with the sentence it came from | none | — |
| collect | `source_discover` | Lists the public pages, searches and maps results to read for leads | none | — |
| collect | `enrich_company` | Reads a company's own website for missing facts, never guessing | none | — |
| collect | `maps_enrich` | Fills missing facts from a maps listing when you connected a maps provider | none | — |
| collect | `social_signal_scan` | Notes public posts in your chosen feeds where someone sounds ready to buy (post link and text only, no profiles) | none | — |
| plan | `keyword_expand` | Turns keyword ideas into every city and course combination | none | — |
| plan | `intent_classify` | Works out whether a searcher wants to learn, compare or apply | none | — |
| plan | `competitor_terms` | Topics similar websites cover, so none is missed | none | — |
| plan | `topic_rank` | Freshest, most relevant sources; skips what you already covered | none | — |
| plan | `evidence_build` | The facts an article may use, each with its source | none | — |
| plan | `classify_icp` | Rules decide a lead's business type, fit, buyer role, budget and timeline fit | none | — |
| plan | `lead_report_build` | Counts the leads, outreach and pending approvals for the report | none | — |
| create | `outline_build` | Headline, sections and image spots before writing | fast | — |
| create | `section_write` | Writes in your style using only the given facts | writer | — |
| create | `image_search` | Free-to-use photos for each part of the article | none | — |
| create | `alt_text_write` | Describes each picture in words | fast | — |
| create | `image_insert` | Places each picture with its credit and licence | none | — |
| create | `reason_write` | One sentence on why a lead is hot, warm or cold (never changes the score) | fast | — |
| create | `personalise_names` | First name and short company name for friendlier outreach | none | — |
| create | `rag_answer` | Answers a lead's question only from your saved business knowledge, or says it has no grounded answer | fast | — |
| create | `welcome_email_build` | Drafts one welcome email per lead; sends it after approval | writer | outreach |
| optimise | `enrich_email` | Checks a lead's email address and its domain's mail server | none | — |
| optimise | `meta_build` | Page title and description for search and social | none | — |
| optimise | `jsonld_build` | Hidden labels that tell search engines what a page is | none | — |
| optimise | `duplicate_check` | Never publish something you already have | none | — |
| optimise | `claim_verify` | Every number in the article comes from a real source | none | — |
| optimise | `code_patch_build` | Website code change for titles; asks before opening a pull request | none | code_patch |
| deliver | `publish_dispatch` | Publishes approved articles, only after you say yes | none | publish |
| deliver | `live_verify` | Checks each live page against what was approved | none | — |
| deliver | `report_summarize` | Short, honest summary with real numbers only | fast | — |
| deliver | `crm_push` | Hands good leads to your CRM once you approve | none | crm_push |
| deliver | `team_notify` | Pings your team about a hot lead | none | notify |
| deliver | `telegram_notify` | One Telegram summary of leads and outreach, after approval | none | notify |
| deliver | `campaign_build` | Builds A/B email campaign variants and creates them in your outreach tool after approval | writer | outreach |
| deliver | `proposal_build` | Prepares proposals for hot leads from your template; created after approval | none | outreach |

Approval defaults: every effect waits for a human, and each room's settings can switch that off per effect except
`code_patch`.

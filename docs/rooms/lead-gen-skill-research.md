# Lead Generation Room: skill and repo research

Research notes for the Lead Generation room (`config/teams/leads.yaml`). Ideas only: no third-party code was
copied. Research date: 2026-12-20. The external repos were read from a shallow clone in a temp folder (deleted
afterwards); no script from them was executed and nothing was installed.

## 1. Source: aiagentwithdhruv/skills

- URL: https://github.com/aiagentwithdhruv/skills
- License: **MIT**, Copyright (c) 2026 Dhruv Tomar (AIwithDhruv). Permits reuse with the copyright notice kept.
- Shape: 41 skill folders (README says 38; `build-in-public-youtube`, `claude-design`,
  `linkedin-carousel-handwritten` are not in its README, and `claude-design` has no `SKILL.md`). Each skill is a
  `SKILL.md` plus Python scripts that call Apify, Anthropic, Google Sheets, Instantly, Gmail, PandaDoc, n8n.
- Attribution: **nothing was copied verbatim.** The casualize rules, the three-way classification idea and the
  contact-page path list were read and re-implemented independently as deterministic rules. If a later change
  adapts text or lists from the repo, add "Adapted from aiagentwithdhruv/skills (MIT, (c) 2026 Dhruv Tomar)" in
  the code comment.

### 1.1 Categorisation (41 folders)

| Cat | Meaning | Count | Skills |
| --- | --- | --- | --- |
| A | Lead gen / sales core | 8 | scrape-leads, gmaps-leads, classify-leads, casualize-names, create-proposal, upwork-apply, onboarding-kickoff, generate-report |
| B | Email / outreach / CRM | 6 | gmail-inbox, gmail-label, instantly-campaigns, instantly-autoreply, welcome-email, send-telegram |
| C | Browser automation | 1 | ghost-browser |
| D | Content / video / design | 14 | video-edit, image-to-video, youtube-outliers, cross-niche-outliers, title-variants, thumbnail-generator, recreate-thumbnails, pan-3d-transition, nano-banana-images, excalidraw-diagram, excalidraw-visuals, linkedin-carousel-handwritten, build-in-public-youtube, claude-design |
| E | Infrastructure / deployment | 5 | aws-production-deploy, modal-deploy, add-webhook, local-server, design-website |
| F | Utilities / research / community | 7 | skool-monitor, skool-rag, literature-research, mac-control, whisper-voice, skill-builder, euron-qa |

### 1.2 Skill findings and mapping (A, B, C, F)

"Now" means implemented in this room; "Deferred" means not built, reason given.

| Skill | Cat | What it actually does (read from SKILL.md and scripts) | Aentazo mapping | Status | Credential / connection | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| scrape-leads | A | Runs Apify actor `code_crafter/leads-finder` with `fetch_count`, `contact_job_title`, `company_keywords`, `contact_location` (US states get `", us"` suffix), `language`, optional `email_status: ["validated"]`. 25-row test scrape must have >= 80% industry match before the full run. Parallel mode splits a region into 4 sub-regions. Then optional LLM classify, then AnyMailFinder for missing emails, output to Google Sheet. | `source_discover`, `lead_source_scout`, `lead_finder` | Partly now: source discovery from start URLs, search and maps. The test-sample relevance check is reused as an idea (score the first N, stop if low). Paid contact-database actor deferred: returns personal contacts, no provider connection yet | Apify token (deferred) | none |
| gmaps-leads | A | Apify `compass/crawler-google-places` with `searchStringsArray`, `maxCrawledPlacesPerSearch`, `language`, `deeperCityScrape: false`, `oneReviewPerRow: false`. Then fetches the home page plus up to 5 contact-type pages, ordered `/contact /about /team /contact-us /about-us /our-team /staff /people /meet-the-team /leadership /management /founders /who-we-are /company /meet-us /our-story /the-team /employees /directory /locations /offices` (same-host links only, skips mailto/tel/anchors). Optional DuckDuckGo "owner email" search. A model extracts structured contacts (50 000 char cap). `lead_id` = first 12 hex of MD5(`name|address`). 36-field output, dedupe on `lead_id`. | `maps_enrich`, `enrich_company`, `lead_source_scout` (maps_queries) | Now: contact-page path priority list and name+address hash dedupe idea (our `lead_id` is our own scheme). Maps data comes through the maps connection tool. Model contact extraction replaced by deterministic regex/JSON-LD extraction. Owner web-search deferred (scrapes a search engine; ToS) | Maps provider connection (Apify or Places API) | none (reads only) |
| classify-leads | A | One Claude call per company with `name`, `industry`, `keywords[:300]`, `description[:500]`, max 20 tokens. Single built-in type `product_saas`, answer is `PRODUCT_SAAS`, `SERVICE` or `UNCLEAR`. Parsing: substring match; anything unmatched becomes `unclear`. Filter levels: `high` = primary only, `medium` (default) = primary + unclear, `low` = everything except the excluded class. Indicator phrases: product = "our platform", "subscription", "sign up", "dashboard", "API access", "pricing plans"; service = "we help companies", "consulting", "agency", "custom development", "professional services", "we work with clients". | `classify_icp` | Now, **deterministic**: keyword/phrase rules over the page text and industry, producing business_model, offering_type, icp_fit, with `classification_rules` listing each phrase hit. No model decides. `unclear` becomes `unknown` and is kept (same as "medium") | none | none |
| casualize-names | A | One Claude Haiku call per batch of 50 (5 workers) producing `casual_first_name`, `casual_company_name`, `casual_city_name`; only rows with an email. Rules: nicknames (William -> Will, Jennifer -> Jen), keep original if none; company: drop leading "The", legal suffixes (LLC, Inc, Corp, Ltd), generic words (Realty, Real Estate, Group, Services; the company script also drops Laboratory, Healthcare, Solutions, Associates, Company, Family, Center, Clinic unless it is the only identifying word), keep core brand, output "you guys" if only a generic word remains (e.g. "Dental", "Dental Office"); city: local nicknames (San Francisco -> SF, Philadelphia -> Philly). On model failure or short answer it pads with the originals. | `personalise_names` | Now, **deterministic**: titles stripped (Dr, Mr, Ms, Mrs, Prof), "Last, First" reorder, ALL CAPS to title case, small nickname table, suffix and generic-word lists as above, fallback to original. The "you guys" fallback is kept as `company_short` empty so the template uses a neutral phrase. City nicknames: small static table, default keep original | none | none |
| onboarding-kickoff | A | 7-step orchestration after a client kickoff call: query `"{service_type} in {target_location}"` -> gmaps pipeline (default 500 leads) -> casualize company names -> create 3 Instantly campaigns (one per offer) -> distribute leads evenly over the 3 campaigns -> add a row to an auto-reply knowledge-base sheet -> summary email to the client. | `lead_source_scout` -> `lead_enricher` -> `lead_scorer` -> `outreach_composer`; room workflows | Now as a workflow of existing steps; the three-offers split maps to `campaign_build` A/B variants. Auto-reply KB and client summary mail deferred (needs inbound mail connection) | Mail/campaign connection | outreach, notify |
| generate-report | A | **Not a lead report.** SKILL.md and scripts generate a Canada weekly *weather* PDF from the Open-Meteo API. The README description ("structured deliverable reports") is wrong for this folder. | `lead_report_build`, `lead_report` | Not used. Our report is built from our own datasets (deterministic counts, then a model narrates facts only) | none | none |
| create-proposal | A | POST to `https://api.pandadoc.com/public/v1/documents` with client first/last name, email, company, 4 problems, 4 benefits, duration, 3-tier investment; or extracts the fields from a call transcript. Returns document id and link. | `proposal_build` | Now, without PandaDoc: builds a proposal record with template tokens from known lead fields, status `draft`. PandaDoc push deferred | PandaDoc key (deferred) | outreach |
| upwork-apply | A | Scrapes Upwork jobs through Apify and writes cover letters with a model (header read only; scripts not reviewed: not verified). | none | Deferred: job-board applications are a different product and Upwork ToS restricts automation | Apify | outreach |
| instantly-campaigns | B | Model writes 3 campaigns (one per offer). Each has 3 steps: step 1 with two A/B variants (delay 0), step 2 bump (delay 3), step 3 breakup (delay 4). Plain text bodies are converted to HTML `<p>` blocks with `<br>` because Instantly drops text outside tags. POST `https://api.instantly.ai/api/v2/campaigns`, header `Authorization: Bearer <INSTANTLY_API_KEY>`. Payload fields: `name`, `sequences[].steps[]` (`type:"email"`, `delay`, `variants[{subject, body}]`), `campaign_schedule{start_date, end_date, schedules[{name, days{"1".."5":true}, timing{from:"09:00", to:"17:00"}, timezone}]}`, `email_gap:10`, `daily_limit:50`, `stop_on_reply:true`, `stop_on_auto_reply:true`, `link_tracking:true`, `open_tracking:true`, `text_only:false`. One retry on HTTP 429. Variables: `{{firstName}} {{lastName}} {{companyName}} {{casualCompanyName}} {{icebreaker}} {{sendingAccountFirstName}}`. | `campaign_build` | Now: builds the same step/variant structure (A/B on step 1, bump after 3 days, breakup after 4 more) as a stored draft campaign with `{{first_name}} {{company_name}}` placeholders, validated writer output with template fallback, unsubscribe line added. Live Instantly push deferred (no connection kind yet; would be an `outreach` gate) | Instantly API key (deferred) | outreach |
| instantly-autoreply | B | Webhook gives a thread; looks up the campaign in a knowledge-base sheet; Claude writes a reply; sends through `https://api.instantly.ai/api/v2/emails/reply` (reads `.../emails`). | `rag_answer` (answer only) | Partly now: `rag_answer` answers a lead question from workspace memory only and never sends. Auto-sending replies deferred (needs inbound webhook + per-reply approval) | Instantly (deferred) | outreach |
| welcome-email | B | Sends 3 emails over Gmail API, 15 s apart ("demo mode"): Nick (welcome, expectations, what arrives in 30 min), Peter (short intro), Sam (book kickoff call link). Hardcoded persona names and calendar link; a test recipient is hardcoded in the script. | `welcome_email_build` | Now: one welcome email per lead from the lead's own fields, sender from room settings, unsubscribe line, each send gated. The 3-sender persona sequence is not copied | Mail connection | outreach |
| send-telegram | B | Posts `{"message": ...}` to a personal n8n webhook, hardcoded chat id and workflow id. Fallback code **disables TLS verification**. | `telegram_notify` | Now with our own telegram connection and the standard notify tool; TLS stays verified. Nothing from the skill reused | Telegram bot connection | notify |
| gmail-inbox, gmail-label | B | Multi-account Gmail read/label/archive; label triage into Action Required / Waiting On / Reference via subagents (headers read; scripts not reviewed: not verified). | none | Deferred: reading a mailbox is a separate product with its own consent | Gmail OAuth | none |
| ghost-browser | C | Drives the user's **real, logged-in Chrome** over CDP with an LLM (browser-use + Playwright), "un-blockable" because it reuses real sessions. Claims to stop before final submit/post/send and to cap reactions per run. Only SKILL.md and top-level scripts skimmed (not verified in depth). | none | **Deferred, by design**: automating logged-in personal sessions evades bot detection, breaches site ToS and uses accounts without third-party consent. Not compatible with "public business contacts only" | n/a | n/a |
| skool-monitor | F | Reads/posts/replies/likes on Skool through a reverse-engineered API (`api2.skool.com`) using the user's session. Has a rule that writes need explicit approval. | `social_signal_scan` (idea only) | Deferred: logged-in community scraping needs session cookies and member consent. Signals come from public RSS/Atom feeds instead | n/a | n/a |
| skool-rag | F | Pipeline: scrape + chunk community posts, OpenAI embeddings into Pinecone, query = embed, vector search, Cohere rerank, Claude answer. | `rag_answer` | Idea only: grounded answer from our own workspace memory (`brain.search`), no external vector DB. The source (scraped community content) is not used | n/a | none |
| literature-research | F | PubMed E-utilities search (`eutils.ncbi.nlm.nih.gov` esearch/efetch), PMC, ClinicalTrials.gov v2, Unpaywall; deep review written by a model. | none | Not used: academic research, not lead gen | none | none |
| mac-control, whisper-voice, skill-builder, euron-qa | F | Local macOS control, local speech-to-text, skill scaffolding, a bootcamp Q&A bot. | none | Not used in this room: local desktop tools or unrelated to leads | none | none |

### 1.3 D and E skills (not used in this room)

| Skill(s) | Reason |
| --- | --- |
| video-edit, image-to-video, pan-3d-transition, recreate-thumbnails, thumbnail-generator, nano-banana-images | Video and image production; no lead gen use |
| youtube-outliers, cross-niche-outliers, title-variants, build-in-public-youtube, linkedin-carousel-handwritten | Content ideas for the author's own channels |
| excalidraw-diagram, excalidraw-visuals, claude-design | Diagrams and design prompts |
| aws-production-deploy, modal-deploy, add-webhook, local-server | Hosting for the author's stack; Aentazo has its own worker and queue |
| design-website | Generates a prospect mockup site; outreach artefact, out of scope |

## 2. How the Aentazo version differs

- Scores, categories, classification, name casualising and dedupe are pure Python. The reference skills ask a
  model to classify and casualise; here a model only writes text and never changes a score, category or fact.
- Contacts come from public business pages, maps listings and inbound enquiries only. Each lead records
  `consent_basis` (`public_business_contact` or `inbound_enquiry`) and an `evidence` snippet.
- Enrichment never invents data. Missing fields stay empty and are listed in `missing_fields`; each attempt is
  logged in `enrichment_attempts`. The skills' "owner email" guessing via web search is not copied.
- Every send (welcome email, campaign, proposal, CRM push, Telegram notice) goes through `call.gate()` and needs
  its own approval. The skills send directly (Gmail API, Instantly API, n8n webhook).
- No automation of logged-in browser sessions (ghost-browser) and no session-cookie scraping (Skool).
- Credentials come from workspace connections, never from `.env` files or hardcoded ids. TLS is always verified.
- Fetching honours robots.txt and rate limits through the existing `web.fetch` tool.

## 3. Repos from the b2b-lead-generation topic

Source: `gh search repos --topic b2b-lead-generation --sort stars --limit 30` and `gh api repos/<repo>`, run on
2026-12-20. Star counts are at that date. The topic is small (top repo has 386 stars); quality varies. "none"
means GitHub reports no license, so the code must not be reused.

| Repo | Stars | License | Idea taken |
| --- | --- | --- | --- |
| [clawnify/OpenProspector](https://github.com/clawnify/OpenProspector) | 68 | MIT | Per-field provider **waterfall** (cheapest first, first verified result wins), cache so a known lead is never re-bought, log which provider found each value; separate "company inbox" (info@) from a named person |
| [omm9846/verdict](https://github.com/omm9846/verdict) | 18 | MIT | Verify before send: SMTP `RCPT TO` probe with verdicts SEND / RISKY / CATCHALL / DEAD / UNKNOWN; catch-all and gateway detection; permanent suppression of dead mailboxes; person-level cooldowns |
| [isiraglobal/Reachy](https://github.com/isiraglobal/Reachy) | 2 | MIT | MX/DNS verification, progressive send ramp (5 to 50 per day), bounce auto-suppression, stop follow-ups on reply/unsubscribe/complaint |
| [clawnify/OpenPostRadar](https://github.com/clawnify/OpenPostRadar) | 3 | MIT | Social listening: find posts asking for what you sell, queue with a reason and relevance score; **never posts for you**; dedupe by post URL; daily cap; skip subreddits that ban promotion |
| [loootai/looot-tables](https://github.com/loootai/looot-tables) | 4 | MIT | Enrichment as columns, each cell records provider and cost; `dedupe_rows`; CSV import |
| [shreyash-jain/agent_lead_finder](https://github.com/shreyash-jain/agent_lead_finder) | 1 | none | Staged pipeline brief -> plan -> raw -> dedupe -> enrich; re-enrich touches only empty cells; enrichers run phones, emails, LinkedIn in that order |
| [xCodeWraith/GoogleMapAIagent](https://github.com/xCodeWraith/GoogleMapAIagent) | 386 | none | Chat-driven Maps extraction then email enrichment (idea only, no license) |
| [Lead-Orchestra/awesome-b2b-leads](https://github.com/Lead-Orchestra/awesome-b2b-leads) | 32 | NOASSERTION | Curated list; reference flow: scrape -> verify email -> clean and dedupe against CRM by hash |
| [whytide/whytide](https://github.com/whytide/whytide) | 5 | NOASSERTION | Buying signals from LinkedIn engagement (not used: logged-in/profile data; README not reviewed in depth) |
| [linkdAPI/linkedin-leads-discover](https://github.com/linkdAPI/linkedin-leads-discover) | 50 | MIT | LinkedIn profile scraper (not used: personal-profile scraping) |
| [AleemBajwa/leadgrid-pro](https://github.com/AleemBajwa/leadgrid-pro) | 1 | MIT | Browser-extension Maps scraper plus contact enricher (idea only) |
| [cold-outreach-ops/awesome-cold-email-deliverability-infrastructure-2026](https://github.com/cold-outreach-ops/awesome-cold-email-deliverability-infrastructure-2026) | 1 | none | Deliverability reading list (warm-up, capacity); not verified in depth |

The other ~18 results (0 to 4 stars: Apify actors, n8n templates, niche scrapers) were skimmed by title only and
not used.

### 3.1 Ideas mapped to room steps

| Idea | Source | Room step | Status |
| --- | --- | --- | --- |
| Per-field waterfall: own website -> directory/maps -> provider; stop at first verified value | OpenProspector | `lead_enricher` (`enrich_company`, `maps_enrich`, `enrich_email`); every attempt in `enrichment_attempts` | Now (website and maps; paid provider slot empty) |
| Syntax check, then MX lookup; flags free_webmail, role_account, disposable | Reachy, awesome list | `enrich_email` -> `email_status` (`valid_mx`, `no_mx`, `invalid_syntax`, `unknown`) | Now |
| SMTP `RCPT TO` probe | Verdict | none | **Future, with caveats**: many hosts block port 25 or tarpit probes; catch-all domains accept everything; probing from a shared IP can hurt reputation; some providers treat probes as abusive. Result would be `unknown` far more often than `valid`. Prefer a verification provider via connection |
| Company inbox vs named person (`email_kind`) | OpenProspector | `email_flags: role_account`; campaigns may include or exclude role addresses | Now (as flag) |
| Dedupe by stable key (URL, domain, email) | OpenPostRadar, awesome list | `lead_id` / `datasets.upsert_record` merge | Now |
| Intent signals from public feeds and keyword matches | OpenPostRadar, whytide | `social_signal_scan` (RSS/Atom, `signal_keywords`, `signal_min_matches`) | Now (public feeds only); LinkedIn/Reddit login scraping not planned |
| Social listening drafts, human posts | OpenPostRadar | draft only, never posted | Future |
| Suppression list and stop on reply/unsubscribe | Verdict, Reachy | outreach status `suppressed`; `campaign_build` stops sequences on reply (Instantly `stop_on_reply`) | Partly now (status field); full reply ingestion future |
| Progressive send ramp, daily caps | Reachy | `max_leads` per run; per-day cap in campaign draft | Partly now; sending infrastructure out of scope |
| CRM sync | awesome list | `crm_push` sub-agent (existing), gated | Now |
| Staged re-runs only fill empty cells | agent_lead_finder | `lead_enricher` skips fields already set | Now |
| Provider cost and attribution per value | looot-tables, OpenProspector | `enrichment_attempts.provider` | Now (provider name recorded) |

### 3.2 Public-source compliance (research summary)

- robots.txt: the fetch tool already enforces it and per-host rate limits; a disallowed page yields no lead.
- GDPR: business contact data of identifiable people is personal data. Legitimate interest can apply to B2B
  contact, but needs a documented balancing test, a clear source, a right to object and deletion. Role addresses
  (info@) are lower risk than named individuals. Not legal advice; not verified against a specific jurisdiction.
- CAN-SPAM (US): accurate sender identity and subject, physical postal address, a working opt-out honoured
  within 10 business days. PECR/CASL and others are stricter for some recipients. Not legal advice.

## 4. Optional: install the skills into Claude Code

The skills repo documents this command:

```
npx skills add aiagentwithdhruv/skills
```

This is **optional and manual**. It was not run for this work and the build does not need it.

- Warning: it downloads third-party instructions and scripts and, with `-g`, installs them globally into every
  Claude Code project. Skills can instruct an agent to run scripts, call paid APIs and send email. The repo also
  contains items that conflict with this project's rules (logged-in browser control, hardcoded personal ids,
  disabled TLS verification in `send-telegram`).
- Recommended: review first in a throwaway folder, for example
  `git clone --depth 1 https://github.com/aiagentwithdhruv/skills /tmp/skills-review` and read the `SKILL.md`
  files; install a single skill only (`npx skills add aiagentwithdhruv/skills --skill casualize-names`) and avoid `-g`.
- Never install into this repo's runtime, do not commit `node_modules` or installed skill folders, and never
  point Aentazo agents at them.

## 5. Compliance notes

- Public business contacts only: business or role addresses and phone numbers published on a company site, a
  maps listing or a public directory, or supplied by the lead through an inbound enquiry. No personal-profile
  scraping, no logged-in sessions, no purchased or leaked lists.
- Every lead stores `consent_basis` (`public_business_contact` or `inbound_enquiry`), `source_url`, and an
  `evidence` snippet so the origin can be shown on request.
- Every outreach email, welcome email and campaign draft includes an unsubscribe line and the sender identity
  from the room settings; a lead that opts out is never contacted again.
- Every send needs approval (`outreach`, `notify`, `crm_push` effects through `call.gate()`), unless the
  workspace explicitly switches that approval off. In a test run nothing is sent.
- A model may only write the text. It cannot add a contact, change a score, or invent a missing field.
- Compliance obligations vary by country; the notes above are engineering guidance, not legal advice.
